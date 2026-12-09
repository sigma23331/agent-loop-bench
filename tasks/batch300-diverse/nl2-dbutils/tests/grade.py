"""Grade in an independent verifier using the publisher's sealed test set."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

WORKSPACE = Path('/workspace')
SEALED = Path('/opt/nl2-sealed')
LOGS = Path('/logs/verifier')
SETTINGS = Path('/tests/scoring.json')


def remove(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def contained(root, relative):
    path = root
    for part in Path(relative).parts:
        path = path / part
        if path.is_symlink():
            raise ValueError('Artifact contains a symlink on a trusted path')
    return path


def restore(manifest):
    for relative in manifest['roots']:
        remove(contained(WORKSPACE, relative))
    for relative, expected in manifest['files'].items():
        trusted = SEALED / 'files' / relative
        if hashlib.sha256(trusted.read_bytes()).hexdigest() != expected:
            raise ValueError('Pinned test file hash mismatch')
        target = contained(WORKSPACE, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(trusted, target)


def drop_privileges():
    os.setgroups([])
    os.setgid(1000)
    os.setuid(1000)


def run(args, filename, timeout, extra_env=None):
    env = dict(os.environ, PYTHONPATH='/workspace:/workspace/src')
    env.update(extra_env or {})
    with (LOGS / filename).open('w') as output:
        return subprocess.run(args, cwd=str(WORKSPACE), env=env, preexec_fn=drop_privileges,
                              timeout=timeout, stdout=output, stderr=subprocess.STDOUT)


def evaluate(report, scratch):
    config = json.loads(SETTINGS.read_text())
    manifest = json.loads((SEALED / 'manifest.json').read_text())
    if not any(path.is_file() for path in WORKSPACE.iterdir()):
        if not any(path.is_file() for path in WORKSPACE.rglob('*.py')):
            return dict(report, status='empty_submission')
    # Install the agent's package in the fresh verifier image before loading
    # trusted tests. This matches the original editable-install workflow.
    interpreter = sys.executable
    extra_env = {}
    if config['install']:
        venv = Path(scratch) / 'venv'
        create = run([sys.executable, '-I', '-m', 'venv', '--system-site-packages', str(venv)],
                     'venv.log', 100)
        if create.returncode:
            return dict(report, status='verifier_virtual_environment_failed')
        interpreter = str(venv / 'bin/python')
        extra_env['PATH'] = str(venv / 'bin') + os.pathsep + os.environ['PATH']
        extra_env.update(config['installer_env'])
        install = run([interpreter, '-m', 'pip', 'install', '--no-deps', '--no-build-isolation', '-e', '.'],
                      'install.log', 240, extra_env)
        report['install_exit'] = install.returncode
        if install.returncode:
            return dict(report, status='pip_install_failed')
    restore(manifest)
    args = config['pytest_prefix'] + [interpreter, '-m', 'pytest', *config['pytest_args']]
    # Preserve official selection and options. Only the output encoding is fixed.
    result = run(args + ['--color=no'], 'pytest.log', 660, extra_env)
    output = (LOGS / 'pytest.log').read_text(errors='replace')
    passed_total = r'(\d+)\s+passed\b'
    candidates = [line for line in output.splitlines() if re.search(passed_total, line)]
    passed = int(re.search(passed_total, candidates[-1]).group(1)) if candidates and result.returncode in {0, 1, 2} else 0
    declared = config['declared_count']
    return dict(report, status='scored', official_passed=passed, expected=declared,
                reward=min(passed / declared, 1.0), pytest_exit=result.returncode)


def main():
    LOGS.mkdir(parents=True, exist_ok=True)
    reward = LOGS / 'reward.txt'
    reward.write_text('0\n')
    report = {'reward': 0.0}
    try:
        with tempfile.TemporaryDirectory(prefix='nl2-verify-', dir='/tmp') as scratch:
            os.chown(scratch, 1000, 1000)
            report = evaluate(report, scratch)
    except subprocess.TimeoutExpired:
        report.update(status='verifier_timeout')
    except Exception as exc:
        report.update(status='verifier_error', detail=str(exc))
    (LOGS / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    reward.write_text(str(report['reward']) + '\n')


if __name__ == '__main__':
    main()
