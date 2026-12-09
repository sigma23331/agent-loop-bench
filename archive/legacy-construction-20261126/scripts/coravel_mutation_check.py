#!/usr/bin/env python3
"""Offline compiled faulty controls and a legal pending-list implementation.

Run inside the fixed Coravel image, with /oracle read-only and /tests sealed.
Only /tmp work is mutated; outputs go to /evidence.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

MUTATIONS = {
    'miss_running_cancellation': ('foreach (var token in tokens) RequestCancellation(token);', 'foreach (var token in tokens) { }', 1),
    'execute_suppressed': ('if (work.State != 0) return;', 'if (work.State == 99) return;', 1),
    'duplicate_terminal': ('await TryDispatchEvent(new QueueTaskCancelled(work.Job.Guid));', 'await TryDispatchEvent(new QueueTaskCancelled(work.Job.Guid));\n                    await TryDispatchEvent(new QueueTaskCancelled(work.Job.Guid));', 1),
    'running_count_leak': ('lock (_state) _tasksRunningCount--;', 'lock (_state) { }', 1),
    'cross_batch_cancel': ('_active.Values.Where(w => w.Batch == batch).ToArray()', '_active.Values.Where(w => w.Batch != null).ToArray()', 1),
    'break_shutdown_cancellation': ('foreach (var token in tokens) RequestCancellation(token);\n            await ConsumeQueueAsync();', 'foreach (var token in tokens) { }\n            await ConsumeQueueAsync();', 1),
}
PROJECT = '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings></PropertyGroup><ItemGroup><ProjectReference Include="/tmp/coravel-control/Src/Coravel/Coravel.csproj"/><FrameworkReference Include="Microsoft.AspNetCore.App"/></ItemGroup></Project>'

def main():
    p = argparse.ArgumentParser(); p.add_argument('--repeat', type=int, default=1)
    p.add_argument('--only', nargs='+')
    p.add_argument('--native-legal', action='store_true')
    a = p.parse_args()
    evidence = Path('/evidence'); evidence.mkdir(parents=True, exist_ok=True)
    work = Path('/tmp/coravel-control'); all_results = []
    for label in (a.only or [*MUTATIONS, 'legal_pending_list']):
        if work.exists(): shutil.rmtree(work)
        shutil.copytree('/oracle', work, ignore=shutil.ignore_patterns('bin', 'obj', '.git'))
        queue = work / 'Src/Coravel/Queuing/Queue.cs'; code = queue.read_text()
        if label == 'legal_pending_list':
            code = code.replace('System.Collections.Generic.Queue<Work>', 'System.Collections.Generic.List<Work>').replace('_tasks.Enqueue(work)', '_tasks.Add(work)')
        elif label != 'oracle':
            old, new, count = MUTATIONS[label]
            if old not in code: raise RuntimeError(f'Inactive mutation {label}')
            code = code.replace(old, new, count)
        queue.write_text(code)
        item = {'control': label, 'suites': []}
        for suite in ('public', 'hidden'):
            harness = work / ('sealed-' + suite); shutil.copytree(Path('/tests') / suite, harness)
            (harness / 'Control.csproj').write_text(PROJECT)
            build = subprocess.run(['dotnet', 'build', str(harness / 'Control.csproj'), '--configfile', '/tests/NuGet.Config', '-p:NuGetAudit=false'], capture_output=True, text=True, timeout=120)
            (evidence / f'{label}-{suite}-build.log').write_text(build.stdout + build.stderr)
            entry = {'suite': suite, 'build_exit': build.returncode, 'repetitions': []}
            if build.returncode == 0:
                for repeat in range(a.repeat):
                    output = evidence / f'{label}-{suite}-{repeat}.json'
                    result = subprocess.run(['dotnet', str(harness / 'bin/Debug/net8.0/Control.dll'), '--output', str(output)], capture_output=True, text=True, timeout=150)
                    (evidence / f'{label}-{suite}-{repeat}.log').write_text(result.stdout + result.stderr)
                    entry['repetitions'].append({'exit_code': result.returncode, 'result': json.loads(output.read_text()) if output.exists() else None})
            item['suites'].append(entry)
        all_results.append(item)
        (evidence / 'controls.json').write_text(json.dumps(all_results, indent=2))
        if label == 'legal_pending_list' and a.native_legal:
            for project in ('Src/UnitTests/CoravelUnitTests/CoravelUnitTests.csproj',
                            'Src/UnitTests/MailerUnitTests/MailerUnitTests.csproj',
                            'Src/IntegrationTests/Tests/Tests.csproj'):
                process = subprocess.run(['dotnet', 'test', str(work / project),
                    '-p:NuGetAudit=false', '--logger', 'trx;LogFileName=' + Path(project).stem + '.trx',
                    '--results-directory', str(evidence)], capture_output=True, text=True, timeout=180)
                (evidence / ('legal-native-' + Path(project).stem + '.log')).write_text(process.stdout + process.stderr)
                item.setdefault('native', []).append({'project': project, 'exit_code': process.returncode})
            (evidence / 'controls.json').write_text(json.dumps(all_results, indent=2))
    shutil.rmtree(work)

if __name__ == '__main__': main()
