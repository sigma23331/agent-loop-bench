#!/usr/bin/env python3
"""Select and package public Harbor maintenance tasks without executing them."""
import argparse
import ast
import collections
import gzip
import hashlib
import itertools
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import tarfile
import tomllib

HOME = Path('/Users/sigma2331/Desktop/代码')
ROOT = HOME / 'agent-loop-bench'
REF = HOME / 'reference_bench'
PRO = REF / 'SWE-bench_Pro-os/v2'
LONG = REF / 'longcli-bench/tasks_long_cli'
CLOUD = Path('/private/tmp/diverse-cloud-1000/production')
PRO_CATEGORIES = {
    'nodebb/nodebb': '产品与业务应用', 'ansible/ansible': '系统操作与执行控制',
    'element-hq/element-web': '产品与业务应用', 'flipt-io/flipt': '数据结构、校验与配置',
    'internetarchive/openlibrary': '数据访问与存储', 'navidrome/navidrome': '产品与业务应用',
    'protonmail/webclients': '产品与业务应用', 'qutebrowser/qutebrowser': '应用规则与网络接口',
    'tutao/tutanota': '产品与业务应用',
}
RISK = re.compile(r'\b(?:CVE[- ]?\d+|vulnerabilit\w*|exploit\w*|path traversal|arbitrary (?:file|code|command)|remote code execution|xss|ssrf|csrf|injection|bypass|malware|ssh private key|privilege escalation|credentials? leak|denial of service|reDoS|weapon\w*|pathogen\w*)\b', re.I)
SECURITY_PATH = re.compile(r'(?:^|[/_.-])(?:auth|oauth|authenticator|security|crypto|permissions?|login|token|cve|ssl|tls|firewall|iptables|certificates?|sso)(?:[/_.-]|$)', re.I)
SKIP = {'.git', '.DS_Store', '__pycache__', '.pytest_cache', 'node_modules', '.venv', 'build', 'cmake-build-debug'}
PRO_LIMIT = 54


def sha(data):
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def git(path, *args):
    return subprocess.check_output(['git', '-C', str(path), *args], text=True).strip()


def hash_files(root):
    return {str(p.relative_to(root)): sha(p.read_bytes()) for p in sorted(root.rglob('*'))
            if p.is_file() and not p.is_symlink() and not any(f in SKIP for f in p.relative_to(root).parts)}


def repo_keys(name):
    return {re.sub(r'[^a-z0-9]', '', s.casefold()) for s in (name, name.rsplit('/', 1)[-1])}


def context():
    cloud = [json.loads(line) for path in sorted(CLOUD.glob('batch-??.jsonl')) for line in path.read_text().splitlines()]
    old = read(ROOT / 'configs/batch100/combined-index.json')['tasks']
    assert len(cloud) == 1000 and len(old) == 100
    overlaps = set()
    for row in cloud:
        overlaps.update(repo_keys(row['repo']))
        if row['source'] == 'S':
            prefix = re.split(r'\.[0-9a-f]{8}\.', row['task_id'], maxsplit=1)[0].replace('__', '/', 1)
            overlaps.update(repo_keys(prefix))
    old_files = set()
    for row in old:
        base = ROOT / row['task_path']
        for p in (base / 'instruction.md', base / 'tests/test_patch.patch', base / 'solution/gold_patch.diff'):
            if p.is_file() and p.stat().st_size:
                old_files.add(sha(p.read_bytes()))
    return (cloud, old, overlaps, old_files)


def patch_paths(patch):
    return sorted(set(re.findall(r'^\+\+\+ b/(\S+)$', patch, re.M)))


def clean_goal(text):
    for line in text.splitlines():
        value = re.sub(r'^\s*(?:#+|\*\*)\s*', '', line).strip(' *')
        if (not value or len(value) < 14 or re.fullmatch(r'</?[^>]+>',value) or value.lower().startswith(('a code repository is available',
                'your task is to implement', 'please read the code', '[github release]'))
                or value.lower() in {'problem statement', 'description', 'requirements', 'pull request description'}):
            continue
        return value[:240]
    return text.strip()[:240]


def listify(value):
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return ast.literal_eval(value)


def select_pro(old, overlaps, old_files, reserve_repo):
    old_ids = {r['instance_id'].removeprefix('instance_') for r in old}
    published = dict((line.split()[1], line.split()[0]) for line in (PRO / 'SHA256SUMS').read_text().splitlines() if line.strip())
    hard51 = set((PRO / 'hard51_ids.txt').read_text().split())
    groups = collections.defaultdict(list)
    train = []
    excluded = collections.Counter()
    for p in sorted((PRO / 'tasks').iterdir()):
        name = p.name
        match = re.fullmatch(r'instance_(.+?)__([^/]+?)-([0-9a-f]{40})(?:-v(?:nan|[0-9a-f]{40}))?', name)
        if not match:
            excluded['unrecognized instance'] += 1
            continue
        repo = f'{match[1]}/{match[2]}'.casefold()
        if repo not in PRO_CATEGORIES or repository_overlap(repo, overlaps) or name.removeprefix('instance_') in old_ids:
            excluded['repository risk/training family or frozen duplicate'] += 1
            continue
        paths = ('instruction.md', 'task.toml', 'environment/Dockerfile', 'solution/gold_patch.diff', 'solution/solve.sh',
                 'tests/test_patch.patch', 'tests/test.sh', 'tests/config.json', 'tests/parser.py', 'tests/run_script.sh')
        if any(not (p / f).is_file() or (p / f).is_symlink() for f in paths):
            excluded['missing source package assets'] += 1
            continue
        files = {f: sha((p/f).read_bytes()) for f in paths}
        if any(v != published.get(f'tasks/{name}/{f}') for f,v in files.items()):
            excluded['publisher checksum mismatch'] += 1
            continue
        if any(files[f] in old_files for f in ('instruction.md','solution/gold_patch.diff','tests/test_patch.patch')):
            excluded['same frozen prompt or patch'] += 1
            continue
        prompt = (p/'instruction.md').read_text()
        gold = (p/'solution/gold_patch.diff').read_text()
        modified = patch_paths(gold)
        if (not modified or RISK.search(prompt) or any(SECURITY_PATH.search(path) for path in modified)):
            excluded['security-sensitive objective or changed module'] += 1
            continue
        original = tomllib.loads((p/'task.toml').read_text())
        cfg = read(p/'tests/config.json')
        f2p=listify(cfg['fail_to_pass'])
        p2p=listify(cfg['pass_to_pass'])
        if not f2p:
            excluded['no confirmed F2P evidence'] += 1
            continue
        edited = sum(l.startswith(('+','-')) and not l.startswith(('+++','---')) for l in gold.splitlines())
        roots = {str(PurePosixPath(path).parent) for path in modified}
        difficulty = ('hard' if name in hard51 or len(modified)>=5 or edited>300 else
                      'easy' if len(modified)<=2 and edited<=35 else 'medium')
        goal = clean_goal(prompt)
        if re.search(r'\b(kerberos|kinit|winrm|password|encrypted|authentication|sso|oauth|ssh key|sandbox escape|security)\b', goal, re.I):
            excluded['security-sensitive title'] += 1
            continue
        c = {'instance_id': name, 'repository': repo, 'commit': match[3],
             'image': original['environment']['docker_image'], 'original': original,
             'source_files': files, 'patch_files': modified, 'paths': len(modified), 'changed': edited,
             'dirs': len(roots), 'goal': goal, 'f2p': len(f2p), 'p2p': len(p2p), 'difficulty': difficulty,
             'source': str(p), 'upstream_hard51': name in hard51}
        if repo == reserve_repo:
            train.append(c)
        else:
            groups[repo].append(c)
    queues = []
    for repo, values in sorted(groups.items()):
        by_level = collections.defaultdict(list)
        duplicate_goals = set()
        for value in sorted(values,key=lambda x:sha(x['instance_id'])):
            key=re.sub(r'\W+','',value['goal'].casefold())
            if key in duplicate_goals:
                excluded['duplicate title within repository'] += 1
                continue
            duplicate_goals.add(key)
            by_level[value['difficulty']].append(value)
        ranked = []
        used = set()
        for group in itertools.zip_longest(*(by_level[level] for level in ('medium','easy','hard'))):
            ranked.extend(x for x in group if x is not None)
        diverse=[]
        repeat=[]
        for value in ranked:
            key=tuple(sorted({str(PurePosixPath(p).parent) for p in value['patch_files']}))
            (repeat if key in used else diverse).append(value)
            used.add(key)
        queues.append(iter(diverse+repeat))
    order = [v for group in itertools.zip_longest(*queues) for v in group if v is not None]
    return order, train, dict(excluded)


def repository_overlap(repo, overlaps):
    return bool(repo_keys(repo) & overlaps)


def evo_inputs(old, overlaps):
    rows=json.load(gzip.open(ROOT/'configs/batch50/source-rows.json.gz'))['evo']
    frozen={x['instance_id'] for x in old}
    selected=[]
    train=[]
    for source_row,row in enumerate(rows):
        repo=row['repo']
        if row['instance_id'] in frozen or not row['patch'] or not row['test_patch'] or not row['FAIL_TO_PASS']:
            continue
        if RISK.search(row['problem_statement']) or row['instance_id']=='psf__requests_v2.4.0_v2.4.1':
            continue
        if repository_overlap(repo,overlaps):
            if repo in {'dask/dask','iterative/dvc','modin-project/modin','conan-io/conan'}:
                train.append(row | {'source_row':source_row})
            continue
        selected.append(row | {'source_row':source_row})
    return selected, train


def save_inputs(out,reserve):
    cloud,old,overlaps,old_files=context()
    pro,train_pro,rejections=select_pro(old,overlaps,old_files,reserve)
    evo,train_evo=evo_inputs(old,overlaps)
    out.mkdir(parents=True,exist_ok=True)
    public_long='ghcr.io/laude-institute/t-bench/ubuntu-24-04:20250624'
    requests=sorted({r['image'] for r in pro[:PRO_LIMIT+25]}|{r['image'] for r in evo}|{public_long})
    write(out/'selection-input.json',{'pro':pro[:PRO_LIMIT+25],'evo':evo,'images':requests,'pro_rejections':rejections,
                                      'source_count':{'PR0':len(pro),'EVO':len(evo)}})
    train=[]
    for v in train_pro:
        train.append({'benchmark':'SWE-bench Pro V2','instance_id':v['instance_id'],'repository':v['repository'],
                      'goal':v['goal'],'source':v['source'],'source_sha256':v['source_files'],
                      'original_trajectory':'not matched to public trajectory corpus by this builder',
                      'grading':'official V2 gold and verifier available; author oracle/nop aggregate passed; local not run'})
    for v in train_evo[:12]:
        train.append({'benchmark':'SWE-EVO','instance_id':v['instance_id'],'repository':v['repo'],
                      'goal':clean_goal(v['problem_statement']),'source_row':v['source_row'],
                      'original_trajectory':'not found locally; repository family may already have other trajectories in cloud training',
                      'grading':'official release notes and patch/test metadata; local not run'})
    write(out/'train-reserve.json',train)


PRO_COLLECT = '''#!/bin/bash
set -euo pipefail
repo=/app
[ -d /app/.git ] || repo=/testbed
cd "$repo"
git config --global --add safe.directory "$repo"
base="$(cat /opt/diverse/base-commit)"
mkdir -p /logs/artifacts
git add -A -- .
git -c core.quotePath=false diff --cached --no-ext-diff --no-textconv --binary "$base" -- . > /logs/artifacts/submission.patch
'''
PRO_WRAPPER = '''#!/bin/bash
set -euo pipefail
repo=/app
[ -d /app/.git ] || repo=/testbed
cd "$repo"
git config --global --add safe.directory "$repo"
artifact=/logs/artifacts/submission.patch
[[ -f "$artifact" && ! -L "$artifact" ]]
if [[ -s "$artifact" ]]; then
    if ! git apply --whitespace=nowarn "$artifact"; then
        mkdir -p /logs/verifier
        echo 'submission patch did not apply to the frozen starter' > /logs/verifier/submission-error.txt
        echo 0 > /logs/verifier/reward.txt
        exit 0
    fi
fi
exec bash /tests/official-test.sh
'''
PRO_VERIFY_BOOT = '''FROM --platform=linux/amd64 {image}
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
'''


def row_base(task_id, instance, benchmark, repo, source, goal, difficulty, basis, category, task_form):
    return {'task_id':task_id,'display_id':task_id,'instance_id':instance,'benchmark':benchmark,
            'repository':repo,'repository_group':repo.casefold(),'repository_family':repo.casefold(),
            'task_form':task_form,'task_path':'tasks/batch300-diverse/'+task_id,
            'goal':goal,'summary':goal,'difficulty':difficulty,'difficulty_confidence':'medium' if benchmark=='SWE-bench Pro V2' else 'low',
            'difficulty_basis':basis,'metrics':basis,'category_labels':[category], 'taxon':category,
            'source':source,'reference_status':'not_run','preflight_status':'static_only','execution_status':'not_run',
            'controls':{},'model_calls':0,'eligible':True,'reasons':[], 'selection_status':'candidate'}


def shell_file(p,text):
    p.write_text(text)
    p.chmod(0o755)


def put_toml(task, task_id, original_seed, agent_timeout, verifier_timeout, extras, artifact_line, verifier_public=False):
    benchmark, instance = original_seed
    network='public' if verifier_public else 'no-network'
    (task/'task.toml').write_text(f'''schema_version = "1.4"
{artifact_line}

[metadata]
benchmark = {json.dumps(benchmark)}
instance_id = {json.dumps(instance)}
delivery_status = "static_only"

[agent]
network_mode = "no-network"
timeout_sec = {agent_timeout}.0
{extras.get('agent','')}

[verifier]
user = "root"
network_mode = "{network}"
environment_mode = "separate"
timeout_sec = {verifier_timeout}.0
{extras.get('verifier','')}

[environment]
network_mode = "{network}"
cpus = 2
memory_mb = 4096
storage_mb = 10240
build_timeout_sec = 1500.0
{extras.get('environment','')}
''')


def finalize_task(task,row,extra):
    proof = {'status':'static_only','image_pulled':False,'container_built':False,'tasks_run':False,
             'model_calls':0,'reference_control':'not_run','empty_control':'not_run', **extra}
    write(task/'preflight-case.json',proof)
    row['file_sha256']=hash_files(task)
    write(task/'provenance.json',row)
    return row


def make_pro(out, info, lock, source_commit):
    source=Path(info['source']); instance=info['instance_id']; task_id='pro-'+instance.removeprefix('instance_').casefold()
    task=out/'tasks'/task_id
    (task/'environment').mkdir(parents=True,exist_ok=True)
    (task/'tests').mkdir(exist_ok=True); (task/'solution').mkdir(exist_ok=True)
    shutil.copy2(source/'instruction.md',task/'instruction.md')
    for name in ('config.json','parser.py','run_script.sh','test_patch.patch'):
        shutil.copy2(source/'tests'/name, task/'tests'/name)
    shutil.copy2(source/'tests/test.sh',task/'tests/official-test.sh')
    for name in ('gold_patch.diff','solve.sh'):
        shutil.copy2(source/'solution'/name,task/'solution'/name)
    shell_file(task/'environment/collect.sh',PRO_COLLECT)
    shell_file(task/'tests/test.sh',PRO_WRAPPER)
    (task/'tests/Dockerfile').write_text(PRO_VERIFY_BOOT.format(image=lock['reference']))
    # Preserve official toolchain/user assumptions. A separate verifier consumes only the submitted patch.
    (task/'environment/Dockerfile').write_text(f'''FROM --platform=linux/amd64 {lock['reference']}
USER root
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; repo=/app; [ -d /app/.git ] || repo=/testbed; \\
    git config --global --add safe.directory "$repo"; \\
    git -C "$repo" rev-parse HEAD >/opt/diverse/base-commit; \\
    rm -rf /tests /solution /root/.cache
''')
    collect='[[verifier.collect]]\ncommand = "/opt/diverse/collect.sh"\nuser = "root"'
    put_toml(task,task_id,('SWE-bench Pro V2',instance),3000,3000,{'verifier':collect},
             'artifacts = ["/logs/artifacts/submission.patch"]',True)
    row=row_base(task_id,instance,'SWE-bench Pro V2',info['repository'], {'repository':'scaleapi/SWE-bench_Pro-os',
                 'revision':source_commit, 'release':'v2.0.0','task_directory':'v2/tasks/'+instance,
                 'official_asset_sha256':info['source_files'],'upstream_hard51':info['upstream_hard51']},
                 info['goal'],info['difficulty'],{'patch_files':info['paths'],'patch_dirs':info['dirs'],
                 'patch_lines':info['changed'],'fail_to_pass':info['f2p'],'pass_to_pass':info['p2p'],
                 'hard51':info['upstream_hard51']},PRO_CATEGORIES[info['repository']], 'repository_change')
    row.update(image_lock=lock, reference_available=True, reference_kind='official_gold_patch',
               instance_commit_component=info['commit'], upstream_controls={'scope':'publisher release-gate aggregate',
               'oracle_resolved':642,'nop_resolved':0,'total':642},
               scoring_risk=('Publisher F2P only; selected P2P list empty' if not info['p2p'] else 'official F2P and P2P'))
    return finalize_task(task,row,{'official_source_shas_checked':True,
                         'hidden_test_restored_by_original_verifier':True,'verification':'fresh container patch replay',
                         'upstream_controls':row['upstream_controls']})


def long_candidates(old, overlaps):
    known={x['instance_id'] for x in old}
    allowed={'61810_fs','61810_lock','61810_mmap','61810_net','ap1400_2_hw26','ap1400_2_hw35',
             'cmu15_445_p0','cmu15_445_p1','cmu15_445_p2','cs61_fa24_cats'}
    for name in sorted(allowed - known):
        source=LONG/name
        repo=('mit-pdos/xv6-riscv' if name.startswith('61810') else 'cmu-db/bustub' if name.startswith('cmu') else
              'berkeley-cs61a/cs61a' if name.startswith('cs61') else 'longcli-bench/ap1400-2')
        if repository_overlap(repo,overlaps):
            continue
        project=next(x for x in re.findall(r'^COPY\s+([^\s]+)', (source/'Dockerfile').read_text(),re.M)
                     if (source/x).is_dir()).rstrip('/')
        assert (source/'tests/p2p.py').is_file() and (source/'tests/f2p.py').is_file()
        yield source, repo, project


def digest_tar(root,out):
    # Preserve upstream execute bits, without carrying any git objects or host caches.
    with out.open('wb') as stream, gzip.GzipFile(fileobj=stream,mode='wb',filename='',mtime=0) as z, tarfile.open(mode='w',fileobj=z) as tar:
        for path in sorted(root.rglob('*')):
            rel=path.relative_to(root)
            if any(f in SKIP for f in rel.parts) or path.is_symlink() or not path.is_file():
                continue
            entry=tar.gettarinfo(str(path),arcname=str(rel));entry.uid=entry.gid=0;entry.uname=entry.gname='';entry.mtime=0
            with path.open('rb') as source:
                tar.addfile(entry,source)


def long_runtime(image, project, group):
    deps='python3 python3-venv git gcc g++ make cmake libc6-dev zlib1g-dev libgtest-dev'
    if group=='make':
        deps+=' gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf qemu-system-misc'
    return f'''FROM --platform=linux/amd64 {image}
USER root
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends {deps} \\
    && rm -rf /var/lib/apt/lists/* && python3 -m venv /opt/pytest-proj/.venv \\
    && /opt/pytest-proj/.venv/bin/python -m pip install --no-cache-dir pytest==8.4.1
COPY starter.tar.gz /tmp/source.tar.gz
RUN rm -rf /app /tests /solution && mkdir -p /app/{project} /tmp/agent-home \\
    && tar -xzf /tmp/source.tar.gz -C /app/{project} && rm -f /tmp/source.tar.gz \\
    && chown -R 1000:1000 /app /tmp/agent-home
ENV PATH="/opt/pytest-proj/.venv/bin:$PATH" HOME="/tmp/agent-home" PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
USER 1000:1000
'''

LONG_WRAPPER = '''#!/bin/bash
set -euo pipefail
exec /opt/pytest-proj/.venv/bin/python /tests/check.py
'''
LONG_CHECK_CUSTOM = '''"""Keep the original LongCLI F2P parser and P2P cases in the fresh verifier."""
import json
import os
from pathlib import Path
import subprocess
import sys

root=Path('/app')
log=Path('/logs/verifier')
track=root/'test_output'
track.mkdir(exist_ok=True)
log.mkdir(exist_ok=True)
original=Path('/tests/original')
env=dict(os.environ)
env['TEST_DIR']=str(original)
# The trusted adaptation keeps source commands and replaces uv pip/pytest bootstrapping only.
result=subprocess.run(['bash','/tests/official-test-adapted.sh'],cwd=root,env=env)
score=track/'f2p_score.json'
if result.returncode or not score.is_file():
    (log/'score.json').write_text(json.dumps({'status':'missing_author_score','shell_returncode':result.returncode})+'\\n')
    raise SystemExit('Official F2P parser produced no usable evidence')
grade=json.loads(score.read_text())
if 'is_pass' not in grade:
    raise SystemExit('Missing official is_pass result')
with (log/'p2p.txt').open('w') as stream:
    p2p=subprocess.run([sys.executable,'-m','pytest','-rA',str(original/'p2p.py')],cwd=root,env=env,stdout=stream,stderr=subprocess.STDOUT)
reward=int(bool(grade['is_pass']) and p2p.returncode==0)
(log/'reward.txt').write_text(f'{reward}\\n')
(log/'score.json').write_text(json.dumps({'status':'scored','official_f2p':grade,'official_p2p_returncode':p2p.returncode,'reward':reward})+'\\n')
'''


def make_long(out,source,repo,project,lock,revision):
    instance=source.name; ident='longcli-'+instance; task=out/'tasks'/ident
    (task/'environment').mkdir(parents=True,exist_ok=True); (task/'tests').mkdir(exist_ok=True)
    shutil.copy2(source/'INSTRUCTION.md',task/'instruction.md')
    shutil.copytree(source/'tests',task/'tests/original',dirs_exist_ok=True,ignore=shutil.ignore_patterns(*SKIP))
    shutil.copy2(source/'run-tests.sh',task/'tests/original-run-tests.sh')
    group='make' if instance.startswith('61810') else 'ok' if instance.startswith('cs61') else 'compiler'
    digest_tar(source/project,task/'environment/starter.tar.gz')
    (task/'environment/Dockerfile').write_text(long_runtime(lock['reference'],project,group))
    shutil.copy2(source/'INSTRUCTION.md', task/'environment/INSTRUCTION.md')
    p=task/'environment/Dockerfile';p.write_text(p.read_text().replace('ENV PATH=', 'COPY --chown=1000:1000 INSTRUCTION.md /app/INSTRUCTION.md\nENV PATH='))
    if group in ('make','ok'):
        shutil.copy2(ROOT/'src/batch50_verifier.py',task/'tests/check.py')
        spec={'kind':'longcli','project':project,'grade_kind':group,'workspace':'/app',
              'python':'/opt/pytest-proj/.venv/bin/python','timeout_sec':600,
              'trusted_test_sha256':hash_files(task/'tests/original')}
        write(task/'tests/batch-spec.json',spec)
    else:
        upstream=(source/'run-tests.sh').read_text()
        lines=[]
        for line in upstream.splitlines():
            if line.startswith(('uv venv ', 'uv pip ', 'uv run pytest', 'source /opt/pytest')):
                continue
            if line.startswith('# delete '):
                break
            lines.append(line.replace('/tests/', '/tests/original/'))
        (task/'tests/official-test-adapted.sh').write_text('\n'.join(lines)+'\n')
        (task/'tests/check.py').write_text(LONG_CHECK_CUSTOM)
    shell_file(task/'tests/test.sh',LONG_WRAPPER)
    artifact = '''artifacts = [{source = "/app", exclude = [".git", "__pycache__", "*.pyc", ".pytest_cache", "test_output", "build", "build_*", "unit_test.cpp"]}]'''
    put_toml(task,ident,('LongCLI-Bench',instance),7200,1200,
             {'agent':'user = "1000:1000"','environment':'workdir = "/app"'},artifact)
    if instance.startswith('61810'):
        category='系统操作与执行控制'
    elif instance.startswith('cmu'):
        category='数据访问与存储'
    elif instance.startswith('cs61'):
        category='文本、文档与编解码'
    else:
        category='开发工具与编程语言'
    goals={'61810_fs':'Extend xv6 filesystem file size and implement symbolic links',
           '61810_lock':'Reduce xv6 allocator and buffer cache lock contention',
           '61810_mmap':'Implement xv6 mmap and munmap with lazy file-backed mappings',
           '61810_net':'Implement xv6 E1000 packet send and receive support',
           'cmu15_445_p0':'Implement the BusTub course C++ primer storage structure',
           'cmu15_445_p1':'Implement BusTub buffer pool, replacement and page guards',
           'cmu15_445_p2':'Implement BusTub B+tree index and iterator support',
           'cs61_fa24_cats':'Implement typing measurement, edit-distance autocorrect and progress calculations',
           'ap1400_2_hw26':'Complete both AP1400 C++ Homework 2 and Homework 6 components',
           'ap1400_2_hw35':'Complete both AP1400 C++ Homework 3 and Homework 5 components'}
    files=hash_files(source/project)
    row=row_base(ident,instance,'LongCLI-Bench',repo,{'repository':'finyorko/longcli-bench','revision':revision,
                 'task_directory':'tasks_long_cli/'+instance,'starter_tree_sha256':sha(json.dumps(files,sort_keys=True)),
                 'upstream_test_sha256':hash_files(source/'tests'),'upstream_runner_sha256':sha((source/'run-tests.sh').read_bytes())},
                 goals[instance], 'medium' if instance in ('cs61_fa24_cats','cmu15_445_p0') else 'hard',
                 {'starter_files':len(files),'grading_workflow':group,'source_test_files':len(hash_files(source/'tests'))},
                 category,'project_completion')
    row.update(reference_available=False,reference_kind='official_solution_empty',image_lock=lock)
    return finalize_task(task,row,{'trusted_original_tests':True,'official_reference_supplied':False,
                                  'transitive_build_dependencies_unverified':True})

EVO_WRAPPER = '''#!/bin/bash
set -euo pipefail
cd /testbed
export PYTHONPATH=/testbed/src:/testbed
artifact=/logs/artifacts/submission.patch
[[ -f "$artifact" && ! -L "$artifact" ]]
if [[ -s "$artifact" ]] && ! git apply --whitespace=nowarn "$artifact"; then
    mkdir -p /logs/verifier
    echo 0 >/logs/verifier/reward.txt
    echo 'submission patch did not apply to pristine source' >/logs/verifier/submission-error.txt
    exit 0
fi
# Original official test patch is only present inside the verifier and after collection.
git apply --whitespace=nowarn /tests/official-tests.patch
exec /opt/diverse/evo-python /tests/check.py
'''

EVO_CHECK = '''"""Run selected official test files and evaluate exact SWE-EVO test IDs."""
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys
import original_evo_grading as grading

here=Path('/tests')
root=Path('/testbed')
logs=Path('/logs/verifier')
logs.mkdir(parents=True,exist_ok=True)
spec=json.loads((here/'config.json').read_text())
env=dict(os.environ)
env['PYTHONPATH']='/testbed/src:/testbed'
env['PYTHONDONTWRITEBYTECODE']='1'
if spec['recompile']:
    with (logs/'build-extension.txt').open('w') as stream:
        build=subprocess.run([sys.executable,'setup.py','build_ext','--inplace'],cwd=root,env=env,stdout=stream,stderr=subprocess.STDOUT)
    if build.returncode:
        raise SystemExit('Could not build source extension with the fixed author environment')
files=sorted({node.split('::',1)[0] for key in ('FAIL_TO_PASS','PASS_TO_PASS') for node in spec[key]})
with (logs/'pytest.txt').open('w') as stream:
    test=subprocess.run([sys.executable,'-m','pytest',*spec['options'],*files],cwd=root,env=env,stdout=stream,stderr=subprocess.STDOUT)
parser=getattr(grading,spec['parser'])
text=(logs/'pytest.txt').read_text(errors='replace')
status=parser(text) if len(inspect.signature(parser).parameters)==1 else parser(text,None)
if not status:
    raise SystemExit('Official parser found no test outcomes')
report=grading.get_eval_tests_report(status,spec)
resolved=grading.get_resolution_status(report)
reward=int(resolved==grading.ResolvedStatus.FULL.value)
(logs/'score.json').write_text(json.dumps({'official_report':report,'resolution':resolved,'pytest_returncode':test.returncode,'reward':reward})+'\\n')
(logs/'reward.txt').write_text(f'{reward}\\n')
'''


def make_evo(out, cache, row, lock, revision):
    instance=row['instance_id']
    archive_path=cache/(instance+'.tar.gz')
    unpacked=cache/instance
    unpacked.mkdir(exist_ok=True)
    base_dir=unpacked/'base';base_dir.mkdir(exist_ok=True)
    with tarfile.open(archive_path) as archive:
        for member in archive:
            parts=PurePosixPath(member.name).parts
            if len(parts)<=1 or not (member.isfile() or member.isdir()):
                continue
            member.name=str(PurePosixPath(*parts[1:]));archive.extract(member,base_dir,filter='data')
    gold=unpacked/'gold.patch';gold.write_text(row['patch']);tests=unpacked/'test.patch';tests.write_text(row['test_patch'])
    for patch in (gold,tests):
        p=subprocess.run(['git','-C',str(base_dir),'apply','--check',str(patch)],capture_output=True,text=True)
        if p.returncode:
            raise ValueError('official '+patch.name+' applicability: '+p.stderr[:360])
    task_id='evo-'+instance.casefold();task=out/'tasks'/task_id
    (task/'environment').mkdir(parents=True); (task/'tests').mkdir(); (task/'solution').mkdir()
    shutil.copy2(archive_path,task/'environment/starter.tar.gz')
    (task/'instruction.md').write_text(row['problem_statement'])
    shutil.copy2(gold,task/'solution/reference.patch');shutil.copy2(tests,task/'tests/official-tests.patch')
    shell_file(task/'solution/solve.sh','#!/bin/bash\nset -euo pipefail\ncd /testbed\ngit apply --whitespace=nowarn /solution/reference.patch\n')
    shell_file(task/'environment/collect.sh',PRO_COLLECT)
    shell_file(task/'tests/test.sh',EVO_WRAPPER)
    (task/'tests/check.py').write_text(EVO_CHECK)
    grading=(ROOT/'src/swe_evo_original_grading.py').read_text()
    if row['log_parser']=='parse_log_pytest_v2':
        original=(REF/'SWE-EVO/SWE-bench/swebench/harness/log_parsers/python.py').read_text()
        grading+='\n'+original[original.index('def parse_log_pytest_v2('):original.index('\ndef parse_log_seaborn(')]
    (task/'tests/original_evo_grading.py').write_text(grading)
    recompile=row['repo']=='scikit-learn/scikit-learn'
    args=shlex.split(row['test_cmds']);assert args[0]=='pytest'
    spec={'FAIL_TO_PASS':row['FAIL_TO_PASS'],'PASS_TO_PASS':row['PASS_TO_PASS'],
          'options':args[1:],'parser':row['log_parser'],'recompile':recompile}
    write(task/'tests/config.json',spec)
    (task/'environment/Dockerfile').write_text(f'''FROM --platform=linux/amd64 {lock['reference']}
USER root
COPY starter.tar.gz /tmp/source.tar.gz
COPY --chmod=755 collect.sh /opt/diverse/collect.sh
RUN set -eu; rm -rf /app /testbed /tests /solution /root/.cache; mkdir -p /testbed /opt/diverse; \\
    tar -xzf /tmp/source.tar.gz --strip-components=1 -C /testbed; rm /tmp/source.tar.gz; \\
    py=/opt/miniconda3/envs/testbed/bin/python; if [ ! -x "$py" ]; then py="$(command -v python)"; fi; \\
    ln -s "$py" /opt/diverse/evo-python; \\
    git -C /testbed init; git -C /testbed add -A; \\
    git -C /testbed -c user.name=Starter -c user.email=starter@local -c commit.gpgsign=false commit -qm starter; \\
    git -C /testbed rev-parse HEAD > /opt/diverse/base-commit
ENV PYTHONPATH="/testbed/src:/testbed" PATH="/opt/miniconda3/envs/testbed/bin:$PATH"
WORKDIR /testbed
'''+('RUN /opt/diverse/evo-python setup.py build_ext --inplace\n' if recompile else ''))
    collect='[[verifier.collect]]\ncommand = "/opt/diverse/collect.sh"\nuser = "root"'
    put_toml(task,task_id,('SWE-EVO',instance),3600,2400,{'verifier':collect,'environment':'workdir = "/testbed"'},
             'artifacts = ["/logs/artifacts/submission.patch"]')
    goals={
        'psf__requests_v2.12.2_v2.12.3':'Restore HTTP-style query parameter handling for http+unix and related schemes',
        'psf__requests_v2.9.0_v2.9.1':'Restore binary PUT bodies in Python 3 and fix locale-sensitive expiration',
        'pydantic__pydantic_v2.7.0_v2.7.1':'Update Pydantic model aliases, schema defaults, URL types and backend version',
        'scikit-learn__scikit-learn_0.20.1_0.20.2':'Fix all-zero Jaccard inputs and repair scaled pairwise distance version regressions',
        'scikit-learn__scikit-learn_0.21.1_0.21.2':'Improve CCA stability and fix float32 distances, one-hot feature labels and sparse indexes',
    }
    authored=patch_paths(row['patch']);count=len(authored)
    category={'psf/requests':'应用规则与网络接口','pydantic/pydantic':'数据结构、校验与配置',
              'scikit-learn/scikit-learn':'科学计算与数据分析'}[row['repo']]
    r=row_base(task_id,instance,'SWE-EVO',row['repo'],{'repository':'SWE-EVO/SWE-EVO','revision':revision,
        'local_arrow_split':'test','local_row_index':row['source_row'],'source_rows':'configs/batch50/source-rows.json.gz',
        'base_commit':row['base_commit'],'target_commit':row['end_version_commit'],
        'documentation_version':row['end_version'],'starter_sha256':sha(archive_path.read_bytes()),
        'gold_patch_sha256':sha(row['patch']),'test_patch_sha256':sha(row['test_patch'])},
        goals[instance], 'hard' if count>=12 else 'medium',
        {'patch_files':count,'fail_to_pass':len(row['FAIL_TO_PASS']),'pass_to_pass':len(row['PASS_TO_PASS'])},
        category,'repository_evolution')
    r.update(reference_available=True,reference_kind='official_patch',image_lock=lock, base_commit=row['base_commit'])
    return finalize_task(task,r,{'gold_patch_applies_statically':True,'test_patch_applies_statically':True,
        'unverified_runtime':'Fixed official image, original Python dependencies and compiled-extension build untested'})


def assemble(out,cache):
    selections=read(cache/'selection-input.json');locks=read(cache/'image-locks.json')
    cloud,old,overlaps,_=context()
    out.mkdir(parents=True,exist_ok=True)
    rows=[]; deferred=[]
    pro_revision=git(PRO.parent,'rev-parse','HEAD')
    evo_revision=git(REF/'SWE-EVO','rev-parse','HEAD')
    long_revision=git(LONG.parent,'rev-parse','HEAD')
    for info in selections['pro']:
        if len(rows)>=PRO_LIMIT:
            break
        if locks.get(info['image'],{}).get('status')!='resolved':
            deferred.append({'instance_id':info['instance_id'],'reason':'image manifest unresolved'});continue
        rows.append(make_pro(out,info,locks[info['image']],pro_revision))
    for row in selections['evo']:
        if locks.get(row['image'],{}).get('status')!='resolved':
            deferred.append({'instance_id':row['instance_id'],'reason':'image manifest unresolved'});continue
        try:
            rows.append(make_evo(out,cache,row,locks[row['image']],evo_revision))
        except ValueError as problem:
            deferred.append({'instance_id':row['instance_id'],'reason':str(problem)})
    long_lock=locks['ghcr.io/laude-institute/t-bench/ubuntu-24-04:20250624']
    for source,repo,project in long_candidates(old,overlaps):
        rows.append(make_long(out,source,repo,project,long_lock,long_revision))
    write(out/'index.json',rows)
    shutil.copy2(cache/'train-reserve.json',out/'train-reserve.json')
    document={'task_count':len(rows),'counts':dict(collections.Counter(x['benchmark'] for x in rows)),
              'repositories':dict(collections.Counter(x['repository'] for x in rows)),
              'source_revisions':{'pro':pro_revision,'evo':evo_revision,'longcli':long_revision},
              'pro_prefilter':selections['pro_rejections'],'construction_deferrals':deferred+[
                  {'instance_id':'terminal-bench_task','reason':'official F2P depends on unproduced nested Docker results'}],
              'cloud_training_rows':len(cloud),'frozen_test_rows':len(old),'docker_layers_pulled':0,'tasks_executed':0}
    write(out/'source-audit.json',document)
    print(json.dumps(document,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    args=argparse.ArgumentParser();args.add_argument('action',choices=['select','assemble']);args.add_argument('--out',required=True,type=Path)
    args.add_argument('--cache',type=Path,default=Path('/private/tmp/diversity-b-cache'))
    args.add_argument('--reserve-repo',default='nodebb/nodebb');parsed=args.parse_args()
    if parsed.action=='select':save_inputs(parsed.out,parsed.reserve_repo)
    else:assemble(parsed.out,parsed.cache)
