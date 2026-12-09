import json, os, shutil, subprocess, tarfile
from pathlib import Path
spec=json.loads(Path('/tmp/harbor-build-spec.json').read_text());root=Path(spec['workspace'])
if spec['source_kind'] in ('empty','archive'):
    if root.exists(): shutil.rmtree(root)
    root.mkdir(parents=True)
if spec['source_kind']=='archive':
    with tarfile.open('/tmp/harbor-source.tar.gz') as t:
        for m in t.getmembers():
            parts=Path(m.name).parts
            assert not Path(m.name).is_absolute() and '..' not in parts
            if len(parts)>1:
                m.name=str(Path(*parts[1:]));t.extract(m,root)
if spec['apply_mask']:
    with tarfile.open('/tmp/harbor-overlay.tar.gz') as t: t.extractall(root)
for rel in spec['remove_f2p']: (root/rel).unlink(missing_ok=True)
skip={'.git','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','.venv','node_modules'}
for p in sorted(root.rglob('*'),key=lambda p:len(p.parts),reverse=True):
    if any(x in skip for x in p.relative_to(root).parts) or p.suffix in ('.pyc','.pyo'):
        shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink(missing_ok=True)
for name in ('/root/.cache','/tests','/solution','/app'):
    p=Path(name)
    if p.exists() and p!=root: shutil.rmtree(p)
if spec['family']=='packaging':
    d=Path('/opt/pytest-proj/.venv/lib/python3.10/site-packages')
    for p in list(d.glob('packaging'))+list(d.glob('packaging-*.dist-info')): shutil.rmtree(p)
os.chmod(root,0o777)
for p in root.rglob('*'): os.chown(p,1000,1000)
for name in ('/tmp/harbor-source.tar.gz','/tmp/harbor-overlay.tar.gz','/tmp/harbor-build-spec.json','/tmp/harbor-sanitize.py'): Path(name).unlink(missing_ok=True)
