"""One frozen DeepSeek B50 trial per clarified task; no automatic repeats."""
import argparse
import asyncio
from datetime import datetime,timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts import run_deepseek_completion as runner
from scripts import run_real_pilot as old
from scripts import validate_harbor_tasks as controls
PLAN=ROOT/'configs/experiments/deepseek-prompt-v2-b50-20261126.json'

def write(p,d):controls.write(p,d)
def check_inputs(plan):
 for case in plan['tasks']:
  task=ROOT/case['path']
  assert {str(p.relative_to(task)):old.sha(p) for p in sorted(task.rglob('*')) if p.is_file()}==case['task_file_sha256'],case['id']

def archive_runtime(output):
 with tarfile.open(output/'runtime-sources.tar.gz','w:gz') as archive:
  for rel in ('scripts/run_prompt_v2_b50.py','scripts/run_deepseek_completion.py','src/deepseek_harbor_agent.py','scripts/run_real_pilot.py','src/request_recorder.py','src/pilot_boundary.py','scripts/validate_harbor_tasks.py'):
   archive.add(ROOT/rel,arcname=rel)

async def execute(probe):
 plan=old.read_json(PLAN);check_inputs(plan)
 output=ROOT/plan['probe_output' if probe else 'output']
 assert not output.exists(),'Do not overwrite or repeat an authorized batch'
 if not probe:
  evidence=old.read_json(ROOT/plan['probe_output']/'experiment.json')
  assert evidence['status']=='completed' and evidence['model_runs']==0
  assert evidence['budget_per_trial']==50
  assert evidence['adapter_sha256']==old.sha(ROOT/'src/deepseek_harbor_agent.py')
  # Claim the one permitted campaign before creating any agent/controller.
  with PLAN.open('r+') as lock:
   fcntl.flock(lock,fcntl.LOCK_EX)
   current=json.load(lock);assert current['status']=='planned'
   current.update(status='running',started_at=old.now())
   lock.seek(0);json.dump(current,lock,ensure_ascii=False,indent=2);lock.write('\n');lock.truncate()
 output.mkdir(parents=True)
 archive_runtime(output)
 before=controls.inventory()
 report={'started_at':old.now(),'status':'running','model_runs':0 if probe else 3,
   'budget_per_trial':50,'model_request_cap':0 if probe else 150,
   'probe':probe,'native_harbor':True,'revision':'20261126-prompt-v2',
   'model':'deepseek-flash','harness':'Claude Code with offline.run_task',
   'hidden_feedback_to_model':False,'automatic_repeats':0,
   'adapter_sha256':old.sha(ROOT/'src/deepseek_harbor_agent.py'),
   'runner_sha256':old.sha(Path(__file__)), 'plan_sha256_at_start':old.sha(PLAN),
   'results':[]}
 write(output/'frozen-plan.json',plan)
 write(output/'experiment.json',report)
 try:
  if probe:
   case=next(c for c in plan['tasks'] if c['id']=='nl2-retrying')
   report['results']=[await runner.run_case(case,output,'probe',budget=50,seconds=120,expected_revision=case['revision'])]
  else:
   semaphore=asyncio.Semaphore(plan['max_concurrency'])
   async def run_one(case):
    async with semaphore:
     check_inputs(plan)
     return await runner.run_case(case,output,'model',budget=50,seconds=plan['timeout_per_run_sec'],expected_revision=case['revision'])
   results=await asyncio.gather(*(run_one(case) for case in plan['tasks']),return_exceptions=True)
   for case,result in zip(plan['tasks'],results):
    if isinstance(result,Exception):
     report['results'].append({'task_id':case['id'],'status':'invalid','error':type(result).__name__+': '+str(result)[:2000]})
    else:
     assert result['controller']['request_attempts']<=50
     report['results'].append(result)
   report['actual_model_request_attempts']=sum(old.read_json(p).get('model_calls',0) for p in output.glob('*/model/controller/controller-result.json'))
   assert report['actual_model_request_attempts']<=150
  check_inputs(plan)
  report['all_task_inputs_unchanged']=True
  report['status']='completed' if all(r.get('status')!='invalid' for r in report['results']) else 'completed_with_invalid_trials'
 except Exception as error:
  report.update(status='failed',error=type(error).__name__+': '+str(error)[:2000])
  raise
 finally:
  deleted=[]
  for runtime in output.glob('*/'+('probe' if probe else 'model')+'/controller'):
   old.clean_run(runtime)
   snaps=runtime/'snapshots'
   if snaps.exists():
    deleted.extend({'path':str(p.relative_to(output)),'bytes':p.stat().st_size,'sha256':old.sha(p)} for p in snaps.iterdir())
    shutil.rmtree(snaps)
  after=controls.inventory();images=[]
  for image_id in set(after.values())-set(before.values()):
   tags=[name for name,value in after.items() if value==image_id]
   if tags and all(name.startswith('hb__') for name in tags) and not controls.docker('ps','-aq','--filter','ancestor='+image_id).stdout.strip():
    controls.docker('image','rm',*tags);images.extend(tags)
  report['finished_at']=old.now()
  write(output/'cleanup.json',{'snapshot_archives_removed':deleted,'task_image_tags_removed':images,'shared_dependencies_preserved':True})
  write(output/'experiment.json',report)
  if not probe:
   current=old.read_json(PLAN)
   current.update(status=report['status'],finished_at=report['finished_at'],actual_model_request_attempts=report.get('actual_model_request_attempts'),new_runs_authorized=False)
   write(PLAN,current)
  print('EXPERIMENT',json.dumps(report,ensure_ascii=False),flush=True)

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--probe',action='store_true');args=parser.parse_args()
 os.environ.update(HARBOR_TELEMETRY='0',OTEL_SDK_DISABLED='true',PYTHONDONTWRITEBYTECODE='1')
 asyncio.run(execute(args.probe))
if __name__=='__main__':main()
