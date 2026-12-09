"""Measure and optionally retire only batch100-owned temporary files and Docker resources."""
import argparse
from collections import defaultdict
from contextlib import ExitStack
import fcntl
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import checkpoint_batch100 as batch

ROOT = batch.ROOT
CONFIG = batch.CONFIG
WORK = Path('/private/tmp/agent-loop-batch100-work')
TASKS = ROOT / 'tasks/batch100'
RESOURCES = ROOT / 'resources/batch100'
RUNS = ROOT / 'runs/batch100-preflight'
SOURCE_INDEX_FILES = [Path('/private/tmp') / f'agent-loop-b100-{source}-tree.json'
                      for source in ('marathon', 'scicode', 'lancer')]


def command(*arguments):
    return subprocess.check_output(list(arguments), text=True, timeout=90)


def sizes(paths):
    visited = set()
    result = {'logical_bytes': 0, 'allocated_file_bytes': 0}
    for path in paths:
        if not path.exists():
            continue
        paths_to_count = path.rglob('*') if path.is_dir() else (path,)
        for file in paths_to_count:
            if file.is_symlink() or not file.is_file():
                continue
            device = file.stat()
            inode = (device.st_dev, device.st_ino)
            if inode in visited:
                continue
            visited.add(inode)
            result['logical_bytes'] += device.st_size
            result['allocated_file_bytes'] += device.st_blocks * 512
    return result


def snapshot():
    rows = command('docker', 'image', 'ls', '--no-trunc', '--format',
                   '{{.ID}} {{.Repository}}:{{.Tag}} {{.Size}}')
    return {
        'sampled_at': batch.baseline.now(),
        'project_allocated_kib': int(command('du', '-sk', str(ROOT)).split()[0]),
        'host_available_bytes': shutil.disk_usage(ROOT).free,
        'docker_space': command('docker', 'system', 'df'),
        'image_tags': rows.splitlines(),
        'container_inventory': command('docker', 'ps', '-a', '--no-trunc', '--format',
                                       '{{.ID}} {{.Image}} {{.Names}}').splitlines(),
    }


def release_failed_task_dirs(selected):
    kept = {row['task_id'] for row in selected}
    deleted = []
    for task in sorted(TASKS.iterdir()):
        if not task.is_dir() or task.name in kept:
            continue
        marker = task / 'preflight-case.json'
        task_files = batch.baseline.files(task)
        deleted.append({
            'task_id': task.name, 'former_path': str(task.relative_to(ROOT)),
            'manifest_sha256': hashlib.sha256(repr(sorted(task_files.items())).encode()).hexdigest(),
            'size': sizes([task]), 'prepared_case': batch.read(marker) if marker.is_file() else None,
        })
        shutil.rmtree(task)
    return deleted


def release_unused_source_cache(selected):
    source_cache = RESOURCES / 'sources'
    retained = {
        Path(source['source_context']).resolve()
        for row in selected
        for source in [batch.read(ROOT / row['task_path'] / 'provenance.json')]
        if source.get('source_context')
    }
    released = []
    for context in sorted(source_cache.iterdir()):
        if not context.is_dir() or context.is_symlink() or context.resolve() in retained:
            continue
        sources = {file.name: batch.baseline.sha(file)
                   for file in context.iterdir() if file.is_file() and not file.is_symlink()}
        released.append({'path': str(context.relative_to(ROOT)), 'sha256': sources,
                         'size': sizes([context])})
        shutil.rmtree(context)
    return released


def only_owned_image_tags(qualified, legacy, state):
    keep = {batch.read(ROOT / row['task_path'] / 'preflight-case.json')['base_image']
            for row in qualified}
    # Keep parent tags that are needed by the retained dependency rebuild recipes.
    dependency_recipes = {}
    for path in (RESOURCES / 'runtime').glob('*/Dockerfile'):
        tag = f'agent-loop-batch100-deps:{path.parent.name}'
        dependency_recipes[tag] = re.findall(r'^FROM (?:--platform=\S+ )?(\S+)', path.read_text(), re.M)
    added = set()
    while keep - added:
        tag = (keep - added).pop()
        added.add(tag)
        keep.update(dependency_recipes.get(tag, []))

    owned_tags = set()
    ownership = defaultdict(set)
    for path in (RUNS / 'attempts').glob('*/*.json'):
        entry = batch.read(path)
        task_id = entry.get('task_id')
        if task_id:
            digest = hashlib.sha256(task_id.encode()).hexdigest()[:16]
            owned_tags.add(f'hb__b50-{digest}:local')
        if entry['source'] == 'nl2':
            name = entry['instance_id'].lower()
            owned_tags.add(f'ghcr.io/multimodal-art-projection/nl2repobench/{name}:1.0')
    publisher = RUNS / 'evo-publisher-images.json'
    if publisher.is_file():
        for entry in batch.read(publisher):
            digest = entry.get('registry_digest')
            if digest:
                ownership['agent-loop-batch100-deps:publisher-' + digest.split(':')[-1][:12]].add(digest)
    owned_tags.update(dependency_recipes)
    old_tags = {row.split()[1] for row in legacy}
    mapped = defaultdict(set)
    for row in state['image_tags']:
        content, tag, _ = row.split(maxsplit=2)
        mapped[tag].add(content)
    owned_tags.update(tag for tag, digests in ownership.items() if mapped[tag] <= digests)
    candidates = (owned_tags & set(mapped)) - old_tags - keep
    return [(tag, ident) for tag in sorted(candidates) for ident in sorted(mapped[tag])]


def remove_images(candidates):
    actions = []
    for tag, ident in candidates:
        if command('docker', 'ps', '-aq', '--filter', 'ancestor=' + ident).strip():
            actions.append({'tag': tag, 'image_id': ident, 'status': 'kept_in_use'})
            continue
        result = subprocess.run(['docker', 'image', 'rm', tag], capture_output=True, text=True, timeout=60)
        actions.append({'tag': tag, 'image_id': ident, 'removed': result.returncode == 0,
                        'output': (result.stdout + result.stderr).strip()})
    return actions


def clean_owned_cache():
    observations = [batch.read(path) for path in (RUNS / 'attempts').glob('*/*.json')]
    started = min(row['started'] for row in observations)[:19].replace('T', ' ')
    unique_steps = (
        'agent-loop-batch100-wheels', '/tmp/packaging-tools',
        'from=task_source,source=/source.tar.gz',
        'source=/source.tar.gz,target=/tmp/source.tar.gz',
    )
    records = [json.loads(item) for item in command(
        'docker', 'buildx', 'du', '--format', 'json').splitlines() if item]
    owned = [row for row in records if row['CreatedAt'][:19] >= started
             and row.get('Reclaimable')
             and any(token in row.get('Description', '') for token in unique_steps)]
    deleted = []
    for offset in range(0, len(owned), 50):
        identifiers = {row['ID'] for row in owned[offset:offset + 50]}
        selector = 'id~=^(' + '|'.join(re.escape(ID) for ID in sorted(identifiers)) + ')$'
        current = [json.loads(row) for row in command(
            'docker', 'buildx', 'du', '--format', 'json', '--filter', selector).splitlines() if row]
        if {row['ID'] for row in current} - identifiers:
            raise ValueError('Cache selector matched unrelated records')
        result = subprocess.run(
            ['docker', 'buildx', 'prune', '--force', '--filter', selector, '--timeout', '60s'],
            capture_output=True, text=True, timeout=75,
        )
        deleted.append({
            'matched': current, 'exit_code': result.returncode,
            'reported_reclamation': result.stdout, 'stderr': result.stderr,
        })
    return {'matched_unique_records': len(owned), 'actions': deleted,
            'method': 'This batch’s known build steps and new creation times, exact IDs only.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--clean', action='store_true')
    args = parser.parse_args()
    baseline_images = (CONFIG / 'docker-images-before.txt').read_text().splitlines()
    selection_file = CONFIG / 'selection.json'
    rows = batch.read(selection_file)['selected'] if selection_file.is_file() else []
    before = snapshot()
    report = {
        'baseline': {name: value for name, value in batch.read(CONFIG / 'old-baseline.json').items()
                     if name != 'sha256'},
        'before_cleanup': before,
        'candidate_reserved_resources': only_owned_image_tags(rows, baseline_images, before),
        'scratch_at_check': sizes([WORK, *SOURCE_INDEX_FILES]),
        'native_trial_concurrency_limit': 2,
    }
    if args.clean:
        if not (CONFIG / 'verified-final.json').is_file():
            raise ValueError('Final intake audit is required before removing candidate scratch')
        with ExitStack() as stack:
            lock_paths = [WORK / name for name in ('driver.lock', 'reference-driver.lock',
                                                  'control-slots/0', 'control-slots/1')]
            for path in lock_paths:
                path.parent.mkdir(parents=True, exist_ok=True)
                lock = stack.enter_context(path.open('a'))
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if any(batch.read(path)['status'] == 'running' for path in (RUNS / 'attempts').glob('*/*.json')):
                raise ValueError('A candidate attempt is still running')
            report['released_candidate_dirs'] = release_failed_task_dirs(rows)
            report['released_candidate_source_contexts'] = release_unused_source_cache(rows)
            report['docker_removals'] = remove_images(report['candidate_reserved_resources'])
            report['docker_build_cache_cleanup'] = clean_owned_cache()
            # Preserve the lock itself so a queued runner cannot create a second lock.
            for path in WORK.iterdir():
                if path.name in ('driver.lock', 'reference-driver.lock', 'control-slots'):
                    continue
                if path.is_dir() and not path.is_symlink():
                    shutil.rmtree(path)
                else:
                    path.unlink()
            for path in SOURCE_INDEX_FILES:
                path.unlink(missing_ok=True)
            for directory in (ROOT / 'scripts/__pycache__', ROOT / 'src/__pycache__'):
                for path in directory.glob('*batch100*.pyc'):
                    path.unlink()
    after = snapshot() if args.clean else before
    report['after_cleanup'] = after
    initial_tags = {tuple(line.split()[:2]) for line in baseline_images}
    current_tags = {tuple(line.split()[:2]) for line in after['image_tags']}
    initial_containers = {row.split()[0] for row in (CONFIG / 'docker-containers-before.txt').read_text().splitlines()}
    current_containers = {row.split()[0] for row in after['container_inventory']}
    report['original_inventory'] = {
        'image_tag_records': len(initial_tags),
        'container_count': len(initial_containers),
        'missing_or_retagged_images': sorted(initial_tags - current_tags),
        'missing_containers': sorted(initial_containers - current_containers),
    }
    report['host_available_change_during_cleanup_bytes'] = (
        after['host_available_bytes'] - before['host_available_bytes']
    )
    tasks = [ROOT / row['task_path'] for row in rows]
    all_tasks = [ROOT / job['task_path'] for job in batch.history()] + tasks
    manifests = [RUNS, ROOT / 'runs/batch100-references']
    report['new_task_packages'] = sizes(tasks)
    report['combined_task_packages'] = sizes(all_tasks)
    report['retained_evidence'] = sizes(manifests)
    report['independent_reference_payloads'] = sizes([RESOURCES / 'references'])
    ref_origins = [batch.read(path) for path in (RESOURCES / 'references').glob('*/origin.json')]
    report['validated_independent_solution_payloads'] = sizes([
        ROOT / item['solution'] for item in ref_origins
        if item.get('status') == 'validated' and item.get('solution')
    ])
    report['retained_reference_replay_evidence'] = sizes([ROOT / 'runs/batch100-references'])
    report['other_new_resources'] = sizes([
        path for path in RESOURCES.glob('*') if path.name != 'references'
    ])
    memory = RUNS / 'memory-samples.jsonl'
    if memory.is_file():
        samples = [json.loads(line) for line in memory.read_text().splitlines() if line]
        if samples:
            by_time = defaultdict(int)
            for sample in samples:
                by_time[sample['at']] += sample['bytes']
            report['observed_trial_memory'] = {
                'interval_seconds': 10, 'samples': len(samples),
                'max_parallel_trial_containers': max(x['simultaneous_trial_containers'] for x in samples),
                'peak_individual_sample': max(samples, key=lambda x: x['bytes']),
                'peak_sampled_sum_bytes': max(by_time.values()),
                'notes': 'Snapshot observations for batch100 trials sampled after sampler startup.',
            }
    report.setdefault('observed_trial_memory', 'not_measured')
    batch.write(CONFIG / ('storage-final.json' if args.clean else 'storage-checkpoint.json'), report)
    print('storage report recorded', len(rows), 'new tasks', flush=True)


if __name__ == '__main__':
    main()
