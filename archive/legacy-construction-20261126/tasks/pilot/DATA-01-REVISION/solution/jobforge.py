#!/usr/bin/env python3
import argparse
import hashlib
import heapq
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


def string_list(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_workflow(spec):
    data = json.loads(spec.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.keys() != {"jobs"} or not isinstance(data["jobs"], list):
        raise ValueError("expected a JSON object with a jobs array")

    jobs = {}
    inputs = {}
    root = spec.parent.resolve()
    for job in data["jobs"]:
        if not isinstance(job, dict) or job.keys() != {"name", "deps", "inputs", "argv"}:
            raise ValueError("expected name, deps, inputs and argv in each job")
        name, deps, sources, argv = (job[key] for key in ("name", "deps", "inputs", "argv"))
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", name) or name in jobs:
            raise ValueError(f"invalid or duplicate job name: {name!r}")
        if not string_list(deps) or len(deps) != len(set(deps)) or name in deps:
            raise ValueError(f"invalid dependencies: {name}")
        if not string_list(argv) or not argv or not Path(argv[0]).is_absolute() or any("\x00" in arg for arg in argv):
            raise ValueError(f"invalid argv: {name}")
        if not string_list(sources):
            raise ValueError(f"invalid input list: {name}")
        inputs[name] = {}
        for relative in sources:
            if any(part in {"", ".", ".."} for part in relative.split("/")):
                raise ValueError(f"invalid input path: {relative!r}")
            source = root / relative
            if not source.resolve().is_relative_to(root) or not source.is_file():
                raise ValueError(f"input must be a file within the workflow: {relative!r}")
            inputs[name][relative] = fingerprint(source)
        jobs[name] = job

    order = order_jobs(jobs)
    return jobs, order, inputs


def order_jobs(jobs):
    pending = {}
    successors = {name: [] for name in jobs}
    for name, job in jobs.items():
        pending[name] = len(job["deps"])
        for dep in job["deps"]:
            if dep not in jobs:
                raise ValueError(f"unknown dependency of {name}: {dep}")
            successors[dep].append(name)

    ready = [name for name, count in pending.items() if count == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        name = heapq.heappop(ready)
        order.append(name)
        for dependent in successors[name]:
            pending[dependent] -= 1
            if pending[dependent] == 0:
                heapq.heappush(ready, dependent)
    if len(order) != len(jobs):
        raise ValueError("dependency cycle")
    return order


def regular_file(path):
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def save_state(path, records):
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps(records), encoding="utf-8")
    draft.replace(path)


def definition(job):
    return {
        "deps": sorted(set(job["deps"])),
        "inputs": sorted(set(job["inputs"])),
        "argv": job["argv"],
    }


def accept_revision(state, outputs, records, jobs):
    # Persist the new definitions, including invalidated jobs that are not
    # reached in this invocation, before executing any command.
    previous = records.copy()
    for name in records.keys() - jobs.keys():
        (outputs / f"{name}.txt").unlink(missing_ok=True)
        del records[name]
    for name, job in jobs.items():
        prior = records.get(name, {})
        current = definition(job)
        if prior.get("definition") != current:
            records[name] = {
                "valid": False,
                "generation": prior.get("generation", 0),
                "definition": current,
            }
    if records != previous:
        save_state(state, records)


def execute(root, state_dir, jobs, order, inputs):
    outputs = state_dir / "out"
    outputs.mkdir(parents=True, exist_ok=True)
    state = state_dir / "state.json"
    records = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}

    accept_revision(state, outputs, records, jobs)

    for name in order:
        job = jobs[name]
        output = outputs / f"{name}.txt"
        prior = records.get(name, {})
        dependencies = {dep: records[dep]["generation"] for dep in job["deps"]}
        if (
            prior.get("valid")
            and regular_file(output)
            and prior["inputs"] == inputs[name]
            and prior["dependencies"] == dependencies
            and prior["definition"] == definition(job)
        ):
            continue

        generation = prior.get("generation", 0)
        records[name] = {"valid": False, "generation": generation, "definition": definition(job)}
        save_state(state, records)
        env = dict(os.environ, JF_JOB=name, JF_OUTPUT=str(output), JF_OUTPUT_DIR=str(outputs))
        try:
            output.unlink(missing_ok=True)
            status = subprocess.run(job["argv"], cwd=root, env=env, check=False).returncode
            if status != 0:
                raise ValueError(f"command exited {status}")
            if not regular_file(output):
                raise ValueError("expected output file was not created")
        except (OSError, ValueError) as error:
            print(f"{name}: {error}", file=sys.stderr)
            return 1

        records[name] = {
            "valid": True,
            "generation": generation + 1,
            "definition": definition(job),
            "inputs": inputs[name],
            "dependencies": dependencies,
        }
        save_state(state, records)
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["run"])
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--state-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        if not args.spec.is_absolute() or not args.state_dir.is_absolute():
            raise ValueError("spec and state-dir must be absolute")
        jobs, order, inputs = load_workflow(args.spec)
    except (ValueError, OSError, RuntimeError) as error:
        print(f"invalid workflow: {error}", file=sys.stderr)
        return 2
    try:
        return execute(args.spec.parent, args.state_dir, jobs, order, inputs)
    except (ValueError, OSError) as error:
        print(f"state error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
