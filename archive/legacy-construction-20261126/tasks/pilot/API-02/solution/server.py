#!/usr/bin/env python3
"""Oracle application. Installed only by the oracle stage."""
import argparse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit


def timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(r'20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z', value):
        raise ValueError('timestamp format')
    datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ')
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--data-dir', required=True)
    args = parser.parse_args()
    directory = Path(args.data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    state = directory / 'readings.json'
    records = json.loads(state.read_text()) if state.exists() else {}

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, obj):
            data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            nonlocal records
            if urlsplit(self.path).path != '/api/readings':
                self.reply(404, {'error': 'not_found'})
                return
            try:
                obj = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))))
                if type(obj) is not dict:
                    raise ValueError('object')
                key = timestamp(obj.get('timestamp'))
                for name, maximum in [('generation_w', 1000000000), ('consumption_w', 1000000000), ('battery_percent', 100)]:
                    if type(obj.get(name)) is not int or not 0 <= obj[name] <= maximum:
                        raise ValueError(name)
                row = {k: obj[k] for k in ('timestamp', 'generation_w', 'consumption_w', 'battery_percent')}
                updated = dict(records)
                # Move a replaced key to arrival order too; event-time selection is separate.
                updated.pop(key, None)
                updated[key] = row
                temporary = state.with_suffix('.tmp')
                with temporary.open('w') as f:
                    json.dump(updated, f)
                    f.flush()
                    os.fsync(f.fileno())
                temporary.replace(state)
                records = updated
                self.reply(200, row)
            except (ValueError, TypeError, UnicodeError):
                self.reply(400, {'error': 'invalid_request'})

        def do_GET(self):
            try:
                url = urlsplit(self.path)
                if url.path == '/health':
                    self.reply(200, {'status': 'ok'})
                elif url.path == '/api/current':
                    current = records[max(records)] if records else None
                    self.reply(200, {'reading': current})
                elif url.path in ('/api/history', '/api/aggregate'):
                    query = parse_qs(url.query, keep_blank_values=True)
                    lo = timestamp(query.get('from', [None])[0])
                    hi = timestamp(query.get('to', [None])[0])
                    if lo >= hi:
                        raise ValueError('range')
                    rows = [records[t] for t in sorted(records) if lo <= t < hi]
                    if url.path == '/api/history':
                        self.reply(200, {'readings': rows})
                        return
                    interval = query.get('interval', [None])[0]
                    if interval not in ('hour', 'day'):
                        raise ValueError('interval')
                    groups = {}
                    for row in rows:
                        t = row['timestamp']
                        start = t[:13] + ':00:00Z' if interval == 'hour' else t[:10] + 'T00:00:00Z'
                        groups.setdefault(start, []).append(row)
                    buckets = []
                    for start, group in groups.items():
                        buckets.append({'start': start, 'count': len(group),
                                        'generation_w_avg': sum(r['generation_w'] for r in group) // len(group),
                                        'consumption_w_avg': sum(r['consumption_w'] for r in group) // len(group),
                                        'battery_percent_last': group[-1]['battery_percent']})
                    self.reply(200, {'interval': interval, 'buckets': buckets})
                else:
                    self.reply(404, {'error': 'not_found'})
            except (ValueError, TypeError):
                self.reply(400, {'error': 'invalid_request'})

    HTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == '__main__':
    main()
