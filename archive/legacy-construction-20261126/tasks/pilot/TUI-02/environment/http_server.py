"""Public example HTTP service, independent of the application under test."""
import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address):
        super().__init__(address, Handler)
        self.records = []
        self.lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def handle_request(self):
        self.connection.settimeout(2)
        path = urlsplit(self.path)
        if path.path == '/__health':
            code, body, content_type = 200, 'ready', 'text/plain'
        elif path.path == '/__requests':
            with self.server.lock:
                body = json.dumps(self.server.records)
            code, content_type = 200, 'application/json'
        else:
            raw = self.rfile.read(int(self.headers.get('Content-Length', '0')))
            record = dict(method=self.command, target=self.path,
                          headers=list(self.headers.items()), body=raw.decode('utf-8'),
                          body_hex=raw.hex())
            with self.server.lock:
                self.server.records.append(record)
            code, content_type = 200, 'text/plain'
            if path.path == '/status/418':
                code, body = 418, 'teapot'
            elif path.path == '/lines':
                query = parse_qs(path.query)
                n = min(200, max(0, int(query.get('n', ['80'])[0])))
                seed = query.get('seed', ['demo'])[0][:40]
                body = '\n'.join(f'{seed}-{i:03}' for i in range(1, n + 1))
            else:
                body = '\n'.join([f'METHOD {self.command}', f'TARGET {self.path}',
                                  *(f'HEADER {k}: {v}' for k, v in self.headers.items()),
                                  f'BODY {record["body"]}'])
        data = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', content_type + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = handle_request
    do_POST = handle_request


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    with Server((args.host, args.port)) as server:
        print(f'Ready: http://{args.host}:{server.server_port}', flush=True)
        server.serve_forever()
