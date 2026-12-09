"""Batch50 native Harbor preflight. No model providers or inference agents."""
import argparse,asyncio,csv,gzip,hashlib,io,json,os,re,shutil,subprocess,sys,tarfile,time
from datetime import datetime,timezone
from pathlib import Path
import yaml
ROOT=Path(__file__).resolve().parents[1];REF=ROOT.parent/'reference_bench';CFG=ROOT/'configs/batch50';OUT=ROOT/'runs/batch50-preflight';TMP=Path('/private/tmp/agent-loop-50-work');TASKS=ROOT/'tasks/batch50'
os.environ.update(HARBOR_TELEMETRY='0', OTEL_SDK_DISABLED='true', PYTHONDONTWRITEBYTECODE='1')
BASE='reference-bench-audit-python:20261126';PY='/opt/pytest-proj/.venv/bin/python'
SKIP={'.git','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','.venv','node_modules','.DS_Store'}
def now():return datetime.now(timezone.utc).isoformat()
def write(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(args,timeout=180,check=True,**kw):return subprocess.run(list(map(str,args)),capture_output=True,timeout=timeout,check=check,**kw)
def docker(*args,**kw):return run(['docker',*args],**kw)
def kept(p):return not any(z in SKIP for z in p.parts) and p.suffix not in {'.pyc','.pyo'}
def archive(root,target,paths=None):
 with tarfile.open(target,'w:gz') as t:
  for p in sorted(paths if paths is not None else root.rglob('*')):
   if p.is_file() and not p.is_symlink() and kept(p.relative_to(root)):
    m=tarfile.TarInfo(str(p.relative_to(root)));b=p.read_bytes();m.size=len(b);m.mode=0o755 if os.access(p,os.X_OK) else 0o644;m.mtime=1704067200;t.addfile(m,io.BytesIO(b))
def files(root):return {str(p.relative_to(root)):sha(p) for p in sorted(root.rglob('*')) if p.is_file() and kept(p.relative_to(root))}
def image_ids():return {x.split(' ',1)[0]:x.split(' ',1)[1] for x in docker('image','ls','--no-trunc','--format','{{.Repository}}:{{.Tag}} {{.ID}}').stdout.decode().splitlines()}
def guard():
 free=shutil.disk_usage(ROOT).free
 if free<100*1024**3:raise RuntimeError('Disk guard: less than 100GiB free')
def make_common(task,ident,workspace,base,python=PY,platform='linux/arm64',kind='pytest',reference=True,timeout=600):
 for n in ['environment','solution','tests']:(task/n).mkdir(parents=True,exist_ok=True)
 (task/'task.toml').write_text('schema_version = "1.4"\nsource = '+json.dumps(ident)+'\nartifacts = [{source = '+json.dumps(workspace)+', exclude = [".git", "__pycache__", "*.pyc", ".pytest_cache", "test_output"]}]\n\n[metadata]\nbatch = "batch50-static-v1"\n\n[agent]\ntimeout_sec = 3600\nuser = "1000:1000"\n\n[verifier]\ntimeout_sec = '+str(timeout+180)+'\nenvironment_mode = "separate"\nuser = "root"\n\n[environment]\nbuild_timeout_sec = 900\ncpus = 2\nmemory_mb = 4096\nworkdir = '+json.dumps(workspace)+'\n')
 service={'platform':platform,'command':['sleep','infinity'],'network_mode':'none','user':'1000:1000','cap_drop':['ALL'],'cap_add':['CHOWN','FOWNER','DAC_OVERRIDE'],'security_opt':['no-new-privileges:true'],'pids_limit':512,'image':'hb__b50-'+hashlib.sha256(ident.encode()).hexdigest()[:16]+':local','build':{'network':'none','pull':False}}
 (task/'environment/docker-compose.yaml').write_text(yaml.safe_dump({'services':{'main':service}},sort_keys=False))
 return {'id':ident,'path':str(task.relative_to(ROOT)),'workspace':workspace,'python':python,'kind':kind,'reference_available':reference,'base_image':base,'created_at':now(),'model_calls':0}
def finish_task(task,case,provenance):
 provenance.update(task_file_sha256=files(task),model_calls=0)
 write(task/'provenance.json',provenance);write(task/'preflight-case.json',case)
 return case

def long_system_deps():
 tag='agent-loop-batch50-riscv-deps:20261126'
 if tag in image_ids():return tag
 ctx=TMP/'riscv-runtime';ctx.mkdir(exist_ok=True)
 (ctx/'Dockerfile').write_text('FROM '+BASE+'\nUSER root\nRUN apt-get update && apt-get install -y --no-install-recommends make gcc libc6-dev gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf qemu-system-misc gdb-multiarch git && rm -rf /var/lib/apt/lists/*\n')
 result=docker('build','--pull=false','-t',tag,str(ctx),timeout=600);(ctx/'build.log').write_bytes(result.stdout+result.stderr);dest=ROOT/'resources/batch50/runtime-riscv';dest.mkdir(parents=True,exist_ok=True);(dest/'dpkg-lock.txt').write_bytes(docker('run','--rm','--network','none',tag,'dpkg-query','-W').stdout);write(dest/'image.json',{'image':tag,'image_id':image_ids()[tag]});return tag

def prepare_long(name):
 ident='longcli-'+name;task=TASKS/ident
 if (task/'preflight-case.json').exists():return read(task/'preflight-case.json')
 source=REF/'longcli-bench/tasks_long_cli'/name;df=(source/'Dockerfile').read_text();dirs=re.findall(r'^COPY\s+(\S+)\s+',df,re.M);project=next(p for p in dirs if (source/p).is_dir())
 grade_kind='make' if name.startswith('61810_') else 'ok'
 base=long_system_deps() if grade_kind=='make' else BASE
 case=make_common(task,ident,'/app',base,kind='longcli',reference=False,timeout=600)
 shutil.copyfile(source/'INSTRUCTION.md',task/'instruction.md');archive(source/project,task/'environment/starter.tar.gz');shutil.copytree(source/'tests',task/'tests/original',dirs_exist_ok=True)
 shutil.copyfile(source/'run-tests.sh',task/'tests/original-run-tests.sh')
 (task/'environment/Dockerfile').write_text('FROM '+base+'\nUSER root\nRUN rm -rf /app /tests /solution /root/.cache && mkdir -p /app/'+project+' /tmp/home\nCOPY starter.tar.gz /tmp/starter.tar.gz\nRUN tar xzf /tmp/starter.tar.gz -C /app/'+project+' && rm /tmp/starter.tar.gz && chown -R 1000:1000 /app /tmp/home\nENV PATH="/opt/pytest-proj/.venv/bin:/usr/local/bin:/usr/bin:/bin" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"\nWORKDIR /app\nUSER 1000:1000\n')
 (task/'solution/solve.sh').write_text('#!/bin/bash\necho "No reference implementation supplied by this source" >&2\nexit 1\n')
 spec={'kind':'longcli','project':project,'grade_kind':grade_kind,'workspace':'/app','python':PY,'timeout_sec':600,'trusted_test_sha256':files(task/'tests/original')};write(task/'tests/batch-spec.json',spec)
 shutil.copyfile(ROOT/'src/batch50_verifier.py',task/'tests/check.py');(task/'tests/test.sh').write_text('#!/bin/bash\nset -euo pipefail\nexec '+PY+' /tests/check.py\n')
 return finish_task(task,case,{'benchmark':'LongCLI-Bench','instance_id':name,'reference_kind':'unavailable_empty_official_solution','original_prompt_sha256':sha(source/'INSTRUCTION.md'),'original_tests_sha256':files(source/'tests'),'adaptations':['Native Harbor separate verifier, offline UID1000 agent.','Original OK scoring and original F2P parser plus P2P tests preserved; shell plumbing adapted to offline runtime.','No generated answer. Reference not validated.'],'source_directory':str(source),'source_commit':run(['git','-C',REF/'longcli-bench','rev-parse','HEAD']).stdout.decode().strip()})

def get_source(repo,commit):
 dest=ROOT/'resources/batch50'/((repo+'-'+commit[:12]).replace('/','__'));dest.mkdir(parents=True,exist_ok=True);blob=dest/'source.tar.gz'
 if not blob.exists():
  old=ROOT/'resources/harbor/sympy-c109751/source.tar.gz'
  if repo=='sympy/sympy' and commit.startswith('c109751') and old.exists():return get_shared_sympy()
  run(['curl','-L','--fail','--retry','1','--max-time','180','-o',str(blob)+'.partial','https://codeload.github.com/'+repo+'/tar.gz/'+commit],timeout=210);Path(str(blob)+'.partial').rename(blob)
 expanded=TMP/'sources'/dest.name
 if not expanded.exists():
  expanded.mkdir(parents=True)
  with tarfile.open(blob) as t:
   for m in t.getmembers():
    parts=Path(m.name).parts
    if len(parts)<=1:continue
    m.name=str(Path(*parts[1:]));t.extract(m,expanded,filter='data')
 write(dest/'origin.json',{'repo':repo,'commit':commit,'sha256':sha(blob),'url':'https://codeload.github.com/'+repo+'/tar.gz/'+commit})
 return expanded,dest

def get_shared_sympy():
 dest=ROOT/'resources/harbor/sympy-c109751';blob=dest/'source.tar.gz';expanded=TMP/'sources/sympy-shared'
 if not expanded.exists():
  expanded.mkdir(parents=True)
  with tarfile.open(blob) as t:
   for m in t.getmembers():
    parts=Path(m.name).parts
    if len(parts)<=1:continue
    m.name=str(Path(*parts[1:]));t.extract(m,expanded,filter='data')
 return expanded,dest

def feature_deps(repo,source):
 family=repo.split('/')[-1];tag='agent-loop-batch50-'+family+'-deps:20261126'
 if tag in image_ids():return tag
 if family=='sympy':return 'agent-loop-harbor-sympy-deps:20261126-batch8'
 packages=['pytest==8.4.1','pytest-xdist','pytest-timeout','hypothesis','packaging','setuptools','wheel']
 if family=='sphinx':packages+=['sphinxcontrib-applehelp','sphinxcontrib-devhelp','sphinxcontrib-htmlhelp','sphinxcontrib-jsmath','sphinxcontrib-qthelp','sphinxcontrib-serializinghtml','docutils>=0.20,<0.22','Jinja2','Pygments','requests','babel','alabaster','imagesize','snowballstemmer','roman-numerals-py','typing_extensions','defusedxml','Cython']
 elif family=='pydantic':
  text=(source/'pyproject.toml').read_text();core=re.search(r"pydantic-core==([\w.]+)",text);assert core
  packages+=['pydantic-core=='+core.group(1),'annotated-types','typing-extensions','typing-inspection','email-validator','tzdata','dirty-equals','eval-type-backport','pytest-mock','pytest-pretty','pytest-examples','faker','pytest-benchmark','pytest-codspeed','pytest-run-parallel','jsonschema','pytz']
 elif family=='hatch':packages+=['hatchling','click','httpx','hyperlink','keyring','pexpect','platformdirs','pyproject-hooks','rich','shellingham','tomli-w','tomlkit','userpath','uv','virtualenv','zstandard','pytest-mock','pytest-cov']
 elif family=='seaborn':packages+=['numpy','pandas','scipy','matplotlib','pillow']
 else:raise ValueError('No dependency family '+family)
 ctx=TMP/('deps-'+family);ctx.mkdir(exist_ok=True);(ctx/'requirements.txt').write_text('\n'.join(packages)+'\n');(ctx/'Dockerfile').write_text('FROM python:3.12-slim\nRUN python -m pip install --no-cache-dir --retries 1 --timeout 30 '+ ' '.join(__import__('shlex').quote(z) for z in packages)+'\n')
 result=docker('build','--pull=false','-t',tag,str(ctx),timeout=600);(ctx/'build.log').write_bytes(result.stdout+result.stderr)
 lock=docker('run','--rm','--network','none',tag,'python','-m','pip','freeze').stdout.decode();dest=ROOT/'resources/batch50'/('runtime-'+family);dest.mkdir(parents=True,exist_ok=True);(dest/'requirements.lock.txt').write_text(lock);write(dest/'image.json',{'image':tag,'image_id':image_ids()[tag],'requested':packages,'model_calls':0})
 return tag

def evo_deps(row,source):
 family=row['repo'].split('/')[-1]
 if family=='requests':return 'reference-bench-audit-evo-requests:20261126','/opt/miniconda3/envs/testbed/bin/python'
 core=None
 if family=='pydantic':
  match=re.search(r'pydantic-core==([\w.]+)',(source/'pyproject.toml').read_text());assert match;core=match.group(1)
 tag='agent-loop-batch50-evo-'+family+(':'+core if core else ':20261126')
 if tag in image_ids():return tag,PY if family=='dask' else '/usr/local/bin/python'
 packages=['pytest==8.4.1','pytest-xdist','pytest-timeout','hypothesis','setuptools','wheel','packaging']
 if family=='pydantic':packages+=['pydantic-core=='+core,'annotated-types','typing-extensions','email-validator','dirty-equals','pytest-mock','faker','pytest-benchmark','jsonschema','tzdata','eval-type-backport']
 elif family=='dask':packages+=['numpy==1.24.4','pandas==1.5.3','scipy==1.10.1','toolz','fsspec','cloudpickle','partd','importlib_metadata','pytz','pyyaml','psutil','click','pytest-mock','jinja2','bokeh<3','pyarrow<15','s3fs','distributed==2023.7.0']
 else:raise ValueError('Unsupported EVO runtime '+family)
 base=BASE if family=='dask' else 'python:3.12-slim';python=PY if family=='dask' else '/usr/local/bin/python'
 ctx=TMP/('evo-deps-'+family+('-'+core if core else ''));ctx.mkdir(exist_ok=True);(ctx/'Dockerfile').write_text('FROM '+base+'\nUSER root\nRUN '+python+' -m pip install --no-cache-dir --retries 1 --timeout 30 '+ ' '.join(__import__('shlex').quote(z) for z in packages)+'\n')
 result=docker('build','--pull=false','-t',tag,str(ctx),timeout=600);(ctx/'build.log').write_bytes(result.stdout+result.stderr)
 dest=ROOT/'resources/batch50'/('runtime-evo-'+family+('-'+core if core else ''));dest.mkdir(parents=True,exist_ok=True);(dest/'requirements.lock.txt').write_bytes(docker('run','--rm','--network','none','--entrypoint',python,tag,'-m','pip','freeze').stdout);write(dest/'image.json',{'image':tag,'image_id':image_ids()[tag],'requested':packages})
 return tag,python

def prepare_evo(name):
 row=next(x for x in json.load(gzip.open(CFG/'source-rows.json.gz','rt'))['evo'] if x['instance_id']==name);ident='evo-'+name;task=TASKS/ident
 if (task/'preflight-case.json').exists():return read(task/'preflight-case.json')
 source,context=get_source(row['repo'],row['base_commit']);base,python=evo_deps(row,source);info=json.loads(docker('image','inspect',base).stdout)[0];case=make_common(task,ident,'/testbed',base,python=python,platform='linux/'+info['Architecture'],reference=True,timeout=900)
 (task/'instruction.md').write_text(row['problem_statement']);work=TMP/('evo-'+name);work.mkdir(exist_ok=True);patched=work/'patched';shutil.copytree(source,patched,dirs_exist_ok=True)
 if row['test_patch'].strip():
  (work/'tests.patch').write_text(row['test_patch']);run(['git','apply',work/'tests.patch'],cwd=patched)
 tests=sorted(set(i.split('::')[0] for i in row['FAIL_TO_PASS']+row['PASS_TO_PASS']));trusted=[]
 for rel in tests:
  parts=Path(rel).parts
  # Preserve fixtures and conftests across the whole relevant test subtree.
  idx=next((i for i,v in enumerate(parts) if v in {'tests','test'}),None)
  trusted.append(str(Path(*parts[:idx+1])) if idx is not None else rel)
 trusted=sorted(set(trusted));trusted+=['conftest.py'] if (patched/'conftest.py').exists() else []
 paths=[]
 for rel in trusted:
  p=patched/rel;paths.extend(p.rglob('*') if p.is_dir() else [p])
 archive(patched,task/'tests/original-tests.tar.gz',paths);hashes={str(p.relative_to(patched)):sha(p) for p in paths if p.is_file() and kept(p.relative_to(patched))}
 (work/'gold.patch').write_text(row['patch']);run(['git','apply',work/'gold.patch'],cwd=patched)
 changed=sorted({l[6:] for l in row['patch'].splitlines() if l.startswith(('+++ b/','--- a/'))});archive(patched,task/'solution/reference.tar.gz',[patched/r for r in changed if (patched/r).is_file()]);deleted=[r for r in changed if not (patched/r).exists()];write(task/'solution/deleted.json',deleted)
 (task/'solution/solve.sh').write_text('#!/bin/bash\nset -euo pipefail\ntar xzf /solution/reference.tar.gz -C /testbed\n'+''.join('rm -f /testbed/'+__import__('shlex').quote(r)+'\n' for r in deleted))
 spec={'workspace':'/testbed','python':python,'pythonpath':'/testbed/src:/testbed','install':False,'trusted_roots':trusted,'test_files':sorted(set(row['FAIL_TO_PASS']+row['PASS_TO_PASS'])),'timeout_sec':900,'archive_sha256':sha(task/'tests/original-tests.tar.gz'),'trusted_file_sha256':hashes}
 write(task/'tests/verifier-spec.json',spec);shutil.copyfile(ROOT/'src/harbor_pytest_verifier_v3.py',task/'tests/check.py');(task/'tests/test.sh').write_text('#!/bin/bash\nset -euo pipefail\nexec '+python+' /tests/check.py\n')
 sanitizer="""import tarfile,shutil,os
from pathlib import Path
root=Path('/testbed')
if root.exists():shutil.rmtree(root)
root.mkdir()
with tarfile.open('/tmp/source.tar.gz') as t:
 for m in t.getmembers():
  parts=Path(m.name).parts
  if len(parts)>1:
   m.name=str(Path(*parts[1:]));t.extract(m,root,filter='data')
for p in [root,*root.rglob('*')]:
 if not p.is_symlink():os.chown(p,1000,1000)
for rel in ['/tests','/solution','/root/.cache']:
 p=Path(rel)
 if p.exists():shutil.rmtree(p)
for rel in ['/tmp/source.tar.gz','/tmp/sanitize.py']:Path(rel).unlink(missing_ok=True)
"""
 (task/'environment/sanitize.py').write_text(sanitizer);(task/'environment/Dockerfile').write_text('FROM '+base+'\nUSER root\nCOPY --from=task_source /source.tar.gz /tmp/source.tar.gz\nCOPY sanitize.py /tmp/sanitize.py\nRUN '+python+' /tmp/sanitize.py && mkdir -p /tmp/home && chown 1000:1000 /tmp/home\nENV PYTHONPATH="/testbed/src:/testbed" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"\nWORKDIR /testbed\nUSER 1000:1000\n')
 compose=yaml.safe_load((task/'environment/docker-compose.yaml').read_text());compose['services']['main']['build']['additional_contexts']={'task_source':str(context)};(task/'environment/docker-compose.yaml').write_text(yaml.safe_dump(compose,sort_keys=False));shutil.rmtree(work)
 return finish_task(task,case,{'benchmark':'SWE-EVO','instance_id':name,'repository':row['repo'],'base_commit':row['base_commit'],'original_prompt_sha256':hashlib.sha256(row['problem_statement'].encode()).hexdigest(),'reference_patch_sha256':hashlib.sha256(row['patch'].encode()).hexdigest(),'test_patch_sha256':hashlib.sha256(row['test_patch'].encode()).hexdigest(),'required_test_ids':row['FAIL_TO_PASS']+row['PASS_TO_PASS'],'original_tests_sha256':hashes,'reference_kind':'official_patch','source_context':str(context),'source_archive_sha256':sha(context/'source.tar.gz'),'adaptations':['Native Harbor CPU runtime reconstructed from fixed base commit.','Original test patch applied only in verifier; official F2P/P2P selection used.','No reference code in agent workspace; independent verifier.']})

def prepare_feature(name):
 rows=json.load(gzip.open(CFG/'source-rows.json.gz','rt'))['feature'];row=next(x for x in rows if x['instance_id']==name)
 assert name.endswith('lv1'),'Lv2 source-empty synthesis deferred'
 ident='feature-'+name;task=TASKS/ident
 if (task/'preflight-case.json').exists():return read(task/'preflight-case.json')
 source,context=get_source(row['repo'],row['base_commit']);base=feature_deps(row['repo'],source);info=json.loads(docker('image','inspect',base).stdout)[0];python=PY if row['repo']=='sympy/sympy' else '/usr/local/bin/python'
 case=make_common(task,ident,'/testbed',base,python=python,platform='linux/'+info['Architecture'],kind='pytest',reference=True,timeout=600)
 (task/'instruction.md').write_text(row['problem_statement']);work=TMP/('feature-'+name);work.mkdir(exist_ok=True);starter=work/'starter';shutil.copytree(source,starter,dirs_exist_ok=True);mask=work/'mask.patch';mask.write_text(row['patch']);run(['git','apply',mask],cwd=starter)
 changed=[l[6:] for l in row['patch'].splitlines() if l.startswith('+++ b/')]
 for rel in row['FAIL_TO_PASS']:(starter/rel).unlink(missing_ok=True)
 archive(source,task/'solution/reference.tar.gz',[source/rel for rel in changed if (source/rel).is_file()]);(task/'solution/solve.sh').write_text('#!/bin/bash\nset -euo pipefail\ntar xzf /solution/reference.tar.gz -C /testbed\n')
 overlay=work/'overlay';overlay.mkdir(exist_ok=True)
 for rel in changed:
  if (starter/rel).is_file():target=overlay/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(starter/rel,target)
 archive(overlay,task/'environment/masked-overlay.tar.gz')
 trusted=['tests'] if (source/'tests').is_dir() else sorted(set(row['FAIL_TO_PASS']+row['PASS_TO_PASS']))
 trusted+=['conftest.py'] if (source/'conftest.py').is_file() else []
 if row['repo']=='sympy/sympy':trusted=sorted(set(row['FAIL_TO_PASS']+row['PASS_TO_PASS']+['conftest.py','sympy/conftest.py']))
 testpaths=[]
 for rel in trusted:
  p=source/rel;testpaths.extend(p.rglob('*') if p.is_dir() else [p])
 archive(source,task/'tests/original-tests.tar.gz',testpaths);hashes={str(p.relative_to(source)):sha(p) for p in testpaths if p.is_file() and kept(p.relative_to(source))}
 spec={'workspace':'/testbed','python':python,'pythonpath':'/testbed/src:/testbed','install':False,'trusted_roots':trusted,'test_files':row['FAIL_TO_PASS']+row['PASS_TO_PASS'],'timeout_sec':600,'archive_sha256':sha(task/'tests/original-tests.tar.gz'),'trusted_file_sha256':hashes}
 write(task/'tests/verifier-spec.json',spec);shutil.copyfile(ROOT/'src/harbor_pytest_verifier_v3.py',task/'tests/check.py');(task/'tests/test.sh').write_text('#!/bin/bash\nset -euo pipefail\nexec '+python+' /tests/check.py\n')
 sanitizer="""import json,shutil,tarfile,os
from pathlib import Path
root=Path('/testbed')
if root.exists():shutil.rmtree(root)
root.mkdir()
with tarfile.open('/tmp/source.tar.gz') as t:
 for m in t.getmembers():
  parts=Path(m.name).parts
  if len(parts)>1:
   m.name=str(Path(*parts[1:]));t.extract(m,root,filter='data')
with tarfile.open('/tmp/overlay.tar.gz') as t:t.extractall(root,filter='data')
for rel in json.loads(Path('/tmp/delete.json').read_text()):(root/rel).unlink(missing_ok=True)
for p in sorted(root.rglob('*'),key=lambda p:len(p.parts),reverse=True):
 if any(x in {'.git','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','.venv','node_modules'} for x in p.relative_to(root).parts):
  shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink(missing_ok=True)
for p in [root,*root.rglob('*')]:
 if not p.is_symlink():os.chown(p,1000,1000)
for rel in ['/tests','/solution','/root/.cache']:
 p=Path(rel)
 if p.exists():shutil.rmtree(p)
for rel in ['/tmp/source.tar.gz','/tmp/overlay.tar.gz','/tmp/delete.json','/tmp/sanitize.py']:Path(rel).unlink(missing_ok=True)
"""
 (task/'environment/sanitize.py').write_text(sanitizer);write(task/'environment/delete.json',row['FAIL_TO_PASS'])
 (task/'environment/Dockerfile').write_text('FROM '+base+'\nUSER root\nCOPY --from=task_source /source.tar.gz /tmp/source.tar.gz\nCOPY masked-overlay.tar.gz /tmp/overlay.tar.gz\nCOPY delete.json /tmp/delete.json\nCOPY sanitize.py /tmp/sanitize.py\nRUN '+python+' /tmp/sanitize.py && mkdir -p /tmp/home && chown 1000:1000 /tmp/home\nENV PYTHONPATH="/testbed/src:/testbed" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"\nWORKDIR /testbed\nUSER 1000:1000\n')
 compose=yaml.safe_load((task/'environment/docker-compose.yaml').read_text());compose['services']['main']['build']['additional_contexts']={'task_source':str(context)};(task/'environment/docker-compose.yaml').write_text(yaml.safe_dump(compose,sort_keys=False))
 shutil.rmtree(work)
 return finish_task(task,case,{'benchmark':'FeatureBench V1.1','instance_id':name,'repository':row['repo'],'base_commit':row['base_commit'],'original_prompt_sha256':hashlib.sha256(row['problem_statement'].encode()).hexdigest(),'mask_sha256':hashlib.sha256(row['patch'].encode()).hexdigest(),'original_tests_sha256':hashes,'reference_kind':'original_complete_base_before_mask','source_context':str(context),'source_archive_sha256':sha(context/'source.tar.gz'),'adaptations':['Native CPU environment reconstructed; dependency lock recorded.','Original Lv1 mask applied; F2P files removed at start and restored only by independent verifier.','Original prompt, test bytes and pass requirements retained; no task repair.']})

def prepare_nl2(name):
 ident='nl2-'+name;task=TASKS/ident
 if (task/'preflight-case.json').exists():return read(task/'preflight-case.json')
 source=REF/'NL2RepoBench/test_files'/name;base='ghcr.io/multimodal-art-projection/nl2repobench/'+name.lower()+':1.0'
 commands=read(source/'test_commands.json');paths=read(source/'test_files.json')
 if not any('pytest' in c or 'unittest' in c for c in commands):raise ValueError('Unsupported original test command '+repr(commands))
 if base not in image_ids():docker('pull','--platform','linux/amd64',base,timeout=600)
 info=json.loads(docker('image','inspect',base).stdout)[0];case=make_common(task,ident,'/workspace',base,python='/usr/local/bin/python',platform='linux/amd64',reference=False,timeout=600)
 shutil.copyfile(source/'start.md',task/'instruction.md');temp=TMP/('extract-'+name);temp.mkdir(parents=True,exist_ok=True);cid=None
 try:
  cid=docker('create','--platform','linux/amd64',base,'true').stdout.decode().strip()
  trusted=[]
  for rel in paths:
   rel=str(Path(rel));assert not Path(rel).is_absolute() and '..' not in Path(rel).parts
   dst=temp/rel;dst.parent.mkdir(parents=True,exist_ok=True);docker('cp',cid+':/workspace/'+rel,str(dst));trusted.append(rel)
  extra=docker('cp',cid+':/workspace/conftest.py',str(temp/'conftest.py'),check=False)
  if extra.returncode==0 and 'conftest.py' not in trusted:trusted.append('conftest.py')
  archive(temp,task/'tests/original-tests.tar.gz');hashes=files(temp)
 finally:
  if cid:docker('rm','-f',cid,check=False)
  shutil.rmtree(temp,ignore_errors=True)
 spec={'workspace':'/workspace','python':'/usr/local/bin/python','pythonpath':'/workspace','install':True,'trusted_roots':trusted,'test_files':paths,'timeout_sec':600,'archive_sha256':sha(task/'tests/original-tests.tar.gz'),'trusted_file_sha256':hashes}
 write(task/'tests/verifier-spec.json',spec);shutil.copyfile(ROOT/'src/harbor_pytest_verifier_v3.py',task/'tests/check.py');(task/'tests/test.sh').write_text('#!/bin/bash\nset -euo pipefail\nexec /usr/local/bin/python /tests/check.py\n');(task/'solution/solve.sh').write_text('#!/bin/bash\necho "No reference supplied" >&2\nexit 1\n')
 (task/'environment/Dockerfile').write_text('FROM '+base+'\nUSER root\nRUN rm -rf /workspace /tests /solution /root/.cache && mkdir -p /workspace /tmp/home && chown 1000:1000 /workspace /tmp/home\nENV PYTHONPATH="/workspace" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"\nWORKDIR /workspace\nUSER 1000:1000\n')
 return finish_task(task,case,{'benchmark':'NL2RepoBench','instance_id':name,'original_prompt_sha256':sha(source/'start.md'),'original_test_commands':commands,'original_test_paths':paths,'trusted_test_file_sha256':hashes,'base_image_id':info['Id'],'base_image_digests':info.get('RepoDigests'),'reference_kind':'unavailable','adaptations':['Original official dependency image; original test bytes archived separately.','Empty repository start; no reference implementation generated.','Native Harbor offline UID1000 agent and separate verifier.','Editable installation uses submitted project metadata, with no dependency download.'],'source_directory':str(source),'source_commit':run(['git','-C',REF/'NL2RepoBench','rev-parse','HEAD']).stdout.decode().strip()})

def prepare_pro(name):
 ident='pro-'+name.removeprefix('instance_');task=TASKS/ident
 if (task/'preflight-case.json').exists():return read(task/'preflight-case.json')
 source=REF/'SWE-bench_Pro-os/v2/tasks'/name
 import tomllib
 original=tomllib.loads((source/'task.toml').read_text());base=original['environment']['docker_image']
 if base not in image_ids():docker('pull','--platform','linux/amd64',base,timeout=900)
 info=json.loads(docker('image','inspect',base).stdout)[0]
 workspace='/app';python='/usr/local/bin/python3'
 probe=docker('run','--rm','--network','none','--platform','linux/amd64','--entrypoint','sh',base,'-c','command -v python3; test -d /app && echo /app || echo /testbed',timeout=90).stdout.decode().splitlines()
 python=probe[0];workspace=probe[-1]
 case=make_common(task,ident,workspace,base,python=python,platform='linux/amd64',kind='official-pro',reference=True,timeout=1200)
 shutil.copyfile(source/'instruction.md',task/'instruction.md');shutil.copytree(source/'tests',task/'tests',dirs_exist_ok=True);shutil.copytree(source/'solution',task/'solution',dirs_exist_ok=True)
 (task/'environment/Dockerfile').write_text('FROM '+base+'\nUSER root\nRUN rm -rf /tests /solution /root/.cache && mkdir -p /tmp/home && chown -R 1000:1000 '+workspace+' /tmp/home\nENV HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"\nWORKDIR '+workspace+'\nUSER 1000:1000\n')
 return finish_task(task,case,{'benchmark':'SWE-bench Pro V2','instance_id':name,'original_prompt_sha256':sha(source/'instruction.md'),'original_tests_sha256':files(source/'tests'),'original_solution_sha256':files(source/'solution'),'original_task_config':original,'base_image_id':info['Id'],'reference_kind':'official_gold_patch','adaptations':['Native Harbor local Docker, offline UID1000 agent and separate root verifier.','Original test.sh, parser, config, run_script and test patch preserved byte-for-byte.','Local preflight verifier cap1200s; original timeout preserved in provenance.'],'source_directory':str(source),'source_commit':run(['git','-C',REF/'SWE-bench_Pro-os','rev-parse','HEAD']).stdout.decode().strip()})

async def _control(case,mode):
 from harbor.job import Job
 from harbor.models.job.config import JobConfig
 from harbor.trial.hooks import TrialEvent
 assert mode in ('oracle','nop') and (mode!='oracle' or case['reference_available'])
 task=ROOT/case['path'];out=(OUT/case['id'] if case.get('preflight_attempt',1)==1 else OUT/case['id']/('attempt-'+str(case['preflight_attempt'])))/mode
 if (out/'summary.json').exists():return read(out/'summary.json')
 if out.exists():raise RuntimeError('Incomplete output exists; inspect before retry: '+str(out))
 out.mkdir(parents=True);write(out/'task-input-manifest.json',files(task));before=image_ids();audit={'model_calls':0,'mode':mode,'events':[]};container=None;image_guard=None;started=time.monotonic();workspace=case['workspace'];py=case['python']
 async def hook(ev):
  nonlocal container,image_guard
  audit['events'].append(ev.event.value)
  project=re.sub('[^a-z0-9_-]','-',(ev.trial_name+'__env').lower())
  if ev.event==TrialEvent.AGENT_START:
   ids=docker('ps','-q','--filter','label=com.docker.compose.project='+project,'--filter','label=com.docker.compose.service=main').stdout.decode().split();assert len(ids)==1,ids;container=ids[0];i=json.loads(docker('inspect',container).stdout)[0];assert i['HostConfig']['NetworkMode']=='none';assert i['Config']['User']=='1000:1000'
   if case.get('shell_only'):
    assert docker('exec',container,'sh','-c','test ! -e /tests && test ! -e /solution',check=False).returncode==0
   else:
    probe=docker('exec',container,py,'-c','import json;from pathlib import Path;print(json.dumps({p:Path(p).exists() for p in ["/tests","/solution"]}))').stdout;assert not any(json.loads(probe).values())
   if case.get('target_modules'):
    code='import importlib.util,json;print(json.dumps({m:importlib.util.find_spec(m) is None for m in '+repr(case['target_modules'])+'}))'
    absent=json.loads(docker('exec',container,py,'-c',code).stdout);assert all(absent.values()),absent;audit['target_implementation_absent']=absent
   image_guard=docker('create','--label','agent-loop.batch50.guard=true','--entrypoint','true',i['Image']).stdout.decode().strip()
   audit['image_guard_container']=image_guard
   if case.get('global_target_modules'):
    code='import json,site;from pathlib import Path;mods='+repr(case['global_target_modules'])+';print(json.dumps({m:all(not (Path(r)/m).exists() and not (Path(r)/(m+".py")).exists() for r in site.getsitepackages()) for m in mods}))'
    absent=json.loads(docker('exec',container,py,'-c',code).stdout);assert all(absent.values()),absent;audit['global_target_packages_absent']=absent
   audit.update(agent_container=container,agent_hostname=i['Config']['Hostname'],offline=True,agent_user='1000:1000',hidden_tests_and_solution_absent=True,image_id=i['Image'])
  elif ev.event==TrialEvent.AGENT_END:
   # Oracle and nop contain no detached/background commands. Freeze their filesystem manifest.
   code='import json,hashlib;from pathlib import Path;r=Path('+repr(workspace)+');skip='+repr(SKIP)+';print(json.dumps({str(p.relative_to(r)):hashlib.sha256(p.read_bytes()).hexdigest() for p in r.rglob("*") if p.is_file() and not p.is_symlink() and not any(x in skip for x in p.relative_to(r).parts) and p.suffix not in (".pyc",".pyo")},sort_keys=True))'
   if case.get('shell_only'):
    raw=docker('exec','--workdir',workspace,container,'sh','-c',
               "find . -type f -print0 | xargs -0 -r sha256sum",timeout=180).stdout.decode()
    manifest={line[68:]:line[:64] for line in raw.splitlines()}
   else:
    raw=docker('exec',container,py,'-c',code,timeout=180).stdout;manifest=json.loads(raw)
   write(out/'submission-manifest.json',manifest);audit['submission_frozen']=True
  elif ev.event==TrialEvent.VERIFICATION_START:
   assert audit.get('submission_frozen');assert not docker('ps','-q','--filter','id='+container).stdout.strip();audit['separate_verifier_after_agent_stopped']=True
  write(out/'lifecycle-audit.json',audit)
 config=JobConfig.model_validate({'job_name':mode,'jobs_dir':str(out/'jobs'),'n_attempts':1,'n_concurrent_trials':1,'quiet':True,'retry':{'max_retries':0},'agents':[{'name':mode}],'tasks':[{'path':str(task)}],'environment':{'type':'docker','delete':True}})
 summary={'task_id':case['id'],'mode':mode,'native_harbor':True,'model_calls':0,'started_at':now()}
 try:
  job=await Job.create(config)
  for e in (TrialEvent.AGENT_START,TrialEvent.AGENT_END,TrialEvent.VERIFICATION_START):job.add_hook(e,hook)
  await job.run();results=list((out/'jobs'/mode).glob('*/result.json'));assert len(results)==1
  result=read(results[0]);trial=results[0].parent;scorepath=trial/'verifier/score.json';score=read(scorepath) if scorepath.exists() else {}
  summary.update(trial_result=str(results[0].relative_to(ROOT)),score=score,reward=(result.get('verifier_result') or {}).get('rewards'),exception=result.get('exception_info'),lifecycle=audit,status='completed' if not result.get('exception_info') else 'infrastructure_error')
  if (trial/'verifier/reward.txt').exists():summary['reward_value']=float((trial/'verifier/reward.txt').read_text().strip())
  artifact=trial/'artifacts';bytes_removed=sum(p.stat().st_size for p in artifact.rglob('*') if p.is_file()) if artifact.exists() else 0
  if artifact.exists():shutil.rmtree(artifact)
  summary['deleted_artifact_bytes']=bytes_removed
  for p in trial.rglob('*'):
   if p.is_file() and p.suffix in ('.xml','.txt') and p.stat().st_size>12000 and p.name not in ['reward.txt']:
    with gzip.open(str(p)+'.gz','wb') as z:z.write(p.read_bytes())
    p.unlink()
 except Exception as ex:summary.update(status='runner_error',error=type(ex).__name__+': '+str(ex));raise
 finally:
  after=image_ids();actions=[]
  if image_guard:docker('rm','-f',image_guard,check=False)
  owned_tag='hb__b50-'+hashlib.sha256(case['id'].encode()).hexdigest()[:16]+':local'
  for name,ident in after.items():
   if name==owned_tag and ident not in set(before.values()):
    if not docker('ps','-aq','--filter','ancestor='+ident).stdout.strip():
     result=docker('image','rm',name,check=False);actions.append({'tag':name,'removed':result.returncode==0})
  summary.update(finished_at=now(),elapsed_sec=round(time.monotonic()-started,3),image_cleanup=actions);write(out/'summary.json',summary)
 print(json.dumps({k:summary.get(k) for k in ['task_id','mode','status','reward_value','elapsed_sec','error']},ensure_ascii=False),flush=True)
 return summary

async def control(case,mode):
 import fcntl
 locks=TMP/'control-slots';locks.mkdir(parents=True,exist_ok=True);token=None
 while token is None:
  for i in range(2):
   f=(locks/str(i)).open('a')
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);token=f;break
   except BlockingIOError:f.close()
  if token is None:await asyncio.sleep(2)
 try:
  # Include already-running legacy driver processes in the concurrency bound.
  while len(docker('ps','-q','--filter','label=com.docker.compose.service=main').stdout.decode().split())>=2:await asyncio.sleep(2)
  return await _control(case,mode)
 finally:fcntl.flock(token,fcntl.LOCK_UN);token.close()

async def main_async(a):
 if a.prepare_long:
  for n in a.prepare_long:print(json.dumps(prepare_long(n)),flush=True)
 if a.prepare_nl2:
  for n in a.prepare_nl2:print(json.dumps(prepare_nl2(n)),flush=True)
 if a.prepare_pro:
  for n in a.prepare_pro:print(json.dumps(prepare_pro(n)),flush=True)
 if a.task:
  for ident in a.task:
   guard();case=read(TASKS/ident/'preflight-case.json')
   for mode in (['oracle','nop'] if case['reference_available'] else ['nop']):await control(case,mode)
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--prepare-long',action='append');p.add_argument('--task',action='append');p.add_argument('--prepare-pro',action='append');p.add_argument('--prepare-nl2',action='append');a=p.parse_args()
 for k in list(os.environ):
  if k.startswith(('OPENAI_','ANTHROPIC_','DEEPSEEK_','CODEX_AUTH','CLAUDE_CODE_OAUTH')):os.environ.pop(k)
 os.environ.update(HARBOR_TELEMETRY='0',OTEL_SDK_DISABLED='true',PYTHONDONTWRITEBYTECODE='1');asyncio.run(main_async(a))
_raw_prepare_nl2 = prepare_nl2
def prepare_nl2(name):
 case = _raw_prepare_nl2(name)
 from scripts.harden_batch50_tasks import harden
 return harden(case['id'])

if __name__=='__main__':main()
