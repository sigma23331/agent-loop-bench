"""Preview, run and resume frozen Harbor comparisons behind the Messages budget gate."""

import argparse
import asyncio
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import gc
import gzip
import shutil
import json
from pathlib import Path
import re
import signal
import subprocess
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.messages_route import OVERRIDES, UNKNOWN, inference_settings

DEFAULT_CONFIG = ROOT / 'configs/experiments/multimodel/paired.json'
CLAUDE_VERSION = '2.1.131'
HARBOR_VERSION = '0.26.0'
SECONDS = 1800


def read(path):
    return json.loads(path.read_text())


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)


def write(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(dump(value) + '\n')
    tmp.replace(path)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def ledger():
    index = read(ROOT / 'configs/batch100/combined-index.json')
    references = {row['display_id']: row for row in read(ROOT / 'configs/batch100/reference-review.json')['tasks']}
    manifests = {row['task_id']: row for batch in ('batch50', 'batch100')
                 for row in read(ROOT / f'configs/{batch}/final-manifest.json')['tasks']}
    sample = ROOT / 'configs/experiments/batch50-sample10-execution-20261127.json'
    paired = {row['display_id']: row for row in read(sample)['tasks']}
    rows = {}
    for entry in index['tasks']:
        identifier = entry['display_id']
        task_id = entry['task_id']
        frozen = manifests[task_id]
        hashes = frozen['task_inputs']
        previous = paired.get(identifier)
        if previous and (hashes != previous['task_file_sha256']
                         or hashes['instruction.md'] != previous['original_prompt_sha256']):
            raise ValueError(f'{identifier}: frozen manifests disagree')
        historical = ROOT / f'runs/20261127-sample10/model/{identifier}/summary.json'
        rows[identifier] = {
            'id': identifier, 'task_id': task_id, 'task_path': entry['task_path'],
            'package_sha256': digest(hashes), 'instruction_sha256': hashes['instruction.md'],
            'task_file_sha256': hashes, 'reference_status': references[identifier]['status'],
            'historical_agent_image_id': read(historical)['lifecycle']['agent_image'] if historical.exists() else UNKNOWN,
            'frozen_base_image_id': frozen.get('base_image_id'),
            'scoring_note': index['catalogue_view'][identifier].get('scoring_note', ''),
            'historical_observations': entry.get('historical_observations', []),
        }
    return rows


def task_ids(ids, rows):
    if not isinstance(ids, list) or not ids or any(not isinstance(i, str) or i not in rows for i in ids):
        raise ValueError('Select known frozen IDs such as T38 T23 T37')
    if len(set(ids)) != len(ids):
        raise ValueError('Task IDs must be unique')
    return ids


def export_tasks(rows, ids=None):
    selected = task_ids(ids, rows) if ids is not None else [
        identifier for identifier, row in rows.items() if row['reference_status'] == 'validated']
    keys = ('id', 'package_sha256', 'scoring_note', 'historical_observations')
    return {'kind': 'frozen' if ids is not None else 'candidates',
            'tasks': [{key: rows[identifier][key] for key in keys} for identifier in selected]}


def select_tasks(rows, config, args):
    if args.tasks is not None:
        return [rows[i] for i in task_ids(args.tasks, rows)]
    task_file = args.task_file or config.get('task_file')
    if not task_file:
        return [rows[i] for i in task_ids(config.get('tasks'), rows)]
    locked = read(ROOT / task_file)
    if locked.get('kind') != 'frozen':
        raise ValueError('A frozen task file is required. Select IDs before freezing an exported candidate list.')
    entries = locked['tasks']
    labels = task_ids([entry['id'] for entry in entries], rows)
    selected = []
    for identifier, entry in zip(labels, entries):
        row = rows[identifier].copy()
        if entry.get('package_sha256') != row['package_sha256']:
            raise ValueError(f'{identifier}: task file fingerprint differs from the project freeze')
        if 'agent_image_id' in entry:
            if not re.fullmatch(r'sha256:[0-9a-f]{64}', entry['agent_image_id']):
                raise ValueError(f'{identifier}: invalid locked agent image')
            row['agent_image_id'] = entry['agent_image_id']
        selected.append(row)
    return selected


def select_models(config, ids, *, allow_http_base_url=None):
    models = {}
    for model in config['models']:
        if set(model) != {'id', 'provider', 'model', 'protocol', 'base_url', 'auth', 'key_env', 'inference'}:
            raise ValueError('Each model needs id, provider, model, protocol, base_url, auth, key_env and inference')
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', model['id']) or model['id'] in models:
            raise ValueError('Model IDs must be unique lowercase path components')
        if not re.fullmatch(r'[A-Za-z0-9_./:@+-]{1,128}', model['model']):
            raise ValueError('Expected an exact provider model ID')
        if not model['provider'] or not re.fullmatch(r'[A-Z_][A-Z0-9_]*', model['key_env']):
            raise ValueError('Expected provider label and credential environment variable name')
        if model['protocol'] != 'anthropic-messages' or model['auth'] not in ('bearer', 'x-api-key'):
            raise ValueError('Expected Anthropic Messages and explicit bearer or x-api-key authentication')
        base_url = model['base_url'].rstrip('/')
        url = urlsplit(base_url)
        allowed_http = url.scheme == 'http' and base_url == allow_http_base_url
        if ((url.scheme != 'https' and not allowed_http) or not url.hostname or url.username or url.password
                or url.query or url.fragment or url.path.rstrip('/').endswith(('/v1', '/messages'))):
            raise ValueError('Expected an Anthropic base URL before /v1, with no credentials or query. '
                             'HTTP requires --allow-http-base-url for that exact URL.')
        inference = model['inference']
        if (not isinstance(inference, dict) or inference.keys() - OVERRIDES
                or inference != inference_settings(inference)):
            raise ValueError('Unsupported inference override')
        models[model['id']] = {**model, 'base_url': base_url}
    selected = list(models) if ids is None else ids
    if not selected or len(set(selected)) != len(selected) or any(i not in models for i in selected):
        raise ValueError('Select distinct configured model IDs')
    return [models[i] for i in selected]


def make_plan(args, rows, config, output):
    if config.keys() - {'models', 'tasks', 'task_file', 'output', 'budget', 'repeats', 'retain_trajectory', 'stop_on_provider_errors'}:
        raise ValueError('Unexpected experiment configuration keys')
    if 'tasks' in config and 'task_file' in config:
        raise ValueError('Use tasks or task_file in the configuration')
    tasks = select_tasks(rows, config, args)
    models = select_models(config, args.model, allow_http_base_url=args.allow_http_base_url)
    budget = config.get('budget', 50)
    repeats = config.get('repeats', 1)
    if type(budget) is not int or not 1 <= budget <= 50 or type(repeats) is not int or repeats < 1:
        raise ValueError('Expected budget 1–50 and a positive integer repeat count')
    mode = args.mode or 'preview'
    job_options = {}
    if config.get('retain_trajectory'):
        job_options['retain_trajectory'] = True
    if config.get('stop_on_provider_errors'):
        job_options['stop_on_provider_errors'] = config['stop_on_provider_errors']
    return {**job_options, 'schema_version': 1, 'mode': mode, 'output': str(output), 'models': models, 'tasks': tasks,
            'budget': budget, 'repeats': repeats, 'seconds': SECONDS, 'tool_seconds': 120,
            'harbor_version': HARBOR_VERSION, 'controller_version': CLAUDE_VERSION}


def slots(plan):
    output = Path(plan['output'])
    for model in plan['models']:
        for task in plan['tasks']:
            for repeat in range(1, plan['repeats'] + 1):
                yield model, task, repeat, output / model['id'] / task['id'] / f'repeat-{repeat:03d}'


def slot_status(path):
    attempts = sorted(path.glob('attempt-*'), key=lambda p: int(p.name.split('-')[-1]))
    if not attempts:
        return {'state': 'not_started', 'output': str(path)}
    latest = attempts[-1]
    summary = latest / 'summary.json'
    result = read(summary) if summary.exists() else {'state': 'interrupted', 'end_reason': 'missing_final_record'}
    fields = ('state', 'end_reason', 'score_status', 'returned_model', 'returned_model_differs')
    return {key: result[key] for key in fields if key in result} | {
        'output': str(latest), 'attempts': len(attempts)}


def status(plan):
    return [{'model': model['id'], 'task': task['id'], 'repeat': repeat, **slot_status(path)}
            for model, task, repeat, path in slots(plan)]


@contextmanager
def experiment_lock(output):
    output.mkdir(parents=True, exist_ok=True)
    with (output / '.experiment.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another process is running this experiment') from None
        yield


def compress_large_verifier_logs(attempt):
    for path in (attempt / 'jobs').glob('*/*/verifier/*'):
        if path.suffix not in ('.txt', '.xml', '.log') or not path.is_file() or path.stat().st_size < 128 * 1024:
            continue
        archive = path.with_suffix(path.suffix + '.gz')
        partial = archive.with_suffix('.partial')
        with path.open('rb') as source, gzip.open(partial, 'wb', compresslevel=5) as target:
            shutil.copyfileobj(source, target)
        partial.replace(archive)
        path.unlink()


async def memory_headroom():
    utility = shutil.which('memory_pressure')
    if not utility:
        return None
    for check in range(7):
        snapshot = subprocess.run([utility, '-Q'], capture_output=True, text=True, timeout=5)
        match = re.search(r'System-wide memory free percentage: (\d+)%', snapshot.stdout)
        if not match or snapshot.returncode:
            return None
        free = int(match[1])
        if free >= 10 or check == 6:
            return free
        if check == 0:
            print('Waiting for macOS memory pressure to ease before dispatch.', flush=True)
        await asyncio.sleep(10)


async def schedule(plan, launch, *, retry_failed=False, retry_tasks=None):
    """Claim immutable attempts. A missing final record remains an interrupted attempt."""
    loop = asyncio.get_running_loop()
    active = None
    stopping = False
    consecutive_provider_errors = 0

    def interrupt():
        nonlocal stopping
        stopping = True
        if active:
            (active / 'interrupt-requested').touch()

    signals = (signal.SIGINT, signal.SIGTERM)
    for sig in signals:
        loop.add_signal_handler(sig, interrupt)
    try:
        for model, task, repeat, path in slots(plan):
            if stopping:
                break
            current = slot_status(path)
            if retry_tasks is not None:
                if task['id'] not in retry_tasks or current['state'] not in ('completed', 'failed'):
                    continue
            elif current['state'] == 'completed' or (current['state'] == 'failed' and not retry_failed):
                continue
            if plan.get('retain_trajectory') and shutil.disk_usage(Path(plan['output'])).free < 40 * 1024**3:
                print('Paused before dispatch: host disk free below 40 GiB.', flush=True)
                return True
            available_memory = await memory_headroom() if plan.get('retain_trajectory') else None
            if available_memory is not None and available_memory < 10:
                print('Paused before dispatch: macOS memory headroom remained below 10%.', flush=True)
                return True
            if stopping:
                break
            active = path / f"attempt-{current.get('attempts', 0) + 1:03d}"
            active.mkdir(parents=True)
            write(active / 'start.json', {
                'model': model, 'task': task['id'], 'package_sha256': task['package_sha256'],
                'model_version': UNKNOWN, 'weight_version': UNKNOWN, 'returned_model': UNKNOWN,
                'agent_image_id': UNKNOWN, 'repeat': repeat, 'mode': plan['mode'],
                'budget': plan['budget'], 'controller_version': plan['controller_version'],
                'started_at': datetime.now(timezone.utc).isoformat(),
                'host_memory_free_percent_before_dispatch': available_memory})
            result = await launch(plan, model, task, active)
            result['finished_at'] = datetime.now(timezone.utc).isoformat()
            write(active / 'summary.json', result)
            if plan.get('retain_trajectory'):
                try:
                    compress_large_verifier_logs(active)
                except OSError as exc:
                    print('Verifier log compression incomplete: ' + type(exc).__name__, flush=True)
                gc.collect()
            print(dump({'model': model['id'], 'task': task['id'], 'repeat': repeat,
                        **slot_status(path)}), flush=True)
            active = None
            error = result.get('terminal_provider_error') or {}
            threshold = plan.get('stop_on_provider_errors', 0)
            consecutive_provider_errors = (consecutive_provider_errors + 1
                                           if result['end_reason'] == 'provider_error' else 0)
            if threshold and (error.get('http_status') in (401, 403)
                              or consecutive_provider_errors >= threshold):
                print('Paused after provider failures; completed results retained.', flush=True)
                return True
    finally:
        for sig in signals:
            loop.remove_signal_handler(sig)
    return stopping


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
    parser.add_argument('--model', nargs='+', help='Configured model IDs')
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--tasks', nargs='+', help='Frozen display IDs in execution order')
    selection.add_argument('--task-file', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--retry-task', nargs='+', help='Retry only these finished task IDs under the original plan')
    parser.add_argument('--allow-http-base-url', help='Explicitly allow this exact unencrypted Messages base URL')
    mode = parser.add_mutually_exclusive_group()
    for name in ('mock', 'probe', 'real'):
        mode.add_argument(f'--{name}', dest='mode', action='store_const', const=name)
    for name in ('status', 'resume', 'retry-failed', 'export-candidates', 'freeze-tasks'):
        parser.add_argument('--' + name, action='store_true')
    args = parser.parse_args()
    try:
        if args.export_candidates or args.freeze_tasks:
            if args.mode or args.resume or args.status or args.export_candidates == args.freeze_tasks:
                raise ValueError('Use one task export operation on its own')
            if args.freeze_tasks and not args.tasks:
                raise ValueError('--freeze-tasks requires explicitly selected --tasks')
            print(dump(export_tasks(ledger(), args.tasks if args.freeze_tasks else None)))
            return 0

        if args.status and (args.mode or args.resume or args.retry_failed or args.retry_task):
            raise ValueError('--status is read-only')
        if (args.resume and not args.mode) or ((args.retry_failed or args.retry_task) and not args.resume):
            raise ValueError('Pass the original execution mode with --resume, and --resume with retry options')
        if args.retry_task and args.retry_failed:
            raise ValueError('Use one retry selection option')

        config = read(ROOT / args.config) if not (args.status and args.output) else {}
        output = (ROOT / (args.output or config['output'])).resolve()
        if args.status:
            plan = read(output / 'plan.json')
            if plan['output'] != str(output):
                raise ValueError('The output path differs from the saved plan')
            rows = status(plan)
            print(dump({'counts': Counter(row['state'] for row in rows), 'tasks': rows}))
            return 0

        plan = make_plan(args, ledger(), config, output)
        print(dump({'mode': plan['mode'], 'models': [{k: m[k] for k in ('id', 'provider', 'model', 'base_url')}
                                                      for m in plan['models']], 'task_count': len(plan['tasks']),
                    'tasks': [t['id'] for t in plan['tasks']], 'repeats': plan['repeats'],
                    'max_requests_per_slot': plan['budget'],
                    'max_requests_total': len(plan['models']) * len(plan['tasks']) * plan['repeats'] * plan['budget'],
                    'output': str(output)}), flush=True)
        if not args.mode:
            return 0

        if output == ROOT or any(output.is_relative_to(ROOT / name)
                                 for name in ('archive', 'configs', 'docs', 'resources', 'src', 'scripts', 'tasks')):
            raise ValueError('Use a separate experiment output directory')
        from src.multimodel_trial import launch, ready
        with experiment_lock(output):
            plan_path = output / 'plan.json'
            if args.resume:
                if read(plan_path) != plan:
                    raise ValueError('The mode, model, tasks, output and options must match the saved plan')
            else:
                if any(p.name != '.experiment.lock' for p in output.iterdir()):
                    raise ValueError('Output already has data. Use a new directory or --resume with the original plan.')
                write(plan_path, plan)

            retry_tasks = set(args.retry_task) if args.retry_task else None
            statuses = status(plan)
            if retry_tasks is None:
                pending = [row for row in statuses if row['state'] in ('not_started', 'interrupted')
                           or (row['state'] == 'failed' and args.retry_failed)]
            else:
                pending = [row for row in statuses if row['task'] in retry_tasks
                           and row['state'] in ('completed', 'failed')]
                if {row['task'] for row in pending} != retry_tasks:
                    raise ValueError('Targeted retries require finished tasks in the saved plan')
            if pending:
                ready(plan, {row['model'] for row in pending})
                if asyncio.run(schedule(plan, launch, retry_failed=args.retry_failed, retry_tasks=retry_tasks)):
                    return 130
            return int(any(row['state'] != 'completed' for row in status(plan)
                           if retry_tasks is None or row['task'] in retry_tasks))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f'{parser.prog}: {exc}\n')


if __name__ == '__main__':
    raise SystemExit(main())
