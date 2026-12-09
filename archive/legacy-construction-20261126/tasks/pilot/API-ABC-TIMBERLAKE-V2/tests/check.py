"""Black-box contract checks with independent arithmetic, graph and event expectations."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode


class Failure(Exception):
    pass


def eq(actual, expected, label='value'):
    if actual != expected:
        raise Failure(f'{label}: expected {expected!r}, got {actual!r}')


class Service:
    def __init__(self, entry, directory):
        self.entry, self.directory = entry, directory
        with closing(socket.socket()) as sock:
            sock.bind(('127.0.0.1', 0))
            self.port = sock.getsockname()[1]
        self.process = None

    def start(self):
        self.process = subprocess.Popen([self.entry, '--host', '127.0.0.1', '--port', str(self.port),
                                         '--data-dir', self.directory], cwd='/tmp',
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise Failure('startup process exited')
            try:
                self.api('GET', '/health')
                return
            except OSError:
                time.sleep(.04)
        raise Failure('startup timeout')

    def stop(self):
        if self.process and self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait(5)

    def restart(self):
        self.stop()
        self.start()

    def api(self, method, path, body=None, status=200, raw=None):
        headers = {}
        data = raw
        if body is not None:
            headers['Content-Type'] = 'application/json'
            data = json.dumps(body).encode()
        with closing(HTTPConnection('127.0.0.1', self.port, timeout=5)) as conn:
            conn.request(method, path, data, headers)
            response = conn.getresponse()
            payload = response.read()
            expected = status if isinstance(status, tuple) else (status,)
            if response.status not in expected:
                raise Failure(f'{method} {path}: expected {expected}, got {response.status}, body={payload[:250]!r}')
            eq(response.getheader('Content-Type', '').split(';')[0], 'application/json', 'JSON media')
            try:
                result = json.loads(payload)
            except ValueError as exc:
                raise Failure('invalid JSON response') from exc
            if response.status >= 400:
                eq(isinstance(result.get('error'), str), True, 'error string')
            return result

    def cluster(self, name='east'):
        return self.api('POST', '/clusters', {'name': name}, 201)

    def batch(self, jobs, seq=1, source='live', now=1000, cluster='east', status=201):
        return self.api('POST', f'/clusters/{cluster}/batches',
                        {'source': source, 'sequence': seq, 'now': now, 'jobs': jobs}, status)

    def job(self, identity='job_1_1', cluster='east'):
        return self.api('GET', f'/jobs/{cluster}/{identity}')

    def kill(self, identity='job_1_1', request='k1', user='alice', cluster='east', status=202):
        return self.api('POST', f'/jobs/{cluster}/{identity}/kill', {'requestId': request, 'user': user}, status)

    def claim(self, cid, owner='a', now=1000, ttl=100, status=200):
        return self.api('POST', f'/commands/{cid}/claim', {'owner': owner, 'now': now, 'ttl': ttl}, status)

    def ack(self, cid, owner='a', gen=1, now=1050, outcome='accepted', status=200):
        return self.api('POST', f'/commands/{cid}/ack',
                        {'owner': owner, 'generation': gen, 'now': now, 'outcome': outcome}, status)

    def events(self, after=0, **query):
        return self.api('GET', '/events?' + urlencode({'after': after, **query}))['events']

    def stream(self, after=0, cluster=None, headers=None):
        args = {'after': after}
        if cluster is not None:
            args['cluster'] = cluster
        conn = HTTPConnection('127.0.0.1', self.port, timeout=5)
        conn.request('GET', '/sse?' + urlencode(args), headers=headers or {})
        response = conn.getresponse()
        eq(response.status, 200, 'SSE status')
        eq(response.getheader('Content-Type', '').split(';')[0], 'text/event-stream', 'SSE media')
        eq(response.getheader('Cache-Control'), 'no-cache', 'SSE cache')
        line = response.readline()
        eq(line.startswith(b':'), True, 'immediate SSE handshake')
        return conn, response


def frame(response):
    fields = {}
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        line = response.readline()
        if not line:
            raise Failure('SSE closed before expected event')
        line = line.decode().rstrip('\r\n')
        if not line:
            if 'data' in fields:
                data = json.loads(fields['data'])
                eq(int(fields['id']), data['id'], 'SSE event id')
                eq(fields['event'], data['kind'], 'SSE event kind')
                return data
            continue
        if line.startswith(':'):
            continue
        key, value = line.split(':', 1)
        fields[key] = value.lstrip(' ')
    raise Failure('SSE event timeout')


def task(identity='t1', state='RUNNING', start=900, finish=0, kind='MAP', attempts=None):
    value = {'id': identity, 'type': kind, 'state': state, 'startTime': start, 'finishTime': finish}
    if attempts is not None:
        value['attempts'] = attempts
    return value


def job(identity='job_1_1', state='RUNNING', start=100, finish=0, **extra):
    return {'id': identity, 'name': 'Demo', 'user': 'alice', 'state': state,
            'startTime': start, 'finishTime': finish, **extra}


def ready(s, jobs=None):
    s.cluster()
    s.batch(jobs if jobs is not None else [job(tasks=[task()], flowID='F')])


def c01(s):
    eq(s.api('GET', '/health'), {'revision': 0, 'cursor': 0})
    s.cluster('west');s.cluster()
    eq(s.api('GET', '/numClusters'), 2)
    eq(s.api('GET', '/clusters'), [{'name': 'east'}, {'name': 'west'}])
    s.cluster('empty')
    s.batch([job()])
    eq(s.job()['details']['id'], 'job_1_1')
    eq(s.job('application_1_1'), s.job())
    s.batch([job(user='bob')], cluster='west')
    eq(s.job(cluster='west')['details']['user'], 'bob')
    eq(s.job()['details']['user'], 'alice')
    s.restart()
    eq(s.api('GET', '/numClusters'), 3)
    eq(s.job()['details']['state'], 'RUNNING')


def c02(s):
    s.cluster()
    body = {'source': 'live', 'sequence': 1, 'now': 1000, 'jobs': [job()]}
    first = s.api('POST', '/clusters/east/batches', body, 201)
    checkpoint = s.api('GET', '/health')
    eq(s.api('POST', '/clusters/east/batches', dict(reversed(list(body.items())))), first)
    eq(s.api('GET', '/health'), checkpoint)
    s.batch([job()], seq=3, status=409)
    s.batch([job(name='different')], status=409)
    s.restart()
    eq(s.api('POST', '/clusters/east/batches', body), first)
    s.batch([job()], seq=2)
    eq(s.job()['revision'], 1, 'no-op job version')
    eq(len(s.events()), 1, 'no-op journal')


def c03(s):
    ready(s)
    before = s.api('GET', '/health');old = s.job()
    invalid = job('job_1_2', tasks=[task(start=-1)])
    s.batch([job(name='changed'), invalid], seq=2, status=422)
    eq(s.api('GET', '/health'), before)
    eq(s.job(), old)
    s.restart()
    s.batch([job(name='correct')], seq=2)
    eq(s.job()['details']['name'], 'correct')
    for invalid in [job(state='UNKNOWN'), job(start=True), job('bad'), job(finish=99)]:
        before = s.api('GET', '/health')
        s.batch([invalid], seq=3, status=422)
        eq(s.api('GET', '/health'), before)
    s.batch([job(), job('application_1_1')], seq=3, status=422)
    s.batch([job()], seq=3)


def c04(s):
    conf = '<configuration><property><name>cascading.app.name</name><value>A &amp; B</value></property><property><name>x</name><value>1</value></property><property><name>x</name><value>2</value></property></configuration>'
    raw = job(conf=conf, counters=[{'counterGroupName': 'a.G', 'counter': [
        {'name': 'X', 'totalCounterValue': 10, 'mapCounterValue': 1, 'reduceCounterValue': 2}]},
        {'counterGroupName': 'b.G', 'counter': [{'name': 'X', 'totalCounterValue': 4, 'mapCounterValue': 3, 'reduceCounterValue': 4}]}])
    ready(s, [raw]);s.restart()
    eq(s.api('GET', '/jobs/east/job_1_1/conf')['flags'], {'cascading.app.name': 'A & B', 'x': '2'})
    eq(s.job()['conf']['name'], 'A & B')
    eq(s.api('GET', '/jobs/east/job_1_1/counters'), [{'name': 'G.X', 'total': 14, 'map': 4, 'reduce': 6}])
    before=s.api('GET','/health')
    s.batch([job(conf='<configuration>')], seq=2, status=422)
    eq(s.api('GET','/health'),before)


def c05(s):
    ready(s)
    k=s.kill()['commandId'];s.claim(k)
    finished=job(state='SUCCEEDED',finish=1150,tasks=[task(state='SUCCEEDED',finish=1150)],flowID='F')
    s.batch([finished],source='history',now=1200)
    old=s.job();eq(old['details']['mapsTotalTime'],250)
    eq(s.api('GET','/commands')[0]['state'],'SUPERSEDED')
    s.ack(k,status=409)
    s.batch([job(name='stale',flowID='Other')],seq=2,now=1300)
    eq(s.job(),old)
    s.restart();eq(s.job(),old)
    eq(s.api('GET','/flows/east/F')['state'],'SUCCEEDED')
    eq([e['kind'] for e in s.events()],['job.updated','kill.requested','kill.claimed','job.updated','kill.superseded'])


def c06(s):
    ready(s);s.batch([],seq=2,now=1100)
    eq(s.job()['details']['state'],'GONE')
    eq(s.api('GET','/jobs')['jobs'],[])
    eq(len(s.api('GET','/jobs?includeGone=true')['jobs']),1)
    s.kill(status=409);s.restart()
    s.batch([job(tasks=[task()],flowID='F')],seq=3,now=1200)
    eq(s.job()['details']['mapsTotalTime'],300)
    eq(s.job()['revision'],3)


def c07(s):
    attempts=[{'id':'a0','state':'FAILED','startTime':10,'finishTime':20,'hostname':'node','error':'bad\nstack'},
              {'id':'a1','state':'SUCCEEDED','startTime':30,'finishTime':60}]
    tasks=[task('t1','SUCCEEDED',10,60,attempts=attempts),task('t2','SCHEDULED',5,0),task('r','RUNNING',80,0,kind='REDUCE')]
    ready(s,[job(tasks=tasks)]);d=s.job()['details']
    eq([d[k] for k in ('mapsTotal','mapsCompleted','mapsPending','failedMapAttempts','mapsTotalTime','reducesTotalTime')],[2,1,1,1,40,920])
    eq(d['mapProgress'],.5)
    out=s.api('GET','/jobs/east/job_1_1/tasks?limit=1')
    eq(out['maps'],[[30,60]])
    eq(out['errors']['bad\nstack'],[{'id':'a0','hostname':'node','type':'MAP'}])
    s.restart();eq(s.job()['details'],d)


def c08(s):
    # Independent window oracle, deliberately includes ties and many attempts.
    times=[(40,45),(1,30),(2,7),(5,34),(8,10),(10,12),(50,80),(60,100),(70,110),(90,120),(95,130)]
    ts=[task(f't{i}','SUCCEEDED',a,b) for i,(a,b) in enumerate(times)]
    ready(s,[job(tasks=ts)])
    pairs=sorted([(a,b,f't{i}') for i,(a,b) in enumerate(times)])
    expected=[]
    for k in range(4):
        group=pairs[k*len(pairs)//4:(k+1)*len(pairs)//4]
        best=sorted(group,key=lambda p:(-(p[1]-p[0]),p[0],p[1],p[2]))[0]
        expected.append(list(best[:2]))
    eq(s.api('GET','/jobs/east/job_1_1/tasks?limit=4')['maps'],expected)
    eq(s.job()['details']['mapsTotalTime'],sum(b-a for a,b in times))


def c09(s):
    raw=[job('job_1_1',flowID='F',start=0,finish=10,state='SUCCEEDED'),
         job('job_1_2',flowID='F',parents=['job_1_1'],start=10,finish=30,state='SUCCEEDED'),
         job('job_1_3',flowID='F',parents=['job_1_1','job_1_9'],start=10,finish=30,state='SUCCEEDED')]
    ready(s,raw)
    flow=s.api('GET','/flows/east/F')
    eq(flow['order'],['job_1_1','job_1_2','job_1_3'])
    eq(flow['missingParents'],['job_1_9'])
    eq(flow['criticalPath'],['job_1_1','job_1_2']);eq(flow['criticalDuration'],30)
    old=s.api('GET','/health')
    bad=deepcopy(raw);bad[0]['parents']=['job_1_2']
    s.batch(bad,seq=2,status=422)
    eq(s.api('GET','/health'),old);s.restart()
    eq(s.api('GET','/flows/east/F'),flow)
    s.batch(raw+[job('job_1_9',flowID='F',start=0,finish=100,state='SUCCEEDED')],seq=2)
    flow=s.api('GET','/flows/east/F');eq(flow['missingParents'],[])
    eq(flow['criticalPath'],['job_1_9','job_1_3']);eq(flow['criticalDuration'],120)


def c10(s):
    ready(s,[job(f'job_1_{i}',start=100+i,name='Pipeline') for i in range(1,5)])
    first=s.api('GET','/jobs?cluster=east&name=PIPE&limit=1')
    token=first['nextCursor'];eq(first['jobs'][0]['details']['id'],'job_1_4')
    saved=s.api('GET','/jobs?'+urlencode({'cursor':token}))
    s.batch([job('job_1_2',state='SUCCEEDED',finish=500)],source='history')
    s.batch([],seq=2);s.restart()
    eq(s.api('GET','/jobs?'+urlencode({'cursor':token})),saved)
    eq(saved['jobs'][0]['details']['state'],'RUNNING')
    s.api('GET','/jobs?'+urlencode({'cursor':token,'user':'other'}),status=400)
    s.api('GET','/jobs?'+urlencode({'cursor':token+'X'}),status=400)
    s.api('GET','/jobs?'+urlencode({'cursor':token,'limit':2}),status=400)
    seen=[first['jobs'][0]['details']['id']]
    while token:
        page=s.api('GET','/jobs?'+urlencode({'cursor':token}));seen.extend(j['details']['id'] for j in page['jobs']);token=page['nextCursor']
    eq(seen,['job_1_4','job_1_3','job_1_2','job_1_1'])


def c11(s):
    ready(s)
    first=s.kill();cid=first['commandId'];before=s.api('GET','/health')
    eq(s.kill(status=200),first);eq(s.api('GET','/health'),before)
    s.kill(user='other',status=409)
    s.kill(request='other',status=409)
    s.kill(request='unauthorized',user='other',status=403)
    s.restart();eq(s.kill(status=200),first)
    eq(s.api('GET','/commands')[0]['applicationId'],'application_1_1')
    eq(s.job()['details']['state'],'RUNNING')
    s.batch([job(state='FAILED',finish=1200)],source='history',now=1300)
    eq(s.kill(status=200),first)
    s.kill(request='new',status=409)


def c12(s):
    ready(s);cid=s.kill()['commandId']
    one=s.claim(cid);before=s.api('GET','/health')
    eq(s.claim(cid,now=1050,ttl=500),one);eq(s.api('GET','/health'),before)
    s.claim(cid,owner='b',now=1099,status=409)
    s.restart();two=s.claim(cid,owner='b',now=1100)
    eq(two['generation'],2);eq(two['expiresAt'],1200)
    s.ack(cid,status=409);s.ack(cid,owner='b',gen=1,now=1150,status=409)
    s.ack(cid,owner='b',gen=2,now=1200,status=409)
    accepted=s.ack(cid,owner='b',gen=2,now=1150)
    eq(accepted['state'],'ACKED');eq(accepted['owner'],None)
    s.restart();eq(s.ack(cid,owner='b',gen=2,now=1150),accepted)
    s.ack(cid,owner='b',gen=2,now=1151,status=409)


def c13(s):
    ready(s);cid=s.kill()['commandId'];s.claim(cid)
    original=s.ack(cid,outcome='retry');eq(original['state'],'PENDING')
    s.restart();s.claim(cid,owner='b',now=1100)
    eq(s.ack(cid,outcome='retry'),original)
    eq(s.api('GET','/commands')[0]['state'],'LEASED')
    rejected=s.ack(cid,owner='b',gen=2,now=1150,outcome='rejected');eq(rejected['state'],'REJECTED')
    eq(s.job()['details']['state'],'RUNNING')
    s.kill(request='k2')


def c14(s):
    s.cluster()
    raw=job(tasks=[task()],flowID='F')
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:s.batch([raw],status=(200,201)),range(2)))
    eq(results[0],results[1]);eq(len(s.events()),1)
    cid=s.kill()['commandId']
    def attempt(owner):
        try:return owner,s.claim(cid,owner=owner,status=(200,409))
        except Exception as exc:raise exc
    with ThreadPoolExecutor(2) as pool:answers=list(pool.map(attempt,['a','b']))
    eq(sum('error' not in body for _,body in answers),1)
    eq(sum('error' in body for _,body in answers),1)
    eq(len(s.events()),3)


def c15(s):
    ready(s)
    conn,response=s.stream()
    try:
        first=frame(response);eq(first['id'],1)
        receipt=s.kill();event=frame(response)
        eq(event['kind'],'kill.requested');eq(event['data']['commandId'],receipt['commandId'])
    finally:conn.close()
    cursor=event['id'];s.restart()
    conn,response=s.stream(cursor)
    try:
        s.claim(receipt['commandId']);eq(frame(response)['kind'],'kill.claimed')
        s.batch([job(state='SUCCEEDED',finish=1200)],source='history',now=1300)
        eq([frame(response)['kind'],frame(response)['kind']],['job.updated','kill.superseded'])
    finally:conn.close()


def c16(s):
    ready(s);s.cluster('west')
    conn,response=s.stream(1,cluster='east')
    idle,idler=s.stream(1)
    try:
        s.batch([job()],cluster='west')
        s.batch([job(name='east changed')],seq=2)
        event=frame(response);eq(event['id'],3);eq(event['cluster'],'east')
        eq(event['data']['details']['name'],'east changed')
        eq([e['id'] for e in s.events(cluster='east')],[1,3])
    finally:conn.close();idle.close()


def c17(s):
    ready(s,[job('job_1_1'),job('job_1_2')])
    page=s.api('GET','/jobs?limit=1');cid=s.kill()['commandId'];s.claim(cid)
    receipt=s.ack(cid);cursor=s.api('GET','/health')['cursor']
    s.api('POST','/events/compact',{'through':cursor})
    error=s.api('GET','/events?after=0',status=410);eq(error['error'],'cursor_expired')
    s.api('GET','/sse?after=0',status=410)
    s.restart();eq(s.ack(cid),receipt)
    eq(len(s.api('GET','/jobs?'+urlencode({'cursor':page['nextCursor']}))['jobs']),1)
    s.batch([job('job_1_1',name='new'),job('job_1_2')],seq=2)
    eq(s.events(cursor)[0]['id'],cursor+1)


PREFIX='org.apache.hadoop.mapreduce.jobhistory.'

def history_text(duplicate=False,reverse=False):
    def event(kind,cls,**fields):return {'type':kind,'event':{PREFIX+cls:fields}}
    events=[event('JOB_SUBMITTED','JobSubmitted',jobid='job_9_1',jobName='Backfill',userName='alice'),
            event('JOB_INITED','JobInited',jobid='job_9_1',launchTime=10),
            event('JOB_FINISHED','JobFinished',jobid='job_9_1',finishTime=100)]
    starts=[];ends=[]
    for number,state,begin,finish,value in [(0,'FAILED',10,20,3),(1,'FINISHED',30,70,7)]:
        identity=f'attempt_9_1_m_000001_{number}'
        starts.append(event('MAP_ATTEMPT_STARTED','TaskAttemptStarted',attemptId=identity,taskType='MAP',startTime=begin,hostname='n'))
        cls='MapAttemptFinished' if state=='FINISHED' else 'TaskAttemptUnsuccessfulCompletion'
        ends.append(event('MAP_ATTEMPT_'+state,cls,attemptId=identity,taskType='MAP',finishTime=finish,
                          error='failure\ntrace' if state=='FAILED' else '',
                          counters={'groups':[{'name':'pkg.G','counts':[{'name':'X','value':value}]}]}))
    events += ends+starts if reverse else starts+ends
    if duplicate:events += starts+ends
    return 'Avro-Json\n'+json.dumps({'type':'record'})+'\n'+'\n'.join(json.dumps(e) for e in events)+'\n'


def c18(s):
    ready(s,[job('job_9_1',flowID='F')]);cid=s.kill('job_9_1')['commandId'];s.claim(cid)
    body={'sequence':1,'now':200,'history':history_text(duplicate=True,reverse=True),'flowID':'F','parents':[],
          'conf':[{'name':'cascading.app.name','value':'Backfill app'}]}
    receipt=s.api('POST','/clusters/east/history',body,201)
    j=s.job('job_9_1');eq(j['details']['mapsTotal'],1);eq(j['details']['mapsCompleted'],1)
    eq(j['details']['failedMapAttempts'],1);eq(j['details']['mapsTotalTime'],50)
    eq(j['counters'],[{'name':'G.X','total':10,'map':10,'reduce':0}])
    eq(j['tasks']['maps'],[[10,20],[30,70]])
    eq(s.api('GET','/commands')[0]['state'],'SUPERSEDED')
    s.restart();eq(s.api('POST','/clusters/east/history',body),receipt);eq(s.job('job_9_1'),j)
    s.ack(cid,status=409)
    s.batch([job('job_9_1',name='stale')],seq=2);eq(s.job('job_9_1'),j)


def c19(s):
    ready(s,[job('job_9_1',flowID='F')]);before=s.api('GET','/health')
    text=history_text()
    for bad in ('wrong\n{}\n',text+'{invalid\n',text.replace('"finishTime": 20','"finishTime": 1')):
        s.api('POST','/clusters/east/history',{'sequence':1,'now':200,'history':bad},422)
        eq(s.api('GET','/health'),before)
    conflicting=text+json.dumps({'type':'MAP_ATTEMPT_STARTED','event':{PREFIX+'TaskAttemptStarted':
        {'attemptId':'attempt_9_1_m_000001_0','taskType':'MAP','startTime':11}}})+'\n'
    s.api('POST','/clusters/east/history',{'sequence':1,'now':200,'history':conflicting},422)
    s.restart();s.api('POST','/clusters/east/history',{'sequence':1,'now':200,'history':text},201)


def c20(s):
    fixture=Path('/fixtures/timberlake')
    if not fixture.exists():fixture=Path(__file__).resolve().parents[1]/'environment/fixtures/timberlake'
    s.cluster()
    s.api('POST','/clusters/east/history',{'sequence':1,'now':1329348468601,
          'history':(fixture/'sleepjob.jhist').read_text(),'conf':(fixture/'conf.xml').read_text()},201)
    j=s.job('job_1329348432655_0001');d=j['details']
    eq(d['mapsTotal'],11);eq(d['mapsCompleted'],10);eq(d['failedMapAttempts'],1)
    eq(d['mapsTotalTime'],101610);eq(d['reducesTotalTime'],3605)
    hdfs=next(c for c in j['counters'] if c['name']=='FileSystemCounter.HDFS_BYTES_READ')
    eq(hdfs,{'name':'FileSystemCounter.HDFS_BYTES_READ','total':480,'map':480,'reduce':0})
    eq(j['conf']['input'],'/input/dir');s.restart();eq(s.job(d['id']),j)


def c21(s):
    ready(s,[job('job_9_1',flowID='F')])
    conn,response=s.stream(1)
    try:
        s.api('POST','/clusters/east/history',{'sequence':1,'now':200,'history':history_text(),'flowID':'F'},201)
        event=frame(response)
        eq(event['data']['tasks']['errors']['failure\ntrace'][0]['id'],'attempt_9_1_m_000001_0')
        eq(event['data'],s.job('job_9_1'))
    finally:conn.close()


def c22(s):
    ready(s,[job('job_9_1',flowID='F'),job('job_9_2',flowID='F',parents=['job_9_1'])])
    cid=s.kill('job_9_1')['commandId'];s.claim(cid)
    before=s.api('GET','/health')
    invalid={'sequence':1,'now':200,'history':history_text(),'flowID':'F','parents':['job_9_2']}
    s.api('POST','/clusters/east/history',invalid,422)
    eq(s.api('GET','/health'),before)
    eq(s.api('GET','/commands')[0]['state'],'LEASED')
    s.restart()
    s.batch([job('job_9_1',flowID='F'),job('job_9_2',flowID='F',parents=['job_9_1'])],seq=2)
    eq(s.job('job_9_1')['details']['state'],'RUNNING')
    eq(s.api('GET','/commands')[0]['state'],'LEASED')
    invalid['parents']=[]
    s.api('POST','/clusters/east/history',invalid,201)
    eq(s.api('GET','/commands')[0]['state'],'SUPERSEDED')
    s.ack(cid,status=409)


def c23(s):
    ts=[task(f't{i}','SUCCEEDED',i,i+(i%13)+1) for i in range(503)]
    ready(s,[job(tasks=ts)])
    j=s.job();eq(j['details']['mapsTotal'],503)
    eq(j['details']['mapsTotalTime'],sum((i%13)+1 for i in range(503)))
    eq(len(j['tasks']['maps']),500)
    s.restart();eq(s.job(),j)
    eq(s.events()[0]['data'],j)


def c24(s):
    ready(s)
    before=s.api('GET','/health')
    s.api('GET','/events?after=999',status=400)
    s.api('GET','/jobs?limit=0',status=400)
    s.api('GET','/jobs?limit=1&limit=2',status=400)
    s.api('GET','/jobs/east/job_1_999',status=404)
    s.api('POST','/clusters/east/batches',raw=b'{bad',status=400)
    s.api('POST','/events/compact',{'through':999},409)
    eq(s.api('GET','/health'),before)
    cid=s.kill()['commandId'];saved=s.api('GET','/health')
    for ttl in (0,1001,True):s.claim(cid,ttl=ttl,status=422)
    eq(s.api('GET','/health'),saved)
    s.claim(cid)
    s.ack(cid,now=999,status=409)
    s.ack(cid,now=1100,status=409)
    s.restart();eq(s.api('GET','/commands')[0]['state'],'LEASED')


def c25(s):
    ready(s,[job('job_1_1',state='SUCCEEDED',start=0,finish=5,flowID='F'),
             job('job_1_2',state='SUCCEEDED',start=5,finish=5,flowID='F',parents=['job_1_1']),
             job('job_1_3',state='SUCCEEDED',start=5,finish=10,flowID='F',parents=['job_1_1','job_1_2'])])
    f=s.api('GET','/flows/east/F');eq(f['criticalPath'],['job_1_1','job_1_2','job_1_3']);eq(f['criticalDuration'],10)
    s.restart();eq(s.api('GET','/flows/east/F'),f)


CHECKS=[c01,c02,c03,c04,c05,c06,c07,c08,c09,c10,c11,c12,c13,c14,c15,c16,c17,c18,c19,c20,c21,c22,c23,c24,c25]


def main():
    entry=sys.argv[1] if len(sys.argv)>1 else '/app/job-tracker'
    failures=0
    for i,check in enumerate(CHECKS,1):
        with tempfile.TemporaryDirectory(prefix='tracker-check-') as directory:
            service=Service(entry,directory)
            try:
                service.start();check(service)
            except (Failure,OSError,EOFError,KeyError,ValueError,TypeError,AttributeError,IndexError,StopIteration) as exc:
                print(f'FAIL C{i:02}: {exc}',flush=True);failures+=1
            else:print(f'PASS C{i:02}',flush=True)
            finally:service.stop()
    return int(failures>0)


if __name__=='__main__':
    sys.exit(main())
