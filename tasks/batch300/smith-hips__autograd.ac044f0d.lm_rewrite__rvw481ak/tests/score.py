"""Reapply only Python source edits to a fresh Harbor verifier workspace."""
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

ROOT = Path('/testbed')
LOGS = Path('/logs/verifier')
CONFIG = json.loads(Path('/tests/config.json').read_text())
ARTIFACT = Path('/logs/artifacts/smith.patch')


def report(status, **fields):
    (LOGS / 'score.json').write_text(json.dumps({'status': status, **fields}, indent=2) + '\n')


def reward(value):
    (LOGS / 'reward.txt').write_text(f'{value}\n')


def git(*args, **kwargs):
    return subprocess.run(['/usr/bin/git', '-c', 'safe.directory=/testbed', *args],
                          cwd=ROOT, capture_output=True, **kwargs)


def safe_source(path):
    if not re.fullmatch(r'[a-zA-Z0-9_./-]+', path):
        return False
    path = PurePosixPath(path)
    identifiers = [part.lower() for part in path.parts]
    filename = identifiers[-1]
    return (not path.is_absolute() and all(not part.startswith('.') for part in identifiers)
            and path.parts[0] in CONFIG['source_roots'] and path.suffix == '.py'
            and not any(part in {'test', 'tests', 'testing', 'fixtures'} for part in identifiers)
            and not filename.startswith(('conftest', 'test_', 'setup', 'sitecustomize', 'usercustomize'))
            and not filename.endswith('_test.py'))


def apply_submission():
    if not ARTIFACT.is_file() or ARTIFACT.is_symlink():
        raise RuntimeError('Harbor submission artifact was not transferred')
    if ARTIFACT.stat().st_size > 5_000_000:
        return 'oversize submission'
    if not ARTIFACT.stat().st_size:
        return None
    raw = ARTIFACT.read_bytes()
    for line in raw.splitlines():
        if line.startswith((b'rename ', b'copy ', b'new file mode 120', b'old mode ', b'new mode ',
                            b'new file mode 160', b'GIT binary patch')):
            return 'unsupported file type, mode or binary patch'
    changed = git('apply', '--numstat', '-z', str(ARTIFACT))
    if changed.returncode:
        return 'invalid patch'
    paths = []
    for entry in changed.stdout.rstrip(b'\0').split(b'\0'):
        _, _, path = entry.decode('utf-8', errors='replace').partition('\t')
        _, _, path = path.partition('\t')
        if not path or not safe_source(path):
            return 'patch edits outside allowed Python source'
        dest = ROOT / path
        if dest.is_symlink() or any(parent.is_symlink() for parent in dest.parents if parent != ROOT):
            return 'patch targets a symbolic link'
        paths.append(path)
    if not paths:
        return 'patch contained no source changes'
    changed = git('apply', '--whitespace=nowarn', str(ARTIFACT))
    if changed.returncode:
        return 'patch could not be applied to the frozen starter'
    return None


def main():
    problem = apply_submission()
    if problem:
        report('invalid_submission', details=problem)
        reward(0)
        return
    expected = CONFIG['FAIL_TO_PASS'] + CONFIG['PASS_TO_PASS']
    files = sorted(set(node.split('::', 1)[0] for node in expected))
    if any(not (ROOT / file).is_file() for file in files):
        raise RuntimeError('One or more official test files are missing from the trusted starter')
    subprocess.run(['/usr/bin/chown', '-R', 'root:root', str(ROOT)], check=True)
    cmd = ['/usr/sbin/runuser', '-u', 'smith', '--', sys.executable, '-m', 'pytest',
           '--disable-warnings', '--color=no', '--tb=no', '--verbose', '-p', 'no:cacheprovider', *files]
    clean_env = {'PATH': os.environ['PATH'], 'HOME': '/home/smith', 'PYTHONDONTWRITEBYTECODE': '1'}
    with (LOGS / 'pytest.txt').open('w') as stream:
        run = subprocess.run(cmd, cwd=ROOT, env=clean_env, stdout=stream, stderr=subprocess.STDOUT)
    statuses = dict(re.findall(r'(?m)^(\S+)\s+(PASSED|FAILED|SKIPPED|XFAIL|XPASS|ERROR)\b',
                               (LOGS / 'pytest.txt').read_text(errors='replace')))
    missing = sorted(set(expected) - statuses.keys())
    failures = sorted(node for node in expected if node in statuses and statuses[node] != 'PASSED')
    if run.returncode not in (0, 1) or missing:
        report('infrastructure_or_collection_error', returncode=run.returncode, missing=missing,
               nonpassing=failures, expected=len(expected))
        raise RuntimeError('Incomplete official testcase evidence; no reward was written')
    report('scored', passed=len(expected) - len(failures), expected=len(expected), nonpassing=failures)
    reward(int(not failures))


if __name__ == '__main__':
    main()
