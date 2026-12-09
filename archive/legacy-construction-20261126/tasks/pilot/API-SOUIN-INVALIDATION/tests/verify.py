#!/usr/bin/env python3
"""Composite grader: immutable old tests, then independent external HTTP checks."""
import hashlib,json,os,subprocess,time
from pathlib import Path
ROOT=Path('/app'); HERE=Path(__file__).resolve().parent
OUT=Path('/logs/verifier');OUT.mkdir(parents=True,exist_ok=True)
os.environ.update(GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off',GOFLAGS='',GOENV='off',GOWORK='off')
result={'p2p':[], 'test_integrity':True, 'build':None, 'ftp':None}
manifest=json.loads((HERE/'p2p-manifest.json').read_text())
expected=json.loads((HERE/'p2p-expected.json').read_text())
changed=[name for name,digest in manifest.items() if not (ROOT/name).is_file() or hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest]
result['test_integrity']=not changed;result['changed_tests']=changed
for entry in json.loads((HERE/'p2p-plan.json').read_text()):
 name=entry['module'].replace('/','_').replace('.','root')
 begun=time.monotonic()
 command=['go','test','-mod=readonly','-count=1','-timeout=180s','-run=.','-json',*entry['packages']]
 try:
  process=subprocess.run(command,cwd=ROOT/entry['module'],capture_output=True,text=True,timeout=360)
  events=[json.loads(l) for l in process.stdout.splitlines() if l.startswith('{')]
  tests=[e for e in events if e.get('Test') and e['Action'] in ('pass','fail','skip')]
  item={'module':entry['module'],'exit_code':process.returncode,'passed':sum(e['Action']=='pass' for e in tests),'failed':sum(e['Action']=='fail' for e in tests),'skipped':sum(e['Action']=='skip' for e in tests),'failures':[{k:e[k] for k in ('Package','Test') if k in e} for e in events if e['Action']=='fail']}
  collected={e['Package']+'::'+e['Test'] for e in events if e['Action']=='pass' and e.get('Test')}
  item['missing_tests']=sorted(set(expected[entry['module']])-collected)
  if item['missing_tests']:item['exit_code']=1
  (OUT/(name+'-p2p.jsonl')).write_text(process.stdout)
  (OUT/(name+'-p2p.stderr')).write_text(process.stderr)
 except OSError as exc:
  item={'module':entry['module'],'exit_code':127,'error':str(exc)}
 except subprocess.TimeoutExpired as exc:
  item={'module':entry['module'],'exit_code':124,'error':'test_timeout'}
 item['seconds']=round(time.monotonic()-begun,3);result['p2p'].append(item)
 print(json.dumps(item),flush=True)
# Build the submitted public entrypoint as promised, then build an identical
# sealed public adapter to ensure that library behavior is being graded.
builds=[]
for destination,source in [('/tmp/submitted-gateway','./cmd/cache-gateway'),('/tmp/verifier-gateway',str(HERE/'gateway.go'))]:
 try:
  p=subprocess.run(['go','build','-mod=readonly','-o',destination,source],cwd=ROOT,capture_output=True,text=True,timeout=180)
  builds.append({'source':source,'exit_code':p.returncode,'stderr':p.stderr})
 except OSError as exc:
  builds.append({'source':source,'exit_code':127,'stderr':str(exc)})
 except subprocess.TimeoutExpired:
  builds.append({'source':source,'exit_code':124,'stderr':'build_timeout'})
result['build']=builds
(OUT/'ftp.json').unlink(missing_ok=True)
result['ftp_exit']=None
if all(x['exit_code']==0 for x in builds):
 try:
  p=subprocess.run(['python3',str(HERE/'test_invalidation.py'),'--gateway','/tmp/verifier-gateway','--output',str(OUT/'ftp.json')],cwd=ROOT,text=True,timeout=240)
  result['ftp_exit']=p.returncode
  if (OUT/'ftp.json').exists():result['ftp']=json.loads((OUT/'ftp.json').read_text())
 except subprocess.TimeoutExpired:
  result['ftp_exit']=124;result['ftp_error']='suite_timeout'
 except (OSError,ValueError) as exc:
  result['ftp_exit']=127;result['ftp_error']=str(exc)
passed=result['test_integrity'] and all(x['exit_code']==0 for x in result['p2p']) and all(x['exit_code']==0 for x in builds) and result['ftp_exit']==0 and result['ftp'] is not None and result['ftp']['all_passed']
result['all_passed']=passed
(OUT/'result.json').write_text(json.dumps(result,indent=2))
raise SystemExit(0 if passed else 1)
