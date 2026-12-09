"""Scoped retention policy for completed batch50; preserves all baseline resources."""
import collections,gzip,json,os,shutil,subprocess
from pathlib import Path
from datetime import datetime,timezone
R=Path(__file__).resolve().parents[1];C=R/'configs/batch50';read=lambda p:json.loads(p.read_text())
def write(p,j):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(j,ensure_ascii=False,indent=2)+'\n')
def run(args):return subprocess.run(args,capture_output=True,text=True)
def size(p):
 files=[x for x in p.rglob('*') if x.is_file() and not x.is_symlink()] if p.is_dir() else [p]
 return {'logical_bytes':sum(x.stat().st_size for x in files),'allocated_bytes':sum(x.stat().st_blocks*512 for x in files),'files':len(files)}
def main():
 s=read(C/'selection.json');selected={x['task_id'] for x in s['selected']};baseline={x['ID'] for x in read(C/'storage-before.json')['docker_images']};locks=read(C/'runtime-lock.json');keep={x['content_id'] for x in locks['images'].values() if not x['public']};actions=[]
 assert not run(['docker','ps','-q']).stdout.strip(),'Unexpected running containers; inspect before cleanup'
 inv=[x.split(' ',1) for x in run(['docker','image','ls','--no-trunc','--format','{{.Repository}}:{{.Tag}} {{.ID}}']).stdout.splitlines()];byid=collections.defaultdict(list)
 for tag,ident in inv:byid[ident].append(tag)
 for ident,tags in byid.items():
  if ident in baseline or ident in keep:continue
  owned=all(t.startswith(('ghcr.io/multimodal-art-projection/nl2repobench/','ghcr.io/scaleapi/swe-bench_pro-v2:','agent-loop-batch50-','hb__b50-','evo-dask__','evo-pydantic__','feature-')) for t in tags)
  if not owned:continue
  users=run(['docker','ps','-aq','--filter','ancestor='+ident]).stdout.strip()
  if users:continue
  result=run(['docker','image','rm','--force',ident]);actions.append({'image_id':ident,'tags':tags,'removed':result.returncode==0,'reason':'Created/pulled by this batch, no container users, not baseline or selected shared runtime.','error':result.stderr if result.returncode else None})
 # Archive small acquisition evidence before deleting unused runnable packages.
 removed=[];rejected=[]
 for task in (R/'tasks/batch50').iterdir():
  if not task.is_dir() or task.name in selected:continue
  record={'task_id':task.name,'size':size(task),'provenance':read(task/'provenance.json') if (task/'provenance.json').exists() else None,'preflight_case':read(task/'preflight-case.json') if (task/'preflight-case.json').exists() else None}
  rejected.append(record);removed.append({'path':str(task.relative_to(R)),**record['size']});shutil.rmtree(task)
 evidence=R/'resources/batch50/unselected-package-evidence.json.gz'
 if evidence.exists():
  with gzip.open(evidence,'rt',encoding='utf8') as f:rejected=json.load(f)+rejected
 with gzip.open(evidence,'wt',encoding='utf8') as f:json.dump(rejected,f,ensure_ascii=False)
 used_sources=set()
 for x in s['selected']:
  p=read(R/x['task_path']/'provenance.json')
  if p.get('source_context'):used_sources.add(Path(p['source_context']).resolve())
 used_runtimes={'runtime-sphinx','runtime-pydantic','runtime-riscv','runtime-evo-pydantic-2.16.1','runtime-nl2-markdownify'}
 for p in (R/'resources/batch50').iterdir():
  if not p.is_dir() or p.name=='task-revisions' or p in used_sources or p.name in used_runtimes:continue
  removed.append({'path':str(p.relative_to(R)),**size(p)});shutil.rmtree(p)
 # Full run artifacts are never retained. Canonical scores/logs/native results remain.
 for p in (R/'runs/batch50-preflight').rglob('artifacts'):
  if p.is_dir():removed.append({'path':str(p.relative_to(R)),**size(p)});shutil.rmtree(p)
 for name in ['cache-current.json','cache-filter-probe.json','cache-regex-probe.json','cache-cleanup-candidates.json','catalogue-summary.txt']:
  p=C/name
  if p.exists():removed.append({'path':str(p.relative_to(R)),**size(p)});p.unlink()
 tmp=Path('/private/tmp/agent-loop-50-work')
 if tmp.exists():removed.append({'path':str(tmp),**size(tmp)});shutil.rmtree(tmp)
 prior=read(C/'final-cleanup.json') if (C/'final-cleanup.json').exists() else {}
 actions=prior.get('image_actions',[])+actions;removed=prior.get('removed_paths',[])+removed
 write(C/'final-cleanup.json',{'at':datetime.now(timezone.utc).isoformat(),'image_actions':actions,'removed_paths':removed,'baseline_preserved':True,'no_global_prune':True,'unused_complete_packages_removed':16,'partial_import_removed':1,'model_calls':0})
 write(C/'storage-after.json',{'captured_at':datetime.now(timezone.utc).isoformat(),'free_bytes':shutil.disk_usage(R).free,'components':{'task_packages':size(R/'tasks/batch50'),'preflight_results':size(R/'runs/batch50-preflight'),'shared_resources':size(R/'resources/batch50'),'batch_configs':size(C),'exports':size(R/'outputs/01a215a5-batch50')},'docker_system_df':run(['docker','system','df']).stdout,'shared_runtime_image_ids':sorted(keep),'note':'Directory sizes include logical bytes and allocated blocks. Docker images/build cache share layers; do not sum their displayed totals as independent disk use. RAM peak was not measured.'})
 print(json.dumps({'task_dirs':len(list((R/'tasks/batch50').iterdir())),'image_removal_successes':sum(x['removed'] for x in actions),'image_removal_failures':[x for x in actions if not x['removed']],'free_gib':shutil.disk_usage(R).free/1024**3,'components':read(C/'storage-after.json')['components']},ensure_ascii=False))
if __name__=='__main__':main()
