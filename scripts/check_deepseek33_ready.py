"""Record a read-only readiness check for the remaining DeepSeek tasks."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import shutil
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.report_deepseek50 import DEFAULT_OUTPUT, DEFAULT_TASKS, report
from scripts.run_multimodel import read, write
from src.messages_route import TOKEN_FIELDS

EXTENSION = DEFAULT_TASKS.with_name('deepseek33-remaining-tasks-20261207.json')
READINESS = DEFAULT_OUTPUT / 'remaining33-readiness.json'
RETRY = DEFAULT_OUTPUT / 'transport-retry-plan.json'
GATEWAY = 'http://115.120.58.214:8084/v1'
DISK_HEADROOM = 40 * 1024**3


def balance():
    if os.environ.get('BENCH_CUSTOM_BASE_URL') != GATEWAY:
        raise ValueError('Configured gateway does not match the original batch')
    url = urlsplit(GATEWAY)
    conn = http.client.HTTPConnection(url.hostname, url.port, timeout=15)
    try:
        conn.request('GET', '/api/usage/token/',
                     headers={'Authorization': 'Bearer ' + os.environ['BENCH_CUSTOM_API_KEY'],
                              'Accept': 'application/json'})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError('Quota query returned HTTP ' + str(response.status))
        data = json.loads(response.read(65536))['data']
        return {k: data[k] for k in ('total_granted', 'total_used', 'total_available')}
    finally:
        conn.close()



def observed_batch_usage(output):
    totals = Counter()
    requests_reporting = Counter()
    responses = 0
    for log in output.glob('*/T*/repeat-*/attempt-*/controller/requests.jsonl'):
        with log.open() as stream:
            for line in stream:
                if not line.endswith('\n'):
                    break
                event = json.loads(line)
                if event['event'] != 'message_evidence' or not event.get('usage'):
                    continue
                responses += 1
                for field in TOKEN_FIELDS:
                    value = event['usage'].get(field)
                    if type(value) is int and value >= 0:
                        totals[field] += value
                        requests_reporting[field] += 1
    return {'responses_reporting_usage': responses,
            'reported_token_totals': {field: totals[field] if requests_reporting[field] else None
                                      for field in TOKEN_FIELDS},
            'responses_reporting_each_field': dict(requests_reporting)}

def readiness():
    current = report(DEFAULT_OUTPUT, DEFAULT_TASKS)
    extension = read(EXTENSION)['tasks']
    retry = read(RETRY)
    quotas = balance()
    attempts = current['generation_attempts_by_cohort']['current']
    max_requests = len(extension) * current['request_budget_per_trial']
    states = current['by_cohort']['本批新题']['states']
    original_settled = not (set(states) - {'completed', 'failed'})
    retries_settled = retry['state'] in ('complete', 'ended_with_errors')
    available = shutil.disk_usage(ROOT).free
    return {
        'checked_at': datetime.now(timezone.utc).isoformat(),
        'original_batch_settled': original_settled, 'transport_retries_settled': retries_settled,
        'remaining_tasks': len(extension), 'request_cap_for_remaining_tasks': max_requests,
        'quota': quotas,
        'batch_generation_attempts': attempts,
        'batch_observed_usage': observed_batch_usage(DEFAULT_OUTPUT),
        'quota_basis': 'The gateway reports shared key balance. Batch logs report attributable tokens; no gateway conversion rate or per-run charge is verified.',
        'quota_sufficiency_for_remaining_tasks': 'unverified' if quotas['total_available'] > 0 else 'empty',
        'host_free_bytes': available, 'disk_floor_bytes': DISK_HEADROOM,
        'pending_pinned_images_at_inventory': [r['id'] for r in extension if r['inventory_status'] == 'missing'],
        'disk_headroom_ok': available >= DISK_HEADROOM,
        'launched_model_calls': 0,
    }


def wait_for_predecessors(log):
    while True:
        exit_seen = any(line.startswith('batch runner exit code:') for line in log.read_text().splitlines())
        retry = read(RETRY).get('state')
        if exit_seen and retry in ('complete', 'ended_with_errors', 'waiting_for_batch_resume'):
            return
        time.sleep(30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--after-log', type=Path, help='Wait for the original batch and its targeted retries')
    args = parser.parse_args()
    if args.after_log:
        wait_for_predecessors(args.after_log)
    result = readiness()
    write(READINESS, result)
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
