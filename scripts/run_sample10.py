"""Run the locked sample, with separate reference, budget probe and paid stages."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from importlib.metadata import version

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from harbor.job import Job
from harbor.models.job.config import JobConfig
from harbor.trial.hooks import TrialEvent
from scripts import run_real_pilot as old
from scripts import validate_harbor_tasks as controls
from scripts.finalize_batch50 import manifest
from src.deepseek_harbor_agent import DeepSeekHarborAgent
from src.pilot_boundary import QUIESCE

PLAN = ROOT/'configs/experiments/batch50-sample10-20261127.json'
OUT = ROOT/'runs/20261127-sample10'
ROWS = {r['display_id']: r for r in old.read_json(PLAN)['tasks']}
EXECUTION = ROOT/'configs/experiments/batch50-sample10-execution-20261127.json'
EXEC_ROWS = {r['display_id']:r for r in old.read_json(EXECUTION)['tasks']}
ROWS.update(EXEC_ROWS)
PILOT = old.read_json(EXECUTION)['pilot']
read = old.read_json
write = controls.write
docker = controls.docker
# Mirror the frozen Harbor artifact exclusions. Represent links without following them.
SCAN = """
import hashlib,json,os,sys
from pathlib import Path
r=Path(sys.argv[1])
files={}
for base,dirs,names in os.walk(r):
 dirs[:]=[n for n in dirs if n not in {'.git','__pycache__','.pytest_cache','test_output'}]
 for n in names+[d for d in dirs if (Path(base)/d).is_symlink()]:
  p=Path(base)/n
  if n.endswith('.pyc'):continue
  if p.is_symlink():value='link:'+os.readlink(p)
  elif p.is_file():value=hashlib.sha256(p.read_bytes()).hexdigest()
  else:continue
  files[str(p.relative_to(r))]=value
print(json.dumps(files,sort_keys=True))
"""
def scan_container(state):
    return json.loads(docker('exec',state['container'],state['python'],'-c',SCAN,state['workspace']).stdout)

def freeze_manifest(run,state,reason):
    if state.get('frozen'):
        return
    state['gate_closed']=True
    old.event(run,'gate_closed',reason=reason,included_attempts=state['pre_count'])
    old.event(run,'agent_quiesced',**json.loads(docker('exec','--user','1000:1000',state['container'],state['python'],'-c',QUIESCE).stdout))
    write(run/'submission-manifest.json',scan_container(state))
    state.update(frozen=True,freeze_reason=reason,included_attempts=state['pre_count'])
    old.event(run,'snapshot_frozen',reason=reason,included_attempts=state['pre_count'])

class SampleAgent(DeepSeekHarborAgent):
    freeze = staticmethod(freeze_manifest)

async def trial(label,mode):
    row=ROWS[label]
    task=ROOT/row['task_path']
    assert manifest(task)==row['task_file_sha256']
    case=read(task/'preflight-case.json')
    dest=OUT/mode/label
    dest.mkdir(parents=True,exist_ok=False)
    runtime=dest/'controller'
    runtime.mkdir()
    if mode=='model':
        write(dest/'start.json',{'claimed_at':old.now(),'task':row['task_id'],'budget':50})
    state=dict(workspace=case['workspace'],python=case['python'])
    audit={}
    baseline={}
    async def hook(event):
        if event.event==TrialEvent.AGENT_START:
            proj=re.sub('[^a-z0-9_-]','-',(event.trial_name+'__env').lower())
            ids=docker('ps','-q','--filter','label=com.docker.compose.project='+proj,'--filter','label=com.docker.compose.service=main').stdout.split()
            assert len(ids)==1
            container=ids[0].decode()
            state['container']=container
            (dest/'container-id.txt').write_text(container)
            info=json.loads(docker('inspect',container).stdout)[0]
            assert info['Config']['User']=='1000:1000' and info['HostConfig']['NetworkMode']=='none'
            docker('exec',container,'sh','-c','test ! -e /tests && test ! -e /solution')
            audit.update(agent_image=info['Image'],agent_hostname=info['Config']['Hostname'],offline=True)
            baseline.update(scan_container(state))
        elif event.event==TrialEvent.AGENT_END:
            audit['end_manifest']=scan_container(state)
            if mode not in ('reference','scope','compatible'):
                assert audit['end_manifest']==read(runtime/'submission-manifest.json')
        elif event.event==TrialEvent.VERIFICATION_START:
            assert 'end_manifest' in audit and not docker('ps','-q','--filter','id='+state['container']).stdout.strip()
            audit['separate_verification']=True
    args=dict(run_dir=str(runtime),container_file=str(dest/'container-id.txt'),workspace=state['workspace'],python=state['python'],budget=50,seconds=1800,mode=mode)
    if mode in ('reference','scope','compatible'):
        args.update(mode='replay',snapshot='/private/tmp/b50-ref-20261127/'+row['instance_id']+('-compatible' if mode=='compatible' else '')+'.tar.gz')
    cfg=JobConfig.model_validate(dict(job_name=mode,jobs_dir=str(dest/'jobs'),n_attempts=1,n_concurrent_trials=1,quiet=True,retry={'max_retries':0},agents=[{'import_path':'scripts.run_sample10:SampleAgent','model_name':'deepseek-flash','skip_model_parsing':True,'override_timeout_sec':1980,'kwargs':args}],tasks=[{'path':str(task)}],environment={'type':'docker','delete':True}))
    job=await Job.create(cfg)
    for e in [TrialEvent.AGENT_START,TrialEvent.AGENT_END,TrialEvent.VERIFICATION_START]:job.add_hook(e,hook)
    await job.run()
    trialfile,=list((dest/'jobs'/mode).glob('*/result.json'))
    result=read(trialfile)
    assert not result.get('exception_info'),str(result.get('exception_info'))[:700]
    controller=read(runtime/'controller-result.json')
    assert not controller.get('invalid_reason'),controller
    artifact=trialfile.parent/'artifacts'/state['workspace'].lstrip('/')
    after=json.loads(subprocess.check_output([sys.executable,'-c',SCAN,str(artifact)]))
    frozen=audit.pop('end_manifest')
    assert after==frozen,[(x,after.get(x),frozen.get(x)) for x in frozen.keys()|after.keys() if after.get(x)!=frozen.get(x)][:3]
    assert audit['separate_verification']
    diff={k:{'before':baseline.get(k),'after':after.get(k)} for k in sorted(after.keys()|baseline.keys()) if after.get(k)!=baseline.get(k)}
    if label=='T19':assert not any('/tests/' in k for k in diff)
    write(dest/'changes.json',diff)
    if mode=='model':
        with tarfile.open(dest/'changed-files.tar.gz','w:gz') as tar:
            for k,v in diff.items():
                if v['after'] is not None:tar.add(artifact/k,arcname=k,recursive=False)
    reward=result['verifier_result']['rewards']['reward']
    if mode not in ('reference','scope','compatible'):
        events=[json.loads(l) for l in (runtime/'requests.jsonl').read_text().splitlines()]
        attempts=sum(e['event']=='forwarded' and e.get('generation',False) for e in events)
        assert attempts==controller['request_attempts']<=50 and controller['post_freeze_write_blocked']
        if mode=='probe':assert reward==0 and controller['probe_passed'] and controller['model_calls']==0 and any(e['event']=='blocked' for e in events)
        else:assert attempts==controller['model_calls'] and attempts>0
    write(dest/'summary.json',dict(task=row['task_id'],prompt_sha256=row['original_prompt_sha256'],mode=mode,reward=reward,harbor_version=version('harbor'),controller=controller,lifecycle=audit,submission_sha256=hashlib.sha256(json.dumps(frozen,sort_keys=True).encode()).hexdigest(),trial_result=str(trialfile.relative_to(ROOT))))
    shutil.rmtree(trialfile.parent/'artifacts')
    old.clean_run(runtime)
    print(mode,label,reward,flush=True)

async def main(stage):
    if stage=='pilot':
        assert read(OUT/'probe/T03/summary.json')['controller']['probe_passed']
    if stage=='rest':
        for label in PILOT:assert read(OUT/'model'/label/'summary.json')['lifecycle']['separate_verification']
    labels={'probe':['T03'],'compatible':['T23'],'scope':['T16','T36'],'reference':['T03','T30','T47'],'reserve-reference':['T23','T48','T04'],'pilot':PILOT,'rest':[k for k in EXEC_ROWS if k not in PILOT]}[stage]
    sem=asyncio.Semaphore(1 if stage=="reserve-reference" else 2)
    async def one(label):
        async with sem:await trial(label,'model' if stage in ['pilot','rest'] else 'reference' if stage=='reserve-reference' else stage)
    results=await asyncio.gather(*(one(i) for i in labels),return_exceptions=True)
    for r in results:
        if isinstance(r,BaseException):raise r
if __name__=='__main__':
    os.environ.update(HARBOR_TELEMETRY='0',OTEL_SDK_DISABLED='true',PYTHONDONTWRITEBYTECODE='1')
    parser=argparse.ArgumentParser()
    parser.add_argument('stage',choices=['compatible','reference','scope','reserve-reference','probe','pilot','rest'])
    asyncio.run(main(parser.parse_args().stage))
