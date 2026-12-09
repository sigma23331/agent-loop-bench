"""Build source-locked SciCode CPU tasks from verified per-problem HDF5 extracts."""
import ast
import hashlib
import json
from pathlib import Path
import shutil

from taxonomy_attach import attach

HERE = Path(__file__).resolve().parent
INPUTS = Path('/private/tmp/diversity-a')
BENCH = Path('/Users/sigma2331/Desktop/\u4ee3\u7801/agent-loop-bench')
CODE_REV = 'e3158ea011d4235245a547460d3688d7ccbf9900'
DATA_REV = '4510f6a6aa27c43fad7b43da2c59602a86e88480'
BASE = 'https://huggingface.co/datasets/SciCode1/SciCode'


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def vendored_parser(path):
    source = path.read_text()
    functions = [ast.get_source_segment(source, node) for node in ast.parse(source).body
                 if isinstance(node, ast.FunctionDef) and node.name.startswith('process_hdf5_')]
    assert len(functions) == 5
    return ('import h5py\nimport scipy.sparse\nH5PY_FILE = "/tests/test_data.h5"\n\n'
            + '\n\n'.join(functions) + '\n')


def convert_verifier():
    code = (BENCH / 'src/batch100_scicode_verifier.py').read_text()
    code = code.replace('import json\n', 'import json\nimport os\n')
    code = code.replace('stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,',
                        'stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,\n'
                        '        user=1000, group=1000, extra_groups=[],')
    code = code.replace('    with TemporaryDirectory(prefix=\'batch100-scicode-\') as path:\n',
                        '    with TemporaryDirectory(prefix=\'scicode-static-\') as path:\n'
                        '        os.chown(path, 1000, 1000)\n')
    code = code.replace('    submission = Path(\'/app/solution.py\')',
                        '    (LOGS / "reward.txt").write_text("0\\n")\n'
                        '    submission = Path(\'/app/solution.py\')')
    return code


def metadata(path, tests, ident, pinned):
    (path / 'task.toml').write_text(f'''schema_version = "1.4"
source = "SciCode/{ident}"
artifacts = [{{source = "/app", exclude = ["__pycache__", "*.pyc", ".git", ".pytest_cache"]}}]

[metadata]
benchmark = "SciCode"
instance_id = "{ident}"

[agent]
timeout_sec = 5400
user = "1000:1000"

[verifier]
timeout_sec = 2400
environment_mode = "separate"
user = "root"

[environment]
build_timeout_sec = 900
cpus = 2
memory_mb = 8192
workdir = "/app"
allow_internet = false
''')
    (path / 'environment/Dockerfile').write_text(f'''FROM {pinned}
USER root
RUN python -m pip install --no-cache-dir --retries 3 --timeout 35 numpy==1.26.4 scipy==1.13.1 h5py==3.12.1 sympy==1.13.3
RUN mkdir -p /app /tmp/scicode-home && chown 1000:1000 /app /tmp/scicode-home
ENV HOME=/tmp/scicode-home PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
USER 1000:1000
''')
    (path / 'environment/docker-compose.yaml').write_text('''services:
  main:
    command: [sleep, infinity]
    network_mode: none
    user: '1000:1000'
    cap_drop: [ALL]
    cap_add: [CHOWN, SETUID, SETGID, DAC_OVERRIDE]
    security_opt: ['no-new-privileges:true']
    pids_limit: 512
    image: hb__diversity-scicode:local
    build:
      pull: false
''')
    (tests / 'test.sh').write_text('#!/bin/bash\nset -euo pipefail\nexec python /tests/verify.py\n')
    (tests / 'test.sh').chmod(0o755)
    (tests / 'verify.py').write_text(convert_verifier())


def main():
    parser = INPUTS / 'scicode-parse.py'
    rows = {}
    offsets = 0
    for number, raw in enumerate((INPUTS / 'scicode-test.jsonl').read_bytes().splitlines(keepends=True), 1):
        obj = json.loads(raw)
        rows[str(obj['problem_id'])] = (number, offsets, raw, obj)
        offsets += len(raw)
    original = json.loads((BENCH / 'configs/batch100/combined-index.json').read_text())['tasks']
    used = {str(row['instance_id']) for row in original if row['benchmark'] == 'SciCode'}
    pinned = json.loads((HERE / 'runtime-manifests.json').read_text())['python:3.12-slim']['image']
    fixtures = INPUTS / 'scicode-subsets'
    range_evidence = fixtures / 'ranges.json'
    assert range_evidence.is_file(), 'Range extraction has not completed'
    shutil.copyfile(range_evidence, HERE / 'scicode-range-provenance.json')
    selected = []
    for line in (HERE / 'scicode-reviews.tsv').read_text().splitlines():
        ident, category, difficulty, goal, basis = line.split('\t')
        assert ident not in used
        number, offset, raw, row = rows[ident]
        name = row['problem_name']
        task_id = f'scicode-{ident}'
        path = HERE / 'tasks' / task_id
        tests = path / 'tests'
        (path / 'environment').mkdir(parents=True, exist_ok=True)
        tests.mkdir(exist_ok=True)
        data = fixtures / f'{ident}.h5'
        shutil.copyfile(data, tests / 'test_data.h5')
        required_imports = row['required_dependencies']
        instructions = [f'# {name}', row['problem_description_main'], row['problem_io'], row['problem_background_main'],
                        'Write the complete submission to `/app/solution.py`. Implement the numbered functions with their original headers.',
                        '## Required imports', '```python\n' + required_imports + '\n```']
        config = dict(dependencies=required_imports, steps=[])
        for step in row['sub_steps']:
            label = step['step_number']
            header = step['function_header']
            function = ast.parse(header).body[0].name
            instructions.extend([f'## {label}', step['step_description_prompt'], step['step_background'],
                                '```python\n' + header + '\n' + step.get('return_line', '') + '\n```'])
            config['steps'].append(dict(number=label, function=function, tests=step['test_cases']))
        (path / 'instruction.md').write_text('\n\n'.join(item for item in instructions if item.strip()) + '\n')
        dump(tests / 'official-cases.json', config)
        (tests / 'scicode_inputs.py').write_text(vendored_parser(parser))
        metadata(path, tests, ident, pinned)
        item = attach({'task_id': task_id, 'task_path': 'tasks/batch300-diverse/' + task_id,
            'benchmark': 'SciCode', 'instance_id': ident, 'original_instance_id': ident,
            'repository': 'scicode-bench/SciCode', 'repository_family': 'scicode:' + ident,
            'task_form': 'from_scratch', 'difficulty': difficulty, 'difficulty_confidence': 'medium',
            'difficulty_basis': basis, 'goal': goal, 'base_image': pinned, 'reference_available': False,
            'reference_kind': 'unavailable', 'preflight_status': 'static_checked_runtime_pending', 'model_calls': 0,
            'fixed_source_line': number, 'source_byte_offset': offset, 'source_byte_length': len(raw),
            'original_row_sha256': hashlib.sha256(raw).hexdigest(), 'original_parser_sha256': sha(parser),
            'test_subset_sha256': sha(tests / 'test_data.h5'), 'test_files_count': len(config['steps']),
            'instruction_sha256': sha(path / 'instruction.md'), 'dataset_commit': DATA_REV, 'source_revision': CODE_REV,
            'selection_status': 'static_candidate', 'verification_status': 'static_only',
            'source_links': {'dataset': f'{BASE}/blob/{DATA_REV}/problems_test.jsonl', 'numeric': 'https://drive.google.com/file/d/17G_k65N_6yFFZ2O-jQH00Lh6iaw3z-AW/view',
                             'runner': f'https://github.com/scicode-bench/SciCode/tree/{CODE_REV}'},
            'scientific_family': name, 'test_evidence': 'original cases with unchanged HDF5 groups copied from public Drive byte ranges; full original SHA unavailable from ranges'}, category)
        dump(path / 'provenance.json', item)
        dump(path / 'preflight-case.json', {'task_id': task_id, 'verifier_entrypoint': '/tests/test.sh',
                                          'environment_mode': 'separate', 'execution': 'not_run',
                                          'runtime_evidence': None, 'expected_numerical_groups': list(step['number'] for step in config['steps'])})
        selected.append(item)
    dump(HERE / 'scicode-index.json', selected)
    print('Packaged SciCode original tasks:', len(selected))


if __name__ == '__main__':
    main()
