"""Opt-in real-task pilot: subscription Codex and DeepSeek/Claude Code.

Both controllers use only the same gated offline MCP command tool. Original
tests execute independently after a quiesced submission is frozen. This is a
custom Docker/script harness, not a claim of native Harbor harness parity.
"""
from __future__ import annotations
import argparse, base64, difflib, fcntl, hashlib, io, json, os, re, shlex
import shutil, signal, subprocess, sys, tarfile, tempfile, threading, time, tomllib
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.pilot_boundary import QUIESCE
from src.request_recorder import RecorderServer
from scripts.run_smoke import deepseek_api_key

REF = ROOT.parent / 'reference_bench'
CACHE = Path('/private/tmp/agent-loop-real-pilot-20261126')
CONFIG = ROOT / 'configs/experiments/gpt-pilot-20261126.json'
REGISTRY = ROOT / 'configs/experiments/real-tasks-20261126.json'
SUITE = ROOT / 'runs/20261126-real-pilot'
SKIP_PARTS = {'.git', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.venv', 'node_modules'}
SELF = Path(__file__).resolve()

def now(): return datetime.now(timezone.utc).isoformat()
def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n'); tmp.replace(path)
def read_json(p): return json.loads(p.read_text())
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def event(run, kind, **fields):
    with (run/'events.jsonl').open('a') as f:
        f.write(json.dumps({'time':now(),'event':kind,**fields},ensure_ascii=False)+'\n')
def cmd(args, *, timeout=60, input=None, check=True, env=None, cwd=None):
    return subprocess.run(list(map(str,args)),input=input,capture_output=True,
                          timeout=timeout,check=check,env=env,cwd=cwd)
def docker(*args, **kw): return cmd(['docker',*args],**kw)
def text(r): return r.stdout.decode(errors='replace')
def kept(name): return not any(p in SKIP_PARTS for p in Path(name).parts) and not name.endswith(('.pyc','.pyo'))
def sizes(path):
    files=[p for p in path.rglob('*') if p.is_file() and not p.is_symlink()]
    return {'logical_bytes':sum(p.stat().st_size for p in files),
            'allocated_bytes':sum(p.stat().st_blocks*512 for p in files),'files':len(files)}
def archive(directory, target):
    with tarfile.open(target,'w:gz') as tar:
        for p in sorted(directory.rglob('*')):
            name=str(p.relative_to(directory))
            if not kept(name):continue
            if p.is_symlink():
                dest=(p.parent/os.readlink(p)).resolve()
                if not dest.is_relative_to(directory.resolve()):raise ValueError(f'External symlink: {name}')
            tar.add(p,arcname=name,recursive=False)
def unpack(blob, dest):
    dest.mkdir(parents=True,exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(blob),mode='r:*') as t:
        t.extractall(dest,filter='data')
def image_info(image):
    d=json.loads(text(docker('image','inspect',image)))[0]
    return {'id':d['Id'],'architecture':d['Architecture'],'source':image}
def entries(): return read_json(REGISTRY) if REGISTRY.exists() else {}
def task(name): return entries()[name]

@contextmanager
def state_lock(run):
    with (run/'state.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        s=read_json(run/'state.json')
        try:yield s
        finally:write_json(run/'state.json',s)

EXPORT = r'''
import os,sys,tarfile
from pathlib import Path
root=Path(sys.argv[1]); skip={'.git','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','.venv','node_modules'}
def filt(info):
    if any(x in skip for x in Path(info.name).parts) or info.name.endswith(('.pyc','.pyo')):return None
    if not(info.isfile() or info.isdir()):raise ValueError('Only regular files/directories in submission: '+info.name)
    if info.size>20*1024*1024:raise ValueError('Submission file too large')
    return info
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|gz') as t:
    for p in sorted(root.iterdir()):t.add(p,arcname=p.name,filter=filt)
'''

def freeze(run,s,reason):
    if s.get('frozen'):return
    s['gate_closed']=True
    event(run,'gate_closed',reason=reason,included_attempts=min(s['pre_count'],s['budget']))
    q=docker('exec','--user','1000:1000',s['container'],s['python'],'-c',QUIESCE)
    event(run,'agent_quiesced',**json.loads(text(q)))
    r=docker('exec','--user','1000:1000',s['container'],s['python'],'-c',EXPORT,s['workspace'],timeout=120)
    if len(r.stdout)>40*1024*1024:raise ValueError('Submission archive exceeds 40MiB')
    (run/'submission.tar.gz').write_bytes(r.stdout)
    manifest={}
    with tarfile.open(fileobj=io.BytesIO(r.stdout),mode='r:gz')as t:
        for m in t.getmembers():
            if m.isfile():manifest[m.name]=hashlib.sha256(t.extractfile(m).read()).hexdigest()
    write_json(run/'submission-manifest.json',manifest)
    s.update(frozen=True,freeze_reason=reason,included_attempts=min(s['pre_count'],s['budget']))
    event(run,'snapshot_frozen',reason=reason,included_attempts=s['included_attempts'],files=len(manifest))

def hook(run):
    p=json.load(sys.stdin);name=p['hook_event_name']
    with state_lock(run) as s:
        fields={k:p[k]for k in ('model','turn_id','agent_id','status')if k in p}
        if name=='PreModelRequest':
            if s['pre_count']>=s['budget']:freeze(run,s,'budget_boundary')
            s['pre_count']+=1;event(run,'pre_model_request',attempt=s['pre_count'],**fields)
        elif name=='PostModelRequest':
            s['post_count']+=1
            event(run,'post_model_request',attempt=s['post_count'],token_usage=p.get('token_usage'),**fields)
        elif name=='PreToolUse':
            allowed=p.get('tool_name')=='mcp__offline__run_task'and not s['gate_closed']and s['pre_count']>0
            event(run,'pre_tool',tool=p.get('tool_name'),allowed=allowed,request_attempt=s['pre_count'])
            print(json.dumps({'hookSpecificOutput':{'hookEventName':name,'permissionDecision':'allow'if allowed else'deny',
                    'permissionDecisionReason':'Only the offline task command tool is allowed.'}}))
        elif name=='PreCompact':
            s['invalid_reason']='compaction_observed';freeze(run,s,'compaction_observed')
            print(json.dumps({'continue':False,'stopReason':'Compaction path not validated for this pilot.'}))
        else:event(run,'hook',name=name,**fields)

def task_exec(run,command):
    with state_lock(run)as s:
        if s['gate_closed']or s['pre_count']<1:
            event(run,'tool_gate_rejected',request_attempt=s['pre_count']);return {'blocked':True}
        event(run,'task_exec_started',request_attempt=s['pre_count'],command_sha256=hashlib.sha256(command.encode()).hexdigest())
        started=time.monotonic()
        try:
            r=docker('exec','--user','1000:1000','--workdir',s['workspace'],s['container'],
                     'sh','-c',command,timeout=s['command_timeout'],check=False)
            answer={'exit_code':r.returncode,'stdout':text(r)[-20000:],'stderr':r.stderr.decode(errors='replace')[-6000:]}
        except subprocess.TimeoutExpired:
            # Kill all trial processes, including children orphaned by docker exec.
            docker('exec','--user','1000:1000',s['container'],s['python'],'-c',QUIESCE)
            answer={'exit_code':124,'stderr':'Command timeout; task processes terminated. Files remain available.'}
        event(run,'task_exec_finished',request_attempt=s['pre_count'],exit_code=answer['exit_code'],
              elapsed_seconds=round(time.monotonic()-started,3),output_tail=(answer.get('stdout','')+'\n'+answer.get('stderr',''))[-1800:])
        return answer

def mcp(run):
    for line in sys.stdin:
        m=json.loads(line);method=m.get('method');ident=m.get('id')
        if ident is None:continue
        if method=='initialize':r={'protocolVersion':m['params']['protocolVersion'],'capabilities':{'tools':{}},'serverInfo':{'name':'offline','version':'1'}}
        elif method=='ping':r={}
        elif method=='tools/list':r={'tools':[{'name':'run_task','annotations':{'readOnlyHint':False,'destructiveHint':False,'openWorldHint':False},'description':'Run a shell command inside the isolated offline Linux task container. This is the ONLY task filesystem. Use commands to read/edit code and run public tests. No host filesystem or network.','inputSchema':{'type':'object','properties':{'command':{'type':'string'}},'required':['command'],'additionalProperties':False}}]}
        elif method=='tools/call':
            if m['params']['name']!='run_task':raise ValueError('Unknown tool')
            r={'content':[{'type':'text','text':json.dumps(task_exec(run,m['params']['arguments']['command']),ensure_ascii=False)}]}
        else:r={}
        print(json.dumps({'jsonrpc':'2.0','id':ident,'result':r}),flush=True)

def make_container(case,name,*,verification=False):
    args=['run','-d','--name',name,'--pull=never','--platform','linux/'+case['architecture'],
          '--network=none','--user','1000:1000','--cpus','2','--memory','4g','--pids-limit','256',
          '--cap-drop=ALL','--security-opt','no-new-privileges','--read-only',
          '--tmpfs',case['workspace']+':rw,exec,uid=1000,gid=1000,mode=755,size=536870912',
          '--tmpfs','/tmp:rw,exec,mode=1777,size=268435456',
          '-e','HOME=/tmp/home','-e','PYTHONDONTWRITEBYTECODE=1',
          '-e','PYTHONPATH='+case['pythonpath'],'-e','PATH='+case['path'],
          '-w',case['workspace'],case['image_id'],'sleep','infinity']
    docker(*args)
    docker('exec',name,'mkdir','-p','/tmp/home')
    return name
def stage(container,workspace,blob):
    docker('exec','-i','--user','1000:1000','--workdir',workspace,container,'tar','xz','--no-same-owner','-f','-',input=blob,timeout=120)
def extract_container(image,directory,target):
    name='al-extract-'+uuid4().hex[:12]
    try:
        docker('create','--name',name,image,'true')
        blob=docker('cp',name+':'+directory+'/.','-',timeout=180).stdout
        unpack(blob,target)
    finally:docker('rm','-f',name,check=False)
def clean_tree(path):
    for p in sorted(path.rglob('*'),key=lambda p:len(p.parts),reverse=True):
        if any(x in SKIP_PARTS for x in p.relative_to(path).parts):
            if p.is_dir()and not p.is_symlink():shutil.rmtree(p)
            else:p.unlink(missing_ok=True)

def prepare():
    CACHE.mkdir(parents=True,exist_ok=True);SUITE.mkdir(parents=True,exist_ok=True)
    specs={
      'nl2-jsonlines':('NL2RepoBench','jsonlines','ghcr.io/multimodal-art-projection/nl2repobench/jsonlines:1.0','/workspace','/usr/local/bin/python','/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin'),
      'nl2-retrying':('NL2RepoBench','retrying','ghcr.io/multimodal-art-projection/nl2repobench/retrying:1.0','/workspace','/usr/local/bin/python','/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin'),
      'feature-packaging':('FeatureBench V1.1','packaging','reference-bench-audit-python:20261126','/testbed','/opt/pytest-proj/.venv/bin/python','/opt/pytest-proj/.venv/bin:/usr/local/bin:/usr/bin:/bin'),
      'evo-requests':('SWE-EVO','requests','reference-bench-audit-evo-requests:20261126','/testbed','/opt/miniconda3/envs/testbed/bin/python','/opt/miniconda3/envs/testbed/bin:/usr/local/bin:/usr/bin:/bin'),
    }
    registry=entries()
    for ident,(bench,package,base,workspace,python,path)in specs.items():
        d=CACHE/ident;d.mkdir(exist_ok=True)
        starter=d/'starter';trusted=d/'trusted';reference=d/'reference'
        for q in (starter,trusted,reference):
            if q.exists():shutil.rmtree(q)
            q.mkdir()
        record=read_json(REF/'audit/tasks'/ident/'record.json')
        if ident.startswith('nl2-'):
            original=d/'image-workspace';extract_container(base,workspace,original)
            testnames=['tests']if package=='jsonlines'else['test_retrying.py']
            for name in testnames:
                src=original/name
                if src.is_dir():shutil.copytree(src,trusted/name)
                else:shutil.copy2(src,trusted/name)
            old=REF/'NL2RepoBench/workspaces'/('jsonlines_bo1_25ef3698/workspace'if package=='jsonlines'else'retrying_bo1_1df4cd88/workspace')
            for name in ([package]if package=='jsonlines'else['retrying.py']):
                src=old/name
                if src.is_dir():shutil.copytree(src,reference/name)
                else:shutil.copy2(src,reference/name)
            # Positive control packaging is adapter scaffolding, never given to the agent.
            (reference/'setup.py').write_text("from setuptools import setup\nsetup(name="+repr(package)+", version='0.0.0', "+("packages=['jsonlines']"if package=='jsonlines'else"py_modules=['retrying']")+")\n")
            shutil.rmtree(original)
            prompt=REF/'audit/tasks'/ident/'start.md';tests=testnames;install=True
            reference_kind='historical_generated_implementation_with_control_only_install_metadata'
        elif ident=='feature-packaging':
            shutil.copytree(REF/'audit/sources/feature-packaging-start',starter,dirs_exist_ok=True)
            shutil.copytree(REF/'audit/sources/feature-packaging',reference,dirs_exist_ok=True)
            shutil.copytree(reference/'tests',trusted/'tests')
            tests=record['tests']['FAIL_TO_PASS']+record['tests']['PASS_TO_PASS']
            prompt=REF/'audit/tasks'/ident/'prompt.md';install=False;reference_kind='original_complete_base_before_official_mask'
        else:
            extract_container(base,workspace,starter)
            shutil.copytree(starter,reference,dirs_exist_ok=True)
            cmd(['git','apply',str(REF/'audit/tasks'/ident/'test.patch')],cwd=reference)
            shutil.copytree(reference/'tests',trusted/'tests')
            cmd(['git','apply',str(REF/'audit/tasks'/ident/'gold.patch')],cwd=reference)
            tests=['tests/test_utils.py'];prompt=REF/'audit/tasks'/ident/'prompt.md';install=False
            reference_kind='dataset_gold_patch'
        for q in(starter,trusted,reference):clean_tree(q)
        # Do not offer installed full packaging implementation as an alternate answer source.
        if ident=='feature-packaging':
            build=d/'build';build.mkdir(exist_ok=True)
            (build/'Dockerfile').write_text('FROM '+base+'\nUSER root\nRUN rm -rf /opt/pytest-proj/.venv/lib/python3.10/site-packages/packaging /opt/pytest-proj/.venv/lib/python3.10/site-packages/packaging-*.dist-info /root/.cache /app/*\n')
            runtime='agent-loop-real-packaging:20261126'
            r=docker('build','--pull=false','--network=none','-t',runtime,str(build),timeout=180)
            (d/'build.log').write_bytes(r.stdout+r.stderr)
        else:runtime=base
        for q,name in((starter,'starter'),(trusted,'trusted'),(reference,'reference')):archive(q,d/(name+'.tar.gz'))
        info=image_info(runtime)
        case={'id':ident,'benchmark':bench,'package':package,'instance_id':record['instance_id'],
              'image':runtime,'image_id':info['id'],'architecture':info['architecture'],
              'workspace':workspace,'python':python,'path':path,
              'pythonpath':workspace+'/src'if ident=='feature-packaging'else workspace,
              'prompt_source':str(prompt),'prompt_sha256':sha(prompt),'record_source':str(REF/'audit/tasks'/ident/'record.json'),
              'tests':tests,'install':install,'reference_kind':reference_kind,
              'command_timeout':120,'agent_timeout':1800,'verifier_timeout':600,
              'starter_sha256':sha(d/'starter.tar.gz'),'trusted_sha256':sha(d/'trusted.tar.gz'),
              'adaptations':['offline custom MCP command tool; source/hidden tests staged independently',
                             'git history omitted to prevent reference leakage; caches omitted',
                             'test-file execution covers supplied F2P/P2P; not original trajectory evaluator'],
              'preflight':None}
        registry[ident]=case;write_json(REGISTRY,registry)
        print('PREPARED',ident,flush=True)
    return registry

def grade(case,submission,output):
    output.mkdir(parents=True,exist_ok=True)
    container='al-verify-'+uuid4().hex[:12];started=time.monotonic()
    result={'status':'verifier_error','reward':None,'started_at':now()}
    try:
        make_container(case,container,verification=True)
        stage(container,case['workspace'],submission)
        # Overwrite all trusted tests so changes to candidate tests cannot affect grading.
        stage(container,case['workspace'],(CACHE/case['id']/'trusted.tar.gz').read_bytes())
        if case['install']:
            install=docker('exec','-w',case['workspace'],container,case['python'],'-m','pip','install','--no-deps','--no-build-isolation','-e','.',timeout=180,check=False)
            (output/'install.txt').write_bytes(install.stdout+install.stderr)
            result['install_exit_code']=install.returncode
        else:result['install_exit_code']=0
        r=docker('exec','-w',case['workspace'],container,case['python'],'-m','pytest',
                 '--continue-on-collection-errors','-rA','--tb=short','--color=no','--junitxml=/tmp/result.xml',*case['tests'],
                 timeout=case['verifier_timeout'],check=False)
        (output/'verifier.txt').write_bytes(r.stdout+r.stderr)
        result['pytest_exit_code']=r.returncode
        xml=docker('exec',container,'cat','/tmp/result.xml',check=False)
        if xml.returncode==0:
            root=ET.fromstring(xml.stdout);counts={x:0 for x in('tests','failures','errors','skipped')};failures=[]
            for ts in root.iter('testsuite'):
                for k in counts:counts[k]+=int(ts.attrib.get(k,0))
            for tc in root.iter('testcase'):
                for f in list(tc):
                    if f.tag in('failure','error'):failures.append({'test':tc.attrib.get('classname','')+'::'+tc.attrib.get('name',''),'kind':f.tag,'message':f.attrib.get('message','')[:1200]})
            result.update(counts,passed=max(0,counts['tests']-counts['failures']-counts['errors']-counts['skipped']),failure_examples=failures[:12])
            result['reward']=int(result['install_exit_code']==0 and r.returncode==0 and counts['tests']>0 and counts['errors']==0 and counts['failures']==0)
            result['status']='scored'
        else:result.update(status='no_test_report',reward=0 if result['install_exit_code']!=0 else None)
    except subprocess.TimeoutExpired:result.update(status='verifier_timeout')
    except Exception as e:result.update(error=type(e).__name__+': '+str(e)[:1500])
    finally:
        docker('rm','-f',container,check=False)
        result['elapsed_seconds']=round(time.monotonic()-started,3)
        write_json(output/'score.json',result)
    return result

def preflight(names):
    registry=entries()
    for ident in names:
        c=registry[ident];out=SUITE/'preflight'/ident
        initial=grade(c,(CACHE/ident/'starter.tar.gz').read_bytes(),out/'initial')
        ref=grade(c,(CACHE/ident/'reference.tar.gz').read_bytes(),out/'reference')
        c['preflight']={'initial_reward':initial['reward'],'reference_reward':ref['reward'],
                        'passed':initial['reward']==0 and ref['reward']==1,'checked_at':now(),
                        'reference_kind':c['reference_kind']}
        registry[ident]=c;write_json(REGISTRY,registry)
        print('PREFLIGHT',ident,json.dumps(c['preflight']),flush=True)
    return registry

class DeepSeekRecorder(RecorderServer):
    def __init__(self,*args,run,**kw):self.run_dir=run;super().__init__(*args,**kw)
    def reserve(self,fields,body):
        # Count upstream generation attempts, including retries, at the same unit as GPT hooks.
        with state_lock(self.run_dir)as s:
            if fields['generation']and not self.stopped:
                if s['pre_count']>=s['budget']:
                    freeze(self.run_dir,s,'budget_boundary')
                else:
                    s['pre_count']+=1;event(self.run_dir,'pre_model_request',attempt=s['pre_count'],model='deepseek-flash')
        return super().reserve(fields,body)

def base_env(work):
    env={k:v for k,v in os.environ.items()if k in('PATH','LANG','LC_ALL','TMPDIR','USER')}
    env.update(HOME=str(work),OTEL_SDK_DISABLED='true',DISABLE_TELEMETRY='1',DISABLE_ERROR_REPORTING='1',
               CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1',CLAUDE_CODE_DISABLE_AUTO_MEMORY='1')
    return env
def codex_controller(run,work,model,effort):
    home=work/'codex';home.mkdir()
    original=Path.home()/'.codex'
    shutil.copy2(original/'auth.json',home/'auth.json')
    if(original/'models_cache.json').exists():shutil.copy2(original/'models_cache.json',home/'models_cache.json')
    hc=shlex.join([sys.executable,str(SELF),'hook','--run',str(run)])
    write_json(home/'hooks.json',{'hooks':{n:[{'hooks':[{'type':'command','command':hc,'timeout':150}]}]for n in('PreModelRequest','PostModelRequest','PreToolUse','PostToolUse','PreCompact','Stop')}})
    config='\n'.join(['model = '+json.dumps(model),'model_reasoning_effort = '+json.dumps(effort),
      'web_search = "disabled"','approval_policy = "never"','sandbox_mode = "read-only"',
      '[mcp_servers.offline]','command = '+json.dumps(sys.executable),
      'args = '+json.dumps([str(SELF),'mcp','--run',str(run)]),'required = true','tool_timeout_sec = 160','default_tools_approval_mode = "auto"',
      '[features]','shell_tool = false','apps = false','plugins = false','multi_agent_v2 = false','goals = false',
      'code_mode_host = true','browser_use = false','computer_use = false','image_generation = false',
      'workspace_dependencies = false','skill_search = false','view_image = false','sleep_tool = false',
      '[agents]','enabled = false','[analytics]','enabled = false','[history]','persistence = "none"'])+'\n'
    (home/'config.toml').write_text(config);(run/'controller-config.toml').write_text(config)
    env=base_env(work);env['CODEX_HOME']=str(home)
    return ['codex','exec','--json','--skip-git-repo-check','--ephemeral','--dangerously-bypass-hook-trust','-C',str(work/'controller'),'-'],env
def claude_controller(run,work,url,token,model='deepseek-flash',*,pin_models=False):
    mc={'mcpServers':{'offline':{'command':sys.executable,'args':[str(SELF),'mcp','--run',str(run)]}}}
    write_json(work/'mcp.json',mc)
    env=base_env(work);env.update(ANTHROPIC_BASE_URL=url+'/anthropic',ANTHROPIC_API_KEY=token,
                               CLAUDE_CONFIG_DIR=str(work/'claude'),ANTHROPIC_MODEL=model)
    if pin_models:
        for name in ('ANTHROPIC_DEFAULT_HAIKU_MODEL','ANTHROPIC_DEFAULT_SONNET_MODEL',
                     'ANTHROPIC_DEFAULT_OPUS_MODEL','CLAUDE_CODE_SUBAGENT_MODEL'):
            env[name]=model
    command=['claude','--bare','-p','--verbose','--output-format','stream-json','--model',model,
        '--tools','','--allowedTools','mcp__offline__run_task','--mcp-config',str(work/'mcp.json'),
        '--strict-mcp-config','--dangerously-skip-permissions','--disable-slash-commands',
        '--no-session-persistence','--setting-sources','']
    write_json(run/'controller-config.json',{'harness':'claude-code','model':model,'bare':True,
              'builtin_tools':[],'allowed_tools':['mcp__offline__run_task'],'endpoint':'local budget gateway',
              'settings_sources':[],'session_persistence':False})
    return command,env

def shrink_submission(run,case):
    # Keep a patch and changed/new file bytes, not another complete repository.
    with tarfile.open(CACHE/case['id']/'starter.tar.gz','r:gz')as t:
        before={m.name:t.extractfile(m).read()for m in t.getmembers()if m.isfile()}
    with tarfile.open(run/'submission.tar.gz','r:gz')as t:
        after={m.name:t.extractfile(m).read()for m in t.getmembers()if m.isfile()}
    changes=[];patch=[];dest=run/'changes';dest.mkdir(exist_ok=True)
    for name in sorted(before.keys()|after.keys()):
        a=before.get(name);b=after.get(name)
        if a==b:continue
        row={'path':name,'before_sha256':hashlib.sha256(a).hexdigest()if a is not None else None,
             'after_sha256':hashlib.sha256(b).hexdigest()if b is not None else None,
             'kind':'deleted'if b is None else'added'if a is None else'modified'}
        changes.append(row)
        if b is not None:
            p=dest/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
        try:patch.extend(difflib.unified_diff((a or b'').decode().splitlines(True),(b or b'').decode().splitlines(True),fromfile='a/'+name,tofile='b/'+name))
        except UnicodeDecodeError:patch.append(f'Binary file changed: {name}\n')
    (run/'submission.patch').write_text(''.join(patch));write_json(run/'changes.json',changes)
    return changes

def compact_controller_events(run,provider,*,raw=None,secrets=()):
    raw=raw or run/'raw-events.jsonl';out=[];counts={};messages=[]
    if raw.exists():
        with raw.open(errors='replace') as stream:
            for line in stream:
                for secret in secrets:
                    line=line.replace(secret,'[redacted]')
                try:d=json.loads(line)
                except ValueError:continue
                typ=d.get('type','unknown');counts[typ]=counts.get(typ,0)+1
                if provider=='deepseek':
                    if typ=='assistant':
                        for c in d.get('message',{}).get('content',[]):
                            if c.get('type')=='tool_use':out.append({'event':'tool_use','name':c.get('name'),'input_sha256':hashlib.sha256(json.dumps(c.get('input',{}),sort_keys=True).encode()).hexdigest()})
                            elif c.get('type')=='text':messages.append(c.get('text',''))
                    if typ=='result':out.append({k:v for k,v in d.items()if k in('type','subtype','is_error','num_turns','duration_ms','usage','modelUsage','total_cost_usd','result')})
                elif typ in('error','turn.failed','turn.completed'):out.append(d)
                elif typ=='item.completed':
                    item=d.get('item',{});kind=item.get('type','')
                    if kind=='agent_message':messages.append(item.get('text',''))
                    elif kind not in('reasoning',):
                        out.append({'type':typ,'item':{k:(str(v)[-3000:] if k in('result','error','output') else v)for k,v in item.items()if k not in('arguments','input')}})
    write_json(run/'controller-summary.json',{'event_types':counts,'key_events':out[-30:],
                 'final_message':messages[-1][-3000:]if messages else None})
    return out
def clean_run(run):
    before=sizes(run);deleted=[]
    for name in('raw-events.jsonl','raw-stderr.txt','prompt.txt','state.lock','submission.tar.gz'):
        p=run/name
        if p.exists():deleted.append({'path':name,'bytes':p.stat().st_size,'sha256':sha(p)});p.unlink()
    # A small diagnostic tail is retained before discarding full controller logs.
    write_json(run/'retention-cleanup.json',{'time':now(),'deleted':deleted,'before':before,
                 'after':sizes(run),'note':'Full conversation removed after extracting scores, changes and compact control evidence; full dialogue cannot be replayed.'})

def run_trial(ident,provider,*,budget=50,timeout=None,probe=False):
    plan=read_json(CONFIG);case=task(ident)
    if datetime.now(timezone.utc)>=datetime.fromisoformat(plan['deadline_utc'].replace('Z','+00:00')):raise ValueError('Overall deadline reached')
    if not case['preflight']or not case['preflight']['passed']:raise ValueError('Task has not passed initial/reference preflight')
    old=list(SUITE.glob('*/metadata.json'));records=[read_json(p)for p in old]
    count=sum(d.get('provider')==provider and not d.get('probe')for d in records)
    if not probe and count>=plan['max_gpt_runs'if provider=='gpt'else'max_deepseek_runs']:raise ValueError('Authorized run limit reached')
    if probe and sum(d.get('budget',0)for d in records if d.get('probe'))+budget>plan['max_probe_attempts']:raise ValueError('Probe limit reached')
    if not 1<=budget<=50:raise ValueError('Expected 1..50 request attempts')
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    run=SUITE/(stamp+'-'+provider+'-'+ident+('-probe'if probe else''));run.mkdir(parents=True)
    container='al-pilot-'+uuid4().hex[:12];started=time.monotonic();seconds=timeout or case['agent_timeout']
    metadata={'started_at':now(),'task':case,'provider':provider,'probe':probe,'budget':budget,
      'budget_unit':'model request attempts including retries; only first B attempts may change submission',
      'model':plan['gpt_model']if provider=='gpt'else'deepseek-flash','reasoning_effort':plan['reasoning_effort']if provider=='gpt'else'provider default',
      'harness':'Codex CLI with offline MCP'if provider=='gpt'else'Claude Code with offline MCP',
      'tools':['offline.run_task'],'agent_timeout_sec':seconds,'runner_sha256':sha(SELF),
      'boundary_sha256':sha(ROOT/'src/pilot_boundary.py'),'recorder_sha256':sha(ROOT/'src/request_recorder.py')}
    write_json(run/'metadata.json',metadata)
    state={'container':container,'workspace':case['workspace'],'python':case['python'],'command_timeout':case['command_timeout'],
           'budget':budget,'pre_count':0,'post_count':0,'gate_closed':False,'frozen':False,'invalid_reason':None}
    write_json(run/'state.json',state);result={'status':'runner_error','reward':None}
    recorder=None;thread=None
    try:
        make_container(case,container);stage(container,case['workspace'],(CACHE/ident/'starter.tar.gz').read_bytes())
        check=json.loads(text(docker('inspect',container)))[0]
        write_json(run/'isolation.json',{'network':check['HostConfig']['NetworkMode'],'user':check['Config']['User'],
                   'read_only_root':check['HostConfig']['ReadonlyRootfs'],'cap_drop':check['HostConfig']['CapDrop'],
                   'mounts':check['Mounts'],'image':check['Image']})
        # Same task prompt and task execution contract for both providers.
        prompt=Path(case['prompt_source']).read_text()+f'\n\nExecution environment: all task files are inside the offline Linux executor at {case["workspace"]}. Use ONLY offline.run_task to inspect/edit files and run your own/public tests. The controller working directory is empty and is not the task repository. Dependencies are preinstalled and the task container has no network. Implement the original requirements; do not modify tests to fake success. Stop when finished. Hidden evaluation is performed independently after submission and is not available during the task.\n'
        (run/'prompt.txt').write_text(prompt)
        with tempfile.TemporaryDirectory(prefix='al-controller-',dir=CACHE)as tmp:
            work=Path(tmp);(work/'controller').mkdir()
            if provider=='gpt':command,env=codex_controller(run,work,plan['gpt_model'],plan['reasoning_effort'])
            else:
                key=deepseek_api_key()
                if not key:raise ValueError('Existing DeepSeek API key is unavailable')
                log=(run/'requests.jsonl').open('x');token=uuid4().hex
                recorder=DeepSeekRecorder(('127.0.0.1',0),key,log,budget=budget,client_token=token,run=run)
                thread=threading.Thread(target=recorder.serve_forever);thread.start();recorder.arm(seconds)
                command,env=claude_controller(run,work,'http://127.0.0.1:'+str(recorder.server_port),token)
            metadata['controller_version']=text(cmd([command[0],'--version'])).strip();write_json(run/'metadata.json',metadata)
            with(run/'raw-events.jsonl').open('wb')as out,(run/'raw-stderr.txt').open('wb')as err:
                proc=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=out,stderr=err,env=env,cwd=work/'controller',start_new_session=True)
                proc.stdin.write(prompt.encode());proc.stdin.close()
                deadline=min(time.monotonic()+seconds,time.monotonic()+max(0,(datetime.fromisoformat(plan['deadline_utc'].replace('Z','+00:00'))-datetime.now(timezone.utc)).total_seconds()))
                while proc.poll()is None and time.monotonic()<deadline:
                    time.sleep(.2);s=read_json(run/'state.json')
                    if s.get('frozen'):break
                timed_out=proc.poll()is None and time.monotonic()>=deadline
                if proc.poll()is None:
                    os.killpg(proc.pid,signal.SIGTERM)
                    try:proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGKILL);proc.wait(timeout=8)
                result['controller_exit_code']=proc.returncode
                if recorder:recorder.stop('controller_finished')
                with state_lock(run)as s:
                    if not s.get('frozen'):freeze(run,s,'timeout'if timed_out else'early_exit'if proc.returncode==0 else'controller_error')
        if recorder:
            recorder.shutdown();thread.join(timeout=130);recorder.server_close();log.close();recorder=None
        s=read_json(run/'state.json');events=[json.loads(l)for l in(run/'events.jsonl').read_text().splitlines()]
        rawerr=(run/'raw-stderr.txt').read_text(errors='replace')
        (run/'controller-diagnostic.txt').write_text(rawerr[-5000:])
        ce=compact_controller_events(run,provider)
        score=grade(case,(run/'submission.tar.gz').read_bytes(),run/'evaluation')
        changes=shrink_submission(run,case)
        denied=task_exec(run,'printf INVALID_AFTER_FREEZE > '+shlex.quote(case['workspace']+'/invalid-after-freeze'))
        requests=[json.loads(l)for l in(run/'requests.jsonl').read_text().splitlines()]if(run/'requests.jsonl').exists()else[]
        errors=[r for r in requests if r['event']=='upstream_error'or r['event']=='upstream_response'and r.get('status',200)>=400]
        completed=sum(e['event']=='post_model_request'and e.get('status')=='completed'for e in events)
        controller_error=s.get('invalid_reason')or s['freeze_reason']in('controller_error','timeout')
        result.update(status='invalid_controller'if controller_error else'scored'if score['status']=='scored'else'verifier_error',
           reward=score['reward'],freeze_reason=s['freeze_reason'],request_attempts=s['included_attempts'],
           observed_request_hooks=s['pre_count'],completed_request_hooks=completed if provider=='gpt'else None,
           forwarded_generations=sum(r['event']=='forwarded'and r.get('generation')for r in requests)if provider=='deepseek'else None,
           upstream_errors=len(errors),invalid_reason=s.get('invalid_reason'),post_freeze_write_blocked=denied.get('blocked')is True,
           tool_calls=sum(e['event']=='task_exec_started'for e in events),changed_files=len(changes),
           test_counts={k:score.get(k)for k in('tests','passed','failures','errors','skipped')})
        if s['pre_count']==0 or result['tool_calls']==0:
            result.update(status='invalid_controller',invalid_reason='No effective model/tool execution')
    except Exception as e:
        result.update(error=type(e).__name__+': '+str(e)[:1800])
        if(run/'raw-stderr.txt').exists():(run/'controller-diagnostic.txt').write_bytes((run/'raw-stderr.txt').read_bytes()[-5000:])
    finally:
        if recorder:
            recorder.stop('runner_finally');recorder.shutdown();thread.join(timeout=130);recorder.server_close();log.close()
        docker('rm','-f',container,check=False)
        result.update(elapsed_seconds=round(time.monotonic()-started,3),finished_at=now())
        write_json(run/'summary.json',result)
        if(run/'raw-events.jsonl').exists()and not(run/'controller-summary.json').exists():compact_controller_events(run,provider)
        clean_run(run)
        print('RESULT',str(run),json.dumps(result,ensure_ascii=False),flush=True)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=['prepare','preflight','run','hook','mcp'])
    p.add_argument('--task',action='append');p.add_argument('--provider',choices=['gpt','deepseek'],default='gpt')
    p.add_argument('--budget',type=int,default=50);p.add_argument('--timeout',type=int);p.add_argument('--run',type=Path);p.add_argument('--probe',action='store_true')
    a=p.parse_args()
    if a.mode=='hook':return hook(a.run)
    if a.mode=='mcp':return mcp(a.run)
    if a.mode=='prepare':return prepare()
    if a.mode=='preflight':return preflight(a.task or list(entries()))
    if not a.task or len(a.task)!=1:p.error('Run requires exactly one --task')
    return run_trial(a.task[0],a.provider,budget=a.budget,timeout=a.timeout,probe=a.probe)
if __name__=='__main__':main()
