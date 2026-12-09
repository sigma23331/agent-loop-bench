"""Execute one comparison attempt with the existing Harbor lifecycle and offline tool."""

from contextlib import nullcontext
from importlib.metadata import version
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib

from scripts import batch50_native as native
from scripts import run_real_pilot as old
from scripts.run_sample10 import SCAN, SampleAgent, scan_container
from src.messages_route import TOKEN_FIELDS, UNKNOWN
from src.mock_messages import serve_model

from harbor.job import Job
from harbor.models.job.config import JobConfig
from harbor.trial.hooks import TrialEvent

ROOT = Path(__file__).resolve().parents[1]


class ComparisonAgent(SampleAgent):
    @staticmethod
    def name():
        return 'claude-code-offline-messages'

    def version(self):
        return '1.0'


def ready(plan, pending_models):
    if version('harbor') != plan['harbor_version']:
        raise ValueError('Expected Harbor ' + plan['harbor_version'])
    if plan['mode'] != 'probe':
        checked = old.cmd(['claude', '--version'], env=old.base_env(Path('/private/tmp')), check=False)
        reported = old.text(checked).split()
        if checked.returncode or not reported or reported[0] != plan['controller_version']:
            raise ValueError('Expected installed Claude Code ' + plan['controller_version'])
    if plan['mode'] == 'real':
        for model in plan['models']:
            if model['id'] in pending_models and not os.environ.get(model['key_env']):
                raise ValueError('Set credential environment variable ' + model['key_env'])
    if old.docker('info', '--format', '{{.ServerVersion}}', check=False).returncode:
        raise ValueError('The Docker daemon is unavailable')


def read_optional(path, fallback):
    return old.read_json(path) if path.exists() else fallback


def lines(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def checked_base(task, case, frozen_base):
    """Check the actual FROM image locally before Harbor can build the task image."""
    build_from = [line.split()[1] for line in (task / 'environment/Dockerfile').read_text().splitlines()
                  if line.upper().startswith('FROM ')]
    if len(build_from) != 1:
        raise ValueError('Expected one frozen Docker base image')
    ref = build_from[0]
    locks = old.read_json(ROOT / 'configs/batch50/runtime-lock.json')['images']
    lock = locks.get(case['base_image'], {})
    source = old.read_json(task / 'provenance.json')
    expected = frozen_base or case.get('base_image_id') or lock.get('content_id') or source.get('base_image_id')
    info = old.docker('image', 'inspect', '--format', '{{.Id}}', ref, check=False)
    if info.returncode:
        raise ValueError(f'Local Docker base image is missing: {ref}')
    actual = old.text(info).strip()
    if expected and expected != actual:
        raise ValueError(f'Local Docker base differs from the frozen image: {ref}')
    return {'base_image': ref, 'base_image_id': actual, 'expected_base_image_id': expected or UNKNOWN}


def retain_image(image_id):
    tag = 'agent-loop-multimodel:' + image_id.removeprefix('sha256:')
    if old.docker('image', 'tag', image_id, tag, check=False).returncode:
        raise ValueError(f'Locked local agent image is unavailable: {image_id}')
    return tag


def run_stats(runtime, mode):
    requests = lines(runtime / 'requests.jsonl')
    events = lines(runtime / 'events.jsonl')
    generations = [event for event in requests if event['event'] == 'forwarded' and event['generation']]
    responses = {event['request_id']: event for event in requests if event['event'] == 'message_evidence'}
    upstream_errors = {}
    for event in requests:
        if not event.get('generation'):
            continue
        kind = event['event']
        if kind == 'upstream_response' and not 200 <= event['status'] < 300:
            upstream_errors[event['request_id']] = {'http_status': event['status']}
        elif kind in ('upstream_error', 'stream_error'):
            upstream_errors[event['request_id']] = {'kind': kind, 'error': event['error']}
        elif kind == 'message_evidence' and not event['protocol_ok']:
            upstream_errors[event['request_id']] = {'kind': 'incomplete_or_invalid_messages_response'}
    identity = {}
    for field in ('model', 'model_version', 'weight_version'):
        values = sorted({event['response_identity'][field] for event in responses.values()
                         if field in event['response_identity']})
        identity[field] = values[0] if len(values) == 1 else values or UNKNOWN
    usage = {}
    for field in TOKEN_FIELDS:
        counts = [event['usage'][field] for event in responses.values() if field in event['usage']]
        usage[field] = {'observed_total': sum(counts) if counts else UNKNOWN, 'requests_reported': len(counts)}
    requests_with_inference = [e['inference'] for e in generations if 'inference' in e]
    return {
        'request_attempts': len(generations),
        'real_model_requests': len(generations) if mode == 'real' else 0,
        'count_tokens_requests': sum(not event.get('generation') and event['event'] == 'forwarded'
                                     for event in requests),
        'sdk_retry_attempts': sum(event.get('sdk_retry_count', 0) > 0 for event in generations),
        'identical_request_retries': sum(event['identical_attempt'] > 1 for event in generations),
        'budget_rejections': sum(event['event'] == 'blocked' for event in requests),
        'tool_feedback_responses': sum(
            event.get('tool_feedback', False)
            and responses.get(event['request_id'], {}).get('protocol_ok', False)
            and event['request_id'] not in upstream_errors for event in generations
        ),
        'tool_commands_started': sum(event['event'] == 'task_exec_started' for event in events),
        'tool_commands_completed': sum(event['event'] == 'task_exec_finished' for event in events),
        'returned_model': identity['model'], 'model_version': identity['model_version'],
        'weight_version': identity['weight_version'], 'token_usage': usage,
        'first_request_inference': requests_with_inference[0] if requests_with_inference else UNKNOWN,
        'provider_errors': upstream_errors,
        'terminal_provider_error': (upstream_errors.get(generations[-1]['request_id'])
                                    if generations else None),
        'rejected_controller_requests': [event['reason'] for event in requests if event['event'] == 'request_rejected'],
    }


async def execute(plan, model, task, dest, audit, base_url):
    task_path = ROOT / task['task_path']
    case = old.read_json(task_path / 'preflight-case.json')
    # Keep compatibility with both frozen manifests' existing file exclusion rules.
    from scripts.finalize_batch50 import manifest
    expected = task['task_file_sha256']
    actual = manifest(task_path) if task_path.parent.name == 'batch50' else native.files(task_path)
    if expected != actual:
        raise ValueError('Task package fingerprint differs from the freeze')
    runtime = dest / 'controller'
    runtime.mkdir()
    audit.update(checked_base(task_path, case, task.get('frozen_base_image_id')))
    config = tomllib.loads((task_path / 'task.toml').read_text())
    if config['verifier']['environment_mode'] != 'separate':
        raise ValueError('Expected a separate Harbor verifier')
    baseline = {}
    state = {'workspace': case['workspace'], 'python': case['python']}
    lock_dir = Path(plan['output']) / 'image-locks'
    lock_dir.mkdir(exist_ok=True)
    image_lock = lock_dir / (task['id'] + '.json')
    locked = task.get('agent_image_id') or read_optional(image_lock, {}).get('agent_image_id')
    environment = {'type': 'docker', 'delete': False}
    if locked:
        tag = retain_image(locked)
        overlay = dest / 'locked-image.compose.yaml'
        overlay.write_text(f'services:\n  main:\n    image: {tag}\n    pull_policy: never\n    build: !reset null\n')
        environment['extra_docker_compose'] = [str(overlay)]

    async def hook(event):
        if event.event == TrialEvent.AGENT_START:
            if (dest / 'interrupt-requested').exists():
                raise InterruptedError('Interrupted before agent launch')
            project = re.sub('[^a-z0-9_-]', '-', (event.trial_name + '__env').lower())
            filters = ('--filter', 'label=com.docker.compose.project=' + project,
                       '--filter', 'label=com.docker.compose.service=main')
            ids = old.docker('ps', '-q', *filters).stdout.decode().split()
            if len(ids) != 1:
                raise ValueError('Harbor agent container could not be identified')
            state['container'] = container = ids[0]
            info = json.loads(old.docker('inspect', container).stdout)[0]
            if info['Config']['User'] != '1000:1000' or info['HostConfig']['NetworkMode'] != 'none':
                raise ValueError('Harbor agent environment differs from the offline lock')
            old.docker('exec', container, 'sh', '-c',
                       'test ! -e /tests && test ! -L /tests && test ! -e /solution && test ! -L /solution')
            audit.update(agent_image_id=info['Image'], offline=True, hidden_tests_and_solution_absent=True)
            historical = audit['historical_agent_image_id']
            audit['matches_historical_agent_image'] = (info['Image'] == historical if historical != UNKNOWN else UNKNOWN)
            if locked and info['Image'] != locked:
                raise ValueError('Agent image differs from the task or experiment lock')
            baseline.update(scan_container(state))
            if not image_lock.exists():
                retain_image(info['Image'])
                old.write_json(image_lock, {'agent_image_id': info['Image'], 'base_image_id': audit['base_image_id']})
            old.write_json(dest / 'environment.json', audit)
            (dest / 'container-id.txt').write_text(container)
        elif event.event == TrialEvent.AGENT_END:
            frozen = runtime / 'submission-manifest.json'
            audit['submission_frozen'] = frozen.exists() and scan_container(state) == old.read_json(frozen)
            if not audit['submission_frozen']:
                raise ValueError('Could not verify the frozen submission')
        elif event.event == TrialEvent.VERIFICATION_START:
            if not audit.get('submission_frozen') or old.docker('ps', '-q', '--filter',
                                                                'id=' + state['container']).stdout.strip():
                raise ValueError('Independent verification lifecycle could not be confirmed')
            audit['separate_verification'] = True

    mode = plan['mode']
    agent_args = {'run_dir': str(runtime), 'container_file': str(dest / 'container-id.txt'),
                  'workspace': state['workspace'], 'python': state['python'], 'budget': plan['budget'],
                  'seconds': plan['seconds'], 'mode': 'model' if mode == 'real' else mode,
                  'controller_version': plan['controller_version']}
    if plan.get('retain_trajectory'):
        agent_args['retain_trajectory'] = True
    if mode != 'probe':
        agent_args.update(route={'base_url': base_url, **{k: model[k] for k in ('model', 'auth', 'inference')}},
                          key_env=model['key_env'] if mode == 'real' else None)
    cfg = JobConfig.model_validate({
        'job_name': 'harbor', 'jobs_dir': str(dest / 'jobs'), 'n_attempts': 1, 'n_concurrent_trials': 1,
        'quiet': True, 'retry': {'max_retries': 0},
        'agents': [{'import_path': 'src.multimodel_trial:ComparisonAgent', 'model_name': model['model'],
                    'skip_model_parsing': True, 'override_timeout_sec': plan['seconds'] + 180, 'kwargs': agent_args}],
        'tasks': [{'path': str(task_path)}], 'environment': environment,
    })
    job = await Job.create(cfg)
    for event in (TrialEvent.AGENT_START, TrialEvent.AGENT_END, TrialEvent.VERIFICATION_START):
        job.add_hook(event, hook)
    await job.run()

    result_file, = (dest / 'jobs/harbor').glob('*/result.json')
    result = old.read_json(result_file)
    if result.get('exception_info'):
        error = result['exception_info']['exception_type']
        return {'harbor_exception': error, 'trial_result': str(result_file),
                'score_status': 'scorer_timeout' if audit.get('separate_verification') and 'Timeout' in error else
                'scorer_error' if audit.get('separate_verification') else 'not_scored'}

    artifact_dir = result_file.parent / 'artifacts'
    artifact = artifact_dir / state['workspace'].lstrip('/')
    frozen = old.read_json(runtime / 'submission-manifest.json')
    after = json.loads(subprocess.check_output([sys.executable, '-c', SCAN, str(artifact)]))
    if not audit.get('separate_verification') or after != frozen:
        raise ValueError('Verifier input does not match the frozen submission')
    changes = {key: {'before': baseline.get(key), 'after': after.get(key)}
               for key in sorted(after.keys() | baseline.keys()) if after.get(key) != baseline.get(key)}
    old.write_json(dest / 'changes.json', changes)
    if changes:
        with tarfile.open(dest / 'changed-files.tar.gz', 'w:gz') as archive:
            for key, diff in changes.items():
                if diff['after'] is not None:
                    archive.add(artifact / key, arcname=key, recursive=False)
    shutil.rmtree(artifact_dir)

    reward = ((result.get('verifier_result') or {}).get('rewards') or {}).get('reward')
    verifier = result_file.parent / 'verifier'
    score = read_optional(verifier / 'score.json', None)
    detail = None
    if reward is None or result.get('reward_valid') is False:
        detail = 'missing_or_invalid_harbor_reward'
    elif score is not None and score.get('status') != 'scored':
        detail = 'verifier_reported_error'
    elif case['kind'] == 'official-pro' and not (verifier / 'output.json').exists():
        # The test patch and official parser can fail before any assertions run.
        # Retain the original Harbor reward even when this happens.
        detail = 'missing_official_parser_output'
    return {'score_status': 'scorer_error' if detail else 'passed' if reward == 1 else 'model_assertion_failed',
            'scorer_error_detail': detail, 'harbor_reward': reward, 'trial_result': str(result_file),
            'submission_sha256': hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()}


def outcome(dest, controller, stats, scoring, mock_receipt):
    if (dest / 'interrupt-requested').exists() or controller.get('freeze_reason') == 'interrupted':
        return 'interrupted', 'interrupted'
    reason = controller.get('freeze_reason')
    if reason == 'timeout' or (scoring['score_status'] == 'not_scored'
                               and 'Timeout' in scoring.get('harbor_exception', '')):
        return 'failed', 'timeout'
    if reason != 'budget_boundary' and stats['terminal_provider_error']:
        return 'failed', 'provider_error'
    if reason == 'controller_error' or controller.get('invalid_reason'):
        return 'failed', 'controller_error'
    if scoring['score_status'] in ('scorer_timeout', 'scorer_error'):
        return 'failed', scoring['score_status']
    if scoring['score_status'] == 'not_scored':
        return 'failed', 'infrastructure_error'
    if mock_receipt and (mock_receipt['generation_requests'] != stats['request_attempts']
                         or (reason != 'budget_boundary' and not mock_receipt['verified_tool_feedback'])):
        return 'failed', 'mock_protocol_check_failed'
    if not controller.get('post_freeze_write_blocked') or (
        controller.get('request_attempts') != stats['request_attempts']
        or not 0 < stats['request_attempts'] <= controller['budget']
    ):
        return 'failed', 'budget_or_freeze_invariant_failed'
    return 'completed', 'budget_exhausted' if reason == 'budget_boundary' else 'early_exit'


async def launch(plan, model, task, dest):
    audit = {'agent_image_id': UNKNOWN, 'base_image_id': UNKNOWN, 'verifier_image_id': UNKNOWN,
             'historical_agent_image_id': task.get('historical_agent_image_id', UNKNOWN)}
    scoring = {'score_status': 'not_scored'}
    mode = plan['mode']
    upstream = serve_model(model) if mode == 'mock' else nullcontext((model['base_url'], None))
    mock_receipt = None
    try:
        with upstream as (base_url, mock_receipt):
            scoring = await execute(plan, model, task, dest, audit, base_url)
    except Exception as exc:
        scoring['execution_error'] = str(exc) if type(exc) is ValueError else type(exc).__name__
    runtime = dest / 'controller'
    stats = run_stats(runtime, mode)
    controller = read_optional(runtime / 'controller-result.json', {})
    state, reason = outcome(dest, controller, stats, scoring, mock_receipt)
    old.write_json(dest / 'environment.json', audit)
    return {'state': state, 'end_reason': reason, 'mode': mode, 'task': task['id'],
            'requested_model': model['model'], 'provider': model['provider'],
            'configured_base_url': model['base_url'], 'protocol': model['protocol'],
            'returned_model_differs': stats['returned_model'] not in (UNKNOWN, model['model']),
            'configured_inference': model['inference'], 'package_sha256': task['package_sha256'],
            'instruction_sha256': task['instruction_sha256'], 'harbor_version': plan['harbor_version'],
            'controller': controller, 'environment': audit, 'mock': mock_receipt, **stats, **scoring}
