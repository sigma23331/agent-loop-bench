"""Run a single targeted retry after the original DeepSeek queue settles."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.report_deepseek50 import DEFAULT_OUTPUT, DEFAULT_TASKS, report, save_report
from scripts.run_multimodel import write

CONFIG = DEFAULT_TASKS.with_name('deepseek50-new-20261207.json')
RECEIPT = DEFAULT_OUTPUT / 'transport-retry-plan.json'


def eligible(row, budget):
    connection = row.get('connection_review')
    if not connection or row['attempts'] != 1:
        return False
    if connection['status'] == 'unrecovered':
        return row['state'] == 'failed' and row.get('end_reason') in (
            'provider_error', 'timeout', 'unrecovered_connection_or_stream_error')
    return (row['state'] == 'completed' and row['reward'] != 1
            and row['latest_request_attempts'] >= budget)


def wait_for_exit(log):
    while True:
        for line in reversed(log.read_text().splitlines()):
            if line.startswith('batch runner exit code:'):
                return int(line.rsplit(' ', 1)[1])
        time.sleep(15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--after-log', type=Path, required=True)
    parser.add_argument('--tasks', nargs='+', required=True)
    args = parser.parse_args()
    initial = report(DEFAULT_OUTPUT, DEFAULT_TASKS)
    current = {row['task']: row for row in initial['tasks'] if row['cohort'] == 'current'}
    topics = set(args.tasks)
    if not topics or not topics.issubset(current):
        raise ValueError('Requested tasks must be in the current frozen cohort')
    receipt = {'state': 'queued', 'watching': str(args.after_log), 'candidates': sorted(topics),
               'queued_at': datetime.now(timezone.utc).isoformat(), 'selected': []}
    with RECEIPT.open('x', encoding='utf-8') as f:
        json.dump(receipt, f, ensure_ascii=False, indent=2)
    save_report(DEFAULT_OUTPUT, report(DEFAULT_OUTPUT, DEFAULT_TASKS))
    original_exit = wait_for_exit(args.after_log)
    final = report(DEFAULT_OUTPUT, DEFAULT_TASKS)
    states = final['by_cohort']['本批新题']['states']
    if original_exit not in (0, 1) or set(states) - {'completed', 'failed'}:
        receipt.update(state='waiting_for_batch_resume', original_exit=original_exit)
        write(RECEIPT, receipt)
        save_report(DEFAULT_OUTPUT, report(DEFAULT_OUTPUT, DEFAULT_TASKS))
        return 0

    selected = [row['task'] for row in final['tasks'] if row['cohort'] == 'current'
                and row['task'] in topics and eligible(row, final['request_budget_per_trial'])]
    receipt.update(state='running' if selected else 'complete', selected=selected, original_exit=original_exit)
    write(RECEIPT, receipt)
    if selected:
        save_report(DEFAULT_OUTPUT, report(DEFAULT_OUTPUT, DEFAULT_TASKS))
        run = subprocess.run([sys.executable, '-B', 'scripts/run_multimodel.py', '--config', str(CONFIG),
                              '--real', '--resume', '--allow-http-base-url', 'http://115.120.58.214:8084',
                              '--retry-task', *selected], cwd=ROOT)
        receipt.update(state='complete' if run.returncode == 0 else 'ended_with_errors',
                       retry_exit=run.returncode, ended_at=datetime.now(timezone.utc).isoformat())
        write(RECEIPT, receipt)
    save_report(DEFAULT_OUTPUT, report(DEFAULT_OUTPUT, DEFAULT_TASKS))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
