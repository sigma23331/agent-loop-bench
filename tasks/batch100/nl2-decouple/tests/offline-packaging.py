"""Confirm an empty-start image supports editable installation with zero network."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

with TemporaryDirectory(prefix='offline-packaging-') as path:
    root = Path(path)
    (root / 'batch100_packaging_probe.py').write_text('VALUE = True\n')
    (root / 'setup.py').write_text(
        'from setuptools import setup\n'
        'setup(name="batch100-packaging-probe", version="0.1", '
        'py_modules=["batch100_packaging_probe"])\n'
    )
    env = dict(os.environ, PIP_NO_INDEX='1', PIP_DISABLE_PIP_VERSION_CHECK='1')
    for style in ('setup.py', 'pyproject.toml'):
        if style == 'pyproject.toml':
            (root / style).write_text(
                '[build-system]\nrequires = ["setuptools", "wheel"]\n'
                'build-backend = "setuptools.build_meta"\n'
            )
        target = root / f'{style}.site'
        subprocess.run(
            [sys.executable, '-m', 'pip', 'install', '--use-pep517', '--no-deps',
             '--no-build-isolation', '--target', str(target), '-e', str(root)],
            check=True, env=env, timeout=90,
        )
        subprocess.run(
            [sys.executable, '-c',
             'import site, sys; site.addsitedir(sys.argv[1]); '
             'from batch100_packaging_probe import VALUE; assert VALUE', str(target)],
            check=True, cwd='/tmp', env=env, timeout=30,
        )
    print('BATCH100_OFFLINE_EDITABLE_OK', flush=True)
