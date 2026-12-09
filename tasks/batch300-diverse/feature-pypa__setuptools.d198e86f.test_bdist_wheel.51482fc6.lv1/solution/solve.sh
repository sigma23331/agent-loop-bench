#!/bin/bash
set -euo pipefail
tar xzf /solution/reference.tar.gz -C /testbed
/opt/miniconda3/envs/testbed/bin/python - <<'REFERENCE_PY'
from pathlib import Path
import hashlib,json
root=Path('/testbed')
cfg=json.loads(Path('/solution/reference.json').read_text())
for rel in cfg['remove']:
    (root/rel).unlink(missing_ok=True)
for rel,digest in cfg['files'].items():
    assert hashlib.sha256((root/rel).read_bytes()).hexdigest()==digest, rel
REFERENCE_PY
