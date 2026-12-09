#!/usr/bin/env python3
"""Verify candidate source commits against Git tree metadata; never execute tasks."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90).stdout


def patch_indexes(patch):
    """Read file and blob identity without treating the row patch as executable."""
    paths = {}
    path = None
    for line in patch.splitlines():
        if line.startswith('diff --git '):
            match = re.fullmatch(r'diff --git a/(\S+) b/\1', line)
            if not match:
                return {}
            path = match[1]
        if line.startswith('index ') and path:
            match = re.fullmatch(r'index ([0-9a-f]+)\.\.([0-9a-f]+)(?: [0-7]+)?', line)
            if not match:
                return {}
            paths[path] = match.groups()
            path = None
    return paths


def audit_source(directory, rows):
    first = rows[0][0]
    name = first['source']['mirror'].split('/')[-1]
    repo = directory / name
    repo.mkdir(exist_ok=True)
    git(repo, 'init', '--bare')
    if not git(repo, 'remote').strip():
        git(repo, 'remote', 'add', 'origin', first['source']['mirror'] + '.git')
    refspecs = [f"+refs/heads/{r['instance_id']}:refs/audit/{r['instance_id']}" for r, _ in rows]
    try:
        git(repo, '-c', 'http.version=HTTP/1.1', 'fetch', '--depth=3', '--filter=blob:none',
            '--no-tags', 'origin', *refspecs)
    except subprocess.CalledProcessError as error:
        return {r['instance_id']: {'status': 'source_fetch_failed',
                                   'reason': error.stderr.decode(errors='replace')[-260:]} for r, _ in rows}
    outcomes = {}
    for row, raw in rows:
        identifier = row['instance_id']
        start = row['source']['start_commit']
        actual = git(repo, 'rev-parse', f'refs/audit/{identifier}').decode().strip()
        if start != actual:
            outcomes[identifier] = {'status': 'source_ref_moved', 'observed': actual, 'expected': start}
            continue
        parent = git(repo, 'rev-parse', start + '^').decode().strip()
        tree = git(repo, 'rev-parse', start + '^{tree}').decode().strip()
        base = git(repo, 'rev-parse', parent + '^').decode().strip()
        rawdiff = git(repo, 'diff-tree', '-r', '--raw', '--no-renames', '--no-abbrev', base, parent).decode()
        removed_raw = git(repo, 'diff-tree', '-r', '--name-status', '--no-renames', parent, start).decode()
        removed = [line.split('\t', 1) for line in removed_raw.splitlines()]
        tests_f2p = {node.split('::', 1)[0] for node in raw['FAIL_TO_PASS']}
        if not removed or any(status != 'D' or path not in tests_f2p for status, path in removed):
            outcomes[identifier] = {'status': 'unexpected_agent_start_delta', 'delta': removed}
            continue
        expected = patch_indexes(raw['patch'])
        actual_files = {}
        for line in rawdiff.splitlines():
            desc, path = line.split('\t', 1)
            previous_mode, current_mode, before, after, status = desc[1:].split()
            actual_files[path] = (previous_mode, current_mode, before, after, status)
        data = {'verifier_commit': parent, 'upstream_clean_commit': base, 'starting_tree': tree,
                'hidden_test_paths': sorted(path for _, path in removed),
                'inspected_diff_sha256': hashlib.sha256(rawdiff.encode()).hexdigest()}
        if not expected or actual_files.keys() != expected.keys():
            outcomes[identifier] = {'status': 'row_git_path_mismatch', **data,
                                    'expected_paths': sorted(expected), 'actual_paths': sorted(actual_files)}
            continue
        directions = set()
        for path, (row_a, row_b) in expected.items():
            mode_a, mode_b, git_a, git_b, status = actual_files[path]
            if status != 'M' or mode_a != mode_b or mode_a not in ('100644', '100755'):
                directions.add('unsupported')
            elif git_a.startswith(row_a) and git_b.startswith(row_b):
                directions.add('mutation')
            elif git_a.startswith(row_b) and git_b.startswith(row_a):
                directions.add('repair')
            else:
                directions.add('mismatch')
        if len(directions) != 1 or not directions <= {'mutation', 'repair'}:
            outcomes[identifier] = {'status': 'row_git_blob_mismatch', **data, 'directions': sorted(directions)}
            continue
        tree_entries = git(repo, 'ls-tree', '-r', '-z', parent).split(b'\0')
        if any(entry.startswith(b'160000 ') for entry in tree_entries):
            outcomes[identifier] = {'status': 'starter_has_gitlinks', **data}
            continue
        tree_paths = {entry.split(b'\t', 1)[1].decode('utf-8', errors='replace')
                      for entry in tree_entries if entry}
        required_test_files = {node.split('::', 1)[0] for node in raw['FAIL_TO_PASS'] + raw['PASS_TO_PASS']}
        if not required_test_files <= tree_paths:
            outcomes[identifier] = {'status': 'missing_tracked_test_paths', **data,
                                    'missing': sorted(required_test_files - tree_paths)}
            continue
        outcomes[identifier] = {'status': 'verified_static_tree', **data,
                                'raw_patch_direction': directions.pop(), 'production_paths': sorted(expected),
                                'official_test_files_in_verifier': len(required_test_files)}
    return outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--index', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    index = json.loads(args.index.read_text())
    groups = defaultdict(list)
    parquet_groups = {}
    for row in index:
        source = row['source']
        group_key = (source['file'], source['row_group'])
        if group_key not in parquet_groups:
            parquet_groups[group_key] = pq.ParquetFile(args.cache / Path(source['file']).name).read_row_group(source['row_group'])
        raw = parquet_groups[group_key].slice(source['row_in_group'], 1).to_pylist()[0]
        if raw['instance_id'] != row['instance_id']:
            raise ValueError('Parquet row does not match candidate index')
        groups[source['mirror']].append((row, raw))
    repos = args.cache / 'git-metadata'
    repos.mkdir(exist_ok=True)
    output = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for outcome in pool.map(lambda group: audit_source(repos, group), groups.values()):
            output.update(outcome)
    args.output.write_text(json.dumps(output, indent=2, sort_keys=True) + '\n')
    counts = defaultdict(int)
    for entry in output.values():
        counts[entry['status']] += 1
    print(dict(counts))


if __name__ == '__main__':
    main()
