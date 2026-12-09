"""Retain build configuration and fail closed if target imports survive cleaning."""
import importlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


KEEP = {
    "setup.py", "setup.cfg", "pyproject.toml", "Pipfile", "Pipfile.lock",
    "poetry.lock", "pdm.lock", "uv.lock", "MANIFEST.in", "pytest.ini",
    "tox.ini", ".python-version", ".gitignore", ".gitattributes",
}


def keep_file(path):
    name = path.name.lower()
    return (
        path.name in KEEP or name.startswith(("license", "licence"))
        or (name.startswith("requirements") and name.endswith(".txt"))
    )


def create_clean_git_baseline(root):
    git = ["git", "-c", "core.hooksPath=/dev/null", "-c", "init.templateDir=",
           "-c", "user.name=DeNovoSWE-Clean", "-c", "user.email=clean@denovoswe.local"]
    subprocess.run([*git, "init", "--quiet"], cwd=root, check=True)
    subprocess.run([*git, "add", "-A"], cwd=root, check=True)
    subprocess.run([*git, "commit", "--quiet", "--allow-empty", "-m", "Clean DeNovoSWE baseline"],
                   cwd=root, check=True)
    trusted_git = Path("/opt/denovo-clean.git")
    if trusted_git.exists():
        raise RuntimeError("Reserved clean baseline path already exists")
    shutil.copytree(root / ".git", trusted_git)


def main():
    inputs = Path("/tmp/denovo-build")
    spec = json.loads((inputs / "environment.json").read_text())
    root = Path(spec["workspace"])
    children = set(Path("/workspace").iterdir())
    if not root.is_dir() or root.is_symlink() or children - {root}:
        raise RuntimeError("The pinned image contains unexpected workspace entries")
    subprocess.run(["git", "-c", f"safe.directory={root}", "checkout", "--detach",
                    "--force", spec["parent_commit"]], cwd=root, check=True)
    subprocess.run(["bash", str(inputs / "official-clean.sh"), str(root)], check=True)
    with tempfile.TemporaryDirectory(dir="/tmp") as scratch:
        for path in root.iterdir():
            if path.is_file() and not path.is_symlink() and keep_file(path):
                shutil.copy2(path, Path(scratch) / path.name)
        shutil.rmtree(root)
        root.mkdir()
        for path in Path(scratch).iterdir():
            shutil.move(str(path), root / path.name)
    shutil.copyfile(inputs / "document.md", root / "README.md")
    create_clean_git_baseline(root)
    for name in spec["distributions"]:
        subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", name], cwd="/tmp", check=True)
    importlib.invalidate_caches()
    for module in spec["imports"]:
        try:
            installed = importlib.util.find_spec(module)
        except ModuleNotFoundError:
            continue
        if installed is not None:
            raise RuntimeError(f"Target import survived cleanup: {module}")
    subprocess.run(["mkdir", "-p", "/home/benchmark"], check=True)
    subprocess.run(["chown", "-R", "1000:1000", str(root), "/home/benchmark"], check=True)
    with open("/home/benchmark/installed-requirements.txt", "w") as inventory:
        subprocess.run([sys.executable, "-m", "pip", "freeze"], cwd="/tmp", stdout=inventory, check=True)


if __name__ == "__main__":
    main()
