"""Run independent no-model Harbor replays from a frozen task version."""
import argparse
import asyncio
import difflib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import tomllib
from zipfile import ZipFile

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import batch50_native as native
from scripts import checkpoint_batch100 as checkpoint
from scripts.expand_batch100 import verifier_log

ROOT = native.ROOT
TEMP_ROOT = Path('/private/tmp/agent-loop-batch100-work')
REFERENCES = ROOT / 'resources/batch100/references'
REFRUNS = ROOT / 'runs/batch100-references'
SAMPLE = ROOT / 'runs/20261127-sample10'
RECOVERABLE = {
    'T19': ['cs61_fa24_hw08/hw08.scm'],
    'T38': ['cs61_fa24_scheme/questions.scm', 'cs61_fa24_scheme/scheme_classes.py',
            'cs61_fa24_scheme/scheme_eval_apply.py', 'cs61_fa24_scheme/scheme_forms.py'],
}
PINNED_RELEASES = {
    'T04': ('justext', ('justext',)),
    'T23': ('tinydb', ('tinydb',)),
    'T48': ('tenacity', ('tenacity',)),
}
INSTALLED_MODULES = """
import importlib.util
from pathlib import Path
import json, sys
try:
    import importlib.metadata as metadata
except ImportError:
    try:
        import importlib_metadata as metadata
    except ImportError:
        metadata = None

modules = json.loads(sys.argv[1])
paths = {}
for name in modules:
    spec = importlib.util.find_spec(name)
    if not spec or not spec.origin:
        continue
    path = Path(spec.origin)
    path = path.parent if path.name == '__init__.py' else path
    if not path.is_absolute() or 'site-packages' not in path.parts:
        continue
    paths[name] = str(path)
top_levels = set(paths)
def first_component(path):
    first = path.split(',', 1)[0].split('/', 1)[0]
    return first[:-3] if first.endswith('.py') else first

if metadata:
    distributions = [
        {'name': dist.metadata['Name'], 'version': dist.version,
         'console_scripts': {entry.name: entry.value for entry in dist.entry_points
                             if entry.group == 'console_scripts'}}
        for dist in metadata.distributions()
        if top_levels & (set((dist.read_text('top_level.txt') or '').splitlines())
                         | {first_component(str(entry)) for entry in dist.files or ()})
    ]
else:
    import pkg_resources
    distributions = [
        {'name': dist.project_name, 'version': dist.version,
         'console_scripts': {name: str(entry).split('=', 1)[1].strip()
                             for name, entry in dist.get_entry_map('console_scripts').items()}}
        for dist in pkg_resources.working_set
        if top_levels & (set(dist.get_metadata_lines('top_level.txt') if dist.has_metadata('top_level.txt') else ())
                         | {first_component(entry) for entry in
                            (dist.get_metadata_lines('RECORD') if dist.has_metadata('RECORD') else ())})
    ]
print(json.dumps({'paths': paths, 'distributions': distributions}))
"""


def link_or_copy(old, new):
    try:
        os.link(old, new)
    except OSError:
        shutil.copy2(old, new)
    return new


def stage(task, solution, temporary):
    # Keep frozen Compose paths relative to the same project layout.
    material = temporary / task.relative_to(ROOT)
    material.parent.mkdir(parents=True)
    (temporary / 'resources').symlink_to(ROOT / 'resources', target_is_directory=True)
    shutil.copytree(task, material, copy_function=link_or_copy,
                    ignore=lambda path, names: {'solution'} if Path(path) == task else set())
    if solution and solution.is_dir():
        shutil.copytree(solution, material / 'solution', copy_function=link_or_copy)
    return material


def recover_model_reference(identifier, row):
    source = SAMPLE / 'model' / identifier / 'changed-files.tar.gz'
    evidence = SAMPLE / 'model' / identifier / 'changes.json'
    recorded = checkpoint.read(evidence)
    with tarfile.open(source) as archive:
        paths = sorted(entry.name for entry in archive if entry.isfile())
        if any(not entry.isfile() for entry in archive.getmembers()):
            raise ValueError(f'Non-file archive entries: {identifier}')
        for path in paths:
            actual = hashlib.sha256(archive.extractfile(path).read()).hexdigest()
            if actual != recorded[path]['after']:
                raise ValueError(f'Historical payload checksum mismatch: {path}')
    if paths != sorted(RECOVERABLE[identifier]):
        raise ValueError(f'Submission scope differs from the recorded permitted files: {paths}')
    dest = REFERENCES / identifier
    solution = dest / 'solution'
    solution.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, solution / 'submitted.tar.gz')
    (solution / 'solve.sh').write_text(
        '#!/bin/bash\nset -euo pipefail\n'
        'tar xzf /solution/submitted.tar.gz -C /app\n'
    )
    result = row['historical_model_result']
    if result['reward'] != 1:
        raise ValueError(f'Historical submission lacked a full score: {identifier}')
    origin = {
        'display_id': identifier, 'task_id': row['task_id'], 'kind': 'existing_model_submission',
        'adapted': False, 'adaptation_note': 'Original changed-file archive preserved, unpacked by Harbor oracle.',
        'archive_sha256': native.sha(source), 'archive_paths': paths,
        'source_archive': str(source.relative_to(ROOT)), 'source_diff_manifest': str(evidence.relative_to(ROOT)),
        'source_score': result, 'status': 'discovered', 'model_calls': 0,
    }
    return origin, solution


def recover_pinned_release(identifier, row, locked=None):
    if locked:
        if locked.get('task_id', row['task_id']) != row['task_id']:
            raise ValueError('Pinned upstream source belongs to a different frozen task')
        name, modules = locked['name'], locked['modules']
        pinned = locked
    else:
        name, modules = PINNED_RELEASES[identifier]
        pinned = checkpoint.read(SAMPLE / 'reserve-references.json')[name]
    dest = REFERENCES / identifier
    solution = dest / 'solution'
    solution.mkdir(parents=True, exist_ok=True)
    patch = SAMPLE / 'tinydb-local-packaging.patch' if name == 'tinydb' else None
    adapter = locked.get('build_backend_adapter') if locked else None
    adaptation = None
    archive_path = solution / 'upstream-production.tar.gz'
    with TemporaryDirectory(prefix=f'upstream-{identifier}-', dir=TEMP_ROOT) as temporary:
        temp = Path(temporary)
        cached = (Path(os.environ['BATCH100_SDIST_CACHE']) / f"{identifier}-{pinned['version']}.sdist"
                  if 'BATCH100_SDIST_CACHE' in os.environ else
                  TEMP_ROOT / 'upstream-wheel-sources' / f'{identifier}.tar.gz')
        archive_file = cached if cached.is_file() else temp / 'source.tar.gz'
        if not archive_file.is_file():
            subprocess.run(
                ['curl', '-fLsS', '--retry', '2', '--max-time', '90', '-o', str(archive_file), pinned['source']],
                check=True, timeout=190,
            )
        if native.sha(archive_file) != pinned['sha256']:
            raise ValueError('Source distribution checksum mismatch')
        with (tarfile.open(archive_file) if tarfile.is_tarfile(archive_file)
              else ZipFile(archive_file)) as archive:
            is_tar = isinstance(archive, tarfile.TarFile)
            members = archive.getmembers() if is_tar else archive.infolist()
            names = [member.name if is_tar else member.filename for member in members]
            prefixes = {Path(name).parts[0] for name in names if name}
            if len(prefixes) != 1:
                raise ValueError('Unexpected source distribution layout')
            prefix, = prefixes
            root = temp / prefix
            allowed = ('pyproject.toml', 'setup.py', 'setup.cfg', 'MANIFEST.in', 'README', 'README.md',
                       'README.rst', 'LICENSE', 'LICENSE.txt', 'LICENSE.md', 'COPYING',
                       'CHANGES.rst', 'CHANGELOG.rst', 'CHANGELOG.md', 'CHANGES.md',
                       'HISTORY.rst', 'HISTORY.md', 'VERSION', 'AUTHORS', 'AUTHORS.rst')
            additional_paths = set(pinned.get('additional_production_paths', []))
            module_paths = set(modules) | {name + '.py' for name in modules}
            for member, name_in_archive in zip(members, names):
                path = Path(name_in_archive)
                if len(path.parts) < 2:
                    continue
                _, scope, *remaining = path.parts
                if scope in module_paths or scope == 'src':
                    if {'tests', 'test'} & set(remaining):
                        continue
                if (scope in allowed or scope in module_paths or
                        (scope == 'src' and remaining and remaining[0] in module_paths) or
                        '/'.join(path.parts[1:]) in additional_paths):
                    if is_tar:
                        if not (member.isdir() or member.isfile()):
                            raise ValueError(f'Unexpected link in source distribution: {path}')
                        archive.extract(member, temp, filter='data')
                    elif not member.is_dir():
                        if path.is_absolute() or '..' in path.parts:
                            raise ValueError(f'Unexpected path in source distribution: {path}')
                        archive.extract(member, temp)
        original = native.files(root)
        if patch:
            subprocess.run(['git', 'apply', str(patch)], cwd=root, check=True)
            adaptation = dest / 'packaging-adaptation.patch'
            shutil.copy2(patch, adaptation)
        if adapter == 'hatch-to-setuptools':
            pyproject = root / 'pyproject.toml'
            before = pyproject.read_text()
            release = tomllib.loads(before)
            if (release['build-system']['build-backend'] != 'hatchling.build'
                    or release['project']['dynamic'] != ['version']):
                raise ValueError('Unexpected publisher metadata for the packaging adapter')
            build = ('[build-system]\nrequires = ["setuptools", "wheel"]\n'
                     'build-backend = "setuptools.build_meta"\n\n')
            after, builds = re.subn(r'(?ms)^\[build-system\]\n.*?(?=^\[|\Z)', build, before)
            after, versions = re.subn(r'(?m)^dynamic\s*=\s*\[\s*"version"\s*\]$',
                                     f'version = {json.dumps(pinned["version"])}', after)
            if (builds, versions) != (1, 1):
                raise ValueError('Packaging adapter could not locate the expected declarations')
            after += ('\n[tool.setuptools.packages.find]\ninclude = '
                      + json.dumps([name + '*' for name in modules]) + '\n')
            tomllib.loads(after)
            pyproject.write_text(after)
            adaptation = dest / 'packaging-adaptation.patch'
            adaptation.write_text(''.join(difflib.unified_diff(
                before.splitlines(keepends=True), after.splitlines(keepends=True),
                fromfile='a/pyproject.toml', tofile='b/pyproject.toml')))
        if adapter in {'setuptools-metadata', 'setuptools-bundled'}:
            adaptation = offline_setuptools(root, pinned, modules, dest)
        if adaptation:
            adapted = native.files(root)
            diff = {key for key in set(original) | set(adapted) if original.get(key) != adapted.get(key)}
            allowed_changes = ({'pyproject.toml', 'setup.py', 'setup.cfg', 'pytest.ini'}
                               if adapter in {'setuptools-metadata', 'setuptools-bundled'}
                               else {'pyproject.toml'})
            if adapter == 'setuptools-bundled':
                diff = {key for key in diff if not key.startswith('_offline_build/')}
            if not diff or not diff <= allowed_changes:
                raise ValueError('Packaging adaptation changed production files')
        native.archive(root, archive_path)
    (solution / 'solve.sh').write_text(
        '#!/bin/bash\nset -euo pipefail\ntar xzf /solution/upstream-production.tar.gz -C /workspace\n'
    )
    origin = {
        'display_id': identifier, 'task_id': row['task_id'],
        'kind': 'matched_upstream_release', 'adapted': bool(adaptation),
        'origin': pinned, 'production_files_before_packaging': original,
        'archive_sha256': native.sha(archive_path), 'status': 'discovered', 'model_calls': 0,
    }
    if adaptation:
        origin['adaptation_path'] = str(adaptation.relative_to(ROOT))
        origin['adaptation_sha256'] = native.sha(adaptation)
    return origin, solution


def offline_setuptools(root, pinned, modules, destination):
    """Package the recovered source without unavailable offline build backends."""
    packaging = ['pyproject.toml', 'setup.py', 'setup.cfg']
    before = {name: (root / name).read_text() for name in packaging if (root / name).is_file()}
    old_project = tomllib.loads(before.get('pyproject.toml', ''))
    entrypoints = dict(old_project.get('project', {}).get('scripts', {}))
    entrypoints.update(old_project.get('tool', {}).get('poetry', {}).get('scripts', {}))
    entrypoints.update(pinned.get('console_scripts', {}))
    source = root / 'src' if (root / 'src').is_dir() else root
    packages = [name for name in modules if (source / name / '__init__.py').is_file()]
    singles = [name for name in modules if (source / (name + '.py')).is_file()]
    if set(packages + singles) != set(modules):
        raise ValueError('Missing modules for offline packaging')
    # setup.py also works with the old setuptools releases in older frozen images.
    setup = (
        'from setuptools import find_packages, setup\n\n'
        f'packages = find_packages({str(source.relative_to(root))!r}, '
        f'include={packages + [name + ".*" for name in packages]!r})\n'
        'setup(\n'
        f'    name={pinned["name"]!r},\n    version={pinned["version"]!r},\n'
        f'    packages=packages, py_modules={singles!r},\n'
        f'    package_dir={{"": {str(source.relative_to(root))!r}}},\n'
        '    package_data={"": ["*", "**/*"]}, include_package_data=True,\n'
        f'    entry_points={{"console_scripts": {[name + "=" + value for name, value in entrypoints.items()]!r}}},\n'
        ')\n'
    )
    for name in packaging:
        (root / name).unlink(missing_ok=True)
    (root / 'setup.py').write_text(setup)
    if pinned.get('keep_upstream_asyncio_mode'):
        mode = old_project.get('tool', {}).get('pytest', {}).get('ini_options', {}).get('asyncio_mode')
        if mode != 'auto':
            raise ValueError('Upstream asyncio test discovery was not configured as expected')
        (root / 'pytest.ini').write_text('[pytest]\nasyncio_mode = auto\n')
        packaging.append('pytest.ini')
    if pinned['build_backend_adapter'] == 'setuptools-bundled':
        add_offline_build_backend(root)
    diff = destination / 'packaging-adaptation.patch'
    diff.write_text(''.join(
        line
        for name in packaging
        for line in difflib.unified_diff(
            before.get(name, '').splitlines(keepends=True),
            ((root / name).read_text() if (root / name).exists() else '').splitlines(keepends=True),
            fromfile='a/' + name, tofile='b/' + name)
    ))
    return diff


def add_offline_build_backend(root):
    """Embed the locked build tools without changing the frozen environment."""
    source = ROOT / 'resources/batch100/offline-packaging'
    provenance = checkpoint.read(source / 'origin.json')
    tools = {entry['file']: entry['sha256'] for entry in provenance}
    backend = root / '_offline_build'
    backend.mkdir()
    for wheel in ('setuptools-80.9.0-py3-none-any.whl', 'wheel-0.45.1-py3-none-any.whl'):
        if native.sha(source / wheel) != tools[wheel]:
            raise ValueError(f'Bundled build tool differs: {wheel}')
        with ZipFile(source / wheel) as distribution:
            for member in distribution.infolist():
                components = Path(member.filename).parts
                if {'test', 'tests', 'solution'} & set(components):
                    continue
                distribution.extract(member, backend / 'vendor')
    (backend / 'loader.py').write_text(
        'from pathlib import Path\n'
        'import sys\n\n'
        'sys.path.insert(0, str(Path(__file__).parent / "vendor"))\n'
        'from setuptools.build_meta import *\n'
    )
    (root / 'pyproject.toml').write_text(
        '[build-system]\nrequires = []\nbuild-backend = "loader"\n'
        'backend-path = ["_offline_build"]\n'
    )


def recover_publisher_reference(identifier, row):
    case = checkpoint.read(ROOT / row['task_path'] / 'preflight-case.json')
    modules = case.get('target_modules')
    if not modules:
        raise ValueError('No frozen top-level target module map')
    image = case['base_image']
    actual = native.image_ids().get(image)
    if not actual:
        native.docker('pull', '--platform', 'linux/amd64', image, timeout=480)
        actual = native.image_ids()[image]
    if case.get('base_image_id') and actual != case['base_image_id']:
        raise ValueError('Current publisher image differs from the frozen image')
    raw = native.docker(
        'run', '--rm', '--platform', 'linux/amd64', '--user', '0:0', '--network', 'none',
        '--entrypoint', '/usr/local/bin/python', image, '-c', INSTALLED_MODULES, json.dumps(modules),
        timeout=100,
    ).stdout
    probe = json.loads(raw)
    if set(probe['paths']) != set(modules) or len(probe['distributions']) != 1:
        raise ValueError('Publisher image has no complete, single installed target distribution')
    package = probe['distributions'][0]
    for location in probe['paths'].values():
        if not location.startswith('/usr/local/lib/python') or '/site-packages/' not in location:
            raise ValueError('Unexpected installed module path')
    dest = REFERENCES / identifier
    solution = dest / 'solution'
    solution.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=f'publisher-{identifier}-', dir=TEMP_ROOT) as scratch:
        staged = Path(scratch)
        container = native.docker('create', '--platform', 'linux/amd64', '--network', 'none',
                                  image, 'true').stdout.decode().strip()
        try:
            for path in probe['paths'].values():
                native.docker('cp', container + ':' + path, staged / Path(path).name, timeout=90)
        finally:
            native.docker('rm', container, check=False)
        before_hashes = native.files(staged)
        if any(p.is_symlink() for p in staged.rglob('*')):
            raise ValueError('Installed payload has symbolic links requiring source review')
        components = [p.stem for p in staged.iterdir() if p.is_file() and p.suffix == '.py']
        directories = [p.name for p in staged.iterdir() if p.is_dir()]
        if any(p.suffix in {'.so', '.pyd'} for p in staged.rglob('*')):
            raise ValueError('Installed binary extension requires a source build')
        meta = ('[build-system]\nrequires = ["setuptools", "wheel"]\n'
                'build-backend = "setuptools.build_meta"\n\n'
                f'[project]\nname = {json.dumps(package["name"])}\n'
                f'version = {json.dumps(package["version"])}\n')
        if package['console_scripts']:
            meta += '\n[project.scripts]\n' + ''.join(
                f'{json.dumps(key)} = {json.dumps(value)}\n'
                for key, value in sorted(package['console_scripts'].items()))
        meta += '\n[tool.setuptools]\npy-modules = ' + json.dumps(components) + '\n'
        meta += 'include-package-data = true\n\n'
        if directories:
            meta += '[tool.setuptools.packages.find]\ninclude = ' + json.dumps(
                [directory + '*' for directory in sorted(directories)]) + '\n'
            meta += '\n[tool.setuptools.package-data]\n"*" = ["*", "**/*"]\n'
        (staged / 'pyproject.toml').write_text(meta)
        (dest / 'packaging-adaptation.toml').write_text(meta)
        native.archive(staged, solution / 'publisher-package.tar.gz')
    (solution / 'solve.sh').write_text(
        '#!/bin/bash\nset -euo pipefail\n'
        'tar xzf /solution/publisher-package.tar.gz -C /workspace\n'
    )
    source = checkpoint.read(ROOT / row['task_path'] / 'provenance.json')
    origin = {
        'display_id': identifier, 'task_id': row['task_id'], 'kind': 'official_publisher_installation',
        'adapted': True, 'status': 'discovered', 'model_calls': 0,
        'package': package, 'source_image': image, 'source_image_id': actual,
        'source_registry_digests': source.get('base_image_digests'),
        'source_path_by_module': probe['paths'],
        'production_files_before_packaging': before_hashes,
        'adaptation_path': str((dest / 'packaging-adaptation.toml').relative_to(ROOT)),
        'adaptation_note': 'Package the original installed production files as an offline editable project. '
                           'No modification to the recovered production modules.',
        'archive_sha256': native.sha(solution / 'publisher-package.tar.gz'),
    }
    return origin, solution


def retag(material, identifier):
    target = material / 'environment/docker-compose.yaml'
    compose = yaml.safe_load(target.read_text())
    digest = hashlib.sha256(identifier.encode()).hexdigest()[:16]
    compose['services']['main']['image'] = f'hb__b50-{digest}:local'
    target.unlink()
    target.write_text(yaml.safe_dump(compose, sort_keys=False))


def usable_baseline(row, frozen_files):
    control = row['controls']['nop']
    location = ROOT / control['summary']
    try:
        summary = checkpoint.read(location)
        manifest = checkpoint.read(location.parent / 'task-input-manifest.json')
    except OSError:
        return None
    if (manifest == frozen_files and summary.get('reward_value') == 0
            and summary.get('native_harbor') and not summary.get('model_calls')
            and summary.get('status') == 'completed'
            and (location.parent / 'submission-manifest.json').is_file()
            and all(summary['lifecycle'].get(key) for key in
                    ('offline', 'hidden_tests_and_solution_absent',
                     'submission_frozen', 'separate_verifier_after_agent_stopped'))):
        return summary, location
    return None


def pull_frozen_base(tag, expected, platform):
    if not tag.startswith('ghcr.io/') or not re.fullmatch(r'sha256:[a-f0-9]{64}', expected):
        raise ValueError(f'No public frozen digest can be restored for {tag}')
    repository = tag.rsplit(':', 1)[0]
    pinned = f'{repository}@{expected}'
    print(f'Pulling frozen base {pinned} ({platform})', flush=True)
    native.docker('pull', '--platform', platform, pinned, timeout=600)
    actual = native.docker('image', 'inspect', '--format', '{{.Id}}', pinned).stdout.decode().strip()
    if actual != expected:
        raise ValueError(f'Pulled image ID differs from the frozen digest: {actual}')
    native.docker('tag', pinned, tag)


def check_base(case, frozen, *, fetch_missing=False):
    image = case['base_image']
    runtime_locks = checkpoint.read(checkpoint.OLD_CONFIG / 'runtime-lock.json')['images']
    lock = runtime_locks.get(image, {}) if frozen.parent.name == 'batch50' else {}
    source = checkpoint.read(frozen / 'provenance.json')
    expected = case.get('base_image_id') or lock.get('content_id') or source.get('base_image_id')
    installed = native.image_ids()
    if expected and image not in installed and fetch_missing:
        compose = yaml.safe_load((frozen / 'environment/docker-compose.yaml').read_text())
        pull_frozen_base(image, expected, compose['services']['main']['platform'])
        installed = native.image_ids()
    for tag in {image, lock.get('locked', image)}:
        if expected and installed.get(tag) != expected:
            raise ValueError(f"Frozen base for {case['id']} differs or is missing: {tag} "
                             f"(expected {expected}, found {installed.get(tag)})")


def frozen_inputs(row):
    task = ROOT / row['task_path']
    config = checkpoint.OLD_CONFIG if task.parent.name == 'batch50' else checkpoint.CONFIG
    manifest = checkpoint.read(config / 'final-manifest.json')['tasks']
    entry = next(item for item in manifest if item['task_id'] == row['task_id'])
    actual = native.files(task)
    if actual != entry['task_inputs']:
        raise ValueError('Frozen package fingerprint differs for ' + row['display_id'])
    return actual


def replay(identifier, row, solution, origin, *,
           repeat=False, reuse_baseline=False, empty_only=False, intake=False, fetch_missing=False):
    case_id = 'b100-reference-' + identifier.lower()
    location = REFRUNS / 'controls' / case_id
    attempts = [1] if location.exists() else []
    attempts.extend(int(path.name.split('-')[1]) for path in location.glob('attempt-*') if path.is_dir())
    number = max(attempts, default=0) + 1
    if origin.get('status') == 'validated' and not repeat:
        return origin
    original_inputs = frozen_inputs(row)
    native.OUT = REFRUNS / 'controls'
    native.TMP = TEMP_ROOT
    with TemporaryDirectory(prefix=f'replay-{identifier}-', dir=TEMP_ROOT) as scratch:
        frozen = ROOT / row['task_path']
        material = stage(frozen, solution, Path(scratch))
        case = checkpoint.read(material / 'preflight-case.json')
        case.update(id=case_id, path=str(material), reference_available=True, preflight_attempt=number)
        retag(material, case_id)
        native.guard()
        check_base(case, frozen, fetch_missing=fetch_missing)
        controls = location if number == 1 else location / f'attempt-{number}'
        paths = {mode: controls / mode / 'summary.json' for mode in ('nop', 'oracle')}
        earlier = usable_baseline(row, original_inputs) if reuse_baseline and not repeat else None
        if earlier:
            baseline, paths['nop'] = earlier
        else:
            baseline = asyncio.run(native.control(case, 'nop'))
        if empty_only:
            return {'display_id': identifier, 'task_id': row['task_id'],
                    'attempt': number, 'model_calls': 0,
                    'status': baseline['status'], 'reward': baseline.get('reward_value'),
                    'summary': str(paths['nop'].relative_to(ROOT))}
        oracle = asyncio.run(native.control(case, 'oracle'))
        results = {'nop': baseline, 'oracle': oracle}
        errors = []
        for mode, score in results.items():
            if score['status'] != 'completed' or score.get('reward_value') != int(mode == 'oracle'):
                errors.append(f"{mode}: {score['status']}, reward {score.get('reward_value')}")
            life = score.get('lifecycle', {})
            if not all(life.get(key) for key in ('offline', 'hidden_tests_and_solution_absent',
                                               'submission_frozen', 'separate_verifier_after_agent_stopped')):
                errors.append(f'{mode}: missing frozen, isolated verifier lifecycle proof')
            if intake:
                continue
            if row['task_id'].startswith('longcli-'):
                original = score.get('score', {})
                if (original.get('p2p_exit_code') != 0 or
                        not original.get('original_f2p_scores') or
                        not original.get('original_test_hashes_verified')):
                    errors.append(f'{mode}: missing original LongCLI regression or scoring evidence')
            if row['task_id'].startswith('nl2-'):
                original = score.get('score', {})
                if original.get('status') != 'scored' or not original.get('trusted_tests_verified'):
                    errors.append(f'{mode}: missing original test-injection evidence')
                elif mode == 'oracle' and (
                        original.get('install_exit_code') != 0 or not original.get('passed')):
                    errors.append('oracle: no passing independently installed test cases')
                elif mode == 'nop':
                    absent = re.findall(r"No module named ['\"]([^'\"]+)['\"]", verifier_log(score))
                    missing = {name.split('.')[0] for name in absent} & set(case['target_modules'])
                    target_absence = life.get('target_implementation_absent', {})
                    blank = (set(target_absence) == set(case['target_modules'])
                             and all(target_absence.values()) and original.get('passed', 0) == 0)
                    if not (missing or blank):
                        errors.append('nop: zero lacks evidence of the missing target')
            if row['task_id'].startswith('scicode-'):
                original = score.get('score', {})
                steps = original.get('steps', [])
                if (not steps or original.get('skipped') != 0 or
                        sum(step.get('case_count', 0) for step in steps) != original.get('tests')):
                    errors.append(f'{mode}: no complete original SciCode scoring evidence')
                if mode == 'nop' and not (steps and all(step.get('blank_missing_function') for step in steps)):
                    errors.append('nop: scoring did not reach the expected missing target functions')
                if mode == 'oracle' and not (original.get('passed') and original['passed'] == original.get('tests')):
                    errors.append('oracle: did not pass all SciCode tests')
        deltas = {}
        if all((path.parent / 'submission-manifest.json').is_file() for path in paths.values()):
            before = checkpoint.read(paths['nop'].parent / 'submission-manifest.json')
            after = checkpoint.read(paths['oracle'].parent / 'submission-manifest.json')
            deltas = {key: {'before': before.get(key), 'after': after.get(key)}
                      for key in sorted(set(before) | set(after)) if before.get(key) != after.get(key)}
            if not intake and any(set(Path(path).parts) & {'test', 'tests', 'solution'} for path in deltas):
                errors.append('Oracle payload changed files below a tests or solution directory')
        else:
            errors.append('Missing complete frozen-submission manifests for the replay')
        if origin.get('kind') == 'self_authored':
            prefix = ''
            if row['task_id'].startswith('longcli-'):
                prefix = checkpoint.read(material / 'tests/batch-spec.json')['project'] + '/'
            expected = {prefix + path: record for path, record in origin['input_changes'].items()}
            if deltas != expected:
                errors.append('Self-authored submission differs from the recorded scope')
        origin.update(
            status='validated' if not errors else 'failed_harbor', attempt=number,
            errors=errors, solution=str(solution.relative_to(ROOT)), solution_sha256=native.files(solution),
            controls={mode: {
                'summary': str(paths[mode].relative_to(ROOT)),
                **({'reused_frozen_baseline': True} if mode == 'nop' and earlier else {}),
                'reward': score.get('reward_value'), 'score': {
                    key: value for key, value in score.get('score', {}).items()
                    if key in {'status', 'tests', 'passed', 'failures', 'errors', 'skipped',
                               'original_f2p_scores', 'p2p_exit_code', 'install_exit_code'}
                },
            } for mode, score in results.items()},
        )
        origin['submitted_diffs'] = list(deltas)
    return origin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('task_ids', nargs='+')
    parser.add_argument('--locked-releases', action='store_true',
                        help='Replay the specific upstream releases located after publisher lookup.')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--recheck', action='store_true',
                       help='Replay an already verified reference without changing its registration.')
    modes.add_argument('--nop', action='store_true', help='Run only the frozen empty-start control.')
    parser.add_argument('--pull-missing', action='store_true',
                        help='Allow the requested recheck to fetch a missing frozen public base by digest.')
    args = parser.parse_args()
    if args.pull_missing and not (args.nop or args.recheck):
        parser.error('--pull-missing requires --nop or --recheck')
    selection = checkpoint.read(checkpoint.CONFIG / 'combined-index.json')
    verified = checkpoint.read(checkpoint.CONFIG / 'verified-final.json')
    if selection['task_count'] != 100 or not verified['deep_review_verified']:
        raise ValueError('Complete the 100-task selection and deep review before supplementing references')
    rows = {row['display_id']: row for row in selection['tasks']}
    releases = (checkpoint.read(checkpoint.CONFIG / 'reference-upstream-lock.json')
                if args.locked_releases else {})
    TEMP_ROOT.mkdir(exist_ok=True)
    destination = REFERENCES / 'supplemental-index.json'
    for key in tuple(os.environ):
        if key.startswith(('OPENAI_', 'ANTHROPIC_', 'DEEPSEEK_', 'CODEX_AUTH', 'CLAUDE_CODE_OAUTH')):
            os.environ.pop(key)
    control_failed = False
    with (TEMP_ROOT / 'reference-driver.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        records = checkpoint.read(destination) if destination.exists() else {}
        for identifier in args.task_ids:
            row = rows[identifier]
            destination_dir = REFERENCES / identifier
            origin = {'display_id': identifier, 'task_id': row['task_id'], 'model_calls': 0}
            origin_path = destination_dir / 'origin.json'
            previous = checkpoint.read(origin_path) if origin_path.exists() else {}
            if args.nop:
                report = replay(identifier, row, None, origin, empty_only=True,
                                fetch_missing=args.pull_missing)
                print(json.dumps(report, ensure_ascii=False), flush=True)
                control_failed |= report['status'] != 'completed' or report['reward'] != 0
                continue
            if args.recheck:
                intake = row['reference_evidence'] == 'A'
                if intake:
                    if row.get('reference_index'):
                        previous = checkpoint.read(ROOT / row['reference_index'])
                    else:
                        previous = {'status': 'validated', 'kind': row['reference_kind'],
                                    'solution': row['task_path'] + '/solution'}
                if previous.get('status') != 'validated':
                    raise ValueError(f'No validated isolated reference for {identifier}')
                solution = ROOT / previous['solution']
                expected = previous.get('solution_sha256')
                if not expected and intake:
                    observed = frozen_inputs(row)
                    expected = {key.removeprefix('solution/'): value for key, value in observed.items()
                                if key.startswith('solution/')}
                if not expected or expected != native.files(solution):
                    raise ValueError(f'Isolated reference payload differs: {identifier}')
                report = replay(identifier, row, solution, previous, repeat=True, intake=intake,
                                fetch_missing=args.pull_missing)
                receipt = REFRUNS / 'rechecks' / identifier / f'attempt-{report["attempt"]}.json'
                checkpoint.write(receipt, report)
                print(identifier, report['status'], json.dumps(report['errors'], ensure_ascii=False), flush=True)
                control_failed |= report['status'] != 'validated'
                continue
            if identifier in records and records[identifier]['status'] == 'validated':
                continue
            try:
                if previous.get('kind') == 'self_authored':
                    origin, solution = previous, destination_dir / 'solution'
                elif identifier in RECOVERABLE:
                    origin, solution = recover_model_reference(identifier, row)
                elif identifier in PINNED_RELEASES:
                    origin, solution = recover_pinned_release(identifier, row)
                elif identifier in releases and releases[identifier]['status'] == 'located':
                    origin, solution = recover_pinned_release(identifier, row, releases[identifier])
                elif row['task_id'].startswith('nl2-'):
                    origin, solution = recover_publisher_reference(identifier, row)
                else:
                    solution = destination_dir / 'solution'
                    origin = checkpoint.read(solution.parent / 'origin.json')
                checkpoint.write(destination_dir / 'origin.json', origin)
                origin = replay(identifier, row, solution, origin)
                if origin.get('kind') == 'self_authored' and origin.get('status') == 'validated':
                    first_pass = origin['controls']
                    origin = replay(identifier, row, solution, origin, repeat=True)
                    origin['first_clean_replay'] = first_pass
            except Exception as exception:
                origin.update(status='failed_setup', errors=[f'{type(exception).__name__}: {exception}'])
            if previous and previous.get('status') != 'validated' and previous.get('kind') != 'self_authored':
                origin['previous_searches'] = previous.get('previous_searches', []) + [
                    {key: previous[key] for key in ('status', 'kind', 'errors', 'origin', 'controls')
                     if key in previous}]
            checkpoint.write(destination_dir / 'origin.json', origin)
            records[identifier] = origin
            checkpoint.write(destination, records)
            print(identifier, origin['status'], json.dumps(origin.get('errors', []), ensure_ascii=False), flush=True)
    if control_failed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
