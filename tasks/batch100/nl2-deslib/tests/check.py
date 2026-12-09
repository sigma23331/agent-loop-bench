"""Spec-driven original pytest grading for native Harbor; no model calls."""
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
    logs = Path('/logs/verifier'); logs.mkdir(parents=True, exist_ok=True)
    reward = logs / 'reward.txt'; reward.write_text('0\n')
    report = {'status': 'verifier_error', 'reward': 0, 'model_calls': 0}
    try:
        root = Path(spec['workspace'])
        archive = here / 'original-tests.tar.gz'
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == spec['archive_sha256']
        for rel in spec['trusted_roots']:
            target = root / rel
            assert not Path(rel).is_absolute() and '..' not in Path(rel).parts
            assert not target.is_symlink()
            if target.exists():
                shutil.rmtree(target) if target.is_dir() else target.unlink()
        with tarfile.open(archive) as tar:
            for member in tar.getmembers():
                p = Path(member.name)
                assert not p.is_absolute() and '..' not in p.parts
                assert member.isfile() or member.isdir()
                assert any(member.name == rel or member.name.startswith(rel + '/') for rel in spec['trusted_roots'])
            tar.extractall(root)
        for rel, digest in spec['trusted_file_sha256'].items():
            assert hashlib.sha256((root / rel).read_bytes()).hexdigest() == digest, rel
        env = os.environ.copy()
        env.update(PYTHONPATH=spec['pythonpath'], PYTHONDONTWRITEBYTECODE='1')
        if spec.get('disable_plugin_autoload'):
            env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
        install_exit = 0
        if spec.get('install'):
            with (logs / 'install.txt').open('w') as out:
                result = subprocess.run([spec['python'], '-m', 'pip', 'install', '--no-deps',
                                         '--no-build-isolation', '-e', '.'], cwd=root, env=env,
                                        stdout=out, stderr=subprocess.STDOUT, timeout=180)
                install_exit = result.returncode
        if install_exit == 0:
            # The published tests still use the original import and fixture paths.
            package = root / 'deslib'
            test_dir = package / 'tests'
            for path in (package, test_dir):
                assert not path.is_symlink(), path
            package.mkdir(exist_ok=True)
            if test_dir.exists():
                shutil.rmtree(test_dir)
            shutil.copytree(root / 'tests', test_dir)
        command = [spec['python'], '-m', 'pytest', '--continue-on-collection-errors',
                   '-rA', '--tb=short', '--color=no', '--junitxml=' + str(logs / 'junit.xml')]
        if spec.get('original_pytest_args'):
            command = [spec['python'], '-m', 'pytest', *spec['original_pytest_args'], '--tb=short', '--color=no', '--junitxml=' + str(logs / 'junit.xml')]
        for plugin in spec.get('plugins', []):
            command += ['-p', plugin]
        command += spec['test_files']
        with (logs / 'pytest.txt').open('w') as out:
            proc = subprocess.run(command, cwd=root, env=env, stdout=out,
                                  stderr=subprocess.STDOUT, timeout=spec['timeout_sec'])
        if not (logs / 'junit.xml').exists():
            # Pytest may fail while importing conftest before enabling JUnit.
            # Preserve the real failure as a submission collection error.
            assert proc.returncode != 0, 'Successful pytest produced no JUnit'
            diagnostic = (logs / 'pytest.txt').read_text(errors='replace')
            xml = ET.Element('testsuites')
            suite = ET.SubElement(xml, 'testsuite', tests='1', errors='1', failures='0', skipped='0')
            case = ET.SubElement(suite, 'testcase', name='precollection', classname='')
            failure = ET.SubElement(case, 'error', message=diagnostic[-4000:])
            failure.text = diagnostic
            ET.ElementTree(xml).write(logs / 'junit.xml', encoding='unicode')
            report['collection_failure_without_junit'] = True
        else:
            xml = ET.parse(logs / 'junit.xml').getroot()
        counts = {k: 0 for k in ('tests', 'failures', 'errors', 'skipped')}
        for suite in xml.iter('testsuite'):
            for key in counts:
                counts[key] += int(suite.attrib.get(key, 0))
        files = set(spec['test_files']) | {p for p in spec['trusted_file_sha256'] if p.endswith('.py')}
        modules = sorted(((str(Path(p).with_suffix('')).replace('/', '.'), p)
                          for p in files if p.endswith('.py')), key=lambda x: len(x[0]), reverse=True)
        cases = []
        for case in xml.iter('testcase'):
            status = ('failed' if case.find('failure') is not None else
                      'error' if case.find('error') is not None else
                      'skipped' if case.find('skipped') is not None else 'passed')
            classname = case.attrib.get('classname', '')
            nodeid = None
            for module, file in modules:
                if classname == module or classname.startswith(module + '.'):
                    suffix = classname[len(module):].strip('.').replace('.', '::')
                    nodeid = file + '::' + (suffix + '::' if suffix else '') + case.attrib.get('name', '')
                    break
            if nodeid is None and status == 'error':
                nodeid = case.attrib.get('name', '')
            failure = case.find('failure')
            if failure is None:
                failure = case.find('error')
            cases.append({'nodeid': nodeid, 'classname': classname,
                          'name': case.attrib.get('name'), 'status': status,
                          **({'message': failure.attrib.get('message', '')[:1500]} if failure is not None else {})})
        counts['passed'] = counts['tests'] - counts['failures'] - counts['errors'] - counts['skipped']
        score = int(install_exit == 0 and proc.returncode == 0 and counts['tests'] > 0
                    and counts['failures'] == 0 and counts['errors'] == 0)
        if spec.get('official_evo_parser'):
            import inspect, sys
            sys.path.insert(0, str(here))
            import original_evo_grading as original
            assert hashlib.sha256((here / 'original_evo_grading.py').read_bytes()).hexdigest() == spec['official_evo_grading_sha256']
            parser = getattr(original, spec['official_evo_parser'])
            raw = (logs / 'pytest.txt').read_text(errors='replace')
            status_map = parser(raw) if len(inspect.signature(parser).parameters) == 1 else parser(raw, None)
            official = original.get_eval_tests_report(status_map, spec['official_evo_required'])
            resolved = original.get_resolution_status(official)
            score = int(resolved == original.ResolvedStatus.FULL.value and install_exit == 0 and bool(status_map))
            report['official_evo_report'] = official
            report['official_evo_resolution'] = resolved
            report['official_parser_status_count'] = len(status_map)
        report.update(status='scored', reward=score, install_exit_code=install_exit,
                      pytest_exit_code=proc.returncode, **counts, test_cases=cases,
                      verifier_hostname=Path('/etc/hostname').read_text().strip(),
                      network_interfaces=sorted(name for _, name in socket.if_nameindex()),
                      ipv4_default_routes=[r.split()[0] for r in Path('/proc/net/route').read_text().splitlines()[1:]
                                           if r.split()[1] == '00000000' and r.split()[0] != 'lo'],
                      ipv6_default_routes=[r.split()[-1] for r in Path('/proc/net/ipv6_route').read_text().splitlines()
                                           if r.split()[0] == '0' * 32 and r.split()[1] == '00' and r.split()[-1] != 'lo'],
                      trusted_tests_verified=True, trusted_archive_sha256=spec['archive_sha256'])
        reward.write_text(str(score) + '\n')
    except Exception as exc:
        report['error'] = type(exc).__name__ + ': ' + str(exc)
        raise
    finally:
        (logs / 'score.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    main()
