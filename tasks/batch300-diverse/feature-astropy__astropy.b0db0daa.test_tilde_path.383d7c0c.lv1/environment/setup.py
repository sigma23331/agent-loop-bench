from pathlib import Path, PurePosixPath
import hashlib
import json
import shutil
import sysconfig
import tarfile

root=Path('/testbed')
spec=json.loads(Path('/tmp/feature-start.json').read_text())
for rel, expected in spec['original_source_file_sha256'].items():
    target=root/rel
    if expected is None:
        assert not target.exists(), rel
    else:
        assert target.is_file() and not target.is_symlink(), rel
        assert hashlib.sha256(target.read_bytes()).hexdigest()==expected, rel
for rel in set(spec['mask_deleted_files']+spec['withheld_test_files']):
    (root/rel).unlink(missing_ok=True)
with tarfile.open('/tmp/feature-overlay.tar.gz') as tar:
    for member in tar.getmembers():
        path=PurePosixPath(member.name)
        assert member.isfile() and not path.is_absolute() and '..' not in path.parts
    tar.extractall(root)
# The official image retains a pristine checkout outside the worktree.
for prefix in [Path('/root/my_repo'),Path('/root/.cache'),Path('/root/setup_env.sh'),
               Path('/opt/miniconda3/pkgs'),root/'.git',root/'build',root/'dist']:
    if prefix.is_dir() and not prefix.is_symlink():
        shutil.rmtree(prefix)
    else:
        prefix.unlink(missing_ok=True)
# Avoid supplying unmasked Python source in a separately installed copy.
locations={Path(sysconfig.get_path(kind)) for kind in ('purelib','platlib')}
for package in spec['editable_packages']:
    destination=root/package
    for location in locations:
        duplicate=location/destination.name
        if duplicate.is_symlink():
            duplicate.unlink()
        elif duplicate.is_dir():
            for binary in duplicate.rglob('*.so'):
                target=destination/binary.relative_to(duplicate)
                if not target.exists() and target.parent.is_dir():
                    shutil.copy2(binary,target)
            shutil.rmtree(duplicate)
for path in root.rglob('*.pyc'):
    path.unlink()
for rel in spec['withheld_test_files']:
    assert not (root/rel).exists(), rel
for rel, digest in spec['masked_file_sha256'].items():
    assert hashlib.sha256((root/rel).read_bytes()).hexdigest()==digest, rel
