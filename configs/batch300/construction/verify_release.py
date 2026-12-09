"""Read-only structural verification. Run with the Harbor 0.26.0 Python interpreter."""
import argparse
import ast
import hashlib
import json
import re
import subprocess
from collections import Counter
from importlib.metadata import version
from pathlib import Path

from harbor.models.task.task import Task
from harbor.models.task.verifier_mode import resolve_verifier_environment_definition


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text())


def old_tree(root, rows):
    tree = hashlib.sha256()
    count = 0
    for record in rows:
        for path in sorted((root / record['task_path']).rglob('*')):
            if path.is_file():
                tree.update(str(path.relative_to(root)).encode() + b'\0' + bytes.fromhex(digest(path)))
                count += 1
    return {'old_files': count, 'old_tree_sha256': tree.hexdigest()}


def verify(root, old_root):
    settings = root / 'configs/batch300'
    index = read_json(settings / 'combined-index.json')
    rows = index['tasks']
    baseline = read_json(settings / 'baseline.json')
    old_path = old_root / 'configs/batch100/combined-index.json'
    old = read_json(old_path)['tasks']
    assert rows[:100] == old and digest(old_path) == baseline['combined_index_sha256']
    for key, value in old_tree(old_root, old).items():
        assert baseline[key] == value, key
    old_dirs = {r['task_id']: old_root/r['task_path'] for r in old}
    historical_inputs = 0
    for batch in ('batch50','batch100'):
        for item in read_json(old_root/f'configs/{batch}/final-manifest.json')['tasks']:
            for name, snapshot in item['task_inputs'].items():
                assert digest(old_dirs[item['task_id']]/name) == snapshot
                historical_inputs += 1
    assert index['task_count'] == len(rows)
    assert len(set(x['task_id'] for x in rows)) == len(rows)
    assert len(set(x['task_path'] for x in rows)) == len(rows)
    assert version('harbor') == '0.26.0'
    frozen = read_json(settings / 'final-manifest.json')['tasks']
    assert len(frozen) == len(rows) - 100
    anchors = read_json(settings / 'anchor-pairs.json')
    assert len(anchors) == len(frozen) and all(r['anchor_id'] and r['anchor_location'] for r in anchors)
    assert [r['display_id'] for r in anchors] == [r['display_id'] for r in rows[100:]]
    assert len({(r['benchmark'],r['instance_id']) for r in rows}) == len(rows)
    hashes = set()
    checked_code = set()
    for number, (row, entry) in enumerate(zip(rows[100:], frozen), 101):
        assert row['display_id'] == entry['display_id'] == f'T{number}'
        assert row['task_id'] == entry['task_id']
        d = root / row['task_path']
        task = Task(d)
        assert task.instruction.strip()
        assert task.config.verifier.environment_mode == 'separate'
        verifier = resolve_verifier_environment_definition(task.config, task.paths)
        required_dir = d / ('tests' if row['benchmark']=='SWE-smith' else 'environment')
        assert verifier and verifier.directory.resolve() == required_dir.resolve()
        for dockerfile in d.rglob('Dockerfile*'):
            stages = set()
            for line in dockerfile.read_text().splitlines():
                parts = line.strip().split()
                if not parts or parts[0].upper() != 'FROM':
                    continue
                image = next(part for part in parts[1:] if not part.startswith('--'))
                assert image in stages or re.fullmatch(r'.+@sha256:[0-9a-f]{64}',image), (dockerfile,image)
                if len(parts)>3 and parts[-2].upper()=='AS':
                    stages.add(parts[-1])
        assert not any(p.is_symlink() for p in d.rglob('*')), d
        expected = {str(p.relative_to(d)): digest(p) for p in d.rglob('*') if p.is_file()}
        assert expected == entry['task_inputs'], row['display_id']
        for name in ('task.toml', 'instruction.md', 'preflight-case.json', 'provenance.json', 'tests/test.sh'):
            assert name in expected, (row['display_id'], name)
        fingerprint = expected['instruction.md']
        assert fingerprint not in hashes and fingerprint == row['instruction_sha256']
        hashes.add(fingerprint)
        for path, fingerprint in expected.items():
            if fingerprint in checked_code:
                continue
            f = d / path
            if f.suffix == '.sh':
                subprocess.run(['/bin/bash', '-n', str(f)], check=True)
            elif f.suffix == '.py':
                ast.parse(f.read_text(), filename=str(f))
            elif f.suffix == '.json':
                read_json(f)
            checked_code.add(fingerprint)
    return dict(total=len(rows), added=len(frozen), harbor=version('harbor'),
                unchanged_old_files=baseline['old_files'], original_manifest_hashes=historical_inputs, static_task_parse=len(frozen),
                sources=dict(Counter(x['benchmark'] for x in rows[100:])),
                new_model_trials=0, new_runtime_controls=0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path, help='Directory containing configs/batch300 and tasks/batch300')
    parser.add_argument('--old-root', type=Path, help='Original project, when validating an uninstalled staging tree')
    args = parser.parse_args()
    print(json.dumps(verify(args.root, args.old_root or args.root), ensure_ascii=False, indent=2))
