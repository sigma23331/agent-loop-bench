"""Fetch selected files from the pinned SWE-Marathon release and verify Git blob IDs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

PIN = '9a7083e30059b04b73108708834a8cee4b21b15a'
API = 'https://api.github.com/repos/abundant-ai/swe-marathon/git/trees'
RAW = f'https://raw.githubusercontent.com/abundant-ai/swe-marathon/{PIN}'
WORK = Path('/private/tmp/agent-loop-batch100-work/upstream/marathon')


def fetch(row):
    path = row['path']
    local = WORK / path
    local.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        try:
            data = local.read_bytes() if local.is_file() else urlopen(
                f'{RAW}/{quote(path)}', timeout=45
            ).read()
            signature = hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()
            if signature == row['sha']:
                local.write_bytes(data)
                if row['mode'] == '100755':
                    local.chmod(0o755)
                return
            local.unlink(missing_ok=True)
            raise ValueError(f'Git blob ID mismatch: {path}')
        except (OSError, ValueError):
            if attempt == 2:
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tasks', nargs='+')
    args = parser.parse_args()
    with urlopen(f'{API}/{PIN}?recursive=1', timeout=45) as reply:
        tree = json.load(reply)
    if tree['sha'] != PIN or tree['truncated']:
        raise ValueError('Unexpected source tree revision')
    for task in args.tasks:
        prefix = f'tasks/{task}/'
        rows = [row for row in tree['tree'] if row['type'] == 'blob' and
                row['path'].startswith(prefix) and
                not row['path'].startswith(prefix + 'scripts/')]
        if not rows or any(row['mode'] not in ('100644', '100755') for row in rows):
            raise ValueError(f'Unsupported task source entries: {task}')
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(fetch, rows))
        print(task, len(rows), sum(row.get('size', 0) for row in rows), flush=True)


if __name__ == '__main__':
    main()
