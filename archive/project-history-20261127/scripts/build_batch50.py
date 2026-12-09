"""Bounded source import/preflight driver; no inference providers."""
import argparse,asyncio,json,sys,time,traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import batch50_native as b

def main():
 p=argparse.ArgumentParser();p.add_argument('source',choices=['nl2','feature','evo','pro','long']);p.add_argument('names',nargs='+');a=p.parse_args();out=b.OUT/'attempts';out.mkdir(parents=True,exist_ok=True)
 for name in a.names:
  b.guard();key=a.source+'-'+name;path=out/(key+'.json')
  if path.exists() and b.read(path).get('status')=='completed':print('ALREADY_COMPLETED',key,flush=True);continue
  report={'source':a.source,'instance_id':name,'started_at':b.now(),'model_calls':0,'status':'running'};b.write(path,report)
  try:
   prepare={'nl2':b.prepare_nl2,'pro':b.prepare_pro,'long':b.prepare_long,'feature':getattr(b,'prepare_feature',None),'evo':getattr(b,'prepare_evo',None)}[a.source]
   if not prepare:raise RuntimeError('Adapter not implemented')
   case=prepare(name);report['task_id']=case['id'];b.write(path,report);results=[]
   for mode in (['oracle','nop'] if case['reference_available'] else ['nop']):results.append(asyncio.run(b.control(case,mode)))
   report.update(status='completed',controls=[{'mode':r['mode'],'status':r['status'],'reward':r.get('reward_value'),'score_status':r.get('score',{}).get('status')} for r in results])
  except Exception as ex:report.update(status='failed',error=type(ex).__name__+': '+str(ex));(out/(key+'.trace.txt')).write_text(traceback.format_exc());print('FAILED',key,report['error'],flush=True)
  finally:report['finished_at']=b.now();b.write(path,report)
  print('ATTEMPT',key,report['status'],flush=True)
if __name__=='__main__':main()
