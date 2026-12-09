"""Trusted, model-free pytest verifier shared by native Harbor coding tasks."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tarfile
import xml.etree.ElementTree as ET


def main():
    here = Path(__file__).resolve().parent
    spec = json.loads((here / 'verifier-spec.json').read_text())
    logs = Path('/logs/verifier')
    logs.mkdir(parents=True, exist_ok=True)
    reward_path = logs / 'reward.txt'
    reward_path.write_text('0\n')
    report = {'status': 'verifier_error', 'reward': 0, 'model_calls': 0}
    try:
        root = Path(spec['workspace'])
        archive = here / 'original-tests.tar.gz'
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == spec['archive_sha256']
        # Replace the complete trusted test tree, including conftest.py, so a
        # candidate cannot change the tests used for its final grade.
        for rel in spec['trusted_roots']:
            target = root / rel
            assert target.parent == root and not target.is_symlink()
            if target.exists():
                shutil.rmtree(target) if target.is_dir() else target.unlink()
        # Python 3.9 in the original requests image has no extraction filters.
        with tarfile.open(archive) as tar:
            for member in tar.getmembers():
                p = Path(member.name)
                assert not p.is_absolute() and '..' not in p.parts
                assert member.isfile() or member.isdir()
                assert p.parts[0] in spec['trusted_roots']
            tar.extractall(root)
        for rel, digest in spec['trusted_file_sha256'].items():
            assert hashlib.sha256((root / rel).read_bytes()).hexdigest() == digest, rel
        env = os.environ.copy()
        env.update(PYTHONPATH=spec['pythonpath'], PYTHONDONTWRITEBYTECODE='1',
                   PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
        # Load the same pytest-mock fixture as the old pilot explicitly;
        # disable unrelated automatic plugin discovery.
        command = [spec['python'], '-m', 'pytest', '-p', 'pytest_mock',
                   '--continue-on-collection-errors', '-rA', '--tb=short',
                   '--color=no', '--junitxml=' + str(logs / 'junit.xml'),
                   *spec['test_files']]
        with (logs / 'pytest.txt').open('w') as out:
            proc = subprocess.run(command, cwd=root, env=env, stdout=out,
                                  stderr=subprocess.STDOUT, timeout=spec['timeout_sec'])
        xml = ET.parse(logs / 'junit.xml').getroot()
        counts = {key: 0 for key in ('tests', 'failures', 'errors', 'skipped')}
        for suite in xml.iter('testsuite'):
            for key in counts:
                counts[key] += int(suite.attrib.get(key, 0))
        cases = []
        for case in xml.iter('testcase'):
            status = ('failed' if case.find('failure') is not None else
                      'error' if case.find('error') is not None else
                      'skipped' if case.find('skipped') is not None else 'passed')
            classname = case.attrib.get('classname', '')
            nodeid = None
            for file in spec['test_files']:
                module = str(Path(file).with_suffix('')).replace('/', '.')
                if classname == module or classname.startswith(module + '.'):
                    suffix = classname[len(module):].strip('.').replace('.', '::')
                    nodeid = file + '::' + (suffix + '::' if suffix else '') + case.attrib['name']
                    break
            cases.append({'nodeid': nodeid, 'classname': classname,
                          'name': case.attrib.get('name'), 'status': status})
        counts['passed'] = counts['tests'] - counts['failures'] - counts['errors'] - counts['skipped']
        reward = int(proc.returncode == 0 and counts['tests'] > 0 and
                     counts['failures'] == 0 and counts['errors'] == 0)
        report.update(status='scored', reward=reward, pytest_exit_code=proc.returncode,
                      **counts, test_cases=cases,
                      verifier_hostname=Path('/etc/hostname').read_text().strip(),
                      network_interfaces=sorted(name for _, name in socket.if_nameindex()),
                      ipv4_default_routes=[line.split()[0] for line in Path('/proc/net/route').read_text().splitlines()[1:] if line.split()[1] == '00000000' and line.split()[0] != 'lo'],
                      ipv6_default_routes=[line.split()[-1] for line in Path('/proc/net/ipv6_route').read_text().splitlines() if line.split()[0] == '0' * 32 and line.split()[1] == '00' and line.split()[-1] != 'lo'],
                      trusted_archive_sha256=spec['archive_sha256'])
        reward_path.write_text(str(reward) + '\n')
    except Exception as exc:
        report['error'] = type(exc).__name__ + ': ' + str(exc)
        raise
    finally:
        (logs / 'score.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    main()
