"""HTTP-only deterministic acceptance. No application imports or storage inspection."""
import contextlib
from datetime import datetime, timedelta
from urllib.parse import urlencode
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
APP = '/app/solar-api'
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
    started = time.monotonic()
    def expire():
        if conn.sock is not None:
            try:
                conn.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
    timer = threading.Timer(timeout, expire)
    timer.daemon = True
    timer.start()
    try:
        conn.request(method, path, body=body, headers={'Content-Type': 'application/json'})
        res = conn.getresponse()
        content_type = res.getheader('Content-Type', '').split(';')[0].strip().lower()
        data = res.read(65537)
        if time.monotonic() - started > timeout:
            raise Failure(f'HTTP {method} {path}: request exceeded {timeout}s deadline')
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
        timer.cancel()
        conn.close()


class App:
    def __init__(self, root, label):
        self.root = root
        self.label = label
        self.state = root / 'new state directory'
        self.p = None
        self.number = 0

    def start(self):
        self.number += 1
        self.port = port()
        self.out = (LOG / f'{self.label}-{self.number}-app.log').open('wb')
        started = time.monotonic()
        try:
            self.p = subprocess.Popen([APP, '--host', '127.0.0.1', '--port', str(self.port), '--data-dir', str(self.state)], cwd=self.root, stdout=self.out, stderr=subprocess.STDOUT, start_new_session=True)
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
def running(label='case'):
    with tempfile.TemporaryDirectory(prefix='api02 case ') as d:
        app = App(Path(d), label)
        try:
            app.start()
            yield app
        finally:
            app.stop(strict=False)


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
        json.loads(Path('/fixtures/readings.json').read_text())
    finally:
        server.shutdown();server.server_close();thread.join(timeout=2)
    print('PASS verifier_environment_probe',flush=True)


# All expectations below are computed solely from verifier-owned request data.

LO = '2000-01-01T00:00:00Z'
HI = '2099-12-31T23:59:59Z'


def reading(t, g, c, b):
    return {'timestamp': t, 'generation_w': g, 'consumption_w': c, 'battery_percent': b}


def write(app, row):
    app.call('POST', '/api/readings', row, row)


def current(app, rows):
    app.call('GET', '/api/current', expected={'reading': max(rows, key=lambda r: r['timestamp']) if rows else None})


def history(app, rows, lo=LO, hi=HI):
    expected = sorted([r for r in rows if lo <= r['timestamp'] < hi], key=lambda r: r['timestamp'])
    app.call('GET', '/api/history?' + urlencode({'from': lo, 'to': hi}), expected={'readings': expected})


def aggregate(app, rows, lo=LO, hi=HI, interval='hour'):
    # Calendar buckets via datetime, independent of the application's string slicing.
    groups = {}
    for row in rows:
        if lo <= row['timestamp'] < hi:
            dt = datetime.strptime(row['timestamp'], '%Y-%m-%dT%H:%M:%SZ')
            start = dt.replace(minute=0, second=0)
            if interval == 'day':
                start = start.replace(hour=0)
            groups.setdefault(start, []).append(row)
    buckets = []
    for start in sorted(groups):
        group = groups[start]
        buckets.append({'start': start.strftime('%Y-%m-%dT%H:%M:%SZ'), 'count': len(group),
                        'generation_w_avg': sum(r['generation_w'] for r in group) // len(group),
                        'consumption_w_avg': sum(r['consumption_w'] for r in group) // len(group),
                        'battery_percent_last': max(group, key=lambda r:r['timestamp'])['battery_percent']})
    app.call('GET', '/api/aggregate?' + urlencode({'from': lo, 'to': hi, 'interval': interval}), expected={'interval': interval, 'buckets': buckets})


def snapshot(app, rows):
    current(app, rows)
    history(app, rows)
    aggregate(app, rows)
    aggregate(app, rows, interval='day')


def seed(app):
    rows = [reading('2028-02-29T12:59:59Z', 1001, 801, 80),
            reading('2028-03-01T00:00:00Z', 3000, 1111, 70),
            reading('2028-02-29T12:01:00Z', 1000, 600, 10),
            reading('2028-02-29T15:20:30Z', 9000, 3, 20),
            reading('2027-12-31T23:59:59Z', 7, 9, 0),
            reading('2028-01-01T00:00:00Z', 0, 0, 100)]
    for row in rows:
        write(app, row)
    return rows


def public():
    rows = json.loads(Path('/fixtures/readings.json').read_text())
    with running('public') as app:
        for i, row in enumerate(rows):
            write(app, row)
            current(app, rows[:i+1])
        history(app, rows, '2026-01-01T10:00:00Z', '2026-01-01T11:00:00Z')
        # Literal published output also checks the independent expectation helper.
        app.call('GET', '/api/aggregate?from=2026-01-01T10:00:00Z&to=2026-01-01T11:00:00Z&interval=hour', expected={'interval':'hour','buckets':[{'start':'2026-01-01T10:00:00Z','count':2,'generation_w_avg':1100,'consumption_w_avg':700,'battery_percent_last':50}]})


def a1():
    with running('A1') as app:
        snapshot(app, [])
        app.stop()


def a2():
    with running('A2') as app:
        rows = seed(app)
        for t in ['2000-01-01T00:00:00Z','2000-02-29T23:59:59Z','2099-12-31T23:59:58Z']:
            r = reading(t, 1000000000, 0, 100)
            write(app,r); rows.append(r)
        history(app,rows)
        # Maximum timestamp is valid even though no legal query upper bound follows it.
        r=reading(HI,0,1000000000,0)
        write(app,r);rows.append(r)
        current(app,rows)


def a3():
    with running('A3') as app:
        rows=[reading('2026-01-01T10:05:00Z',1000,600,40),
              reading('2026-01-01T11:05:00Z',2000,900,60),
              reading('2026-01-01T10:35:00Z',1200,800,50)]
        for i,r in enumerate(rows):
            write(app,r)
            history(app,rows[:i+1])
            current(app,rows[:i+1])


def a4():
    with running('A4') as app:
        rows=[]
        current(app,rows)
        next_poll=time.monotonic()
        for i in range(3):
            row=reading(f'2032-06-01T01:00:0{i}Z',700+i,900-i,i+5)
            write(app,row);rows.append(row)
            current(app,rows)  # Visibility is measured after the successful response.
            next_poll+=1
            time.sleep(max(0,next_poll-time.monotonic()))
            current(app,rows)
            history(app,rows)
        aggregate(app,rows)


def a5():
    with running('A5') as app:
        original=reading('2030-05-10T01:02:03Z',1000,600,40)
        write(app,original);write(app,original)
        snapshot(app,[original])
        replacement=reading(original['timestamp'],900,700,45)
        write(app,replacement)
        snapshot(app,[replacement])
        newer=reading('2030-05-10T01:50:00Z',300,500,90)
        write(app,newer)
        old_zero=reading(original['timestamp'],0,0,0)
        write(app,old_zero)
        snapshot(app,[old_zero,newer])
        new_zero=reading(newer['timestamp'],0,0,100)
        write(app,new_zero)
        snapshot(app,[old_zero,new_zero])


def a6():
    with running('A6') as app:
        times=['2027-12-31T23:59:58Z','2027-12-31T23:59:59Z','2028-01-01T00:00:00Z','2028-01-01T00:00:01Z','2028-01-01T00:00:02Z']
        rows=[reading(t,i*13,i*7,i) for i,t in enumerate(times)]
        for r in reversed(rows):write(app,r)
        for lo,hi in [(times[1],times[3]),(times[2],times[3]),(LO,'2000-01-02T00:00:00Z')]:
            history(app,rows,lo,hi)


def a7():
    with running('A7') as app:
        rows=seed(app)
        # Three huge values in one bucket exercise sums above signed 32 bits.
        rows += [reading(f'2028-02-29T12:{m}:00Z',1000000000,1000000000,55) for m in ['03','04','05']]
        for r in rows[-3:]:write(app,r)
        aggregate(app,rows)
        aggregate(app,rows,'2028-02-29T12:00:00Z','2028-02-29T13:00:00Z')
        # Narrow subrange excludes the other points in this hour.
        aggregate(app,rows,'2028-02-29T12:59:58Z','2028-02-29T13:00:00Z')
    with running('A7-fraction') as app:
        rows=[reading('2029-07-04T02:59:59Z',1001,604,99),reading('2029-07-04T02:00:01Z',1000,601,1)]
        for r in rows:write(app,r)
        aggregate(app,rows)


def a8():
    with running('A8') as app:
        rows=seed(app)
        aggregate(app,rows,interval='day')
        aggregate(app,rows,'2027-12-31T23:59:59Z','2028-01-01T00:00:01Z','day')
        aggregate(app,rows,'2028-02-29T00:00:00Z','2028-03-01T00:00:00Z','day')
    with running('A8-scale') as app:
        start=datetime(2031,4,1)
        rows=[reading((start+timedelta(seconds=i*3607)).strftime('%Y-%m-%dT%H:%M:%SZ'),1000000000,1000000000-i,i%101) for i in range(200)]
        for r in reversed(rows):write(app,r)
        snapshot(app,rows)


def a9():
    with running('A9') as app:
        rows=[reading('2026-01-01T10:05:00Z',1000,600,40),reading('2026-01-01T10:35:00Z',1200,800,50),reading('2026-01-01T10:55:00Z',9000,9000,99)]
        for r in reversed(rows):write(app,r)
        for interval in ['hour','day']:
            aggregate(app,rows,'2026-01-01T10:20:00Z','2026-01-01T10:50:00Z',interval)
            aggregate(app,rows,'2026-01-01T10:35:00Z','2026-01-01T10:55:00Z',interval)
            aggregate(app,rows,'2026-01-01T10:36:00Z','2026-01-01T10:54:00Z',interval)


def a10():
    with running('A10') as app:
        rows=seed(app)
        changed=reading(rows[0]['timestamp'],0,333,99)
        write(app,changed);rows[0]=changed
        snapshot(app,rows)
        original=app.state
        app.stop();app.start()
        snapshot(app,rows)
        app.stop();app.state=app.root/'another empty state';app.start()
        snapshot(app,[])
        app.stop();app.state=original;app.start()
        snapshot(app,rows)
        app.stop()


def invalid_cases():
    base=reading('2035-08-09T01:02:03Z',17,19,21)
    yield 'json','POST','/api/readings',None,b'{'
    for v in [[],None,True,42,'text']:
        yield 'object_'+type(v).__name__,'POST','/api/readings',None,json.dumps(v).encode()
    for field,upper in [('generation_w',1000000000),('consumption_w',1000000000),('battery_percent',100)]:
        d=dict(base);del d[field]
        yield field+'_missing','POST','/api/readings',d,None
        for label,v in [('bool',True),('string','12'),('decimal',1.0),('fraction',1.5),('negative',-1),('over',upper+1),('null',None),('array',[])]:
            yield field+'_'+label,'POST','/api/readings',{**base,field:v},None
    bad_times=['2026-02-29T00:00:00Z','2026-04-31T00:00:00Z','2028-02-30T00:00:00Z','2026-13-01T00:00:00Z','2026-01-00T00:00:00Z','2026-01-01T24:00:00Z','2026-01-01T00:60:00Z','2026-01-01T00:00:60Z','1999-12-31T23:59:59Z','2100-01-01T00:00:00Z','2026-1-01T00:00:00Z','2026-01-01T00:00:00+00:00','2026-01-01T00:00:00.0Z','2026-01-01','']
    d=dict(base);del d['timestamp']
    yield 'timestamp_missing','POST','/api/readings',d,None
    for label,v in [('null',None),('bool',True),('number',123),('array',[])]+[(str(i),t) for i,t in enumerate(bad_times)]:
        yield 'timestamp_'+label,'POST','/api/readings',{**base,'timestamp':v},None
    # Both query endpoints independently validate both bounds, including calendar validity.
    for endpoint in ['/api/history','/api/aggregate']:
        suffix='history' if endpoint.endswith('history') else 'aggregate'
        valid={'from':'2035-08-09T00:00:00Z','to':'2035-08-10T00:00:00Z'}
        if suffix=='aggregate':valid['interval']='hour'
        for key in ['from','to']:
            q=dict(valid);del q[key]
            yield suffix+'_'+key+'_missing','GET',endpoint+'?'+urlencode(q),None,None
            for i,v in enumerate(bad_times):
                yield suffix+'_'+key+'_bad_'+str(i),'GET',endpoint+'?'+urlencode({**valid,key:v}),None,None
        for label,q in [('equal',{**valid,'to':valid['from']}),('reversed',{**valid,'from':valid['to'],'to':valid['from']})]:
            yield suffix+'_'+label,'GET',endpoint+'?'+urlencode(q),None,None
    for label,extra in [('missing',{}),('empty',{'interval':''}),('unknown',{'interval':'week'}),('case',{'interval':'Hour'})]:
        q={'from':'2035-08-09T00:00:00Z','to':'2035-08-10T00:00:00Z',**extra}
        yield 'interval_'+label,'GET','/api/aggregate?'+urlencode(q),None,None


def invalid(label,method,path,payload,raw):
    with running('A11-'+label) as app:
        baseline=reading('2035-08-09T01:02:03Z',17,19,21)
        write(app,baseline)
        app.call(method,path,payload,{'error':'invalid_request'},400,raw)
        snapshot(app,[baseline])
        recovery=reading('2035-08-09T02:00:00Z',9,7,3)
        write(app,recovery)
        snapshot(app,[baseline,recovery])


def main():
    LOG.mkdir(parents=True,exist_ok=True)
    probe()
    if not Path(APP).is_file() or not os.access(APP,os.X_OK):
        print('FAIL app_missing: A1 requires executable /app/solar-api',flush=True)
        return 1
    cases=[('A12_public_example',public),('A1_start_empty',a1),('A2_history_integrity',a2),
           ('A3.current_after_late_sample',a3),('A4_continuous_polling',a4),('A5_replace_idempotent',a5),
           ('A6_history_range',a6),('A7_hour_buckets',a7),('A8_day_buckets_scale',a8),
           ('A9_filter_before_bucket',a9),('A10_restart_isolation',a10)]
    for label,method,path,payload,raw in invalid_cases():
        cases.append(('A11.'+label,lambda l=label,m=method,p=path,b=payload,r=raw:invalid(l,m,p,b,r)))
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
