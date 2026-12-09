"""Package reviewed rows of the official DeNovoSWE dataset without task execution."""
import argparse
from fnmatch import fnmatch
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile


HERE = Path(__file__).resolve().parent
DATA_REVISION = "287448712ca9669feff3c128631de15a9de9ede9"
HARNESS_REVISION = "2c3fd84b9c705fed318af762eee2b23b57a9b5d1"
SOURCE_FILE = "denovoswe_public.jsonl"
SKIP_FIELDS = ("bug_b_overrides_agent_code", "test_binary_files", "test_binary_archive_b64",
               "failed_ptp", "extract_error", "submodule_uninitialized", "test_submodule_paths")


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def normalized(name):
    return re.sub(r"[-_.]+", "-", name.casefold().rstrip("/").rsplit("/", 1)[-1])


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def source_rows(path):
    offset = 0
    with path.open("rb") as source:
        for line, data in enumerate(source, 1):
            try:
                record = json.loads(data)
            except json.JSONDecodeError:
                if source.read(1):
                    raise
                break
            yield line, offset, data, record
            offset += len(data)


def old_and_training(training_dir, old_index):
    held_out = json.loads(old_index.read_text())["tasks"]
    training = [json.loads(line) for batch in sorted(training_dir.glob("batch-??.jsonl"))
                for line in batch.read_text().splitlines()]
    assert len(training) == 1000 and len(held_out) == 100
    rows = training + held_out
    ids = {row[key].casefold() for row in rows for key in ("task_id", "instance_id") if row.get(key)}
    repositories = {normalized(row[key]) for row in rows
                    for key in ("repo", "repository", "repository_group", "repository_family") if row.get(key)}
    patch_hashes = {row["test_patch_sha256"] for row in training if row.get("test_patch_sha256")}
    return training, (ids, repositories, patch_hashes)


def exclusion(row, aliases):
    ids, repositories, patches = aliases
    identifier = row["instance_id"]
    if identifier.casefold() in ids or normalized(row["repo"]) in repositories:
        return "repo_or_instance_overlap"
    if fingerprint(row["test_patch"].encode()) in patches:
        return "training_test_patch_overlap"
    if any(row.get(field) for field in SKIP_FIELDS):
        return "binary_fixture_or_evaluator_special_case"
    if not row["document"].strip() or not row["import_names"] or not row["passed_ptp"]:
        return "missing_document_import_or_tests"
    if not row["pypi_name"] or len(set(row["passed_ptp"])) != len(row["passed_ptp"]):
        return "missing_distribution_or_repeated_test_ids"
    if not re.fullmatch(r"/workspace/[A-Za-z0-9_.+-]+", row["workdir"]):
        return "nonstandard_workspace"
    if not re.fullmatch(r"[a-f0-9]{40}", row["parent_commit"]):
        return "missing_base_commit"
    if not row["test_patch"].startswith("diff --git "):
        return "missing_unified_test_patch"
    if len(re.findall(r"^diff --git ", row["test_patch"], re.M)) != len(re.findall(r"^new file mode 100(?:644|755)$", row["test_patch"], re.M)):
        return "patch_contains_non_additions"
    return None


def trusted_archive(patch, row, output):
    expected_files = set(row["test_files"])
    assert expected_files
    package_names = {normalized(name.split(".")[0]) for name in row["import_names"]}
    test_directories = {"test", "tests", "testsuite", "testsuites", "testing", "test_suite"}
    expected_test_sources = {node.split("::", 1)[0] for node in row["passed_ptp"]}
    for filename in expected_files:
        parts = PurePosixPath(filename).parts
        assert parts and filename.isprintable() and "\\" not in filename
        assert not filename.startswith("/") and ".." not in parts and ".git" not in parts
        assert PurePosixPath(filename).as_posix() == filename
        stem = PurePosixPath(parts[0]).stem
        if normalized(stem) in package_names:
            dedicated_test_package = len(parts) > 1 and parts[0].lower().startswith("test_")
            in_test_directory = dedicated_test_package or any(
                part.lower() in test_directories for part in parts[1:-1]
            )
            explicit_test = filename in expected_test_sources and any(
                fnmatch(parts[-1].lower(), pattern) for pattern in ("test_*.py", "*_test.py", "*_tests.py")
            )
            assert in_test_directory or explicit_test, filename
        assert filename not in {"setup.py", "setup.cfg", "pyproject.toml"}, filename
    with tempfile.TemporaryDirectory(prefix="denovo-test-files-") as temp:
        root = Path(temp)
        subprocess.run(["git", "apply", "--whitespace=nowarn", "-"], input=patch, cwd=root, check=True)
        files = sorted(path for path in root.rglob("*") if path.is_file())
        actual_files = {path.relative_to(root).as_posix() for path in files}
        assert actual_files == expected_files, (actual_files - expected_files, expected_files - actual_files)
        node_files = {node.split("::", 1)[0] for node in row["passed_ptp"]}
        assert node_files <= actual_files, node_files - actual_files
        digests = {}
        with output.open("wb") as stream, gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as packed:
            with tarfile.open(fileobj=packed, mode="w", format=tarfile.PAX_FORMAT) as archive:
                for path in files:
                    relative = path.relative_to(root).as_posix()
                    item = archive.gettarinfo(path, relative)
                    assert item.isfile()
                    item.uid = item.gid = item.mtime = 0
                    item.uname = item.gname = ""
                    digests[relative] = fingerprint(path.read_bytes())
                    with path.open("rb") as content:
                        archive.addfile(item, content)
    return digests


def compose(image_id):
    return f"""services:
  main:
    platform: linux/amd64
    command: [sleep, infinity]
    network_mode: none
    user: '1000:1000'
    cap_drop: [ALL]
    cap_add: [CHOWN, FOWNER, DAC_OVERRIDE, SETUID, SETGID]
    security_opt: ['no-new-privileges:true']
    pids_limit: 512
    image: hb__d300-{image_id[:20]}:local
    build:
      network: none
      pull: false
"""


def build(root, row, line, offset, raw, review, digest, cloud_anchor):
    identifier = row["instance_id"]
    assert re.fullmatch(r"[A-Za-z0-9_.-]+", identifier)
    task_id = "denovo-" + identifier.lower()
    target = root / "denovo" / task_id
    target.mkdir(parents=True, exist_ok=True)
    environment = target / "environment"
    tests = target / "tests"
    environment.mkdir(exist_ok=True)
    tests.mkdir(exist_ok=True)
    pinned_image = "aweaiteam/denovoswe@" + digest
    assert re.fullmatch(r"sha256:[a-f0-9]{64}", digest)
    workdir = row["workdir"]
    patch = row["test_patch"].encode()
    document = row["document"].encode()
    (environment / "document.md").write_bytes(document)
    distributions = {row["pypi_name"]}
    assert all(re.fullmatch(r"[A-Za-z0-9_.-]+", name) for name in distributions)
    dump(environment / "environment.json", {
        "workspace": workdir, "parent_commit": row["parent_commit"],
        "distributions": sorted(distributions), "imports": row["import_names"],
    })
    for name in ["official-clean.sh", "sanitize.py"]:
        shutil.copyfile(HERE / name, environment / name)
    (environment / "Dockerfile").write_text(f"""FROM {pinned_image}
USER root
COPY official-clean.sh sanitize.py environment.json document.md /tmp/denovo-build/
RUN python -I /tmp/denovo-build/sanitize.py && rm -rf /tmp/denovo-build
ENV HOME=/home/benchmark PIP_NO_INDEX=1 PIP_NO_BUILD_ISOLATION=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR {workdir}
USER 1000:1000
""")
    (environment / "docker-compose.yaml").write_text(compose(digest[7:]))
    archive = tests / "original-tests.tar.gz"
    files = trusted_archive(patch, row, archive)
    dump(tests / "verifier-spec.json", {
        "workspace": workdir, "archive_sha256": fingerprint(archive.read_bytes()),
        "trusted_files": files, "passed_ptp": row["passed_ptp"],
    })
    for name in ["test.sh", "verify.py"]:
        shutil.copyfile(HERE / name, tests / name)
    (tests / "test.sh").chmod(0o755)
    (target / "instruction.md").write_text(f"""Implement the Python repository from scratch in `{workdir}` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

""" + row["document"] + "\n")
    (target / "task.toml").write_text(f"""schema_version = "1.4"
source = "DeNovoSWE/{identifier}"
artifacts = [{{source = "{workdir}", exclude = [".git", "__pycache__", "*.pyc", ".pytest_cache", ".venv", "*.egg-info"]}}]

[metadata]
batch = "batch300-static"
benchmark = "DeNovoSWE"

[agent]
timeout_sec = 3600
user = "1000:1000"

[verifier]
timeout_sec = 2400
environment_mode = "separate"
user = "root"

[environment]
build_timeout_sec = 900
cpus = 2
memory_mb = 4096
workdir = "{workdir}"
""")
    record = {
        **review, "task_id": task_id, "instance_id": identifier,
        "task_path": target.relative_to(root).as_posix(), "benchmark": "DeNovoSWE",
        "repository": f'{row["user"]}/{row["repo"]}', "task_form": "from_scratch",
        "source_file": SOURCE_FILE, "source_revision": DATA_REVISION, "source_line": line,
        "source_byte_offset": offset, "source_byte_length": len(raw), "source_row_sha256": fingerprint(raw),
        "document_sha256": fingerprint(document), "test_patch_sha256": fingerprint(patch),
        "upstream_image": row["image"], "base_image": pinned_image, "parent_commit": row["parent_commit"],
        "harness_revision": HARNESS_REVISION, "passed_ptp_count": len(row["passed_ptp"]),
        "anchor_source": cloud_anchor["task"], "original_license_spdx": row["license_spdx_id"],
        "verification_status": "static_only", "execution": "not_run",
    }
    dump(target / "preflight-case.json", {
        "task_id": task_id, "verifier_entrypoint": "/tests/test.sh",
        "environment_mode": "separate", "passed_ptp_count": len(row["passed_ptp"]),
        "reward_path": "/logs/verifier/reward.txt", "expected_range": [0.0, 1.0],
        "expected_empty_reward": 0.0, "expected_full_reward": 1.0,
        "scoring": "per-file official passed_ptp ID intersection; passed / original expected",
        "verification_status": "static_only", "execution": "not_run",
        "runtime_evidence": None,
    })
    dump(target / "provenance.json", record)
    return record


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--training", type=Path, required=True)
    parser.add_argument("--old-index", type=Path, required=True)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--reviews", type=Path)
    parser.add_argument("--manifests", type=Path)
    args = parser.parse_args()
    training, aliases = old_and_training(args.training, args.old_index)
    anchors = {row["task_id"]: row for row in training}
    if args.reviews is None:
        print(json.dumps([{ "line": line, "id": row["instance_id"], "reason": exclusion(row, aliases)}
                          for line, _, _, row in source_rows(args.dataset)]))
        return
    reviews = json.loads(args.reviews.read_text())
    images = json.loads(args.manifests.read_text())
    index = []
    repositories = set()
    for line, offset, raw, row in source_rows(args.dataset):
        identifier = row["instance_id"]
        if identifier not in reviews:
            continue
        assert exclusion(row, aliases) is None, (identifier, exclusion(row, aliases))
        repository = normalized(row["repo"])
        assert repository not in repositories
        repositories.add(repository)
        review = reviews[identifier]
        index.append(build(args.stage, row, line, offset, raw, review, images[identifier], anchors[review["anchor_id"]]))
    assert len(index) == len(reviews)
    dump(args.stage / "denovo-index.json", index)
    print(f"Packaged {len(index)} DeNovoSWE tasks")


if __name__ == "__main__":
    main()
