"""Run registered native Harbor oracle/nop controls ONLY. Never launches an LLM."""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
REGISTRY = ROOT / 'configs/experiments/harbor-controls.json'
SKIP = {'.git', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.venv', 'node_modules'}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def docker(*args, timeout=180):
    return subprocess.run(['docker', *map(str, args)], capture_output=True, check=True, timeout=timeout)


def inventory():
    rows = docker('image', 'ls', '--no-trunc', '--format', '{{.Repository}}:{{.Tag}} {{.ID}}').stdout.decode().splitlines()
    return dict(row.split(' ', 1) for row in rows)


def hash_files(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file()
            and not any(x in SKIP for x in p.relative_to(root).parts)
            and p.suffix not in ('.pyc', '.pyo')}


def manifest_code(workspace):
    return "import hashlib,json; from pathlib import Path; r=Path(" + repr(workspace) + "); skip=" + repr(SKIP) + "; print(json.dumps({str(p.relative_to(r)):hashlib.sha256(p.read_bytes()).hexdigest() for p in r.rglob('*') if p.is_file() and not any(x in skip for x in p.relative_to(r).parts) and p.suffix not in ('.pyc','.pyo')},sort_keys=True))"


def expected_outcomes(baseline):
    outcomes = {'passed': [], 'failed': []}
    for line in (baseline / 'verifier.txt').read_text().splitlines():
        for prefix, status in (('PASSED ', 'passed'), ('FAILED ', 'failed')):
            if line.startswith(prefix):
                nodeid = line[len(prefix):]
                if status == 'failed':
                    nodeid = nodeid.partition(' - ')[0]
                outcomes[status].append(nodeid)
    return {k: sorted(v) for k, v in outcomes.items()}


async def control(case, mode, output):
    from harbor.job import Job
    from harbor.models.job.config import JobConfig
    from harbor.trial.hooks import TrialEvent
    from src.pilot_boundary import QUIESCE

    assert mode in ('oracle', 'nop')
    task = ROOT / case['path']
    provenance = json.loads((task / 'provenance.json').read_text())
    spec = json.loads((task / 'tests/verifier-spec.json').read_text())
    workspace = spec['workspace']; python = spec['python']
    snapshot_code = manifest_code(workspace)
    for rel, sha in provenance['task_input_sha256'].items():
        assert hashlib.sha256((task / rel).read_bytes()).hexdigest() == sha, rel
    assert inventory().get(provenance['base_image']) == provenance['base_image_id']
    audit = {'mode': mode, 'model_calls': 0, 'events': [], 'boundary_verified': False}
    mode_dir = output / case['id'] / mode
    mode_dir.mkdir(parents=True)
    container = None

    async def lifecycle(event):
        nonlocal container
        audit['events'].append(event.event.value)
        project = re.sub('[^a-z0-9_-]', '-', (event.trial_name + '__env').lower())
        if event.event == TrialEvent.AGENT_START:
            ids = docker('ps', '-q', '--filter', 'label=com.docker.compose.project=' + project,
                         '--filter', 'label=com.docker.compose.service=main').stdout.decode().split()
            assert len(ids) == 1, (project, ids)
            container = ids[0]
            info = json.loads(docker('inspect', container).stdout)[0]
            assert info['HostConfig']['NetworkMode'] == 'none'
            assert info['Config']['User'] == '1000:1000'
            assert not info['HostConfig']['Privileged']
            assert info['HostConfig']['PidMode'] == ''
            paths = json.loads(docker('exec', container, python, '-c',
                "import json;from pathlib import Path;print(json.dumps({p:Path(p).exists() for p in " + repr(['/solution','/tests',workspace+'/.git']) + "}))").stdout)
            assert not any(paths.values()), paths
            manifest = json.loads(docker('exec', container, python, '-c', snapshot_code).stdout)
            assert manifest == provenance['starter_file_sha256'], 'Starting source changed'
            audit.update(agent_container=container, agent_hostname=info['Config']['Hostname'],
                         image_id=info['Image'], network='none', agent_user=info['Config']['User'],
                         starter_matches_original=True, answers_and_hidden_tests_absent=True,
                         pid_mode=info['HostConfig']['PidMode'])
        elif event.event == TrialEvent.AGENT_END:
            assert container
            q = docker('exec', '--user', '1000:1000', container, python, '-c', QUIESCE)
            audit['quiescence'] = json.loads(q.stdout)
            manifest = json.loads(docker('exec', container, python, '-c', snapshot_code).stdout)
            write(mode_dir / 'submission-manifest.json', manifest)
            audit['boundary_verified'] = True
        elif event.event == TrialEvent.VERIFICATION_START:
            assert audit['boundary_verified']
            assert not docker('ps', '-q', '--filter', 'id=' + container).stdout.strip()
            audit['agent_stopped_before_verification'] = True
        write(mode_dir / 'lifecycle-audit.json', audit)

    config = JobConfig.model_validate({
        'job_name': mode, 'jobs_dir': str(mode_dir / 'jobs'),
        'n_attempts': 1, 'n_concurrent_trials': 1, 'quiet': True,
        'retry': {'max_retries': 0},
        'agents': [{'name': mode}],
        'tasks': [{'path': str(task)}],
        'environment': {'type': 'docker', 'delete': True},
    })
    job = await Job.create(config)
    for event in (TrialEvent.AGENT_START, TrialEvent.AGENT_END, TrialEvent.VERIFICATION_START):
        job.add_hook(event, lifecycle)
    await job.run()
    trials = list((mode_dir / 'jobs' / mode).glob('*/result.json'))
    assert len(trials) == 1, trials
    trial = trials[0].parent
    result = json.loads(trials[0].read_text())
    assert not result.get('exception_info'), result.get('exception_info')
    exit_file = trial / 'agent/exit-code.txt'
    assert not exit_file.exists() or int(exit_file.read_text()) == 0, 'Reference/diagnostic command failed before grading'
    score = json.loads((trial / 'verifier/score.json').read_text())
    baseline = ROOT / case['baselines'][mode]
    old = json.loads((baseline / 'score.json').read_text())
    keys = ('reward', 'tests', 'passed', 'failures', 'errors', 'skipped')
    compare = case.get('compare_baseline', True)
    actual = {status: sorted(c['nodeid'] for c in score['test_cases'] if c['status'] == status)
              for status in ('passed', 'failed')}
    expected = expected_outcomes(baseline)
    if compare:
        assert all(score[k] == old[k] for k in keys), ({k: score[k] for k in keys}, {k: old[k] for k in keys})
        assert actual == expected, 'Per-test outcomes differ from the earlier pilot'
    assert all(c['nodeid'] for c in score['test_cases']), 'Unmapped testcase'
    reward = float((trial / 'verifier/reward.txt').read_text().strip())
    assert reward == score['reward']
    assert result['verifier_result']['rewards']['reward'] == reward
    assert score['verifier_hostname'] != audit['agent_hostname']
    assert not score['ipv4_default_routes'] and not score['ipv6_default_routes'], score['network_interfaces']
    assert audit['boundary_verified'] and audit['agent_stopped_before_verification']
    frozen = json.loads((mode_dir / 'submission-manifest.json').read_text())
    artifact_path = trial / 'artifacts' / workspace.lstrip('/')
    collected = hash_files(artifact_path)
    assert collected == frozen, 'Harbor artifact differs from frozen submission'
    summary = {'task_id': case['id'], 'mode': mode, **{k: score[k] for k in keys},
               'model_calls': 0, 'native_harbor': True, 'baseline_counts_match': compare,
               'passed_and_failed_test_ids_match': compare, 'separate_verifier_verified': True,
               'frozen_artifact_matches': True, 'boundary_verified': True,
               'trusted_tests_sha256': score['trusted_archive_sha256'],
               'diagnostic_not_model_trial': not compare,
               'verifier_dir': str((trial / 'verifier').relative_to(output)),
               'trial_result': str(trials[0].relative_to(output))}
    write(mode_dir / 'summary.json', summary)
    # Drop only the redundant whole checkout. Preserve native Harbor configs,
    # locks, original trial result, verifier logs, hashes and exact outcomes.
    artifacts = artifact_path
    count = sum(p.stat().st_size for p in artifacts.rglob('*') if p.is_file())
    if artifacts.exists(): shutil.rmtree(artifacts)
    write(mode_dir / 'retention.json', {'deleted_full_checkout_logical_bytes': count,
                                     'preserved': ['native Harbor configs/locks/result', 'verifier logs', 'submission hashes'],
                                     'full_checkout_retained': False})
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


async def main_async(args, cases, output):
    before = inventory()
    results = []
    report = {'started_at': datetime.now(timezone.utc).isoformat(),
              'harbor_version': version('harbor'), 'model_calls': 0,
              'agents_allowlist': ['oracle', 'nop'], 'status': 'running'}
    write(output / 'summary.json', report)
    try:
        for case in cases:
            for mode in ('oracle', 'nop'):
                results.append(await control(case, mode, output))
        report.update(status='passed', controls=results,
                      note='Validates native task lifecycle and score equivalence; no model adapter or B=50 validation.')
    except Exception as exc:
        report.update(status='failed', error=type(exc).__name__ + ': ' + str(exc))
        raise
    finally:
        actions = []
        after = inventory()
        # Only images created by this invocation, exclusively Harbor-tagged,
        # with no container users. Never prune shared caches or base images.
        old_ids = set(before.values())
        for ident in sorted(set(after.values()) - old_ids):
            tags = [name for name, value in after.items() if value == ident]
            if not tags or not all(name.startswith('hb__') for name in tags):
                continue
            users = docker('ps', '-aq', '--filter', 'ancestor=' + ident).stdout.strip()
            if not users:
                r = docker('image', 'rm', *tags)
                actions.append({'image_id': ident, 'tags': tags, 'removed': True})
        report.update(finished_at=datetime.now(timezone.utc).isoformat(), image_cleanup=actions)
        write(output / 'summary.json', report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task', action='append', help='Registered task ID; repeatable')
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--output', type=Path, help='New directory under runs; must not exist')
    args = parser.parse_args()
    registry = json.loads(REGISTRY.read_text())
    cases = [c for c in registry['tasks'] if not args.task or c['id'] in args.task]
    if args.task and set(args.task) - {c['id'] for c in cases}:
        parser.error('Unknown or unregistered task')
    if args.list:
        print('\n'.join(c['id'] + '  ' + c['path'] + '  oracle+nop only' for c in cases))
        return
    if not cases:
        parser.error('No registered tasks')
    output = (args.output or ROOT / 'runs' / ('harbor-controls-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))).resolve()
    if not output.is_relative_to(ROOT / 'runs') or output.exists():
        parser.error('Output must be a new directory under project runs')
    # No provider credentials or subscription authentication is read by this
    # runner; native oracle/nop agents contain no inference calls.
    for key in list(os.environ):
        if any(key.startswith(p) for p in ('OPENAI_', 'ANTHROPIC_', 'DEEPSEEK_', 'CODEX_AUTH', 'CLAUDE_CODE_OAUTH')):
            os.environ.pop(key)
    os.environ.update(HARBOR_TELEMETRY='0', OTEL_SDK_DISABLED='true', PYTHONDONTWRITEBYTECODE='1')
    asyncio.run(main_async(args, cases, output))


if __name__ == '__main__':
    main()
