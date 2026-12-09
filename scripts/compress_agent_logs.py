"""Losslessly compress Claude Code event logs from completed Harbor trials."""

import argparse
import gzip
import hashlib
from pathlib import Path
import shutil
import sys
from tempfile import NamedTemporaryFile
import zlib


def compress_log(source):
    archive = source.with_suffix(".txt.gz")
    size = source.stat().st_size
    with source.open("rb") as raw:
        expected = hashlib.file_digest(raw, "sha256").digest()
        if not archive.exists():
            raw.seek(0)
            with NamedTemporaryFile(dir=source.parent) as temporary:
                with gzip.GzipFile(filename="", fileobj=temporary, mode="wb", mtime=0) as compressed:
                    shutil.copyfileobj(raw, compressed)
                temporary.flush()
                with gzip.open(temporary.name, "rb") as check:
                    if hashlib.file_digest(check, "sha256").digest() != expected:
                        raise ValueError("compressed log failed checksum verification")
                archive.hardlink_to(temporary.name)
        else:
            with gzip.open(archive, "rb") as check:
                if hashlib.file_digest(check, "sha256").digest() != expected:
                    raise ValueError("existing gzip does not match original log")
    compressed_size = archive.stat().st_size
    source.unlink()
    return size, compressed_size


def compress_completed_logs(root):
    count = before = after = failures = 0
    for source in sorted(root.rglob("agent/claude-code.txt")):
        if not (source.parent.parent / "result.json").is_file():
            continue
        try:
            original, compressed = compress_log(source)
        except (OSError, ValueError, EOFError, zlib.error) as error:
            print(f"Could not compress {source}: {error}", file=sys.stderr)
            failures += 1
            continue
        count += 1
        before += original
        after += compressed
    return count, before, after, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    if not args.root.is_dir():
        parser.error("Expected an existing run directory")
    count, before, after, failures = compress_completed_logs(args.root)
    print(f"{count} logs: {before:,} → {after:,} bytes ({before - after:,} bytes saved)")
    return int(failures != 0)


if __name__ == "__main__":
    sys.exit(main())
