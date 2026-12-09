#!/usr/bin/env python3
"""Build source-locked, offline-agent Harbor tasks from public SWE-smith rows.

Input consists of pinned Parquet shards, Git branch listings, and registry index
metadata. The program never operates Docker or runs an upstream test.
"""
import argparse
import collections
import hashlib
import itertools
import json
import re
import shlex
import stat
import tomllib
from pathlib import Path, PurePosixPath

DATASET = 'SWE-bench/SWE-smith'
REVISION = 'ea6d7173829c7ec8fa16c22055699ff2e9188091'
HARNESS = 'SWE-bench/SWE-smith@9b74ac08118a85c39c356802f7961893af73e07f'
UID = 18370
# Explicit Python profiles for ordinary, offline software maintenance.
PROFILES = {
    'cknd__stackprinter': ('开发工具与编程语言', 'T38', 'Python traceback rendering'),
    'instagram__monkeytype': ('开发工具与编程语言', 'T38', 'Python type inference and stub generation'),
    'hips__autograd': ('科学计算与数据分析', 'T68', 'automatic differentiation'),
    'pyparsing__pyparsing': ('开发工具与编程语言', 'T38', 'grammar parsing and token handling'),
    'jsvine__pdfplumber': ('文本、文档与编解码', 'T03', 'PDF content and table extraction'),
    'scrapy__scrapy': ('应用规则与网络接口', 'T05', 'crawler data and lifecycle handling'),
    'gruns__icecream': ('开发工具与编程语言', 'T38', 'debug output formatting'),
    'gruns__furl': ('应用规则与网络接口', 'T05', 'URL component and query manipulation'),
    'facebookresearch__fvcore': ('科学计算与数据分析', 'T68', 'numerical and machine-learning utility functions'),
    'cool-rr__pysnooper': ('开发工具与编程语言', 'T38', 'Python execution tracing'),
}
ANCHORS = {
    'cknd__stackprinter': 'agronholm__exceptiongroup.0b4f4937.func_pm_op_change__i3gfg862',
    'instagram__monkeytype': 'agronholm__typeguard.b6a7e438.func_pm_ctrl_invert_if__8cp6cg0l',
    'hips__autograd': 'life4__textdistance.c3aca916.func_pm_ctrl_shuffle__xxd63ulb',
    'pyparsing__pyparsing': 'tobymao__sqlglot.036601ba.func_pm_ctrl_shuffle__jz2nbize',
    'jsvine__pdfplumber': 'pdfminer__pdfminer.six.1a8bd2f7.func_pm_remove_loop__q0fmi7se',
    'scrapy__scrapy': 'benoitc__gunicorn.bacbf8aa.func_pm_remove_cond__5qrutbg4',
    'gruns__icecream': 'pyutils__line_profiler.a646bf0f.func_pm_op_swap__2qoauf50',
    'gruns__furl': 'python-hyper__h11.bed0dd4a.func_pm_remove_cond__dg2tmvcp',
    'facebookresearch__fvcore': 'life4__textdistance.c3aca916.func_pm_ctrl_shuffle__xxd63ulb',
    'cool-rr__pysnooper': 'pyutils__line_profiler.a646bf0f.func_pm_op_swap__2qoauf50',
}
# Exclude security, offensive, biological, or violent tasks even in normal repos.
EXCLUDED = re.compile(r'\b(cve-\d|rce|xss|ssrf|exploits?|vulnerabilit\w*|intrusion|credential\w*|password\w*|authenticat\w*|authoriz\w*|csrf|cryptograph\w*|injection|deserializ\w*|weapon\w*|pathogen\w*|malware|shellcode|traversal attack|payload execution)\b', re.I)
PATH_PATTERN = re.compile(r'[a-zA-Z0-9_./-]+')

COLLECT = '''#!/bin/bash
set -euo pipefail
cd /testbed
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
baseline="$(cat /opt/smith/baseline)"
/usr/bin/git add -A -- .
mkdir -p /logs/artifacts
/usr/bin/git -c core.quotePath=false diff --cached --binary --no-renames --no-ext-diff --no-textconv "$baseline" -- SOURCE_PATHS > /logs/artifacts/smith.patch
'''

TEST = '''#!/bin/bash
set -eo pipefail
mkdir -p /logs/verifier
chown root:root /logs/verifier
chmod 755 /logs/verifier
source /opt/miniconda3/bin/activate testbed
python /tests/score.py
'''

IMPORT_GUARD = '''"""Fail the image build if the official installation bypasses /testbed."""
import importlib.machinery
import importlib.util
from pathlib import Path
import sys

module = sys.argv[1]
expected = Path('/testbed').resolve()


def under_source(path):
    return path == expected or expected in path.parents


found = importlib.util.find_spec(module)
if not found or not found.origin or not under_source(Path(found.origin).resolve()):
    raise SystemExit(f'{module} must resolve to the frozen /testbed source, got {found}')
locations = {Path(path).resolve() for path in sys.path if path and Path(path).is_dir()}
locations.update(Path('/opt/miniconda3/lib').glob('python*/site-packages'))
for location in locations:
    if under_source(location):
        continue
    alternative = importlib.machinery.PathFinder.find_spec(module, [str(location)])
    if alternative and alternative.origin and not under_source(Path(alternative.origin).resolve()):
        raise SystemExit(f'{module} also exists outside /testbed at {alternative.origin}')
'''

SCORE = '''"""Reapply only Python source edits to a fresh Harbor verifier workspace."""
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

ROOT = Path('/testbed')
LOGS = Path('/logs/verifier')
CONFIG = json.loads(Path('/tests/config.json').read_text())
ARTIFACT = Path('/logs/artifacts/smith.patch')


def report(status, **fields):
    (LOGS / 'score.json').write_text(json.dumps({'status': status, **fields}, indent=2) + '\\n')


def reward(value):
    (LOGS / 'reward.txt').write_text(f'{value}\\n')


def git(*args, **kwargs):
    return subprocess.run(['/usr/bin/git', '-c', 'safe.directory=/testbed', *args],
                          cwd=ROOT, capture_output=True, **kwargs)


def safe_source(path):
    if not re.fullmatch(r'[a-zA-Z0-9_./-]+', path):
        return False
    path = PurePosixPath(path)
    identifiers = [part.lower() for part in path.parts]
    filename = identifiers[-1]
    return (not path.is_absolute() and all(not part.startswith('.') for part in identifiers)
            and path.parts[0] in CONFIG['source_roots'] and path.suffix == '.py'
            and not any(part in {'test', 'tests', 'testing', 'fixtures'} for part in identifiers)
            and not filename.startswith(('conftest', 'test_', 'setup', 'sitecustomize', 'usercustomize'))
            and not filename.endswith('_test.py'))


def apply_submission():
    if not ARTIFACT.is_file() or ARTIFACT.is_symlink():
        raise RuntimeError('Harbor submission artifact was not transferred')
    if ARTIFACT.stat().st_size > 5_000_000:
        return 'oversize submission'
    if not ARTIFACT.stat().st_size:
        return None
    raw = ARTIFACT.read_bytes()
    for line in raw.splitlines():
        if line.startswith((b'rename ', b'copy ', b'new file mode 120', b'old mode ', b'new mode ',
                            b'new file mode 160', b'GIT binary patch')):
            return 'unsupported file type, mode or binary patch'
    changed = git('apply', '--numstat', '-z', str(ARTIFACT))
    if changed.returncode:
        return 'invalid patch'
    paths = []
    for entry in changed.stdout.rstrip(b'\\0').split(b'\\0'):
        _, _, path = entry.decode('utf-8', errors='replace').partition('\\t')
        _, _, path = path.partition('\\t')
        if not path or not safe_source(path):
            return 'patch edits outside allowed Python source'
        dest = ROOT / path
        if dest.is_symlink() or any(parent.is_symlink() for parent in dest.parents if parent != ROOT):
            return 'patch targets a symbolic link'
        paths.append(path)
    if not paths:
        return 'patch contained no source changes'
    changed = git('apply', '--whitespace=nowarn', str(ARTIFACT))
    if changed.returncode:
        return 'patch could not be applied to the frozen starter'
    return None


def main():
    problem = apply_submission()
    if problem:
        report('invalid_submission', details=problem)
        reward(0)
        return
    expected = CONFIG['FAIL_TO_PASS'] + CONFIG['PASS_TO_PASS']
    files = sorted(set(node.split('::', 1)[0] for node in expected))
    if any(not (ROOT / file).is_file() for file in files):
        raise RuntimeError('One or more official test files are missing from the trusted starter')
    subprocess.run(['/usr/bin/chown', '-R', 'root:root', str(ROOT)], check=True)
    cmd = ['/usr/sbin/runuser', '-u', 'smith', '--', sys.executable, '-m', 'pytest',
           '--disable-warnings', '--color=no', '--tb=no', '--verbose', '-p', 'no:cacheprovider', *files]
    clean_env = {'PATH': os.environ['PATH'], 'HOME': '/home/smith', 'PYTHONDONTWRITEBYTECODE': '1'}
    with (LOGS / 'pytest.txt').open('w') as stream:
        run = subprocess.run(cmd, cwd=ROOT, env=clean_env, stdout=stream, stderr=subprocess.STDOUT)
    statuses = dict(re.findall(r'(?m)^(\\S+)\\s+(PASSED|FAILED|SKIPPED|XFAIL|XPASS|ERROR)\\b',
                               (LOGS / 'pytest.txt').read_text(errors='replace')))
    missing = sorted(set(expected) - statuses.keys())
    failures = sorted(node for node in expected if node in statuses and statuses[node] != 'PASSED')
    if run.returncode not in (0, 1) or missing:
        report('infrastructure_or_collection_error', returncode=run.returncode, missing=missing,
               nonpassing=failures, expected=len(expected))
        raise RuntimeError('Incomplete official testcase evidence; no reward was written')
    report('scored', passed=len(expected) - len(failures), expected=len(expected), nonpassing=failures)
    reward(int(not failures))


if __name__ == '__main__':
    main()
'''


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def repository_keys(name):
    return {re.sub(r'[^a-z0-9]', '', value.casefold()) for value in (name, name.rsplit('/', 1)[-1])}


def records(files):
    import pyarrow.parquet as parquet

    for path in files:
        content_hash = digest(path.read_bytes())
        pf = parquet.ParquetFile(path)
        row_number = 0
        for group in range(pf.num_row_groups):
            for within_group, row in enumerate(pf.read_row_group(group).to_pylist()):
                yield row, {
                    'file': 'data/' + path.name, 'file_sha256': content_hash, 'row_group': group,
                    'row_in_group': within_group, 'row_in_file': row_number,
                }
                row_number += 1


def image_lock(cache, repo_tag, expected_image):
    path = cache / f'{repo_tag.casefold()}.image.json'
    if not path.is_file():
        return None
    entry = json.loads(path.read_text())
    if entry['image'] != expected_image:
        return None
    manifest = entry['manifest']
    digest_value = entry['digest']
    if 'manifests' in manifest:
        matching = [item['digest'] for item in manifest['manifests']
                    if item.get('platform', {}).get('architecture') == 'amd64'
                    and item['platform'].get('os') == 'linux']
        if len(matching) != 1:
            return None
        digest_value = matching[0]
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', digest_value):
        return None
    return {'reference': expected_image + '@' + digest_value, 'platform': 'linux/amd64',
            'tag_digest': entry['digest'], 'manifest_digest': digest_value}


def read_refs(cache, repo_tag):
    path = cache / f'{repo_tag.casefold()}.refs'
    if not path.is_file():
        return {}
    return {ref.removeprefix('refs/heads/'): sha for sha, ref in
            (line.split() for line in path.read_text().splitlines())}


def source_path(path):
    parts = PurePosixPath(path).parts
    return (len(parts) >= 2 and PATH_PATTERN.fullmatch(path) and path.endswith('.py')
            and not any(part.startswith('.') or part.casefold() in {'tests', 'test', 'testing', 'fixtures'}
                        for part in parts)
            and not parts[-1].casefold().startswith(('test_', 'conftest', 'setup'))
            and not parts[-1].casefold().endswith('_test.py'))


def candidate(row, loc, args, exclusions):
    repo_tag = row['repo'].removeprefix('swesmith/')
    family = repo_tag.rsplit('.', 1)[0].casefold()
    identifier = row['instance_id']
    if family not in PROFILES:
        return None, 'outside audited maintenance repository set'
    owner, repo = family.split('__', 1)
    repository = f'{owner}/{repo}'
    if repository_keys(repository) & exclusions['repos'] or identifier in exclusions['ids']:
        return None, 'excluded repository family or instance overlap'
    if not identifier.startswith(repo_tag + '.') or not PATH_PATTERN.fullmatch(identifier):
        return None, 'invalid instance branch'
    expected = row['FAIL_TO_PASS'] + row['PASS_TO_PASS']
    if not row['FAIL_TO_PASS'] or not row['PASS_TO_PASS'] or len(expected) != len(set(expected)):
        return None, 'missing or duplicated test targets'
    if not all('::' in test and not any(char.isspace() for char in test)
               and PATH_PATTERN.fullmatch(test.split('::', 1)[0]) for test in expected):
        return None, 'non-Python or ambiguous test target'
    goal_text = row['problem_statement'].strip()
    patch = row['patch']
    paths = re.findall(r'^diff --git a/(\S+) b/(\S+)$', patch, re.M)
    files = sorted(set(left for left, right in paths))
    if not goal_text or not paths or not all(a == b and source_path(a) for a, b in paths):
        return None, 'patch changes tests/configuration or is inconsistent'
    if len(re.findall(r'^diff --git ', patch, re.M)) != len(paths):
        return None, 'ambiguous patch path'
    if not all(PurePosixPath(path).parts[0].casefold().replace('_', '') in
               {repo.casefold().replace('-', '').replace('_', '').replace('.', ''),
                'src', 'pdfminer', 'pdfplumber', 'stackprinter', 'autograd', 'pyparsing',
                'icecream', 'pysnooper', 'monkeytype', 'thefuzz', 'scrapy', 'fvcore'} for path in files):
        return None, 'source patch path does not match repository profile'
    if EXCLUDED.search(goal_text + '\n' + '\n'.join(files) + '\n' + '\n'.join(row['FAIL_TO_PASS'])):
        return None, 'security or other excluded subject'
    # Presence and integrity of the branch object are independent of the HF row's patch field.
    refs = args.refs_cache.setdefault(repo_tag, read_refs(args.cache, repo_tag))
    sha = refs.get(identifier)
    if not sha or not re.fullmatch(r'[0-9a-f]{40}', sha):
        return None, 'source branch SHA missing'
    image = args.images_cache.setdefault(repo_tag, image_lock(args.cache, repo_tag, row['image_name']))
    if image is None:
        return None, 'image manifest digest missing'
    git_audit = args.source_audit and args.source_audit.get(identifier)
    if args.source_audit is not None and (not git_audit or git_audit['status'] != 'verified_static_tree'):
        return None, 'Git source or hidden-test audit missing/failed'
    if sha in exclusions['starts'] or digest(patch.encode()) in exclusions['hashes']:
        return None, 'starting commit or patch overlap'
    changed = sum(line.startswith(('+', '-')) and not line.startswith(('+++', '---'))
                  for line in patch.splitlines())
    if changed == 0:
        return None, 'empty source patch'
    category, anchor, area = PROFILES[family]
    folders = {str(PurePosixPath(path).parent) for path in files}
    if len(files) >= 3 or changed >= 81 or (len(folders) >= 2 and changed >= 40):
        level = 'hard'
    elif len(files) == 1 and changed <= 12 and len(row['FAIL_TO_PASS']) <= 4:
        level = 'easy'
    else:
        level = 'medium'
    issue_title = next((line.strip() for line in goal_text.splitlines() if line.strip()), '')
    issue_title = re.sub(r'^#+\s*', '', issue_title)
    if len(issue_title) < 8 or issue_title.casefold() in {'bug report', 'problem statement'}:
        issue_title = next((line.strip() for line in goal_text.splitlines()[1:]
                            if len(line.strip()) > 25 and not line.startswith('#')), issue_title)
    patch_targets = set(files)
    parts = {test.split('::')[0] for test in row['FAIL_TO_PASS']}
    focus = tuple(sorted(patch_targets)) + ('|',) + tuple(sorted(parts))
    task_id = 'smith-' + identifier.casefold()
    meta = {
        'task_id': task_id, 'instance_id': identifier, 'task_path': 'smith/' + task_id,
        'benchmark': 'SWE-smith', 'repository': repository, 'repository_family': repository.casefold(),
        'task_form': 'existing_repository_repair', 'taxonomy': category, 'language': 'python',
        'difficulty': level, 'difficulty_confidence': 'low', 'anchor_id': ANCHORS[family],
        'old_anchor_id': anchor,
        'anchor_basis': 'different-repository engineering behavior reference, not empirical equivalence',
        'source': {'dataset': DATASET, 'revision': REVISION, **loc, 'row_sha256': digest(canonical(row)),
                   'harness': HARNESS, 'mirror': 'https://github.com/' + row['repo'],
                   'branch': identifier, 'start_commit': sha,
                   **({'git_static_audit': git_audit} if git_audit else {})},
        'scoring': {'policy': 'official expected F2P/P2P node IDs; exact PASSED; separate Harbor sandbox',
                    'status': 'static_only', 'nop': 'not_run', 'oracle': 'not_run',
                    'FAIL_TO_PASS': len(row['FAIL_TO_PASS']), 'PASS_TO_PASS': len(row['PASS_TO_PASS'])},
        'difficulty_basis': {'authored_patch_files': len(files), 'authored_patch_directories': len(folders),
                             'raw_patch_lines_changed': changed, 'official_fail_to_pass': len(row['FAIL_TO_PASS']),
                             'context': 'Patch topology and expected behavior counts, not measured agent difficulty.'},
        'image': image, 'goal': issue_title[:240], 'domain_detail': area,
        'fingerprints': {'raw_reference_patch_sha256': digest(patch.encode()),
                         'official_test_ids_sha256': digest(canonical([row['FAIL_TO_PASS'], row['PASS_TO_PASS']]))},
        'execution_status': 'not_run',
    }
    return (meta, row, files, focus), None


def write_task(out, item):
    meta, row, paths, _ = item
    task = out / meta['task_path']
    env = task / 'environment'
    tests = task / 'tests'
    env.mkdir(parents=True, exist_ok=True)
    tests.mkdir(exist_ok=True)
    start = meta['source']['start_commit']
    mirror = meta['source']['mirror'] + '.git'
    image = meta['image']['reference']
    audit = meta['source'].get('git_static_audit', {})
    verifier_sha = audit.get('verifier_commit')
    verifier_commit = verifier_sha or 'FETCH_HEAD^'
    starter = f'''FROM --platform=linux/amd64 {image} AS starter
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \\
    git init /smith-source; \\
    git -C /smith-source fetch --depth=2 --no-tags {shlex.quote(mirror)} {shlex.quote(start)}; \\
    test "$(git -C /smith-source rev-parse FETCH_HEAD)" = "{start}"; \\
    mkdir /smith-export
'''
    checks = '' if not verifier_sha else (
        f'RUN test "$(git -C /smith-source rev-parse FETCH_HEAD^)" = "{verifier_sha}"\n'
    )
    base = f'''FROM --platform=linux/amd64 {image}
USER root
SHELL ["/bin/bash", "-c"]
RUN set -euo pipefail; \\
    rm -rf /testbed /root/.cache/pip /root/.cache/uv /opt/miniconda3/pkgs; \\
    groupadd -g {UID} smith; \\
    useradd -m -u {UID} -g {UID} -s /bin/bash smith; \\
    install -d -m 755 /opt/smith; \\
    command -v runuser; \\
    test -x /opt/miniconda3/envs/testbed/bin/python
WORKDIR /testbed
ENV PATH="/opt/miniconda3/envs/testbed/bin:/opt/miniconda3/bin:$PATH"
'''
    agent_export = 'RUN set -euo pipefail; git -C /smith-source archive FETCH_HEAD | tar -x -C /smith-export\n'
    agent = f'''COPY --from=starter --chown={UID}:{UID} /smith-export/ /testbed/
COPY --chmod=755 collect.sh /opt/smith/collect.sh
RUN set -euo pipefail; \\
    test -z "$(find /testbed -name .git -print -quit)"; \\
    chown -R smith:smith /testbed; \\
    runuser -u smith -- git -C /testbed init; \\
    runuser -u smith -- git -C /testbed add --force --all; \\
    runuser -u smith -- git -C /testbed -c user.name=Starter -c user.email=starter@local -c commit.gpgsign=false commit -qm starter; \\
    runuser -u smith -- git -C /testbed rev-parse HEAD > /opt/smith/baseline; \\
    chmod 444 /opt/smith/baseline
USER smith
'''
    verifier_export = (f'RUN set -euo pipefail; git -C /smith-source archive {verifier_commit} '
                       '| tar -x -C /smith-export\n')
    verifier = '''COPY --from=starter /smith-export/ /testbed/
COPY --chmod=755 test.sh /tests/test.sh
COPY score.py config.json /tests/
RUN test -z "$(find /testbed -name .git -print -quit)"
'''
    module = meta['repository'].split('/')[-1].replace('-', '_')
    import_check = ('COPY check_import.py /opt/smith/check_import.py\n'
                    f'RUN /opt/miniconda3/envs/testbed/bin/python -I /opt/smith/check_import.py {module}\n')
    (env / 'Dockerfile').write_text(starter + checks + agent_export + '\n' + base + agent + import_check)
    (tests / 'Dockerfile').write_text(starter + checks + verifier_export + '\n' + base + verifier + import_check)
    for directory in (env, tests):
        (directory / 'check_import.py').write_text(IMPORT_GUARD)
    roots = sorted({PurePosixPath(path).parts[0] for path in paths})
    patterns = [f':(glob){root}/**/*.py' for root in roots]
    patterns.extend(f':(exclude,glob)**/{folder}/**' for folder in ('test', 'tests', 'testing', 'fixtures'))
    patterns.extend(f':(exclude,glob)**/{name}' for name in ('test_*.py', '*_test.py', 'conftest.py', 'setup*.py',
                                                              'sitecustomize*.py', 'usercustomize*.py'))
    (env / 'collect.sh').write_text(COLLECT.replace('SOURCE_PATHS', shlex.join(patterns)))
    instruction = row['problem_statement'].strip() + ('\n\nWork in `/testbed`. Submit the source changes through '
                   'the working tree. The offline verifier uses the official repository tests. Python source '
                   'changes in the implementation package are graded.\n')
    (task / 'instruction.md').write_text(instruction)
    task_toml = f'''schema_version = "1.4"
artifacts = ["/logs/artifacts/smith.patch"]

[metadata]
benchmark = "SWE-smith"
instance_id = {json.dumps(meta['instance_id'])}
repository = {json.dumps(meta['repository'])}
source_revision = "{REVISION}"
source_start_commit = "{start}"
difficulty = "{meta['difficulty']}"
difficulty_confidence = "{meta['difficulty_confidence']}"

[agent]
user = "smith"
timeout_sec = 1800.0

[verifier]
user = "root"
timeout_sec = 1200.0
environment_mode = "separate"

[[verifier.collect]]
command = "/opt/smith/collect.sh"
user = "smith"

[environment]
build_timeout_sec = 900.0
cpus = 2
memory_mb = 4096
storage_mb = 8192
allow_internet = false
'''
    tomllib.loads(task_toml)
    (task / 'task.toml').write_text(task_toml)
    (tests / 'test.sh').write_text(TEST)
    (tests / 'test.sh').chmod(stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH)
    compile(SCORE, 'score.py', 'exec')
    (tests / 'score.py').write_text(SCORE)
    config = {key: row[key] for key in ('FAIL_TO_PASS', 'PASS_TO_PASS')}
    config['source_roots'] = roots
    write_json(tests / 'config.json', config)
    write_json(task / 'preflight-case.json', {
        'status': 'static_only', 'instance_id': meta['instance_id'], 'model_calls': 0,
        'expected_controls': {'blank_reward': 0, 'reference_reward': 1},
        'runtime_controls': {'blank': 'not_run', 'reference': 'not_run'},
        'image_manifest_resolved': True, 'image_pulled': False,
        'source_start_commit': start, 'hidden_test_restore_commit': verifier_sha,
        'git_static_tree_audited': bool(audit), 'score_mode': 'separate Harbor verifier',
        'build_guard': 'imports must resolve to /testbed; other active Conda copies and base site-packages copies fail',
        'known_unverified': ['container build and editable import locality guard', 'blank and reference scoring',
                             'runtime test fixtures and environment compatibility'],
    })
    meta['files_sha256'] = {str(path.relative_to(task)): digest(path.read_bytes())
                            for path in sorted(task.rglob('*')) if path.is_file() and path.name != 'provenance.json'}
    write_json(task / 'provenance.json', meta)
    return meta


def load_exclusions(cloud, old):
    cloud_rows = [json.loads(line) for p in sorted(cloud.glob('batch-??.jsonl')) for line in p.read_text().splitlines()]
    old_rows = json.loads(old.read_text())['tasks']
    if len(cloud_rows) != 1000 or len(old_rows) != 100:
        raise ValueError('Expected frozen exclusions of exactly 1000 training rows and 100 benchmark tasks')
    repos = set().union(*(repository_keys(row['repo']) for row in cloud_rows),
                       *(repository_keys(row['repository']) for row in old_rows))
    for row in cloud_rows:
        if row['source'] == 'S':
            prefix = re.split(r'\.[0-9a-f]{8}\.', row['task_id'], maxsplit=1)[0]
            repos.update(repository_keys(prefix.replace('__', '/', 1)))
    cloud_ids = {row['task_id'] for row in cloud_rows}
    if set(ANCHORS.values()) - cloud_ids:
        raise ValueError('One or more training anchors are missing from the frozen cloud index')
    for extra in ('capricorn86/happy-dom', 'python-poetry/tomlkit', 'simonw/sqlite-utils', 'boa-dev/boa',
                  'optuna/optuna', 'scikit-learn/scikit-learn', 'markdownify', 'seatgeek/thefuzz', 'pdfminer/pdfminer.six'):
        repos.update(repository_keys(extra))
    return {'repos': repos, 'ids': {row['task_id'] for row in cloud_rows} |
            {row['instance_id'] for row in old_rows},
            'starts': {row['start'] for row in cloud_rows} | {row.get('base_commit') for row in old_rows},
            'hashes': {row.get('test_patch_sha256') for row in cloud_rows}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', required=True, type=Path)
    parser.add_argument('--cloud', required=True, type=Path)
    parser.add_argument('--old-index', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--limit', type=int, default=100)
    parser.add_argument('--git-audit', type=Path)
    args = parser.parse_args()
    args.source_audit = json.loads(args.git_audit.read_text()) if args.git_audit else None
    args.refs_cache = {}
    args.images_cache = {}
    if args.limit < 1:
        parser.error('--limit must be positive')
    exclusions = load_exclusions(args.cloud, args.old_index)
    groups = collections.defaultdict(list)
    reasons = collections.Counter()
    shortlisted = set()
    rejected = []
    files = sorted(args.cache.glob('train-*-of-*.parquet'))
    for row, loc in records(files):
        result, reason = candidate(row, loc, args, exclusions)
        if reason:
            reasons[reason] += 1
            if reason != 'outside audited maintenance repository set':
                rejected.append({'id': row['instance_id'], 'reason': reason, **loc})
            continue
        meta, _, _, focus = result
        repo = meta['repository']
        key = (repo, meta['source']['start_commit'])
        if key in shortlisted:
            reasons['duplicate source commit'] += 1
            continue
        shortlisted.add(key)
        groups[repo].append(result)
    queues = []
    for repo, group in sorted(groups.items()):
        group.sort(key=lambda item: (digest(item[0]['instance_id'].encode())))
        different_focus = []
        same_focus = []
        seen = set()
        test_hashes = set()
        for item in group:
            focus = item[3]
            test_sha = item[0]['fingerprints']['official_test_ids_sha256']
            if test_sha in test_hashes:
                reasons['duplicate official test target set within repository'] += 1
                continue
            test_hashes.add(test_sha)
            (same_focus if focus in seen else different_focus).append(item)
            seen.add(focus)
        queues.append(iter(different_focus + same_focus))
    candidates = (result for group in itertools.zip_longest(*queues) for result in group if result is not None)
    args.out.mkdir(parents=True, exist_ok=True)
    index = [write_task(args.out, item) for item in itertools.islice(candidates, args.limit)]
    write_json(args.out / 'smith-index.json', index)
    write_json(args.out / 'smith-selection.json', {
        'requested': args.limit, 'constructed': len(index), 'dataset': DATASET, 'dataset_revision': REVISION,
        'source_files': [path.name for path in files], 'training_family_exclusion_rows': 1000,
        'prior_benchmark_exclusion_rows': 100, 'rejection_counts': dict(reasons), 'rejected_audited_rows': rejected,
        'repository_counts': dict(collections.Counter(row['repository'] for row in index)),
        'difficulty_counts': dict(collections.Counter(row['difficulty'] for row in index)),
        'status': 'static_only',
    })
    print(f'Constructed {len(index)}/{args.limit} static tasks in {args.out}')
    return 0 if len(index) == args.limit else 1


if __name__ == '__main__':
    raise SystemExit(main())
