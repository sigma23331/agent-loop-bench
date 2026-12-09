"""Reuse the prior cloc2.06 exclusions to measure fixed starts and trusted test bundles."""
import ast,collections,gzip,hashlib,json,re,shutil,subprocess,sys,tarfile,tempfile
from pathlib import Path
R=Path(__file__).resolve().parents[1];S=R.parent/'reference_bench';C=R/'configs/batch50';T=Path('/private/tmp/agent-loop-50-work/measurement');T.mkdir(exist_ok=True)
old=S/'audit/metrics/measure.py';source=old.read_text();tree=ast.parse(source);names={'EXCLUDE_DIRS','THIRD','DOCS','SOURCE_EXT','TEST_DIRS'};funcs={'source_candidate','common_role','classify'};nodes=[]
for n in tree.body:
 if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in names for t in n.targets):nodes.append(n)
 if isinstance(n,ast.FunctionDef) and n.name in funcs:nodes.append(n)
ns={'Path':Path,'re':re};exec(compile(ast.Module(body=nodes,type_ignores=[]),str(old),'exec'),ns)
cloc=S/'audit/metrics/tools/cloc'; prior={(x['benchmark'],x['instance_id']):x for x in json.loads((S/'audit/metrics/output/detailed_metrics.json').read_text())}
def read(p):return json.loads(p.read_text())
def measure(root,benchmark,mode='source',prefix=None):
 paths=[]
 for p in sorted(root.rglob('*')):
  if not p.is_file() or p.is_symlink() or set(p.relative_to(root).parts)&ns['EXCLUDE_DIRS']:continue
  rel=p.relative_to(root)
  if prefix and not any(str(rel)==z or str(rel).startswith(z+'/') for z in prefix):continue
  role=ns['classify'](p,root,'nl2_tests' if mode=='tests' and benchmark=='NL2RepoBench' else 'external_tests' if mode=='tests' else 'source',{'benchmark':benchmark,'id':'batch50','test_roots':[True]})
  if role not in ({'production'} if mode=='source' else {'test'}):continue
  if ns['source_candidate'](p):paths.append(p)
 if not paths:return {'code_lines':0,'source_files':0,'languages':{},'module_directories':0}
 inputs=T/'inputs.txt';inputs.write_text('\n'.join(map(str,paths))+'\n');out=T/'cloc.json';run=subprocess.run(['perl',str(cloc),'--json','--by-file','--skip-uniqueness','--timeout=0','--list-file='+str(inputs),'--out='+str(out)],capture_output=True,timeout=180);run.check_returncode();raw=read(out);langs=collections.Counter();code=count=0;dirs=set()
 for p in paths:
  x=raw.get(str(p))
  if x:code+=x['code'];count+=1;langs[x['language']]+=x['code'];dirs.add(str(p.relative_to(root).parent))
 return {'code_lines':code,'source_files':count,'languages':dict(langs),'module_directories':len(dirs)}
def extract(blob,dest,strip=False):
 with tarfile.open(blob) as t:
  if strip:
   for m in t.getmembers():
    parts=Path(m.name).parts
    if len(parts)>1:m.name=str(Path(*parts[1:]));t.extract(m,dest,filter='data')
  else:t.extractall(dest,filter='data')
result={};previous=C/'background-metrics.json'
if previous.exists():result=read(previous)
for task in sorted((R/'tasks/batch50').iterdir()):
 if not (task/'preflight-case.json').exists() or task.name in result:continue
 prov=read(task/'provenance.json');b=prov['benchmark'];ident=prov['instance_id'];row={'task_id':task.name,'method':'cloc2.06 with prior audit role exclusions','measurement_scope':'Fixed agent starting production code; full trusted test bundle, not runtime case count.','classifier_sha256':hashlib.sha256(old.read_bytes()).hexdigest()}
 if b=='LongCLI-Bench':
  p=prior.get((b,ident));row.update(production=p['production'] if p else None,tests=p['tests'] if p else None,metric_source='existing_full_LongCLI_audit')
 elif b=='NL2RepoBench':
  row['production']={'code_lines':0,'source_files':0,'languages':{},'module_directories':0};archive=task/'tests/original-tests.tar.gz'
  if archive.exists():
   with tempfile.TemporaryDirectory(dir=T) as d:extract(archive,Path(d));row['tests']=measure(Path(d),b,'tests')
 elif b in ['FeatureBench V1.1','SWE-EVO']:
  blob=Path(prov['source_context'])/'source.tar.gz';repo=prov['repository'].split('/')[-1];prefix={'hatch':['src/hatch'],'requests':['requests']}.get(repo,[repo])
  with tempfile.TemporaryDirectory(dir=T) as d:
   view=Path(d);extract(blob,view,True);overlay=task/'environment/masked-overlay.tar.gz'
   if overlay.exists():extract(overlay,view)
   row['production']=measure(view,b,prefix=prefix)
  archive=task/'tests/original-tests.tar.gz'
  with tempfile.TemporaryDirectory(dir=T) as d:extract(archive,Path(d));row['tests']=measure(Path(d),b,'tests')
  row['source_archive_sha256']=hashlib.sha256(blob.read_bytes()).hexdigest()
 else:
  p=prior.get((b,ident))
  if not p:p=next((v for (pb,pi),v in prior.items() if pi==ident),None)
  row.update(production=p['production'] if p else None,tests=p['tests'] if p else None,metric_source='existing_audit' if p else 'patch_scope_only_repository_sloc_not_measured')
 result[task.name]=row;previous.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print('MEASURED',task.name,(row.get('production') or {}).get('code_lines'),flush=True)
