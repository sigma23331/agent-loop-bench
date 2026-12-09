"""HTTP-only deterministic acceptance. No application imports or storage inspection."""
import contextlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import itertools
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import threading
import time
import traceback

LOG = Path('/logs/verifier')
APP = '/app/finance-api'
METRICS = ['revenue', 'expenses', 'profit']
HIDDEN = [{'id': 'z-last', 'name': '尾公司'}, {'id': 'a_first', 'name': '第一家公司'}, {'id': 'mid9', 'name': '中间公司'}, {'id': 'no_data', 'name': '未录入'}]
TRANSCRIPT = []


class Failure(Exception):
    pass


def equal(actual, expected, label):
    # Canonical JSON comparison preserves bool/int and int/float distinctions.
    def canonical(v):
        return json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    if canonical(actual) != canonical(expected):
        raise Failure(f'{label}: expected {expected!r}, got {actual!r}')


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def request(p, method, path, payload=None, raw=None, timeout=2):
    body = raw if raw is not None else (json.dumps(payload).encode() if payload is not None else None)
    conn = http.client.HTTPConnection('127.0.0.1', p, timeout=timeout)
    try:
        conn.request(method, path, body=body, headers={'Content-Type': 'application/json'})
        res = conn.getresponse()
        content_type = res.getheader('Content-Type', '').split(';')[0].strip().lower()
        data = res.read(65537)
        if content_type != 'application/json':
            raise Failure(f'{method} {path}: Content-Type {content_type!r}')
        if len(data) > 65536:
            raise Failure('response exceeds bounded expected result size')
        try:
            obj = json.loads(data)
        except (ValueError, UnicodeError) as exc:
            raise Failure(f'{method} {path}: invalid JSON {data[:200]!r}') from exc
        TRANSCRIPT.append({'method': method, 'path': path, 'request': body.decode() if body else None, 'status': res.status, 'response': obj})
        return res.status, obj
    except (OSError, http.client.HTTPException) as exc:
        raise Failure(f'HTTP {method} {path}: {type(exc).__name__}: {exc}') from exc
    finally:
        conn.close()


class App:
    def __init__(self, root, companies, label):
        self.root = root
        self.companies = companies
        self.label = label
        self.roster = root / 'company input.json'
        self.roster.write_text(json.dumps({'companies': companies}, ensure_ascii=False))
        self.state = root / 'new state directory'
        self.p = None
        self.number = 0

    def start(self):
        self.number += 1
        self.port = port()
        self.out = (LOG / f'{self.label}-{self.number}-app.log').open('wb')
        started = time.monotonic()
        try:
            self.p = subprocess.Popen([APP, '--host', '127.0.0.1', '--port', str(self.port), '--companies', str(self.roster), '--data-dir', str(self.state)], cwd=self.root, stdout=self.out, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as exc:
            self.out.close()
            raise Failure(f'app_start: {exc}') from exc
        last = ''
        while time.monotonic() - started < 5:
            if self.p.poll() is not None:
                raise Failure(f'app_start: exited {self.p.returncode}; see {self.label}-{self.number}-app.log')
            try:
                left = max(.01, 5 - (time.monotonic() - started))
                status, obj = request(self.port, 'GET', '/health', timeout=min(.2, left))
                equal(status, 200, 'health status')
                equal(obj, {'status': 'ok'}, 'health body')
                return
            except Failure as exc:
                last = str(exc)
                time.sleep(.03)
        raise Failure(f'app_start: not ready in 5s: {last}')

    def stop(self, strict=True):
        timed_out = False
        if self.p is not None:
            try:
                os.killpg(self.p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                self.p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                timed_out = True
            finally:
                # Clean descendants even if foreground parent already exited.
                try:
                    os.killpg(self.p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                self.p.wait(timeout=2)
                self.p = None
                self.out.close()
        if strict and timed_out:
            raise Failure('app_exit: did not exit within 3s of SIGTERM')

    def call(self, method, path, payload=None, expected=None, status=200, raw=None):
        if self.p.poll() is not None:
            raise Failure(f'app_process: exited {self.p.returncode}')
        code, obj = request(self.port, method, path, payload, raw)
        equal(code, status, f'{method} {path} status')
        if expected is not None:
            equal(obj, expected, f'{method} {path} body')
        return obj


@contextlib.contextmanager
def running(companies=HIDDEN, label='case'):
    with tempfile.TemporaryDirectory(prefix='api01 case ') as d:
        app = App(Path(d), companies, label)
        try:
            app.start()
            yield app
        finally:
            app.stop(strict=False)


def row(period, revenue, expenses):
    return dict(period=period, revenue=revenue, expenses=expenses, profit=revenue-expenses)


def put(app, cid, period, revenue, expenses):
    app.call('PUT', f'/api/companies/{cid}/financials/{period}', dict(revenue=revenue, expenses=expenses), {'company_id': cid, **row(period, revenue, expenses)})


def get(app, cid, rows, query=''):
    company = next(c for c in app.companies if c['id'] == cid)
    return app.call('GET', f'/api/companies/{cid}/financials'+query, expected={'company': company, 'records': rows})


def report(app, records, lo='2026-01', hi='2026-12', ids=None, metrics=None):
    payload = {'from': lo, 'to': hi}
    if ids is not None:
        payload['company_ids'] = ids
    if metrics is not None:
        payload['metrics'] = metrics
    chosen = [c for c in app.companies if ids is None or c['id'] in ids]
    # Independent expected calculation from verifier inputs, never application state.
    rows = []
    for company in sorted(chosen, key=lambda c: c['id']):
        rev = exp = 0
        for cid, period, r, e in records:
            if cid == company['id'] and lo <= period <= hi:
                rev += r
                exp += e
        all_values = dict(revenue=rev, expenses=exp, profit=rev-exp)
        rows.append({**company, 'values': {m: all_values[m] for m in (metrics or METRICS)}})
    expected = {'from': lo, 'to': hi, 'companies': rows, 'totals': {m: sum(c['values'][m] for c in rows) for m in (metrics or METRICS)}}
    return app.call('POST', '/api/reports', payload, expected)


def seed(app):
    records = [('mid9', '2026-12', 71, 82), ('a_first', '2026-01', 111, 20), ('z-last', '2025-12', 900, 1), ('mid9', '2026-01', 3, 5), ('a_first', '2026-12', 7, 30), ('z-last', '2027-01', 8, 2), ('z-last', '2026-02', 600, 50)]
    for values in records:
        put(app, *values)
    return records


def public():
    companies = json.loads(Path('/fixtures/companies.json').read_text())['companies']
    with running(companies, 'public') as app:
        put(app, 'alpha', '2026-01', 10000, 7000)
        put(app, 'beta', '2026-01', 6000, 8000)
        get(app, 'alpha', [row('2026-01', 10000, 7000)])
        report(app, [('alpha','2026-01',10000,7000),('beta','2026-01',6000,8000)], '2026-01','2026-01',['beta','alpha'],['revenue','profit'])


def a1():
    with running(label='A1') as app:
        app.stop()


def a2():
    with running(label='A2') as app:
        records = seed(app)
        for c in app.companies:
            rows = sorted([row(p,r,e) for cid,p,r,e in records if cid == c['id']], key=lambda x:x['period'])
            get(app,c['id'],rows)


def a3():
    with running(label='A3') as app:
        for r,e in [(10000,7000),(10000,7000),(9000,8000)]:
            put(app,'a_first','2026-01',r,e)
        # Both observations run, so the append-only mutant documents both failures.
        errors = []
        for check in [lambda:get(app,'a_first',[row('2026-01',9000,8000)]),lambda:report(app,[('a_first','2026-01',9000,8000)])]:
            try: check()
            except Failure as exc: errors.append(str(exc))
        if errors: raise Failure('replacement/idempotency: '+'; '.join(errors))
        put(app,'a_first','2026-01',0,0)
        get(app,'a_first',[row('2026-01',0,0)])


def a4():
    with running(label='A4') as app:
        periods=['2025-12','2026-01','2026-02','2026-03','2026-12','2027-01']
        for i,p in reversed(list(enumerate(periods))): put(app,'a_first',p,i+2,i)
        rows=[row(p,i+2,i) for i,p in enumerate(periods)]
        for lo,hi in [('2026-01','2026-12'),('2026-02','2026-02'),('2025-12','2026-01'),('2000-01','2000-01')]:
            get(app,'a_first',[r for r in rows if lo<=r['period']<=hi],f'?from={lo}&to={hi}')
        get(app,'a_first',rows)


def a5():
    with running(label='A5') as app: report(app,seed(app))


def a6():
    with running(label='A6') as app:
        records=seed(app)
        for ids in [['mid9','no_data'],['no_data','mid9'],['z-last','mid9']]: report(app,records,'2026-02','2026-12',ids)


def a7():
    with running(label='A7') as app:
        records=seed(app)
        for n in (1,2,3):
            for ms in itertools.combinations(METRICS,n): report(app,records,metrics=list(reversed(ms)))


def a8():
    boundary=[{'id':'a','name':'单'}, {'id':'z123456789012345','name':'财'*40}]
    with running(boundary,'A8') as app:
        report(app,[],'2000-01','2099-12')
        records=[('a','2000-01',0,1),('a','2099-12',1000000000,0),('z123456789012345','2000-01',1000000000,1000000000),('z123456789012345','2099-12',1000000000,1000000000)]
        for values in records: put(app,*values)
        report(app,records,'2000-01','2099-12')
    # A one-company roster must not acquire hard-coded companies.
    with running([{'id':'only','name':'唯一'}],'A8-single') as app: report(app,[])
    roster=[{'id':f'c{i:02d}','name':f'公司{i}'} for i in range(20)]
    with running(roster,'A8-scale') as app:
        records=[(c['id'],f'2026-{m:02d}',1000000000,1) for c in roster for m in range(1,11)]
        for values in records: put(app,*values)
        report(app,records)


def a9():
    with running(label='A9') as app:
        records=seed(app)
        put(app,'a_first','2026-01',99,88)
        records=[(cid,p,99,88) if (cid,p)==('a_first','2026-01') else (cid,p,r,e) for cid,p,r,e in records]
        report(app,records)
        app.stop()
        app.start()
        report(app,records)
        get(app,'a_first',[row('2026-01',99,88),row('2026-12',7,30)])
        original=app.state
        app.stop()
        app.state=app.root/'other empty directory'
        app.start()
        get(app,'a_first',[])
        report(app,[])
        app.stop()
        app.state=original
        app.start()
        report(app,records)
        # Exercise graceful timeout after the final queries too.
        app.stop()


def a10_case(label, method, path, payload=None, raw=None):
    with running(label='A10-'+label) as app:
        put(app,'a_first','2026-01',17,19)
        app.call(method,path,payload,{'error':'invalid_request'},400,raw)
        get(app,'a_first',[row('2026-01',17,19)])
        report(app,[('a_first','2026-01',17,19)])
        # Valid same-value write checks recovery without exercising A3 again.
        put(app,'mid9','2026-02',9,7)
        get(app,'mid9',[row('2026-02',9,7)])


def invalid_cases():
    write='/api/companies/a_first/financials/2026-01'
    for endpoint,method in [(write,'PUT'),('/api/reports','POST')]:
        suffix='put' if method=='PUT' else 'report'
        yield f'json_{suffix}',method,endpoint,None,b'{'
        for value in [[],None,True,42,'text']:
            yield f'object_{suffix}_{type(value).__name__}',method,endpoint,None,json.dumps(value).encode()
    for key in ['revenue','expenses']:
        for label,value in [('bool',True),('string','12'),('float',1.5),('decimal',1.0),('negative',-1),('over',1000000001),('null',None),('array',[])]:
            payload=dict(revenue=17,expenses=19);payload[key]=value
            yield f'{key}_{label}','PUT',write,payload,None
        payload=dict(revenue=17,expenses=19);del payload[key]
        yield f'{key}_missing','PUT',write,payload,None
    for p in ['2026-00','2026-13','1999-12','2100-01','2026-1','x']:
        yield 'month_'+p,'PUT','/api/companies/a_first/financials/'+p,dict(revenue=1,expenses=2),None
    for label,query in [('from_only','?from=2026-01'),('to_only','?to=2026-01'),('reversed','?from=2026-12&to=2026-01'),('bad_from','?from=2026-13&to=2027-01'),('bad_to','?from=2026-01&to=2026-00')]:
        yield 'query_'+label,'GET','/api/companies/a_first/financials'+query,None,None
    valid={'from':'2026-01','to':'2026-12'}
    for k in ['from','to']:
        d=dict(valid);del d[k];yield k+'_missing','POST','/api/reports',d,None
        for label,v in [('type',7),('null',None),('month','2026-13')]:
            yield k+'_'+label,'POST','/api/reports',{**valid,k:v},None
    yield 'range_reversed','POST','/api/reports',{'from':'2026-12','to':'2026-01'},None
    for k,good in [('company_ids','a_first'),('metrics','profit')]:
        for label,v in [('empty',[]),('duplicate',[good,good]),('string',good),('null',None),('element',[2])]:
            yield k+'_'+label,'POST','/api/reports',{**valid,k:v},None
    yield 'unknown_metric','POST','/api/reports',{**valid,'metrics':['turnover']},None


def a11():
    with running(label='A11') as app:
        put(app,'a_first','2026-01',31,32)
        for method,path,body in [('GET','/api/companies/unknown/financials',None),('PUT','/api/companies/unknown/financials/2026-01',dict(revenue=1,expenses=2)),('POST','/api/reports',{'from':'2026-01','to':'2026-12','company_ids':['a_first','unknown']})]:
            app.call(method,path,body,{'error':'company_not_found'},404)
            get(app,'a_first',[row('2026-01',31,32)])
            report(app,[('a_first','2026-01',31,32)])


def probe():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(b'{"probe":true}')
        def log_message(self,*args): pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        code,obj=request(server.server_port,'GET','/')
        equal((code,obj),(200,{'probe':True}),'HTTP probe')
        result=subprocess.run(['/bin/sh','-c','exit 7'],capture_output=True,timeout=2)
        equal(result.returncode,7,'process probe')
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'probe';p.write_text('ok');equal(p.read_text(),'ok','filesystem probe')
        json.loads(Path('/fixtures/companies.json').read_text())
    finally:
        server.shutdown();server.server_close();thread.join(timeout=2)
    print('PASS verifier_environment_probe',flush=True)


def main():
    LOG.mkdir(parents=True,exist_ok=True)
    probe()
    if not Path(APP).is_file() or not os.access(APP,os.X_OK):
        print('FAIL app_missing: A1 requires executable /app/finance-api',flush=True)
        return 1
    cases=[('A12_public_example',public),('A1_start',a1),('A2_query',a2),('A3_replace_idempotent',a3),('A4_period_filter',a4),('A5_consolidate',a5),('A6_compare',a6),('A7_projection',a7),('A8_empty_precision_scale',a8),('A9_restart_isolation',a9)]
    for label,method,path,payload,raw in invalid_cases():
        cases.append(('A10.'+label,lambda l=label,m=method,p=path,b=payload,r=raw:a10_case(l,m,p,b,r)))
    cases.append(('A11_unknown_company',a11))
    failures=[]
    for label,fn in cases:
        try:
            fn()
            print('PASS '+label,flush=True)
        except Failure as exc:
            failures.append(label)
            print(f'FAIL {label}: {exc}',flush=True)
        finally:
            (LOG/'http-transcript.json').write_text(json.dumps(TRANSCRIPT,ensure_ascii=False,indent=2))
    (LOG/'checks.json').write_text(json.dumps({'passed':len(cases)-len(failures),'total':len(cases),'failed':failures},indent=2))
    return int(bool(failures))


if __name__=='__main__':
    try:
        result=main()
    except Exception:
        print('ERROR verifier_environment: unexpected checker or fixture failure',flush=True)
        traceback.print_exc()
        result=2
    raise SystemExit(result)
