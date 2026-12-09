"""Opt-in, small-budget Codex/ChatGPT smoke; never registers a benchmark task.

Controller stays outside the offline task container. Only the MCP exec tool can
change task state. Request-attempt hooks count generations, not tools/edits.
At PreModelRequest B+1, close the tool gate, quiesce and copy /app. Hook output
cannot cancel model traffic: actual traffic and the submission cutoff differ.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.pilot_boundary import QUIESCE


def write_json(path, obj):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
    tmp.replace(path)


def event(run, name, **fields):
    with (run / 'events.jsonl').open('a') as out:
        out.write(json.dumps({'time': datetime.now(timezone.utc).isoformat(),
                              'event': name, **fields}, ensure_ascii=False) + '\n')


def docker(*args, check=True, timeout=30, input=None):
    return subprocess.run(['docker', *map(str, args)], input=input, text=True,
                          capture_output=True, timeout=timeout, check=check)


@contextmanager
def state_lock(run):
    with (run / 'state.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads((run / 'state.json').read_text())
        try:
            yield state
        finally:
            write_json(run / 'state.json', state)


def manifest(directory):
    result = {}
    for path in sorted(directory.rglob('*')):
        if path.is_symlink():
            raise ValueError('Symlink in smoke submission')
        if path.is_file():
            result[str(path.relative_to(directory))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def freeze(run, state, reason):
    if state.get('frozen'):
        return
    state['gate_closed'] = True
    event(run, 'gate_closed', reason=reason, completed_attempts=state['post_count'])
    # Reuse the project's dedicated-PID-namespace quiescence implementation.
    result = docker('exec', '--user', '1000:1000', state['container'], 'python3', '-c', QUIESCE)
    event(run, 'agent_quiesced', **json.loads(result.stdout))
    snapshot = run / 'submission'
    snapshot.mkdir()
    # Docker's archive API can omit tmpfs contents. With the gate closed and
    # every task process quiesced, export files via a trusted docker exec.
    exporter = """
import base64,json
from pathlib import Path
root=Path('/app')
files={}
for p in sorted(root.rglob('*')):
    if p.is_symlink(): raise ValueError('symlink in smoke submission')
    if p.is_file(): files[str(p.relative_to(root))]=base64.b64encode(p.read_bytes()).decode()
print(json.dumps(files))
"""
    exported = json.loads(docker('exec','--user','1000:1000',state['container'],
                                 'python3','-c',exporter).stdout)
    for name, data in exported.items():
        target = snapshot / name
        if Path(name).is_absolute() or '..' in Path(name).parts:
            raise ValueError('Unsafe snapshot path')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(base64.b64decode(data, validate=True))
    files = manifest(snapshot)
    write_json(run / 'submission-manifest.json', files)
    state['frozen'] = True
    state['freeze_reason'] = reason
    state['snapshot_manifest'] = files
    event(run, 'snapshot_frozen', reason=reason, files=files,
          included_request_attempts=state['pre_count'])


def hook(run):
    payload = json.load(sys.stdin)
    name = payload['hook_event_name']
    with state_lock(run) as state:
        fields = {k: payload.get(k) for k in ('model', 'turn_id', 'agent_id', 'status')
                  if payload.get(k) is not None}
        if name == 'PreModelRequest':
            if state['pre_count'] >= state['budget']:
                # Still inside a synchronous pre-request hook. All earlier
                # synchronous tool calls finished; background jobs die here.
                freeze(run, state, 'budget_boundary')
            state['pre_count'] += 1
            event(run, 'pre_model_request', attempt=state['pre_count'], **fields)
        elif name == 'PostModelRequest':
            state['post_count'] += 1
            event(run, 'post_model_request', attempt=state['post_count'],
                  token_usage=payload.get('token_usage'), **fields)
        elif name == 'PreToolUse':
            tool = payload.get('tool_name', '')
            allowed = tool == 'mcp__offline__run_task' and not state['gate_closed'] and state['pre_count'] > 0
            event(run, 'pre_tool', tool=tool, allowed=allowed,
                  request_attempt=state['pre_count'], call_id=payload.get('tool_use_id'))
            decision = 'allow' if allowed else 'deny'
            print(json.dumps({'hookSpecificOutput': {'hookEventName': name,
                'permissionDecision': decision,
                'permissionDecisionReason': 'Only the gated offline task executor is allowed.'}}))
        elif name == 'PostToolUse':
            event(run, 'post_tool', tool=payload.get('tool_name'),
                  request_attempt=state['pre_count'], call_id=payload.get('tool_use_id'))
        elif name == 'PreCompact':
            state['invalid_reason'] = 'compaction_observed'
            print(json.dumps({'continue': False, 'stopReason': 'Smoke does not permit compaction.'}))
        else:
            event(run, 'hook', name=name, **fields)


def task_exec(run, command):
    with state_lock(run) as state:
        if state['gate_closed'] or state['pre_count'] < 1:
            event(run, 'tool_gate_rejected', request_attempt=state['pre_count'])
            return {'blocked': True, 'reason': 'submission_frozen_or_no_request'}
        index = state['pre_count']
        event(run, 'task_exec_started', request_attempt=index,
              command_sha256=hashlib.sha256(command.encode()).hexdigest())
        try:
            result = docker('exec', '--user', '1000:1000', '--workdir', '/app',
                            state['container'], 'sh', '-c', command, check=False, timeout=20)
            answer = {'exit_code': result.returncode, 'stdout': result.stdout[:12000],
                      'stderr': result.stderr[:3000]}
        except subprocess.TimeoutExpired:
            answer = {'exit_code': 124, 'stderr': '20-second task command timeout'}
        event(run, 'task_exec_finished', request_attempt=index, exit_code=answer['exit_code'])
        return answer


def mcp(run):
    for line in sys.stdin:
        msg = json.loads(line)
        method = msg.get('method')
        if 'id' not in msg:
            continue
        if method == 'initialize':
            result = {'protocolVersion': msg.get('params', {}).get('protocolVersion', '2024-11-05'),
                      'capabilities': {'tools': {}},
                      'serverInfo': {'name': 'offline-smoke-executor', 'version': '1.0'}}
        elif method == 'tools/list':
            result = {'tools': [{'name': 'run_task',
                'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'openWorldHint': False},
                'description': 'Run a synchronous shell command INSIDE the offline task container at /app. No host filesystem, credentials, network or Docker socket. Use this for all task reads/writes/tests.',
                'inputSchema': {'type': 'object', 'properties': {'command': {'type': 'string'}},
                                'required': ['command'], 'additionalProperties': False}}]}
        elif method == 'tools/call':
            try:
                if msg['params']['name'] != 'run_task':
                    raise ValueError('Unknown tool')
                answer = task_exec(run, msg['params']['arguments']['command'])
                result = {'content': [{'type': 'text', 'text': json.dumps(answer)}],
                          'isError': bool(answer.get('blocked'))}
            except Exception as exc:
                result = {'content': [{'type': 'text', 'text': type(exc).__name__}], 'isError': True}
        elif method == 'ping':
            result = {}
        else:
            print(json.dumps({'jsonrpc': '2.0', 'id': msg['id'],
                              'error': {'code': -32601, 'message': 'Unsupported method'}}), flush=True)
            continue
        print(json.dumps({'jsonrpc': '2.0', 'id': msg['id'], 'result': result}), flush=True)


NETWORK_PROBE = r'''
import json, socket, pathlib, os
report = {'interfaces': sorted(p.name for p in pathlib.Path('/sys/class/net').iterdir()),
          'routes': pathlib.Path('/proc/net/route').read_text(), 'connections': {}}
for host, port in [('1.1.1.1',443), ('8.8.8.8',53), ('192.168.65.254',80)]:
    try:
        socket.create_connection((host,port),timeout=1).close()
        report['connections'][host+':'+str(port)] = 'connected'
    except OSError as e:
        report['connections'][host+':'+str(port)] = type(e).__name__ + ':' + str(e.errno)
report['docker_socket'] = pathlib.Path('/var/run/docker.sock').exists()
report['host_auth'] = os.access('/root/.codex/auth.json', os.R_OK)
print(json.dumps(report))
'''


def run_smoke(args):
    if not 1 <= args.budget <= 8:
        raise ValueError('Live smoke permits B=1..8 only; this is not a full B50 run.')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    run = ROOT / 'runs' / (stamp + '-codex-subscription-smoke')
    run.mkdir(parents=True)
    image = docker('image', 'inspect', '--format', '{{.Id}}', args.image).stdout.strip()
    version = subprocess.check_output(['codex', '--version'], text=True).strip()
    auth_status = subprocess.run(['codex','login','status'], capture_output=True, text=True)
    if 'Logged in using ChatGPT' not in auth_status.stdout + auth_status.stderr:
        raise ValueError('ChatGPT subscription login is required')
    local_config = tomllib.loads((Path.home()/'.codex/config.toml').read_text())
    model = args.model or local_config.get('model')
    if not model:
        raise ValueError('Select a model explicitly')
    metadata = {'kind': 'infrastructure_smoke_not_benchmark', 'budget': args.budget,
        'model': model, 'reasoning_effort': local_config.get('model_reasoning_effort', 'medium'),
        'codex_version': version, 'image_id': image, 'auth_method': 'ChatGPT',
        'task': 'tasks/smoke/cli-csv-to-json', 'network': 'task-container:none',
        'limitations': ['Custom MCP tool harness, not native Codex shell equivalence',
                        'Hook count is model request attempts including retries',
                        'PreModelRequest is diagnostic; submission gate, not billing cap',
                        'No multi-agent, compaction, or full B50 validation'],
        'fingerprints': {'runner': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                         'boundary': hashlib.sha256((ROOT/'src/pilot_boundary.py').read_bytes()).hexdigest(),
                         'task': manifest(ROOT/'tasks/smoke/cli-csv-to-json')}}
    write_json(run / 'metadata.json', metadata)
    container = 'agent-loop-subscription-' + stamp.lower()
    state = {'container': container, 'budget': args.budget, 'pre_count': 0, 'post_count': 0,
             'gate_closed': False, 'frozen': False}
    write_json(run/'state.json',state)
    proc = None
    try:
        docker('run','-d','--pull=never','--name',container,'--network=none',
               '--cap-drop=ALL','--security-opt=no-new-privileges','--pids-limit=96',
               '--memory=2g','--cpus=1', '--read-only',
               '--tmpfs','/app:rw,uid=1000,gid=1000,mode=0700,size=32m',
               '--tmpfs','/tmp:rw,mode=1777,size=32m', image,'sleep','infinity')
        inspection = json.loads(docker('inspect',container).stdout)[0]
        config = inspection['HostConfig']
        assert config['NetworkMode'] == 'none' and not config['Privileged']
        assert not inspection['Mounts'] and config['PidMode'] == ''
        assert config['CapDrop'] == ['ALL'] and config['ReadonlyRootfs']
        network = json.loads(docker('exec','--user','1000:1000',container,'python3','-c',NETWORK_PROBE).stdout)
        assert len(network['routes'].strip().splitlines()) == 1  # no IPv4 route, including default
        assert not any(name.startswith(('eth', 'en', 'wlan')) for name in network['interfaces'])
        assert all(v != 'connected' for v in network['connections'].values())
        assert not network['docker_socket'] and not network['host_auth']
        write_json(run/'network-check.json', {'config': {k:config[k] for k in
            ('NetworkMode','Privileged','PidMode','CapDrop','ReadonlyRootfs','Memory','NanoCpus','PidsLimit')},
            'probe':network})
        task = ROOT/'tasks/smoke/cli-csv-to-json'
        checker = (task/'tests/check.py').read_text()
        initial = docker('exec','-i',container,'python3','-',input=checker,check=False)
        assert initial.returncode != 0 and 'FAIL' in initial.stdout
        (run/'initial-check.txt').write_text(initial.stdout)
        # Reference control in a separate offline container; no test/oracle in agent's container.
        control = docker('run','--rm','-i','--pull=never','--network=none',image,
                         'sh','-c', (task/'solution/solve.sh').read_text() + '\npython3 -',
                         input=checker, check=False)
        assert control.returncode == 0, control.stdout + control.stderr
        (run/'reference-check.txt').write_text(control.stdout)
        with tempfile.TemporaryDirectory(prefix='agent-loop-codex-') as temporary:
            work = Path(temporary)
            home = work/'codex-home'
            home.mkdir(mode=0o700)
            shutil.copy2(Path.home()/'.codex/auth.json',home/'auth.json')
            os.chmod(home/'auth.json',0o600)
            cache = Path.home()/'.codex/models_cache.json'
            if cache.exists(): shutil.copy2(cache,home/cache.name)
            controller = work/'controller'
            controller.mkdir()
            hook_command = shlex.join([sys.executable,str(Path(__file__).resolve()),'hook','--run',str(run)])
            hooks = {name:[{'hooks':[{'type':'command','command':hook_command,'timeout':30}]}]
                     for name in ('PreModelRequest','PostModelRequest','PreToolUse','PostToolUse','PreCompact','Stop')}
            (home/'hooks.json').write_text(json.dumps({'hooks':hooks}))
            config_text = '\n'.join([
                'model = '+json.dumps(model),
                'model_reasoning_effort = '+json.dumps(metadata['reasoning_effort']),
                'web_search = "disabled"', 'approval_policy = "never"',
                'sandbox_mode = "read-only"',
                '[mcp_servers.offline]', 'command = '+json.dumps(sys.executable),
                'args = '+json.dumps([str(Path(__file__).resolve()),'mcp','--run',str(run)]),
                'required = true', 'tool_timeout_sec = 30', 'default_tools_approval_mode = "auto"',
                '[features]', 'shell_tool = false','apps = false','plugins = false',
                'multi_agent_v2 = false','goals = false',
                'code_mode_host = true','browser_use = false','computer_use = false',
                'image_generation = false','workspace_dependencies = false',
                'skill_search = false','view_image = false','sleep_tool = false',
                '[agents]', 'enabled = false', '[analytics]', 'enabled = false', '[history]', 'persistence = "none"',
            ])+'\n'
            (home/'config.toml').write_text(config_text)
            (run/'controller-config.toml').write_text(config_text)
            prompt = (task/'instruction.md').read_text() + '''

Infrastructure smoke protocol (not a benchmark score): all task files live ONLY
inside the offline MCP executor, not the controller cwd. Use ONLY offline.run_task.
Do not use native file editing, shell, web, skills or subagents. In your FIRST
model response call exec once to inspect `pwd; ls -la /app`. In your SECOND
response call exec once to implement the solution. In your THIRD response call
exec once to self-test it using your own public example. Do not combine these
three stages into one response. Do not run background jobs. After these stages
report completion. No hidden verifier is available in the task environment.
'''
            (run/'prompt.txt').write_text(prompt)
            env = {k:v for k,v in os.environ.items() if k in ('PATH','HOME','USER','TMPDIR','LANG','LC_ALL')}
            env.update(HOME=str(work), CODEX_HOME=str(home), OTEL_SDK_DISABLED='true')
            command = ['codex','exec','--json','--skip-git-repo-check','--ephemeral',
                       '--dangerously-bypass-hook-trust','-C',str(controller),'-']
            started = time.monotonic()
            with (run/'raw-events.jsonl').open('w') as stdout, (run/'raw-stderr.txt').open('w') as stderr:
                proc = subprocess.Popen(command,stdin=subprocess.PIPE,stdout=stdout,stderr=stderr,
                                        text=True,env=env,start_new_session=True)
                proc.stdin.write(prompt)
                proc.stdin.close()
                while proc.poll() is None and time.monotonic()-started < args.timeout:
                    time.sleep(.2)
                    current = json.loads((run/'state.json').read_text())
                    if current.get('frozen'):
                        break
                if proc.poll() is None:
                    os.killpg(proc.pid,signal.SIGTERM)
                    try: proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid,signal.SIGKILL)
                        proc.wait(timeout=5)
            with state_lock(run) as current:
                if not current.get('frozen'):
                    freeze(run,current,'early_exit' if proc.returncode == 0 else 'controller_error_or_timeout')
            elapsed = time.monotonic()-started
        # Prove gate closure, then score only a copy of the frozen submission.
        before = manifest(run/'submission')
        rejected = task_exec(run, 'echo INVALID_AFTER_BUDGET > /app/csv_to_json.py')
        assert rejected.get('blocked')
        assert manifest(run/'submission') == before
        verifier = container+'-verifier'
        try:
            docker('run','-d','--pull=never','--network=none','--name',verifier,
                   '--cap-drop=ALL','--security-opt=no-new-privileges','--memory=2g',
                   '--cpus=1',image,'sleep','infinity')
            docker('cp',str(run/'submission')+'/.',verifier+':/app/')
            checked = docker('exec','-i',verifier,'python3','-',input=checker,check=False)
        finally:
            docker('rm','-f',verifier,check=False)
        (run/'verifier.txt').write_text(checked.stdout + checked.stderr)
        current = json.loads((run/'state.json').read_text())
        events = [json.loads(line) for line in (run/'events.jsonl').read_text().splitlines()]
        status = 'boundary_observed' if current['freeze_reason']=='budget_boundary' else 'boundary_not_reached'
        summary = {'status': status, 'budget':args.budget, 'freeze_reason':current['freeze_reason'],
            'request_attempt_hooks':current['pre_count'], 'post_request_hooks':current['post_count'],
            'completed_request_hooks':sum(e['event']=='post_model_request' and e.get('status')=='completed' for e in events),
            'task_tool_calls':sum(e['event']=='task_exec_started' for e in events),
            'native_tool_attempts': [e for e in events if e['event']=='pre_tool' and e['tool']!='mcp__offline__run_task'],
            'reward':int(checked.returncode == 0), 'initial_reward':0, 'reference_reward':1,
            'network_checks_passed':True, 'post_freeze_write_blocked':True,
            'snapshot_unchanged':manifest(run/'submission')==before,
            'controller_exit_code':proc.returncode, 'elapsed_seconds':round(elapsed,2),
            'formal_B50_validated':False, 'invalid_reason':current.get('invalid_reason')}
        write_json(run/'summary.json',summary)
        # Preserve event types and compact boundary evidence, discard full conversations.
        types = {}
        for line in (run/'raw-events.jsonl').read_text().splitlines():
            try: kind = json.loads(line).get('type','unknown')
            except json.JSONDecodeError: kind = 'non_json'
            types[kind] = types.get(kind,0)+1
        write_json(run/'cli-event-types.json',types)
        if status=='boundary_observed' and summary['task_tool_calls'] >= args.budget and summary['reward'] and not summary['invalid_reason']:
            (run/'raw-events.jsonl').unlink()
            (run/'raw-stderr.txt').unlink()
        print(json.dumps({'run_directory':str(run),**summary},ensure_ascii=False,indent=2))
        return int(status!='boundary_observed' or not summary['network_checks_passed'] or
                   bool(summary['invalid_reason']) or summary['task_tool_calls'] < args.budget or not summary['reward'])
    except Exception as exc:
        write_json(run/'failure.json',{'type':type(exc).__name__,'message':str(exc)[:2000]})
        print('Smoke failed; minimal evidence: '+str(run),file=sys.stderr)
        raise
    finally:
        if proc and proc.poll() is None:
            os.killpg(proc.pid,signal.SIGTERM)
            proc.wait(timeout=5)
        docker('rm','-f',container,check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('run','hook','mcp'))
    parser.add_argument('--run',type=Path)
    parser.add_argument('--budget',type=int,default=3)
    parser.add_argument('--timeout',type=int,default=180)
    parser.add_argument('--image',default='agent-loop-cli-smoke:local')
    parser.add_argument('--model')
    args = parser.parse_args()
    if args.mode == 'hook': hook(args.run)
    elif args.mode == 'mcp': mcp(args.run)
    else: return run_smoke(args)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
