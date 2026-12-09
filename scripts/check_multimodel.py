"""Exercise loopback routing, the native budget probe and interruption with zero model calls."""

import argparse
import asyncio
from collections import Counter
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
from threading import Thread
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import run_multimodel as batch
from scripts import run_real_pilot as old
from src.deepseek_harbor_agent import ProgressGateway
from src.messages_route import MESSAGES_PATH, MessagesRoute
from src.mock_messages import MOCK_KEY, TOOL, serve_model
from src.multimodel_trial import lines


def check_http_gate(output, model):
    output.mkdir()
    old.write_json(output / 'state.json', {'pre_count': 0, 'budget': 50, 'gate_closed': False})

    def freeze(run, state, reason):
        state.update(gate_closed=True, freeze_reason=reason, included_attempts=state['pre_count'])

    client_token = 'local-gateway-test-token'
    log = io.StringIO()
    with serve_model(model) as (url, mock):
        messages = MessagesRoute(base_url=url, model=model['model'], auth=model['auth'], inference={})
        with ProgressGateway(('127.0.0.1', 0), MOCK_KEY, log, budget=50, client_token=client_token,
                             run=output, freeze=freeze, messages=messages) as gateway:
            thread = Thread(target=gateway.serve_forever)
            thread.start()
            try:
                gateway.arm(30)
                sender = build_opener(ProxyHandler({}))
                address = f'http://127.0.0.1:{gateway.server_port}' + MESSAGES_PATH
                payload = {'model': model['model'], 'stream': True,
                           'tools': [{'name': TOOL, 'input_schema': {'type': 'object'}}],
                           'messages': [{'role': 'user', 'content': [{'type': 'text', 'text': 'Local check'}]}]}

                def send(suffix='', body=payload):
                    req = Request(address + suffix, data=json.dumps(body).encode(),
                                  headers={'X-Api-Key': client_token, 'Content-Type': 'application/json'})
                    try:
                        with sender.open(req, timeout=5) as response:
                            return response.status, response.read()
                    except HTTPError as response:
                        with response:
                            return response.code, response.read()

                assert send('/count_tokens')[0] == 200
                assert send(body={**payload, 'model': 'incorrect-model'})[0] == 400
                assert send()[0] == 429
                for _ in range(49):
                    assert send()[0] == 200
                assert not old.read_json(output / 'state.json')['gate_closed']
                status, body = send()
                assert status == 400 and b'budget_exhausted' in body
                assert mock['generation_requests'] == gateway.model_calls == 50
                state = old.read_json(output / 'state.json')
                assert state['included_attempts'] == 50 and state['freeze_reason'] == 'budget_boundary'
            finally:
                gateway.shutdown()
                thread.join()
    requests = [json.loads(row) for row in log.getvalue().splitlines()]
    forwarded = [row for row in requests if row['event'] == 'forwarded' and row['generation']]
    assert [row['identical_attempt'] for row in forwarded] == list(range(1, 51))
    assert sum(row['event'] == 'blocked' for row in requests) == 1
    assert MOCK_KEY not in log.getvalue() and client_token not in log.getvalue()


async def check_resume(output, models, tasks):
    plan = {'output': str(output), 'models': models, 'tasks': tasks, 'mode': 'mock',
            'repeats': 2, 'budget': 50, 'controller_version': batch.CLAUDE_VERSION}
    output.mkdir()
    batch.write(output / 'plan.json', plan)
    first = []

    async def interrupt(_, model, task, attempt):
        first.append(attempt)
        if len(first) == 1:
            return {'state': 'completed', 'end_reason': 'early_exit'}
        if len(first) == 2:
            return {'state': 'failed', 'end_reason': 'provider_error'}
        (attempt / 'partial.txt').write_text('separate work from a cancelled trial')
        os.kill(os.getpid(), signal.SIGINT)
        await asyncio.sleep(0.05)
        assert (attempt / 'interrupt-requested').exists()
        return {'state': 'interrupted', 'end_reason': 'interrupted'}

    with batch.experiment_lock(output):
        assert await batch.schedule(plan, interrupt)
    original = (first[0] / 'summary.json').read_bytes()
    counts = Counter(row['state'] for row in batch.status(plan))
    assert counts == {'completed': 1, 'failed': 1, 'interrupted': 1, 'not_started': 5}
    resumed = []

    async def complete(_, model, task, attempt):
        resumed.append(attempt)
        return {'state': 'completed', 'end_reason': 'early_exit'}

    with batch.experiment_lock(output):
        assert not await batch.schedule(plan, complete)
    assert (first[0] / 'summary.json').read_bytes() == original
    assert len(resumed) == 6 and resumed[0] == first[-1].with_name('attempt-002')
    assert (first[-1] / 'partial.txt').exists() and not (resumed[0] / 'partial.txt').exists()
    counts = Counter(row['state'] for row in batch.status(plan))
    assert counts == {'completed': 7, 'failed': 1}


def check_native(output):
    runner = [sys.executable, '-B', str(ROOT / 'scripts/run_multimodel.py')]
    subprocess.run(runner + ['--mock', '--tasks', 'T38', '--output', str(output / 'mock')],
                   cwd=ROOT, check=True)
    images = set()
    for model in ('deepseek', 'glm', 'qwen'):
        summary = batch.read(output / 'mock' / model / 'T38/repeat-001/attempt-001/summary.json')
        assert summary['state'] == 'completed' and summary['real_model_requests'] == 0
        assert summary['mock']['route'] == '/mock/' + model
        assert summary['returned_model'] == 'mock/' + model
        assert summary['mock']['verified_tool_feedback'] and summary['tool_commands_completed'] == 1
        assert summary['request_attempts'] == 3 and summary['identical_request_retries'] == 1
        assert summary['token_usage']['output_tokens'] == {'observed_total': 10, 'requests_reported': 2}
        env = summary['environment']
        assert env['offline'] and env['hidden_tests_and_solution_absent'] and env['separate_verification']
        images.add(env['agent_image_id'])
    assert len(images) == 1

    subprocess.run(runner + ['--probe', '--model', 'deepseek', '--tasks', 'T03',
                             '--output', str(output / 'probe')], cwd=ROOT, check=True)
    dest = output / 'probe/deepseek/T03/repeat-001/attempt-001'
    summary = batch.read(dest / 'summary.json')
    assert summary['end_reason'] == 'budget_exhausted' and summary['request_attempts'] == 50
    assert summary['real_model_requests'] == 0 and summary['budget_rejections'] == 1
    assert summary['tool_commands_completed'] == 50 and summary['controller']['post_freeze_write_blocked']
    events = lines(dest / 'controller/events.jsonl')
    last_tool = next(i for i, event in enumerate(events) if event['event'] == 'task_exec_finished'
                     and event['request_attempt'] == 50 and event['exit_code'] == 0)
    closed = next(i for i, event in enumerate(events) if event['event'] == 'gate_closed')
    assert last_tool < closed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='New directory for check artifacts')
    args = parser.parse_args()
    if args.output:
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=False)
    else:
        output = Path(tempfile.mkdtemp(prefix='agent-loop-multimodel-check-')).resolve()
    models = batch.read(batch.DEFAULT_CONFIG)['models']
    ledger = batch.ledger()
    check_http_gate(output / 'http-gate', models[0])
    asyncio.run(check_resume(output / 'resume', models[:2], [ledger['T38'], ledger['T23']]))
    check_native(output)
    print(f'Passed local Messages, budget, isolation and resume checks. real_model_requests=0. {output}')


if __name__ == '__main__':
    main()
