#!/usr/bin/env python3
"""Public HTTP infrastructure simulator. Contains no tracker/collector solution logic.

Run: python3 mock_upstream.py --scenario scenario.json --port 9090
Scenario: {"GET /some/path":{"status":200,"json":{...},"sequence":[...]}}
Optional raw, headers and delay fields; sequence entries override response defaults.
"""
import argparse
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time


class Mock:
    def __init__(self, routes=None):
        self.routes = routes or {}
        self.records, self.effects = [], {}
        self.lock = threading.RLock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def serve(self):
                length = int(self.headers.get('Content-Length', '0'))
                body = self.rfile.read(length)
                with outer.lock:
                    key = self.headers.get('Idempotency-Key')
                    outer.records.append({'method': self.command, 'path': self.path,
                                          'body': body.decode(), 'key': key})
                    spec = outer.routes.get(self.command + ' ' + self.path, {'status': 404, 'json': {'error':'missing'}})
                    spec = deepcopy(spec)
                    original = outer.routes.get(self.command + ' ' + self.path, {})
                    sequence = original.get('sequence', [])
                    if sequence:
                        spec.update(sequence.pop(0))
                    status = spec.get('status', 200)
                    if key and 200 <= status < 300:
                        # Deduplicate effects, while retaining all request attempts in records.
                        outer.effects.setdefault((self.command, self.path, key), body.decode())
                time.sleep(spec.get('delay', 0))
                payload = spec.get('raw')
                mime = 'text/plain' if payload is not None else 'application/json'
                data = payload.encode() if payload is not None else json.dumps(spec.get('json', {})).encode()
                self.send_response(status)
                for name, value in spec.get('headers', {}).items():
                    self.send_header(name, value)
                if 'Content-Type' not in spec.get('headers', {}):
                    self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            do_GET = do_PUT = do_POST = serve

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = 'http://127.0.0.1:' + str(self.server.server_port)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_args):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def count(self, path):
        with self.lock:
            return sum(record['path'] == path for record in self.records)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--scenario', required=True)
    parser.add_argument('--port', type=int, default=9090)
    args = parser.parse_args()
    with open(args.scenario) as handle:
        routes = json.load(handle)
    mock = Mock(routes)
    mock.server.server_close()
    mock.server = ThreadingHTTPServer(('127.0.0.1', args.port), mock.server.RequestHandlerClass)
    mock.server.serve_forever()


if __name__ == '__main__':
    main()
