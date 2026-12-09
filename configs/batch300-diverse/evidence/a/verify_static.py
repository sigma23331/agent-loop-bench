"""Verify staged package identity, metadata, configuration, and syntax only."""
import ast
from collections import Counter
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import re
import subprocess

from harbor.models.task.task import Task
from harbor.models.task.verifier_mode import resolve_verifier_environment_definition

HERE = Path(__file__).resolve().parent


def sha(path):
    with path.open('rb') as item:
        return hashlib.file_digest(item, 'sha256').hexdigest()


def main():
    assert version('harbor') == '0.26.0'
    rows = []
    for name in ['nl2-index.json', 'scicode-index.json', 'marathon-index.json']:
        rows.extend(json.loads((HERE / name).read_text()))
    assert set(row['task_id'] for row in rows) == {path.name for path in (HERE / 'tasks').iterdir()}
    assert len(rows) == len({row['task_id'] for row in rows})
    assert len(rows) == len({row['instruction_sha256'] for row in rows})
    verified = []
    scripts = set()
    for row in rows:
        directory = HERE / 'tasks' / row['task_id']
        model = Task(directory)
        assert model.config.verifier.environment_mode == 'separate'
        assert model.instruction.strip()
        definition = resolve_verifier_environment_definition(model.config, model.paths)
        expected_dir = 'tests' if row['benchmark'] == 'NL2RepoBench' else 'environment'
        assert definition.directory.resolve() == (directory / expected_dir).resolve()
        assert row['task_path'] == 'tasks/batch300-diverse/' + row['task_id']
        assert len(row['category_ids']) == len(row['category_labels']) == 3
        assert json.loads((directory / 'provenance.json').read_text()) == row
        assert sha(directory / 'instruction.md') == row['instruction_sha256']
        assert json.loads((directory / 'preflight-case.json').read_text())['execution'] == 'not_run'
        assert (directory / 'tests/test.sh').stat().st_mode & 0o111
        hashes = {}
        for path in sorted(directory.rglob('*')):
            assert not path.is_symlink()
            if not path.is_file():
                continue
            digest = sha(path)
            hashes[path.relative_to(directory).as_posix()] = digest
            if digest not in scripts and path.suffix == '.py':
                ast.parse(path.read_text(), filename=str(path))
            if digest not in scripts and path.suffix == '.sh':
                subprocess.run(['bash', '-n', str(path)], check=True)
            if path.name == 'Dockerfile':
                for line in path.read_text().splitlines():
                    if line.startswith('FROM '):
                        assert re.search(r'@sha256:[a-f0-9]{64}\b', line), line
            scripts.add(digest)
        verified.append({'task_id': row['task_id'], 'file_sha256': hashes})
    report = {'source_counts': dict(Counter(row['benchmark'] for row in rows)), 'task_count': len(rows),
              'files': sum(len(row['file_sha256']) for row in verified), 'Harbor': version('harbor'),
              'difficulty': dict(Counter(row['difficulty'] for row in rows)), 'model_calls': 0,
              'images_built': 0, 'image_layers_fetched': 0, 'tasks_executed': 0, 'verified': verified}
    (HERE / 'static-verification.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    (HERE / 'index.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2) + '\n')
    print({key: value for key, value in report.items() if key != 'verified'})


if __name__ == '__main__':
    main()
