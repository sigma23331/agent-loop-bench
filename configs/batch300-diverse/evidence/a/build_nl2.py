"""Construct NL2RepoBench tasks with manifest-pinned agent and verifier images."""
import ast
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess

from harbor.models.task.task import Task
from harbor.models.task.verifier_mode import resolve_verifier_environment_definition

HERE = Path(__file__).resolve().parent
PROJECTS = Path('/Users/sigma2331/Desktop/\u4ee3\u7801')
BENCH = PROJECTS / 'agent-loop-bench'
SOURCE = PROJECTS / 'reference_bench/NL2RepoBench'
TRAIN = Path('/private/tmp/diverse-cloud-1000/production')
REVISION = '781a1da1ee41fb8edb0bed22f586d69111610edf'
OLD = BENCH / 'configs/batch100/combined-index.json'
UPSTREAM = 'https://github.com/multimodal-art-projection/NL2RepoBench'
RESERVE = {'autojump', 'arxiv-mcp-server', 'more-Itertools', 'mootdx', 'uiautomator'}
CASES_REQUIRING_REVIEW = {'flasky': '包含完整认证应用，排除', 'pypinyin': '训练已有 python-pinyin 同仓别名',
                         'stamina': '旧百题已包含同机制的 Tenacity/Retrying；静态候补'}
REGULAR = re.compile(r'[A-Za-z0-9_.-]+\Z')


def dump(file, data):
    file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def read(file):
    return json.loads(file.read_text())


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def package_name(value):
    return re.sub(r'[-_.]+', '-', value.rsplit('/', 1)[-1].lower())


def parse_commands(commands, root_paths, name):
    install = False
    prefix = []
    pytest_flags = []
    installer_env = {}
    for command in commands:
        args = shlex.split(command)
        if args in [['pip', 'install', '-e', '.'], ['pip', 'install', '.']]:
            install = True
            continue
        if args[:3] == ['SETUPTOOLS_SCM_PRETEND_VERSION_FOR_TQDM=0.0.1', 'pip', 'install'] and name == 'tqdm':
            install = True
            installer_env['SETUPTOOLS_SCM_PRETEND_VERSION_FOR_TQDM'] = '0.0.1'
            continue
        if args[:3] == ['echo', "__version__ = '0.0.1'", '>'] and args[3:] == ['tqdm/version.py'] and name == 'tqdm':
            # Version is passed to the SCM build rather than writing a submission file.
            continue
        if args[:2] == ['xvfb-run', '-a']:
            prefix = args[:2]
            args = args[2:]
        if args[:1] == ['pytest']:
            pytest_flags = [argument for argument in args[1:] if argument.startswith('-')]
            assert all(option in {'--continue-on-collection-errors', '-v'} for option in pytest_flags)
            if not any(root.rstrip('/') in ('test', 'tests', 'src', 'doc') for root in root_paths):
                pytest_paths = [root for root in root_paths if root.endswith('.py')]
            else:
                pytest_paths = [root for root in root_paths if root.rstrip('/') in ('test', 'tests', 'src', 'doc')]
            if not pytest_paths or (name not in {'emoji', 'pytorch-grad-cam'} and
                                    any('/' in root and root.endswith('.py') for root in root_paths)):
                pytest_paths = [root for root in root_paths if root.endswith('.py')]
            if not pytest_paths:
                raise ValueError('No trusted pytest discovery target')
            continue
        if name == 'rich-click' and args in [['pip', 'install', 'setuptools>=45'], ['pip', 'install', 'click'],
                           ['pip', 'install', '--no-build-isolation', '-e', '.[dev]']]:
            install = True
            continue
        if name == 'structlog' and args == ['pip', 'install', 'colorama']:
            continue  # Read-only pre-build import check against the publisher image.
        raise ValueError('Original setup has a separate action requiring an environment mapping')
    if not pytest_flags:
        raise ValueError('No supported official pytest command')
    return dict(install=install, pytest_prefix=prefix, pytest_args=pytest_flags + pytest_paths,
                installer_env=installer_env, require_modules={'rich-click':['click'], 'structlog':['colorama']}.get(name, []))


def checked_task(task):
    model = Task(task)
    assert model.config.verifier.environment_mode == 'separate'
    definition = resolve_verifier_environment_definition(model.config, model.paths)
    assert definition and definition.directory.resolve() == (task / 'tests').resolve()
    assert model.instruction.strip()
    for f in task.rglob('*'):
        if f.suffix == '.py':
            ast.parse(f.read_text(), filename=str(f))
        if f.suffix == '.sh':
            subprocess.run(['bash', '-n', str(f)], check=True)


def stage_instance(name, module, source, config, image, wheels, category, difficulty, goal, basis):
    identifier = 'nl2-' + name.lower()
    task = HERE / 'tasks' / identifier
    environment = task / 'environment'
    verifier = task / 'tests'
    environment.mkdir(parents=True, exist_ok=True)
    verifier.mkdir(exist_ok=True)
    shutil.copyfile(source / 'start.md', task / 'instruction.md')
    for folder, mode in ((environment, 'agent'), (verifier, 'verifier')):
        shutil.copyfile(HERE / 'nl2-prepare.py', folder / 'prepare.py')
        dump(folder / 'settings.json', {
            'distribution_names': sorted({name.lower(), module.replace('_', '-')}), 'module_names': [module],
            'test_roots': config['test_roots'] if mode == 'verifier' else [],
            'require_modules': config['require_modules'],
        })
        dump(folder / 'packaging.json', wheels)
        wheel_folder = folder / 'wheels'
        wheel_folder.mkdir(exist_ok=True)
        for item in wheels:
            target = wheel_folder / item['file']
            if not target.exists():
                os.link(HERE / 'materials' / item['file'], target)
        (folder / 'Dockerfile').write_text(f'''FROM {image["pinned"]}
USER root
COPY prepare.py settings.json packaging.json /opt/nl2-build/
COPY wheels /opt/nl2-build/wheels
RUN cd /tmp && /usr/local/bin/python -I /opt/nl2-build/prepare.py {mode} && rm -rf /opt/nl2-build
ENV HOME=/tmp/nl2-home PYTHONDONTWRITEBYTECODE=1 PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1
WORKDIR /workspace
USER 1000:1000
''')
    image_id = image['digest'][7:27]
    for folder in (environment, verifier):
        mode = 'verify' if folder == verifier else 'agent'
        (folder / 'docker-compose.yaml').write_text(f'''services:
  main:
    platform: linux/amd64
    command: [sleep, infinity]
    network_mode: none
    user: '1000:1000'
    cap_drop: [ALL]
    cap_add: [CHOWN, DAC_OVERRIDE, FOWNER, SETUID, SETGID]
    security_opt: ['no-new-privileges:true']
    pids_limit: 512
    image: hb__nl2-{image_id}-{mode}:local
    build:
      network: none
      pull: false
''')
    dump(verifier / 'scoring.json', config)
    shutil.copyfile(HERE / 'nl2-grade.py', verifier / 'grade.py')
    (verifier / 'test.sh').write_text('#!/bin/bash\nset -euo pipefail\nexec /usr/local/bin/python -I /tests/grade.py\n')
    (verifier / 'test.sh').chmod(0o755)
    (task / 'task.toml').write_text(f'''schema_version = "1.4"
source = "NL2RepoBench/{name}"
artifacts = [{{source = "/workspace", exclude = [".git", "__pycache__", "*.pyc", ".pytest_cache", ".venv"]}}]

[metadata]
benchmark = "NL2RepoBench"
instance_id = "{name}"
difficulty = "{difficulty}"

[agent]
timeout_sec = 3600
user = "1000:1000"

[verifier]
timeout_sec = 1200
environment_mode = "separate"
user = "root"

[environment]
build_timeout_sec = 900
cpus = 2
memory_mb = 4096
workdir = "/workspace"
allow_internet = false
''')
    locus = f'{UPSTREAM}/tree/{REVISION}/test_files/{name}'
    hash_map = {path.name: sha(path) for path in sorted(source.iterdir()) if path.is_file() and not path.name.startswith('.')}
    item = {'task_id': identifier, 'instance_id': name, 'original_instance_id': name,
            'benchmark': 'NL2RepoBench', 'repository': name.lower(), 'repository_family': package_name(module),
            'task_path': f'tasks/batch300-diverse/{identifier}', 'task_form': 'from_scratch',
            'difficulty': difficulty, 'difficulty_confidence': 'medium', 'difficulty_basis': basis,
            'goal': goal, 'category_ids': [category], 'reference_available': False,
            'reference_kind': 'unavailable', 'preflight_status': 'static_checked_runtime_pending',
            'reference_evidence': 'not_replayed', 'selection_status': 'static_candidate', 'model_calls': 0,
            'source_revision': REVISION, 'source_links': {'dataset': locus, 'environment': image['image']},
            'source_files_sha256': hash_map, 'instruction_sha256': hash_map['start.md'], 'base_image': image['pinned'],
            'official_test_paths': config['test_roots'], 'official_test_commands': config['official_commands'],
            'test_evidence': 'official path list plus OCI manifest; tests seal during separate verifier image build',
            'verification_status': 'Harbor 0.26.0 config syntax checked, no image build or score run'}
    dump(task / 'provenance.json', item)
    dump(task / 'preflight-case.json', {'task_id': identifier, 'verifier_entrypoint': '/tests/test.sh',
                                       'environment_mode': 'separate', 'runtime_evidence': None,
                                       'declared_test_count': config['declared_count'],
                                       'execution': 'not_run', 'score': 'min(official passed / official declared, 1)'})
    checked_task(task)
    return item


def main():
    assert version('harbor') == '0.26.0'
    assert subprocess.check_output(['git', '-C', str(SOURCE), 'rev-parse', 'HEAD'], text=True).strip() == REVISION
    cloud = [json.loads(line) for batch in sorted(TRAIN.glob('batch-??.jsonl')) for line in batch.read_text().splitlines()]
    old = read(OLD)['tasks']
    assert len(cloud) == 1000 and len(old) == 100
    old_ids = {row['instance_id'].casefold() for row in old if row['benchmark'] == 'NL2RepoBench'}
    aliases = ({package_name(row['repo']) for row in cloud}
               | {package_name(row[key]) for row in old for key in ['repository', 'repository_family'] if row.get(key)})
    wheel_root = BENCH / 'resources/batch100/offline-packaging'
    wheel_names = {'pip','setuptools','wheel','zipp','importlib_metadata','typing_extensions'}
    wheels = [item for item in read(wheel_root / 'origin.json') if item['distribution'].lower() in wheel_names]
    assert len(wheels) == 8
    (HERE / 'materials').mkdir(exist_ok=True)
    for item in wheels:
        data = wheel_root / item['file']
        assert sha(data) == item['sha256']
        target = HERE / 'materials' / item['file']
        if not target.exists():
            shutil.copyfile(data, target)
    images = read(HERE / 'nl2-image-heads.json')
    rows = []
    reserve = []
    rejected = []
    for line in (HERE / 'nl2-reviews.tsv').read_text().splitlines():
        name, module, kind, level, goal, basis = line.split('\t')
        assert REGULAR.fullmatch(name) and REGULAR.fullmatch(module)
        folder = SOURCE / 'test_files' / name
        official = read(folder / 'test_commands.json')
        test_paths = read(folder / 'test_files.json')
        assert all(str(PurePosixPath(path)) == path.rstrip('/') and not path.startswith('/') and
                   '..' not in PurePosixPath(path).parts for path in test_paths)
        overlap = name.casefold() in old_ids or bool({package_name(name), package_name(module)} & aliases)
        if overlap or name in CASES_REQUIRING_REVIEW or 'pinned' not in images.get(name, {}):
            rejected.append({'id': name, 'reason': 'repo_overlap' if overlap else
                             CASES_REQUIRING_REVIEW.get(name, 'official_image_manifest_unavailable')})
            continue
        if name in RESERVE:
            reserve.append({'benchmark': 'NL2RepoBench', 'instance_id': name, 'repository': name.lower(),
                            'goal': goal, 'source': f'{UPSTREAM}/tree/{REVISION}/test_files/{name}',
                            'original_test_image': images[name]['pinned'], 'official_commands': official,
                            'official_test_paths': test_paths, 'train_status': 'not_admitted',
                            'trajectory_available': False, 'original_scoring_artifact_available': False,
                            'reason': '官方题面与测试清单可追溯；无已验收轨迹或评分产物，不能登记到原训练格式。'})
            continue
        try:
            adapter = parse_commands(official, test_paths, name)
        except ValueError as error:
            rejected.append({'id': name, 'reason': str(error)})
            continue
        count = int((folder / 'test_case_count.txt').read_text().strip())
        assert count > 0
        config = dict(adapter, official_commands=official, test_roots=test_paths, declared_count=count)
        rows.append(stage_instance(name, module, folder, config, images[name], wheels, kind, level, goal, basis))
    dump(HERE / 'nl2-index.json', rows)
    dump(HERE / 'nl2-exclusions.json', rejected)
    dump(HERE / 'train-reserve.json', reserve)
    print('NL2 static Harbor tasks', len(rows), 'reserve', len(reserve), 'review exclusions', len(rejected))


if __name__ == '__main__':
    main()
