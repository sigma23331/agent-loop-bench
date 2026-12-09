"""Sanitize the agent image and seal publisher tests only in the verifier image."""
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import shutil
import site
import subprocess
import sys


WORKSPACE = Path('/workspace')
INPUT = Path('/opt/nl2-build')
SEALED = Path('/opt/nl2-sealed')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal_tests(settings):
    SEALED.mkdir(mode=0o755)
    requested = sorted(set(settings['test_roots']) | {name for name in ('pytest.ini', 'conftest.py')
                                                      if (WORKSPACE / name).is_file()})
    hashes = {}
    for name in requested:
        source = WORKSPACE / name
        if source.is_symlink() or not source.exists():
            raise RuntimeError('Official test path missing or unsafe: ' + name)
        paths = [source] if source.is_file() else sorted(source.rglob('*'))
        for path in paths:
            relative = path.relative_to(WORKSPACE)
            if path.is_symlink():
                raise RuntimeError('Symlink in official tests: ' + str(relative))
            if not path.is_file() or any(x in {'.git', '__pycache__'} for x in relative.parts):
                continue
            output = SEALED / 'files' / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(path.read_bytes())
            output.chmod(0o755 if path.stat().st_mode & 0o111 else 0o644)
            hashes[relative.as_posix()] = digest(output)
    if not any(name.endswith('.py') for name in hashes):
        raise RuntimeError('Official tests contain no Python files')
    (SEALED / 'manifest.json').write_text(json.dumps(dict(files=hashes, roots=requested), sort_keys=True))


def package_tools():
    available = subprocess.run([sys.executable, '-I', '-c', 'import setuptools.build_meta, wheel'])
    if available.returncode == 0 and sys.version_info >= (3, 9):
        return
    manifest = json.loads((INPUT / 'packaging.json').read_text())
    wheels = INPUT / 'wheels'
    for entry in manifest:
        if digest(wheels / entry['file']) != entry['sha256']:
            raise RuntimeError('Invalid offline wheel hash')
    if sys.version_info >= (3, 9):
        pins = ['setuptools==80.9.0', 'wheel==0.45.1']
    elif sys.version_info >= (3, 7):
        pins = ['pip==24.0', 'setuptools==67.8.0', 'wheel==0.42.0',
                'importlib_metadata==6.7.0', 'zipp==3.15.0', 'typing_extensions==4.7.1']
    else:
        raise RuntimeError('Unsupported publisher Python version')
    subprocess.run([sys.executable, '-I', '-m', 'pip', 'install', '--no-index', '--no-deps',
                    '--find-links', str(wheels), *pins], check=True)


def remove_target(settings):
    subprocess.run([sys.executable, '-I', '-m', 'pip', 'uninstall', '-y',
                    *settings['distribution_names']], check=True)
    for name in settings['module_names']:
        for base in site.getsitepackages():
            root = Path(base)
            for path in (root / name, root / (name + '.py')):
                if path.is_symlink() or path.is_file():
                    path.unlink()
                elif path.is_dir():
                    shutil.rmtree(path)
        importlib.invalidate_caches()
        if importlib.util.find_spec(name) is not None:
            raise RuntimeError('Target import survived environment cleanup: ' + name)


def main():
    settings = json.loads((INPUT / 'settings.json').read_text())
    if sys.argv[1] == 'verifier':
        seal_tests(settings)
    if WORKSPACE.is_symlink() or not WORKSPACE.is_dir():
        raise RuntimeError('Publisher workspace missing or unsafe')
    shutil.rmtree(WORKSPACE)
    WORKSPACE.mkdir()
    shutil.rmtree('/root/.cache/pip', ignore_errors=True)
    remove_target(settings)
    package_tools()
    for dependency in settings['require_modules']:
        if importlib.util.find_spec(dependency) is None:
            raise RuntimeError('Missing original test dependency: ' + dependency)
    subprocess.run(['mkdir', '-p', '/tmp/nl2-home'], check=True)
    subprocess.run(['chown', '1000:1000', str(WORKSPACE), '/tmp/nl2-home'], check=True)


if __name__ == '__main__':
    main()
