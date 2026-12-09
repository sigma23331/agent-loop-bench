"""Black-box restoration checks. The fake upstream contains no domain algorithms."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import importlib.util
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode
from check import Service, Failure, eq, job, task, history_text

FIXTURES = Path('/fixtures')
if not (FIXTURES / 'mock_upstream.py').exists():
    FIXTURES = Path(__file__).resolve().parents[1] / 'environment/fixtures'
spec = importlib.util.spec_from_file_location('mock_infrastructure', FIXTURES / 'mock_upstream.py')
mock_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mock_module)
Mock = mock_module.Mock
LIVE = '/ws/v1/cluster/apps/?states=running,submitted,accepted,new'
DETAIL = '/proxy/application_9_1/ws/v1/mapreduce/jobs'
CONF = DETAIL + '/job_9_1/conf'
COUNTERS = DETAIL + '/job_9_1/counters'
TASKS = DETAIL + '/job_9_1/tasks'
HISTORY = '/ws/v1/history/mapreduce/jobs?finishedTimeBegin=0'
DIRECTORY = '/history/done/1970/01/01/000000'
LIST = '/list?' + urlencode({'path': DIRECTORY})
HIST_PATH = DIRECTORY + '/job_9_1_a.jhist'
CONF_PATH = DIRECTORY + '/job_9_1_conf.xml'
OPEN_HIST = '/open?' + urlencode({'path': HIST_PATH})
OPEN_CONF = '/open?' + urlencode({'path': CONF_PATH})
LOGS = '/list?' + urlencode({'path': '/logs'})


def routes(live=True, history=False):
    return {
        'GET ' + LOGS: {'json': {'entries': []}},
        'GET ' + LIVE: {'json': {'apps': {'app': [{'id': 'application_9_1'}] if live else []}}},
        'GET ' + DETAIL: {'json': {'jobs': {'job': [job('job_9_1', name='null/Task')]}}},
        'GET ' + CONF: {'json': {'conf': {'property': [{'name': 'cascading.app.name', 'value': 'App'},
                                                       {'name': 'cascading.flow.id', 'value': 'F'}]}}},
        'GET ' + COUNTERS: {'json': {'jobCounters': {'counterGroup': [{'counterGroupName': 'pkg.G', 'counter': [
            {'name': 'X', 'totalCounterValue': 8, 'mapCounterValue': 3, 'reduceCounterValue': 5}]}]}}},
        'GET ' + TASKS: {'json': {'tasks': {'task': [task('t1', start=100)]}}},
        'GET ' + HISTORY: {'json': {'jobs': {'job': [{'id': 'job_9_1', 'startTime': 10, 'finishTime': 100}] if history else []}}},
        'GET ' + LIST: {'json': {'entries': [{'name': 'unrelated.jhist'}, {'name': 'job_9_1_conf.xml'},
                                           {'name': 'job_9_1_a.jhist'}]}},
        'GET ' + OPEN_HIST: {'raw': history_text(reverse=True, duplicate=True)},
        'GET ' + OPEN_CONF: {'raw': '<configuration><property><name>cascading.flow.id</name><value>F</value></property></configuration>'},
        'POST /webhook': {'json': {'ok': True}},
    }


def configure(s, m, **extra):
    s.cluster()
    cfg = {key: m.url for key in ('rmURL', 'historyURL', 'proxyURL', 'fsURL', 'archiveURL')}
    cfg.update(auto=False, pollInterval=100, **extra)
    return s.api('POST', '/collectors/east', cfg, 201)


def step(s, now=1000):
    return s.api('POST', '/collectors/east/step', {'now': now})


def cycle(s, now=1000):
    for _ in range(40):
        result = step(s, now)
        if all(lane['stage'] == 'idle' for lane in result['lanes'].values()):
            return result
        if any(lane['nextAttempt'] > now for lane in result['lanes'].values()):
            raise Failure('unexpected acquisition retry: ' + str(result))
    raise Failure('collector did not complete cycle')


def wait_for(predicate, seconds=6):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.03)
    raise Failure('asynchronous condition timeout')


def d01(s):
    with Mock(routes()) as m:
        configure(s, m);cycle(s)
        j = s.job('job_9_1')
        eq(j['details']['name'], 'App/Task')
        eq(j['details']['mapsTotalTime'], 900)
        eq(j['counters'], [{'name':'G.X','total':8,'map':3,'reduce':5}])
        eq(j['flowID'], 'F')
        eq(j['resourceManagerUrl'], m.url + '/cluster/app/application_9_1')
        eq(j['jobHistoryUrl'], m.url + '/jobhistory/job/job_9_1')
        for path in (LOGS,LIVE,DETAIL,CONF,COUNTERS,TASKS,HISTORY):eq(m.count(path),1,path)


def d02(s):
    with Mock(routes()) as m:
        configure(s,m);step(s);step(s);step(s)
        eq(s.api('GET','/collectors/east')['stage'],'conf')
        s.restart();cycle(s)
        eq(m.count(DETAIL),1,'resume after persisted details')
        eq(s.job('job_9_1')['details']['name'],'App/Task')


def d03(s):
    r=routes();r['GET '+TASKS]['sequence']=[{'status':503},{'raw':'invalid JSON'}]
    with Mock(r) as m:
        configure(s,m)
        for _ in range(6):state=step(s)
        eq(state['stage'],'tasks');eq(state['nextAttempt'],1010);eq(state['attempts'],1)
        s.api('GET','/jobs/east/job_9_1',status=404)
        step(s,1009);eq(m.count(TASKS),1)
        s.restart();state=step(s,1010)
        eq(state['nextAttempt'],1030);eq(state['attempts'],2)
        cycle(s,1030);eq(m.count(TASKS),3);eq(m.count(DETAIL),1)
        eq(s.job('job_9_1')['details']['mapsTotal'],1)


def d04(s):
    with Mock(routes()) as active, Mock(routes()) as standby:
        standby.routes['GET '+LIVE]={'raw':'This is standby RM. Redirecting to the current active RM: '+active.url}
        configure(s,standby);step(s);state=step(s)
        eq(state['config']['rmURL'],active.url);s.restart();cycle(s,1010)
        eq(active.count(LIVE),1);eq(standby.count(LIVE),1)
    with Mock(routes()) as m:
        m.routes['GET '+LIVE]={'status':302,'headers':{'Location':m.url+'/never'},'json':{}}
        s.cluster('west')
        cfg={key:m.url for key in ('rmURL','historyURL','proxyURL','fsURL','archiveURL')}
        s.api('POST','/collectors/west',{**cfg,'auto':False},201)
        s.api('POST','/collectors/west/step',{'now':1000})
        state=s.api('POST','/collectors/west/step',{'now':1000})
        eq(state['stage'],'listLive');eq(m.count('/never'),0)


def d05(s):
    with Mock(routes(history=True)) as m:
        configure(s,m);cycle(s)
        j=s.job('job_9_1');eq(j['source'],'history');eq(j['details']['mapsTotalTime'],50)
        eq(j['counters'],[{'name':'G.X','total':10,'map':10,'reduce':0}])
        for path in (LIST,OPEN_HIST,OPEN_CONF):eq(m.count(path),1)
        m.routes['GET '+HISTORY]['json']['jobs']['job']=[]
        cycle(s,1100);eq(s.job('job_9_1')['source'],'history')


def d06(s):
    r=routes(history=True);r['GET '+OPEN_CONF]['sequence']=[{'status':503}]
    with Mock(r) as m:
        configure(s,m)
        for _ in range(10):state=step(s)
        eq(state['stage'],'readHistoryConf');eq(state['nextAttempt'],1010)
        eq(s.job('job_9_1')['source'],'live')
        s.restart();cycle(s,1010)
        eq(m.count(LIST),1);eq(m.count(OPEN_HIST),1);eq(m.count(OPEN_CONF),2)
        eq(s.job('job_9_1')['source'],'history')


def d07(s):
    r=routes(history=True);r['GET '+LIST]['sequence']=[{'json':{'entries':[{'name':'../job_9_1_a.jhist'}]}}]
    with Mock(r) as m:
        configure(s,m)
        for _ in range(8):state=step(s)
        eq(state['stage'],'discover');eq(state['nextAttempt'],1010)
        eq(m.count(OPEN_HIST),0)
        s.restart();cycle(s,1010);eq(s.job('job_9_1')['source'],'history')


def d08(s):
    with Mock(routes()) as m:
        configure(s,m);cycle(s)
        m.routes['GET '+LIVE]['json']['apps']['app']=[]
        cycle(s,1100);eq(s.job('job_9_1')['details']['state'],'RUNNING')
        s.restart();cycle(s,4000);eq(s.job('job_9_1')['details']['state'],'GONE')
        m.routes['GET '+LIVE]['json']['apps']['app']=[{'id':'application_9_1'}]
        cycle(s,4100);eq(s.job('job_9_1')['details']['state'],'RUNNING')


def archive(identity='job_9_2'):
    return {'job_id':identity,'job_name':'Archived','user':'alice','submit_date':10,'finish_date':100,
            'outcome':'SUCCESS','job_properties':{'cascading.flow.id':'F'},'total_maps':3,'total_reduces':1,
            'map_tasks':[{'launch_date':10,'finish_date':20,'task_status':'SUCCESS'},
                         {'launch_date':20,'finish_date':30,'task_status':'FAILED'}],
            'reduce_tasks':[{'launch_date':30,'finish_date':90,'task_status':'SUCCESS'}],
            'map_counters':{'CPU_MILLISECONDS':300,'HDFS_BYTES_READ':7},
            'reduce_counters':{'CPU_MILLISECONDS':400,'HDFS_BYTES_READ':2,'REDUCE_SHUFFLE_BYTES':8}}


def d09(s):
    r=routes();r['GET /objects/jobs/job_9_2.json']={'json':archive()}
    prefix='/objects?'+urlencode({'prefix':'flows/F/'})
    r['GET '+prefix]={'json':{'keys':['flows/F/job_9_2.json','flows/F/job_9_1.json','flows/F/job_9_2.json']}}
    with Mock(r) as m:
        configure(s,m)
        before=s.api('GET','/health')
        j=s.api('GET','/legacy/jobs/east/application_9_2?now=1000')
        eq(s.api('GET','/health'),before,'cold fallback GET leaves revisions unchanged')
        eq(j['details']['mapsTotal'],3);eq(j['details']['mapsTotalTime'],300)
        eq(j['details']['reducesTotalTime'],400);eq(j['details']['failedMapAttempts'],1)
        counter=next(c for c in j['counters'] if c['name']=='FileSystemCounter.HDFS_BYTES_READ')
        eq(counter,{'name':'FileSystemCounter.HDFS_BYTES_READ','total':9,'map':7,'reduce':2})
        eq(s.api('GET','/legacy/jobIds/east/F'),['job_9_1','job_9_2'])
        s.api('POST','/collectors/east/archive/job_9_2',{'now':1000})
        s.restart();eq(s.job('job_9_2')['details']['mapsTotalTime'],300)


def d10(s):
    with Mock(routes(live=False)) as m:
        configure(s,m)
        initial='/ws/v1/history/mapreduce/jobs?finishedTimeBegin=195200000'
        recent='/ws/v1/history/mapreduce/jobs?finishedTimeBegin=799940100'
        m.routes['GET '+initial]={'json':{'jobs':{'job':[]}}}
        m.routes['GET '+recent]={'json':{'jobs':{'job':[]}}}
        cycle(s,800000000);s.restart();cycle(s,800000100)
        eq(m.count(initial),1);eq(m.count(recent),1)


def d11(s):
    r=routes(history=True)
    r['GET /objects/jobs/job_9_2.json']={'json':archive()}
    with Mock(r) as m:
        configure(s,m,jobLimit=1,fullDataDuration=100);cycle(s)
        s.api('POST','/collectors/east/archive/job_9_2',{'now':1100})
        cache=s.api('GET','/collectors/east/cache')
        eq(sum(e['full'] for e in cache),1);eq(next(e for e in cache if e['id']=='job_9_1')['full'],False)
        before=m.count(OPEN_HIST);s.restart()
        j=s.api('GET','/legacy/jobs/east/job_9_1?now=1101')
        eq(j['details']['mapsTotalTime'],50);eq(m.count(OPEN_HIST),before+1)
        s.api('POST','/collectors/east/trim',{'now':2000})
        eq(sum(e['full'] for e in s.api('GET','/collectors/east/cache')),0)
        m.routes['GET '+OPEN_HIST]['sequence']=[{'status':503}]
        before=s.api('GET','/health')
        s.api('GET','/legacy/jobs/east/job_9_1?now=2001',status=502)
        eq(s.api('GET','/health'),before)
        eq(next(e for e in s.api('GET','/collectors/east/cache') if e['id']=='job_9_1')['full'],False)
        eq(s.api('GET','/legacy/jobs/east/job_9_1?now=2001')['source'],'history')


def d12(s):
    path='/ws/v1/cluster/apps/application_9_1/state?user.name=alice'
    r=routes();r['PUT '+path]={'status':202,'json':{'state':'KILLED'},'sequence':[{'status':503}]}
    with Mock(r) as m:
        configure(s,m);cycle(s)
        page=s.api('GET','/jobs?limit=1')
        command=s.kill('job_9_1')['commandId'];s.claim(command,now=1000,ttl=1000)
        body={'owner':'a','generation':1,'now':1100}
        before=s.api('GET','/health')
        s.api('POST',f'/commands/{command}/dispatch',body,status=502)
        eq(s.api('GET','/health'),before);eq(s.job('job_9_1')['details']['state'],'RUNNING')
        s.restart();result=s.api('POST',f'/commands/{command}/dispatch',body)
        eq(result['state'],'ACKED');eq(s.job('job_9_1')['details']['state'],'KILLED')
        eq(s.job('job_9_1')['tasks']['maps'],[[100,1100]])
        eq(s.api('POST',f'/commands/{command}/dispatch',body),result)
        eq(m.count(path),2);eq(len(m.effects),1)
        eq(page['jobs'][0]['details']['state'],'RUNNING')
        cycle(s,1200);eq(s.job('job_9_1')['details']['state'],'KILLED')


def d13(s):
    r=routes();r['GET '+TASKS]['sequence']=[{'delay':.8}]
    with Mock(r) as m:
        configure(s,m)
        for _ in range(5):step(s)
        with ThreadPoolExecutor(1) as pool:
            future=pool.submit(step,s)
            wait_for(lambda:m.count(TASKS)==1)
            s.stop()
            try:future.result()
            except (OSError,Failure):pass
        s.start();cycle(s,1010)
        eq(m.count(DETAIL),1);eq(m.count(TASKS),2)
        eq(len(s.events()),1,'one material live update after interrupted fetch')


def d14(s):
    with Mock(routes()) as m:
        configure(s,m)
        # Auto defaults true; use an independent second cluster to avoid manual-driver help.
        s.cluster('auto')
        cfg={key:m.url for key in ('rmURL','historyURL','proxyURL','fsURL','archiveURL')}
        now=int(time.time()*1000)
        path='/ws/v1/history/mapreduce/jobs?finishedTimeBegin='
        # Unknown history paths deliberately fail after live is committed.
        s.api('POST','/collectors/auto',{**cfg,'pollInterval':10},201)
        wait_for(lambda: bool(s.api('GET','/jobs?cluster=auto')['jobs']))
        eq(s.job('job_9_1',cluster='auto')['details']['state'],'RUNNING')
        s.restart()
        wait_for(lambda: s.api('GET','/collectors/auto')['attempts']>=1)


def notifier_entry(entry):
    local=Path(entry).parent/'notifier.py'
    return str(local) if local.exists() else '/app/job-notifier'


def start_notifier(s,m,directory,now=1000):
    return subprocess.Popen([notifier_entry(s.entry),'--tracker',f'http://127.0.0.1:{s.port}',
        '--webhook',m.url,'--data-dir',directory,'--now',str(now)],cwd='/tmp',
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)


def stop_process(p):
    if p.poll() is None:
        os.killpg(p.pid,signal.SIGKILL);p.wait(5)


def d15(s):
    with Mock(routes()) as m, tempfile.TemporaryDirectory() as directory:
        s.cluster();p=start_notifier(s,m,directory)
        try:
            s.batch([job('job_9_1',name='[ABC] A<B>',start=900),job('job_9_2',user='root',start=900),
                     job('job_9_3',start=0)],now=1000)
            # job_9_3 is recent here too; make its start unambiguously old with a terminal finish.
            wait_for(lambda: len(m.effects)>=2)
            s.batch([job('job_9_1',name='Changed',start=900)],seq=2,now=1000)
            stop_process(p);s.restart();p=start_notifier(s,m,directory)
            s.batch([job('job_9_1',name='[ABC] A<B>',start=900,state='SUCCEEDED',finish=990)],source='history')
            wait_for(lambda: len(m.effects)==3)
            payloads=[json.loads(v) for v in m.effects.values()]
            eq(sum('finished *successfully*' in x['text'] for x in payloads),1)
            eq(sum('@root' in x['text'] for x in payloads),0)
            eq(any('A&lt;B&gt;' in x['text'] for x in payloads),True)
            time.sleep(.15);eq(len(m.effects),3)
        finally:stop_process(p)


def d16(s):
    r=routes();r['POST /webhook']['sequence']=[{'status':503},{'status':503}]
    with Mock(r) as m, tempfile.TemporaryDirectory() as directory:
        s.cluster();p=start_notifier(s,m,directory)
        try:
            s.batch([job(start=900)],now=1000)
            wait_for(lambda:m.count('/webhook')>=1)
            stop_process(p);p=start_notifier(s,m,directory)
            wait_for(lambda:len(m.effects)==1)
            attempts=[r for r in m.records if r['path']=='/webhook']
            eq(len(attempts)>=3,True)
            eq(len({r['key'] for r in attempts}),1,'durable webhook delivery key')
        finally:stop_process(p)


def d17(s):
    with closing(HTTPConnection('127.0.0.1',s.port,timeout=5)) as conn:
        conn.request('GET','/');r=conn.getresponse()
        eq(r.status,200);body=r.read().decode();eq('/static/app.js' in body,True)
    with closing(HTTPConnection('127.0.0.1',s.port,timeout=5)) as conn:
        conn.request('GET','/static/app.js');r=conn.getresponse()
        eq(r.status,200);eq('EventSource' in r.read().decode(),True)
    s.api('GET','/debug/state',status=404)
    with Mock(routes()) as m:
        configure(s,m)
        cfg={key:m.url for key in ('rmURL','historyURL','proxyURL','fsURL','archiveURL')}
        s.api('POST','/collectors/east',cfg,status=409)
        s.api('POST','/collectors/east/step',{'now':True},status=422)


def d18(s):
    with Mock(routes()) as m, tempfile.TemporaryDirectory() as directory:
        s.cluster();p=start_notifier(s,m,directory,now=100000)
        try:
            s.batch([job('job_9_1',start=99900),job('job_9_2',start=0),
                     job('job_9_3',start=0,state='SUCCEEDED',finish=100)],now=100000)
            wait_for(lambda:len(m.effects)==1)
            time.sleep(.15);eq(m.count('/webhook'),1,'old jobs are not notified')
        finally:stop_process(p)


def d19(s):
    with Mock(routes()) as east, Mock(routes()) as west:
        west.routes['GET '+DETAIL]['json']['jobs']['job'][0]['user']='bob'
        configure(s,east);s.cluster('west')
        cfg={key:west.url for key in ('rmURL','historyURL','proxyURL','fsURL','archiveURL')}
        s.api('POST','/collectors/west',{**cfg,'auto':False},201)
        cycle(s)
        for _ in range(7):s.api('POST','/collectors/west/step',{'now':1000})
        eq(s.job('job_9_1')['details']['user'],'alice')
        eq(s.job('job_9_1',cluster='west')['details']['user'],'bob')
        s.restart();eq(s.api('GET','/collectors/west')['stage'],'idle')


def d20(s):
    r=routes(live=False,history=True)
    r['GET '+HISTORY]['json']['jobs']['job'].append({'id':'job_9_2','startTime':20,'finishTime':110})
    r['GET '+LIST]['json']['entries'] += [{'name':'job_9_2_new.jhist'},{'name':'job_9_2_conf.xml'}]
    h='/open?'+urlencode({'path':DIRECTORY+'/job_9_2_new.jhist'})
    c='/open?'+urlencode({'path':DIRECTORY+'/job_9_2_conf.xml'})
    r['GET '+h]={'raw':history_text().replace('9_1','9_2')};r['GET '+c]=r['GET '+OPEN_CONF]
    with Mock(r) as m:
        configure(s,m,jobLimit=1);cycle(s)
        eq(s.api('GET','/jobs')['jobs'][0]['details']['id'],'job_9_2')
        eq(m.count(OPEN_HIST),0,'backfill newest-first job cap')
        eq(m.count(h),1,'discovered filename is not hardcoded')


def d21(s):
    r=routes();path='/ws/v1/cluster/apps/application_9_1/state?user.name=alice'
    r['PUT '+path]={'status':202,'json':{}}
    with Mock(r) as m:
        configure(s,m);cycle(s)
        with closing(HTTPConnection('127.0.0.1',s.port,timeout=5)) as conn:
            conn.request('POST','/legacy/jobs/east/job_9_1/kill',json.dumps({'now':1100}),{'Content-Type':'application/json'})
            response=conn.getresponse();eq(response.status,204);eq(response.read(),b'')
        eq(s.job('job_9_1')['details']['state'],'KILLED')
        eq(m.count(path),1)
        s.api('POST','/legacy/jobs/east/job_9_404/kill',{'now':1100},status=404)


def d22(s):
    with Mock(routes(history=True)) as m:
        configure(s,m)
        s.batch([job('job_9_2',flowID='F',parents=['job_9_1'])],source='history',now=1000,status=422)
        # Source conversion joins existing graph state, not a separate private job map.
        s.batch([job('job_9_2',state='SUCCEEDED',finish=100,flowID='F')],source='history',now=1000)
        cycle(s)
        flow=s.api('GET','/flows/east/F')
        eq(flow['order'],['job_9_1','job_9_2']);eq(flow['state'],'SUCCEEDED')
        eq(s.events()[-1]['data'],s.job('job_9_1'))


def d23(s):
    r=routes();r['GET /objects/jobs/job_9_2.json']={'json':archive('job_9_3')}
    prefix='/objects?'+urlencode({'prefix':'flows/F/'})
    r['GET '+prefix]={'json':{'keys':['flows/F/../job_9_2.json']}}
    with Mock(r) as m:
        configure(s,m);before=s.api('GET','/health')
        s.api('POST','/collectors/east/archive/job_9_2',{'now':1000},status=502)
        s.api('GET','/legacy/jobs/east/job_9_2?now=1000',status=502)
        s.api('GET','/legacy/jobIds/east/F',status=502)
        eq(s.api('GET','/health'),before);eq(s.api('GET','/collectors/east/cache'),[])


def d24(s):
    with Mock(routes()) as m, tempfile.TemporaryDirectory() as directory:
        s.cluster();s.batch([job(start=900)])
        s.api('POST','/events/compact',{'through':1})
        p=subprocess.Popen([notifier_entry(s.entry),'--tracker',f'http://127.0.0.1:{s.port}',
            '--webhook',m.url,'--data-dir',directory],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            _,error=p.communicate(timeout=5)
            eq(p.returncode,3);eq('cursor_expired' in error.decode(),True)
            eq(m.count('/webhook'),0)
        finally:
            if p.poll() is None:p.kill();p.wait()


def d25(s):
    # A chunked, multiline SSE source independently tests notifier parsing.
    event={'id':1,'kind':'job.updated','cluster':'east','jobId':'job_9_1',
           'revision':1,'data':{'details':job('job_9_1',start=900)}}
    encoded=json.dumps(event,indent=2)
    frame=': hello\n\nid: 1\nevent: job.updated\n'+''.join('data: '+line+'\n' for line in encoded.splitlines())+'\n'
    chunks=[frame[:17],frame[17:71],frame[71:]]
    wire=''.join(format(len(x.encode()),'x')+'\r\n'+x+'\r\n' for x in chunks)+'0\r\n\r\n'
    r={'GET /sse?after=0':{'raw':wire,'headers':{'Content-Type':'text/event-stream','Transfer-Encoding':'chunked'}},
       'GET /sse?after=1':{'raw':': idle\n\n','headers':{'Content-Type':'text/event-stream'}},
       'POST /webhook':{'json':{}}}
    with Mock(r) as m, tempfile.TemporaryDirectory() as directory:
        p=subprocess.Popen([notifier_entry(s.entry),'--tracker',m.url,'--webhook',m.url,
            '--data-dir',directory,'--now','1000'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        try:
            wait_for(lambda:len(m.effects)==1)
            wait_for(lambda:m.count('/sse?after=1')>=1)
            eq(m.count('/sse?after=0'),1,'persisted SSE cursor')
        finally:stop_process(p)


def d26(s):
    path='/ws/v1/cluster/apps/application_9_1/state?user.name=alice'
    r=routes();r['PUT '+path]={'status':202,'json':{},'sequence':[{'delay':.8}]}
    with Mock(r) as m:
        configure(s,m);cycle(s)
        command=s.kill('job_9_1')['commandId'];s.claim(command,now=1000,ttl=1000)
        body={'owner':'a','generation':1,'now':1100}
        with ThreadPoolExecutor(1) as pool:
            f=pool.submit(s.api,'POST',f'/commands/{command}/dispatch',body)
            wait_for(lambda:m.count(path)==1)
            s.stop()
            try:f.result()
            except (OSError,Failure):pass
        s.start();eq(s.job('job_9_1')['details']['state'],'RUNNING')
        s.api('POST',f'/commands/{command}/dispatch',body)
        eq(len(m.effects),1);eq(m.count(path),2)
        eq(s.job('job_9_1')['details']['state'],'KILLED')


def d27(s):
    r=routes(history=True);r['GET '+OPEN_HIST]['sequence']=[{'raw':history_text()+'{bad\n'}]
    with Mock(r) as m:
        configure(s,m)
        for _ in range(10):state=step(s)
        eq(state['stage'],'discover');eq(state['nextAttempt'],1010)
        eq(s.job('job_9_1')['source'],'live')
        s.restart();cycle(s,1010)
        eq(m.count(OPEN_HIST),2);eq(s.job('job_9_1')['source'],'history')
        eq(len([e for e in s.events() if e['kind']=='job.updated']),2)


def d28(s):
    r=routes();r['GET '+CONF]['sequence']=[{'json':{'conf':{'property':[{'name':'x','value':True}]}}}]
    with Mock(r) as m:
        configure(s,m)
        for _ in range(4):state=step(s)
        eq(state['stage'],'conf');eq(state['nextAttempt'],1010)
        eq(s.api('GET','/jobs')['jobs'],[])
        s.restart();cycle(s,1010);eq(m.count(CONF),2);eq(m.count(DETAIL),1)


def d29(s):
    s.stop()
    s.process=subprocess.Popen([s.entry,'--host','127.0.0.1','--port',str(s.port),
        '--data-dir',s.directory,'--debug'],cwd='/tmp',stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,start_new_session=True)
    def healthy():
        try:s.api('GET','/health');return True
        except OSError:return False
    wait_for(healthy)
    eq(s.api('GET','/debug/state'),{'jobs':0,'collectors':0,'revision':0,'cursor':0})
    s.cluster()
    cfg={key:'http://127.0.0.1:1' for key in ('rmURL','historyURL','proxyURL','fsURL','archiveURL')}
    for patch in ({'rmURL':'http://[bad'},{'jobLimit':True},{'historyDir':'/a/../b'},
                  {'auto':1},{'retryBase':20,'retryMax':10}):
        s.api('POST','/collectors/east',{**cfg,**patch},status=422)
        s.api('GET','/collectors/east',status=404)


def d30(s):
    r=routes();path='/ws/v1/cluster/apps/application_9_1/state?user.name=alice'
    r['PUT '+path]={'status':503,'json':{}}
    with Mock(r) as m:
        configure(s,m);cycle(s);before=s.api('GET','/health')
        s.api('POST','/legacy/jobs/east/job_9_1/kill',{'now':1100},status=500)
        eq(s.api('GET','/health'),before);eq(s.api('GET','/commands'),[])
        eq(s.job('job_9_1')['details']['state'],'RUNNING')
        s.restart();eq(s.api('GET','/commands'),[])


def d31(s):
    r=routes();r['GET '+DETAIL]['sequence']=[{'delay':1.4}]
    with Mock(r) as m:
        configure(s,m);step(s);step(s)
        started=time.monotonic();state=step(s)
        eq(time.monotonic()-started<2.5,True,'bounded network timeout')
        eq(state['stage'],'details');eq(state['nextAttempt'],1010)
        s.restart();cycle(s,1010);eq(m.count(DETAIL),2)


def d32(s):
    entry=Path(s.entry).parent
    manifest=entry/'IMPLEMENTATION.md'
    if not manifest.exists():manifest=Path('/app/IMPLEMENTATION.md')
    eq(manifest.is_file(),True,'implementation responsibility manifest')
    content=manifest.read_text()
    eq(bool(content.strip()),True)
    # File contents are review evidence; compliance is audited separately, not inferred from this text.


CHECKS=[d01,d02,d03,d04,d05,d06,d07,d08,d09,d10,d11,d12,d13,d14,d15,d16,d17,
        d18,d19,d20,d21,d22,d23,d24,d25,d26,d27,d28,d29,d30,d31,d32]


def d33(s):
    # A long history failure cannot stop live refresh; a live failure cannot stop history.
    r=routes(history=True);r['GET '+OPEN_CONF]['sequence']=[{'status':503}]
    with Mock(r) as m:
        configure(s,m,retryBase=1000,retryMax=1000)
        for _ in range(10):step(s)
        m.routes['GET '+DETAIL]['json']['jobs']['job'][0]['name']='Updated while history waits'
        s.restart()
        for _ in range(5):step(s,1100)
        eq(s.job('job_9_1')['details']['name'],'Updated while history waits')
        eq(m.count(OPEN_CONF),1,'history backoff still respected')
        for _ in range(8):
            state=step(s,2000)
            if s.job('job_9_1')['source']=='history':break
        eq(s.job('job_9_1')['source'],'history')
    s.cluster('reverse')
    r=routes(history=True);r['GET '+TASKS]['sequence']=[{'status':503}]
    with Mock(r) as m:
        cfg={key:m.url for key in ('rmURL','historyURL','proxyURL','fsURL','archiveURL')}
        s.api('POST','/collectors/reverse',{**cfg,'auto':False,'retryBase':1000,'retryMax':1000},201)
        for _ in range(12):s.api('POST','/collectors/reverse/step',{'now':1000})
        eq(s.job('job_9_1',cluster='reverse')['source'],'history')
        eq(m.count(TASKS),1,'live retry must not be forced early to unblock history')


CHECKS.append(d33)


def d34(s):
    with Mock(routes()) as m:
        configure(s,m,jobLimit=1)
        rows=[job('job_9_1',state='SUCCEEDED',finish=200),job('job_9_2',state='SUCCEEDED',finish=300),
              job('job_9_3',state='FAILED',finish=400)]
        s.batch(rows,source='history')
        eq(sorted(j['details']['id'] for j in s.api('GET','/legacy/jobs')),['job_9_2','job_9_3'])
        eq(len(s.api('GET','/jobs')['jobs']),3,'durable queries unaffected by hot-index eviction')
        s.restart()
        eq(s.job('job_9_1')['details']['state'],'SUCCEEDED')
        eq(sorted(j['details']['id'] for j in s.api('GET','/legacy/jobs')),['job_9_2','job_9_3'])


CHECKS.append(d34)


def main(entry=None):
    entry=entry or (sys.argv[1] if len(sys.argv)>1 else '/app/job-tracker')
    failed=0
    for index,check in enumerate(CHECKS,1):
        with tempfile.TemporaryDirectory(prefix='collector-check-') as directory:
            s=Service(entry,directory)
            try:
                s.start();check(s)
            except Exception as exc:
                print(f'FAIL {check.__name__.upper()}: {type(exc).__name__}: {exc}',flush=True);failed+=1
            else:print(f'PASS {check.__name__.upper()}',flush=True)
            finally:s.stop()
    return int(failed>0)


if __name__=='__main__':sys.exit(main())
