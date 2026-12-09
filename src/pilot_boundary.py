"""Fail-closed phase boundary for Harbor 0.26 single-step Docker trials."""

import asyncio
import json
import shlex
from datetime import datetime, timezone

# This runs inside a dedicated PID namespace. The container's idle PID 1 and
# this docker exec's ancestry are infrastructure, everything else is trial work.
QUIESCE = r"""
import json, os, signal, time
from pathlib import Path

def processes():
    live = {}
    for stat in Path('/proc').glob('[0-9]*/stat'):
        try:
            fields = stat.read_text().rsplit(')', 1)[1].split()
        except (FileNotFoundError, ProcessLookupError):
            continue
        if fields[0] not in ('Z', 'X'):
            live[int(stat.parent.name)] = int(fields[1])
    return live

pid = os.getpid()
live = processes()
keep = {1}
while pid and pid not in keep:
    keep.add(pid)
    pid = live.get(pid, 0)
killed = set()
deadline = time.monotonic() + 5
clean_samples = 0
while time.monotonic() < deadline:
    remaining = set(processes()) - keep
    if not remaining:
        clean_samples += 1
        if clean_samples == 2:
            print(json.dumps({'killed_pids': sorted(killed), 'live_agent_pids': []}))
            break
    else:
        clean_samples = 0
        for pid in sorted(remaining):
            try:
                os.kill(pid, signal.SIGKILL)
                killed.add(pid)
            except ProcessLookupError:
                pass
    time.sleep(0.05)
else:
    raise RuntimeError(f'Could not quiesce trial: {set(processes()) - keep}')
"""


NODE_QUIESCE = r"""
const fs = require('node:fs');
const assert = require('node:assert/strict');
function processes() {
    const live = new Map();
    for (const name of fs.readdirSync('/proc').filter(name => /^\d+$/.test(name))) {
        const pid = Number(name);
        let stat;
        try {
            stat = fs.readFileSync('/proc/' + pid + '/stat', 'utf8');
        } catch (error) {
            if (!['ENOENT', 'ESRCH'].includes(error.code)) throw error;
            continue;
        }
        const [state, parent] = stat.slice(stat.lastIndexOf(')') + 2).split(' ');
        if (!['Z', 'X'].includes(state)) live.set(pid, Number(parent));
    }
    return live;
}
async function quiesce() {
    const keep = new Set([1]);
    const live = processes();
    for (let pid = process.pid; pid && !keep.has(pid); pid = live.get(pid)) keep.add(pid);
    const killed = new Set();
    const deadline = process.hrtime.bigint() + 5000000000n;
    let cleanSamples = 0;
    while (process.hrtime.bigint() < deadline) {
        const remaining = [...processes().keys()].filter(pid => !keep.has(pid));
        cleanSamples = remaining.length ? 0 : cleanSamples + 1;
        if (cleanSamples === 2) {
            console.log(JSON.stringify({killed_pids: [...killed].sort((a, b) => a - b),
                live_agent_pids: []}));
            return;
        }
        for (const pid of remaining) {
            try {
                process.kill(pid, 'SIGKILL');
                killed.add(pid);
            } catch (error) {
                if (error.code !== 'ESRCH') throw error;
            }
        }
        await new Promise(resolve => setTimeout(resolve, 50));
    }
    assert.fail('Could not quiesce browser trial');
}
quiesce().catch(error => { console.error(error); process.exitCode = 1; });
"""


def install_boundary(image_id, recorder, after_verification_start=None, *, use_node=False):
    from harbor.trial.hooks import TrialEvent
    from harbor.trial.single_step import SingleStepTrial

    original = SingleStepTrial._emit
    quiesced = False
    stop_command = shlex.join(("node", "-e", NODE_QUIESCE) if use_node else ("python3", "-c", QUIESCE))

    async def emit(trial, event):
        nonlocal quiesced
        environment = trial.agent_environment
        if event == TrialEvent.AGENT_START:
            container = await environment._platform._resolve_service_container("main")
            process = await asyncio.create_subprocess_exec(
                "docker", "inspect", "--format", "{{.Image}}|{{.HostConfig.PidMode}}|{{.HostConfig.Privileged}}",
                container, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            output, stderr = await process.communicate()
            if process.returncode or output.decode().strip() != f"{image_id}||false":
                raise RuntimeError(f"Unexpected running image or PID mode: {output!r} {stderr!r}")
            idle = await environment.exec("cat /proc/1/cmdline", user="root", timeout_sec=5)
            if idle.return_code or idle.stdout.strip("\x00").split("\x00") not in (
                ["sleep", "infinity"], ["sh", "-c", "sleep infinity"],
            ):
                raise RuntimeError(f"Unexpected PID 1 command: {idle.stdout!r}")
            recorder.record("container_image_verified", image_id=image_id)
            await original(trial, event)
            recorder.arm(trial._agent_timeout_sec)
            return
        if event == TrialEvent.AGENT_END:
            recorder.stop("agent_end")
            result = await environment.exec(
                stop_command, user="root", timeout_sec=10,
            )
            if result.return_code:
                raise RuntimeError(f"Agent quiescence failed: {result.stderr}")
            recorder.record("agent_quiesced", **json.loads(result.stdout))
            quiesced = True
            trial.result.agent_execution.finished_at = datetime.now(timezone.utc)
        if event == TrialEvent.VERIFICATION_START:
            if not quiesced:
                raise RuntimeError("Refusing to upload verifier before agent quiescence")
            recorder.record("verification_start")
            if after_verification_start:
                await asyncio.to_thread(after_verification_start)
        await original(trial, event)

    SingleStepTrial._emit = emit
