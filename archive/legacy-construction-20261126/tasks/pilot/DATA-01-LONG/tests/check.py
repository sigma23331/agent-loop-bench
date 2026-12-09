import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import traceback


APP = Path("/app/jobforge")
FIXTURES = Path("/fixtures/data01")
WORKER = Path(__file__).with_name("worker.py").resolve()
STAMP = 1700000000000000000


class BehaviorFailure(Exception):
    """The submission did not meet a required behavior."""


def equal(label, actual, expected):
    if actual != expected:
        raise BehaviorFailure(f"{label}: expected {expected!r}, got {actual!r}")


def job(name, deps=(), inputs=(), action=("literal", "x")):
    return dict(name=name, deps=list(deps), inputs=list(inputs),
                argv=[sys.executable, str(WORKER), *action])


class Workflow:
    def __init__(self, folder):
        self.root = folder / "work with spaces"
        self.root.mkdir()
        self.spec = self.root / "workflow.json"
        self.state = folder / "state with spaces"
        self.log = folder / "calls.log"

    def define(self, *jobs):
        self.spec.write_text(json.dumps({"jobs": jobs}), encoding="utf-8")

    def write(self, name, data, stamp=STAMP):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        os.utime(path, ns=(stamp, stamp))
        return path

    def output(self, name, expected):
        path = self.state / "out" / f"{name}.txt"
        data = path.read_bytes() if path.is_file() else None
        equal(f"output {name}", data, expected)

    def run(self, calls, status=0, failed=None, state=None):
        previous = self.calls()
        command = [str(APP), "run", "--spec", str(self.spec), "--state-dir", str(state or self.state)]
        environment = dict(os.environ, FIXTURE_LOG=str(self.log))
        try:
            with subprocess.Popen(command, cwd="/", env=environment, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  start_new_session=True) as process:
                try:
                    _, stderr = process.communicate(timeout=4)
                except subprocess.TimeoutExpired as exc:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.communicate(timeout=2)
                    raise BehaviorFailure("jobforge exceeded the per-invocation timeout") from exc
                finally:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
        except (FileNotFoundError, PermissionError, OSError) as exc:
            raise BehaviorFailure(f"cannot launch jobforge: {exc}") from exc
        diagnostic = stderr.decode(errors="replace").strip()
        equal(f"exit status (stderr={diagnostic[:400]!r})", process.returncode, status)
        equal("actual job calls", self.calls(), previous + list(calls))
        if failed and failed not in diagnostic:
            raise BehaviorFailure(f"stderr must name failed job {failed!r}: {diagnostic[:400]!r}")

    def calls(self):
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []


def public_demo(run):
    shutil.copytree(FIXTURES / "demo", run.root, dirs_exist_ok=True)
    run.run(["left", "right", "merge"])
    run.output("merge", b"L1\nR1\n")
    run.state = run.state.with_name("recovery state")
    run.write("inputs/right.txt", b"FAIL\n")
    run.run(["left", "right"], 1, "right")
    run.output("left", b"L1\n")
    run.output("merge", None)
    run.write("inputs/right.txt", b"R1\n")
    run.run(["right", "merge"])
    run.output("merge", b"L1\nR1\n")
    run.write("inputs/left.txt", b"L22\n", STAMP + 10**10)
    run.run(["left", "merge"])
    run.output("merge", b"L22\nR1\n")
    run.run([])
    run.output("merge", b"L22\nR1\n")


def spec_validation(run):
    run.define()
    run.run([])
    good = job("valid")
    run.define(good)
    run.run(["valid"])
    bad_jobs = [
        (good, job("ring_a", ["ring_b"]), job("ring_b", ["ring_a"])),
        (good, job("missing_dep", ["ghost"])),
        (good, job("self_dep", ["self_dep"])),
        (good, job("repeat_dep", ["valid", "valid"])),
        (good, good),
        (good, job("missing_input", inputs=["missing.txt"])),
        (good, job("escape", inputs=["../outside"])),
        (good, {"name": "incomplete"}),
        (good, dict(job("extra"), unknown=0)),
        (good, job("9invalid")),
        (good, dict(job("type"), deps=42)),
        (good, dict(job("args"), argv=["relative"])),
    ]
    for jobs in bad_jobs:
        run.define(*jobs)
        run.run([], 2)
        run.output("valid", b"x")
    run.spec.write_text("{", encoding="utf-8")
    run.run([], 2)
    run.output("valid", b"x")


def order_and_isolation(run):
    run.define(job("z", action=("literal", "")),
               job("b", ["A"], action=("join", "A")),
               job("A", action=("literal", "two words")))
    run.run(["A", "b", "z"])
    run.output("b", b"two words")
    run.output("z", b"")
    other = run.state.with_name("other state")
    run.run(["A", "b", "z"], state=other)
    equal("independent state output", (other / "out/b.txt").read_bytes(), b"two words")
    run.run([])


def rollback(run):
    run.write("source file", b"okay")
    run.define(job("a", action=("literal", "stable")),
               job("b", inputs=["source file"], action=("copy", "source file")),
               job("c", ["a", "b"], action=("join", "a", "b")))
    run.run(["a", "b", "c"])
    run.output("c", b"stableokay")
    for failure in (b"fail", b"skip"):
        run.write("source file", failure, STAMP + 10**10)
        run.run(["b"], 1, "b")
        run.output("a", b"stable")
        run.write("source file", b"okay")
        run.run(["b", "c"])
        run.output("c", b"stableokay")


def launch_error(run):
    executable = run.write("launch script", b'#!/bin/sh\nprintf launch > "$JF_OUTPUT"\n')
    run.define(job("a"), dict(job("b"), argv=[str(executable)]),
               job("c", ["a", "b"], action=("join", "a", "b")))
    run.run(["a"], 1, "b")
    run.output("a", b"x")
    run.output("c", None)
    executable.chmod(0o755)
    run.run(["c"])
    run.output("c", b"xlaunch")


def source_bytes(run):
    run.write("source", b"one")
    run.define(job("root", inputs=["source"], action=("copy", "source")),
               job("sink", ["root"], action=("join", "root")), job("side"))
    run.run(["root", "side", "sink"])
    run.output("sink", b"one")
    run.write("source", b"two")
    run.run(["root", "sink"])
    run.output("sink", b"two")
    # Only the timestamp changes here.
    os.utime(run.root / "source", ns=(STAMP + 10**10, STAMP + 10**10))
    run.run([])
    run.output("sink", b"two")


def missing_output(run):
    run.define(job("leaf"), job("end", ["leaf"], action=("join", "leaf")), job("side"))
    run.run(["leaf", "end", "side"])
    (run.state / "out/leaf.txt").unlink()
    run.run(["leaf", "end"])
    run.output("end", b"x")


def across_processes(run):
    run.write("source", b"start")
    run.define(job("d", ["c"], action=("join", "c")), job("z", action=("literal", "side")),
               job("c", ["a"], action=("join", "a")),
               job("b", ["a"], action=("gated", "fault", "a")),
               job("a", inputs=["source"], action=("literal", "constant")))
    run.run(["a", "b", "c", "d", "z"])
    run.output("d", b"constant")
    run.write("source", b"changed", STAMP + 10**10)
    fault = run.write("fault", b"on")
    run.run(["a", "b"], 1, "b")
    run.output("a", b"constant")
    fault.unlink()
    run.run(["b", "c", "d"])
    run.output("d", b"constant")
    run.output("z", b"side")
    run.run([])


CHECKS = {
    "PUBLIC_continuous_demo": public_demo,
    "R1_spec_validation": spec_validation,
    "R2_order_argv_state_isolation": order_and_isolation,
    "R3_rollback_after_failure": rollback,
    "R3_command_launch_failure": launch_error,
    "R4_source_bytes": source_bytes,
    "R4_missing_output": missing_output,
    "R4_cross_process_invalidation": across_processes,
}


def main():
    required = (FIXTURES / "demo/workflow.json", FIXTURES / "demo/inputs/left.txt",
                FIXTURES / "demo/inputs/right.txt", FIXTURES / "worker", WORKER)
    for path in required:
        if not path.is_file():
            raise RuntimeError(f"missing verifier fixture: {path}")
    if not os.access(FIXTURES / "worker", os.X_OK):
        raise RuntimeError("public fixture worker is not executable")
    if not APP.is_file() or not os.access(APP, os.X_OK):
        print(f"FAIL ENTRY: missing executable submission {APP}")
        return 1
    print("PASS ENTRY")

    failures = 0
    for name, check in CHECKS.items():
        with tempfile.TemporaryDirectory(prefix="jobforge-check-") as temporary:
            try:
                check(Workflow(Path(temporary)))
            except BehaviorFailure as exc:
                print(f"FAIL {name}: {exc}")
                failures += 1
            else:
                print(f"PASS {name}")
    return int(bool(failures))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"ERROR verifier_environment: {exc}", file=sys.stderr)
        traceback.print_exc()
        sys.exit(2)
