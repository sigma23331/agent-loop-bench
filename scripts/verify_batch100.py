"""Check the two frozen cohorts, evidence references, and the locked deep sample."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harbor.models.task.config import TaskConfig
from scripts import audit_sample10
from scripts import checkpoint_batch100 as batch

ROOT = batch.ROOT
CONFIG = batch.CONFIG
FILES = batch.baseline.files


def verify_control(control, task_files, solutions, mode):
    summary_path = ROOT / control['summary']
    value = batch.read(summary_path)
    expected = int(mode == 'oracle')
    if not (value['native_harbor'] and value['status'] == 'completed'
            and value['model_calls'] == 0 and value['reward_value'] == expected):
        raise ValueError(f'Control failed: {summary_path}')
    lifecycle = value['lifecycle']
    for proof in ('offline', 'hidden_tests_and_solution_absent',
                  'submission_frozen', 'separate_verifier_after_agent_stopped'):
        if not lifecycle.get(proof):
            raise ValueError(f'{proof} absent: {summary_path}')
    at_run = batch.read(summary_path.parent / 'task-input-manifest.json')
    expected_files = dict(task_files)
    expected_files.update((f'solution/{key}', digest) for key, digest in solutions.items())
    if at_run != expected_files:
        diff = sorted(key for key in set(at_run) | set(expected_files)
                      if at_run.get(key) != expected_files.get(key))
        raise ValueError(f'Preflight and frozen inputs differ for {summary_path}: {diff}')


def verify_reference_replay(row, record):
    solution = ROOT / record['solution']
    if record.get('status') != 'validated' or FILES(solution) != record['solution_sha256']:
        raise ValueError('Supplemental reference fingerprint differs for ' + row['display_id'])
    task = ROOT / row['task_path']
    frozen_files = FILES(task)
    known = {key: value for key, value in frozen_files.items() if not key.startswith('solution/')}
    compose_name = 'environment/docker-compose.yaml'
    compose = yaml.safe_load((task / compose_name).read_text())
    case_id = 'b100-reference-' + row['display_id'].lower()
    tag = hashlib.sha256(case_id.encode()).hexdigest()[:16]
    compose['services']['main']['image'] = f'hb__b50-{tag}:local'
    retagged = yaml.safe_dump(compose, sort_keys=False).encode()
    known[compose_name] = hashlib.sha256(retagged).hexdigest()
    known.update((f'solution/{key}', value) for key, value in FILES(solution).items())
    bodies = [record['controls']]
    if record['kind'] == 'self_authored':
        bodies.append(record['first_clean_replay'])
        if bodies[0]['oracle']['summary'] == bodies[1]['oracle']['summary']:
            raise ValueError('Self-authored reference did not use two clean replays')
    for checks in bodies:
        manifests = {}
        for mode in ('nop', 'oracle'):
            location = ROOT / checks[mode]['summary']
            at_run = batch.read(location.parent / 'task-input-manifest.json')
            reused = mode == 'nop' and checks[mode].get('reused_frozen_baseline')
            if reused and checks[mode]['summary'] != row['controls']['nop']['summary']:
                raise ValueError('Supplemental replay referenced an unknown empty control')
            if at_run != (frozen_files if reused else known):
                raise ValueError('Supplemental replay inputs differ for ' + row['display_id'])
            raw = batch.read(location)
            if (raw['status'] != 'completed' or raw['reward_value'] != int(mode == 'oracle')
                    or raw['model_calls'] or not raw['native_harbor']
                    or not raw['lifecycle']['separate_verifier_after_agent_stopped']
                    or not raw['lifecycle']['hidden_tests_and_solution_absent']):
                raise ValueError('Supplemental reference control failed for ' + row['display_id'])
            manifests[mode] = batch.read(location.parent / 'submission-manifest.json')
        before, after = manifests['nop'], manifests['oracle']
        changed = {key for key in set(before) | set(after) if before.get(key) != after.get(key)}
        if any(set(Path(path).parts) & {'test', 'tests', 'solution'} for path in changed):
            raise ValueError('Supplemental payload touched tests for ' + row['display_id'])
        if record['kind'] == 'existing_model_submission':
            with Path(ROOT / record['source_archive']).open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != record['archive_sha256']:
                    raise ValueError('Historical submission archive no longer matches the reference')
        if record['kind'] == 'self_authored':
            prefix = ''
            if row['task_id'].startswith('longcli-'):
                prefix = batch.read(task / 'tests/batch-spec.json')['project'] + '/'
            expected = {prefix + path: item for path, item in record['input_changes'].items()}
            if changed != set(expected) or any(before.get(key) != expected[key]['before']
                    or after.get(key) != expected[key]['after'] for key in changed):
                raise ValueError('Self-authored submission exceeded the recorded file scope')


def verify_sample10():
    saved = batch.read(audit_sample10.OUT / 'results.json')
    rows = batch.read(audit_sample10.PLAN)['tasks']
    reproduced = [audit_sample10.check_case(row) for row in rows]
    fields = ('id', 'reward', 'attempts', 'stop', 'submission_sha256',
              'source_revision', 'prompt_sha256')
    for historical, raw in zip(saved['results'], reproduced, strict=True):
        if any(historical[field] != raw[field] for field in fields):
            raise ValueError('Ten-task historical result differs: ' + historical['id'])
    tools_finished = 0
    for row in rows:
        events = audit_sample10.OUT / 'model' / row['display_id'] / 'controller/events.jsonl'
        if events.is_file():
            content = events.read_text()
        else:
            with gzip.open(events.with_suffix('.jsonl.gz'), 'rt') as stream:
                content = stream.read()
        tools_finished += sum(json.loads(line)['event'] == 'task_exec_finished'
                              for line in content.splitlines())
    attempts = sum(item['attempts'] for item in reproduced)
    if (len(reproduced), attempts, tools_finished) != (10, saved['total_attempts'], 355):
        raise ValueError('Unexpected historical ten-task event count')
    return {'tasks': len(reproduced), 'requests': attempts, 'tool_events': tools_finished,
            'results_sha256': batch.baseline.sha(audit_sample10.OUT / 'results.json')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--intake-only', action='store_true')
    args = parser.parse_args()
    older = batch.check_old()
    selection = batch.read(CONFIG / 'selection.json')
    index = batch.read(CONFIG / 'combined-index.json')
    rows = selection['selected']
    if len(rows) != 50 or len(index['tasks']) != 100:
        raise ValueError('Unexpected cohort size')
    if [row['display_id'] for row in index['tasks']] != [f'T{i:02}' for i in range(1, 101)]:
        raise ValueError('Expected contiguous IDs T01–T100 with the original order preserved')
    if len({row['instance_id'] for row in index['tasks']}) != 100:
        raise ValueError('Source instance ID duplicated')
    if index['tasks'][:50] != batch.history():
        raise ValueError('Merged index lost original task metadata or historical findings')
    if len({row['instruction_sha256'] for row in rows}) != 50 or any(
            row['old_shared_goal'] for row in rows):
        raise ValueError('Duplicate expansion prompt or old objective')
    if index['tasks'][50:] != rows:
        raise ValueError('Merged index does not match new cohort')
    manifest = batch.read(CONFIG / 'final-manifest.json')['tasks']
    if len(manifest) != len(rows):
        raise ValueError('Incomplete frozen manifest')
    for row, entry in zip(rows, manifest):
        task = ROOT / row['task_path']
        source = batch.read(task / 'provenance.json')
        case = batch.read(task / 'preflight-case.json')
        if case['id'] != entry['task_id'] or case['base_image_id'] != entry['base_image_id']:
            raise ValueError('Case or base image lock differs for ' + case['id'])
        if FILES(task) != entry['task_inputs']:
            raise ValueError('Frozen task package differs for ' + case['id'])
        if source.get('source_context'):
            archive = Path(source['source_context']) / 'source.tar.gz'
            if batch.baseline.sha(archive) != source['source_archive_sha256']:
                raise ValueError('Shared frozen starter archive differs: ' + case['id'])
        TaskConfig.model_validate_toml((task / 'task.toml').read_text())
        golden = {}
        controls = {'nop'}
        if row['reference_evidence'] == 'A':
            if (task / 'solution').exists():
                raise ValueError('Positive payload still in task directory: ' + row['display_id'])
            reference = batch.read(ROOT / row['reference_index'])
            golden = FILES(ROOT / reference['solution'])
            if reference['status'] != 'validated' or golden != reference['solution_sha256']:
                raise ValueError('Missing or different positive payload: ' + row['display_id'])
            controls.add('oracle')
        if set(row['controls']) != controls:
            raise ValueError('Incorrect controls for ' + row['display_id'])
        for mode in sorted(controls):
            verify_control(row['controls'][mode], entry['task_inputs'], golden, mode)
    sample = batch.read(CONFIG / 'audit-sample.json')
    sampled = {row['display_id'] for row in sample['selection']}
    frame = sample.get('initial_frame', rows)
    if (len(sampled) != 10 or sample['seed'] != batch.SEED
            or sample['selection'] != batch.sample_plan(frame)['selection']):
        raise ValueError('Deep sample is incomplete')
    if not args.intake_only:
        audit = batch.read(CONFIG / 'audit-findings.json')
        excluded = {item['original'] for item in sample['substitutions']}
        added = {item['replacement'] for item in sample['substitutions']}
        evaluated = {item['display_id'] for item in audit['deep_sample']}
        if evaluated != (sampled - excluded) | added or len(evaluated) != 10:
            raise ValueError('Audit findings do not cover the frozen deep sample')
        current = {row['display_id']: row['task_id'] for row in rows}
        if any(current.get(row['display_id']) != row['task_id'] for row in sample['selection']
               if row['display_id'] not in excluded):
            raise ValueError('An audited task version differs from the locked sample')
        for findings in (audit['deep_sample'], audit['directed_risks']):
            for item in findings:
                if not (item['prompt_scope'] and item['representative_test']
                        and item['disposition'] and item['artifact']):
                    raise ValueError('Empty evidence entry for ' + item['display_id'])
                if not (ROOT / item['artifact']).is_file():
                    raise ValueError('Missing evidence file for ' + item['display_id'])
        cohort = {row['display_id']: row for row in index['tasks']}
        for identifier, item in index.get('supplemental_references', {}).items():
            record = batch.read(ROOT / item['origin'])
            if record['display_id'] != identifier or cohort[identifier]['reference_evidence'] != 'B':
                raise ValueError('Incorrect supplemental reference link for ' + identifier)
            verify_reference_replay(cohort[identifier], record)
    status = {
        'old_integrity': older, 'new_verified': len(rows), 'combined': len(index['tasks']),
        'new_source_counts': dict(Counter(row['benchmark'] for row in rows)),
        'new_difficulty_counts': dict(Counter(row['difficulty'] for row in rows)),
        'new_evidence_counts': dict(Counter(row['reference_evidence'] for row in rows)),
        'locked_sample_size': len(sampled), 'deep_review_verified': not args.intake_only,
        'additional_model_calls': 0,
    }
    if not args.intake_only:
        status['historical_sample10'] = verify_sample10()
        status['audit_findings_sha256'] = batch.baseline.sha(CONFIG / 'audit-findings.json')
        status['supplemental_verified'] = len(index.get('supplemental_references', {}))
        selection['state'] = 'frozen_after_deep_audit'
        batch.write(CONFIG / 'selection.json', selection)
    batch.write(CONFIG / ('verified-intake.json' if args.intake_only else 'verified-final.json'), status)
    print(json.dumps(status, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
