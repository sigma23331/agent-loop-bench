"""Honor SciCode's per-step concatenation of the submission, input and assertion code."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import scicode_inputs

BASE = Path('/tests')
LOGS = Path('/logs/verifier')


def run_step(step, dependencies, submitted, work, requested):
    tests = step['tests']
    number = step['number']
    scicode_inputs.process_hdf5_to_tuple(number, len(tests), BASE / 'test_data.h5')
    text = [dependencies, submitted, 'import sys', 'sys.path.insert(0, "/tests")',
            'from scicode_inputs import process_hdf5_to_tuple',
            f'targets = process_hdf5_to_tuple({number!r}, {len(tests)}, "/tests/test_data.h5")']
    for i, test in enumerate(tests):
        text.extend((f'print("BATCH100_CASE {i + 1}/{len(tests)}", flush=True)',
                     f'target = targets[{i}]', test))
    python = work / f'{number}.py'
    python.write_text('\n\n'.join(text) + '\n')
    process = subprocess.run(
        [sys.executable, str(python)], cwd='/app', timeout=180,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        user=1000, group=1000, extra_groups=[],
    )
    print(process.stdout)
    missing = set(re.findall(r"NameError: name '([^']+)' is not defined", process.stdout))
    expected_blank = (process.returncode != 0 and 'BATCH100_CASE 1/' in process.stdout
                      and bool(missing & requested))
    return {'number': number, 'case_count': len(tests), 'return_code': process.returncode,
            'blank_missing_function': expected_blank}


def main():
    LOGS.mkdir(parents=True, exist_ok=True)
    spec = json.loads((BASE / 'official-cases.json').read_text())
    (LOGS / "reward.txt").write_text("0\n")
    submission = Path('/app/solution.py')
    submitted = submission.read_text() if submission.exists() else ''
    results = []
    requested = {item['function'] for item in spec['steps']}
    with TemporaryDirectory(prefix='scicode-static-') as path:
        os.chown(path, 1000, 1000)
        for step in spec['steps']:
            results.append(run_step(step, spec['dependencies'], submitted, Path(path), requested))
    reward = int(bool(results) and all(result['return_code'] == 0 for result in results))
    (LOGS / 'score.json').write_text(json.dumps({
        'status': 'scored', 'reward': reward, 'submitted': bool(submitted),
        'steps': results, 'tests': sum(result['case_count'] for result in results),
        'passed': sum(result['case_count'] for result in results if result['return_code'] == 0),
        'skipped': 0,
    }, indent=2) + '\n')
    (LOGS / 'reward.txt').write_text(f'{reward}\n')


if __name__ == '__main__':
    main()
