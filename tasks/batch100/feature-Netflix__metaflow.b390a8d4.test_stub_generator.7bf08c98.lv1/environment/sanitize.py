import json,shutil,tarfile,os
from pathlib import Path
root=Path('/testbed')
if root.exists():shutil.rmtree(root)
root.mkdir()
with tarfile.open('/tmp/source.tar.gz') as t:
 for m in t.getmembers():
  parts=Path(m.name).parts
  if len(parts)>1:
   m.name=str(Path(*parts[1:]));t.extract(m,root,filter='data')
with tarfile.open('/tmp/overlay.tar.gz') as t:t.extractall(root,filter='data')
for rel in json.loads(Path('/tmp/delete.json').read_text()):(root/rel).unlink(missing_ok=True)
for p in sorted(root.rglob('*'),key=lambda p:len(p.parts),reverse=True):
 if any(x in {'.git','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','.venv','node_modules'} for x in p.relative_to(root).parts):
  shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink(missing_ok=True)
for p in [root,*root.rglob('*')]:
 if not p.is_symlink():os.chown(p,1000,1000)
for rel in ['/tests','/solution','/root/.cache']:
 p=Path(rel)
 if p.exists():shutil.rmtree(p)
for rel in ['/tmp/overlay.tar.gz','/tmp/delete.json','/tmp/sanitize.py']:Path(rel).unlink(missing_ok=True)

import site
for _base in site.getsitepackages():
 for _target in (Path(_base)/'metaflow', Path(_base)/'metaflow.py'):
  if _target.exists():
   shutil.rmtree(_target) if _target.is_dir() else _target.unlink()
