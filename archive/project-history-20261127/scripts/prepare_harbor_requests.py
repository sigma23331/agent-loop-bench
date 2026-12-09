"""Prepare one native Harbor task from the unchanged local SWE-EVO original."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT.parent / 'reference_bench/audit/tasks/evo-requests'
TASK = ROOT / 'tasks/harbor/evo-requests'
BASE = 'reference-bench-audit-evo-requests:20261126'
BASE_ID = 'sha256:3bab2a3b7a93d9cfe85af44dffeeedc876e77720b821963e9dca0f75d17a86fa'
SKIP = {'.git', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.venv', 'node_modules'}


def run(*args, **kw):
    return subprocess.run(args, check=True, capture_output=True, timeout=120, **kw)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Inspect existing task without Docker or writes')
    args = parser.parse_args()
    if args.check:
        p = json.loads((TASK / 'provenance.json').read_text())
        for rel, sha in p['task_input_sha256'].items():
            assert digest(TASK / rel) == sha, rel
        assert digest(REF / 'prompt.md') == p['original_prompt_sha256']
        assert digest(REF / 'gold.patch') == p['gold_patch_sha256']
        assert digest(ROOT / 'src/harbor_pytest_verifier.py') == digest(TASK / 'tests/check.py')
        print('Native task inputs unchanged; no model calls.')
        return
    if TASK.exists():
        raise SystemExit('Task already exists; use --check. Never overwrite a validated task silently.')
    # Resolve by list and immutable ID: this host sometimes fails name inspect.
    lines = run('docker', 'image', 'ls', '--no-trunc', '--format', '{{.Repository}}:{{.Tag}} {{.ID}}').stdout.decode().splitlines()
    assert BASE + ' ' + BASE_ID in lines, 'Expected fixed local dependency image is missing'
    image = json.loads(run('docker', 'image', 'inspect', BASE_ID).stdout)[0]
    assert image['Architecture'] == 'amd64'
    raw = run('docker', 'run', '--rm', '--pull=never', '--platform', 'linux/amd64',
              '--network', 'none', BASE_ID, 'git', '-C', '/testbed', 'rev-parse', 'HEAD').stdout.decode().strip()
    original = json.loads((REF / 'record.json').read_text())
    assert raw == original['starting_code']['base_commit']
    for name in ('environment', 'solution', 'tests'):
        (TASK / name).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REF / 'prompt.md', TASK / 'instruction.md')
    shutil.copyfile(REF / 'gold.patch', TASK / 'solution/gold.patch')
    shutil.copyfile(ROOT / 'src/harbor_pytest_verifier.py', TASK / 'tests/check.py')
    name = 'al-harbor-prepare-' + uuid4().hex[:10]
    try:
        run('docker', 'create', '--name', name, '--platform', 'linux/amd64', '--network', 'none', BASE_ID, 'sleep', 'infinity')
        run('docker', 'start', name)
        manifest_code = "import hashlib,json; from pathlib import Path; r=Path('/testbed'); skip=" + repr(SKIP) + "; print(json.dumps({str(p.relative_to(r)):hashlib.sha256(p.read_bytes()).hexdigest() for p in r.rglob('*') if p.is_file() and not any(x in skip for x in p.relative_to(r).parts) and p.suffix not in ('.pyc','.pyo')},sort_keys=True))"
        starter_manifest = json.loads(run('docker', 'exec', name, '/opt/miniconda3/envs/testbed/bin/python', '-c', manifest_code).stdout)
        run('docker', 'exec', '-i', '-w', '/testbed', name, 'git', 'apply', '-', input=(REF / 'test.patch').read_bytes())
        blob = run('docker', 'cp', name + ':/testbed/tests/.', '-').stdout
        files = {}
        with tarfile.open(fileobj=io.BytesIO(blob)) as source:
            for member in source.getmembers():
                parts = Path(member.name).parts
                if member.isfile() and not any(x in SKIP for x in parts) and not member.name.endswith(('.pyc', '.pyo')):
                    rel = str(Path('tests', *[x for x in parts if x != '.']))
                    assert '..' not in Path(rel).parts
                    files[rel] = source.extractfile(member).read()
        with tarfile.open(TASK / 'tests/original-tests.tar.gz', 'w:gz') as tar:
            for rel, data in sorted(files.items()):
                entry = tarfile.TarInfo(rel); entry.size = len(data); entry.mode = 0o644; entry.mtime = 1704067200
                tar.addfile(entry, io.BytesIO(data))
    finally:
        subprocess.run(['docker', 'rm', '-f', name], capture_output=True)
    spec = {'workspace': '/testbed', 'python': '/opt/miniconda3/envs/testbed/bin/python',
            'pythonpath': '/testbed', 'trusted_roots': ['tests'], 'test_files': ['tests/test_utils.py'],
            'timeout_sec': 600, 'archive_sha256': digest(TASK / 'tests/original-tests.tar.gz'),
            'trusted_file_sha256': {rel: hashlib.sha256(data).hexdigest() for rel, data in sorted(files.items())}}
    (TASK / 'tests/verifier-spec.json').write_text(json.dumps(spec, indent=2) + '\n')
    (TASK / 'solution/solve.sh').write_text('#!/bin/bash\nset -euo pipefail\ncd /testbed\ngit apply /solution/gold.patch\n')
    (TASK / 'tests/test.sh').write_text('#!/bin/bash\nset -euo pipefail\nexec /opt/miniconda3/envs/testbed/bin/python /tests/check.py\n')
    (TASK / 'environment/sanitize.py').write_text('''import os, shutil
from pathlib import Path
root = Path('/testbed')
skip = {'.git', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.venv', 'node_modules'}
for p in sorted(root.rglob('*'), key=lambda p: len(p.parts), reverse=True):
    if p.name in skip or p.suffix in ('.pyc', '.pyo'):
        shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink(missing_ok=True)
for name in ('/root/.cache', '/tests', '/solution'):
    p = Path(name)
    if p.exists(): shutil.rmtree(p)
os.chmod(root, 0o777)
for p in root.rglob('*'):
    os.chown(p, 1000, 1000)
''')
    (TASK / 'environment/Dockerfile').write_text('FROM ' + BASE + '''
USER root
COPY sanitize.py /tmp/harbor-sanitize.py
RUN /opt/miniconda3/envs/testbed/bin/python /tmp/harbor-sanitize.py && rm /tmp/harbor-sanitize.py
ENV PATH="/opt/miniconda3/envs/testbed/bin:/usr/local/bin:/usr/bin:/bin" PYTHONPATH="/testbed" PYTHONDONTWRITEBYTECODE="1" HOME="/tmp/home"
RUN mkdir -p /tmp/home && chown 1000:1000 /tmp/home
WORKDIR /testbed
USER 1000:1000
''')
    # Static network:none avoids network sidecar downloads. Harbor's default
    # public baseline is deliberately overridden by task-authored Compose.
    (TASK / 'environment/docker-compose.yaml').write_text('''services:
  main:
    platform: linux/amd64
    command: ["sleep", "infinity"]
    build:
      network: none
      pull: false
    network_mode: none
    user: "1000:1000"
    cap_drop: [ALL]
    cap_add: [CHOWN, FOWNER, DAC_OVERRIDE]
    security_opt: [no-new-privileges:true]
    pids_limit: 256
''')
    (TASK / 'task.toml').write_text('''schema_version = "1.4"
source = "SWE-EVO:psf__requests_v2.27.0_v2.27.1"
artifacts = [{source = "/testbed", exclude = [".git", "__pycache__", "*.pyc", ".pytest_cache"]}]

[metadata]
benchmark = "SWE-EVO"
instance_id = "psf__requests_v2.27.0_v2.27.1"
adapter_version = "harbor-native-v1"
role = "passing-control"

[agent]
timeout_sec = 1800
user = "1000:1000"

[verifier]
timeout_sec = 660
environment_mode = "separate"
user = "root"

[environment]
build_timeout_sec = 300
cpus = 2
memory_mb = 4096
workdir = "/testbed"
''')
    for rel in ('solution/solve.sh', 'tests/test.sh'):
        (TASK / rel).chmod(0o755)
    provenance = {'benchmark': 'SWE-EVO', 'instance_id': original['instance_id'],
                  'base_commit': raw, 'base_image': BASE, 'base_image_id': BASE_ID,
                  'original_image': original['environment']['image'],
                  'original_prompt_sha256': digest(REF / 'prompt.md'),
                  'gold_patch_sha256': digest(REF / 'gold.patch'),
                  'test_patch_sha256': digest(REF / 'test.patch'),
                  'starter_file_sha256': starter_manifest,
                  'source_links': {'paper': 'https://arxiv.org/abs/2512.18470', 'code': 'https://github.com/SWE-EVO/SWE-EVO', 'data': 'https://huggingface.co/datasets/Fsoft-AIC/SWE-EVO'},
                  'model_calls': 0,
                  'adaptations': ['Same dependency-fixed local image as prior pilot (pytest-mock 3.14.0).',
                    'Original prompt, gold patch and original test bytes unchanged.',
                    'Git history and caches removed; native Harbor separate verifier restores complete trusted tests.',
                    'Static Docker Compose network_mode:none; no dynamic Harbor network switching.',
                    'Explicit pytest-mock load with other plugin autoload disabled; compare per-test outcomes.',
                    'File-level original tests, not the official full trajectory evaluator.',
                    'Trusted test file timestamps normalized to 2024-01-01; byte content unchanged (ZIP tests reject timestamps before 1980).'],
                  'task_input_sha256': {str(p.relative_to(TASK)): digest(p) for p in sorted(TASK.rglob('*')) if p.is_file()}}
    (TASK / 'provenance.json').write_text(json.dumps(provenance, ensure_ascii=False, indent=2) + '\n')
    print('Prepared native Harbor task:', TASK)


if __name__ == '__main__':
    main()
