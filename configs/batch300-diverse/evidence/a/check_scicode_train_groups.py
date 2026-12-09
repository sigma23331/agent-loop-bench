"""Verify numerical group paths and expected case counts without running benchmarks."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import h5py

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('scicode_range_reader', HERE / 'scicode-copy-ranges.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
MODULE.BLOCK = 128 * 1024
MODULE.BUDGET = 24 * 1024 * 1024


def main():
    scratch = Path(sys.argv[1])
    requested = {line.split('\t')[1] for line in (HERE / 'train-a-reviews.tsv').read_text().splitlines()
                 if line.startswith('SciCode\t')}
    rows = {}
    for split in ('dev', 'test'):
        file = scratch / f'scicode-{split}.jsonl'
        for line in file.read_bytes().splitlines(keepends=True):
            row = json.loads(line)
            ident = str(row['problem_id'])
            if ident in requested:
                assert ident not in rows
                rows[ident] = (split, hashlib.sha256(line).hexdigest(), row)
    assert set(rows) == requested
    groups = {}
    with MODULE.RangeFile() as ranges:
        with h5py.File(ranges, 'r') as file:
            for identifier, (split, raw_hash, row) in rows.items():
                pairs = {}
                for step in row['sub_steps']:
                    label = step['step_number']
                    fixture = file.get(label)
                    size = len(fixture) if isinstance(fixture, h5py.Group) else None
                    pairs[label] = {'declared_cases': len(step['test_cases']), 'source_group_members': size}
                matched = all(item['declared_cases'] == item['source_group_members'] for item in pairs.values())
                groups[identifier] = dict(source_split=split, original_row_sha256=raw_hash,
                                          groups=pairs, matched=matched)
                print(identifier, 'matched' if matched else 'not matched', flush=True)
        evidence = dict(numeric_source=MODULE.URL, original_content_length=MODULE.TOTAL,
                        received_bytes=ranges.total_received, byte_ranges=list(ranges.evidence.values()),
                        exact_group_matches=groups, execution='not_run')
    (HERE / 'train-scicode-groups.json').write_text(json.dumps(evidence, indent=2) + '\n')


if __name__ == '__main__':
    main()
