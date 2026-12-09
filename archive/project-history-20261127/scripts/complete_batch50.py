"""Close the authorized static50 batch and record the retained delivery footprint."""
import collections,hashlib,json,shutil,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R));C=R/'configs/batch50';O=R/'outputs/01a215a5-batch50'
from scripts.finish_batch50_cleanup import size
read=lambda p:json.loads(p.read_text())
def write(p,j):p.write_text(json.dumps(j,ensure_ascii=False,indent=2)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(args):return subprocess.run(args,capture_output=True,text=True,check=True).stdout
selection=read(C/'selection.json');tasks=read(O/'tasks50.json');assert len(tasks['tasks'])==50
assert collections.Counter(x['difficulty'] for x in tasks['tasks'])=={'easy':10,'medium':25,'hard':15}
assert all(all(x['source_links'].get(k) for k in ['paper','code','dataset']) and len(x['category_ids'])==3 for x in tasks['tasks'])
ledger=read(O/'screening-ledger.json');assert len({x['task_id'] for x in ledger})==67
assert not run(['docker','ps','-q']).strip()
for p in O.glob('*.inspect.ndjson'):p.unlink()
for p in [Path('/private/tmp/batch50-sheet-builder'),Path('/private/tmp/batch50-sheet-qa')]:
 if p.exists():shutil.rmtree(p)
for name in ['finalize_batch50.py','finish_batch50_cleanup.py','build_batch50_workbook.mjs','validate_batch50.py','preflight_batch50.py','batch50-report-20261127.md','complete_batch50.py']:
 p=Path('/private/tmp')/name
 if p.exists():p.unlink()
assert not Path('/private/tmp/agent-loop-50-work').exists()
result=run([sys.executable,str(R/'scripts/validate_batch50.py'),'--runtime'])
snapshot=read(C/'storage-after.json');snapshot['captured_at']=datetime.now(timezone.utc).isoformat();snapshot['free_bytes']=shutil.disk_usage(R).free
for k,p in {'task_packages':R/'tasks/batch50','preflight_results':R/'runs/batch50-preflight','shared_resources':R/'resources/batch50','batch_configs':C,'exports':O}.items():snapshot['components'][k]=size(p)
snapshot['docker_system_df']=run(['docker','system','df']);snapshot['project_allocated_kib']=int(run(['du','-sk',str(R)]).split()[0]);snapshot['reused_existing_sympy_source']=size(R/'resources/harbor/sympy-c109751');before=read(C/'storage-before.json');snapshot['observed_free_bytes_change']=snapshot['free_bytes']-before['free_bytes'];write(C/'storage-after.json',snapshot)
components=snapshot['components'];labels={'task_packages':'50个Harbor题包','preflight_results':'全部候选预检结果与必要日志','shared_resources':'新增共享源码、依赖配方和精简证据','batch_configs':'筛选／指标／版本与检查记录','exports':'Excel、CSV、JSON清单'}
rows=['| 保留内容 | 逻辑大小 MiB | 文件分配块 MiB |','| --- | ---: | ---: |']
for k,x in components.items():rows.append(f"| {labels[k]} | {x['logical_bytes']/1048576:.1f} | {x['allocated_bytes']/1048576:.1f} |")
rows.append(f"| 本批上述目录合计 | {sum(x['logical_bytes'] for x in components.values())/1048576:.1f} | {sum(x['allocated_bytes'] for x in components.values())/1048576:.1f} |")
rows+=['',f"另外复用既有SymPy压缩源码{snapshot['reused_existing_sympy_source']['logical_bytes']/1048576:.1f}MiB，未再复制。保留8份共享运行环境，其中3份本来就存在、5份是本轮新增；没有保留50份独立大型环境。",'',f"主机当前空闲约{snapshot['free_bytes']/1073741824:.1f}GiB；与批次开始前相比，观察到空闲减少约{-snapshot['observed_free_bytes_change']/1073741824:.1f}GiB（含Docker等全机变化）。项目整体占用约{snapshot['project_allocated_kib']/1024:.1f}MiB，包含以前的实验文件，不等于本批50题。",'', 'Docker清理后记录：','', '```text',snapshot['docker_system_df'].strip(),'```','', '开始前Docker镜像显示67.01GB、构建缓存31.87GB；结束时见上表。两项存在共享，不能简单相加计算新增量。实测目录大小及主机空闲见configs/batch50/storage-after.json。']
p=R/'docs/batch50-report-20261127.md';txt=p.read_text();txt=txt.replace('<!-- STORAGE -->','\n'.join(rows));assert '<!-- STORAGE -->' not in txt;p.write_text(txt)
extra=[]
for ident in ['feature-pydantic__pydantic.e1dcaf9e.test_titles.e806bda8.lv1','evo-psf__requests_v2.27.0_v2.27.1','longcli-cs61_fa24_hog']:
 for p in (R/'runs/batch50-preflight'/ident/'attempt-5').glob('*/summary.json'):
  x=read(p);assert x['status']=='completed' and x['reward_value']==(1 if x['mode']=='oracle' else 0);extra.append({'path':str(p.relative_to(R)),'mode':x['mode'],'reward':x['reward_value']})
assert len(extra)==5
write(C/'completion-audit.json',{'completed_at':datetime.now(timezone.utc).isoformat(),'status':'complete','requirements':{'post_preflight_tasks':50,'difficulty':{'easy':10,'medium':25,'hard':15},'source_count':5,'hierarchical_labels':True,'source_links_present':True,'screening_attempted_unique':67,'reference_positive_and_negative':22,'no_reference_runtime_only':28,'native_harbor':True,'solver_calls':0,'static_not_empirical_difficulty':True,'original_prompts_and_tests_unchanged':True,'no_running_containers':True,'temporary_workdir_removed':True},'validator_output':result.strip(),'frozen_environment_rechecks':extra,'deliverables_sha256':{str(p.relative_to(R)):sha(p) for p in [O/'50题筛选与预检.xlsx',O/'50题清单.csv',O/'筛选台账.csv',O/'tasks50.json',O/'screening-ledger.json',R/'docs/batch50-report-20261127.md']},'code_sha256':{str(p.relative_to(R)):sha(p) for p in sorted((R/'scripts').glob('*batch50*')) if p.is_file()},'model_calls':0})
print(json.dumps({'completed':True,'tasks':50,'logical_mib':round(sum(x['logical_bytes'] for x in components.values())/1048576,1),'task_packages_mib':round(components['task_packages']['logical_bytes']/1048576,1),'free_gib':round(snapshot['free_bytes']/1073741824,1),'observed_host_used_gib_delta':round(-snapshot['observed_free_bytes_change']/1073741824,1)},ensure_ascii=False))
