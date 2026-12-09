"""Bounded preflight of a documented environment/adapter revision, no models."""
import argparse,asyncio,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]));from scripts import batch50_native as b
async def run_one(ident,attempt,sem):
 async with sem:
  case=b.read(b.TASKS/ident/'preflight-case.json');case['preflight_attempt']=attempt
  for mode in (['oracle','nop'] if case['reference_available'] else ['nop']):await b.control(case,mode)
async def main(a):
 sem=asyncio.Semaphore(a.concurrency);await asyncio.gather(*(run_one(x,a.attempt,sem) for x in a.tasks))
p=argparse.ArgumentParser();p.add_argument('--attempt',type=int,default=2);p.add_argument('--concurrency',type=int,choices=[1,2],default=1);p.add_argument('tasks',nargs='+');a=p.parse_args();asyncio.run(main(a))
