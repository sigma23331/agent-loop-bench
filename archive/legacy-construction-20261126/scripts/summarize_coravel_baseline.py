#!/usr/bin/env python3
"""Summarize native TRX repetitions and union Coverlet executable source lines."""
import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path
import xml.etree.ElementTree as ET


def summarize(root):
    inventory = json.loads((root / 'source-inventory.json').read_text())
    core_paths = {item['path'] for item in inventory['queue_core']}
    rows = []
    ids_by_project = defaultdict(list)
    for path in sorted((root / 'baseline').glob('*.trx*')):
        data = gzip.decompress(path.read_bytes()) if path.suffix == '.gz' else path.read_bytes()
        tree = ET.fromstring(data)
        counters = tree.find('.//{*}Counters').attrib
        results = tree.findall('.//{*}UnitTestResult')
        ids = sorted((row.attrib['testId'], row.attrib['testName'], row.attrib['outcome']) for row in results)
        project = path.name.split('-', 1)[1].split('.trx')[0]
        ids_by_project[project].append(ids)
        rows.append({'file': path.name, 'counts': counters, 'result_count': len(ids)})
    lines = defaultdict(dict)
    for path in sorted((root / 'coverage').glob('*-coverage.json*')):
        data = gzip.decompress(path.read_bytes()) if path.suffix == '.gz' else path.read_bytes()
        for docs in json.loads(data).values():
            for source, classes in docs.items():
                source = source.removeprefix('/src/')
                for methods in classes.values():
                    for method in methods.values():
                        for number, hits in method['Lines'].items():
                            lines[source][number] = max(lines[source].get(number, 0), hits)
    def scope(paths):
        details = []
        for source in sorted(paths):
            values = lines.get(source, {})
            details.append({'path': source, 'covered': sum(hits > 0 for hits in values.values()),
                            'executable_lines': len(values)})
        covered = sum(row['covered'] for row in details)
        total = sum(row['executable_lines'] for row in details)
        return {'covered': covered, 'executable_lines': total,
                'percent': covered / total * 100 if total else None, 'files': details}
    summary = {'native_repetitions': rows,
               'same_test_ids_names_and_outcomes_each_repeat': {
                   key: all(ids == lists[0] for ids in lists) for key, lists in ids_by_project.items()},
               'coverage_tool': 'Coverlet console 6.0.4; union source path + sequence-point line across all three projects',
               'coverage_repetitions': 1,
               'queue_core': scope(core_paths), 'whole_coravel_library': scope(lines),
               'queue_core_plus_event_dispatcher_sensitivity': scope(core_paths | {'Src/Coravel/Events/Dispatcher.cs'}),
               'coverage_limit': 'Executable source sequence-point lines only; interfaces have no executable lines. Not statement coverage or exhaustive concurrency evidence.'}
    (root / 'baseline-summary.json').write_text(json.dumps(summary, indent=2))
    (root / 'coverage' / 'merged-lines.json').write_text(json.dumps(dict(lines), indent=2))
    return summary

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('runs/coravel-pilot'))
    args = parser.parse_args()
    result = summarize(args.root)
    print(json.dumps({key: result[key] for key in ('same_test_ids_names_and_outcomes_each_repeat', 'queue_core', 'whole_coravel_library')}, indent=2))
