"""Validate the DeNovoSWE candidate pool using Harbor 0.26.0 without task execution."""
import argparse
import ast
from collections import Counter
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import re
import subprocess
import tarfile

from harbor.models.task.task import Task
from harbor.models.task.verifier_mode import resolve_verifier_environment_definition

from build import dump


def checked_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    harbor_version = version("harbor")
    assert harbor_version == "0.26.0"
    rows = json.loads((args.stage / "denovo-index.json").read_text())
    expected_dirs = {row["task_id"] for row in rows}
    assert {path.name for path in (args.stage / "denovo").iterdir() if path.is_dir()} == expected_dirs
    hashes = set()
    known_scripts = set()
    files_checked = 0
    test_files_checked = 0
    manifest_checks = []
    for row in rows:
        directory = args.stage / row["task_path"]
        task = Task(directory)
        assert task.config.verifier.environment_mode == "separate"
        definition = resolve_verifier_environment_definition(task.config, task.paths)
        assert definition and definition.directory.resolve() == (directory / "environment").resolve()
        assert json.loads((directory / "provenance.json").read_text()) == row
        case = json.loads((directory / "preflight-case.json").read_text())
        assert case["verification_status"] == "static_only" and case["runtime_evidence"] is None
        instruction_sha = checked_hash(directory / "instruction.md")
        assert instruction_sha not in hashes
        hashes.add(instruction_sha)
        dockerfile = (directory / "environment" / "Dockerfile").read_text()
        assert dockerfile.startswith(f'FROM {row["base_image"]}\n')
        assert re.search(r"@sha256:[a-f0-9]{64}", row["base_image"])
        assert checked_hash(directory / "environment" / "document.md") == row["document_sha256"]
        assert (directory / "environment" / "document.md").read_text() in task.instruction
        assert (directory / "tests" / "test.sh").stat().st_mode & 0o111
        archive = directory / "tests" / "original-tests.tar.gz"
        spec = json.loads((directory / "tests" / "verifier-spec.json").read_text())
        assert checked_hash(archive) == spec["archive_sha256"]
        with tarfile.open(archive, "r:gz") as trusted:
            archived = {item.name: hashlib.sha256(trusted.extractfile(item).read()).hexdigest()
                        for item in trusted.getmembers() if item.isfile()}
            assert archived == spec["trusted_files"] and len(trusted.getmembers()) == len(archived)
        assert len(spec["passed_ptp"]) == len(set(spec["passed_ptp"])) == row["passed_ptp_count"]
        assert {node.split("::", 1)[0] for node in spec["passed_ptp"]} <= archived.keys()
        test_files_checked += len(archived)
        checks = {}
        for file in sorted(directory.rglob("*")):
            assert not file.is_symlink()
            if not file.is_file():
                continue
            file_sha = checked_hash(file)
            checks[file.relative_to(directory).as_posix()] = file_sha
            files_checked += 1
            if file_sha not in known_scripts:
                if file.suffix == ".py":
                    ast.parse(file.read_text(), filename=str(file))
                elif file.suffix == ".sh":
                    subprocess.run(["bash", "-n", str(file)], check=True)
                known_scripts.add(file_sha)
        manifest_checks.append(dict(task_id=row["task_id"], task_inputs=checks))
    report = dict(harbor_version=harbor_version, task_count=len(rows), file_count=files_checked,
                  trusted_archive_file_count=test_files_checked,
                  difficulty=dict(Counter(row["difficulty"] for row in rows)),
                  builds_run=0, image_layers_downloaded=0, tests_run=0, model_runs=0,
                  manifest_checks=manifest_checks)
    dump(args.output, report)
    print(json.dumps({key: value for key, value in report.items() if key != "manifest_checks"}))


if __name__ == "__main__":
    main()
