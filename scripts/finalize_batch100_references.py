"""Index official, recovered, and independently verified supplemental references."""
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import checkpoint_batch100 as batch
from scripts.verify_batch100 import verify_reference_replay


def reference_rows(cohort, supplements):
    for task in cohort:
        identifier = task['display_id']
        common = {
            'display_id': identifier, 'task_id': task['task_id'],
            'evidence_at_freeze': task['reference_evidence'],
            'difficulty': task['difficulty'], 'benchmark': task['benchmark'],
        }
        if task['reference_evidence'] == 'A':
            if task.get('reference_index'):
                origin = batch.read(batch.ROOT / task['reference_index'])
                relevant = {key: origin[key] for key in ('kind', 'adapted', 'controls', 'status', 'solution')}
                yield dict(common, **relevant, origin=task['reference_index'])
            else:
                yield dict(common, status='validated', kind=task['reference_kind'],
                           controls=task['controls'],
                           origin=f"{task['task_path']}/provenance.json",
                           solution=f"{task['task_path']}/solution", original_batch=True)
        elif identifier in supplements:
            record = supplements[identifier]
            relevant = {key: record[key] for key in
                        ('kind', 'adapted', 'controls', 'status', 'errors', 'first_clean_replay',
                         'previous_searches', 'prior_revision_receipt', 'source_attempts',
                         'solution', 'reason_zh', 'packaging_adaptation') if key in record}
            if 'packaging_adaptation' not in relevant:
                relevant['packaging_adaptation'] = ('packaging-adaptation' in record.get('adaptation_path', '')
                                                   or record.get('kind') == 'official_publisher_installation')
            if isinstance(record.get('origin'), dict) and record['origin'].get('version'):
                relevant['upstream_version'] = record['origin']['version']
            origin = batch.REFERENCE_DIR / identifier / 'origin.json'
            yield dict(common, **relevant, origin=str(origin.relative_to(batch.ROOT)))
        else:
            reason = ('The bundled solution is empty or unavailable; an upstream or self-authored '
                      'reference still needs independent replay.')
            if task['benchmark'] == 'NL2RepoBench':
                reason = 'The input package has no validated reference; publisher and matching releases still need review.'
            yield dict(common, status='not_attempted_in_supplement', reason=reason)


def pending_order(task, records):
    status = records[task['display_id']]['status']
    return (
        task['task_form'] == 'from_scratch' and task['benchmark'] != 'SciCode',
        task['category_ids'][0] not in batch.GAPS,
        task['difficulty'] != 'hard',
        status != 'not_attempted_in_supplement',
        int(task['display_id'][1:]),
    )


def main():
    index_path = batch.CONFIG / 'combined-index.json'
    index = batch.read(index_path)
    verified = batch.read(batch.CONFIG / 'verified-final.json')
    if index['task_count'] != 100 or not verified['deep_review_verified']:
        raise ValueError('The 100 frozen tasks and the fixed sample audit are required')
    supplements_path = batch.REFERENCE_DIR / 'supplemental-index.json'
    supplements = batch.read(supplements_path) if supplements_path.exists() else {}
    receipt = batch.ROOT / 'runs/batch100-references/T56-independent-receipt.json'
    if receipt.is_file() and supplements.get('T56', {}).get('status') != 'validated':
        supplements['T56'] = batch.read(receipt)
    for identifier in ('T54', 'T67'):
        repair = batch.ROOT / f'runs/batch100-references/{identifier}-environment-recovery.json'
        if identifier not in supplements and repair.is_file() and (record := batch.read(repair).get('new_reference')):
            supplements[identifier] = record
    cohort = index['tasks']
    rows = {row['display_id']: row for row in cohort}
    supplements = {key: value for key, value in supplements.items()
                   if value['task_id'] == rows[key]['task_id']}
    linked = {}
    for identifier, record in supplements.items():
        if record['status'] != 'validated':
            continue
        if rows[identifier]['reference_evidence'] != 'B':
            raise ValueError('Supplemental reference would duplicate an intake reference')
        verify_reference_replay(rows[identifier], record)
        origin = batch.REFERENCE_DIR / identifier / 'origin.json'
        if batch.read(origin) != record:
            raise ValueError('Supplemental index and origin differ for ' + identifier)
        linked[identifier] = {
            'kind': record['kind'], 'adapted': record['adapted'],
            'origin': str(origin.relative_to(batch.ROOT)), 'status': 'validated',
        }
    entries = {item['display_id']: item for item in reference_rows(cohort, supplements)}
    counts = dict(Counter(row['status'] for row in entries.values()))
    ordered = sorted((row for row in cohort if entries[row['display_id']]['status'] != 'validated'),
                     key=lambda task: pending_order(task, entries))
    pending = [row['display_id'] for row in ordered]
    stats = {
        'frozen_tasks': len(cohort), 'validated_at_intake': sum(t['reference_evidence'] == 'A' for t in cohort),
        'supplemental_validated': len(linked), 'validated_total': counts.get('validated', 0),
        'supplemental_kinds': dict(Counter(item['kind'] for item in linked.values())),
        'supplemental_adapted': sum(item['adapted'] for item in linked.values()),
        'remaining_without_validated_reference': len(pending), 'states': counts,
        'historical_deepseek_flash_b50_tasks': sum('historical_model_result' in row for row in cohort),
        'new_deepseek_flash_b50_tasks': 0, 'additional_model_calls': 0,
    }
    if baseline := index.get('supplement_baseline'):
        missing = set(baseline['missing'])
        reviewed = {identifier for identifier in missing
                    if entries[identifier]['status'] != 'not_attempted_in_supplement'}
        stats.update({
            'validated_before_this_supplement': len(cohort) - len(missing),
            'validated_this_supplement': len(missing - set(pending)),
            'missing_cases_reviewed_this_supplement': len(reviewed),
        })
    index.update(supplemental_references=linked, evidence_totals=stats)
    batch.write(supplements_path, supplements)
    batch.write(index_path, index)
    batch.write(batch.CONFIG / 'reference-review.json', {
        'statistics': stats, 'tasks': list(entries.values()), 'remaining_order': pending,
    })
    print(stats)


if __name__ == '__main__':
    main()
