#!/usr/bin/env python3
"""Run Coravel's complete original test matrix in a pinned offline image."""
import argparse
import json
import subprocess
import time
from pathlib import Path

PROJECTS = [
    'Src/UnitTests/CoravelUnitTests/CoravelUnitTests.csproj',
    'Src/UnitTests/MailerUnitTests/MailerUnitTests.csproj',
    'Src/IntegrationTests/Tests/Tests.csproj',
]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--coverage', action='store_true', help='Use a fixed Coverlet console image')
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    receipt = {'image': args.image, 'network': 'none', 'projects': PROJECTS,
               'repetitions_planned': args.repeats, 'runs': []}
    for repeat in range(1, args.repeats + 1):
        for project in PROJECTS:
            name = Path(project).stem
            run_id = f'{repeat}-{name}'
            # Project paths are fixed constants; no model commands are executed.
            command = ['docker', 'run', '--rm', '--network=none',
                       '--name', f'coravel-baseline-{run_id.lower()}',
                       '-v', f'{output}:/evidence', args.image]
            test_command = ['dotnet', 'test', project, '--no-restore',
                       '--logger', f'trx;LogFileName={run_id}.trx',
                       '--results-directory', '/evidence',
                       '--blame-hang-timeout', '180s']
            if args.coverage:
                # The original project files literally target '.net8.0'.
                assembly = str(Path(project).parent / 'bin/Debug/.net8.0' / f'{name}.dll')
                # Paths and switches below are fixed project constants.
                script = (f'dotnet build {project} --no-restore > /evidence/{run_id}-build.log 2>&1 || exit $?\n'
                          f'/tools/coverlet {assembly} --target dotnet '
                          f'--targetargs "test {project} --no-build --no-restore '
                          f'--logger trx;LogFileName={run_id}.trx --results-directory /evidence" '
                          f'--include "[Coravel]*" --format json --format cobertura '
                          f'--output /evidence/{run_id}-coverage')
                command.extend(['sh', '-c', script])
            else:
                command.extend(test_command)
            started = time.monotonic()
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=300)
                (output / f'{run_id}.log').write_text(result.stdout + result.stderr)
                entry = {'repeat': repeat, 'project': project, 'exit_code': result.returncode}
            except subprocess.TimeoutExpired as exc:
                subprocess.run(['docker', 'rm', '-f', f'coravel-baseline-{run_id.lower()}'], capture_output=True)
                (output / f'{run_id}.log').write_bytes((exc.stdout or b'') + (exc.stderr or b''))
                entry = {'repeat': repeat, 'project': project, 'timeout': True}
            entry['seconds'] = time.monotonic() - started
            receipt['runs'].append(entry)
            (output / 'matrix.json').write_text(json.dumps(receipt, indent=2))
            print(json.dumps(entry), flush=True)
    return int(any(row.get('exit_code') != 0 for row in receipt['runs']))

if __name__ == '__main__':
    raise SystemExit(main())
