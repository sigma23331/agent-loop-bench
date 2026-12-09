"""Freeze/export the authorized no-model batch; never calls a solver."""
import argparse, collections, csv, hashlib, io, json, os, re, shutil, subprocess, sys, tarfile
from pathlib import Path
from datetime import datetime, timezone
import yaml
R=Path(__file__).resolve().parents[1]
if R==Path('/'): R=Path('/Users/sigma2331/Desktop/代码/agent-loop-bench')
C=R/'configs/batch50'; O=R/'outputs/01a215a5-batch50'; TMP=Path('/private/tmp/agent-loop-50-work')
def read(p):return json.loads(p.read_text())
def write(p,j):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(j,ensure_ascii=False,indent=2)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(a):return subprocess.run(a,capture_output=True,text=True,check=True).stdout
def manifest(p):return {str(x.relative_to(p)):sha(x) for x in sorted(p.rglob('*')) if x.is_file() and not x.is_symlink() and '__pycache__' not in x.parts and x.suffix!='.pyc'}
def freeze():
 s=read(C/'selection.json'); inv=dict(x.split(' ',1) for x in run(['docker','image','ls','--no-trunc','--format','{{.Repository}}:{{.Tag}} {{.ID}}']).splitlines()); locks={}; revisions=[]
 for x in s['selected']:
  task=R/x['task_path']; case=read(task/'preflight-case.json'); base=case['base_image']
  if base in locks:continue
  if base.startswith('ghcr.io/'):
   prov=read(task/'provenance.json');locks[base]={'original':base,'content_id':prov.get('base_image_id'),'public':True,'note':'Original per-task registry tag; image can be pulled again. Observed content ID retained.'};continue
  ident=inv[base]; short=ident.split(':')[-1][:16];name='agent-loop-batch50-lock:'+short
  run(['docker','tag',ident,name]);j=json.loads(run(['docker','inspect',name]))[0];assert j['Id']==ident
  locks[base]={'original':base,'locked':name,'content_id':ident,'created':j['Created'],'platform':'linux/'+j['Architecture'],'public':False}
 # Persist rebuild recipes before deleting temporary build directories.
 recipes={'sphinx':('deps-sphinx','git-runtime'),'pydantic':('deps-pydantic','pydantic-runtime-pin'),'riscv':('riscv-runtime',),'evo-pydantic-2.16.1':('evo-deps-pydantic-2.16.1',),'nl2-markdownify':('markdownify-deps',)}
 for family,stages in recipes.items():
  dest=R/'resources/batch50'/('runtime-'+family)
  if not dest.exists():continue
  texts=[(TMP/stage/'Dockerfile').read_text().strip().splitlines() for stage in stages]
  # Merge same-image overlay layers into a single reproducible recipe.
  merged=texts[0]+[line for stage in texts[1:] for line in stage if not line.startswith('FROM ')]
  (dest/'Dockerfile').write_text('\n'.join(merged)+'\n')
  (dest/'README.md').write_text('此目录记录本轮运行依赖与构建配方。requirements.lock.txt是实际环境的pip freeze；dpkg-lock.txt（如有）记录系统包。现存镜像的内容ID见image.json和configs/batch50/runtime-lock.json。重新联网构建可能因上游系统包漂移而不同，重建后须重新做oracle/nop控制；不把它当作逐位相同镜像。\n')
 for x in s['selected']:
  task=R/x['task_path'];case=read(task/'preflight-case.json');prov=read(task/'provenance.json');changes=[]
  p=task/'environment/Dockerfile';before=sha(p);txt=p.read_text();lock=locks[case['base_image']]
  if not lock['public']:
   txt=txt.replace('FROM '+case['base_image']+'\n','FROM '+lock['locked']+'\n');p.write_text(txt)
   changes.append('Local shared base name locked to the exact tested image content; no dependency changes.')
  cp=task/'environment/docker-compose.yaml'; comp=yaml.safe_load(cp.read_text());ctx=comp['services']['main'].get('build',{}).get('additional_contexts',{})
  for key,original in list(ctx.items()):
   q=Path(original)
   if q.is_absolute():
    relative=os.path.relpath(q,cp.parent);assert (cp.parent/relative).resolve()==q.resolve();ctx[key]=relative
    changes.append('Absolute shared-source build context replaced by equivalent project-relative path.')
  if changes:cp.write_text(yaml.safe_dump(comp,sort_keys=False))
  if case['kind']=='longcli':changes.append('Original public documentation/assets restored after nop preflight; actual image asset hashes independently verified; business code and tests unchanged.')
  record={'task_id':x['task_id'],'base':lock,'changes':changes,'pre_freeze_dockerfile_sha256':before,'frozen_dockerfile_sha256':sha(p),'test_and_instruction_semantics_changed':False,'model_calls':0}
  # Preserve preflight provenance instead of overwriting history with fresh hashes.
  write(R/'resources/batch50/task-revisions'/x['task_id']/'freeze.json',record);revisions.append(record)
 write(C/'runtime-lock.json',{'created_at':datetime.now(timezone.utc).isoformat(),'images':locks,'note':'Local names include exact content hash; aliases do not change tested base layers. Public tags retain observed IDs. Rebuild recipes are aids, not byte-identical guarantees.'})
 write(C/'freeze-revisions.json',revisions)
 print('FROZEN',len(s['selected']),'SHARED_BASES',sum(not x['public'] for x in locks.values()))
def archive_hashes(path):
 with tarfile.open(path) as t:return {m.name.removeprefix('./'):hashlib.sha256(t.extractfile(m).read()).hexdigest() for m in t if m.isfile()}
def validate():
 from harbor.models.task.config import TaskConfig
 s=read(C/'selection.json');assert len(s['selected'])==50
 assert collections.Counter(x['difficulty'] for x in s['selected'])=={'easy':10,'medium':25,'hard':15}
 assert len(set(x['benchmark'] for x in s['selected']))==5
 assert len(set(x['task_id'] for x in s['selected']))==50
 rows=[]
 for x in s['selected']:
  task=R/x['task_path'];p=read(task/'provenance.json');case=read(task/'preflight-case.json')
  cfg=TaskConfig.model_validate_toml((task/'task.toml').read_text());assert cfg.schema_version=='1.4'
  assert sha(task/'instruction.md')==p['original_prompt_sha256'],x['task_id']
  expected=p.get('trusted_test_file_sha256') or p.get('original_tests_sha256')
  if case['kind']=='official-pro':actual=manifest(task/'tests');assert all(actual.get(k)==v for k,v in expected.items())
  elif case['kind']=='longcli':assert manifest(task/'tests/original')==expected
  else:assert archive_hashes(task/'tests/original-tests.tar.gz')==expected
  comp=yaml.safe_load((task/'environment/docker-compose.yaml').read_text());service=comp['services']['main'];assert service['network_mode']=='none' and service['user']=='1000:1000'
  for path in service.get('build',{}).get('additional_contexts',{}).values():assert (task/'environment'/path).resolve().is_dir()
  for mode,c in x['controls'].items():
   a=read(R/c['summary']);assert a['native_harbor'] and a['model_calls']==0 and a['status']=='completed'
   assert a['reward_value']==(1.0 if mode=='oracle' else 0.0)
   assert all(a['lifecycle'].get(k) for k in ['offline','hidden_tests_and_solution_absent','separate_verifier_after_agent_stopped'])
  if case['kind']=='longcli':
   a=read(R/'resources/batch50/task-revisions'/x['task_id']/'original-assets.json');assert a['original_asset_sha256']==a['image_probe_sha256']
  rows.append({'task_id':x['task_id'],'task_inputs':manifest(task),'source_prompt_unchanged':True,'source_test_bytes_unchanged':True,'native_harbor_completed':True,'model_calls':0})
 write(C/'final-manifest.json',{'batch_id':s['batch_id'],'task_count':50,'tasks':rows})
 write(C/'final-validation.json',{'validated_at':datetime.now(timezone.utc).isoformat(),'status':'passed','task_count':50,'difficulty_counts':s['difficulty_actual'],'source_counts':s['source_counts'],'reference_positive_controls':22,'nop_controls':50,'all_original_prompts_and_tests_unchanged':True,'model_calls':0,'scope':'Harbor schema, retained native lifecycle evidence, original prompt/test SHA256, frozen inputs and local shared source resolution. This is not empirical difficulty calibration.'})
 print('VALIDATED50')
def family(x):
 if x['benchmark']=='SWE-bench Pro V2':return re.sub(r'-[0-9a-f]{40}.*$','',x['instance_id'].removeprefix('instance_')).replace('__','/')
 return x.get('repository_family') or x.get('repository') or x['instance_id']
def reason(x):
 m=x.get('metrics') or {}
 if 'authored_patch_lines' in m:return f"手写补丁差异{m['authored_patch_lines']}行／{m['authored_patch_file_count']}文件／{m['authored_patch_directory_count']}目录（不是最小解或SLOC）"
 if 'explicit_api_definitions' in m:return f"题面API定义出现{m['explicit_api_definitions']}次；声明测试{m.get('declared_test_cases','未提供')}；需求{m.get('prompt_characters',0)}字符"
 ann=read(C/'scope-annotations.json'); a=next((a for a in ann if a.get('instance_id')==x['instance_id']),None) if isinstance(ann,list) else ann.get(x['task_id'])
 if a:return a['reason']
 return f"实现占位点{m.get('implementation_placeholders','未记录')}，分布{m.get('files_with_placeholders','未记录')}个文件；机制标注见scope-annotations.json"
def export():
 O.mkdir(parents=True,exist_ok=True);s=read(C/'selection.json');ledger=read(C/'candidate-ledger.json');bg=read(C/'background-metrics.json');links=read(C/'source-links.json');out=[]
 for x in s['selected']:
  p=read(R/x['task_path']/'provenance.json');c=read(R/x['task_path']/'preflight-case.json');key=x['benchmark'].replace(' V1.1','').replace(' V2','');link=links[key];m=x['metrics'];b=bg.get(x['task_id'],{});prod=b.get('production') or {};test=b.get('tests') or {}
  item={**x,'repository_family':family(x),'source_links':link,'source_version':p.get('base_commit') or p.get('source_commit'),'background':b,'static_difficulty_reason':reason(x),'quality_tier':'A' if x['reference_available'] else 'B','quality_explanation':'官方参考解通过＋空解不通过' if x['reference_available'] else '环境／评分通过；来源无参考解，未证明可解','difficulty_empirical_status':'未做模型标定','historical_model_exposure':('存在旧版本／关联试跑；本轮未使用成绩分层' if x['task_id']=='evo-psf__requests_v2.27.0_v2.27.1' or 'test_puiseux' in x['task_id'] else '本轮未调用模型；不声明原始Bench无污染'),'original_prompt_sha256':p['original_prompt_sha256'],'adaptations':p.get('adaptations',[]),'frozen_manifest':'configs/batch50/final-manifest.json'}
  out.append(item)
 # Exactly67 distinct attempted candidates; not the full1014-row source frame.
 attempted=[{**x,'repository_family':family(x)} for x in ledger]
 attempted.append({'task_id':'nl2-schema','benchmark':'NL2RepoBench','instance_id':'schema','selection_status':'import_failed','eligible':False,'preflight_status':'import_failed','reasons':['来源测试路径元数据与镜像文件不一致：tests路径缺失；未改测试、未继续修复。'],'model_calls':0})
 assert len(attempted)==67 and sum(x.get('selection_status')=='selected' for x in attempted)==50
 summary={'attempted_unique':67,'harbor_prepared':66,'preflight_qualified':57,'selected':50,'qualified_reserve':7,'deferred_after_preflight':9,'import_failed':1,'model_calls':0,'difficulty':s['difficulty_actual'],'sources':s['source_counts'],'quality':{'A':22,'B':28},'source_frame_metadata_rows':1014,'sampling_note':'可运行性与接入成本优先；分层覆盖选样，不是来源总体的随机代表样本。'}
 write(O/'tasks50.json',{'summary':summary,'tasks':out});write(O/'screening-ledger.json',attempted)
 headers=['编号','题目ID','来源Bench','难度_静态估计','大类','中类','小类','预检档位','预检说明','任务形态','仓库家族','生产代码行数','生产文件数','测试代码行数','手写补丁差异行数','手写补丁文件数','声明测试数','静态难度依据','难度置信度','Harbor任务路径','来源版本','论文链接','代码链接','数据集链接','参考解控制结果','空解控制结果','B50模型标定','历史暴露说明','语言','原始题面SHA256']
 table=[]
 for x in out:
  m=x['metrics'];p=x['background'].get('production') or {};t=x['background'].get('tests') or {};labels=x['category_labels'];langs=p.get('languages') or {};langs=', '.join(langs) if isinstance(langs,(dict,list)) else str(langs)
  table.append([x['display_id'],x['task_id'],x['benchmark'],{'easy':'简单','medium':'中等','hard':'困难'}[x['difficulty']],*labels,x['quality_tier'],x['quality_explanation'],{'from_scratch':'空仓库生成','project_completion':'项目补全','repository_evolution':'仓库演进','feature_reconstruction':'功能重建','repository_feature':'已有仓库功能重建','repository_change':'已有仓库修改'}.get(x['task_form'],x['task_form']),x['repository_family'],p.get('code_lines'),p.get('source_files'),t.get('code_lines'),m.get('authored_patch_lines'),m.get('authored_patch_file_count'),m.get('declared_test_cases'),x['static_difficulty_reason'],x['difficulty_confidence'],x['task_path'],x['source_version'],x['source_links']['paper'],x['source_links']['code'],x['source_links']['dataset'],'1分' if x['reference_available'] else '来源无参考解', '0分','未测试',x['historical_model_exposure'],langs,x['original_prompt_sha256']])
 assert all(len(x)==len(headers) for x in table)
 with (O/'50题清单.csv').open('w',encoding='utf-8-sig',newline='') as f:csv.writer(f).writerows([headers,*table])
 def display_reason(x):
  ident=x['task_id']
  if x.get('eligible'):return '' if x.get('selection_status')=='selected' else '分层配额／覆盖选择，保留备选'
  if ident.startswith('evo-dask'):return '参考解未通过原评分：可选依赖、pytest或CPU配额兼容问题；详见报告，不能算模型失败'
  if ident.startswith('evo-pydantic'):return '新功能通过，但原回归测试标识与当前pytest/Python环境不匹配，暂缓'
  if 'pypa__hatch' in ident:return '生成版本文件／命令行安装环境不完整，参考实现未通过'
  if 'cats' in ident:return '原始起点完整性检查缺文件或哈希不符'
  if ident.endswith(('61810_fs','61810_mmap')):return '原始起点未通过必须保留的回归／完整性检查'
  if ident.endswith('61810_lock'):return '原评分600秒超时，没有真实完成分数'
  return '; '.join(x.get('reasons',[]))
 ledgerh=['题目ID','来源Bench','筛选状态','预检状态','难度_静态','参考解可用','未入选或暂缓原因']
 ledgert=[]
 for x in attempted:
  status=x.get('selection_status');eligible=x.get('eligible');status='selected' if status=='selected' else ('qualified_reserve' if eligible else ('import_failed' if status=='import_failed' else 'deferred'))
  ledgert.append([x['task_id'],x['benchmark'],{'selected':'正式50题','qualified_reserve':'合格备选','deferred':'预检暂缓','import_failed':'导入失败'}[status],{'runnable_candidate':'基础预检通过','excluded_or_pending_correction':'预检未通过，暂缓','import_failed':'导入失败'}.get(x.get('preflight_status'),x.get('preflight_status')),{'easy':'简单','medium':'中等','hard':'困难'}.get(x.get('difficulty')),('有' if x.get('reference_available') else '无' if x.get('reference_available') is not None else None),display_reason(x)])
 with (O/'筛选台账.csv').open('w',encoding='utf-8-sig',newline='') as f:csv.writer(f).writerows([ledgerh,*ledgert])
 taxonomy=read(C/'taxonomy.json');nodes=[]
 def descend(items,parent='',level=1):
  for n in items:nodes.append([n['id'],parent,level,n['label']]);descend(n.get('children',[]),n['id'],level+1)
 descend(taxonomy['nodes']);write(O/'workbook-input.json',{'summary':summary,'headers':headers,'rows':table,'ledger_headers':ledgerh,'ledger_rows':ledgert,'taxonomy_headers':['标签ID','父标签ID','层级','中文标签'],'taxonomy_rows':nodes})
 print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':
 for mode in sys.argv[1:]:{'freeze':freeze,'validate':validate,'export':export}[mode]()
