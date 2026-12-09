"""Import selected public P1 coding tasks using their unchanged test bodies."""
import ast
import hashlib
import json
from pathlib import Path
import shutil
import tomllib

import yaml

MARATHON_COMMIT = '9a7083e30059b04b73108708834a8cee4b21b15a'
SCICODE_COMMIT = 'e3158ea011d4235245a547460d3688d7ccbf9900'
SCICODE_DATA_COMMIT = '4510f6a6aa27c43fad7b43da2c59602a86e88480'
SCICODE_NUMERIC_SHA = '48b0272a88b17dbd29777c217e1b4fb2b019b92e11cc2add847409db9541b890'
SCICODE_NUMERIC_SIZE = 1049345865
P1_LINKS = {
    'SWE-Marathon': {
        'paper': 'https://www.swe-marathon.org/swe-marathon-paper.pdf',
        'code': f'https://github.com/abundant-ai/swe-marathon/tree/{MARATHON_COMMIT}',
        'dataset': f'https://github.com/abundant-ai/swe-marathon/tree/{MARATHON_COMMIT}/tasks',
    },
    'SciCode': {
        'paper': 'https://arxiv.org/abs/2407.13168',
        'code': f'https://github.com/scicode-bench/SciCode/tree/{SCICODE_COMMIT}',
        'dataset': f'https://huggingface.co/datasets/SciCode1/SciCode/tree/{SCICODE_DATA_COMMIT}',
    },
    'SWE-Lancer Diamond IC': {
        'paper': 'https://arxiv.org/abs/2502.12115',
        'code': 'https://github.com/openai/preparedness/tree/b78dab1da774a6456b1ed9c48c9ff194ee3ff36d/project/swelancer',
        'dataset': 'https://github.com/openai/preparedness/tree/b78dab1da774a6456b1ed9c48c9ff194ee3ff36d/project/swelancer/issues',
    },
}


def register(driver):
    driver.PREPARERS.update(
        marathon=lambda instance: prepare_marathon(driver, instance),
        scicode=lambda instance: prepare_scicode(driver, instance),
    )


def prepare_marathon(driver, name):
    source = driver.WORK / 'upstream/marathon/tasks' / name
    origin = tomllib.loads((source / 'task.toml').read_text())
    if origin['environment'].get('gpus'):
        raise ValueError(f'Original verifier requires GPU: {origin["environment"].get("gpu_types")}')
    if name not in {'zstd-decoder', 'vliw-kernel-optimization'}:
        raise ValueError('Additional Marathon task requires a reviewed environment mapping')
    task = driver.TASKS / ('marathon-' + name)
    dockerfile = (source / 'environment/Dockerfile').read_text()
    base = next(line.split()[1] for line in dockerfile.splitlines() if line.startswith('FROM '))
    b = driver.native
    adaptations = ['Native Harbor separate root verifier consumes an isolated copy of /app.']
    if name == 'vliw-kernel-optimization':
        base = driver.build_dependencies('marathon-vliw', ['pytest==8.4.1', 'pytest-json-ctrf==0.3.5'],
                                         system_packages=('gpg', 'gpg-agent', 'procps'))
        dockerfile = dockerfile.replace('FROM python:3.12-slim', f'FROM {base}', 1)
        dockerfile = dockerfile.replace(
            'RUN apt-get update && apt-get install -y --no-install-recommends \\\n'
            '    gpg gpg-agent procps \\\n'
            '    && rm -rf /var/lib/apt/lists/*\n', '', 1)
        adaptations.append('Install the original apt tools and pytest-plugin versions at image build time.')
    if base not in b.image_ids():
        b.docker('pull', '--platform', 'linux/arm64', base, timeout=420)
    case = b.make_common(task, task.name, '/app', base,
                         kind='marathon', reference=True,
                         timeout=int(origin['verifier']['timeout_sec']))
    case['shell_only'] = name == 'zstd-decoder'
    case['python'] = None if case['shell_only'] else driver.PY3
    version_lock = json.loads(b.docker('image', 'inspect', base).stdout)[0]
    b.write(task / 'original-task-config.json', origin)
    shutil.copy2(source / 'instruction.md', task / 'instruction.md')
    for directory in ('environment', 'tests', 'solution'):
        shutil.copytree(source / directory, task / directory, dirs_exist_ok=True)
    # Stage the pinned base through a public digest and preserve the original verifier.
    digest = next((item for item in version_lock['RepoDigests'] if item.startswith('ubuntu@')), base)
    dockerfile = dockerfile.replace(f'FROM {base}', f'FROM {digest}', 1)
    if case['shell_only']:
        dockerfile = dockerfile.replace(
            'RUN apt-get clean && apt-get update',
            'COPY --from=python:3.12-slim /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt\n'
            "RUN sed -i 's|http://ports.ubuntu.com|https://ports.ubuntu.com|g' "
            "/etc/apt/sources.list.d/ubuntu.sources && "
            "apt-get clean && apt-get -o Acquire::Retries=3 -o Acquire::https::Timeout=40 update",
            1,
        )
        adaptations.append('Use HTTPS for the same signed Ubuntu package archive with the existing Debian CA bundle and bounded retries.')
    else:
        test = task / 'tests/test.sh'
        original = test.read_text()
        start = original.index('apt-get update -qq')
        end = original.index('pytest --ctrf ', start)
        test.write_text(original[:start] + 'cd /app\npython -m ' + original[end:])
        (task / 'tests/original-test.sh').write_text(original)
        adaptations.append('Replace in-verifier dependency download with preinstalled tooling. Original pytest invocation and assertions preserved.')
    (task / 'environment/Dockerfile').write_text(
        dockerfile + '\nRUN mkdir -p /tmp/home && chown -R 1000:1000 /app /tmp/home\n'
        'ENV HOME="/tmp/home"\nUSER 1000:1000\n'
    )
    compose_file = task / 'environment/docker-compose.yaml'
    compose = yaml.safe_load(compose_file.read_text())
    if case['shell_only']:
        compose['services']['main']['build'].pop('network')
    compose_file.write_text(yaml.safe_dump(compose, sort_keys=False))
    return b.finish_task(task, case, {
        'benchmark': 'SWE-Marathon', 'instance_id': name, 'repository': 'abundant-ai/swe-marathon',
        'source_commit': MARATHON_COMMIT, 'reference_kind': 'official_task_solution',
        'original_prompt_sha256': b.sha(source / 'instruction.md'),
        'original_tests_sha256': b.files(source / 'tests'),
        'original_solution_sha256': b.files(source / 'solution'),
        'original_environment_sha256': b.files(source / 'environment'),
        'base_image_platform_digest': digest,
        'adaptations': adaptations + [
            'Append a UID 1000 work area and keep construction separate from both offline trial phases.',
        ],
    })


def vendored_hdf5_parser(source):
    raw = source.read_text()
    functions = [ast.get_source_segment(raw, node) for node in ast.parse(raw).body
                 if isinstance(node, ast.FunctionDef) and node.name.startswith('process_hdf5_')]
    if len(functions) != 5:
        raise ValueError('Unexpected SciCode numeric parser')
    return ('import h5py\nimport scipy.sparse\nH5PY_FILE = "/tests/test_data.h5"\n\n'
            + '\n\n'.join(functions) + '\n')


def scicode_numeric_lock(driver, path):
    if not path.is_file() or path.stat().st_size != SCICODE_NUMERIC_SIZE:
        raise ValueError('Pinned SciCode numeric asset is still missing or incomplete')
    with path.open('rb') as stream:
        signature = hashlib.file_digest(stream, 'sha256').hexdigest()
    if signature != SCICODE_NUMERIC_SHA:
        raise ValueError('SciCode numeric asset checksum mismatch')


def prepare_scicode(driver, name):
    import h5py

    upstream = driver.WORK / 'upstream'
    source_rows = upstream / 'scicode-test.jsonl'
    numeric = upstream / 'scicode-test-data.h5'
    parser = upstream / 'scicode-parse.py'
    rows = [line for line in source_rows.read_text().splitlines() if line]
    original = next(line for line in rows if str(json.loads(line)['problem_id']) == name)
    row = json.loads(original)
    scicode_numeric_lock(driver, numeric)
    task = driver.TASKS / ('scicode-' + name)
    b = driver.native
    base = driver.build_dependencies('scicode-cpu', [
        'numpy==1.26.4', 'scipy==1.13.1', 'h5py==3.12.1', 'sympy==1.13.3',
    ])
    case = b.make_common(task, task.name, '/app', base, python=driver.PY3,
                         kind='scicode', reference=name == '74', timeout=420)
    instructions = [f'# {row["problem_name"]}', row['problem_description_main'], row['problem_io'],
                    row['problem_background_main'],
                    'Write your complete submission to `/app/solution.py`. '
                    'Implement the numbered functions with their original headers.']
    instructions += ['## Required imports', '```python\n' + row['required_dependencies'] + '\n```']
    specification = {'dependencies': row['required_dependencies'], 'steps': []}
    subset = task / 'tests/test_data.h5'
    with h5py.File(numeric) as source, h5py.File(subset, 'w') as dest:
        for step in row['sub_steps']:
            label = step['step_number']
            if label not in source or len(source[label]) != len(step['test_cases']):
                raise ValueError(f'SciCode missing or mismatched targets for step {label}')
            source.copy(label, dest)
            instructions.extend((f'## {label}', step['step_description_prompt'], step['step_background'],
                                 '```python\n' + step['function_header'] + '\n' +
                                 step.get('return_line', '') + '\n```'))
            function = ast.parse(step['function_header']).body[0].name
            specification['steps'].append({
                'number': label, 'function': function, 'tests': step['test_cases'],
            })
    (task / 'instruction.md').write_text('\n\n'.join(value for value in instructions if value.strip()) + '\n')
    b.write(task / 'tests/official-cases.json', specification)
    (task / 'tests/scicode_inputs.py').write_text(vendored_hdf5_parser(parser))
    shutil.copy2(driver.ROOT / 'src/batch100_scicode_verifier.py', task / 'tests/verify.py')
    (task / 'tests/test.sh').write_text('#!/bin/bash\nset -euo pipefail\nexec python /tests/verify.py\n')
    (task / 'environment/Dockerfile').write_text(
        f'FROM {base}\nUSER root\nRUN mkdir -p /app /tmp/home && chown 1000:1000 /app /tmp/home\n'
        'ENV HOME="/tmp/home" PYTHONDONTWRITEBYTECODE=1\nWORKDIR /app\nUSER 1000:1000\n'
    )
    if case['reference_available']:
        (task / 'solution/solve.sh').write_text('#!/bin/bash\nset -euo pipefail\ncp /solution/reference.py /app/solution.py\n')
        (task / 'solution/reference.py').write_text(
            'import numpy as np\n\n'
            'def householder(A):\n'
            '    """Return the Householder R factor in the input matrix shape."""\n'
            '    matrix = np.asarray(A)\n'
            '    r_factor = np.linalg.qr(matrix, mode="r")\n'
            '    result = np.zeros(matrix.shape, dtype=r_factor.dtype)\n'
            '    result[:r_factor.shape[0]] = r_factor\n'
            '    # The supplied reflector also acts on the last length-one column.\n'
            '    if matrix.shape[0] == matrix.shape[1] and matrix.size:\n'
            '        result[-1, -1] *= -1\n'
            '    return result\n'
        )
    else:
        (task / 'solution/solve.sh').write_text('#!/bin/bash\necho "Reference unavailable" >&2\nexit 1\n')
    return b.finish_task(task, case, {
        'benchmark': 'SciCode', 'instance_id': name, 'repository': 'scicode-bench/SciCode',
        'source_commit': SCICODE_COMMIT, 'dataset_commit': SCICODE_DATA_COMMIT,
        'original_row_sha256': hashlib.sha256(original.encode()).hexdigest(),
        'original_parser_sha256': b.sha(parser), 'original_fixture_sha256': SCICODE_NUMERIC_SHA,
        'test_subset_sha256': b.sha(subset), 'test_counts': {
            step['number']: len(step['tests']) for step in specification['steps']},
        'reference_kind': 'matched_upstream_adapter' if case['reference_available'] else 'unavailable',
        'reference_source': 'https://numpy.org/doc/1.26/reference/generated/numpy.linalg.qr.html'
                            if case['reference_available'] else None,
        'reference_adaptation': ('NumPy 1.26.4 LAPACK Householder QR. Pad R to original matrix size '
                                 'and apply the prompt’s last length-one reflector for square inputs.'
                                 if case['reference_available'] else None),
        'adaptations': [
            'Publish original with-background descriptions in step order and add a fixed submission path.',
            'Preserve all case statements and numeric targets verbatim; original HDF5 reader bundled with pinned fixtures.',
            'A problem passes iff every included upstream step passes all of its original test cases.',
        ],
    })
