"""Wait for the current batch and then load the latest expansion code."""
import argparse
import fcntl
import os
from pathlib import Path
import sys

WORK = Path('/private/tmp/agent-loop-batch100-work')
DRIVER = Path(__file__).with_name('expand_batch100.py')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('driver_arguments', nargs=argparse.REMAINDER)
    arguments = parser.parse_args().driver_arguments
    if arguments[:1] == ['--']:
        arguments.pop(0)
    WORK.mkdir(exist_ok=True)
    with (WORK / 'driver.lock').open('a') as previous:
        fcntl.flock(previous, fcntl.LOCK_EX)
    os.execv(sys.executable, [sys.executable, str(DRIVER), '--wait-driver', *arguments])


if __name__ == '__main__':
    main()
