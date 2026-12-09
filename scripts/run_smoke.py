"""Run configured Harbor smoke trials with independent model budgets."""

import argparse
from datetime import datetime, timezone
from getpass import getpass
import os
from pathlib import Path
import re
from secrets import token_urlsafe
import subprocess
import sys
import tempfile
import threading
import time

import yaml

from scripts.compress_agent_logs import compress_completed_logs
from scripts.summarize_runs import summarize, write_json
from src.request_recorder import RecorderServer


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "configs" / "experiments" / "smoke.yaml"
HARNESSES = ("claude-code", "codex", "opencode")
GATEWAY_KEY_NAME = "AGENT_LOOP_GATEWAY_TOKEN"


def deepseek_api_key():
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if api_key:
        return api_key

    try:
        lines = (ROOT / ".env").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return None

    for line in lines:
        name, separator, value = line.partition("=")
        if separator and name.strip() == "DEEPSEEK_API_KEY" and value.strip():
            return value.strip()
    return None


def label(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value):
        raise ValueError(f"Invalid task or model identifier: {value!r}")
    return value


def read_plan(config_text):
    config = yaml.safe_load(config_text)
    if not isinstance(config, dict) or config.keys() != {"model_id", "tasks"}:
        raise ValueError("Expected model_id and tasks at the top level")
    model_id = label(config["model_id"])
    runs = []
    directories = set()
    for task in config["tasks"]:
        if not isinstance(task, dict) or task.keys() != {"id", "path", "runs"}:
            raise ValueError("Expected id, path and runs in each task")
        task_id = label(task["id"])
        path = (ROOT / task["path"]).resolve().relative_to(ROOT)
        if not (ROOT / path / "task.toml").is_file():
            raise ValueError(f"Invalid Harbor task directory: {path}")
        for run in task["runs"]:
            if not isinstance(run, dict) or run.keys() != {"harness", "budgets"}:
                raise ValueError("Expected harness and budgets in each run entry")
            harness = run["harness"]
            if harness not in HARNESSES:
                raise ValueError(f"Unsupported harness: {harness}")
            for budget in run["budgets"]:
                if type(budget) is not int or budget < 0:
                    raise ValueError(f"Budget must be a nonnegative integer: {budget!r}")
                directory = f"{task_id}/{harness}/b{budget}"
                if directory in directories:
                    raise ValueError(f"Duplicate trial: {directory}")
                directories.add(directory)
                runs.append({"task_id": task_id, "path": str(path), "harness": harness,
                             "model_id": model_id, "budget": budget, "directory": directory})
    return runs


def harbor_command(case, jobs_dir, gateway_url, gateway_token):
    harness = case["harness"]
    model = case["model_id"]
    env = os.environ.copy()
    for name in (
        "DEEPSEEK_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE",
        "CODEX_API_KEY", "CODEX_AUTH_JSON_PATH", "CODEX_FORCE_AUTH_JSON",
        "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
        "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_FORCE_OAUTH", "CLAUDE_CODE_USE_BEDROCK",
    ):
        env.pop(name, None)

    if harness == "claude-code":
        env.update(ANTHROPIC_BASE_URL=gateway_url + "/anthropic", ANTHROPIC_AUTH_TOKEN=gateway_token,
                   CLAUDE_CODE_SUBAGENT_MODEL=model)
        options = []
    elif harness == "codex":
        env.update(OPENAI_BASE_URL=gateway_url, OPENAI_API_KEY=gateway_token)
        options = ["--ak", "web_search=disabled"]
    else:
        model = "deepseek/" + model
        env[GATEWAY_KEY_NAME] = gateway_token
        options = ["--base-url", gateway_url, "--api-format", "openai_chat_completions",
                   "--api-key-name", GATEWAY_KEY_NAME]

    return [
        "harbor", "run", "-p", case["path"], "-a", harness, "-m", model,
        "--n-attempts", "1", "--max-retries", "0", "--jobs-dir", str(jobs_dir),
        "--job-name", "trial", *options,
    ], env


def run_case(root, case, api_key):
    directory = root / case["directory"]
    directory.mkdir(parents=True)
    record_file = directory / "run.json"
    record = {"status": "running"}
    write_json(record_file, record)
    started = time.monotonic()
    gateway_token = token_urlsafe(32)
    try:
        with (directory / "requests.jsonl").open("x", encoding="utf-8") as log:
            with RecorderServer(("127.0.0.1", 0), api_key, log, budget=case["budget"],
                                client_token=gateway_token) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    gateway_url = f"http://host.docker.internal:{server.server_port}"
                    command, env = harbor_command(case, directory / "jobs", gateway_url, gateway_token)
                    record["harbor_exit_code"] = subprocess.run(command, env=env, cwd=ROOT).returncode
                finally:
                    server.shutdown()
                    thread.join()
        compress_completed_logs(directory / "jobs")
        record["status"] = "finished"
    except KeyboardInterrupt:
        record["status"] = "interrupted"
        raise
    except OSError as error:
        record.update(status="runner_error", error=type(error).__name__)
        print(f"Runner error for {case['directory']}: {type(error).__name__}", file=sys.stderr)
    finally:
        record["elapsed_seconds"] = round(time.monotonic() - started, 2)
        write_json(record_file, record)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--task", action="append", help="Run only this task ID, repeatable")
    parser.add_argument("--harness", choices=HARNESSES, action="append", help="Repeatable")
    parser.add_argument("--budget", action="append", type=int, help="Select a configured budget, repeatable")
    parser.add_argument("--list", action="store_true", help="Print the selected trials without running")
    args = parser.parse_args()
    try:
        config_text = args.config.read_text(encoding="utf-8")
        cases = [case for case in read_plan(config_text)
                 if (not args.task or case["task_id"] in args.task)
                 and (not args.harness or case["harness"] in args.harness)
                 and (not args.budget or case["budget"] in args.budget)]
    except (OSError, ValueError, TypeError, AttributeError, KeyError, yaml.YAMLError) as error:
        parser.error(f"Invalid experiment configuration: {error}")
    if not cases:
        parser.error("No configured trials match the selection")
    if args.list:
        for case in cases:
            print(f"{case['directory']}  {case['model_id']}")
        return 0

    try:
        harbor_version = subprocess.check_output(["harbor", "--version"], text=True).strip()
        docker_server = subprocess.check_output([
            "docker", "info", "--format", "{{.ServerVersion}} {{.OSType}}/{{.Architecture}}",
        ], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        parser.error("Run requires Harbor on PATH and an accessible Docker daemon")
    try:
        api_key = deepseek_api_key()
    except (OSError, UnicodeError):
        parser.error("Cannot read the project .env as UTF-8")
    if not api_key and sys.stdin.isatty():
        api_key = getpass("DeepSeek API key: ")
    if not api_key:
        parser.error("DEEPSEEK_API_KEY is required")

    runs_dir = ROOT / "runs"
    runs_dir.mkdir(exist_ok=True)
    now = datetime.now(timezone.utc)
    root = Path(tempfile.mkdtemp(prefix=now.strftime("%Y%m%dT%H%M%SZ-"), dir=runs_dir))
    (root / "config.yaml").write_text(config_text, encoding="utf-8")
    write_json(root / "metadata.json", {"started_at": now.isoformat(), "harbor_version": harbor_version,
                                       "docker_server": docker_server, "runs": cases})
    print(f"Run directory: {root}", flush=True)
    interrupted = False
    try:
        for index, case in enumerate(cases, start=1):
            print(f"[{index}/{len(cases)}] {case['directory']}", flush=True)
            run_case(root, case, api_key)
    except KeyboardInterrupt:
        interrupted = True
    finally:
        rows = summarize(root)
        print(f"Summary: {root / 'summary.md'}", flush=True)
    if interrupted:
        return 130
    return int(any(row["stop_reason"] not in {"completed", "budget_exhausted"}
                   or row["reward"] is None for row in rows))


if __name__ == "__main__":
    sys.exit(main())
