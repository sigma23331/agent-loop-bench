import os, shutil
from pathlib import Path
root = Path('/testbed')
skip = {'.git', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.venv', 'node_modules'}
for p in sorted(root.rglob('*'), key=lambda p: len(p.parts), reverse=True):
    if p.name in skip or p.suffix in ('.pyc', '.pyo'):
        shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink(missing_ok=True)
for name in ('/root/.cache', '/tests', '/solution'):
    p = Path(name)
    if p.exists(): shutil.rmtree(p)
os.chmod(root, 0o777)
for p in root.rglob('*'):
    os.chown(p, 1000, 1000)
