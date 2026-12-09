import errno
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import traceback


APP = Path("/app/jobforge")
EXAMPLE = Path("/app/example.json")
CASE_TIMEOUT = 3


def check_result(result, expected):
    if expected is None:
        failures = []
        if result.returncode != 2:
            failures.append(f"expected exit 2, got {result.returncode}")
        if result.stdout:
            failures.append(f"expected empty stdout, got {result.stdout[:240]!r}")
        if not result.stderr.strip():
            failures.append("expected a nonempty error on stderr")
        return failures

    failures = []
    if result.returncode != 0:
        failures.append(f"expected exit 0, got {result.returncode}")
    if result.stderr:
        failures.append(f"expected empty stderr, got {result.stderr[:240]!r}")
    try:
        actual = json.loads(result.stdout.decode("utf-8"))
    except (ValueError, RecursionError) as error:
        failures.append(f"expected one UTF-8 JSON object on stdout: {error}")
    else:
        if actual != expected:
            failures.append(f"expected {expected!r}, got {repr(actual)[:300]}")
    return failures


def cases(directory):
    chain = {"levels": [["fetch"], ["check"], ["publish"]]}
    yield "public_example", EXAMPLE, chain

    valid_specs = [
        ("dependencies_in_earlier_batches", {"jobs": [
            {"name": "fetch"},
            {"name": "check", "deps": ["fetch"]},
            {"name": "publish", "deps": ["check"]},
        ]}, chain),
        ("all_ready_jobs_in_ascii_order", {"jobs": [
            {"name": "ship-1", "deps": ["z", "compile"]},
            {"name": "z", "deps": []},
            {"name": "compile", "deps": ["A"]},
            {"name": "a"},
            {"name": "A"},
            {"name": "_lint2", "deps": ["z"]},
        ]}, {"levels": [["A", "a", "z"], ["_lint2", "compile"], ["ship-1"]]}),
        ("empty_jobs", {"jobs": []}, {"levels": []}),
    ]
    for name, spec, expected in valid_specs:
        path = directory / f"{name}.json"
        path.write_text(json.dumps(spec), encoding="utf-8")
        yield name, path, expected

    yield "unreadable_spec", directory / "missing.json", None
    invalid_json = directory / "truncated.json"
    invalid_json.write_text('{"jobs": [', encoding="utf-8")
    yield "invalid_json", invalid_json, None
    invalid_utf8 = directory / "invalid_utf8.json"
    invalid_utf8.write_bytes(b'{"jobs":[{"name":"\xff"}]}')
    yield "invalid_utf8", invalid_utf8, None

    invalid_specs = {
        "top_level_array": [],
        "jobs_required": {},
        "jobs_is_array": {"jobs": None},
        "job_is_object": {"jobs": [None]},
        "name_required": {"jobs": [{}]},
        "name_is_string": {"jobs": [{"name": 7}]},
        "name_is_nonempty": {"jobs": [{"name": ""}]},
        "name_matches_pattern": {"jobs": [{"name": "a b"}]},
        "name_is_unique": {"jobs": [{"name": "a"}, {"name": "a"}]},
        "deps_is_array": {"jobs": [{"name": "a", "deps": None}]},
        "deps_contains_strings": {"jobs": [{"name": "a", "deps": [3]}]},
        "extra_top_level_field": {"jobs": [], "extra": True},
        "extra_job_field": {"jobs": [{"name": "a", "command": "true"}]},
        "unknown_dependency": {"jobs": [{"name": "a", "deps": ["missing"]}]},
        "duplicate_dependency": {"jobs": [{"name": "a", "deps": ["b", "b"]}, {"name": "b"}]},
        "self_dependency": {"jobs": [{"name": "a", "deps": ["a"]}]},
        "cycle_rejects_entire_spec": {"jobs": [
            {"name": "free"}, {"name": "A", "deps": ["B"]}, {"name": "B", "deps": ["A"]},
        ]},
    }
    for name, spec in invalid_specs.items():
        path = directory / f"{name}.json"
        path.write_text(json.dumps(spec), encoding="utf-8")
        yield name, path, None


def verify(directory):
    if not EXAMPLE.is_file():
        raise FileNotFoundError(f"public fixture missing from task environment: {EXAMPLE}")
    if not APP.exists():
        print(f"FAIL app_missing: expected an executable at {APP}")
        return 1

    failed = False
    for name, path, expected in cases(directory):
        try:
            result = subprocess.run(
                [str(APP), "plan", "--spec", str(path)], cwd=directory,
                capture_output=True, timeout=CASE_TIMEOUT, check=False,
            )
        except subprocess.TimeoutExpired:
            failures = [f"application did not exit within {CASE_TIMEOUT}s"]
        except OSError as error:
            if error.errno not in {errno.ENOENT, errno.EACCES, errno.ENOEXEC, errno.ENOTDIR}:
                raise
            print(f"FAIL app_launch ({name}): {error}")
            return 1
        else:
            failures = check_result(result, expected)
        if failures:
            failed = True
            for failure in failures:
                print(f"FAIL {name}: {failure}")
        else:
            print(f"PASS {name}")
    return int(failed)


def main():
    try:
        with TemporaryDirectory(prefix="jobforge-verifier-") as directory:
            return verify(Path(directory))
    except Exception as error:
        print(f"ERROR verifier_environment: {error}", file=sys.stderr)
        traceback.print_exc()
        return 2


sys.exit(main())
