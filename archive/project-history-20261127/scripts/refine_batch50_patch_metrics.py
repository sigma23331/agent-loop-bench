"""Separate handwritten scope from generated/test/doc/vendor/lockfile diff volume."""
import gzip,json,re,shutil
from pathlib import Path
R=Path(__file__).resolve().parents[1];C=R/'configs/batch50';S=R.parent/'reference_bench'

def excluded(path):
 p=Path(path);parts=set(p.parts);name=p.name.lower()
 if parts & {'tests','test','__tests__','spec','specs','docs','doc','examples','example','.github','fixtures','testdata','test_data'} or name.startswith('test_') or name.endswith(('_test.go','.test.ts','.spec.ts')) or p.suffix.lower() in {'.md','.rst'}:return 'tests_docs'
 if parts & {'vendor','vendors','third_party','thirdparty','_vendor'} or 'module_utils/six/' in path:return 'bundled_vendor'
 if parts & {'generated','gen'} or re.search(r'\.pb(?:\.[\w-]+)?\.go$|_pb2(?:_grpc)?\.py$|\.generated\.|\.gen\.',path):return 'generated'
 if name in {'go.sum','go.mod','package-lock.json','yarn.lock','pnpm-lock.yaml','poetry.lock','uv.lock','cargo.lock'}:return 'dependency_metadata'
 return None

def profile(text):
 current=None;roles={};counts={};allfiles=[]
 for line in text.splitlines():
  m=re.match(r'diff --git a/(.*?) b/(.*)',line)
  if m:current=m.group(2);roles[current]=excluded(current);counts.setdefault(current,[0,0]);allfiles.append(current)
  elif current and line.startswith('+') and not line.startswith('+++'):counts[current][0]+=1
  elif current and line.startswith('-') and not line.startswith('---'):counts[current][1]+=1
 owned=[p for p in counts if roles[p] is None];extra={k:sum(sum(v) for p,v in counts.items() if roles[p]==k) for k in {'tests_docs','generated','bundled_vendor','dependency_metadata'}}
 return {'authored_patch_file_count':len(owned),'authored_patch_directory_count':len({str(Path(p).parent) for p in owned}),'authored_patch_added_lines':sum(counts[p][0] for p in owned),'authored_patch_removed_lines':sum(counts[p][1] for p in owned),'authored_patch_lines':sum(sum(counts[p]) for p in owned),'authored_patch_file_paths':owned,'excluded_patch_lines_by_role':extra,'authored_lines_are_not_sloc':True}

def tier(m):
 n=m['authored_patch_lines'];f=m['authored_patch_file_count'];d=m['authored_patch_directory_count']
 return 'easy' if n<=100 and f<=3 and d<=2 else 'hard' if (n>=1000 and f>=3) or (n>=500 and f>=12) else 'medium'
if __name__=='__main__':
 rows=json.load(gzip.open(C/'source-rows.json.gz','rt'));patches={(b,r['instance_id']):r['patch'] for k,b in [('feature','FeatureBench V1.1'),('evo','SWE-EVO')] for r in rows[k]}
 p=C/'difficulty-policy.json'
 if not (C/'difficulty-policy-v1.json').exists():shutil.copyfile(p,C/'difficulty-policy-v1.json')
 x=json.loads(p.read_text());x['version']='static-scope-v2';x['patch_scope']={'easy':'Handwritten diff<=100 lines, <=3 files, <=2 directories','hard':'Handwritten diff>=1000 lines and >=3 files, or >=500 lines and >=12 files','medium':'other patch tasks'};x['patch_exclusions']='Tests/docs/examples, generated protobuf/code, vendored six/third-party files, lock/dependency metadata; raw patch metrics retained. Comments/blank lines remain in handwritten diff, which is not SLOC.';p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
 p=C/'catalogue.json';cat=json.loads(p.read_text());changes=[]
 for row in cat:
  if row['benchmark']=='SWE-bench Pro V2':patch=(S/'SWE-bench_Pro-os/v2/tasks'/row['instance_id']/'solution/gold_patch.diff').read_text()
  else:patch=patches.get((row['benchmark'],row['instance_id']))
  if patch is not None and row['task_form']!='from_scratch':
   m=profile(patch);before=row['difficulty'];row['metrics'].update(m);row['difficulty']=tier(m);row['difficulty_policy']='static-scope-v2'
   if before!=row['difficulty']:changes.append({'benchmark':row['benchmark'],'instance_id':row['instance_id'],'before':before,'after':row['difficulty'],'authored_lines':m['authored_patch_lines'],'excluded':m['excluded_patch_lines_by_role']})
 p.write_text(json.dumps(cat,ensure_ascii=False,indent=2)+'\n');(C/'scope-metric-refinement.json').write_text(json.dumps({'reason':'Apply source-code exclusion lessons uniformly before final selection; no model results used.','changes':changes},ensure_ascii=False,indent=2)+'\n');print('REFINED',len(changes),'tiers across full frame')
