"""Explicit Anthropic Messages routing and wire metadata for the experiment."""

import json
import re

UNKNOWN = '未核实'
PREFIX = '/anthropic'
MESSAGES_PATH = PREFIX + '/v1/messages'
TOKEN_FIELDS = ('input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens')
OVERRIDES = {'max_tokens', 'temperature', 'top_p', 'thinking', 'output_config'}


def inference_settings(payload):
    settings = {key: payload[key] for key in ('max_tokens', 'temperature', 'top_p', 'top_k')
                if type(payload.get(key)) in (int, float)}
    thinking = payload.get('thinking')
    if isinstance(thinking, dict):
        settings['thinking'] = {key: value for key, value in thinking.items()
                                if (key == 'type' and value in ('enabled', 'disabled', 'adaptive'))
                                or (key == 'budget_tokens' and type(value) is int)}
    output = payload.get('output_config')
    if isinstance(output, dict) and output.get('effort') in ('low', 'medium', 'high', 'max', 'xhigh'):
        settings['output_config'] = {'effort': output['effort']}
    return settings


class MessagesRoute:
    def __init__(self, *, base_url, model, auth, inference):
        self.base_url = base_url
        self.model = model
        self.auth = auth
        self.inference = inference

    def request(self, path, payload, body, fields, headers, key):
        if payload.get('model') != self.model:
            fields['model'] = self.model
            return None, 'model_mismatch'
        if fields['generation']:
            tools = payload.get('tools', [])
            if payload.get('mcp_servers') or not isinstance(tools, list) or any(
                not isinstance(tool, dict) or tool.get('name') != 'mcp__offline__run_task'
                or tool.get('type', 'custom') != 'custom' for tool in tools
            ):
                return None, 'unexpected_tool'
            if self.inference:
                payload.update(self.inference)
                body = json.dumps(payload, ensure_ascii=False).encode()
            fields['tool_feedback'] = any(
                isinstance(message, dict) and message.get('role') == 'user'
                and isinstance(message.get('content'), list)
                and any(isinstance(block, dict) and block.get('type') == 'tool_result'
                        for block in message['content'])
                for message in payload.get('messages', [])
            )
            fields['inference'] = inference_settings(payload)
            fields['stream'] = payload.get('stream') is True
        if self.auth == 'x-api-key':
            headers['X-Api-Key'] = key
        else:
            headers['Authorization'] = 'Bearer ' + key
        headers['Accept-Encoding'] = 'identity'
        return (self.base_url + path.removeprefix(PREFIX), body), None


class MessageEvidence:
    """Observe identity and usage without retaining generated text."""
    limit = 2 * 1024 * 1024

    def __init__(self, content_type):
        self.streaming = 'text/event-stream' in content_type
        self.json_response = 'application/json' in content_type
        self.buffer = bytearray()
        self.data = []
        self.data_size = 0
        self.usage = {}
        self.identity = {}
        self.started = self.stopped = self.error = self.dropping_line = False

    def read_message(self, message):
        for key in ('model', 'model_version', 'weight_version'):
            value = message.get(key)
            if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_./:@+-]{1,160}', value):
                self.identity[key] = value
        self.read_usage(message)

    def read_usage(self, message):
        usage = message.get('usage')
        if isinstance(usage, dict):
            self.usage.update({key: usage[key] for key in TOKEN_FIELDS
                               if type(usage.get(key)) is int and usage[key] >= 0})

    def parse(self, data):
        try:
            payload = json.loads(data)
        except ValueError:
            self.error = True
            return
        if not isinstance(payload, dict):
            self.error = True
            return
        kind = payload.get('type')
        if kind == 'error':
            self.error = True
        elif kind == 'message' and not self.streaming:
            self.read_message(payload)
            self.started = self.stopped = True
        elif kind == 'message_start' and isinstance(payload.get('message'), dict):
            self.read_message(payload['message'])
            self.started = True
        elif kind == 'message_delta':
            self.read_usage(payload)
        elif kind == 'message_stop':
            self.stopped = True

    def feed(self, chunk):
        if not self.streaming:
            if self.json_response and len(self.buffer) <= self.limit:
                self.buffer.extend(chunk)
            return
        for index, piece in enumerate(chunk.split(b'\n')):
            if index:
                if self.dropping_line:
                    self.dropping_line = False
                else:
                    line = bytes(self.buffer).rstrip(b'\r')
                    if line.startswith(b'data:'):
                        self.data.append(line[5:].lstrip())
                        self.data_size += len(line)
                        if self.data_size > self.limit:
                            self.error = True
                            self.data.clear()
                            self.data_size = 0
                    elif not line and self.data:
                        self.parse(b'\n'.join(self.data))
                        self.data.clear()
                        self.data_size = 0
                self.buffer.clear()
            if not self.dropping_line:
                self.buffer.extend(piece)
                if len(self.buffer) > self.limit:
                    self.error = self.dropping_line = True
                    self.buffer.clear()

    def result(self, key, token):
        if self.json_response and not self.streaming:
            self.parse(self.buffer)
        return {'response_identity': {field: value for field, value in self.identity.items()
                                      if key not in value and token not in value},
                'usage': self.usage, 'protocol_ok': self.started and self.stopped and not self.error}
