"""Summarize a smoke run using recorder events and raw verifier scores."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


FIELDS = (
    "task_id", "harness", "harness_version", "model_id", "budget",
    "model_calls", "stop_reason", "reward", "elapsed_seconds",
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def write_text(path, content):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(content)
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def harness_version(trajectory, trial):
    for version in (
        (trajectory.get("agent") or {}).get("version"),
        (trial.get("agent_info") or {}).get("version"),
    ):
        if isinstance(version, str) and re.fullmatch(r"v?\d+\.\d+\.\d+(?:[-+][\w.-]+)?", version):
            return version
    return None


def elapsed_seconds(trial, record):
    if trial.get("started_at") and trial.get("finished_at"):
        start = datetime.fromisoformat(trial["started_at"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(trial["finished_at"].replace("Z", "+00:00"))
        return round((end - start).total_seconds(), 2)
    return record.get("elapsed_seconds")


def summarize_case(root, plan):
    directory = root / plan["directory"]
    record = read_json(directory / "run.json")
    log = directory / "requests.jsonl"
    events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.is_file() else []
    forwards = [item for item in events if item["event"] == "forwarded" and item["generation"]]
    blocked = [item for item in events if item["event"] == "blocked"]
    forwarded_ids = {item["request_id"] for item in events if item["event"] in {
        "forwarded", "upstream_response", "upstream_error", "stream_error", "finished",
    }}
    blocked_upstream = any(item["request_id"] in forwarded_ids for item in blocked)
    upstream_failures = [item for item in events if item["event"] == "upstream_error"]
    upstream_http_errors = [item["status"] for item in events if item["event"] == "upstream_response" and item["status"] >= 400]

    results = list((directory / "jobs" / "trial").glob("*/result.json"))
    if len(results) > 1:
        raise ValueError(f"Expected at most one Harbor trial in {directory}")
    trial = read_json(results[0]) if results else {}
    trajectory = {}
    first_assertion = None
    reward = None
    if results:
        trial_dir = results[0].parent
        trajectory = read_json(trial_dir / "agent" / "trajectory.json")
        stdout = trial_dir / "verifier/test-stdout.txt"
        if stdout.is_file():
            first_assertion = next((line for line in stdout.read_text(errors="replace").splitlines()
                                    if line.startswith(("FAIL", "ERROR"))), None)
        reward_path = trial_dir / "verifier" / "reward.txt"
        if reward_path.is_file():
            reward = float(reward_path.read_text(encoding="utf-8").strip())

    exception_type = (trial.get("exception_info") or {}).get("exception_type")
    status = record.get("status", "not_run")
    budget = plan["budget"]
    budget_valid = (budget is None or len(forwards) <= budget) and not blocked_upstream
    models = sorted({item["model"] for item in forwards if item.get("model")})
    if not budget_valid:
        reason = "budget_violation"
    elif any(item.get("model") != plan["model_id"] for item in forwards):
        reason = "model_mismatch"
    elif status == "environment_preparation_failed":
        reason = status
    elif record.get("agent_timeout_sec") and exception_type == "AgentTimeoutError":
        reason = exception_type
    elif blocked:
        reason = "budget_exhausted"
    elif status != "finished":
        reason = status
    elif exception_type:
        reason = exception_type
    elif record.get("harbor_exit_code"):
        reason = "harbor_error"
    elif not trial:
        reason = "missing_trial"
    elif reward is None:
        reason = "missing_reward"
    elif not forwards:
        reason = "no_model_calls"
    else:
        reason = "completed"

    events_by_name = {item["event"]: item for item in events}
    stopped = events_by_name.get("gateway_stopped")
    after_stop = (sum(e["event"] == "forwarded" and e["time"] > stopped["time"] for e in events)
                  if stopped else None)
    verified = events_by_name.get("agent_quiesced")
    verification = events_by_name.get("verification_start")
    missing_reason = None
    if reward is None:
        if status == "environment_preparation_failed":
            missing_reason = record.get("error", status)
        elif record.get("agent_timeout_sec") and not events_by_name.get("container_image_verified"):
            missing_reason = "environment_or_agent_setup_failed"
        elif record.get("agent_timeout_sec") and not verified:
            missing_reason = "agent_quiescence_unconfirmed"
        else:
            missing_reason = exception_type or reason
    steps = trajectory.get("steps", [])
    return {
        "task_id": plan["task_id"],
        "harness": plan["harness"],
        "harness_version": harness_version(trajectory, trial),
        "model_id": plan["model_id"],
        "budget": plan["budget"],
        "model_calls": len(forwards) if log.is_file() else None,
        "stop_reason": reason,
        "reward": reward,
        "elapsed_seconds": elapsed_seconds(trial, record),
        "diagnostics": {
            "directory": plan["directory"],
            "harbor_exception": exception_type,
            "agent_timeout_sec": record.get("agent_timeout_sec"),
            "wall_clock_timeout": exception_type == "AgentTimeoutError"
                                  or (stopped is not None and stopped["reason"] == "deadline"),
            "missing_reward_reason": missing_reason,
            "first_assertion": first_assertion,
            "image_id": events_by_name.get("container_image_verified", {}).get("image_id"),
            "task_version": plan.get("preflight", {}).get("version"),
            "task_digest": plan.get("preflight", {}).get("task_digest"),
            "trial_path": str(trial_dir.relative_to(root)) if results else None,
            "gateway_stop_reason": stopped["reason"] if stopped else None,
            "forwarded_after_stop": after_stop,
            "agent_quiesced_before_verification": bool(verified and verification
                                                        and verified["time"] <= verification["time"]),
            "blocked_requests": len(blocked),
            "first_blocked_request_id": blocked[0]["request_id"] if blocked else None,
            "blocked_reached_upstream": blocked_upstream,
            "upstream_connection_errors": len(upstream_failures),
            "upstream_http_errors": upstream_http_errors,
            "stream_errors": sum(item["event"] == "stream_error" for item in events),
            "identical_forwarded_repeats": sum(item.get("identical_attempt", 0) > 1 for item in forwards),
            "identical_blocked_repeats": sum(item.get("identical_attempt", 0) > 1 for item in blocked),
            "tool_results": sum(len((step.get("observation") or {}).get("results") or []) for step in steps) if trajectory else None,
            "forwarded_models": models,
        },
    }


def summarize(root):
    metadata = read_json(root / "metadata.json")
    if "runs" not in metadata:
        raise ValueError(f"No smoke run metadata found at {root}")
    rows = [summarize_case(root, plan) for plan in metadata["runs"]]
    write_json(root / "summary.json", rows)
    lines = ["| " + " | ".join(FIELDS) + " |", "| " + " | ".join(["---"] * len(FIELDS)) + " |"]
    for row in rows:
        row = dict(row)
        if row["budget"] is None:
            row["budget"] = "unlimited"
        values = ["—" if row[field] is None else str(row[field]).replace("|", "\\|") for field in FIELDS]
        lines.append("| " + " | ".join(values) + " |")
    write_text(root / "summary.md", "\n".join(lines) + "\n")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    summarize(args.run_dir)
    print(args.run_dir / "summary.md")


if __name__ == "__main__":
    main()
