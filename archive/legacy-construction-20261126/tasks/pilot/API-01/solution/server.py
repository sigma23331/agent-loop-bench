#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit, parse_qs


def month(x):
    return isinstance(x, str) and re.fullmatch(r'20[0-9]{2}-(0[1-9]|1[0-2])', x) is not None


def interval(a, b):
    if not month(a) or not month(b) or a > b:
        raise ValueError('interval')
    return a, b


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', required=True)
    ap.add_argument('--port', type=int, required=True)
    ap.add_argument('--companies', required=True)
    ap.add_argument('--data-dir', required=True)
    args = ap.parse_args()
    companies = {c['id']: c for c in json.loads(Path(args.companies).read_text())['companies']}
    directory = Path(args.data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    state = directory / 'records.json'
    records = json.loads(state.read_text()) if state.exists() else []

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, obj):
            data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def body(self):
            obj = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))))
            if type(obj) is not dict:
                raise ValueError('object')
            return obj

        def do_GET(self):
            self.handle_request('GET')

        def do_PUT(self):
            self.handle_request('PUT')

        def do_POST(self):
            self.handle_request('POST')

        def handle_request(self, method):
            nonlocal records
            try:
                url = urlsplit(self.path)
                if method == 'GET' and url.path == '/health':
                    self.reply(200, {'status': 'ok'})
                    return
                match = re.fullmatch(r'/api/companies/([^/]+)/financials(?:/([^/]+))?', url.path)
                if match and method in ('GET', 'PUT'):
                    cid, period = match.groups()
                    if cid not in companies:
                        raise KeyError(cid)
                    if method == 'PUT':
                        data = self.body()
                        if not month(period) or any(type(data.get(k)) is not int or not 0 <= data[k] <= 1000000000 for k in ('revenue', 'expenses')):
                            raise ValueError('record')
                        row = {'company_id': cid, 'period': period, 'revenue': data['revenue'], 'expenses': data['expenses'], 'profit': data['revenue'] - data['expenses']}
                        updated = [r for r in records if (r['company_id'], r['period']) != (cid, period)]
                        updated.append(row)
                        temp = state.with_suffix('.tmp')
                        with temp.open('w') as f:
                            json.dump(updated, f)
                            f.flush()
                            os.fsync(f.fileno())
                        temp.replace(state)
                        records = updated
                        self.reply(200, row)
                    else:
                        query = parse_qs(url.query, keep_blank_values=True)
                        lo, hi = interval(query.get('from', [None])[0], query.get('to', [None])[0]) if query else ('2000-01', '2099-12')
                        rows = [{k: r[k] for k in ('period', 'revenue', 'expenses', 'profit')} for r in records if r['company_id'] == cid and lo <= r['period'] <= hi]
                        self.reply(200, {'company': companies[cid], 'records': sorted(rows, key=lambda r: r['period'])})
                    return
                if method == 'POST' and url.path == '/api/reports':
                    data = self.body()
                    lo, hi = interval(data.get('from'), data.get('to'))
                    ids = data.get('company_ids', list(companies))
                    metrics = data.get('metrics', ['revenue', 'expenses', 'profit'])
                    for values in (ids, metrics):
                        if type(values) is not list or not values or any(type(v) is not str for v in values) or len(set(values)) != len(values):
                            raise ValueError('selection')
                    if any(m not in ('revenue', 'expenses', 'profit') for m in metrics):
                        raise ValueError('metric')
                    if any(cid not in companies for cid in ids):
                        raise KeyError('company')
                    rows = []
                    for cid in sorted(ids):
                        values = {m: sum(r[m] for r in records if r['company_id'] == cid and lo <= r['period'] <= hi) for m in metrics}
                        rows.append({**companies[cid], 'values': values})
                    self.reply(200, {'from': lo, 'to': hi, 'companies': rows, 'totals': {m: sum(r['values'][m] for r in rows) for m in metrics}})
                    return
                self.reply(404, {'error': 'not_found'})
            except KeyError:
                self.reply(404, {'error': 'company_not_found'})
            except (ValueError, TypeError, UnicodeError):
                self.reply(400, {'error': 'invalid_request'})

    HTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == '__main__':
    main()
