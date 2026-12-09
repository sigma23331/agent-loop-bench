#!/usr/bin/env python3
"""Measure frozen Oracle executable lines under original and sealed FTP suites.

Container entrypoint: /oracle source, /tests sealed suites, /evidence output,
using coravel-baseline-coverage with no network. No model code is modified.
"""
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path('/tmp/oracle-coverage')
shutil.copytree('/oracle', ROOT, ignore=shutil.ignore_patterns('bin', 'obj', '.git'))
OUT = Path('/evidence'); OUT.mkdir(exist_ok=True, parents=True)
projects = [ROOT / p for p in ('Src/UnitTests/CoravelUnitTests/CoravelUnitTests.csproj',
    'Src/UnitTests/MailerUnitTests/MailerUnitTests.csproj', 'Src/IntegrationTests/Tests/Tests.csproj')]
for suite in ('public', 'hidden'):
    folder = ROOT / ('sealed-' + suite); shutil.copytree(Path('/tests') / suite, folder)
    project = folder / f'{suite}.csproj'
    project.write_text(f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings></PropertyGroup><ItemGroup><ProjectReference Include="{ROOT}/Src/Coravel/Coravel.csproj"/><FrameworkReference Include="Microsoft.AspNetCore.App"/></ItemGroup></Project>')
    projects.append(project)
receipt = []
for project in projects:
    name = project.stem
    build = subprocess.run(['dotnet','build',str(project),'--configfile','/tests/NuGet.Config','-p:NuGetAudit=false'],capture_output=True,text=True,timeout=180)
    (OUT / f'{name}-build.log').write_text(build.stdout + build.stderr)
    item = {'name': name, 'build_exit': build.returncode}
    if build.returncode == 0:
        tfm = '.net8.0' if name not in ('public','hidden') else 'net8.0'
        assembly = project.parent / 'bin/Debug' / tfm / (name + '.dll')
        target = str(assembly) if name in ('public','hidden') else f'test {project} --no-build --no-restore'
        command = ['/tools/coverlet',str(assembly),'--target','dotnet','--targetargs',target,
                   '--include','[Coravel]*','--format','json','--output',str(OUT / f'{name}.json')]
        run = subprocess.run(command,capture_output=True,text=True,timeout=180)
        (OUT / f'{name}-coverage.log').write_text(run.stdout + run.stderr)
        item['exit_code'] = run.returncode
    receipt.append(item); (OUT / 'runs.json').write_text(json.dumps(receipt,indent=2))
shutil.rmtree(ROOT)
