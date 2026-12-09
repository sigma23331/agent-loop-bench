import importlib.util,json,shutil,site
try:
 import importlib.metadata as distribution_metadata
 if not hasattr(distribution_metadata, "packages_distributions"):
  raise ImportError
except ImportError:
 import importlib_metadata as distribution_metadata
from pathlib import Path
spec=json.loads(Path('/tmp/target-modules.json').read_text())
for name in ['/workspace','/tests','/solution','/root/.cache']:
 p=Path(name)
 if p.exists():shutil.rmtree(p)
# Official dependency images sometimes contain the target distribution itself.
# Remove only its top-level module/package and distribution metadata.
distributions=distribution_metadata.packages_distributions()
for module in spec:
 for root in site.getsitepackages():
  for p in [Path(root)/module,Path(root)/(module+'.py')]:
   if p.exists():shutil.rmtree(p) if p.is_dir() else p.unlink()
 for name in distributions.get(module,[]):
  try:
   d=distribution_metadata.distribution(name)
   for f in d.files or []:
    parts=Path(str(f)).parts
    if parts and (parts[0].endswith('.dist-info') or parts[0].endswith('.egg-info')):
     p=Path(d.locate_file(parts[0]))
     if p.exists():shutil.rmtree(p) if p.is_dir() else p.unlink()
     break
  except distribution_metadata.PackageNotFoundError:pass
Path('/workspace').mkdir();Path('/tmp/home').mkdir(exist_ok=True)
import os
os.chown('/workspace',1000,1000);os.chown('/tmp/home',1000,1000)
for module in spec:assert importlib.util.find_spec(module) is None,'Target implementation still importable: '+module
Path('/tmp/target-modules.json').unlink();Path('/tmp/sanitize.py').unlink()
