"""Deterministic loopback Messages server for the unchanged Claude Code controller."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
from urllib.parse import urlsplit

MOCK_KEY = 'local-messages-fixture-token'
TOOL = 'mcp__offline__run_task'
MARKER = 'offline-messages-round-trip'
USAGE = {'input_tokens': 12, 'output_tokens': 1, 'cache_read_input_tokens': 0,
         'cache_creation_input_tokens': 0}


def events(model, tool):
    yield {'type': 'message_start', 'message': {
        'id': 'msg_local_fixture', 'type': 'message', 'role': 'assistant',
        'model': model, 'content': [], 'stop_reason': None, 'stop_sequence': None, 'usage': USAGE}}
    if tool:
        yield {'type': 'content_block_start', 'index': 0,
               'content_block': {'type': 'tool_use', 'id': 'toolu_fixture', 'name': TOOL, 'input': {}}}
        args = json.dumps({'command': f'printf {MARKER}'})
        delta = {'type': 'input_json_delta', 'partial_json': args}
    else:
        yield {'type': 'content_block_start', 'index': 0, 'content_block': {'type': 'text', 'text': ''}}
        delta = {'type': 'text_delta', 'text': 'Local fixture received offline tool feedback.'}
    yield {'type': 'content_block_delta', 'index': 0, 'delta': delta}
    yield {'type': 'content_block_stop', 'index': 0}
    yield {'type': 'message_delta', 'delta': {
        'stop_reason': 'tool_use' if tool else 'end_turn', 'stop_sequence': None}, 'usage': {'output_tokens': 5}}
    yield {'type': 'message_stop'}


@contextmanager
def serve_model(model):
    receipt = {'route': '/mock/' + model['id'], 'generation_requests': 0,
               'first_retry': False, 'verified_tool_feedback': False}
    expected_auth = 'Bearer ' + MOCK_KEY if model['auth'] == 'bearer' else MOCK_KEY
    auth_header = 'Authorization' if model['auth'] == 'bearer' else 'X-Api-Key'

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def answer(self, status, value):
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            if status == 429:
                self.send_header('Retry-After', '0')
            self.end_headers()
            self.wfile.write(json.dumps(value).encode())

        def do_POST(self):
            path = receipt['route'] + '/v1/messages'
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if self.headers.get(auth_header) != expected_auth or payload.get('model') != model['model']:
                self.answer(401, {'type': 'error'})
                return
            incoming = urlsplit(self.path).path
            if incoming == path + '/count_tokens':
                self.answer(200, {'input_tokens': 12})
                return
            if incoming != path or not payload.get('stream'):
                self.answer(400, {'type': 'error'})
                return
            receipt['generation_requests'] += 1
            if receipt['generation_requests'] == 1:
                receipt['first_retry'] = True
                self.answer(429, {'type': 'error'})
                return

            blocks = [block for message in payload['messages'] if message.get('role') == 'user'
                      for block in message['content'] if isinstance(block, dict)]
            feedback = [block for block in blocks if block.get('type') == 'tool_result']
            found = any(block.get('tool_use_id') == 'toolu_fixture'
                        and MARKER in json.dumps(block.get('content')) for block in feedback)
            if (feedback and not found) or TOOL not in {tool['name'] for tool in payload.get('tools', [])}:
                self.answer(422, {'type': 'error'})
                return
            receipt['verified_tool_feedback'] = found
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.end_headers()
            for event in events('mock/' + model['id'], tool=not found):
                self.wfile.write(('event: ' + event['type'] + '\ndata: ' + json.dumps(event) + '\n\n').encode())
                self.wfile.flush()

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}' + receipt['route'], receipt
        finally:
            server.shutdown()
            thread.join()
