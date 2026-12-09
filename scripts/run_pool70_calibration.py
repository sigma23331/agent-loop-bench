"""Prepare, preflight and run the separately frozen 70-task calibration cohort."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
import argparse
import asyncio
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import batch50_native as native
from scripts import run_multimodel as runner

SOURCE = Path('/Users/sigma2331/Documents/ChatGPT/多Agent BenchMark/pool1500')
SHA = '8a2daecb16db0ac22203c84eea20a28367e5a8ce6ac9163134be808651fef406'
OUT = ROOT / 'runs/20261209-pool70-deepseek'
CONFIG = ROOT / 'configs/experiments/multimodel/deepseek50-new-20261207.json'
SCICODE_BASE = 'agent-loop-batch100-deps:scicode-cpu'
SCICODE_LOCK = 'sha256:1551134a2c6403c8da34d314fd2b35f6d60e91b2edd0d1c6131d9825c81ec005'
SCICODE_TEMPLATE = ROOT / 'tasks/batch100/scicode-23'
RECOVERABLE = {'interrupted', 'infrastructure_error', 'provider_error', 'controller_error', 'scorer_error', 'scorer_timeout'}
MODEL_ID = 'deepseek-v4-1-flash-261017'
FAULTS = RECOVERABLE | {'timeout','model_identity_mismatch','budget_or_freeze_invariant_failed','preflight_failed','unverified_image'}


def checksum(value):
    return hashlib.sha256(value).hexdigest()


def records(path):
    with gzip.open(path, 'rb') if path.suffix == '.gz' else path.open('rb') as stream:
        return [line for line in stream if line.strip()]


def freeze():
    OUT.mkdir(exist_ok=True)
    for name in ('pending.jsonl.gz', 'pending.md', 'history.jsonl.gz'):
        source = SOURCE / name
        target = OUT / name
        if target.exists():
            if source.is_file() and native.sha(target) != native.sha(source):
                raise ValueError(f'Frozen input changed: {name}')
        else:
            shutil.copy2(source, target)
    target = OUT / 'pending.jsonl.gz'
    if native.sha(target) != SHA:
        raise ValueError('Frozen queue SHA-256 mismatch')
    rows = [json.loads(line) for line in records(target)]
    if len(rows) != 70 or len({r['pool_id'] for r in rows}) != 70:
        raise ValueError('Expected 70 unique pool_id values')
    return rows


def key_for(pool_id):
    return 'pool-' + checksum(pool_id.encode())[:24]


def inspect_image(ref):
    value = native.docker('image', 'inspect', '--format', '{{.Id}}', ref, check=False)
    return value.stdout.decode().strip() if value.returncode == 0 else None


def package_manifest():
    return {r['task_id']:r for size in ('batch50','batch100','batch300-diverse')
            for r in runner.read(ROOT / f'configs/{size}/final-manifest.json')['tasks']}


def prepare_local(row, locked, dest):
    locator = row['locator']['local']
    task = ROOT / locator['task_path']
    original = native.files(task)
    if original != locked['task_inputs']:
        raise ValueError('现成 Harbor 包文件与原冻结清单不一致')
    meta = runner.read(task/'preflight-case.json')
    original_image = (task/'environment/Dockerfile').read_text().splitlines()[0].split()
    ref = next(name for name in original_image[1:] if not name.startswith('--'))
    provenance = runner.read(task/'provenance.json')
    expected = locked.get('base_image_id') or meta.get('base_image_id') or provenance.get('base_image_id')
    if row['benchmark'] == 'SciCode' and 'workspace' not in meta:
        if not dest.exists():
            dest.mkdir(parents=True)
            shutil.copytree(task/'tests', dest/'tests')
            shutil.copytree(SCICODE_TEMPLATE/'environment', dest/'environment')
            shutil.copy2(task/'instruction.md', dest/'instruction.md')
            shutil.copy2(SCICODE_TEMPLATE/'task.toml', dest/'task.toml')
            runner.write(dest/'provenance.json', {'original_hashes': original,
                'adaptation': 'Reuse locked SciCode CPU image with same numerical dependency versions and original verifier.'})
            runner.write(dest/'preflight-case.json', {'workspace': '/app', 'python': '/usr/local/bin/python',
                'kind': 'scicode', 'base_image': SCICODE_BASE, 'base_image_id': SCICODE_LOCK})
        task, ref, expected = dest, SCICODE_BASE, SCICODE_LOCK
    elif row['benchmark'] == 'DeNovoSWE' and 'workspace' not in meta:
        if not dest.exists():
            shutil.copytree(task, dest, ignore=shutil.ignore_patterns('solution'))
            spec = runner.read(dest/'tests/verifier-spec.json')
            cfg = (dest/'task.toml').read_text()
            cfg = re.sub(r'artifacts = .*', 'artifacts = [{source = '+json.dumps(spec['workspace'])+
                         ', exclude = [".git","__pycache__","*.pyc",".pytest_cache","test_output"]}]', cfg, count=1)
            (dest/'task.toml').write_text(cfg)
            runner.write(dest/'preflight-case.json', {**meta, 'workspace':spec['workspace'],
                'python':'python','kind':'denovo','base_image':ref})
        task = dest
    elif 'workspace' not in meta:
        raise ValueError(f'仅静态验收，原包采用补丁交接或独立 verifier 镜像，运行适配尚未验证。起点 {ref}')
    if not inspect_image(ref):
        raise ValueError(f'缺少本机镜像 {ref}')
    if expected and inspect_image(ref) != expected:
        raise ValueError('本机镜像与原冻结内容指纹不一致')
    computed = native.files(task)
    return {'id':key_for(row['pool_id']), 'pool_id':row['pool_id'], 'task_id':row['task_id'],
        'task_path':str(task.relative_to(ROOT)), 'task_file_sha256':computed, 'package_sha256':runner.digest(computed),
        'instruction_sha256':computed['instruction.md'], 'frozen_base_image_id':inspect_image(ref),
        'historical_agent_image_id':runner.UNKNOWN, 'source_fingerprints':original,
        'source_image_ref':ref}


def prepare_staged(row, material):
    task = ROOT / material['package_path']
    computed = native.files(task)
    if computed != material['package_files']:
        raise ValueError('恢复题包与冻结指纹不一致')
    case = runner.read(task/'preflight-case.json')
    ref = case['base_image']
    image = inspect_image(ref)
    if not image:
        raise ValueError(f'已恢复题面和原验收器，缺少本机镜像 {ref}')
    if case.get('base_image_id') and case['base_image_id']!=image:
        raise ValueError('恢复题包依赖镜像与冻结指纹不一致')
    return {'id':key_for(row['pool_id']),'pool_id':row['pool_id'],'task_id':row['task_id'],
            'task_path':str(task.relative_to(ROOT)),'task_file_sha256':computed,'package_sha256':runner.digest(computed),
            'instruction_sha256':computed['instruction.md'],'frozen_base_image_id':image,
            'historical_agent_image_id':runner.UNKNOWN,'source_image_ref':ref}


def git_rows(directory, revision, path, wanted):
    args = ['git','-C',str(directory),'show',f'{revision}:{path}']
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        found = {}
        for number, line in enumerate(proc.stdout, 1):
            if number in wanted:
                found[number] = line
        if proc.wait() or found.keys() != wanted:
            raise ValueError(f'无法读取固定提交 {revision} 中的全部指定行 {path}')
        return found


def prepare(rows, cloud):
    manifests = package_manifest()
    cache = {}
    cloud_expected = defaultdict(set)
    if cloud:
        for row in rows:
            loc = row['locator']['local']
            if loc['kind'] == 'cloud_git_jsonl_record':
                cloud_expected[loc['revision'], loc['path']].add(loc['line'])
    evidence = []
    for row in rows:
        loc = row['locator']['local']
        result = {'pool_id':row['pool_id'], 'locator':row['locator'], 'benchmark':row['benchmark'],
                  'state':'material_blocked'}
        try:
            if loc['kind'] == 'project_jsonl_record':
                name = ('local',loc['path'])
                if name not in cache:
                    cache[name] = dict(enumerate(records(ROOT/loc['path']),1))
                line = cache[name][loc['line']]
                record = json.loads(line)
                if record.get('task_id') != row['task_id'] and record.get('instance_id') != row['instance_id']:
                    raise ValueError('冻结记录行的任务标识不符')
                prompt = record.get(loc['target_field'])
                if not isinstance(prompt,str) or checksum(prompt.encode()) != record.get('instruction_sha256'):
                    raise ValueError('记录中的题面指纹不一致')
                result.update(record_sha256=checksum(line.rstrip(b'\r\n')),
                              recovered_instruction_sha256=checksum(prompt.encode()))
            receipt = OUT/'stage/prepared'/(key_for(row['pool_id'])+'.json')
            staged = runner.read(receipt) if receipt.is_file() else {}
            if staged.get('package_path'):
                result.update({k:v for k,v in staged.items() if k in ('record_sha256','missing')})
                result.update(task=prepare_staged(row,staged),state='preflight_pending')
            elif loc['kind'] == 'harbor_task':
                result.update(task=prepare_local(row, manifests[row['task_id']], OUT/'packages'/key_for(row['pool_id'])),
                              state='preflight_pending')
            elif staged:
                result.update({k:v for k,v in staged.items() if k in ('record_sha256','missing')})
            else:
                cache_key = (loc.get('revision'), loc['path'])
                if cache_key not in cache:
                    if loc['kind'] == 'project_jsonl_record':
                        cache[cache_key] = dict(enumerate(records(ROOT/loc['path']),1))
                    elif cloud:
                        cache[cache_key] = git_rows(cloud, *cache_key, cloud_expected[cache_key])
                    else:
                        raise ValueError(f'固定提交记录尚未取到 {loc["revision"]}:{loc["path"]}#{loc["line"]}')
                raw = cache[cache_key][loc['line']]
                item = json.loads(raw)
                result['record_sha256'] = checksum(raw.rstrip(b'\r\n'))
                if loc['kind'] == 'project_jsonl_record':
                    expected = loc.get('key',row['task_id'])
                    if item.get('task_id') != expected and item.get('instance_id') != row['instance_id']:
                        raise ValueError('冻结记录行的任务标识不符')
                    prompt = item.get(loc['target_field'])
                    if isinstance(prompt,str) and item.get('instruction_sha256') and checksum(prompt.encode()) != item['instruction_sha256']:
                        raise ValueError('记录中的题面指纹不一致')
                else:
                    item = item[loc['target_field']]
                    prompt = item if isinstance(item,str) else item.get('instruction')
                if isinstance(prompt,str):
                    result['recovered_instruction_sha256'] = checksum(prompt.encode())
                result['missing'] = '记录已定位。固定起点、依赖镜像和独立验收器尚未一同恢复并验收。'
        except (ValueError, KeyError, OSError, IndexError) as error:
            result['missing'] = str(error)
            if '镜像' in str(error):
                result['state'] = 'unverified_image'
        evidence.append(result)
    runner.write(OUT/'materials.json', evidence)
    return evidence


def plans(tasks, mode):
    config = runner.read(CONFIG)
    config.pop('task_file')
    config['tasks'] = [t['id'] for t in tasks]
    args = SimpleNamespace(tasks=config['tasks'], task_file=None, model=None, mode=mode,
                           allow_http_base_url=config['models'][0]['base_url'])
    return runner.make_plan(args,{t['id']:t for t in tasks},config,OUT)


def request_count(attempt):
    path = attempt/'controller/requests.jsonl'
    if not path.exists():
        return 0
    with path.open() as stream:
        return sum(r.get('event')=='forwarded' and r.get('generation') is True
                   for line in stream if line.endswith('\n') for r in [json.loads(line)])


def attempts_for(pool_id):
    return sorted((OUT/'deepseek'/key_for(pool_id)/'repeat-001').glob('attempt-*'))


def total_requests(rows):
    return sum(request_count(p) for row in rows for p in attempts_for(row['pool_id']))


def attempt_valid(summary):
    return summary.get('state') == 'completed' and summary.get('score_status') in {'passed','model_assertion_failed'}


def outcome_rows(rows, materials):
    from src.messages_route import UNKNOWN
    prepared = {r['pool_id']:r for r in materials}
    for row in rows:
        pool_id = row['pool_id']
        material = prepared.get(pool_id,{})
        readings = []
        for path in attempts_for(pool_id):
            summary = runner.read(path/'summary.json') if (path/'summary.json').exists() else {}
            readings.append((path,summary,request_count(path)))
        chosen = next((x for x in readings if attempt_valid(x[1])),readings[-1] if readings else None)
        s = chosen[1] if chosen else {}
        evidence = None
        if chosen and not s:
            state = 'interrupted'
        elif s:
            state = s.get('score_status') if attempt_valid(s) else s.get('end_reason')
        else:
            state = material.get('state','pending')
            control = OUT/'control'/key_for(pool_id)/'receipt.json'
            if control.exists():
                prepared_control = runner.read(control)
                state = prepared_control['status']
                if state == 'preflight_failed':
                    evidence = prepared_control['result'].get('execution_error') or prepared_control['result'].get('trial_result')
                else:
                    evidence = None
            else:
                evidence = None
        if chosen:
            verifier = next(iter(chosen[0].glob('jobs/*/*/verifier')),None)
            evidence = str(verifier) if verifier else s.get('trial_result')
        if not evidence and chosen:
            evidence = str(chosen[0])
        yield {'pool_id':pool_id,'benchmark':row['benchmark'],'returned_model':s.get('returned_model',UNKNOWN),
               'status':state,'passed':s.get('score_status')=='passed' if attempt_valid(s) else None,
               'reward':s.get('harbor_reward'),'requests':sum(x[2] for x in readings),
               'score_evidence':evidence,'material_type':row['locator']['local']['kind'],
               'blocked_reason':(material.get('missing') or s.get('execution_error') or s.get('scorer_error_detail')) if not attempt_valid(s) else None,
               'weight_ratio':row['weight_ratio_within_unobserved'],
               'attempts':[str(x[0].relative_to(OUT)) for x in readings]}


def markdown(records_):
    sources = defaultdict(list)
    for row in records_:
        sources[row['benchmark']].append(row)
    past = defaultdict(list)
    for line in records(OUT/'history.jsonl.gz'):
        row = json.loads(line)
        if row['calibration_eligible']:
            past[row['benchmark']].append(row)
    fixed = {'FeatureBench V1.1':'较难，易档缺证据','NL2RepoBench':'较难，覆盖三个静态档','LongCLI-Bench':'较易，难档覆盖偏低'}
    num_scored = sum(row['passed'] is not None for row in records_)
    num_passed = sum(row['passed'] is True for row in records_)
    lines = ['# 70 题难度标测','',
             f'计划 {len(records_)} 题，{num_scored} 题有效评分，{num_passed} 题通过。生成请求 {sum(r["requests"] for r in records_)}/3500。'
             '模型为 DeepSeek V4.1 Flash，Harbor 0.26.0，串行，每题最多 50 次生成请求。正式验收试跑计入本批。',
             '', '| 题源 | 计划 | 有效 | 通过 | 故障 | 待跑／材料阻塞 | pass@1 | 有效样本加权 pass@1 |','| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for source, items in sorted(sources.items()):
        valid = [r for r in items if r['passed'] is not None]
        weights = sum((Fraction(*r['weight_ratio']) for r in valid), Fraction(0))
        successes = sum(r['passed'] for r in valid)
        weighted = sum((Fraction(*r['weight_ratio']) for r in valid if r['passed']), Fraction(0))
        rate = f'{float(weighted/weights):.1%}' if weights else '未知'
        faults = sum(r['status'] in FAULTS for r in items)
        observed = f'{successes/len(valid):.1%}' if valid else '未知'
        lines.append(f'| {source} | {len(items)} | {len(valid)} | {successes} | {faults} | {len(items)-len(valid)-faults} | {observed} | {rate} |')
    lines += ['', '加权列仅描述已评分的有效样本。缺材料和故障另列。权重为冻结清单两阶段权重。', '',
              '## 历史对照', '', '| 题源 | 同版通过／有效 | 其他版本通过／有效 | 历史粗标 |',
              '| --- | ---: | ---: | --- |']
    for source, history in sorted(past.items()):
        groups = [[r for r in history if (r.get('cohort')=='current')==same] for same in (True,False)]
        values = [f'{sum(r["reward"]==1 for r in g)}/{len(g)}' if g else '—' for g in groups]
        lines.append(f'| {source} | {values[0]} | {values[1]} | {fixed.get(source,"单列历史协议")} |')
    quota_path = OUT/'quota.json'
    pause_path = OUT/'pause.json'
    if quota_path.exists():
        quota = runner.read(quota_path)
        lines += ['', f'共享网关最近一次可用额度为 {quota["total_available"]:,} 个额度单位。']
    if pause_path.exists():
        paused = runner.read(pause_path)
        detail = f'，网关返回 HTTP {paused["terminal_http_status"]}' if paused.get('terminal_http_status') else ''
        lines += ['', f'批次暂停原因为 `{paused["reason"]}`{detail}。']
    disk_file = OUT/'disk-final.json'
    if disk_file.exists():
        latest = runner.read(disk_file)
        initial = runner.read(OUT/'disk-baseline.json')
        lines += ['', f'实验目录磁盘分配由 {initial["run_allocated_bytes"]/2**20:.2f} MiB 增至 {latest["run_allocated_bytes"]/2**20:.2f} MiB。']
    lines += ['', '## 阻塞题', '', '| pool_id | 状态 | 证据或所缺材料 |','| --- | --- | --- |']
    for row in records_:
        if row['passed'] is None:
            reason = (row['blocked_reason'] or row['score_evidence'] or '尚无有效结果').replace('|','\\|').replace('\n',' ')
            lines.append(f'| {row["pool_id"]} | {row["status"]} | {reason} |')
    return '\n'.join(lines)+'\n'


def report(rows, materials):
    values = list(outcome_rows(rows,materials))
    pending = OUT/'results.jsonl.tmp'
    pending.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in values))
    pending.replace(OUT/'results.jsonl')
    pending = OUT/'report.md.tmp'
    pending.write_text(markdown(values))
    pending.replace(OUT/'report.md')
    return values


def save_control(task, result):
    control = OUT/'control'/task['id']
    env = result.get('environment', {})
    passed = (env.get('submission_frozen') and env.get('separate_verification') and
              env.get('hidden_tests_and_solution_absent') and result.get('controller',{}).get('probe_passed')
              and result.get('harbor_reward') == 0 and result.get('score_status') == 'model_assertion_failed')
    receipt = {'status':'ready' if passed else 'preflight_failed', 'pool_id':task['pool_id'],
               'package_sha256':task['package_sha256'], 'result':result}
    runner.write(control/'receipt.json', receipt)
    return passed


async def preflight(tasks):
    from src.multimodel_trial import launch, ready
    plan = plans(tasks,'probe')
    ready(plan,{plan['models'][0]['id']})
    for task in tasks:
        dest = OUT/'control'/task['id']
        receipt = dest/'receipt.json'
        if receipt.is_file() and runner.read(receipt)['status']=='ready':
            continue
        dest.mkdir(parents=True,exist_ok=True)
        attempt = dest/f'control-{len(list(dest.glob("control-*")))+1:03d}'
        attempt.mkdir()
        result = await launch({**plan,'budget':1},plan['models'][0],task,attempt)
        print(task['pool_id'], 'ready' if save_control(task,result) else 'preflight_failed',flush=True)


def freeze_plan(tasks):
    plan = plans(tasks,'real')
    plan.update(queue_sha256=SHA,planned_pool_ids=70,hard_generation_cap=3500)
    path = OUT/'plan.json'
    if path.exists():
        old = runner.read(path)
        original = {task['pool_id']:task for task in old.pop('tasks')}
        if old != {k:v for k,v in plan.items() if k!='tasks'} or any(
            t['pool_id'] in original and t!=original[t['pool_id']] for t in tasks
        ):
            raise ValueError('参数或已锁题包发生变化')
        plan['tasks'] = list((original | {t['pool_id']:t for t in tasks}).values())
    runner.write(path,plan)
    return plan


async def run(rows, materials, tasks, pilot):
    from scripts.check_deepseek33_ready import balance
    from src.multimodel_trial import launch, ready

    plan = freeze_plan(tasks)
    ready(plan, {plan['models'][0]['id']})
    pilot_file = OUT/'pilot.json'
    if pilot_file.is_file():
        expected = runner.read(pilot_file)
    else:
        if not pilot:
            raise ValueError('需要先执行同批正式验收试跑')
        preferred = []
        family = set()
        for task in tasks:
            material = next(m for m in materials if m['pool_id']==task['pool_id'])
            group = material['locator']['local']['kind'], material['benchmark']
            if group not in family:
                preferred.append(task)
                family.add(group)
        expected = {'tasks':[t['pool_id'] for t in preferred[:3]], 'accepted':False}
        runner.write(pilot_file,expected)
    if not pilot and not expected['accepted']:
        raise ValueError('试跑尚未通过链路验收')
    for task in tasks:
        if pilot and task['pool_id'] not in expected['tasks']:
            continue
        prior = attempts_for(task['pool_id'])
        summaries = [runner.read(p/'summary.json') if (p/'summary.json').exists() else
                     {'state':'interrupted','end_reason':'interrupted'} for p in prior]
        if any(attempt_valid(s) for s in summaries):
            continue
        if summaries and (len(summaries)>=2 or summaries[-1]['end_reason'] not in RECOVERABLE):
            continue
        left = min(50 - sum(request_count(p) for p in prior),3500 - total_requests(rows))
        if left <= 0:
            continue
        try:
            quota = balance()
        except (OSError, ValueError, KeyError) as error:
            runner.write(OUT/'pause.json',{'reason':'quota_check_unavailable','detail':str(error),
                                          'requests':total_requests(rows)})
            return
        runner.write(OUT/'quota.json',{**quota,'checked_at':datetime.now(timezone.utc).isoformat()})
        if quota['total_available']<=0:
            runner.write(OUT/'pause.json',{'reason':'quota_exhausted','quota':quota,'requests':total_requests(rows)})
            report(rows,materials)
            return
        updated = False

        async def audited_launch(params, model, row, dest):
            nonlocal updated
            worker = asyncio.create_task(launch(params,model,row,dest))
            log_path = dest/'controller'/'requests.jsonl'
            quota_rejected = False
            while not worker.done():
                await asyncio.wait({worker},timeout=0.5)
                if not quota_rejected and log_path.is_file():
                    with log_path.open() as log:
                        quota_rejected = any(event.get('event')=='upstream_response' and event.get('status')==402
                                             for line in log if line.endswith('\n') for event in [json.loads(line)])
                    if quota_rejected:
                        (dest/'interrupt-requested').touch()
            result = await worker
            task_case = runner.read(ROOT / row['task_path'] / 'preflight-case.json')
            for score in (dest/'jobs').glob('*/*/verifier/report.json'):
                verifier = runner.read(score)
                if task_case['kind']=='denovo' and verifier.get('status') not in ('scored','empty_submission'):
                    result.update(state='failed',end_reason='scorer_error',score_status='scorer_error',
                                  scorer_error_detail=verifier.get('status','missing_denovo_verifier_status'))
            if result['returned_model'] not in (runner.UNKNOWN, MODEL_ID):
                result.update(state='failed',end_reason='model_identity_mismatch')
            item = result.get('terminal_provider_error') or {}
            if quota_rejected or item.get('http_status')==402:
                result.update(state='failed',end_reason='provider_error',
                              terminal_provider_error={'http_status':402,'kind':'quota_exhausted'})
            updated = True
            return result

        stop = await runner.schedule({**plan,'tasks':[task],'budget':left},audited_launch,retry_failed=bool(prior))
        if not updated:
            runner.write(OUT/'pause.json',{'reason':'interrupted_or_resource_guard','requests':total_requests(rows)})
            return
        newest = runner.read(attempts_for(task['pool_id'])[-1]/'summary.json')
        http_status = (newest.get('terminal_provider_error') or {}).get('http_status')
        try:
            remaining = balance()
        except (OSError, ValueError, KeyError):
            remaining = None
        if remaining is not None:
            runner.write(OUT/'quota.json',{**remaining,'checked_at':datetime.now(timezone.utc).isoformat()})
        quota_empty = http_status==402 or (remaining is not None and remaining['total_available']<=0)
        should_pause = quota_empty or remaining is None or newest['end_reason'] in {'provider_error','model_identity_mismatch'} or stop
        if should_pause:
            reason = 'quota_exhausted' if quota_empty else 'quota_check_unavailable' if remaining is None else newest['end_reason']
            runner.write(OUT/'pause.json',{'reason':reason,'quota':remaining,'requests':total_requests(rows)})
        report(rows,materials)
        if should_pause:
            return
    if pilot:
        summaries = [runner.read(p/'summary.json') for p_id in expected['tasks'] for p in attempts_for(p_id)
                     if (p/'summary.json').exists()]
        passed = {s['task'] for s in summaries if attempt_valid(s) and s['tool_feedback_responses']>0
                  and s['returned_model']==MODEL_ID and s['environment']['separate_verification']
                  and s['environment']['submission_frozen'] and s['environment']['hidden_tests_and_solution_absent']}
        expected['accepted'] = passed == {key_for(pid) for pid in expected['tasks']}
        runner.write(pilot_file,expected)
    runner.write(OUT/'disk-final.json',disk())


def disk():
    usage = shutil.disk_usage(OUT)
    used = subprocess.check_output(['du','-sk',str(OUT)], text=True).split()[0]
    return {'host_free_bytes':usage.free,'run_allocated_bytes':int(used)*1024}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('mode',choices=('prepare','preview','preflight','pilot','run','report'))
    cli.add_argument('--cloud-git',type=Path)
    cli.add_argument('--id',action='append')
    args = cli.parse_args()
    rows = freeze()
    known_ids = {r['pool_id'] for r in rows}
    if args.id and not set(args.id)<=known_ids:
        cli.error('Expected IDs from the 70-task queue')
    with runner.experiment_lock(OUT):
        if not (OUT/'disk-baseline.json').exists():
            runner.write(OUT/'disk-baseline.json',disk())
        materials = prepare(rows,args.cloud_git) if args.mode=='prepare' else runner.read(OUT/'materials.json')
        candidates = [r['task'] for r in materials if r.get('task') and (not args.id or r['pool_id'] in args.id)]
        ready_tasks = [t for t in candidates if (OUT/'control'/t['id']/'receipt.json').exists()
                       and (receipt := runner.read(OUT/'control'/t['id']/'receipt.json'))['status']=='ready'
                       and receipt['package_sha256']==t['package_sha256']]
        preview = {'model':runner.read(CONFIG)['models'][0]['model'],'planned':len(rows),'max_requests_per_task':50,
                   'max_requests_total':3500, 'requests_already_made':total_requests(rows), 'output':str(OUT),
                   'prepared':[t['pool_id'] for t in candidates], 'preflight_passed':[t['pool_id'] for t in ready_tasks]}
        runner.write(OUT/'preview.json',preview)
        print(runner.dump(preview),flush=True)
        if args.mode=='preflight' and candidates:
            asyncio.run(preflight(candidates))
        if args.mode in ('pilot','run'):
            if not ready_tasks:
                cli.error('没有通过预检的题')
            asyncio.run(run(rows,materials,ready_tasks,args.mode=='pilot'))
        report(rows,materials)


if __name__=='__main__':
    main()
