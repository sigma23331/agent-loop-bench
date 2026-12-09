"""Native Harbor adapter for bounded, original-prompt DeepSeek/Claude experiments.

Uses the existing offline executor and request gateway. No verifier feedback is
returned to the controller. Replay/probe modes do not call a model.
"""
import asyncio
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import threading
import time
from uuid import uuid4
from urllib.parse import urlsplit

from harbor.agents.base import BaseAgent
from scripts import run_real_pilot as old
from src.request_recorder import RecorderServer
from src.messages_route import MessagesRoute
from src.mock_messages import MOCK_KEY


def checkpoint(run, state, reason):
    """Read-only checkpoint, without quiescing or changing the running task."""
    number = state['pre_count']
    rows = old.read_json(run/'checkpoints.json') if (run/'checkpoints.json').exists() else []
    if any(row['request_attempts'] == number for row in rows):
        return
    data = old.docker('exec', '--user', '1000:1000', state['container'], state['python'],
                      '-c', old.EXPORT, state['workspace'], timeout=120).stdout
    if len(data) > 40*1024*1024:
        raise ValueError('Checkpoint exceeds 40MiB')
    digest = hashlib.sha256(data).hexdigest()
    dest = run/'snapshots'/f'{number:03d}-{digest[:12]}.tar.gz'
    dest.parent.mkdir(exist_ok=True)
    dest.write_bytes(data)
    rows.append({'request_attempts': number, 'archive': str(dest), 'sha256': digest,
                 'reason': reason, 'quiesced': False,
                 'note': 'Read-only intermediate snapshot; final submission has strict quiescence.'})
    old.write_json(run/'checkpoints.json', rows)
    old.event(run, 'read_only_checkpoint', request_attempts=number, sha256=digest)


class ProgressGateway(RecorderServer):
    def __init__(self, *args, run, freeze=old.freeze, **kwargs):
        self.run = run
        self.freeze = freeze
        super().__init__(*args, **kwargs)

    def reserve(self, fields, body):
        if not fields['generation']:
            return super().reserve(fields, body)
        # The same lock serializes tool execution, request admission and freezing.
        with old.state_lock(self.run) as state:
            if state['gate_closed']:
                self.stop('gate_closed')
            n = state['pre_count']
            if not self.stopped and n and n % 50 == 0 and n < state['budget']:
                checkpoint(self.run, state, 'before_next_request')
            rejection = super().reserve(fields, body)
            if rejection == 'budget_exhausted':
                self.freeze(self.run, state, 'budget_boundary')
            elif rejection is None:
                state['pre_count'] += 1
                old.event(self.run, 'pre_model_request', attempt=state['pre_count'],
                          model=fields['model'] if self.messages else 'deepseek-flash')
            return rejection


class DeepSeekHarborAgent(BaseAgent):
    freeze = staticmethod(old.freeze)

    def __init__(self, *args, run_dir, container_file, workspace, python, mode='model',
                 budget=200, seconds=3600, snapshot=None, route=None, key_env=None,
                 controller_version=None, retain_trajectory=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.run_dir = Path(run_dir)
        self.container_file = Path(container_file)
        self.workspace = workspace
        self.python = python
        self.mode = mode
        self.budget = int(budget)
        self.seconds = int(seconds)
        self.snapshot = snapshot
        self.route = MessagesRoute(**route) if route else None
        self.key_env = key_env
        self.controller_version = controller_version
        self.retain_trajectory = retain_trajectory
        self.cancelled = threading.Event()
        self.interrupt_path = self.run_dir.parent / 'interrupt-requested'
        if not 1 <= self.budget <= 200:
            raise ValueError('This experiment permits at most 200 attempts per task')

    @staticmethod
    def name():
        return 'deepseek-offline-budgeted'

    def version(self):
        return '20261126.1'

    async def setup(self, environment):
        pass

    async def run(self, instruction, environment, context):
        worker = asyncio.create_task(asyncio.to_thread(self.run_sync, instruction))
        try:
            result = await asyncio.shield(worker)
        except asyncio.CancelledError:
            self.cancelled.set()
            await worker
            raise
        context.metadata = result
        if result.get('invalid_reason'):
            raise RuntimeError(result['invalid_reason'])

    def run_sync(self, instruction):
        run = self.run_dir
        run.mkdir(parents=True, exist_ok=True)
        container = self.container_file.read_text().strip()
        if self.mode == 'replay':
            data = Path(self.snapshot).read_bytes()
            old.stage(container, self.workspace, data)
            result = {'mode': 'replay', 'model_calls': 0, 'snapshot_sha256': hashlib.sha256(data).hexdigest()}
            old.write_json(run/'controller-result.json', result)
            return result
        state = {'container': container, 'workspace': self.workspace, 'python': self.python,
                 'command_timeout': 120, 'budget': self.budget, 'pre_count': 0, 'post_count': 0,
                 'gate_closed': False, 'frozen': False, 'invalid_reason': None}
        old.write_json(run/'state.json', state)
        result = {'mode': self.mode, 'budget': self.budget, 'model_calls': 0}
        gateway = None
        thread = None
        proc = None
        start = time.monotonic()
        log = (run/'requests.jsonl').open('x')
        try:
            if self.mode == 'probe':
                gateway = ProgressGateway(('127.0.0.1', 0), 'probe-not-a-secret', log,
                                          budget=self.budget, client_token='probe', run=run, freeze=self.freeze)
                gateway.arm(max(0, start + self.seconds - time.monotonic()))
                for n in range(self.budget):
                    fields = {'request_id': 'probe-'+str(n), 'route': '/anthropic/v1/messages',
                              'model': 'probe', 'generation': True}
                    assert gateway.reserve(fields, b'{"model":"probe"}') is None
                    assert old.task_exec(run, 'printf boundary-probe')['exit_code'] == 0
                fields['request_id'] = 'probe-blocked'
                assert gateway.reserve(fields, b'{"model":"probe"}') == 'budget_exhausted'
                assert old.task_exec(run, 'exit 99').get('blocked') is True
                result.update(model_calls=0, synthetic_requests=self.budget, probe_passed=True)
            else:
                if self.mode == 'mock':
                    key = MOCK_KEY
                elif self.route:
                    key = os.environ.get(self.key_env or '')
                else:
                    key = old.deepseek_api_key()
                if not key:
                    raise ValueError('Provider credential unavailable')
                if self.mode == 'mock' and (not self.route or urlsplit(self.route.base_url).hostname != '127.0.0.1'):
                    raise ValueError('Mock mode requires a local Messages route')
                token = uuid4().hex
                gateway = ProgressGateway(('127.0.0.1', 0), key, log, budget=self.budget,
                                          client_token=token, run=run, freeze=self.freeze, messages=self.route)
                thread = threading.Thread(target=gateway.serve_forever)
                thread.start()
                gateway.arm(max(0, start + self.seconds - time.monotonic()))
                with tempfile.TemporaryDirectory(prefix='agent-loop-controller-', dir=None if self.route else run) as temporary:
                    work = Path(temporary)
                    (work/'controller').mkdir()
                    command, env = old.claude_controller(run, work,
                        'http://127.0.0.1:'+str(gateway.server_port), token,
                        self.route.model if self.route else 'deepseek-flash', pin_models=bool(self.route))
                    prompt = instruction + f'\n\nExecution environment: all task files are inside the offline Linux executor at {self.workspace}. Use ONLY offline.run_task to inspect/edit files and run your own/public tests. The controller working directory is empty and is not the task repository. Dependencies are preinstalled and the task container has no network. Implement the original requirements; do not modify tests to fake success. Stop when finished. Hidden evaluation is performed independently after submission and is not available during the task.\n'
                    if self.route:
                        result['controller_prompt_sha256'] = hashlib.sha256(prompt.encode()).hexdigest()
                    else:
                        (run/'prompt.txt').write_text(prompt)
                    result['controller_version'] = old.text(old.cmd(['claude', '--version'], env=env)).strip()
                    if self.controller_version and not result['controller_version'].startswith(self.controller_version + ' '):
                        raise ValueError('Claude Code version differs from the experiment lock')
                    if self.interrupted():
                        raise InterruptedError('Experiment interrupted before controller launch')
                    output_dir = work if self.route else run
                    raw = output_dir/'raw-events.jsonl'
                    stderr = output_dir/'raw-stderr.txt'
                    with raw.open('wb') as out, stderr.open('wb') as err:
                        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=out, stderr=err,
                                                env=env, cwd=work/'controller', start_new_session=True)
                        proc.stdin.write(prompt.encode())
                        proc.stdin.close()
                        deadline = start + self.seconds
                        while proc.poll() is None and time.monotonic() < deadline:
                            time.sleep(.2)
                            if self.interrupted() or old.read_json(run/'state.json').get('frozen'):
                                break
                        timed_out = proc.poll() is None and time.monotonic() >= deadline
                        if proc.poll() is None:
                            os.killpg(proc.pid, signal.SIGTERM)
                            try:
                                proc.wait(timeout=8)
                            except subprocess.TimeoutExpired:
                                os.killpg(proc.pid, signal.SIGKILL)
                                proc.wait(timeout=8)
                        result['controller_exit_code'] = proc.returncode
                        gateway.stop('controller_finished')
                        with old.state_lock(run) as current:
                            if not current.get('frozen'):
                                reason = ('interrupted' if self.interrupted() else 'timeout' if timed_out else
                                          'early_exit' if proc.returncode == 0 else 'controller_error')
                                self.freeze(run, current, reason)
                    if self.route:
                        if self.retain_trajectory:
                            temporary_archive = run/'trajectory.jsonl.gz.partial'
                            with raw.open(encoding='utf-8', errors='replace') as source, gzip.open(
                                temporary_archive, 'wt', encoding='utf-8', compresslevel=5
                            ) as target:
                                for line in source:
                                    target.write(line.replace(key, '[redacted]').replace(token, '[redacted]'))
                            temporary_archive.rename(run/'trajectory.jsonl.gz')
                        old.compact_controller_events(run, 'deepseek', raw=raw, secrets=(key, token))
            current = old.read_json(run/'state.json')
            assert current['frozen']
            assert old.task_exec(run, 'exit 99').get('blocked') is True
            result.update(request_attempts=current['included_attempts'],
                          model_calls=0 if self.mode in ('probe', 'mock') else gateway.model_calls,
                          freeze_reason=current['freeze_reason'],
                          post_freeze_write_blocked=True)
            if current['freeze_reason'] == 'interrupted' or (
                not self.route and current['freeze_reason'] in ('timeout', 'controller_error')
            ):
                result['invalid_reason'] = current['freeze_reason']
        except Exception as exc:
            result['invalid_reason'] = (type(exc).__name__ if self.route else
                                        type(exc).__name__+': '+str(exc)[:1000])
            if proc and proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=8)
            with old.state_lock(run) as current:
                if not current.get('frozen'):
                    self.freeze(run, current, 'controller_error')
        finally:
            if gateway:
                gateway.stop('agent_finally')
                if thread:
                    gateway.shutdown()
                    thread.join(timeout=130)
                gateway.server_close()
            log.close()
            if (run/'raw-events.jsonl').exists():
                old.compact_controller_events(run, 'deepseek')
            if (run/'raw-stderr.txt').exists():
                (run/'controller-diagnostic.txt').write_bytes((run/'raw-stderr.txt').read_bytes()[-3000:])
            result['elapsed_seconds'] = round(time.monotonic()-start, 3)
            old.write_json(run/'controller-result.json', result)
        return result

    def interrupted(self):
        return self.cancelled.is_set() or (self.route is not None and self.interrupt_path.exists())
