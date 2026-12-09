"""One no-model pipeline for exactly the frozen50; explicit rerun only."""
import argparse,asyncio,json,os,sys,subprocess
from pathlib import Path
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R));from scripts import batch50_native as b
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--all',action='store_true');p.add_argument('--task',action='append',default=[]);p.add_argument('--attempt',type=int,required=True,help='Fresh positive attempt number; never overwrite a prior run');p.add_argument('--concurrency',type=int,choices=[1,2],default=1);a=p.parse_args();s=b.read(b.CFG/'selection.json');allowed={x['task_id'] for x in s['selected']};tasks=sorted(allowed) if a.all else a.task
if not tasks or not set(tasks)<=allowed or a.attempt<1:p.error('Choose --all or frozen task IDs and a positive fresh --attempt')
subprocess.run([sys.executable,str(R/'scripts/validate_batch50.py')],check=True)
for k in list(os.environ):
 if k.startswith(('OPENAI_','ANTHROPIC_','DEEPSEEK_','CODEX_AUTH','CLAUDE_CODE_OAUTH')):os.environ.pop(k)
for ident in tasks:
 out=b.OUT/ident if a.attempt==1 else b.OUT/ident/('attempt-'+str(a.attempt))
 if out.exists():p.error('Attempt already exists; choose a fresh number: '+str(out))
async def one(ident,sem):
 async with sem:
  b.guard();case=b.read(b.TASKS/ident/'preflight-case.json');case['preflight_attempt']=a.attempt
  for mode in (['oracle','nop'] if case['reference_available'] else ['nop']):
   result=await b.control(case,mode)
   assert result['status']=='completed' and result['reward_value']==(1 if mode=='oracle' else 0),(ident,mode,result['status'])
async def main():
 sem=asyncio.Semaphore(a.concurrency);await asyncio.gather(*(one(x,sem) for x in tasks))
asyncio.run(main(a))
