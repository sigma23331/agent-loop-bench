#!/usr/bin/env python3
"""Single Coravel trial via the shared Harbor budget and phase boundaries."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE))
from scripts import run_pilot as pilot
from scripts.run_souin_experiment import install_submission_capture
import scripts.run_souin_experiment as capture_adapter
TASK = 'API-CORAVEL-BATCH'
pilot.ROOT = WORKSPACE
root = WORKSPACE / 'tasks/pilot' / TASK
pilot.FIXTURES[TASK] = {
    str(p.relative_to(root / 'environment')): '/app/' + str(p.relative_to(root / 'environment/repo'))
    for p in (root / 'environment/repo').rglob('*') if p.is_file()
}
# Reuse the existing read-only capture implementation with this task's baseline.
capture_adapter.root = root

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['oracle', 'nop', 'model'], required=True)
    parser.add_argument('--budget', type=int, default=50)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.budget != 50:
        parser.error('This pilot authorizes exactly one B=50 model trial')
    output = args.output.resolve()
    if output.exists():
        parser.error('Refusing to reuse a trial output directory')
    output.mkdir(parents=True)
    case = {'task_id': TASK, 'path': 'tasks/pilot/' + TASK, 'harness': 'claude-code',
            'model_id': 'deepseek-flash', 'budget': 50, 'directory': str(output)}
    case['preflight'] = pilot.preflight(case)
    (output / 'case.json').write_text(json.dumps(case, indent=2))
    paths = ['scripts/run_pilot.py', 'scripts/run_smoke.py', 'src/request_recorder.py',
             'src/pilot_boundary.py', 'scripts/run_coravel_experiment.py',
             'scripts/run_souin_experiment.py', 'scripts/souin_capture_submission.py']
    (output / 'runtime-fingerprints.json').write_text(json.dumps({
        path: hashlib.sha256((WORKSPACE / path).read_bytes()).hexdigest() for path in paths}, indent=2))
    if args.mode == 'model':
        frozen = json.loads((WORKSPACE / 'runs/coravel-pilot/frozen-admission.json').read_text())
        for key in ('task_digest', 'image_id'):
            if case['preflight'][key] != frozen[key]:
                raise RuntimeError(f'Frozen {key} differs')
        ledger_path = WORKSPACE / 'runs/coravel-pilot/model-run-ledger.json'
        # Exclusive creation reserves the only allowed model attempt before launch.
        with ledger_path.open('x') as stream:
            json.dump({'budget': 50, 'max_attempts': 1, 'reserved_at': datetime.now(timezone.utc).isoformat(),
                       'output': str(output), 'task_digest': frozen['task_digest'],
                       'fresh_initial_baseline': True, 'public_ftp_visible': True}, stream, indent=2)
    install_submission_capture()
    pilot.run_worker(output, case, args.mode, 1800)

if __name__ == '__main__':
    main()
