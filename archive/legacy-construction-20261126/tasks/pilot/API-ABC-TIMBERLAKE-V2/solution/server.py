#!/usr/bin/env python3
"""HTTP adapter. SSE reads durable IDs and writes outside the state lock."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import socket
import threading
import time
from collector import Collectors
from urllib.parse import parse_qs, unquote, urlsplit
from domain import Fault, flow_view, obj, public_job, require, sampled_tasks
from store import Store, command_view, encode


def number(value, minimum=0, maximum=None):
    require(isinstance(value, str) and re.fullmatch(r'[0-9]+', value) is not None, 400)
    try:
        result = int(value)
    except ValueError as exc:
        raise Fault(400) from exc
    require(result >= minimum and (maximum is None or result <= maximum), 400)
    return result


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *_args):
        pass

    @property
    def store(self):
        return self.server.store

    def respond(self, status, value):
        body = b'' if status == 204 else encode(value).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def body(self):
        try:
            length = number(self.headers.get('Content-Length', '0'))
            value = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeDecodeError) as exc:
            raise Fault(400) from exc
        require(isinstance(value, dict), 400)
        return value

    def parameters(self, query):
        values = parse_qs(query, keep_blank_values=True)
        require(all(len(value) == 1 for value in values.values()), 400)
        return {key: value[0] for key, value in values.items()}

    def event_arguments(self, arguments, streaming=False):
        allowed = {'after', 'cluster'} if streaming else {'after', 'limit', 'cluster'}
        require(set(arguments) <= allowed, 400)
        raw = arguments.get('after')
        header = self.headers.get('Last-Event-ID') if streaming else None
        if raw is not None and header is not None:
            require(number(raw) == number(header), 400)
        after = number(raw if raw is not None else header or '0')
        limit = number(arguments.get('limit', '100'), 1, 100)
        return after, limit, arguments.get('cluster')

    def sse(self, arguments):
        after, _, cluster = self.event_arguments(arguments, True)
        with self.store.lock:
            self.store.read_events(after, cluster=cluster)
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Connection', 'keep-alive')
        self.end_headers()
        self.wfile.write(b': ready\n\n')
        self.wfile.flush()
        try:
            while True:
                with self.store.changed:
                    page = self.store.read_events(after, cluster=cluster)
                for event in page['events']:
                    frame = f"id: {event['id']}\nevent: {event['kind']}\ndata: {encode(event)}\n\n"
                    self.wfile.write(frame.encode())
                    self.wfile.flush()
                    after = event['id']
                if not page['events']:
                    after = page['next']
                    self.wfile.write(b': heartbeat\n\n')
                    self.wfile.flush()
                    with self.store.changed:
                        self.store.changed.wait(.1)
        except (BrokenPipeError, ConnectionResetError, OSError, Fault):
            self.close_connection = True

    def dispatch(self):
        try:
            if self.command == 'GET' and self.path in ('/', '/static/app.js'):
                from webui import INDEX, APP
                data, mime = (INDEX, 'text/html') if self.path == '/' else (APP, 'application/javascript')
                encoded = data.encode()
                self.send_response(200)
                self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)
                return
            parsed = urlsplit(self.path)
            path = [unquote(part) for part in parsed.path.strip('/').split('/')]
            args = self.parameters(parsed.query)
            if self.command == 'GET' and path == ['sse']:
                self.sse(args)
                return
            body = self.body() if self.command == 'POST' else None
            with self.store.lock:
                with self.store.db:
                    status, value = self.route(path, args, body)
                self.store.changed.notify_all()
            self.respond(status, value)
        except Fault as exc:
            self.respond(exc.status, {'error': exc.code})
        except (BrokenPipeError, ConnectionResetError, socket.timeout):
            self.close_connection = True

    def route(self, path, args, body):
        method, store = self.command, self.store
        collectors = store.collectors
        if method == 'GET' and path == ['debug', 'state']:
            require(self.server.debug, 404)
            return 200, {'collectors': self.store.db.execute('SELECT count(*) FROM collectors').fetchone()[0],
                         'jobs': len(store.selected()), **store.health()}
        if len(path) >= 2 and path[0] == 'collectors':
            cluster = path[1]
            if len(path) == 2:
                if method == 'POST':
                    return collectors.configure(cluster, body)
                if method == 'GET':
                    return 200, collectors.status(collectors.get(cluster))
            if method == 'POST' and path[2:] == ['step']:
                return 200, collectors.step(cluster, body)
            if method == 'POST' and path[2:] == ['trim']:
                from domain import integer
                collectors.trim(collectors.get(cluster), integer(body.get('now')))
                return 200, collectors.cache(cluster)
            if method == 'GET' and path[2:] == ['cache']:
                collectors.get(cluster)
                return 200, [{k:v for k,v in entry.items() if k != 'payload'} for entry in collectors.cache(cluster)]
            if method == 'POST' and len(path) == 4 and path[2] == 'archive':
                from domain import integer
                return 200, public_job(collectors.archive_get(cluster, path[3], integer(body.get('now'))))
        if method == 'POST' and len(path) == 3 and path[0] == 'commands' and path[2] == 'dispatch':
            return 200, collectors.dispatch(path[1], body)
        if path[:2] == ['legacy', 'jobIds'] and len(path) == 4 and method == 'GET':
            return 200, collectors.flow_ids(path[2], path[3])
        if path[:2] == ['legacy', 'jobs']:
            if method == 'GET' and len(path) == 2:
                return 200, [public_job(j) for j in collectors.legacy_jobs()]
            if len(path) >= 4:
                cluster, identity = path[2:4]
                now = number(args.get('now', str(int(time.time() * 1000))))
                if method == 'GET' and len(path) == 4:
                    return 200, public_job(collectors.legacy_get(cluster, identity, now))
                if method == 'POST' and path[4:] == ['kill']:
                    from domain import integer
                    from uuid import uuid4
                    now = integer(body.get('now'))
                    job = store.job(cluster, identity)
                    _, receipt = store.kill(cluster, identity, {'requestId':'legacy-' + uuid4().hex,
                                                               'user':job['details']['user']})
                    cid = receipt['commandId']
                    lease = store.claim(cid, {'owner':'connector','now':now,'ttl':1000})
                    try:
                        collectors.dispatch(cid, {'owner':'connector','generation':lease['generation'],'now':now})
                    except Fault as exc:
                        raise Fault(500, 'kill_failed') from exc
                    return 204, None
        if method == 'GET' and path == ['health']:
            return 200, store.health()
        if path == ['clusters']:
            if method == 'POST':
                return store.create_cluster(body)
            if method == 'GET':
                return 200, store.clusters()
        if method == 'GET' and path == ['numClusters']:
            return 200, len(store.clusters())
        if method == 'POST' and len(path) == 3 and path[0] == 'clusters' and path[2] == 'batches':
            return store.batch(path[1], body)
        if method == 'POST' and len(path) == 3 and path[0] == 'clusters' and path[2] == 'history':
            return store.history(path[1], body)
        if method == 'GET' and path == ['jobs']:
            if 'limit' in args:
                args['limit'] = str(number(args['limit'], 1, 100))
            return 200, store.query_jobs(args)
        if len(path) >= 3 and path[0] == 'jobs':
            cluster, identity = path[1:3]
            if method == 'POST' and path[3:] == ['kill']:
                return store.kill(cluster, identity, body)
            if method == 'GET':
                job = store.job(cluster, identity)
                if collectors.exists(cluster):
                    clock = collectors.get(cluster).get('lastNow', int(time.time() * 1000))
                    collectors.rehydrate(cluster, identity, clock)
                if len(path) == 3:
                    return 200, public_job(job)
                if path[3:] == ['conf']:
                    return 200, job['conf']
                if path[3:] == ['counters']:
                    return 200, job['counters']
                if path[3:] == ['tasks']:
                    require(set(args) <= {'limit'}, 400)
                    return 200, sampled_tasks(job, number(args.get('limit', '500'), 1, 500))
        if method == 'GET' and len(path) == 3 and path[0] == 'flows':
            store.cluster_exists(path[1])
            return 200, flow_view(store.selected(path[1]), path[1], path[2])
        if method == 'GET' and path == ['commands']:
            require(set(args) <= {'cluster'}, 400)
            return 200, [command_view(command) for command in store.commands(args.get('cluster'))]
        if method == 'POST' and len(path) == 3 and path[0] == 'commands':
            if path[2] == 'claim':
                return 200, store.claim(path[1], body)
            if path[2] == 'ack':
                return 200, store.acknowledge(path[1], body)
        if method == 'GET' and path == ['events']:
            return 200, store.read_events(*self.event_arguments(args))
        if method == 'POST' and path == ['events', 'compact']:
            return 200, store.compact(body)
        raise Fault(404, 'not_found')

    do_GET = do_POST = dispatch


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--data-dir', required=True)
    parser.add_argument('--debug', action='store_true')
    args = parser.parse_args()
    store = Store(args.data_dir)
    store.collectors = Collectors(store)
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        server.daemon_threads = True
        server.store = store
        server.debug = args.debug
        threading.Thread(target=store.collectors.background, daemon=True).start()
        server.serve_forever()


if __name__ == '__main__':
    main()
