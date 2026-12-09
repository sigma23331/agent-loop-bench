"""Restore selected frozen source objects without retaining upstream trajectories."""
import argparse
import ast
from collections import defaultdict
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import run_pool70_calibration as batch
from scripts import run_multimodel as runner


def load_script(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def curl(*args):
    cmd = ['curl','-fsSL','--retry','1','--connect-timeout','12','--max-time','65',*args]
    result = subprocess.run(cmd,capture_output=True)
    if result.returncode:
        status = re.search(rb'error: (\d{3})',result.stderr)
        raise ValueError('固定源下载失败' + (' HTTP '+status[1].decode() if status else f' (curl {result.returncode})'))
    return result.stdout


def ranged(uri, loc, redirects):
    offset, length = loc['offset'], loc['length']
    if uri not in redirects:
        result = curl('-D','-','-o','/dev/null','--head',uri)
        redirect = next((line.partition(b':')[2].strip().decode() for line in result.splitlines()
                        if line.lower().startswith(b'location:')),uri)
        redirect = urljoin(uri, redirect)
        if urlsplit(redirect).scheme != 'https':
            raise ValueError('固定对象未提供 HTTPS 下载位置')
        redirects[uri] = redirect
    blob = curl('--range',f'{offset}-{offset+length-1}','--max-filesize',str(length),redirects[uri])
    if len(blob)!=length or hashlib.sha256(blob).hexdigest()!=loc['sha256']:
        raise ValueError('字节范围或冻结指纹不符')
    return blob


def denovo(row, cloud, stage, redirects):
    source = row['locator']['upstream']
    obj = source['task']
    loc = obj['record']
    if cloud['task'] != loc or cloud['task_id'] != row['task_id']:
        raise ValueError('固定云端定位与队列不一致')
    raw = ranged(obj['uri'],loc,redirects)
    item = json.loads(raw)
    if (item['instance_id']!=row['instance_id'] or item['parent_commit']!=source['start']['git_ref']
            or batch.checksum(item['test_patch'].encode())!=source['test_patch_sha256']):
        raise ValueError('题面起点、实例或原测试补丁指纹不符')
    decl = ROOT/'configs/batch300/construction/denovo'
    build = load_script('denovo_frozen_pack',decl/'build.py')
    if problem := build.exclusion(item,(set(),set(),set())):
        raise ValueError(f'原始材料需额外验收适配 {problem}')
    tag = source['image_reference']
    manifest = subprocess.run(['docker','buildx','imagetools','inspect',tag],capture_output=True,text=True,timeout=85)
    digest = re.search(r'(?m)^Digest:\s+(sha256:[a-f0-9]{64})$',manifest.stdout)
    if manifest.returncode or not digest:
        raise ValueError(f'无法解析冻结记录指向的镜像 {tag}')
    built = build.build(stage,item,None,loc['offset'],raw,{},digest[1],cloud)
    package = stage/built['task_path']
    cfg = (package/'task.toml').read_text()
    cfg = re.sub(r'artifacts = .*', 'artifacts = [{source = '+json.dumps(item['workdir'])+
                 ', exclude = [".git","__pycache__","*.pyc",".pytest_cache","test_output"]}]',cfg,count=1)
    (package/'task.toml').write_text(cfg)
    return {'workspace':item['workdir'],'python':'python','kind':'denovo',
            'base_image':built['base_image']},package


def scicode(row, stage, redirects):
    source = row['locator']['upstream']['record']
    loc = {'offset':source['source_byte_offset'],'length':source['source_byte_length'],'sha256':source['source_row_sha256']}
    url = source['source_locator'].replace('/blob/','/resolve/')
    raw = ranged(url,loc,redirects)
    item = json.loads(raw)
    if str(item['problem_id'])!=row['instance_id']:
        raise ValueError('SciCode 源记录实例不匹配')
    import h5py
    helper = load_script('scicode_frozen_range',ROOT/'configs/batch300-diverse/evidence/a/scicode-copy-ranges.py')
    task = stage/'scicode'/row['instance_id']
    tests = task/'tests'
    tests.mkdir(parents=True,exist_ok=True)
    shutil.copytree(batch.SCICODE_TEMPLATE/'environment', task/'environment',dirs_exist_ok=True)
    shutil.copy2(batch.SCICODE_TEMPLATE/'task.toml',task/'task.toml')
    template_tests = ROOT/'tasks/batch300-diverse/scicode-17/tests'
    for name in ('test.sh','verify.py','scicode_inputs.py'):
        shutil.copy2(template_tests/name,tests/name)
    required = item['required_dependencies']
    instruction = [f'# {item["problem_name"]}',item['problem_description_main'],item['problem_io'],
                   item['problem_background_main'],'Write your complete submission to `/app/solution.py`. Implement the numbered functions with their original headers.',
                   '## Required imports','```python\n'+required+'\n```']
    spec = {'dependencies':required, 'steps':[]}
    with helper.RangeFile() as transport, h5py.File(transport,'r') as origin, h5py.File(tests/'test_data.h5','w') as numeric:
        for step in item['sub_steps']:
            group = step['step_number']
            expected = step['test_cases']
            if not re.fullmatch(r'\d+\.\d+',group) or len(origin[group])!=len(expected):
                raise ValueError(f'官方数值验收缺失或数量不符 {group}')
            origin.copy(group,numeric)
            header = step['function_header']
            instruction.extend((f'## {group}',step['step_description_prompt'],step['step_background'],
                                '```python\n'+header+'\n'+step.get('return_line','')+'\n```'))
            spec['steps'].append({'number':group,'function':ast.parse(header).body[0].name,'tests':expected})
        evidence = list(transport.evidence.values())
    (task/'instruction.md').write_text('\n\n'.join(part for part in instruction if part.strip())+'\n')
    runner.write(tests/'official-cases.json',spec)
    runner.write(task/'provenance.json',{'source_record':source,'official_fixture_ranges':evidence,
                                         'fixture_sha256':batch.native.sha(tests/'test_data.h5')})
    return {'workspace':'/app','python':'/usr/local/bin/python','kind':'scicode','base_image':batch.SCICODE_BASE,
            'base_image_id':batch.SCICODE_LOCK},task


def stage_pro(row, stage):
    benchmark_repo = ROOT.parent/'reference_bench/SWE-bench_Pro-os'
    local = row['locator']['local']
    identifier = row['instance_id']
    if not re.fullmatch(r'[A-Za-z0-9_.-]+',identifier):
        raise ValueError('官方实例标识不符合路径约定')
    revision = '66f92766bba642462d4bbe5479e83f91f9211862'
    refpath = 'v2/tasks/'+identifier
    artifacts = ('instruction.md','task.toml','environment/Dockerfile','tests/config.json','tests/parser.py',
                 'tests/run_script.sh','tests/test.sh','tests/test_patch.patch')
    pins = {}
    pinned_image = None
    if local['kind']=='harbor_task':
        original = ROOT/local['task_path']
        if batch.native.files(original)!=batch.package_manifest()[row['task_id']]['task_inputs']:
            raise ValueError('本地题包与旧冻结清单不一致')
        previous = runner.read(original/'preflight-case.json')
        if 'workspace' in previous:
            raise ValueError('本地冻结 Harbor 包已有兼容运行配置，只需恢复其原镜像')
        dockerfile = (original/'environment/Dockerfile').read_text().splitlines()[0].split()
        pinned_image = next(x for x in dockerfile[1:] if not x.startswith('--'))
    else:
        raw = batch.records(ROOT/local['path'])[local['line']-1]
        record = json.loads(raw)
        if record['instance_id']!=identifier:
            raise ValueError('冻结的项目记录行与实例 ID 不符')
        source = record['source']
        if source['revision']!=revision or source['path']!=refpath:
            raise ValueError('冻结的官方源定位不一致')
        pins = source['file_sha256']
    files = {}
    for relative in artifacts:
        raw = subprocess.check_output(['git','-C',str(benchmark_repo),'show',f'{revision}:{refpath}/{relative}'])
        if relative in pins and batch.checksum(raw)!=pins[relative]:
            raise ValueError('官方文件指纹不符 '+relative)
        files[relative] = raw
    cfg = __import__('tomllib').loads(files['task.toml'].decode())
    ref = cfg['environment']['docker_image']
    if pinned_image and pinned_image.split('@')[0]!=ref:
        raise ValueError('原包和官方镜像引用不一致')
    if not pinned_image:
        process = subprocess.run(['docker','buildx','imagetools','inspect',ref],capture_output=True,text=True,timeout=85)
        match = re.search(r'(?m)^Digest:\s+(sha256:[a-f0-9]{64})$',process.stdout)
        if process.returncode or not match:
            raise ValueError('无法锁定官方镜像 '+ref)
        pinned_image = ref.split('@')[0]+'@'+match[1]
    target = stage/'pro'/batch.key_for(row['pool_id'])
    case = batch.native.make_common(target,identifier,'/app',pinned_image,python='python3',platform='linux/amd64',
                                    kind='official-pro',reference=False,timeout=1200)
    for name, raw in files.items():
        if name=='instruction.md' or name.startswith('tests/'):
            (target/name).write_bytes(raw)
    (target/'environment/Dockerfile').write_text(
        f'FROM {pinned_image}\nUSER root\n'
        'RUN rm -rf /tests /solution /root/.cache && mkdir -p /tmp/home && chown -R 1000:1000 /app /tmp/home\n'
        'ENV HOME=/tmp/home PYTHONDONTWRITEBYTECODE=1\nWORKDIR /app\nUSER 1000:1000\n')
    runner.write(target/'provenance.json',{'source_revision':revision,'source_path':refpath,
        'original_file_fingerprints':{k:batch.checksum(v) for k,v in files.items()},
        'adaptation':'Offline native Harbor package. Each original scoring script and test file is preserved.'})
    return case,target


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--cloud-git',type=Path,required=True)
    cli.add_argument('--pull-staged',action='store_true')
    cli.add_argument('--only',choices=('denovo','scicode','cloud-index','pro'))
    args = cli.parse_args()
    rows = [json.loads(line) for line in batch.records(batch.OUT/'pending.jsonl.gz')]
    stage = batch.OUT/'stage'
    stage.mkdir(exist_ok=True)
    recovered = stage/'prepared'
    recovered.mkdir(exist_ok=True)
    wanted = defaultdict(set)
    for row in rows:
        local = row['locator']['local']
        if local['kind']=='cloud_git_jsonl_record':
            wanted[local['revision'],local['path']].add(local['line'])
    cache = {}
    redirects = {}
    for row in rows:
        pool_id = row['pool_id']
        loc = row['locator']['local']
        receipt = recovered/(batch.key_for(pool_id)+'.json')
        if receipt.exists() and runner.read(receipt).get('package_path'):
            if args.pull_staged and loc['kind']=='cloud_git_jsonl_record' and row['benchmark']=='DeNovoSWE':
                pulled = runner.read(receipt)
                path = ROOT/pulled['package_path']
                case = runner.read(path/'preflight-case.json')
                if not batch.inspect_image(case['base_image']):
                    log = recovered/(batch.key_for(pool_id)+'.pull.log')
                    try:
                        with log.open('w') as output:
                            process = subprocess.run(['docker','pull','--platform','linux/amd64',case['base_image']],
                                                 stdout=output,stderr=subprocess.STDOUT,timeout=150)
                    except subprocess.TimeoutExpired:
                        print(pool_id,'image pull timed out',flush=True)
                    else:
                        print(pool_id,'image ready' if not process.returncode else 'image pull failed',flush=True)
            continue
        result = {'pool_id':pool_id}
        try:
            if args.only=='pro':
                if row['benchmark']!='SWE-bench Pro V2':
                    continue
                case,task = stage_pro(row,stage)
            elif loc['kind']=='cloud_git_jsonl_record' and args.only!='scicode':
                key = loc['revision'],loc['path']
                if key not in cache:
                    cache[key] = batch.git_rows(args.cloud_git,*key,wanted[key])
                line = cache[key][loc['line']]
                cloud = json.loads(line)
                if cloud['task_id']!=row['task_id']:
                    raise ValueError('固定提交中的行与 pool_id 不符')
                result['record_sha256']=batch.checksum(line.rstrip(b'\r\n'))
                if row['benchmark']=='DeNovoSWE' and args.only!='cloud-index':
                    case,task = denovo(row,cloud,stage,redirects)
                else:
                    raise ValueError('固定提交行已校验，仍需恢复冻结源码、环境和原始独立验收器')
            elif row['benchmark']=='SciCode' and loc['kind']=='project_jsonl_record' and args.only in (None,'scicode'):
                case,task = scicode(row,stage,redirects)
            else:
                continue
            runner.write(task/'preflight-case.json',case)
            result['package_path']=str(task.relative_to(ROOT))
            result['package_files']=batch.native.files(task)
        except (ValueError,KeyError,OSError,AssertionError,subprocess.SubprocessError) as error:
            result['missing'] = str(error) or type(error).__name__
        runner.write(receipt,result)
        print(pool_id,'package_staged' if result.get('package_path') else result.get('missing'),flush=True)


if __name__=='__main__':
    main()
