"""Import eight frozen original tasks into Harbor without modifying their semantics."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
from uuid import uuid4
import yaml

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT.parent / 'reference_bench'
PY_BASE = 'reference-bench-audit-python:20261126'
PY_ID = 'sha256:bc61aae258cfd93695d8f7317ec87f70ef86bef30153b5862feb5de33793c594'
CACHE = Path('/private/tmp/agent-loop-harbor-batch8')
LEGACY = ROOT / 'configs/experiments/real-tasks-20261126.json'
REGISTRY = ROOT / 'configs/experiments/harbor-controls.json'
SKIP = {'.git', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.venv', 'node_modules'}
SYMPY_SHA = '9281a0506c1efd563c3958ae97647abdf9749e3b2bba6de218fe128671d4f004'


def read(path): return json.loads(path.read_text())
def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def run(*args, timeout=180, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, capture_output=True, timeout=timeout, **kwargs)
def docker(*args, **kwargs): return run('docker', *args, **kwargs)
def image_id(tag):
    rows = docker('image', 'ls', '--no-trunc', '--format', '{{.Repository}}:{{.Tag}} {{.ID}}').stdout.decode().splitlines()
    return dict(x.split(' ', 1) for x in rows).get(tag)
def kept(path): return not any(x in SKIP for x in path.parts) and path.suffix not in ('.pyc', '.pyo')
def manifest(root): return {str(p.relative_to(root)): sha(p) for p in sorted(root.rglob('*')) if p.is_file() and kept(p.relative_to(root))}
def clean(root):
    for p in sorted(root.rglob('*'), key=lambda p: len(p.parts), reverse=True):
        if not kept(p.relative_to(root)):
            shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
def archive_files(files, target):
    with tarfile.open(target, 'w:gz') as tar:
        for rel, data in sorted(files.items()):
            m = tarfile.TarInfo(rel); m.size = len(data); m.mode = 0o644; m.mtime = 1704067200
            tar.addfile(m, io.BytesIO(data))
def extract(blob, target):
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar: tar.extractall(target, filter='data')


def sympy_source():
    directory = ROOT / 'resources/harbor/sympy-c109751'
    blob = directory / 'source.tar.gz'
    directory.mkdir(parents=True, exist_ok=True)
    if not blob.exists():
        run('curl', '-L', '--fail', '--retry', '1', '--max-time', '180', '-o', blob,
            'https://codeload.github.com/sympy/sympy/tar.gz/c1097516c793b0364c4f3fe2eeb66b15a94eedfd', timeout=200)
    assert sha(blob) == SYMPY_SHA, 'SymPy source differs from the frozen previous intake'
    source = CACHE / 'sympy-source'
    if not source.exists():
        d = CACHE / 'unpack-sympy'; extract(blob.read_bytes(), d)
        next(d.iterdir()).rename(source); d.rmdir()
    return source, directory


def dependency_image(family):
    if family not in ('sympy', 'fastapi'): return PY_BASE, PY_ID
    tag = 'agent-loop-harbor-' + family + '-deps:20261126-batch8'
    ident = image_id(tag)
    if ident: return tag, ident
    assert image_id(PY_BASE) == PY_ID
    d = CACHE / ('deps-' + family); d.mkdir(parents=True, exist_ok=True)
    lock = read(ROOT / 'configs/runtime-locks/20261126' /
                ('feature-sympy-nullspace.json' if family == 'sympy' else 'feature-fastapi.json'))
    (d / 'requirements.txt').write_text('\n'.join(lock['dependencies']) + '\n')
    (d / 'Dockerfile').write_text('FROM ' + PY_BASE + '\nUSER root\nCOPY requirements.txt /tmp/dependencies.txt\n'
        'RUN python -m pip install --no-cache-dir --no-deps --retries 1 --timeout 30 -r /tmp/dependencies.txt '
        '&& rm /tmp/dependencies.txt && rm -rf /root/.cache\n')
    result = docker('build', '--pull=false', '-t', tag, str(d), timeout=720)
    (d / 'build.log').write_bytes(result.stdout + result.stderr)
    ident = image_id(tag); assert ident
    return tag, ident


def prepare(ident, refresh=False):
    case = read(LEGACY)[ident]
    task = ROOT / 'tasks/harbor' / ident
    if task.exists() and refresh:
        old = read(task / 'provenance.json') if (task / 'provenance.json').exists() else None
        if old: assert sha(task / 'instruction.md') == case['prompt_sha256']
        shutil.rmtree(task)
        reg = read(REGISTRY); reg['tasks'] = [c for c in reg['tasks'] if c['id'] != ident]; write(REGISTRY, reg)
    if task.exists():
        p = read(task / 'provenance.json')
        for rel, digest in p['task_input_sha256'].items(): assert sha(task / rel) == digest, rel
        print('UNCHANGED', ident, flush=True); return
    CACHE.mkdir(parents=True, exist_ok=True)
    for name in ('environment', 'solution', 'tests'): (task / name).mkdir(parents=True, exist_ok=True)
    record = read(Path(case['record_source']))
    is_nl2 = ident.startswith('nl2-')
    family = 'sympy' if ident.startswith('feature-sympy-') else case['package']
    base, base_id = (case['image'], case['image_id']) if is_nl2 else dependency_image(family)
    assert image_id(base) == base_id
    info = json.loads(docker('image', 'inspect', base_id).stdout)[0]
    shutil.copyfile(case['prompt_source'], task / 'instruction.md')
    assert sha(task / 'instruction.md') == case['prompt_sha256']
    shutil.copyfile(ROOT / 'src/harbor_pytest_verifier_v2.py', task / 'tests/check.py')
    source_context = None; source_kind = 'empty'; apply_mask = False
    f2p = []; mask = None
    with tempfile.TemporaryDirectory(prefix=ident + '-', dir=CACHE) as tmp:
        work = Path(tmp); starter = work / 'starter'; starter.mkdir()
        if is_nl2:
            original = work / 'original'; name = 'al-harbor-import-' + uuid4().hex[:10]
            try:
                docker('create', '--name', name, '--platform', 'linux/' + info['Architecture'], base_id, 'true')
                extract(docker('cp', name + ':' + case['workspace'] + '/.', '-').stdout, original)
            finally:
                subprocess.run(['docker', 'rm', '-f', name], capture_output=True)
            test_files = {}
            for rel in case['tests']:
                p = original / rel
                paths = list(p.rglob('*')) if p.is_dir() else [p]
                for q in paths:
                    if q.is_file() and kept(q.relative_to(original)): test_files[str(q.relative_to(original))] = q.read_bytes()
            old = REF / 'NL2RepoBench/workspaces' / ('jsonlines_bo1_25ef3698/workspace' if family == 'jsonlines' else 'retrying_bo1_1df4cd88/workspace')
            reference_files = {}
            p = old / ('jsonlines' if family == 'jsonlines' else 'retrying.py')
            for q in (list(p.rglob('*')) if p.is_dir() else [p]):
                if q.is_file() and kept(q.relative_to(old)): reference_files[str(q.relative_to(old))] = q.read_bytes()
            setup = "from setuptools import setup\nsetup(name=" + repr(family) + ", version='0.0.0', " + ("packages=['jsonlines']" if family == 'jsonlines' else "py_modules=['retrying']") + ")\n"
            reference_files['setup.py'] = setup.encode()
            archive_files(reference_files, task / 'solution/reference.tar.gz')
            oracle = 'tar xzf /solution/reference.tar.gz -C ' + case['workspace']
            trusted_roots = case['tests']
        else:
            if family == 'sympy':
                original, source_context = sympy_source(); source_kind = 'archive'; apply_mask = True
                mask = ROOT / 'tasks/pilot' / ident / 'mask.patch'
                f2p = record['F2P']
                shutil.copytree(original, starter, dirs_exist_ok=True)
                run('git', 'apply', str(mask), cwd=starter)
                for name in f2p: (starter / name).unlink(missing_ok=True)
            else:
                original = REF / 'audit/sources' / ident
                source_context = REF / 'audit/sources' / (ident + '-start'); source_kind = 'directory'
                mask = REF / 'audit/tasks' / ident / 'mask.patch'
                f2p = record['tests']['FAIL_TO_PASS']
                shutil.copytree(source_context, starter, dirs_exist_ok=True)
            if family in ('packaging', 'fastapi'):
                trusted_roots = ['tests']
                paths = list((original / 'tests').rglob('*'))
                if (original / 'conftest.py').exists(): trusted_roots += ['conftest.py']; paths += [original / 'conftest.py']
            else:
                trusted_roots = sorted(set(case['tests'] + [str(p.relative_to(original)) for p in original.rglob('conftest.py')]))
                paths = [original / rel for rel in trusted_roots]
            test_files = {str(q.relative_to(original)): q.read_bytes() for q in paths if q.is_file() and kept(q.relative_to(original))}
            shutil.copyfile(mask, task / 'solution/mask.patch')
            changed = [line[6:] for line in mask.read_text().splitlines() if line.startswith('+++ b/')]
            reference_files = {rel: (original / rel).read_bytes() for rel in changed if (original / rel).is_file()}
            archive_files(reference_files, task / 'solution/reference.tar.gz')
            oracle = 'tar xzf /solution/reference.tar.gz -C ' + case['workspace']
            if apply_mask:
                overlay = {rel: (starter / rel).read_bytes() for rel in changed if (starter / rel).is_file()}
                archive_files(overlay, task / 'environment/masked-overlay.tar.gz')
        clean(starter); starter_manifest = manifest(starter)
        archive_files(test_files, task / 'tests/original-tests.tar.gz')
    spec = {'workspace': case['workspace'], 'python': case['python'], 'pythonpath': case['pythonpath'],
            'install': case['install'], 'trusted_roots': trusted_roots, 'test_files': case['tests'],
            'timeout_sec': case['verifier_timeout'], 'archive_sha256': sha(task / 'tests/original-tests.tar.gz'),
            'trusted_file_sha256': {rel: hashlib.sha256(data).hexdigest() for rel, data in sorted(test_files.items())}}
    write(task / 'tests/verifier-spec.json', spec)
    (task / 'solution/solve.sh').write_text('#!/bin/bash\nset -euo pipefail\n' + oracle + '\n')
    (task / 'tests/test.sh').write_text('#!/bin/bash\nset -euo pipefail\nexec ' + case['python'] + ' /tests/check.py\n')
    for rel in ('solution/solve.sh', 'tests/test.sh'): (task / rel).chmod(0o755)
    build = {'workspace': case['workspace'], 'family': family, 'source_kind': source_kind,
             'apply_mask': apply_mask, 'remove_f2p': f2p}
    write(task / 'environment/build-spec.json', build)
    sanitizer = '''import json, os, shutil, subprocess, tarfile
from pathlib import Path
spec=json.loads(Path('/tmp/harbor-build-spec.json').read_text());root=Path(spec['workspace'])
if spec['source_kind'] in ('empty','archive'):
    if root.exists(): shutil.rmtree(root)
    root.mkdir(parents=True)
if spec['source_kind']=='archive':
    with tarfile.open('/tmp/harbor-source.tar.gz') as t:
        for m in t.getmembers():
            parts=Path(m.name).parts
            assert not Path(m.name).is_absolute() and '..' not in parts
            if len(parts)>1:
                m.name=str(Path(*parts[1:]));t.extract(m,root)
if spec['apply_mask']:
    with tarfile.open('/tmp/harbor-overlay.tar.gz') as t: t.extractall(root)
for rel in spec['remove_f2p']: (root/rel).unlink(missing_ok=True)
skip={'.git','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','.venv','node_modules'}
for p in sorted(root.rglob('*'),key=lambda p:len(p.parts),reverse=True):
    if any(x in skip for x in p.relative_to(root).parts) or p.suffix in ('.pyc','.pyo'):
        shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink(missing_ok=True)
for name in ('/root/.cache','/tests','/solution','/app'):
    p=Path(name)
    if p.exists() and p!=root: shutil.rmtree(p)
if spec['family']=='packaging':
    d=Path('/opt/pytest-proj/.venv/lib/python3.10/site-packages')
    for p in list(d.glob('packaging'))+list(d.glob('packaging-*.dist-info')): shutil.rmtree(p)
os.chmod(root,0o777)
for p in root.rglob('*'): os.chown(p,1000,1000)
for name in ('/tmp/harbor-source.tar.gz','/tmp/harbor-overlay.tar.gz','/tmp/harbor-build-spec.json','/tmp/harbor-sanitize.py'): Path(name).unlink(missing_ok=True)
'''
    (task / 'environment/sanitize.py').write_text(sanitizer)
    dockerfile = 'FROM ' + base + '\nUSER root\n'
    if source_kind == 'directory': dockerfile += 'COPY --from=task_source / ' + case['workspace'] + '/\n'
    elif source_kind == 'archive': dockerfile += 'COPY --from=task_source /source.tar.gz /tmp/harbor-source.tar.gz\n'
    if apply_mask: dockerfile += 'COPY masked-overlay.tar.gz /tmp/harbor-overlay.tar.gz\n'
    dockerfile += 'COPY build-spec.json /tmp/harbor-build-spec.json\nCOPY sanitize.py /tmp/harbor-sanitize.py\nRUN ' + case['python'] + ' /tmp/harbor-sanitize.py\n'
    dockerfile += 'ENV PATH="' + case['path'] + '" PYTHONPATH="' + case['pythonpath'] + '" PYTHONDONTWRITEBYTECODE="1" HOME="/tmp/home"\nRUN mkdir -p /tmp/home && chown 1000:1000 /tmp/home\nWORKDIR ' + case['workspace'] + '\nUSER 1000:1000\n'
    (task / 'environment/Dockerfile').write_text(dockerfile)
    service = {'platform': 'linux/' + info['Architecture'], 'command': ['sleep', 'infinity'],
               'build': {'network': 'none', 'pull': False}, 'network_mode': 'none', 'user': '1000:1000',
               'cap_drop': ['ALL'], 'cap_add': ['CHOWN', 'FOWNER', 'DAC_OVERRIDE'],
               'security_opt': ['no-new-privileges:true'], 'pids_limit': 256}
    if source_context: service['build']['additional_contexts'] = {'task_source': str(source_context)}
    (task / 'environment/docker-compose.yaml').write_text(yaml.safe_dump({'services': {'main': service}}, sort_keys=False))
    (task / 'task.toml').write_text('schema_version = "1.4"\nsource = ' + json.dumps(case['benchmark'] + ':' + case['instance_id']) + '\nartifacts = [{source = ' + json.dumps(case['workspace']) + ', exclude = [".git", "__pycache__", "*.pyc", ".pytest_cache"]}]\n\n[metadata]\nbenchmark = ' + json.dumps(case['benchmark']) + '\ninstance_id = ' + json.dumps(case['instance_id']) + '\nadapter_version = "harbor-native-v2"\n\n[agent]\ntimeout_sec = ' + str(case['agent_timeout']) + '\nuser = "1000:1000"\n\n[verifier]\ntimeout_sec = ' + str(case['verifier_timeout'] + 180) + '\nenvironment_mode = "separate"\nuser = "root"\n\n[environment]\nbuild_timeout_sec = 600\ncpus = 2\nmemory_mb = 4096\nworkdir = ' + json.dumps(case['workspace']) + '\n')
    with (ROOT / 'runs/20261126-real-pilot/task-screening.csv').open(encoding='utf-8-sig') as f:
        links = next(row for row in csv.DictReader(f) if row['本地任务ID'] == ident)
    provenance = {'benchmark': case['benchmark'], 'instance_id': case['instance_id'], 'workspace': case['workspace'],
                  'python': case['python'], 'original_prompt_sha256': case['prompt_sha256'],
                  'original_prompt_source': case['prompt_source'], 'base_image': base, 'base_image_id': base_id,
                  'architecture': info['Architecture'], 'reference_kind': case['reference_kind'],
                  'source_context': str(source_context) if source_context else None,
                  'starter_file_sha256': starter_manifest, 'model_calls': 0, 'task_semantics_modified': False,
                  'source_links': {'paper': links['论文'], 'code': links['代码'], 'data': links['数据集或原题入口']},
                  'original_mask_sha256': sha(mask) if mask else None,
                  'adaptations': ['Same original prompt, masked or empty start and original test bytes.',
                    'Native Harbor separate verifier; original install requirement preserved for empty-repo tasks.',
                    'No solution or hidden-test bundle in task image; Git history and caches removed.',
                    'Static offline Linux container; ordinary agent UID1000; trusted verifier root.',
                    'Shared source context to avoid repeated full checkouts; valid normalized test timestamps.',
                    'Pinned dependency reconstruction where old derived images were previously cleaned.'],
                  'task_input_sha256': {str(p.relative_to(task)): sha(p) for p in sorted(task.rglob('*')) if p.is_file()}}
    write(task / 'provenance.json', provenance)
    registry = read(REGISTRY)
    registry['tasks'].append({'id': ident, 'path': str(task.relative_to(ROOT)),
        'baselines': {'oracle': 'runs/20261126-real-pilot/preflight/' + ident + '/reference',
                      'nop': 'runs/20261126-real-pilot/preflight/' + ident + '/initial'}})
    write(REGISTRY, registry)
    print('PREPARED', ident, 'source_files', len(starter_manifest), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task', required=True, choices=[k for k in read(LEGACY) if k != 'evo-requests'])
    parser.add_argument('--refresh-adapter', action='store_true', help='Rebuild only generated adapter assets; original semantics unchanged')
    args = parser.parse_args(); prepare(args.task, refresh=args.refresh_adapter)


if __name__ == '__main__': main()
