#!/usr/bin/env python3
"""Immutable original tests and sealed public-interface batch scenarios."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path('/app')
HERE = Path(__file__).resolve().parent
OUT = Path('/logs/verifier')
OUT.mkdir(parents=True, exist_ok=True)
os.environ.update(DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_NOLOGO='1')
result = {'p2p': [], 'ftp': [], 'test_integrity': False}
manifest = json.loads((HERE / 'protected-manifest.json').read_text())
changed = [name for name, digest in manifest.items()
           if not (ROOT / name).is_file() or (ROOT / name).is_symlink()
           or hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest]
result.update(test_integrity=not changed, changed_tests=changed)

def run(command, name, cwd=ROOT, timeout=240):
    try:
        process = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        (OUT / (name + '.log')).write_text(process.stdout + process.stderr)
        return {'exit_code': process.returncode}
    except subprocess.TimeoutExpired as exc:
        (OUT / (name + '.log')).write_bytes((exc.stdout or b'') + (exc.stderr or b''))
        return {'exit_code': 124, 'error': 'timeout'}
    except OSError as exc:
        return {'exit_code': 127, 'error': str(exc)}

expected = json.loads((HERE / 'p2p-expected.json').read_text())
for project, names in expected.items():
    name = Path(project).stem
    restore = run(['dotnet', 'restore', project, '--configfile', str(HERE / 'NuGet.Config'),
                   '-p:NuGetAudit=false'], name + '-restore')
    item = {'project': project, 'restore': restore}
    trx = OUT / (name + '.trx')
    trx.unlink(missing_ok=True)
    if restore['exit_code'] == 0:
        item.update(run(['dotnet', 'test', project, '--no-restore', '--logger',
                         f'trx;LogFileName={name}.trx', '--results-directory', str(OUT)], name + '-p2p'))
        if trx.is_file():
            rows = ET.parse(trx).findall('.//{*}UnitTestResult')
            passes = {row.attrib['testName'] for row in rows if row.attrib['outcome'] == 'Passed'}
            item.update(passed=sum(row.attrib['outcome'] == 'Passed' for row in rows),
                        failed=sum(row.attrib['outcome'] != 'Passed' for row in rows),
                        missing=sorted(set(names) - passes))
        else:
            item['missing'] = names
    else:
        item.update(exit_code=restore['exit_code'], missing=names)
    result['p2p'].append(item)

# Both programs are built against the submitted library, with sealed assertions.
for suite in ('public', 'hidden'):
    harness = Path('/tmp') / ('coravel-' + suite)
    if harness.exists(): shutil.rmtree(harness)
    shutil.copytree(HERE / suite, harness)
    project = harness / 'Acceptance.csproj'
    project.write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings><EnableDefaultCompileItems>true</EnableDefaultCompileItems></PropertyGroup><ItemGroup><ProjectReference Include="/app/Src/Coravel/Coravel.csproj" /><FrameworkReference Include="Microsoft.AspNetCore.App" /></ItemGroup></Project>')
    build = run(['dotnet', 'build', str(project), '--configfile', str(HERE / 'NuGet.Config'),
                 '-p:NuGetAudit=false'], suite + '-build')
    item = {'suite': suite, 'build': build}
    output = OUT / (suite + '-ftp.json')
    output.unlink(missing_ok=True)
    if build['exit_code'] == 0:
        item.update(run(['dotnet', str(harness / 'bin/Debug/net8.0/Acceptance.dll'),
                         '--output', str(output)], suite + '-ftp', timeout=180))
        if output.exists():
            try:
                item['scenarios'] = json.loads(output.read_text())
                data = item['scenarios']
                item['scenario_integrity'] = (data.get('all_passed') is True
                    and isinstance(data.get('cases'), list)
                    and len(data['cases']) == (3 if suite == 'public' else 12)
                    and len({case.get('name') for case in data['cases']}) == len(data['cases'])
                    and all(case.get('passed') is True for case in data['cases']))
            except ValueError as exc: item['parse_error'] = str(exc)
    result['ftp'].append(item)

result['all_passed'] = (result['test_integrity']
    and all(p.get('exit_code') == 0 and not p.get('missing') and p.get('failed', 0) == 0 for p in result['p2p'])
    and all(p['build']['exit_code'] == 0 and p.get('exit_code') == 0
            and p.get('scenario_integrity') is True for p in result['ftp']))
(OUT / 'result.json').write_text(json.dumps(result, indent=2))
print(json.dumps(result), flush=True)
raise SystemExit(0 if result['all_passed'] else 1)
