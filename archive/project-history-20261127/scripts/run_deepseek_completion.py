"""Two original-task completion diagnostics; not a revised-prompt difficulty trial."""
import argparse
import asyncio
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import validate_harbor_tasks as controls
from scripts import run_real_pilot as old


def write(path, data):
    controls.write(path, data)


def changes_from_archive(case, blob, output):
    if case['id'].startswith('nl2-'):
        before = {}
    else:
        source = ROOT.parent/'reference_bench/audit/sources/feature-packaging-start'
        before = {name: (source/name).read_bytes() for name in controls.hash_files(source)}
    with tarfile.open(fileobj=io.BytesIO(blob), mode='r:gz') as tar:
        after = {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}
    import difflib
    rows = []; patch = []
    for name in sorted(before.keys() | after.keys()):
        a = before.get(name); b = after.get(name)
        if a == b:
            continue
        rows.append({'path': name, 'before_sha256': hashlib.sha256(a).hexdigest() if a is not None else None,
                     'after_sha256': hashlib.sha256(b).hexdigest() if b is not None else None})
        if b is not None:
            dest = output/'changes'/name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b)
        try:
            patch.extend(difflib.unified_diff((a or b'').decode().splitlines(True),
                         (b or b'').decode().splitlines(True), fromfile='a/'+name, tofile='b/'+name))
        except UnicodeDecodeError:
            patch.append('Binary changed: '+name+'\n')
    write(output/'changes.json', rows)
    (output/'submission.patch').write_text(''.join(patch))


async def run_case(case, output, mode, *, budget=200, seconds=3600, snapshot=None, expected_revision=None):
    from harbor.job import Job
    from harbor.models.job.config import JobConfig
    from harbor.trial.hooks import TrialEvent
    from src.pilot_boundary import QUIESCE
    task = ROOT/case['path']
    provenance = old.read_json(task/'provenance.json')
    current_prompt_sha = old.sha(task/'instruction.md')
    if expected_revision is None:
        assert current_prompt_sha == provenance['original_prompt_sha256'], 'Original-prompt experiment only: refuse revised task prompts'
    else:
        assert provenance.get('task_revision') == expected_revision
        assert current_prompt_sha == provenance['current_prompt_sha256']
        revision = old.read_json(ROOT/provenance['revision_record'])
        assert revision['version'] == expected_revision and revision['revised_prompt_sha256'] == current_prompt_sha
        assert all(old.sha(task/rel) == digest for rel, digest in revision['all_other_task_files_sha256'].items()), 'Non-prompt task input changed'
    spec = old.read_json(task/'tests/verifier-spec.json')
    for rel, digest in provenance['task_input_sha256'].items():
        assert old.sha(task/rel) == digest, rel
    assert controls.inventory()[provenance['base_image']] == provenance['base_image_id']
    out = output/case['id']/mode
    out.mkdir(parents=True)
    runtime = out/'controller'
    runtime.mkdir()
    container = None
    audit = {'events': [], 'native_harbor': True, 'mode': mode, 'boundary_verified': False}
    code = controls.manifest_code(spec['workspace'])

    async def lifecycle(event):
        nonlocal container
        audit['events'].append(event.event.value)
        project = re.sub('[^a-z0-9_-]', '-', (event.trial_name+'__env').lower())
        if event.event == TrialEvent.AGENT_START:
            ids = controls.docker('ps', '-q', '--filter', 'label=com.docker.compose.project='+project,
                                  '--filter', 'label=com.docker.compose.service=main').stdout.decode().split()
            assert len(ids) == 1
            container = ids[0]
            (out/'container-id.txt').write_text(container)
            info = json.loads(controls.docker('inspect', container).stdout)[0]
            assert info['HostConfig']['NetworkMode'] == 'none'
            assert info['Config']['User'] == '1000:1000'
            assert not info['HostConfig']['Privileged'] and info['HostConfig']['PidMode'] == ''
            paths = json.loads(controls.docker('exec', container, spec['python'], '-c',
                "import json;from pathlib import Path;print(json.dumps({p:Path(p).exists() for p in "+repr(['/solution','/tests',spec['workspace']+'/.git'])+"}))").stdout)
            assert not any(paths.values()), paths
            assert json.loads(controls.docker('exec', container, spec['python'], '-c', code).stdout) == provenance['starter_file_sha256']
            audit.update(original_starter_verified=True, hidden_assets_absent=True,
                         agent_container=container, agent_hostname=info['Config']['Hostname'],
                         image_id=info['Image'], network='none', user=info['Config']['User'])
        elif event.event == TrialEvent.AGENT_END:
            audit['quiescence'] = json.loads(controls.docker('exec', '--user', '1000:1000', container,
                                                           spec['python'], '-c', QUIESCE).stdout)
            manifest = json.loads(controls.docker('exec', container, spec['python'], '-c', code).stdout)
            write(out/'submission-manifest.json', manifest)
            audit['boundary_verified'] = True
        elif event.event == TrialEvent.VERIFICATION_START:
            assert audit['boundary_verified']
            assert not controls.docker('ps', '-q', '--filter', 'id='+container).stdout.strip()
            audit['agent_stopped_before_verification'] = True
        write(out/'lifecycle-audit.json', audit)

    config = JobConfig.model_validate({
        'job_name': mode, 'jobs_dir': str(out/'jobs'), 'n_attempts': 1,
        'n_concurrent_trials': 1, 'quiet': True, 'retry': {'max_retries': 0},
        'agents': [{'import_path': 'src.deepseek_harbor_agent:DeepSeekHarborAgent',
                    'model_name': 'deepseek-flash', 'skip_model_parsing': True,
                    'override_timeout_sec': seconds+180,
                    'kwargs': {'run_dir': str(runtime), 'container_file': str(out/'container-id.txt'),
                               'workspace': spec['workspace'], 'python': spec['python'],
                               'mode': 'probe' if mode == 'probe' else 'replay' if snapshot else 'model',
                               'budget': budget, 'seconds': seconds, 'snapshot': str(snapshot) if snapshot else None}}],
        'tasks': [{'path': str(task)}], 'environment': {'type': 'docker', 'delete': True}})
    job = await Job.create(config)
    for event in (TrialEvent.AGENT_START, TrialEvent.AGENT_END, TrialEvent.VERIFICATION_START):
        job.add_hook(event, lifecycle)
    await job.run()
    trials = list((out/'jobs'/mode).glob('*/result.json'))
    assert len(trials) == 1
    trial = trials[0].parent
    result = old.read_json(trials[0])
    assert not result.get('exception_info'), result.get('exception_info')
    agent = old.read_json(runtime/'controller-result.json')
    assert not agent.get('invalid_reason'), agent
    score = old.read_json(trial/'verifier/score.json')
    assert score['reward'] == result['verifier_result']['rewards']['reward']
    assert score['verifier_hostname'] != audit['agent_hostname']
    assert not score['ipv4_default_routes'] and not score['ipv6_default_routes']
    assert audit['boundary_verified'] and audit['agent_stopped_before_verification']
    artifacts = trial/'artifacts'/spec['workspace'].lstrip('/')
    assert controls.hash_files(artifacts) == old.read_json(out/'submission-manifest.json')
    if mode == 'model':
        changes_from_archive(case, (runtime/'submission.tar.gz').read_bytes(), out)
    elif mode == 'probe':
        assert agent['probe_passed']
        assert score['reward'] == 0
    keys = ('reward','tests','passed','failures','errors','skipped')
    summary = {'task_id': case['id'], 'mode': mode, **{k: score[k] for k in keys},
               'controller': agent, 'original_prompt_sha256': provenance['original_prompt_sha256'],
               'current_prompt_sha256': current_prompt_sha, 'task_revision': expected_revision or 'original',
               'native_harbor': True, 'separate_verifier_verified': True,
               'frozen_artifact_matches': True, 'boundary_verified': True,
               'hidden_feedback_returned_to_model': False,
               'verifier_dir': str((trial/'verifier').relative_to(output)),
               'trial_result': str(trials[0].relative_to(output))}
    write(out/'summary.json', summary)
    shutil.rmtree(artifacts)
    for filename in ('pytest.txt', 'junit.xml'):
        f = trial/'verifier'/filename
        if f.exists():
            with gzip.open(str(f)+'.gz','wb') as compressed:
                compressed.write(f.read_bytes())
            f.unlink()
    print('RESULT', json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


async def main_async(args):
    output = args.output.resolve()
    assert output.is_relative_to(ROOT/'runs') and not output.exists()
    output.mkdir(parents=True)
    cases = old.read_json(ROOT/'configs/experiments/harbor-controls.json')['tasks']
    cases = [c for c in cases if c['id'] in ('nl2-jsonlines', 'feature-packaging')]
    before = controls.inventory()
    report = {'started_at': old.now(), 'status': 'running', 'tasks': [c['id'] for c in cases],
              'original_prompts_unmodified': True, 'model_runs_cap': 0 if args.probe else 2,
              'budget_per_run': 2 if args.probe else 200, 'timeout_per_run_sec': 60 if args.probe else 3600,
              'purpose': 'Fresh original-task completion diagnostic, not continuation of old B50',
              'checkpoint_schedule': [50,100,150], 'hidden_feedback_to_model': False,
              'adapter_sha256': old.sha(ROOT/'src/deepseek_harbor_agent.py'),
              'runner_sha256': old.sha(Path(__file__))}
    write(output/'experiment.json', report)
    try:
        if args.probe:
            report['results'] = [await run_case(next(c for c in cases if c['id']=='nl2-jsonlines'), output,
                                                'probe', budget=2, seconds=60)]
        else:
            probe = old.read_json(args.probe_evidence/'experiment.json')
            assert probe['status'] == 'completed' and probe['model_runs_cap'] == 0
            assert probe['adapter_sha256'] == report['adapter_sha256']
            outcomes = await asyncio.gather(*(run_case(case, output, 'model') for case in cases), return_exceptions=True)
            results = []
            for case, outcome in zip(cases, outcomes):
                if isinstance(outcome, Exception):
                    results.append({'task_id':case['id'], 'status':'invalid', 'error':str(outcome)[:2000]})
                    continue
                runtime = output/case['id']/'model/controller'
                checkpoints = old.read_json(runtime/'checkpoints.json') if (runtime/'checkpoints.json').exists() else []
                replay_results = []
                for checkpoint in checkpoints:
                    snap = Path(checkpoint['archive'])
                    assert old.sha(snap) == checkpoint['sha256']
                    evaluated = await run_case(case, output, f'checkpoint-{checkpoint["request_attempts"]:03d}',
                                               snapshot=snap, seconds=60)
                    replay_results.append({'request_attempts': checkpoint['request_attempts'],
                                           **{k:evaluated[k] for k in ('reward','tests','passed','failures','errors','skipped')}})
                outcome['checkpoints'] = replay_results
                results.append(outcome)
            report['results'] = results
        report['status'] = 'completed' if all(r.get('status')!='invalid' for r in report['results']) else 'completed_with_invalid_trials'
    except Exception as exc:
        report.update(status='failed', error=type(exc).__name__+': '+str(exc)[:2000])
        raise
    finally:
        cleanup = []
        for runtime in output.glob('*/model/controller'):
            old.clean_run(runtime)
            snaps = runtime/'snapshots'
            if snaps.exists():
                paths = [{'path':str(p.relative_to(output)), 'bytes':p.stat().st_size, 'sha256':old.sha(p)} for p in snaps.iterdir()]
                shutil.rmtree(snaps)
                cleanup.extend(paths)
        for runtime in output.glob('*/probe/controller'):
            old.clean_run(runtime)
        after = controls.inventory()
        for image_id in set(after.values())-set(before.values()):
            tags = [name for name,value in after.items() if value==image_id]
            if tags and all(name.startswith('hb__') for name in tags) and not controls.docker('ps','-aq','--filter','ancestor='+image_id).stdout.strip():
                controls.docker('image','rm',*tags)
        write(output/'cleanup.json', {'removed_snapshot_archives':cleanup, 'shared_dependencies_preserved':True})
        report['finished_at'] = old.now()
        write(output/'experiment.json',report)
        print('EXPERIMENT',json.dumps(report,ensure_ascii=False),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--probe',action='store_true')
    parser.add_argument('--probe-evidence',type=Path)
    args=parser.parse_args()
    assert args.probe or args.probe_evidence
    os.environ.update(HARBOR_TELEMETRY='0', OTEL_SDK_DISABLED='true', PYTHONDONTWRITEBYTECODE='1')
    asyncio.run(main_async(args))

if __name__=='__main__':main()
