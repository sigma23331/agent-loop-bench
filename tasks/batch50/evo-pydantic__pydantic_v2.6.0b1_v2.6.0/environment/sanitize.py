import tarfile,shutil,os
from pathlib import Path
root=Path('/testbed')
if root.exists():shutil.rmtree(root)
root.mkdir()
with tarfile.open('/tmp/source.tar.gz') as t:
 for m in t.getmembers():
  parts=Path(m.name).parts
  if len(parts)>1:
   m.name=str(Path(*parts[1:]));t.extract(m,root,filter='data')
for p in [root,*root.rglob('*')]:
 if not p.is_symlink():os.chown(p,1000,1000)
for rel in ['/tests','/solution','/root/.cache']:
 p=Path(rel)
 if p.exists():shutil.rmtree(p)
for rel in ['/tmp/source.tar.gz','/tmp/sanitize.py']:Path(rel).unlink(missing_ok=True)

# batch50-global-target-isolation-v1
import site
for _base in site.getsitepackages():
 for _p in [Path(_base)/'pydantic',Path(_base)/'pydantic.py']:
  if _p.exists():shutil.rmtree(_p) if _p.is_dir() else _p.unlink()
