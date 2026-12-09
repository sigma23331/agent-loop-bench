#!/usr/bin/env python3
"""Use the existing Harbor phase boundary and generation budget unchanged."""
import argparse,json,sys,hashlib
from pathlib import Path
WORKSPACE=Path(__file__).resolve().parents[1]
RUNTIME=WORKSPACE
sys.path.insert(0,str(RUNTIME))
from scripts import run_pilot as pilot
TASK='API-SOUIN-INVALIDATION'
pilot.ROOT=WORKSPACE
root=WORKSPACE/'tasks/pilot'/TASK
pilot.FIXTURES[TASK]={str(p.relative_to(root/'environment')):'/app/'+str(p.relative_to(root/'environment/repo')) for p in (root/'environment/repo').rglob('*') if p.is_file()}
# Preserve a compact, replayable submission after the existing phase gate stops
# the agent. No test or source file is changed by the capture.
def install_submission_capture():
 import asyncio
 from harbor.trial.hooks import TrialEvent
 from harbor.trial.single_step import SingleStepTrial
 base={str(p.relative_to(root/'environment/repo')):{'kind':'file','sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'mode':p.stat().st_mode&0o777,'bytes':p.stat().st_size} for p in (root/'environment/repo').rglob('*') if p.is_file()}
 program=Path(__file__).with_name('souin_capture_submission.py').read_text()
 original_install=pilot.install_boundary
 def install(image_id,recorder,callback=None,**kwargs):
  original_install(image_id,recorder,callback,**kwargs)
  stopped_emit=SingleStepTrial._emit
  async def emit(trial,event):
   await stopped_emit(trial,event)
   if event==TrialEvent.AGENT_END:
    container=await trial.agent_environment._platform._resolve_service_container('main')
    process=await asyncio.create_subprocess_exec('docker','exec','-i',container,'python3','-c',program,stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
    stdout,stderr=await process.communicate(json.dumps(base).encode())
    if process.returncode:
     recorder.record('submission_capture_failed',error=stderr.decode()[-2000:])
    else:recorder.record('submission_captured',**json.loads(stdout))
  SingleStepTrial._emit=emit
 pilot.install_boundary=install

def main():
 p=argparse.ArgumentParser();p.add_argument('--mode',choices=['oracle','nop','model'],required=True);p.add_argument('--budget',type=int,default=15);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 if a.mode=='model' and a.budget not in (15,50):p.error('Only the authorized budgets 15 and 50 are supported')
 if a.mode=='model':p.error('Souin frozen B15 and B50 are complete; no further model trial is authorized for this version')
 output=a.output.resolve()
 if output.exists():p.error('Refusing to reuse an existing trial directory')
 output.mkdir(parents=True)
 case={'task_id':TASK,'path':'tasks/pilot/'+TASK,'harness':'claude-code','model_id':'deepseek-flash','budget':a.budget,'directory':str(output)}
 case['preflight']=pilot.preflight(case)
 (output/'case.json').write_text(json.dumps(case,indent=2))
 # Fingerprint the shared project budget and phase-boundary code.
 paths=['scripts/run_pilot.py','scripts/run_smoke.py','src/request_recorder.py','src/pilot_boundary.py']
 fingerprints={x:hashlib.sha256((RUNTIME/x).read_bytes()).hexdigest() for x in paths}
 for x in ['scripts/run_souin_experiment.py','scripts/souin_capture_submission.py']:fingerprints['workspace:'+x]=hashlib.sha256((WORKSPACE/x).read_bytes()).hexdigest()
 (output/'runtime-fingerprints.json').write_text(json.dumps(fingerprints,indent=2))
 if a.mode=='model':
  from datetime import datetime,timezone
  frozen=json.loads((WORKSPACE/'runs/souin-pilot/frozen-admission.json').read_text())
  if case['preflight']['task_digest']!=frozen['task_digest']:raise RuntimeError('Frozen task changed')
  if case['preflight']['image_id']!=frozen['image_id']:raise RuntimeError('Frozen image changed')
  ledger_path=WORKSPACE/'runs/souin-pilot/model-run-ledger.json'
  ledger=json.loads(ledger_path.read_text()) if ledger_path.exists() else {}
  if str(a.budget) in ledger:raise RuntimeError('This authorized budget has already been reserved')
  if a.budget==50:
   if '15' not in ledger:raise RuntimeError('B15 must finish before conditional B50')
   previous=Path(ledger['15']['output'])
   grades=list(previous.rglob('verifier/result.json'))
   if len(grades)!=1 or json.loads(grades[0].read_text())['all_passed']:raise RuntimeError('B50 requires a completed, nonpassing B15')
  ledger[str(a.budget)]={'output':str(output),'reserved_at':datetime.now(timezone.utc).isoformat(),'task_digest':frozen['task_digest'],'fresh_initial_baseline':True,'max_attempts':1}
  ledger_path.write_text(json.dumps(ledger,indent=2))
 install_submission_capture()
 pilot.run_worker(output,case,a.mode,1800)
if __name__=='__main__':main()
