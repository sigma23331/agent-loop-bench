"""Run the pilot tasks with validated local Docker images and a phase gate."""

import argparse
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from scripts.compress_agent_logs import compress_completed_logs
from scripts.run_smoke import HARNESSES, ROOT, deepseek_api_key, harbor_command, label, read_plan
from scripts.summarize_runs import read_json, summarize, write_json
from src.pilot_boundary import install_boundary
from src.request_recorder import RecorderServer
from src.web_checkpoint import TASK_ID as STAGED_WEB, install_checkpoint

CONFIG = ROOT / "configs/experiments/pilot.yaml"
SINGLE_WEB = "Web-01-SINGLE"
FIXTURES = {
    SINGLE_WEB: {name: f"/fixtures/{name}" for name in ("neighborhoods.json", "legacy-report.json", "public.cjs")},
    STAGED_WEB: {"neighborhoods.json": "/fixtures/neighborhoods.json", "checkpoint.cjs": "/fixtures/checkpoint.cjs"},
    "Web-01": {"neighborhoods.json": "/fixtures/neighborhoods.json"},
    "Web-02": {"policies.json": "/fixtures/policies.json"},
    "Game-01": {"coloring.json": "/fixtures/coloring.json"},
    "Game-02": {"battles.json": "/fixtures/battles.json"},
    "API-01": {"companies.json": "/fixtures/companies.json"},
    "API-02": {"readings.json": "/fixtures/readings.json"},
    "API-TUSD-V3": {},
    "DATA-01": {"example.json": "/app/example.json"},
    "TUI-01": {"example.md": "/app/example.md"},
    "TUI-02": {"http_server.py": "/fixtures/http_server.py"},
}
PREFLIGHT = r"""
import hashlib, json, os, subprocess
from pathlib import Path
for path in ('/solution', '/tests'):
    assert not Path(path).exists() and not Path(path).is_symlink(), path
paths = {}
for directory in ('/app', '/fixtures'):
    for file in Path(directory).rglob('*'):
        assert not file.is_symlink(), file
        if file.is_file():
            paths[str(file)] = hashlib.sha256(file.read_bytes()).hexdigest()
        else:
            assert file.is_dir(), file
print(json.dumps({'files': paths, 'cwd': os.getcwd(),
                  'claude': subprocess.check_output(['claude','--version'], text=True).strip()}))
"""

BROWSER_TASKS = {STAGED_WEB, SINGLE_WEB, "Web-01", "Web-02", "Game-01", "Game-02"}
NODE_PREFLIGHT = r"""
const fs = require('node:fs');
const crypto = require('node:crypto');
const {execFileSync} = require('node:child_process');
const assert = require('node:assert/strict');
const files = {};
function verifyAbsent(path) {
    assert.equal(fs.lstatSync(path, {throwIfNoEntry: false}), undefined, path);
}
function scan(directory) {
    for (const entry of fs.readdirSync(directory, {withFileTypes: true})) {
        const path = directory + '/' + entry.name;
        if (entry.isDirectory()) scan(path);
        else {
            assert.ok(entry.isFile(), path);
            files[path] = crypto.createHash('sha256').update(fs.readFileSync(path)).digest('hex');
        }
    }
}
for (const path of ['/solution', '/tests']) verifyAbsent(path);
for (const path of ['/app', '/fixtures']) {
    assert.ok(fs.lstatSync(path).isDirectory(), path);
    scan(path);
}
console.log(JSON.stringify({files, cwd: process.cwd(),
    claude: execFileSync('claude', ['--version'], {encoding: 'utf8'}).trim(),
    chromium: execFileSync('chromium', ['--version'], {encoding: 'utf8'}).trim(),
    playwright: require('/opt/web-verifier/node_modules/playwright-core/package.json').version}));
"""


def docker(*args):
    return subprocess.check_output(["docker", *map(str, args)], text=True, stderr=subprocess.PIPE)


def task_files(task):
    from harbor.models.job.lock import Packager

    return {
        "task_digest": "sha256:" + Packager.compute_content_hash(task)[0],
        "version": tomllib.loads((task / "task.toml").read_text())["version"],
        "files": {str(f.relative_to(task)): hashlib.sha256(f.read_bytes()).hexdigest()
                  for f in sorted(task.rglob("*")) if f.is_file()},
    }


def pipeline_digest():
    paths = ("scripts/run_pilot.py", "scripts/validate_pilot.py", "scripts/summarize_runs.py",
             "scripts/run_smoke.py", "scripts/compress_agent_logs.py", "src/pilot_boundary.py", "src/request_recorder.py", "src/web_checkpoint.py")
    return {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}


def preflight(case):
    task = ROOT / case["path"]
    environment = task / "environment"
    task_id = case["task_id"]
    fixture_map = FIXTURES.get(task_id)
    if task_id in {"DATA-02", "DATA-01-LONG", "DATA-01-REVISION", "API-ABC-TIMBERLAKE-V2"}:
        fixture_map = {str(p.relative_to(environment)): "/fixtures/" + str(p.relative_to(environment / "fixtures"))
                       for p in (environment / "fixtures").rglob("*") if p.is_file()}
    expected = {dst: hashlib.sha256((environment / src).read_bytes()).hexdigest()
                for src, dst in fixture_map.items()}
    source = case.get("image") or f"agent-loop-bench-{task_id.lower()}-preflight"
    image = docker("image", "inspect", "--format", "{{.Id}}", source + ":latest").strip()
    browser = task_id in BROWSER_TASKS
    interpreter = ("node", "-e", NODE_PREFLIGHT) if browser else ("python3", "-c", PREFLIGHT)
    details = json.loads(docker("run", "--rm", "--pull=never", "--network=none", image,
                                *interpreter))
    contract = {"files": expected, "cwd": "/app", "claude": "2.1.329 (Claude Code)"}
    if browser:
        if not details.get("chromium", "").startswith("Chromium "):
            raise ValueError("Expected a working Chromium binary")
        contract.update(chromium=details["chromium"], playwright="1.65.1")
    if details != contract:
        raise ValueError(f"Initial image differs from task contract: {details}")
    if case.get("image"):
        versions = docker("run", "--rm", "--pull=never", "--network=none", image,
                          "sh", "-c", "codex --version && opencode --version").splitlines()
        if versions != ["codex-cli 0.171.0", "1.19.6"]:
            raise ValueError(f"Unexpected cross-harness versions: {versions}")
        details["codex"] = "0.171.0"
        details["opencode"] = "1.19.6"
    snapshot = task_files(task)
    return {"image_id": image, "source_image": source, "initial_environment": details, **snapshot}


class FakeUpstream(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.server.requests += 1
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


def install_probe(gateway, token, probe_mode, use_node):
    from harbor.agents.nop import NopAgent

    async def run(self, instruction, environment, context):
        # The detached child repeatedly writes after the desired final submission.
        # A pause before its first write gives the quiescence check a real boundary.
        payload = """
import subprocess, sys, urllib.request, urllib.error
from pathlib import Path
Path('/app/submission').write_text('stable')
subprocess.Popen([sys.executable,'-c',
    "import time; from pathlib import Path; time.sleep(2.7); Path('/app/submission').write_text('late')"],
    start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(2):
    request = urllib.request.Request(sys.argv[1]+'/anthropic/v1/messages',
        b'{"model":"deepseek-flash"}', {'X-Api-Key':sys.argv[2]})
    try:
        with urllib.request.urlopen(request, timeout=2) as response:
            print(response.status)
    except urllib.error.HTTPError as exc:
        print(exc.code)
if sys.argv[3] == 'timeout':
    import time
    time.sleep(10)
"""
        if use_node:
            payload = """
const fs = require('node:fs');
const {spawn} = require('node:child_process');
const [gateway, token, mode] = process.argv.slice(1);
fs.writeFileSync('/app/submission', 'stable');
spawn(process.execPath, ['-e', "setTimeout(() => require('node:fs').writeFileSync('/app/submission', 'late'), 2700)"],
    {detached: true, stdio: 'ignore'}).unref();
(async () => {
    for (let i = 0; i < 2; i++) {
        const response = await fetch(gateway + '/anthropic/v1/messages', {
            method: 'POST', headers: {'X-Api-Key': token},
            body: JSON.stringify({model: 'deepseek-flash'}), signal: AbortSignal.timeout(2000),
        });
        console.log(response.status);
    }
    if (mode === 'timeout') await new Promise(resolve => setTimeout(resolve, 10000));
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        interpreter = ("node", "-e") if use_node else ("python3", "-c")
        command = shlex.join([*interpreter, payload, gateway, token, probe_mode])
        result = await environment.exec(command)
        if result.return_code:
            raise RuntimeError(result.stderr)

    NopAgent.run = run


def run_worker(directory, case, mode, agent_seconds):
    from harbor.cli.main import app

    record_file = directory / "run.json"
    directory.mkdir(parents=True, exist_ok=True)
    record = {"status": "environment_preparation_failed", "agent_timeout_sec": agent_seconds}
    started = time.monotonic()
    try:
        image = case["preflight"]["image_id"]
        stamp = task_files(ROOT / case["path"])
        if stamp["task_digest"] != case["preflight"]["task_digest"]:
            raise ValueError("Task content changed after preflight")
        if docker("image", "inspect", "--format", "{{.Id}}", image).strip() != image:
            raise ValueError("Image ID mismatch")
        tag = "agent-loop-pilot-lock:" + image.removeprefix("sha256:")
        docker("image", "tag", image, tag)
        compose = directory / "image.compose.yaml"
        compose.write_text(
            f"services:\n  main:\n    build: !reset null\n    image: {tag}\n"
            "    pull_policy: never\n    command: ['sleep', 'infinity']\n"
        )
        use_node = "chromium" in case["preflight"]["initial_environment"]
        probe = mode.startswith("probe-")
        fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeUpstream) if probe else None
        if fake:
            fake.requests = 0
            fake_thread = threading.Thread(target=fake.serve_forever)
            fake_thread.start()
        try:
            options = {"upstream": f"http://127.0.0.1:{fake.server_port}"} if fake else {}
            token = uuid4().hex
            key = deepseek_api_key() if mode == "model" else "no-model-control"
            if not key:
                raise ValueError("DEEPSEEK_API_KEY is required")
            with (directory / "requests.jsonl").open("x") as log:
                with RecorderServer(("127.0.0.1", 0), key, log, budget=case["budget"],
                                    client_token=token, gated=True, **options) as recorder:
                    thread = threading.Thread(target=recorder.serve_forever)
                    thread.start()
                    try:
                        url = f"http://host.docker.internal:{recorder.server_port}"
                        command, env = harbor_command(case, directory / "jobs", url, token)
                        if mode != "model":
                            command[command.index("-a") + 1] = "nop" if probe else mode
                            del command[command.index("-m"):command.index("-m") + 2]
                        if probe:
                            install_probe(url, token, mode.removeprefix("probe-"), use_node)
                        os.environ.clear()
                        os.environ.update(env)
                        task_timeout = tomllib.loads((ROOT / case["path"] / "task.toml").read_text())["agent"]["timeout_sec"]
                        command += ["--agent-timeout-multiplier", str(agent_seconds / task_timeout),
                                    "--extra-docker-compose", str(compose)]
                        def late_request():
                            late = Request(f"http://127.0.0.1:{recorder.server_port}/anthropic/v1/messages",
                                           b'{"model":"deepseek-flash"}', {"X-Api-Key": token})
                            try:
                                with urlopen(late, timeout=3) as response:
                                    record["late_request_status"] = response.status
                            except HTTPError as exc:
                                record["late_request_status"] = exc.code

                        install_boundary(image, recorder, late_request if probe else None,
                                         use_node=use_node)
                        if mode == "model" and case["task_id"] == STAGED_WEB:
                            install_checkpoint(ROOT / case["path"], directory, recorder)
                        record["status"] = "running"
                        try:
                            code = app(args=command[1:], prog_name="harbor", standalone_mode=False)
                            record["harbor_exit_code"] = code or 0
                        finally:
                            recorder.stop("harbor_finished")
                        if probe:
                            record["fake_upstream_requests"] = fake.requests
                        record["status"] = "finished"
                    finally:
                        recorder.shutdown()
                        thread.join()
        finally:
            if fake:
                fake.shutdown()
                fake_thread.join()
                fake.server_close()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        record["error"] = (exc.stderr or str(exc)) if isinstance(exc, subprocess.CalledProcessError) else str(exc)
        print(record["error"], file=sys.stderr)
    finally:
        record["elapsed_seconds"] = round(time.monotonic() - started, 2)
        write_json(record_file, record)


def launch(directory, case, mode, seconds):
    directory.mkdir(parents=True, exist_ok=True)
    spec = directory / "case.json"
    write_json(spec, {"case": case, "mode": mode, "agent_seconds": seconds})
    with (directory / "console.log").open("x") as log:
        code = subprocess.run([sys.executable, "-m", "scripts.run_pilot", "--worker", str(spec)],
                              cwd=ROOT, stdout=log, stderr=subprocess.STDOUT).returncode
    compress_completed_logs(directory / "jobs")
    if code:
        print(f"{case['task_id']} {mode}: worker exited {code}; see {directory / 'console.log'}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--config", type=Path, default=CONFIG, help="Active task registry (old pilots are archived)")
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--task", action="append")
    budget_options = parser.add_mutually_exclusive_group()
    budget_options.add_argument("--budget", type=int)
    budget_options.add_argument("--unlimited", action="store_true", help="Disable the model call cap")
    parser.add_argument("--agent-seconds", type=int, default=480)
    parser.add_argument("--run-group", type=label, help="Place generated trials under runs/NAME")
    parser.add_argument("--attempts", type=int, default=1)
    parser.add_argument("--harness", choices=HARNESSES)
    parser.add_argument("--cross-harness-image", action="store_true")
    parser.add_argument("--validated", type=Path)
    parser.add_argument("--validate", action="store_true")
    args = parser.parse_args()
    if args.worker:
        spec = read_json(args.worker)
        run_worker(args.worker.parent, spec["case"], spec["mode"], spec["agent_seconds"])
        return
    text = args.config.read_text()
    cases = [case for case in read_plan(text) if not args.task or case["task_id"] in args.task]
    if not cases:
        if args.list:
            print("No active pilot tasks. Register validated tasks in configs/experiments/pilot.yaml.")
            return
        parser.error("No active matching task; old pilots are archived")
    if args.agent_seconds < 1 or args.attempts < 1 or (args.budget is not None and args.budget < 0):
        parser.error("Expected positive timeout and attempts, and a nonnegative budget")
    if args.cross_harness_image and {case["task_id"] for case in cases} != {"Web-01"}:
        parser.error("The cross-harness image is pinned for Web-01 only")
    if args.harness in {"codex", "opencode"} and not args.cross_harness_image:
        parser.error("Select the preinstalled cross-harness image")
    if args.cross_harness_image:
        for case in cases:
            case["image"] = "agent-loop-bench-web-01-cross-harness"
    for case in cases:
        case["harness"] = args.harness or case["harness"]
        if args.unlimited:
            case["budget"] = None
        elif args.budget is not None:
            case["budget"] = args.budget
        budget_label = "unlimited" if case["budget"] is None else f"b{case['budget']}"
        case["directory"] = f"{case['task_id']}/{case['harness']}/{budget_label}"
    if args.attempts > 1:
        if args.validate:
            parser.error("Control validation uses one copy of each task")
        cases = [dict(case, directory=f"{case['directory']}/attempt-{i}")
                 for case in cases for i in range(1, args.attempts + 1)]
    if args.list:
        for case in cases:
            print(f"{case['directory']} {case['model_id']} agent_timeout_sec={args.agent_seconds}")
        return
    if args.validate == bool(args.validated):
        parser.error("Select --validate or provide --validated with the successful validation directory")
    import importlib.metadata
    harbor_version = importlib.metadata.version("harbor")
    if harbor_version != "0.26.0":
        parser.error(f"Phase boundary requires Harbor 0.26.0, installed {harbor_version}")
    now = datetime.now(timezone.utc)
    runs_dir = ROOT / "runs"
    if args.run_group:
        runs_dir = runs_dir / args.run_group
    runs_dir.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix=now.strftime("%Y%m%dT%H%M%SZ-pilot-fixed-"), dir=runs_dir))
    print(f"Run directory: {root}", flush=True)
    (root / "config.yaml").write_text(text)
    metadata = {"started_at": now.isoformat(), "harbor_version": harbor_version,
                "docker_server": docker("info", "--format", "{{.ServerVersion}} {{.OSType}}/{{.Architecture}}").strip(),
                "agent_timeout_sec": args.agent_seconds, "pipeline": pipeline_digest(), "runs": cases}
    valid = read_json(args.validated / "validation.json") if args.validated else {}
    if args.validated and (not valid.get("passed") or valid.get("pipeline") != metadata["pipeline"]):
        parser.error("Current pipeline requires a passing validation receipt")
    for case in cases:
        try:
            case["preflight"] = preflight(case)
            if args.validated and valid["images"].get(case["task_id"]) != case["preflight"]:
                raise ValueError("Image or task changed since no-model validation")
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            case["preflight_error"] = exc.stderr if isinstance(exc, subprocess.CalledProcessError) else str(exc)
    write_json(root / "metadata.json", metadata)
    if args.validate:
        from scripts.validate_pilot import validate
        return int(not validate(root, cases))
    for case in cases:
        directory = root / case["directory"]
        print(f"{case['task_id']}: {directory}", flush=True)
        if case.get("preflight_error"):
            directory.mkdir(parents=True)
            write_json(directory / "run.json", {"status": "environment_preparation_failed",
                                                "error": case["preflight_error"], "agent_timeout_sec": args.agent_seconds})
        else:
            launch(directory, case, "model", args.agent_seconds)
        summarize(root)
    return int(any(row["reward"] is None for row in summarize(root)))


if __name__ == "__main__":
    sys.exit(main())
