"""Cumulative verifier: the original checks remain byte-for-byte unchanged."""
import sys
import check
import acquisition


if __name__ == '__main__':
    old = check.main()
    new = acquisition.main()
    sys.exit(int(bool(old or new)))
