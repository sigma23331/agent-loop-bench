import json,gzip,re,hashlib,collections,random
from pathlib import Path
R=Path('/Users/sigma2331/Desktop/代码/agent-loop-bench');S=R.parent/'reference_bench';C=R/'configs/batch50'
rows=json.load(gzip.open(C/'source-rows.json.gz','rt'));frame={(x['benchmark'],x['instance_id']):x for x in json.loads((S/'audit/software_types/sampling_frame_with_software_types.json').read_text())};types={(x['benchmark'],x['instance_id']):x for x in json.loads((S/'audit/software_types/task_software_types.json').read_text())}
policy={'version':'static-scope-v1','applies_before_preflight_selection':True,'model_results_used':False,'patch_scope':{'easy':'provided diff<=100 lines, <=3 files, <=2 directories','hard':'provided diff>=1000 lines and >=3 files, or >=500 lines and >=12 files','medium':'other patch tasks'},'from_scratch':{'easy':'<=10 explicit API definitions and <=100 declared cases and <50000 prompt chars','hard':'>=45 explicit API definitions and >=150 declared cases, or >=80 API definitions','medium':'other from-scratch tasks'},'longcli':{'easy':'1–5 implementation placeholders; zero means unclassified','hard':'>=20 implementation placeholders and >=3 source files containing placeholders','medium':'other project-completion tasks'},'limitations':['Relative static workload proxies, not model-verified difficulty.','Patch counts describe provided mask/reference diff, not minimum required solution.','Declared tests and prompt detail vary by source; retain raw dimensions.','No rescaling to meet quotas after observing preflight outcomes.']}
(C/'difficulty-policy.json').write_text(json.dumps(policy,ensure_ascii=False,indent=2)+'\n')
def diff(p):
 fs=[];a=d=0
 for l in p.splitlines():
  if l.startswith('+++ b/'):fs.append(l[6:])
  elif l.startswith('+') and not l.startswith('+++'):a+=1
  elif l.startswith('-') and not l.startswith('---'):d+=1
 prod=[f for f in fs if not any(z in {'tests','test','docs','.github'} for z in Path(f).parts) and not Path(f).name.startswith('test_')]
 # retain total patch count as conservative proxy; do not silently call it production-only
 return {'patch_files':len(set(fs)),'patch_directories':len({str(Path(f).parent) for f in fs}),'patch_added_lines':a,'patch_removed_lines':d,'patch_lines':a+d,'production_file_count':len(set(prod)),'patch_file_paths':fs}
def tier(m):
 n=m['patch_lines'];f=m['patch_files'];d=m['patch_directories']
 return 'easy' if n<=100 and f<=3 and d<=2 else 'hard' if (n>=1000 and f>=3) or (n>=500 and f>=12) else 'medium'
cat=[]
for kind,b in [('feature','FeatureBench V1.1'),('evo','SWE-EVO')]:
 for x in rows[kind]:
  if kind=='feature' and x['instance_id'].endswith('lv2'):form='from_scratch'
  else:form='repository_feature' if kind=='feature' else 'repository_evolution'
  m=diff(x['patch']);prompt=x['problem_statement'];m.update(prompt_characters=len(prompt),explicit_api_definitions=len(re.findall(r'^\s*(?:async\s+)?def\s+\w+\s*\(',prompt,re.M)))
  t=tier(m) if form!='from_scratch' else 'unclassified'
  cat.append({'benchmark':b,'instance_id':x['instance_id'],'repository':x['repo'],'base_commit':x['base_commit'],'task_form':form,'difficulty':t,'metrics':m,'reference_kind':'original_base_before_mask' if kind=='feature' else 'official_patch','status':'catalogued','source_row_kind':kind,'difficulty_confidence':'medium','static_only':True})
for p in sorted((S/'NL2RepoBench/test_files').iterdir()):
 if not p.is_dir():continue
 prompt=(p/'start.md').read_text();apis=len(re.findall(r'^\s*(?:async\s+)?def\s+\w+\s*\(',prompt,re.M));q=frame.get(('NL2RepoBench',p.name),{});tests=q.get('test_selection',{}).get('declared_test_cases')
 t='easy' if apis<=10 and (tests or 0)<=100 and len(prompt)<50000 else 'hard' if (apis>=45 and (tests or 0)>=150) or apis>=80 else 'medium'
 cat.append({'benchmark':'NL2RepoBench','instance_id':p.name,'repository':p.name,'task_form':'from_scratch','difficulty':t,'metrics':{'explicit_api_definitions':apis,'declared_test_cases':tests,'prompt_characters':len(prompt),'production_code_lines':0},'reference_kind':'unavailable','status':'catalogued','difficulty_confidence':'low','static_only':True})
for p in sorted((S/'longcli-bench/tasks_long_cli').iterdir()):
 if not p.is_dir() or not (p/'task.yaml').exists() or p.name=='terminal-bench_task':continue
 markers=0;mf=0
 for q in p.rglob('*'):
  if not q.is_file() or any(z in {'tests','.git','gui_files'} for z in q.relative_to(p).parts) or q.suffix not in {'.py','.c','.h','.cpp','.cc','.hpp','.scm'}:continue
  tx=q.read_text(errors='replace');n=len(re.findall(r'YOUR CODE HERE|YOUR-CODE-HERE|raise NotImplementedError|//\s*TODO',tx));markers+=n;mf+=bool(n)
 t='unclassified' if markers==0 else 'easy' if markers<=5 else 'hard' if markers>=20 and mf>=3 else 'medium'
 cat.append({'benchmark':'LongCLI-Bench','instance_id':p.name,'repository':p.name,'task_form':'project_completion','difficulty':t,'metrics':{'implementation_placeholders':markers,'files_with_placeholders':mf,**{k:v for k,v in frame.get(('LongCLI-Bench',p.name),{}).items() if k in ['production_code_lines','production_source_files','module_directory_count','production_languages']}},'reference_kind':'unavailable','status':'catalogued','difficulty_confidence':'low','static_only':True})
for p in sorted((S/'SWE-bench_Pro-os/v2/tasks').iterdir()):
 if not p.is_dir():continue
 m=diff((p/'solution/gold_patch.diff').read_text());repo=re.split(r'-[0-9a-f]{40}',p.name.removeprefix('instance_'))[0].replace('__','/');cat.append({'benchmark':'SWE-bench Pro V2','instance_id':p.name,'repository':repo,'task_form':'repository_change','difficulty':tier(m),'metrics':m,'reference_kind':'official_patch','status':'catalogued','difficulty_confidence':'medium','static_only':True})
for x in cat:
 prev=types.get((x['benchmark'],x['instance_id']))
 if not prev and x['benchmark']=='SWE-bench Pro V2':prev=next((v for (b,i),v in types.items() if i==x['instance_id']),None)
 x['previous_project_domain']=prev.get('application_domain_label') if prev else None;x['previous_software_form']=prev.get('software_form_label') if prev else None
 x['selection_hash']=hashlib.sha256(('20261126:'+x['benchmark']+':'+x['instance_id']).encode()).hexdigest()
(C/'catalogue.json').write_text(json.dumps(cat,ensure_ascii=False,indent=2)+'\n')
print('CATALOGUE',len(cat));print(collections.Counter((x['benchmark'],x['difficulty']) for x in cat));print('NL2',[(x['instance_id'],x['difficulty'],x['metrics']['explicit_api_definitions']) for x in cat if x['benchmark']=='NL2RepoBench']);print('LongCLI',[(x['instance_id'],x['difficulty'],x['metrics']['implementation_placeholders']) for x in cat if x['benchmark']=='LongCLI-Bench'])
