"""Measure allocated and logical bytes for the newly installed release paths."""
import json
import os
import shutil
import sys
from pathlib import Path

project, workspace = (Path(p) for p in sys.argv[1:3])
roots = [project/'tasks/batch300', project/'configs/batch300', project/'docs/batch300']
seen = set()
logical = allocated = files = 0
for base in roots:
    for path in [base, *base.rglob('*')]:
        s = path.lstat()
        key = (s.st_dev, s.st_ino)
        if key in seen:
            continue
        seen.add(key)
        allocated += s.st_blocks * 512
        if path.is_file():
            logical += s.st_size
            files += 1
print(json.dumps(dict(files=files,release_logical_bytes=logical,
                      release_allocated_bytes=allocated,
                      volume_free_bytes=shutil.disk_usage(workspace).free),indent=2))
