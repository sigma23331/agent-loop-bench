"""Resolve the two DVC release dependency declarations from the sealed wheelhouse."""
from importlib import metadata
from pathlib import Path
import subprocess
import sys

from packaging.requirements import Requirement
try:
    import tomllib
except ImportError:
    import tomli as tomllib


def main():
    source = Path('/testbed/pyproject.toml')
    with source.open('rb') as handle:
        declares = tomllib.load(handle)['project']['dependencies']
    expected = {'dvc-data', 'scmrepo'}
    packages = [Requirement(value) for value in declares]
    packages = [item for item in packages if item.name.casefold() in expected]
    if len(packages) != len(expected) or {item.name.casefold() for item in packages} != expected:
        raise ValueError('The submitted project must declare both release dependencies')
    if any(item.url or item.extras or item.marker or not item.specifier for item in packages):
        raise ValueError('Release dependencies must be plain distribution version constraints')
    versions = {item.name: metadata.version(item.name) for item in packages}
    print('Installed release dependencies:', versions, flush=True)
    if any(versions[item.name] not in item.specifier for item in packages):
        subprocess.run(
            [sys.executable, '-m', 'pip', '--isolated', 'install', '--no-index', '--find-links',
             '/opt/dvc-release-wheels', *[str(item) for item in packages]],
            check=True, timeout=120,
        )


if __name__ == '__main__':
    main()
