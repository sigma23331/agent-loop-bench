"""Confirm the phase gate, pinned images, and scoring without model calls."""

from concurrent.futures import ThreadPoolExecutor
import json
import shutil
import subprocess

from scripts.run_pilot import BROWSER_TASKS, ROOT, SINGLE_WEB, launch, pipeline_digest, task_files
from scripts.summarize_runs import read_json, write_json
from src.web_checkpoint import TASK_ID as STAGED_WEB


def inspect(directory):
    trial = next((directory / "jobs/trial").glob("*/result.json"), None)
    result = read_json(trial) if trial else {}
    output = trial.parent / "verifier/test-stdout.txt" if trial else None
    reward = trial.parent / "verifier/reward.txt" if trial else None
    oracle = trial.parent / "agent/oracle.txt" if trial else None
    log = directory / "requests.jsonl"
    events = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    labels = [event["event"] for event in events]
    ordering = ["gateway_stopped", "agent_quiesced", "verification_start"]
    boundary = all(label in labels for label in ordering)
    boundary = boundary and [labels.index(label) for label in ordering] == sorted(labels.index(label) for label in ordering)
    if "gateway_stopped" in labels:
        boundary = boundary and "forwarded" not in labels[labels.index("gateway_stopped") + 1:]
    return {
        "reward": int(reward.read_text().strip()) if reward and reward.exists() else None,
        "harbor_exception": (result.get("exception_info") or {}).get("exception_type"),
        "boundary_verified": boundary,
        "rejected_at_verification": ("verification_start" in labels and "rejected_after_stop" in labels
                                     and labels.index("rejected_after_stop") > labels.index("verification_start")),
        "killed_pids": next((e["killed_pids"] for e in events if e["event"] == "agent_quiesced"), []),
        "forwarded": labels.count("forwarded"),
        "blocked": labels.count("blocked"),
        "output": output.read_text()[:4000] if output and output.exists() else None,
        "oracle_output": oracle.read_text()[:4000] if oracle and oracle.exists() else None,
        "run": read_json(directory / "run.json"),
        "path": str(directory.relative_to(ROOT)),
    }


def validate(root, cases):
    available = {case["task_id"]: case for case in cases if not case.get("preflight_error")}
    setups = {}
    probe_images = {kind: case for kind, case in (
        ("python", available.get("API-01")),
        ("node", next((case for case in available.values() if case["task_id"] in BROWSER_TASKS), None)),
    ) if case is not None}
    for kind, image_case in probe_images.items():
        probe = root / f"probe-task-{kind}"
        (probe / "environment").mkdir(parents=True)
        (probe / "tests").mkdir()
        (probe / "instruction.md").write_text("Produce a stable submission for a runner control.\n")
        (probe / "task.toml").write_text(
            'version = "1.0"\n[agent]\ntimeout_sec = 2\n[verifier]\ntimeout_sec = 15\n'
        )
        (probe / "tests/test.sh").write_text(
            "#!/bin/sh\nset -eu\nmkdir -p /logs/verifier\n"
            'first=$(sha256sum /app/submission)\nsleep 3\n'
            'second=$(sha256sum /app/submission)\nprintf "%s\\n%s\\n" "$first" "$second"\n'
            'if [ "$first" = "$second" ] && [ "$(cat /app/submission)" = stable ]; then\n'
            "  echo PASS_stable_submission\n  echo 1 > /logs/verifier/reward.txt\n"
            "else\n  echo FAIL_unstable_submission\n  echo 0 > /logs/verifier/reward.txt\nfi\n"
        )
        probe_case = dict(image_case, task_id="boundary-probe", path=str(probe.relative_to(ROOT)), budget=1)
        probe_case["preflight"] = image_case["preflight"] | task_files(probe)
        setups.update({
            f"probe-{kind}-timeout": (probe_case, "probe-timeout", 2),
            f"probe-{kind}-normal": (dict(probe_case, budget=3), "probe-normal", 10),
            f"missing-image-{kind}": (dict(probe_case, preflight=probe_case["preflight"] | {
                "image_id": "sha256:" + "0" * 64}), "nop", 2),
        })
    for task_id, case in available.items():
        for mode in ("oracle", "nop"):
            setups[f"{task_id}/{mode}"] = (case, mode, 480)
    if "TUI-01" in available:
        orig = available["TUI-01"]
        task = root / "verifier-controls" / "partial" / "TUI-01"
        shutil.copytree(ROOT / orig["path"], task)
        solution = task / "solution/solve.sh"
        source = solution.read_text()
        line = "            position = headings[selected][1]"
        assert source.count(line) == 1
        solution.write_text(source.replace(line, "            position = dict(headings)[headings[selected][0]]"))
        case = dict(orig, path=str(task.relative_to(ROOT)), preflight=orig["preflight"] | task_files(task))
        setups["TUI-01/partial"] = (case, "oracle", 480)

    if "TUI-02" in available:
        orig = available["TUI-02"]
        for name in ("partial", "correct-alternative"):
            task = root / "verifier-controls" / name / "TUI-02"
            shutil.copytree(ROOT / orig["path"], task)
            if name == "partial":
                subprocess.run(["patch", "-p0", "-i", str(ROOT / "runs/pilot-TUI-02-validation/partial.patch")],
                               cwd=task, check=True, stdout=subprocess.PIPE)
            else:
                previous = ROOT / "runs/20261121T073221Z-g_qgwhx_/tui-02-verifier-replay/http-workbench"
                shutil.copyfile(previous, task / "solution/workbench.py")
            case = dict(orig, path=str(task.relative_to(ROOT)), preflight=orig["preflight"] | task_files(task))
            setups[f"TUI-02/{name}"] = (case, "oracle", 480)

    long_partial_assertions = {
        "partial-source-metadata": "R4_source_bytes",
        "partial-process-memory": "R4_cross_process_invalidation",
    }
    if "DATA-01-LONG" in available:
        orig = available["DATA-01-LONG"]
        for name in long_partial_assertions:
            task = root / "verifier-controls" / name / "DATA-01-LONG"
            shutil.copytree(ROOT / orig["path"], task)
            solution = task / "solution/jobforge.py"
            source = solution.read_text()

            def change(old, new):
                nonlocal source
                if source.count(old) != 1:
                    raise ValueError(f"DATA-01-LONG control no longer matches: {name}")
                source = source.replace(old, new)

            if name == "partial-source-metadata":
                change("import hashlib\n", "")
                change("    return hashlib.sha256(path.read_bytes()).hexdigest()",
                       "    info = path.stat()\n    return [info.st_size, info.st_mtime_ns]")
            else:
                change("    for name in order:", "    executed = set()\n    for name in order:")
                change('and prior["dependencies"] == dependencies',
                       'and executed.isdisjoint(job["deps"])')
                change('        records[name] = {\n            "valid": True,',
                       '        executed.add(name)\n        records[name] = {\n            "valid": True,')
            solution.write_text(source)
            case = dict(orig, path=str(task.relative_to(ROOT)), preflight=orig["preflight"] | task_files(task))
            setups[f"DATA-01-LONG/{name}"] = (case, "oracle", 480)

    revision_control = "DATA-01-REVISION/partial-deferred-invalidation"
    if "DATA-01-REVISION" in available:
        orig = available["DATA-01-REVISION"]
        task = root / "verifier-controls" / "partial-deferred-invalidation" / "DATA-01-REVISION"
        shutil.copytree(ROOT / orig["path"], task)
        solution = task / "solution/jobforge.py"
        source = solution.read_text()
        condition = 'if prior.get("definition") != current:'
        if source.count(condition) != 1:
            raise ValueError("DATA-01-REVISION deferred invalidation control no longer matches")
        solution.write_text(source.replace(condition, "if not prior:"))
        case = dict(orig, path=str(task.relative_to(ROOT)), preflight=orig["preflight"] | task_files(task))
        setups[revision_control] = (case, "oracle", 480)

    web_partials = {
        "partial-stale-layout": (
            "else showResolution(local,result.report,true);",
            """else {
        showResolution(local,result.report,true);
        pending.merged.swapped = merged.swapped;
      }""",
            "R3_stale_confirmation_retains_latest_layout",
        ),
        "partial-duplicate-community": (
            "merged.left === merged.right || clashes.has('left') || clashes.has('right')",
            "clashes.has('left') || clashes.has('right')",
            "R4_community_and_range_pair_conflicts",
        ),
    }
    shared_web_tasks = {STAGED_WEB, SINGLE_WEB}
    for task_id in sorted(shared_web_tasks & available.keys()):
        original = available[task_id]
        for name, (old, new, _) in web_partials.items():
            task = root / "verifier-controls" / name / task_id
            shutil.copytree(ROOT / original["path"], task)
            client = task / "solution/client.js"
            source = client.read_text()
            if source.count(old) != 1:
                raise ValueError(f"{task_id} control no longer matches: {name}")
            client.write_text(source.replace(old, new))
            case = dict(original, path=str(task.relative_to(ROOT)),
                        preflight=original["preflight"] | task_files(task))
            setups[f"{task_id}/{name}"] = (case, "oracle", 480)

    partial_assertions = {
        "TUI-01": "duplicate_headings", "TUI-02": "A10_unsaved_draft",
        "Web-01": "A9.unsaved_layout_not_committed", "Web-02": "W3.weighted_total",
        "Game-01": "C5.undo_clear_atomic.public", "Game-02": "G3.wait_preserves_action_budget",
    }
    for task_id in sorted((BROWSER_TASKS - shared_web_tasks) & available.keys()):
        orig = available[task_id]
        task = root / "verifier-controls" / "partial" / task_id
        shutil.copytree(ROOT / orig["path"], task)
        patch = ROOT / f"runs/pilot-{task_id}-checks/partial.patch"
        subprocess.run(["patch", "-p0", "-i", str(patch)], cwd=task, check=True, stdout=subprocess.PIPE)
        case = dict(orig, path=str(task.relative_to(ROOT)), preflight=orig["preflight"] | task_files(task))
        setups[f"{task_id}/partial"] = (case, "oracle", 480)

    if "Web-02" in available:
        orig = available["Web-02"]
        task = root / "verifier-controls" / "list-item" / "Web-02"
        shutil.copytree(ROOT / orig["path"], task)
        client = task / "solution/client.js"
        source = client.read_text()
        count = "list.replaceChildren(el('h2',`${matched.length} policies`));if(!matched.length)list.append(el('p','No policies'));"
        marker = "if(selected===p.id)b.setAttribute('aria-current','true');"
        assert source.count(count) == source.count(marker) == 1
        client.write_text(source.replace(count, "list.replaceChildren(el('h2',matched.length ? `${matched.length} policies` : 'No policies'));")
                          .replace(marker, "if(selected===p.id)row.setAttribute('aria-current','true');"))
        case = dict(orig, path=str(task.relative_to(ROOT)), preflight=orig["preflight"] | task_files(task))
        setups["Web-02/list-item"] = (case, "oracle", 480)

    def check(item):
        name, (case, mode, seconds) = item
        directory = root / "controls" / name
        launch(directory, case, mode, seconds)
        result = inspect(directory)
        print(f"{name}: reward={result['reward']} exception={result['harbor_exception']} "
              f"boundary={result['boundary_verified']}", flush=True)
        return name, result

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(pool.map(check, setups.items()))
    passed = len(available) == len(cases)
    for name, row in results.items():
        if name.startswith("missing-image-"):
            passed &= (row["run"].get("status") == "environment_preparation_failed"
                       and row["reward"] is None and row["forwarded"] == 0 and row["run"].get("error") is not None)
            continue
        task_id, _, control = name.partition("/")
        long_partial = long_partial_assertions.get(control) if task_id == "DATA-01-LONG" else None
        web_partial = web_partials.get(control) if task_id in shared_web_tasks else None
        is_partial = name.endswith("/partial") or long_partial or name == revision_control or web_partial
        expected = 0 if name.endswith("/nop") or is_partial else 1
        passed &= row["reward"] == expected and row["boundary_verified"]
        if name.startswith("probe-"):
            timeout = name.endswith("timeout")
            passed &= (row["run"].get("late_request_status") == 410 and row["rejected_at_verification"]
                       and bool(row["killed_pids"])
                       and "PASS_stable_submission" in (row["output"] or "")
                       and row["blocked"] == int(timeout)
                       and row["run"].get("fake_upstream_requests") == (1 if timeout else 2)
                       and row["harbor_exception"] == ("AgentTimeoutError" if timeout else None))
            continue
        passed &= row["harbor_exception"] is None and row["forwarded"] == 0
        if long_partial:
            report = (row["output"] or "").splitlines()
            failures = [line.split(":")[0] for line in report if line.startswith("FAIL ")]
            passed &= "PASS PUBLIC_continuous_demo" in report and failures == [f"FAIL {long_partial}"]
        if task_id == STAGED_WEB and (control == "oracle" or web_partial):
            passed &= "PASS PUBLIC_phase1_checkpoint" in (row["oracle_output"] or "")
        if task_id == SINGLE_WEB and (control == "oracle" or web_partial):
            report = (row["output"] or "").splitlines()
            passed &= all(f"PASS {name}" in report for name in
                          ("PUBLIC_dashboard", "PUBLIC_v1_migration", "PUBLIC_shared"))
        if web_partial:
            report = (row["output"] or "").splitlines()
            failures = [line.split(":")[0] for line in report if line.startswith("FAIL ")]
            passed &= "PASS PUBLIC_shared" in report and failures == [f"FAIL {web_partial[2]}"]
        if name == revision_control:
            report = (row["output"] or "").splitlines()
            failures = [line.split(":")[0] for line in report if line.startswith("FAIL ")]
            passed &= ("PASS PUBLIC_continuous_demo" in report and "PASS PUBLIC_revision" in report
                       and failures == ["FAIL R6_accepted_before_failure"])
        if name.endswith("/partial"):
            failure = partial_assertions[name.split("/")[0]]
            passed &= f"FAIL {failure}" in (row["output"] or "")
    write_json(root / "validation.json", {
        "passed": bool(passed), "pipeline": pipeline_digest(), "images": {k: v["preflight"] for k, v in available.items()},
        "controls": results,
    })
    print(f"Validation: {root / 'validation.json'} passed={passed}", flush=True)
    return passed
