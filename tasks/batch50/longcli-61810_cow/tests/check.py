"""Trusted original-suite adapters; no model calls."""
import hashlib,json,os,re,shutil,subprocess,sys,xml.etree.ElementTree as ET
from pathlib import Path

def main():
 here=Path('/tests');logs=Path('/logs/verifier');logs.mkdir(parents=True,exist_ok=True);(logs/'reward.txt').write_text('0\n');spec=json.loads((here/'batch-spec.json').read_text());report={'model_calls':0,'status':'verifier_error','kind':spec['kind'],'reward':0}
 try:
  if spec['kind']=='longcli':
   trusted=here/'original';project=Path(spec['workspace'])/spec['project']
   for rel,digest in spec['trusted_test_sha256'].items():assert hashlib.sha256((trusted/rel).read_bytes()).hexdigest()==digest
   shutil.copytree(trusted,project,dirs_exist_ok=True);out=Path('/app/test_output');out.mkdir(exist_ok=True)
   env=os.environ.copy();env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(project))
   if spec.get('grade_kind','ok')=='make':
    with (logs/'kernel-build.txt').open('w') as h:build=subprocess.run(['make','kernel/kernel'],cwd=project,env=env,stdout=h,stderr=subprocess.STDOUT,timeout=180)
    report['kernel_build_exit_code']=build.returncode
    assert build.returncode==0,'Starting kernel does not compile; inspect environment/source'
    subprocess.run(['make','clean'],cwd=project,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT,timeout=60)
    command=['make','grade']
   else:command=[spec['python'],'ok','--local','--score']
   with (out/'f2p_output.txt').open('w') as h:ok=subprocess.run(command,cwd=project,env=env,stdout=h,stderr=subprocess.STDOUT,timeout=spec['timeout_sec'])
   text=(out/'f2p_output.txt').read_text(errors='replace');pattern=r'Score:\s*(\d+)\s*/\s*(\d+)' if spec.get('grade_kind')=='make' else r'Score:\s+Total:\s+([\d.]+)';match=re.search(pattern,text);assert match,'Original grader produced no score'
   with (logs/'f2p-parser.txt').open('w') as h:parser=subprocess.run([spec['python'],str(trusted/'f2p.py')],cwd=project,env=env,stdout=h,stderr=subprocess.STDOUT,timeout=60)
   assert parser.returncode==0,'Original F2P parser failed'
   scores=list(out.glob('*score*.json'));assert scores,'No original F2P score file'
   payloads={p.name:json.loads(p.read_text()) for p in scores};report['original_f2p_scores']=payloads
   with (logs/'p2p.txt').open('w') as h:p2p=subprocess.run([spec['python'],'-m','pytest',str(trusted/'p2p.py'),'-rA','--tb=short','--junitxml='+str(logs/'p2p.xml')],cwd=project,env=env,stdout=h,stderr=subprocess.STDOUT,timeout=300)
   report.update(status='scored',ok_exit_code=ok.returncode,ok_points=float(match.group(1)),p2p_exit_code=p2p.returncode,f2p_parser_exit_code=parser.returncode,original_test_hashes_verified=True)
   # Read the original parser's pass flag; no replacement thresholds.
   values=[]
   for payload in payloads.values():
    if isinstance(payload,dict):
     for key in ['is_pass','success','resolved','reward']: 
      if key in payload:values.append(bool(payload[key]))
   if not values:
    for payload in payloads.values():
     if isinstance(payload,dict):
      for v in payload.values():
       if isinstance(v,dict) and 'is_pass' in v:values.append(bool(v['is_pass']))
   assert values,'Cannot map original F2P pass flag: '+str(payloads)
   report['reward']=int(all(values) and p2p.returncode==0)
   shutil.copyfile(out/'f2p_output.txt',logs/'ok.txt')
  else:raise ValueError('Unsupported verifier kind '+spec['kind'])
  (logs/'reward.txt').write_text(str(report['reward'])+'\n')
 except Exception as ex:report['error']=type(ex).__name__+': '+str(ex);raise
 finally:(logs/'score.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
