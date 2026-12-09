"""Fail the image build if the official installation bypasses /testbed."""
import importlib.machinery
import importlib.util
from pathlib import Path
import sys

module = sys.argv[1]
expected = Path('/testbed').resolve()


def under_source(path):
    return path == expected or expected in path.parents


found = importlib.util.find_spec(module)
if not found or not found.origin or not under_source(Path(found.origin).resolve()):
    raise SystemExit(f'{module} must resolve to the frozen /testbed source, got {found}')
locations = {Path(path).resolve() for path in sys.path if path and Path(path).is_dir()}
locations.update(Path('/opt/miniconda3/lib').glob('python*/site-packages'))
for location in locations:
    if under_source(location):
        continue
    alternative = importlib.machinery.PathFinder.find_spec(module, [str(location)])
    if alternative and alternative.origin and not under_source(Path(alternative.origin).resolve()):
        raise SystemExit(f'{module} also exists outside /testbed at {alternative.origin}')
