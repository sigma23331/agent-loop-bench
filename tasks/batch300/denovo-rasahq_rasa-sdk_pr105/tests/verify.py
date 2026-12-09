"""Harbor adapter for the fixed DeNovoSWE passed_ptp evaluator."""
from collections import defaultdict
from fnmatch import fnmatch
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile


HERE = Path(__file__).resolve().parent
LOGS = Path("/logs/verifier")
TEST_DIRECTORIES = {"test", "tests", "testsuite", "testsuites", "testing", "test_suite"}
TEST_FILES = ("test_*.py", "*_test.py", "*_tests.py", "conftest.py", "check_*.py", "verify_*.py")


def remove(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def clean_agent_tests(root):
    for path in root.iterdir():
        if any(fnmatch(path.name.lower(), pattern) for pattern in TEST_FILES):
            if not path.is_dir() or path.is_symlink():
                remove(path)
    for dirname, directories, _ in os.walk(root, topdown=True, followlinks=False):
        for name in list(directories):
            if name.lower() in TEST_DIRECTORIES | {".pytest_cache", "__pycache__", ".git"}:
                remove(Path(dirname) / name)
                directories.remove(name)


def inject_tests(root, spec):
    archive = HERE / "original-tests.tar.gz"
    if sha256(archive.read_bytes()).hexdigest() != spec["archive_sha256"]:
        raise ValueError("Trusted archive digest mismatch")
    with tarfile.open(archive, "r:gz") as trusted:
        members = trusted.getmembers()
        if sorted(member.name for member in members) != sorted(spec["trusted_files"]):
            raise ValueError("Trusted archive members differ from manifest")
        for member in members:
            relative = PurePosixPath(member.name)
            if not member.isfile() or relative.is_absolute() or ".." in relative.parts:
                raise ValueError("Unsafe trusted archive path")
            path = root
            for part in relative.parts[:-1]:
                path = path / part
                if path.is_symlink() or (path.exists() and not path.is_dir()):
                    raise ValueError("Agent artifact obstructs a trusted test path")
                path.mkdir(exist_ok=True, mode=0o755)
            target = root / relative
            remove(target)
            contents = trusted.extractfile(member).read()
            if sha256(contents).hexdigest() != spec["trusted_files"][member.name]:
                raise ValueError("Trusted test file digest mismatch")
            target.write_bytes(contents)
            target.chmod(member.mode & 0o755)


def unprivileged():
    os.setgroups([])
    os.setgid(1000)
    os.setuid(1000)


def command(root, args, timeout, venv=None):
    env = os.environ.copy()
    if venv is not None:
        env["PATH"] = str(venv / "bin") + os.pathsep + env["PATH"]
    return subprocess.run(
        args, cwd=root, env=env, timeout=timeout, preexec_fn=unprivileged,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
    )


def score(root, spec):
    clean_agent_tests(root)
    if not any(path.is_file() for path in root.rglob("*.py") if path.name != "setup.py"):
        return 0.0, {"status": "empty_submission"}
    # Recreate only the image's fresh source-free baseline for SCM-based builds.
    clean_git = root / ".git"
    remove(clean_git)
    shutil.copytree("/opt/denovo-clean.git", clean_git)
    subprocess.run(["chown", "-R", "1000:1000", str(clean_git)], check=True)
    inject_tests(root, spec)
    with tempfile.TemporaryDirectory(prefix="denovo-verifier-", dir="/tmp") as scratch:
        os.chown(scratch, 1000, 1000)
        venv = Path(scratch) / "venv"
        setup = command(root, [sys.executable, "-I", "-m", "venv", "--system-site-packages", str(venv)], 120)
        if setup.returncode != 0:
            (LOGS / "install.log").write_text(setup.stdout)
            return 0.0, {"status": "isolated_python_setup_failed"}
        interpreter = str(venv / "bin/python")
        install = command(root, [interpreter, "-m", "pip", "install", "-e", "."], 300, venv)
        (LOGS / "install.log").write_text(install.stdout)
        if install.returncode != 0:
            return 0.0, {"status": "pip_install_failed"}
        groups = defaultdict(list)
        for test in spec["passed_ptp"]:
            groups[test.split("::", 1)[0]].append(test)
        passed = 0
        details = []
        for index, (path, expected) in enumerate(groups.items()):
            information = {"file": path, "expected": len(expected), "passed": 0}
            details.append(information)
            output = LOGS / f"pytest-{index:04d}.log"
            collect_args = [interpreter, "-m", "pytest", "--collect-only", "-q", "--no-header",
                            "-o", "addopts=", "--rootdir=.", path]
            try:
                collect = command(root, collect_args, 120, venv)
            except subprocess.TimeoutExpired:
                collect = None
                information["collection_status"] = "timeout"
            if collect is None:
                runnable = expected
            else:
                collected = {item.strip() for item in collect.stdout.splitlines()
                             if "::" in item and not item.strip().startswith(
                                 ("==", "ERROR", "WARNING", "INTERNALERROR", "<frozen"))}
                if not collected and collect.returncode != 0:
                    information["collection_status"] = "collection_failed"
                    runnable = expected
                else:
                    runnable = [node for node in expected if node in collected]
            information["missing"] = len(expected) - len(runnable)
            if not runnable:
                output.write_text(collect.stdout)
                continue
            try:
                xml_path = Path(scratch) / f"pytest-{index:04d}.xml"
                test_args = [interpreter, "-m", "pytest", "-vv", f"--junitxml={xml_path}",
                             "-o", "addopts=", "--rootdir=.", *runnable]
                result = command(root, test_args, 1800, venv)
            except subprocess.TimeoutExpired:
                information["status"] = "test_timeout"
                continue
            output.write_text(result.stdout)
            information["pytest_exit_code"] = result.returncode
            # The original evaluation keeps partial credit on ordinary test failures.
            # Always account requested IDs in the denominator, including collection loss.
            summary = [line for line in result.stdout.splitlines()
                       if re.search(r"\d+\s+(?:passed|failed|errors?|skipped|xfailed|xpassed)\b", line)]
            count = re.search(r"\b(\d+)\s+passed\b", summary[-1]) if summary else None
            if result.returncode in {0, 1, 2} and count:
                information["passed"] = min(int(count.group(1)), len(runnable))
                passed += information["passed"]
        expected = len(spec["passed_ptp"])
        return passed / expected, {
            "status": "scored", "passed": passed, "expected": expected, "files": details,
        }


def main():
    LOGS.mkdir(parents=True, exist_ok=True)
    (LOGS / "reward.txt").write_text("0\n")
    spec = json.loads((HERE / "verifier-spec.json").read_text())
    try:
        root = Path(spec["workspace"])
        if root.is_symlink() or not root.is_dir():
            raise ValueError("Submission workspace missing")
        os.chown(root, 1000, 1000)
        reward, report = score(root, spec)
    except Exception as error:
        reward = 0.0
        report = {"status": "verifier_error", "error": str(error)}
    (LOGS / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (LOGS / "reward.txt").write_text(f"{reward:.17g}\n")


if __name__ == "__main__":
    main()
