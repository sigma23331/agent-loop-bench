"""Read the official ABC archive without extracting it; never execute repository code.

Source metrics use the project's Lizard classifier, with additional cross-language
test naming rules. Test declarations are static hints, NOT collected/passing tests.
"""
import argparse
import ast
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import statistics
import sys
import tarfile

import code_metrics as cm

LANG_EXT = {
    'Python': {'.py'}, 'Go': {'.go'}, 'Java': {'.java'}, 'C#': {'.cs'},
    'PHP': {'.php'}, 'Ruby': {'.rb'}, 'Rust': {'.rs'},
    'JavaScript': {'.js', '.jsx', '.mjs', '.cjs', '.ts', '.tsx'},
}
RESERVED = {'tests', 'test', 'environment', 'fixtures', '.pytest_cache', '__pycache__'}
TOP_FILES = {'Dockerfile', 'docker-compose.yaml', 'docker-compose.yml', 'task.yaml',
             'solution.sh', 'run-tests.sh', 'test_connect.py', 'test_function.py', 'test_func.py'}
ABC_TEST_NAMES = {'test_connect.py', 'test_function.py', 'test_func.py'}
EXTRA_EXCLUDED = {'coverage', '.nyc_output', '.next', '.nuxt', '.gradle', 'obj',
                  'htmlcov', '.idea', '.vscode'}
EXTRA_TEST_DIRS = {'unittests', 'integrationtests', 'functionaltests', 'acceptancetests',
                   'endtoendtests', 'e2e', 'test_rails', 'testfixtures', 'test_data',
                   'testserver', 'testexecutor', 'test_helpers'}


def classify(path, text):
    p = PurePosixPath(path)
    parts = {x.lower() for x in p.parts}
    if parts & EXTRA_EXCLUDED:
        return 'excluded_dependency_or_build'
    kind = cm.classify(path, text)
    if re.search(r'(?im)^\s*(?://|#|/\*|\*)[^\n]*generated[^\n]*do not edit', text[:1500]):
        return 'generated'
    if (kind == 'tests' and p.suffix == '.java'
            and not any(part.lower() in cm.TEST_PARTS for part in p.parts)
            and not p.name.endswith('Test.java')):
        # Latest.java / Contest.java are not test classes merely because of spelling.
        kind = 'owned_source'
    if kind == 'owned_source':
        n = p.name.lower()
        if (bool(parts & EXTRA_TEST_DIRS) or n.endswith(('_spec.rb', '_test.rb'))
                or (p.suffix == '.rs' and (n in {'test.rs', 'tests.rs'} or n.endswith('_test.rs')))
                or p.name.endswith(('Test.php', 'Tests.cs', 'Test.cs', 'Tests.java'))
                or (p.suffix == '.rb' and 'test' in parts)
                or (p.suffix == '.cs' and any(x.endswith(('.tests', '.test', '.unittests',
                                                          '.integrationtests', '.functionaltests')) for x in parts))):
            return 'tests'
    return kind


def test_declarations(path, text):
    ext = PurePosixPath(path).suffix.lower()
    if ext == '.py':
        try:
            return sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                       and n.name.startswith('test') for n in ast.walk(ast.parse(text)))
        except SyntaxError:
            return len(re.findall(r'^\s*(?:async\s+)?def\s+test\w*\s*\(', text, re.M))
    patterns = {
        '.go': r'^\s*func\s+Test\w+\s*\(',
        '.java': r'@(?:org\.junit\.[\w.]+\.)?(?:Test|ParameterizedTest|RepeatedTest|TestFactory)\b',
        '.cs': r'\[(?:(?:Fact|Theory|Test|TestMethod|DataTestMethod)(?:Attribute)?)(?:\(|\])',
        '.php': r'\bfunction\s+test\w*\s*\(|#\[Test\]|@test\b',
        '.rb': r'^\s*(?:def\s+test\w*|(?:it|test|specify)\s*\(?\s*[\'\"])',
        '.rs': r'#\[(?:\w+::)?test(?:\([^\]]*\))?\]',
    }
    pat = patterns.get(ext, r'\b(?:it|test)(?:\.(?:only|skip|each))?\s*\(')
    return len(re.findall(pat, text, re.M))


def new_task(tid, meta):
    return {'task_id': tid, 'tags': meta.get('tags', []), 'category': meta.get('category'),
            'roots': Counter(), 'classes': Counter(), 'files': [], 'native_tests': [],
            'external_tests': [], 'configs': [], 'git': {}, 'archive_files': 0,
            'archive_bytes': 0, 'parse_errors': []}


def process(archive, metadata, output):
    metas = {r['task_id']: r for r in map(json.loads, metadata.read_text().splitlines())}
    tasks = {}; members = 0; unpacked = 0; metric_cache = {}
    with tarfile.open(archive, 'r|gz') as tar:
        for m in tar:
            members += 1
            p = PurePosixPath(m.name)
            if len(p.parts) < 3 or p.parts[0] != 'tasks' or not p.parts[1].startswith('task_'):
                continue
            tid = p.parts[1]
            row = tasks.setdefault(tid, new_task(tid, metas.get(tid, {})))
            if not m.isfile():
                continue
            row['archive_files'] += 1; row['archive_bytes'] += m.size; unpacked += m.size
            relparts = p.parts[2:]; root = relparts[0]; rel = '/'.join(relparts[1:])
            # Task-level harness files must never count as repository tests/source.
            external = root in RESERVED or (len(relparts) == 1 and root.startswith('test'))
            if len(relparts) == 1 or root in RESERVED:
                if external and p.suffix == '.py':
                    text = tar.extractfile(m).read().decode('utf-8', errors='replace')
                    row['external_tests'].append({'path': '/'.join(relparts),
                                                  'declarations': test_declarations(str(p), text)})
                continue
            row['roots'][root] += 1
            lower = {x.lower() for x in relparts[1:]}
            if '.git' in lower:
                # Preserve only minimal origin / HEAD / packed refs evidence.
                if m.size < 200000 and (rel.endswith(('.git/HEAD', '.git/config', '.git/packed-refs'))
                                        or '/.git/refs/heads/' in '/' + rel):
                    row['git'][rel] = tar.extractfile(m).read().decode(errors='replace')
                continue
            suffix = p.suffix.lower()
            is_config = (p.name in {'package.json', 'go.mod', 'pom.xml', 'Gemfile', 'Cargo.toml',
                                   'composer.json', 'requirements.txt', 'pyproject.toml',
                                   '.coveragerc', 'pytest.ini', 'phpunit.xml', 'phpunit.xml.dist',
                                   'docker-compose.yml', 'docker-compose.yaml', 'Dockerfile',
                                   'build.gradle', 'setup.cfg', 'setup.py'}
                         or suffix == '.csproj')
            if lower & (cm.EXCLUDED | EXTRA_EXCLUDED):
                row['classes']['excluded_dependency_or_build'] += 1
                continue
            if suffix not in cm.EXTENSIONS and not is_config:
                continue
            if m.size > 8 * 1024 * 1024:
                row['classes']['excluded_large_text_over_8MiB'] += 1
                continue
            raw = tar.extractfile(m).read()
            text = raw.decode('utf-8', errors='replace')
            content_sha = hashlib.sha256(raw).hexdigest()
            # ABC also copies its HTTP validators INTO the supplied project root.
            # These are benchmark tests, never evidence of original upstream P2P.
            if len(relparts) == 2 and p.name in ABC_TEST_NAMES:
                row['external_tests'].append({'path': root + '/' + rel,
                                              'location': 'embedded_in_project_root',
                                              'declarations': test_declarations(rel, text),
                                              'sha256': content_sha})
                row['classes']['benchmark_embedded_tests'] += 1
                continue
            if is_config:
                services = sorted(set(re.findall(r'\b(postgres\w*|mysql\w*|mariadb|redis|mongo\w*|'
                                                r'rabbitmq|kafka|elastic\w*|cassandra|sqlite\w*|'
                                                r'stripe|boto3|aws-sdk|s3|hadoop)\b', text.lower())))
                row['configs'].append({'path': root + '/' + rel, 'services': services,
                                       'sha256': content_sha})
            if suffix not in cm.EXTENSIONS:
                continue
            kind = classify(rel, text); row['classes'][kind] += 1
            if kind == 'tests':
                row['native_tests'].append({'root': root, 'path': rel,
                                            'declarations': test_declarations(rel, text),
                                            'sha256': content_sha})
            elif kind == 'owned_source':
                try:
                    digest = content_sha
                    key = (suffix, digest)
                    if key not in metric_cache:
                        metric_cache[key] = cm.file_metrics(rel, text)
                    data = metric_cache[key]
                except Exception as e:
                    row['parse_errors'].append({'path': root + '/' + rel, 'error': str(e)[:200]})
                    continue
                row['files'].append({'root': root, 'path': rel,
                                     'depth': len(PurePosixPath(rel).parent.parts),
                                     'sha256': digest, **data})
            if members % 10000 == 0:
                print(json.dumps({'progress_members': members, 'tasks': len(tasks)}), flush=True)
    results = []
    for tid, row in sorted(tasks.items()):
        # Single supplied project root expected; retain and report ambiguity.
        root = row['roots'].most_common(1)[0][0] if row['roots'] else None
        files = [f for f in row['files'] if f['root'] == root]
        tests = [f for f in row['native_tests'] if f['root'] == root]
        language = next((t for t in row['tags'] if t in LANG_EXT), 'unknown')
        primary = [f for f in files if PurePosixPath(f['path']).suffix in LANG_EXT.get(language, set())]
        # Aggregate only numeric metric keys (file records also have path/hash).
        origins = []
        heads = []
        for path, text in row['git'].items():
            if path.endswith('/config'):
                origins.extend(re.findall(r'^\s*url\s*=\s*(.+)$', text, re.M))
            elif path.endswith('/HEAD'):
                heads.append(text.strip())
        source_depth = max((f['depth'] for f in files), default=0)
        pmetrics = aggregate_numeric(primary)
        result = {'task_id': tid, 'repo_id_from_task_prefix': tid.split('__', 1)[0],
                  'repo_slug': root, 'language': language, 'tags': row['tags'],
                  'category': row['category'], 'env_task': 'env' in row['tags'],
                  **aggregate_numeric(files), 'source_files': len(files),
                  'max_source_directory_depth': source_depth,
                  'source_files_depth_ge3': sum(f['depth'] >= 3 for f in files),
                  'primary_language_nloc': pmetrics.get('nloc', 0),
                  'primary_language_files': len(primary),
                  'primary_language_max_depth': max((f['depth'] for f in primary), default=0),
                  'native_test_files': len(tests),
                  'native_test_declarations': sum(f['declarations'] for f in tests),
                  'external_test_files': len(row['external_tests']),
                  'external_test_declarations': sum(f['declarations'] for f in row['external_tests']),
                  'embedded_abc_test_files': sum(f.get('location') == 'embedded_in_project_root'
                                                for f in row['external_tests']),
                  'git_metadata_present': bool(row['git']), 'origin_urls': origins, 'head_text': heads,
                  'todo_source_files': sum(f.get('todo_lines', 0) > 0 for f in files),
                  'service_dependency_hints': sorted({s for f in row['configs'] for s in f['services']}),
                  'source_roots': dict(row['roots']), 'class_counts': dict(row['classes']),
                  'parse_errors': row['parse_errors'], 'archive_files': row['archive_files'],
                  'archive_bytes': row['archive_bytes'],
                  'runtime_test_status': 'not_run', 'core_line_coverage': None,
                  'cross_file_causal_coupling': 'unverified', 'offline_runtime_status': 'unverified'}
        result['embedded_test_caveat'] = ('Rust inline test modules are included in source NLOC; '
                                         'native test hints count separate test files only'
                                         if any(PurePosixPath(f['path']).suffix == '.rs' for f in files)
                                         else None)
        result['size_gate'] = 3000 <= result.get('nloc', 0) <= 15000
        result['structure_gate'] = len(files) >= 15 and source_depth >= 3
        result['static_size_structure_gate'] = result['size_gate'] and result['structure_gate']
        result['native_test_hint_ge30'] = result['native_test_declarations'] >= 30
        result['primary_size_structure_gate'] = (3000 <= result['primary_language_nloc'] <= 15000
                                                  and len(primary) >= 15
                                                  and result['primary_language_max_depth'] >= 3)
        result['source_manifest_sha256'] = hashlib.sha256(json.dumps(
            [(f['path'], f['sha256']) for f in sorted(files, key=lambda x:x['path'])],
            separators=(',', ':')).encode()).hexdigest()
        # Preserve per-file evidence for independent recounting; no source copies.
        result['file_evidence'] = files
        result['native_test_evidence'] = tests
        result['external_test_evidence'] = row['external_tests']
        result['config_evidence'] = row['configs']
        result['git_evidence'] = row['git']
        results.append(result)
    output.mkdir(parents=True, exist_ok=True)
    (output/'task-metrics.json').write_text(json.dumps(results, ensure_ascii=False, indent=2))
    summary = summarize(results)
    summary.update(archive_members=members, uncompressed_member_bytes=unpacked,
                   archive_bytes=archive.stat().st_size)
    (output/'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def aggregate_numeric(files):
    keys = {'files', 'physical', 'nloc', 'functions', 'ccn_sum', 'ccn_max', 'functions_ccn_gt10',
            'todo_lines', 'todo_functions', 'todo_function_nloc', 'python_sloc',
            'python_functions', 'python_decisions', 'python_parse_error'}
    return cm.aggregate([{k:v for k,v in f.items() if k in keys} for f in files])


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row['repo_id_from_task_prefix']].append(row)
    # A size gate has an upper bound: use ANY qualifying snapshot, not maximum NLOC.
    def counts(pred):
        return {'tasks': sum(pred(r) for r in rows),
                'repos_any_snapshot': sum(any(pred(r) for r in g) for g in groups.values())}
    reps = [max(g, key=lambda x:x.get('nloc', 0)) for g in groups.values()]
    def distribution(vals):
        vals = sorted(vals)
        def quant(p):
            pos=(len(vals)-1)*p; lo=int(pos); hi=min(lo+1,len(vals)-1)
            return vals[lo]+(vals[hi]-vals[lo])*(pos-lo)
        return {'min': min(vals), 'p25': quant(.25), 'median': statistics.median(vals),
                'p75': quant(.75), 'p90': quant(.90), 'max': max(vals)}
    return {'n_tasks': len(rows), 'n_repos_by_task_prefix': len(groups),
            'n_supplied_root_slugs': len({r['repo_slug'] for r in rows}),
            'repo_prefix_multiple_roots': {k: sorted({r['repo_slug'] for r in g})
                                          for k,g in groups.items() if len({r['repo_slug'] for r in g}) != 1},
            'language_tasks': dict(Counter(r['language'] for r in rows)),
            'size_only': counts(lambda r:r['size_gate']),
            'structure_only': counts(lambda r:r['structure_gate']),
            'size_and_structure': counts(lambda r:r['static_size_structure_gate']),
            'native_test_hint_ge30': counts(lambda r:r['native_test_hint_ge30']),
            'size_structure_test_hint': counts(lambda r:r['static_size_structure_gate'] and r['native_test_hint_ge30']),
            'primary_size_structure_test_hint': counts(lambda r:r['primary_size_structure_gate'] and r['native_test_hint_ge30']),
            'no_native_test_files': counts(lambda r:r['native_test_files']==0),
            'git_metadata': counts(lambda r:r['git_metadata_present']),
            'task_weighted_nloc': distribution([r.get('nloc',0) for r in rows]),
            'repo_max_snapshot_nloc': distribution([r.get('nloc',0) for r in reps]),
            'size_bins': {label: counts(lambda r,lo=lo,hi=hi:lo<=r.get('nloc',0)<hi)
                          for label,lo,hi in [('lt1000',0,1000),('1000_2999',1000,3000),
                                             ('3000_14999',3000,15000),('15000_49999',15000,50000),
                                             ('ge50000',50000,float('inf'))]},
            'sensitivity': {str(lo)+'_'+str(hi): counts(lambda r,lo=lo,hi=hi:
                lo<=r.get('nloc',0)<=hi and r['structure_gate'] and r['native_test_hint_ge30'])
                for lo,hi in [(1500,15000),(3000,15000),(3000,30000),(1500,30000)]}}


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args=parser.parse_args()
    process(args.archive, args.metadata, args.output)
