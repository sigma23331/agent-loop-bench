"""Sample memory of this batch's Docker trial containers only."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / 'tasks/batch100'
REPLAYS = Path('/private/tmp/agent-loop-batch100-work')
OUT = ROOT / 'runs/batch100-preflight/memory-samples.jsonl'
UNIT = {'B': 1, 'KiB': 1024, 'MiB': 1024**2, 'GiB': 1024**3,
        'kB': 1000, 'MB': 1000**2, 'GB': 1000**3}


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True, timeout=30)


def sample():
    items = []
    raw = docker('ps', '--filter', 'label=com.docker.compose.service=main', '--format',
                 '{{.ID}} {{.Label "com.docker.compose.project.working_dir"}}')
    for line in raw.splitlines():
        identifier, _, workdir = line.partition(' ')
        if workdir.startswith(str(TASKS) + '/'):
            items.append((identifier, Path(workdir).parent.name))
        elif workdir.startswith(str(REPLAYS) + '/replay-T'):
            replay = Path(workdir).relative_to(REPLAYS).parts[0]
            display_id = replay.split('-', 2)[1]
            items.append((identifier, 'reference-' + display_id))
    if not items:
        return
    names = dict(items)
    stats = docker('stats', '--no-stream', '--format', '{{json .}}', *names)
    now = datetime.now(timezone.utc).isoformat()
    with OUT.open('a') as ledger:
        for line in stats.splitlines():
            container = json.loads(line)
            usage = container['MemUsage'].split(' / ')[0]
            match = re.fullmatch(r'([0-9.]+)\s*([A-Za-z]+)', usage)
            if match and match[2] in UNIT:
                ledger.write(json.dumps({
                    'at': now, 'container': container['ID'], 'task': names.get(container['ID']),
                    'bytes': round(float(match[1]) * UNIT[match[2]]),
                    'simultaneous_trial_containers': len(items),
                }) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--interval', type=int, default=10)
    parser.add_argument('--minutes', type=int, default=180)
    args = parser.parse_args()
    deadline = time.monotonic() + 60 * args.minutes
    while time.monotonic() < deadline:
        started = time.monotonic()
        try:
            sample()
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            pass  # A container may disappear between ps and stats.
        time.sleep(max(1, args.interval - (time.monotonic() - started)))


if __name__ == '__main__':
    main()
