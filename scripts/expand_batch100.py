"""Prepare and check the expansion in an isolated native Harbor batch (no inference)."""
import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
from threading import Lock
import traceback

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import batch50_native as native
from scripts import batch100_p1
from scripts import pull_batch100_oci
from scripts.harden_batch50_tasks import MODULES, SANITIZER
from src import swe_evo_original_grading

ROOT = native.ROOT
CONFIG = ROOT / 'configs/batch100'
TASKS = ROOT / 'tasks/batch100'
RUNS = ROOT / 'runs/batch100-preflight'
RESOURCES = ROOT / 'resources/batch100'
WORK = Path('/private/tmp/agent-loop-batch100-work')
OLD = ROOT / 'configs/batch50'
OLD_RESOURCES = ROOT / 'resources/batch50'
SHARED_SYMPY = ROOT / 'resources/harbor/sympy-c109751'
PREPARERS = {
    'feature': native.prepare_feature,
    'evo': native.prepare_evo,
    'nl2': native._raw_prepare_nl2,
    'longcli': native.prepare_long,
    'pro': native.prepare_pro,
}
STATIC_ROWS = json.load(gzip.open(OLD / 'source-rows.json.gz', 'rt'))
OLD_ROWS = native.read(OLD / 'selection.json')['selected']
OLD_INSTANCES = {row['instance_id'] for row in OLD_ROWS}
PY3 = '/usr/local/bin/python'
PREPARATION_LOCKS = {}
MISSING_RE = re.compile(r"No module named ['\"]([^'\"]+)['\"]")


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + '.partial')
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    partial.replace(path)


def get_source(repo, commit):
    name = repo.replace('/', '__') + '-' + commit[:12]
    context = OLD_RESOURCES / name
    if repo == 'sympy/sympy' and commit.startswith('c109751'):
        context = SHARED_SYMPY
    if not (context / 'source.tar.gz').is_file():
        context = RESOURCES / 'sources' / name
        context.mkdir(parents=True, exist_ok=True)
        blob = context / 'source.tar.gz'
        if not blob.is_file():
            url = f'https://codeload.github.com/{repo}/tar.gz/{commit}'
            partial = blob.with_suffix('.partial')
            local = {
                'fastapi/fastapi': native.REF / 'audit/sources/feature-fastapi',
                'pypa/packaging': native.REF / 'audit/sources/feature-packaging',
            }.get(repo)
            if local and native.run(
                    ['git', '-C', local, 'cat-file', '-e', commit + '^{commit}'],
                    check=False).returncode == 0:
                native.run(['git', '-C', local, 'archive', '--format=tar.gz',
                            '--prefix=source/', '-o', partial, commit])
                origin = 'local audited Git object'
            else:
                native.run(['curl', '-fLsS', '--http1.1', '--retry', '1', '--retry-all-errors',
                            '--max-time', '130', '-o', partial, url], timeout=275)
                origin = 'GitHub codeload'
            partial.replace(blob)
            write_json(context / 'origin.json', {
                'repo': repo, 'commit': commit, 'url': url, 'origin': origin, 'sha256': native.sha(blob),
            })
    location = WORK / 'sources' / name
    if not location.is_dir():
        partial = location.with_suffix('.partial')
        if partial.exists():
            shutil.rmtree(partial)
        partial.mkdir(parents=True)
        with tarfile.open(context / 'source.tar.gz') as source:
            for member in source.getmembers():
                parts = Path(member.name).parts
                if len(parts) > 1:
                    member.name = str(Path(*parts[1:]))
                    source.extract(member, partial, filter='data')
        partial.rename(location)
    return location, context


def feature_deps(repo, source):
    family = repo.split('/')[-1]
    reused = {
        'pydantic': 'agent-loop-batch50-pydantic-deps:20261126',
        'sphinx': 'agent-loop-batch50-sphinx-deps:20261126',
        'sympy': 'agent-loop-harbor-sympy-deps:20261126-batch8',
        'fastapi': 'agent-loop-harbor-fastapi-deps:20261126-batch8',
        'packaging': 'reference-bench-audit-python:20261126',
    }
    if family in reused:
        return reused[family]
    xarray_base = 'agent-loop-batch100-deps:xarray'
    if family == 'xarray' and xarray_base in native.image_ids():
        io_runtime = build_dependencies('xarray-h5py', ['h5py==3.12.1'], base=xarray_base)
        return build_dependencies(
            'xarray-tests', ['pytest-mypy-plugins', 'pytest-env', 'pytest-asyncio', 'jinja2'],
            base=io_runtime,
        )
    old_optuna = 'agent-loop-batch100-deps:optuna'
    if family == 'optuna' and old_optuna in native.image_ids():
        return build_dependencies('optuna-r2', [
            'fakeredis==2.28.1', 'pandas==2.2.3', 'scikit-learn==1.6.1',
        ], base=old_optuna)
    packages = [
        'pytest==8.4.1', 'pytest-xdist', 'pytest-timeout', 'pytest-cov',
        'hypothesis', 'setuptools<81', 'wheel', 'packaging',
    ]
    families = {
        'seaborn': ['numpy<2', 'pandas<3', 'scipy', 'matplotlib', 'pillow', 'statsmodels'],
        'xarray': ['numpy<2', 'pandas<3', 'scipy', 'dask[array]', 'netCDF4', 'cftime',
                   'zarr<3', 'h5netcdf', 'bottleneck', 'fsspec', 'matplotlib'],
        'astropy': ['numpy<2', 'packaging', 'PyYAML', 'pyerfa', 'astropy-iers-data',
                    'pytest-astropy', 'pytest-xdist', 'scipy', 'asdf', 'asdf-astropy'],
        'hatch': ['hatchling','click','httpx','hyperlink','keyring','pexpect','platformdirs',
                  'pyproject-hooks','rich','shellingham','tomli-w','tomlkit','userpath',
                  'uv','virtualenv','zstandard','pytest-mock'],
        'optuna': ['alembic', 'colorlog', 'numpy<2', 'packaging', 'sqlalchemy',
                   'tqdm', 'PyYAML', 'scipy', 'pytest-mock', 'psutil'],
        'metaflow': ['requests', 'boto3', 'pandas<3', 'numpy<2', 'click', 'pytest-mock'],
        'mlflow': ['mlflow==3.5.1', 'pytest-asyncio', 'pytest-mock', 'pytest-env',
                   'moto[s3]', 'responses', 'freezegun', 'numpy<2', 'scikit-learn',
                   'matplotlib', 'google-cloud-storage', 'azure-storage-blob'],
    }
    if family not in families:
        raise ValueError(f'No checked CPU dependency profile for {repo}')
    extra = ('gcc', 'g++', 'libc6-dev') if family == 'xarray' else ()
    return build_dependencies(family, packages + families[family], system_packages=extra)


def build_dependencies(name, packages, base='python:3.12-slim', system_packages=()):
    tag = f'agent-loop-batch100-deps:{name}'
    if tag in native.image_ids():
        return tag
    context = RESOURCES / 'runtime' / name
    context.mkdir(parents=True, exist_ok=True)
    dockerfile = context / 'Dockerfile'
    requirement_file = context / 'requirements.lock.txt'
    initial = f'FROM {base}\n'
    if system_packages:
        initial += ('RUN apt-get -o Acquire::Retries=3 update && '
                    'apt-get install -y --no-install-recommends ' + shlex.join(system_packages)
                    + ' && rm -rf /var/lib/apt/lists/*\n')
    if requirement_file.is_file():
        dockerfile.write_text(initial + 'COPY requirements.lock.txt /tmp/requirements.lock.txt\n'
                              'RUN python -m pip install --no-cache-dir -r /tmp/requirements.lock.txt\n')
    else:
        dockerfile.write_text(
            initial +
            'RUN --mount=type=cache,id=agent-loop-batch100-wheels,target=/root/.cache/pip '
            'python -m pip install --retries 3 --timeout 35 ' + shlex.join(packages) + '\n'
        )
    result = native.docker('build', '--pull=false', '-t', tag, context, timeout=750, check=False)
    (context / 'build.log').write_bytes(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(f'Dependency build failed, see {context.relative_to(ROOT)}/build.log')
    locked = native.docker('run', '--rm', '--network', 'none', '--entrypoint', 'python',
                           tag, '-m', 'pip', 'freeze').stdout
    if not requirement_file.exists():
        requirement_file.write_bytes(locked)
    write_json(context / 'image.json', {'tag': tag, 'id': native.image_ids()[tag]})
    return tag


def evo_deps(row, source):
    family = row['repo'].split('/')[-1]
    if family == 'requests':
        return 'reference-bench-audit-evo-requests:20261126', '/opt/miniconda3/envs/testbed/bin/python'
    publisher = RUNS / 'evo-publisher-images.json'
    if publisher.is_file():
        pinned = next((item for item in native.read(publisher)
                       if item['instance_id'] == row['instance_id'] and item.get('registry_digest')), None)
        if pinned:
            tag = publisher_alias(pinned)
            if native.image_ids().get(tag) == pinned['registry_digest']:
                if family == 'dvc' and tag + '-declared-deps' in native.image_ids():
                    return tag + '-declared-deps', '/opt/miniconda3/envs/testbed/bin/python'
                py = native.docker('run', '--rm', '--platform', 'linux/amd64', '--network', 'none',
                                   '--entrypoint', '/bin/sh', tag,
                                   '-c', 'if test -x /opt/miniconda3/envs/testbed/bin/python; then '
                                         'printf "%s\n" /opt/miniconda3/envs/testbed/bin/python; '
                                         'else command -v python; fi', timeout=90).stdout.decode().strip()
                if not py.startswith('/'):
                    raise ValueError(f'Publisher Python environment unavailable for {row["instance_id"]}')
                return tag, py
    if family == 'pydantic':
        match = re.search(r'pydantic-core==([\w.]+)', (source / 'pyproject.toml').read_text())
        core = match.group(1)
        tag = f'agent-loop-batch50-evo-pydantic:{core}'
        if tag in native.image_ids():
            return tag, PY3
        original = f'agent-loop-batch100-deps:evo-pydantic-{core}'
        if original in native.image_ids():
            return build_dependencies('evo-pydantic-' + core + '-r3',
                                      ['cloudpickle==3.0.0'], base=original), PY3
        return build_dependencies('evo-pydantic-' + core + '-r2', [
            'pydantic-core==' + core, 'pytest==8.4.1', 'pytest-xdist', 'pytest-mock', 'cloudpickle',
            'pytest-benchmark', 'pytest-examples', 'pytest-pretty', 'hypothesis',
            'typing-extensions', 'typing-inspection', 'annotated-types', 'dirty-equals',
            'email-validator', 'faker', 'jsonschema', 'tzdata', 'eval-type-backport',
        ]), PY3
    if family == 'dask':
        version = row['end_version']
        return build_dependencies('evo-dask-' + version, [
            'dask[dataframe,array,distributed]==' + version, 'numpy<2', 'pandas<3',
            'pytest==8.4.1', 'pytest-xdist', 'pytest-mock', 'pytest-timeout', 'pytest-cov',
            'scipy', 'bokeh<3', 'psutil', 'hypothesis', 's3fs', 'numba',
        ]), PY3
    if family == 'modin':
        version = row['end_version']
        return build_dependencies('evo-modin-' + version, [
            'modin==' + version, 'numpy<2', 'pytest==8.4.1', 'pytest-xdist',
            'pytest-mock', 'pytest-timeout', 'pytest-cov', 'openpyxl', 'scipy',
        ]), PY3
    if family == 'dvc':
        version = row['end_version']
        return build_dependencies('evo-dvc-' + version, [
            'dvc[s3,ssh,gs,azure]==' + version, 'pytest==8.4.1', 'pytest-xdist',
            'pytest-mock', 'pytest-timeout', 'pytest-cov', 'pytest-test-utils',
            'moto[s3]', 'mock', 'pytest-benchmark', 'pytest-lazy-fixtures',
        ]), PY3
    raise ValueError(f'No compatible runtime profile for {family}')


def publisher_alias(entry):
    return 'agent-loop-batch100-deps:publisher-' + entry['registry_digest'].split(':')[-1][:12]


def long_system_deps():
    tag = 'agent-loop-batch50-riscv-deps:20261126'
    if tag in native.image_ids():
        return tag
    restored = 'agent-loop-batch100-deps:riscv'
    if restored in native.image_ids():
        return restored
    runtime = RESOURCES / 'runtime/riscv'
    runtime.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(OLD_RESOURCES / 'runtime-riscv/Dockerfile', runtime / 'Dockerfile')
    result = native.docker('build', '--pull=false', '-t', restored, runtime, timeout=750, check=False)
    (runtime / 'build.log').write_bytes(result.stdout + result.stderr)
    result.check_returncode()
    (runtime / 'dpkg-lock.txt').write_bytes(native.docker(
        'run', '--rm', '--network', 'none', '--entrypoint', 'dpkg-query', restored, '-W').stdout)
    write_json(runtime / 'image.json', {'tag': restored, 'id': native.image_ids()[restored]})
    return restored


def harden(task, case, provenance, source):
    dockerfile = task / 'environment/Dockerfile'
    if source == 'nl2':
        name = provenance['instance_id']
        modules = MODULES.get(name, [name.replace('-', '_')])
        write_json(task / 'environment/target-modules.json', modules)
        sanitizer = SANITIZER.replace(
            'import importlib.util,importlib.metadata,json,shutil,site\n',
            'import importlib.util,json,shutil,site\n'
            'try:\n import importlib.metadata as distribution_metadata\n'
            ' if not hasattr(distribution_metadata, "packages_distributions"):\n  raise ImportError\n'
            'except ImportError:\n import importlib_metadata as distribution_metadata\n',
        ).replace('importlib.metadata.', 'distribution_metadata.')
        (task / 'environment/sanitize.py').write_text(sanitizer)
        text = dockerfile.read_text()
        start, remaining = text.split('RUN rm -rf ', 1)
        _, finish = remaining.split('\n', 1)
        packaging = RESOURCES / 'offline-packaging'
        locked_wheels = native.read(packaging / 'origin.json')
        for wheel in locked_wheels:
            if native.sha(packaging / wheel['file']) != wheel['sha256']:
                raise ValueError(f'Package tool checksum mismatch: {wheel["file"]}')
        known_runtime = ''
        if name == 'flask-restful':
            known_runtime = (
                'RUN --mount=type=bind,from=packaging_tools,target=/tmp/packaging-tools '
                '/usr/local/bin/python -m pip install --no-index --no-deps '
                '--find-links=/tmp/packaging-tools Flask==1.1.4 Werkzeug==1.0.1 Jinja2==2.11.3 '
                'itsdangerous==1.1.0 click==7.1.2 MarkupSafe==2.0.1\n'
            )
            provenance['adaptations'].append('Install the missing Flask test dependency via locked Python 3.7 compatible wheels.')
        dockerfile.write_text(start + 'COPY target-modules.json /tmp/target-modules.json\n'
                              'COPY sanitize.py /tmp/sanitize.py\n'
                              'RUN --mount=type=bind,from=packaging_tools,target=/tmp/packaging-tools '
                              'if /usr/local/bin/python -c "import sys; assert sys.version_info >= (3,10)"; then '
                              '/usr/local/bin/python -c "import setuptools.build_meta, wheel" || '
                              '/usr/local/bin/python -m pip install --no-deps --no-index '
                              '--find-links=/tmp/packaging-tools setuptools==80.9.0 wheel==0.45.1; '
                              'elif /usr/local/bin/python -c "import sys; assert sys.version_info >= (3,8)"; then '
                              '/usr/local/bin/python -m pip install --no-deps --no-index '
                              '--find-links=/tmp/packaging-tools setuptools==67.8.0 wheel==0.42.0 '
                              'importlib_metadata==6.7.0 zipp==3.15.0 typing_extensions==4.7.1; else '
                              '/usr/local/bin/python -m pip install --no-deps --no-index '
                              '--find-links=/tmp/packaging-tools pip==24.0 setuptools==67.8.0 wheel==0.42.0 '
                              'importlib_metadata==6.7.0 zipp==3.15.0 typing_extensions==4.7.1; fi\n'
                              + known_runtime + 'RUN /usr/local/bin/python /tmp/sanitize.py\n'
                              'ENV PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PIP_USE_PEP517=1\n'
                              + finish)
        compose_file = task / 'environment/docker-compose.yaml'
        compose = yaml.safe_load(compose_file.read_text())
        compose['services']['main']['build']['additional_contexts'] = {'packaging_tools': str(packaging)}
        compose_file.write_text(yaml.safe_dump(compose, sort_keys=False))
        case['target_modules'] = modules
        provenance['offline_packaging_tools'] = locked_wheels
        provenance['adaptations'].append(
            'Target distributions removed and checked absent. Install hashed build tools only where '
            'the publisher image lacks them, then probe both editable project formats offline.')
        verifier = task / 'tests/test.sh'
        verifier.write_text(verifier.read_text().replace(
            'exec ', '/usr/local/bin/python /tests/offline-packaging.py\nexec ', 1))
        shutil.copyfile(ROOT / 'src/batch100_offline_packaging.py', task / 'tests/offline-packaging.py')
    if source in {'feature', 'evo'}:
        # BuildKit bind prevents complete starting source and hidden tests entering an image layer.
        text = dockerfile.read_text().replace(
            'COPY --from=task_source /source.tar.gz /tmp/source.tar.gz\n', '')
        python = case['python']
        text = text.replace(
            f'RUN {python} /tmp/sanitize.py',
            'RUN --mount=type=bind,from=task_source,source=/source.tar.gz,target=/tmp/source.tar.gz '
            f'{python} /tmp/sanitize.py')
        dockerfile.write_text(text)
        sanitizer = task / 'environment/sanitize.py'
        content = sanitizer.read_text().replace("'/tmp/source.tar.gz',", '')
        module = provenance['repository'].split('/')[-1].replace('-', '_')
        if module in {'requests', 'pydantic', 'sphinx', 'sympy', 'seaborn', 'fastapi', 'xarray',
                      'astropy', 'mlflow', 'optuna', 'metaflow', 'dvc', 'modin'}:
            content += (
                f'\nimport site\nfor _base in site.getsitepackages():\n'
                f' for _target in (Path(_base)/{module!r}, Path(_base)/{(module + ".py")!r}):\n'
                '  if _target.exists():\n'
                '   shutil.rmtree(_target) if _target.is_dir() else _target.unlink()\n'
            )
            case['global_target_modules'] = [module]
        sanitizer.write_text(content)
        provenance['adaptations'].append('Bind-mount pinned source at build time; no complete source archive in layers.')
    if source in {'feature', 'evo', 'nl2'}:
        spec_path = task / 'tests/verifier-spec.json'
        spec = native.read(spec_path)
        if source == 'feature' and provenance['repository'] in {'fastapi/fastapi', 'pypa/packaging'}:
            case['python'] = native.PY
            spec['python'] = native.PY
            path = task / 'tests/test.sh'
            path.write_text(path.read_text().replace(PY3, native.PY))
        if source == 'evo':
            row = next(row for row in STATIC_ROWS['evo'] if row['instance_id'] == provenance['instance_id'])
            original = ROOT / 'src/swe_evo_original_grading.py'
            spec.update(
                test_files=swe_evo_original_grading.get_test_directives(row),
                original_pytest_args=shlex.split(row['test_cmds'])[1:] + [
                    '-W', 'default::DeprecationWarning', '-W', 'default::pytest.PytestDeprecationWarning'],
                official_evo_parser=row['log_parser'],
                official_evo_required={key: row[key] for key in ('FAIL_TO_PASS', 'PASS_TO_PASS')},
                official_evo_grading_sha256=native.sha(original),
            )
            shutil.copyfile(original, task / 'tests/original_evo_grading.py')
            provenance['adaptations'].append('Original SWE-EVO harness selection, parser and grading vendored verbatim.')
            if case['base_image'].endswith('-declared-deps'):
                resolver = ROOT / 'src/batch100_dvc_runtime.py'
                shutil.copyfile(resolver, task / 'tests/dvc-runtime.py')
                verifier = task / 'tests/test.sh'
                verifier.write_text(verifier.read_text().replace(
                    'exec ', f'{case["python"]} /tests/dvc-runtime.py\nexec ', 1))
                provenance['adaptations'].append(
                    'Use the common compatible pygit2 release. Offline verifier installs dvc-data and '
                    'scmrepo from the sealed wheelhouse only if submitted project declarations require '
                    'a version change. Both submissions run the same original test body and scoring.')
                runtime = RESOURCES / 'runtime' / case['base_image'].split(':')[-1] / 'wheelhouse.sha256'
                provenance['release_wheelhouse_sha256'] = str(runtime.relative_to(ROOT))
        write_json(spec_path, spec)
    toml = task / 'task.toml'
    toml.write_text(toml.read_text().replace('batch50-static-v1', 'batch100-expansion-v1'))
    info = json.loads(native.docker('image', 'inspect', case['base_image']).stdout)[0]
    case['base_image_id'] = info['Id']
    provenance['base_image_id'] = info['Id']
    provenance['base_image_digests'] = info.get('RepoDigests')
    provenance['task_file_sha256'] = native.files(task)
    write_json(task / 'provenance.json', provenance)
    write_json(task / 'preflight-case.json', case)


def configure():
    # Reuse frozen adapter code while redirecting its mutable roots before any preparation.
    native.TASKS = TASKS
    native.OUT = RUNS / 'controls'
    native.TMP = WORK
    native.get_source = get_source
    native.feature_deps = feature_deps
    native.evo_deps = evo_deps
    native.long_system_deps = long_system_deps
    TASKS.mkdir(exist_ok=True)
    WORK.mkdir(exist_ok=True)
    for key in list(os.environ):
        if key.startswith(('OPENAI_', 'ANTHROPIC_', 'DEEPSEEK_', 'CODEX_AUTH', 'CLAUDE_CODE_OAUTH')):
            os.environ.pop(key)


def ensure_nl2_image(instance):
    tag = 'ghcr.io/multimodal-art-projection/nl2repobench/' + instance.lower() + ':1.0'
    if tag in native.image_ids():
        return
    log = RUNS / 'downloads' / (instance + '-retry.log')
    log.parent.mkdir(parents=True, exist_ok=True)
    # Reuse digest-verified blobs across same-source images.
    if (WORK / 'registry/manifests/funcy.json').is_file():
        try:
            pull_batch100_oci.pull(tag)
            return
        except Exception as exc:
            log.write_text(f'OCI recovery: {type(exc).__name__}: {exc}\n')
    result = native.docker('pull', '--platform', 'linux/amd64', tag, timeout=360, check=False)
    detail = result.stderr.decode(errors='replace')
    if result.returncode and re.search(r'short read|\bEOF\b|connection reset|TLS handshake', detail, re.I):
        with log.open('ab') as trace:
            trace.write(result.stdout + result.stderr)
        if not (WORK / 'registry/manifests/funcy.json').is_file():
            pull_batch100_oci.pull(tag)
            return
    result.check_returncode()


def prepare(source, instance):
    if instance in OLD_INSTANCES:
        raise ValueError('Frozen batch50 already contains this source instance')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', instance):
        raise ValueError('Invalid instance identifier')
    name = source + '-' + instance
    if source == 'pro':
        name = source + '-' + instance.removeprefix('instance_')
    task = TASKS / name
    revision = {'nl2': 'offline-packaging-v6', 'marathon': 'ubuntu-mirror-v2'}.get(source, 'v1')
    if source == 'nl2' and instance == 'flask-restful':
        revision = 'offline-packaging-v6-flask'
    if source == 'evo' and instance.startswith('pydantic__'):
        revision = 'pydantic-runtime-v3'
    if source == 'evo':
        publisher = RUNS / 'evo-publisher-images.json'
        if publisher.is_file():
            for item in native.read(publisher):
                if item['instance_id'] != instance or not item.get('registry_digest'):
                    continue
                candidate_tag = publisher_alias(item)
                if native.image_ids().get(candidate_tag) == item['registry_digest']:
                    revision = ('publisher-declared-deps-v1'
                                if candidate_tag + '-declared-deps' in native.image_ids()
                                else 'publisher-runtime-v1')
                    break
    if source == 'feature' and instance.startswith('optuna__'):
        revision = 'optuna-runtime-v2'
    if source == 'feature' and instance.startswith('pydata__xarray.'):
        revision = 'xarray-runtime-v3'
    marker = task / '.batch100-ready'
    if marker.is_file() and (marker.read_text() or 'v1') == revision:
        return native.read(task / 'preflight-case.json')
    if (task / 'preflight-case.json').exists():
        shutil.rmtree(task)
    if source == 'nl2':
        ensure_nl2_image(instance)
    case = PREPARERS[source](instance)
    task = ROOT / case['path']
    provenance = native.read(task / 'provenance.json')
    oci_log = WORK / 'registry/manifests' / (instance.lower() + '.json')
    if source == 'nl2' and oci_log.is_file():
        provenance['official_oci_recovery'] = native.read(oci_log)
        provenance['adaptations'].append(
            'Recovered original public OCI image; manifest SHA, config, and rootfs layers verified.')
    harden(task, case, provenance, source)
    (task / '.batch100-ready').write_text(revision)
    return case


def verifier_log(summary):
    result = summary.get('trial_result')
    if not result:
        return ''
    folder = (ROOT / result).parent / 'verifier'
    logs = []
    for name in ('pytest.txt', 'test-stdout.txt', 'test-stderr.txt', 'install.txt',
                 'run-script-stdout.txt', 'run-script-stderr.txt'):
        path = folder / name
        zpath = path.with_suffix('.txt.gz')
        if path.is_file():
            logs.append(path.read_text(errors='replace'))
        elif zpath.is_file():
            with gzip.open(zpath, 'rt', errors='replace') as stream:
                logs.append(stream.read())
    return '\n'.join(logs)


def classify(case, summaries):
    nop = summaries[0]
    oracle = summaries[1] if case['reference_available'] and len(summaries) > 1 else None
    failures = []
    for result, expected in [(nop, 0), *(([(oracle, 1)] if oracle else []))]:
        if result['status'] != 'completed' or result.get('reward_value') != expected:
            failures.append(f"{result['mode']}: {result['status']}, reward {result.get('reward_value')}, expected {expected}")
    if case['reference_available'] and oracle is None:
        failures.append('oracle missing')
    score = nop.get('score', {})
    details = {}
    text = verifier_log(nop)
    if case['id'].startswith('nl2-'):
        target = set(case['target_modules'])
        absent = {n.partition('.')[0] for n in MISSING_RE.findall(text)}
        packaged = 'BATCH100_OFFLINE_EDITABLE_OK' in text
        details.update(expected_missing_target_modules=sorted(target & absent),
                       other_missing_modules=sorted(absent - target), offline_editable_install=packaged)
        if score.get('status') != 'scored' or not (target & absent) or absent - target or not packaged:
            failures.append('NL2 blank result lacks target-only import failure or the offline installation probe')
    elif case['id'].startswith(('feature-', 'evo-')):
        missing = sorted(set(MISSING_RE.findall(text)))
        details['baseline_missing_modules'] = missing
        if score.get('status') != 'scored' or not score.get('tests') or score.get('collection_failure_without_junit'):
            failures.append('blank run did not produce genuine executed/collected test evidence')
        if missing and not case['id'].startswith('feature-'):
            failures.append('unexpected module missing in blank run: ' + ', '.join(missing))
        if case['id'].startswith('feature-'):
            missing_external = [module for module in missing
                                if module.partition('.')[0] not in case.get('global_target_modules', [])]
            if missing_external:
                failures.append('external module missing in blank run: ' + ', '.join(missing_external))
            row = next(row for row in STATIC_ROWS['feature'] if row['instance_id'] == case['id'].removeprefix('feature-'))
            f2p, p2p = set(row['FAIL_TO_PASS']), set(row['PASS_TO_PASS'])
            tests = score.get('test_cases', [])
            matched_fail = [x for x in tests if x['status'] in {'failed', 'error'} and
                            any((x.get('nodeid') or '').startswith(p) for p in f2p)]
            matched_regression_fail = [x for x in tests if x['status'] in {'failed', 'error'} and
                                       any((x.get('nodeid') or '').startswith(p) for p in p2p)]
            details.update(target_failures_with_paths=len(matched_fail),
                           regression_failures_with_paths=len(matched_regression_fail))
            if not matched_fail and not (score['errors'] > 0 and score['passed'] > 0):
                failures.append('baseline lacks an identifiable target failure')
            if matched_regression_fail:
                failures.append('blank run fails an explicitly retained regression')
        elif score.get('official_evo_report', {}).get('PASS_TO_PASS', {}).get('failure'):
            failures.append('blank run fails an explicitly retained regression')
        if oracle:
            value = oracle.get('score', {})
            details['oracle_counts'] = {k: value.get(k) for k in ('tests', 'passed', 'failures', 'errors', 'skipped')}
            if not value.get('trusted_tests_verified') or not value.get('passed'):
                failures.append('positive run lacks successful unchanged test evidence')
    elif case['id'].startswith('longcli-'):
        details.update(p2p_exit_code=score.get('p2p_exit_code'),
                       original_f2p_scores=score.get('original_f2p_scores'))
        if (score.get('status') != 'scored' or score.get('p2p_exit_code') != 0
                or score.get('f2p_parser_exit_code') != 0
                or not score.get('original_test_hashes_verified')
                or not score.get('original_f2p_scores')):
            failures.append('LongCLI did not pass original regression/integrity control')
    elif case['id'].startswith('marathon-'):
        def read_metrics(result):
            if not result or not result.get('trial_result'):
                return {}
            path = (ROOT / result['trial_result']).parent / 'verifier/metrics.json'
            return native.read(path) if path.is_file() else {}
        negative = read_metrics(nop)
        positive = read_metrics(oracle)
        details.update(blank_metrics=negative, oracle_metrics=positive)
        if case['id'] == 'marathon-vliw-kernel-optimization':
            if not negative.get('cycles') or negative['cycles'] < negative.get('cycle_target', 1250):
                failures.append('Blank VLIW run did not reach the original performance assertion')
            if not positive.get('cycles') or positive['cycles'] >= positive.get('cycle_target', 1250):
                failures.append('VLIW oracle did not reach the target cycle count')
        else:
            if negative.get('error') != 'decoder not found' and not (
                    negative.get('total_tests', 0) > negative.get('total_passed', 0)):
                failures.append('Published negative verifier did not reach decoder checks')
            if not positive.get('total_tests') or positive.get('total_passed') != positive.get('total_tests'):
                failures.append('Published positive verifier did not pass a nonempty test set')
    elif case['id'].startswith('scicode-'):
        details['blank_counts'] = score
        steps = score.get('steps', [])
        if score.get('status') != 'scored' or not score.get('tests') or not all(
                item['blank_missing_function'] for item in steps):
            failures.append('SciCode blank step did not fail at a requested function after fixture injection')
        if oracle:
            value = oracle.get('score', {})
            details['oracle_counts'] = value
            if value.get('passed', 0) <= 0 or value.get('passed') != score.get('tests'):
                failures.append('Positive SciCode reference did not pass the full original target set')
    elif case['id'].startswith('pro-'):
        data = {}
        for result in (nop, oracle):
            if not result or not result.get('trial_result'):
                continue
            location = (ROOT / result['trial_result']).parent / 'verifier'
            output = location / 'output.json'
            cases = native.read(output).get('tests', []) if output.is_file() else []
            status = verifier_log(result)
            data[result['mode']] = {'parsed_tests': len(cases),
                                    'output': str(output.relative_to(ROOT)) if output.is_file() else None}
            if not output.is_file() or re.search(r'patch (does not apply|failed)|ModuleNotFoundError|'
                                                 r'DockerError|command not found', status, re.I):
                failures.append(f"{result['mode']} did not confirm original SWE-bench Pro test injection/execution")
            if result is oracle and not cases:
                failures.append('SWE-bench Pro positive result has no parsed test cases')
        details['official_grading'] = data
    return failures, details


def run_control(case, attempt):
    attempted_case = dict(case, preflight_attempt=attempt)
    results = []
    for mode in ('nop', 'oracle') if case['reference_available'] else ('nop',):
        summary = asyncio.run(native.control(attempted_case, mode))
        results.append(summary)
        if mode == 'nop' and (summary['status'] != 'completed' or summary.get('reward_value') is None):
            break
    return results


def attempt(source, instance, *, retry=True):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', instance):
        raise ValueError('Invalid instance identifier')
    locks = WORK / 'attempt-locks'
    locks.mkdir(exist_ok=True)
    with (locks / f'{source}-{instance}.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _attempt(source, instance, retry=retry)


def _attempt(source, instance, *, retry):
    source_key = source + '-' + instance
    path = RUNS / 'attempts' / source_key
    path.mkdir(parents=True, exist_ok=True)
    earlier = sorted(path.glob('attempt-*.json'))
    previous = [native.read(p) for p in earlier]
    if any(report.get('eligible') for report in previous):
        return next(report for report in previous if report.get('eligible'))
    if not retry and previous and previous[-1].get('finished'):
        return previous[-1]
    sequence = 1 + max([int(p.stem.split('-')[-1]) for p in earlier], default=0)
    destination = path / f'attempt-{sequence}.json'
    report = {'source_key': source_key, 'source': source, 'instance_id': instance,
              'attempt': sequence, 'started': native.now(), 'status': 'running',
              'model_calls': 0, 'eligible': False}
    write_json(destination, report)
    try:
        native.guard()
        if source == 'feature':
            family = instance.split('.', 1)[0]
        elif source == 'evo':
            family = instance.rsplit('_', 2)[0]
        else:
            family = source if source in {'longcli', 'scicode', 'marathon'} else source_key
        lock = PREPARATION_LOCKS.setdefault(family, Lock())
        with lock:
            case = prepare(source, instance)
        report['task_id'], report['task_path'] = case['id'], case['path']
        write_json(destination, report)
        summaries = run_control(case, sequence)
        failures, details = classify(case, summaries)
        controls_dir = native.OUT / case['id']
        if sequence > 1:
            controls_dir /= f'attempt-{sequence}'
        report.update(status='qualified' if not failures else 'deferred',
                      eligible=not failures, reasons=failures, scoring_details=details,
                      reference_available=case['reference_available'], controls={
                          value['mode']: {
                              'summary': str((controls_dir / value['mode'] / 'summary.json').relative_to(ROOT)),
                              'reward': value.get('reward_value'), 'status': value['status'],
                          } for value in summaries
                      })
    except Exception as exc:
        logs = path / f'attempt-{sequence}.txt'
        logs.write_text(traceback.format_exc())
        if isinstance(exc, subprocess.CalledProcessError):
            with logs.open('ab') as stream:
                stream.write((exc.stdout or b'')[-12000:] + (exc.stderr or b'')[-12000:])
        report.update(status='error', reasons=[f'{type(exc).__name__}: {exc}'],
                      error_log=str(logs.relative_to(ROOT)))
    finally:
        report['finished'] = native.now()
        write_json(destination, report)
    print(source_key, report['status'], ', '.join(report.get('reasons', [])), flush=True)
    return report


def accepted_count():
    return sum(any(native.read(path).get('eligible') for path in candidate.glob('attempt-*.json'))
               for candidate in (RUNS / 'attempts').glob('*') if candidate.is_dir())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidates', nargs='*', help='source:instance or an ordered queue via --queue')
    parser.add_argument('--queue', type=Path)
    parser.add_argument('--concurrency', type=int, choices=(1, 2), default=1)
    parser.add_argument('--retry', action='store_true')
    parser.add_argument('--wait-driver', action='store_true',
                        help='Wait for an active expansion invocation before starting')
    parser.add_argument('--stop-after', type=int,
                        help='Stop scheduling when this many distinct candidates have qualified')
    args = parser.parse_args()
    batch100_p1.register(sys.modules[__name__])
    choices = [tuple(item.split(':', 1)) for item in args.candidates]
    if args.queue:
        choices.extend((row['source'], row['instance_id']) for row in native.read(args.queue)
                       if row['source'] in PREPARERS)
    if not choices or any(len(item) != 2 or item[0] not in PREPARERS for item in choices):
        parser.error('Choose recognized source:instance values or pass an ordered --queue')
    configure()
    with (WORK / 'driver.lock').open('a') as driver_lock:
        mode = fcntl.LOCK_EX if args.wait_driver else fcntl.LOCK_EX | fcntl.LOCK_NB
        fcntl.flock(driver_lock, mode)
        todo = []
        for item in dict.fromkeys(choices):
            logs = sorted((RUNS / 'attempts' / '-'.join(item)).glob('attempt-*.json'))
            if args.retry or not logs or not native.read(logs[-1]).get('finished'):
                todo.append(item)

        def work(item):
            pilot_id = {'scicode': '74', 'marathon': 'zstd-decoder'}.get(item[0])
            if pilot_id and item[1] != pilot_id:
                gate = RUNS / 'attempts' / f'{item[0]}-{pilot_id}'
                if not any(native.read(path).get('eligible') for path in gate.glob('attempt-*.json')):
                    print('P1 pilot pending', *item, flush=True)
                    return None
            if args.stop_after is None or accepted_count() < args.stop_after:
                return attempt(*item, retry=args.retry)
            return None

        # Shared source or dependency preparation is locked per family.
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            for i, result in enumerate(pool.map(work, todo), 1):
                if result and i % 5 == 0:
                    subprocess.run([sys.executable, str(ROOT / 'scripts/checkpoint_batch100.py')], check=True)


if __name__ == '__main__':
    main()
