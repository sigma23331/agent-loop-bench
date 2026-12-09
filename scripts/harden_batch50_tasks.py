"""Environment-only hardening: remove preinstalled target packages; retain original tests."""
import json,hashlib,shutil,sys
from pathlib import Path
import yaml
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R));from scripts import batch50_native as b
MODULES={'python-slugify':['slugify'],'python-dotenv':['dotenv'],'python-pathspec':['pathspec'],'python-fsutil':['fsutil'],'schedule-master':['schedule'],'more-Itertools':['more_itertools']}
SANITIZER='''import importlib.util,importlib.metadata,json,shutil,site
from pathlib import Path
spec=json.loads(Path('/tmp/target-modules.json').read_text())
for name in ['/workspace','/tests','/solution','/root/.cache']:
 p=Path(name)
 if p.exists():shutil.rmtree(p)
# Official dependency images sometimes contain the target distribution itself.
# Remove only its top-level module/package and distribution metadata.
distributions=importlib.metadata.packages_distributions()
for module in spec:
 for root in site.getsitepackages():
  for p in [Path(root)/module,Path(root)/(module+'.py')]:
   if p.exists():shutil.rmtree(p) if p.is_dir() else p.unlink()
 for name in distributions.get(module,[]):
  try:
   d=importlib.metadata.distribution(name)
   for f in d.files or []:
    parts=Path(str(f)).parts
    if parts and (parts[0].endswith('.dist-info') or parts[0].endswith('.egg-info')):
     p=Path(d.locate_file(parts[0]))
     if p.exists():shutil.rmtree(p) if p.is_dir() else p.unlink()
     break
  except importlib.metadata.PackageNotFoundError:pass
Path('/workspace').mkdir();Path('/tmp/home').mkdir(exist_ok=True)
import os
os.chown('/workspace',1000,1000);os.chown('/tmp/home',1000,1000)
for module in spec:assert importlib.util.find_spec(module) is None,'Target implementation still importable: '+module
Path('/tmp/target-modules.json').unlink();Path('/tmp/sanitize.py').unlink()
'''
def harden(ident):
 task=b.TASKS/ident;case=b.read(task/'preflight-case.json');prov=b.read(task/'provenance.json')
 if prov.get('batch50_environment_revision')=='isolation-v2':return case
 old=b.files(task);revision=R/'resources/batch50/task-revisions'/ident;revision.mkdir(parents=True,exist_ok=True)
 archive_hash=b.sha(task/'tests/original-tests.tar.gz') if (task/'tests/original-tests.tar.gz').exists() else None
 if ident.startswith('nl2-'):
  name=prov['instance_id'];modules=MODULES.get(name,[name.replace('-','_')]);b.write(task/'environment/target-modules.json',modules);(task/'environment/sanitize.py').write_text(SANITIZER)
  base=case['base_image'];(task/'environment/Dockerfile').write_text('FROM '+base+'\nUSER root\nCOPY target-modules.json /tmp/target-modules.json\nCOPY sanitize.py /tmp/sanitize.py\nRUN /usr/local/bin/python /tmp/sanitize.py\nENV PYTHONPATH="/workspace" HOME="/tmp/home" PYTHONDONTWRITEBYTECODE="1"\nWORKDIR /workspace\nUSER 1000:1000\n')
  case['target_modules']=modules
 if case['kind']=='pytest':shutil.copyfile(R/'src/harbor_pytest_verifier_v3.py',task/'tests/check.py')
 compose=yaml.safe_load((task/'environment/docker-compose.yaml').read_text());compose['services']['main']['image']='hb__b50-'+hashlib.sha256(ident.encode()).hexdigest()[:16]+':local';(task/'environment/docker-compose.yaml').write_text(yaml.safe_dump(compose,sort_keys=False))
 if archive_hash:assert b.sha(task/'tests/original-tests.tar.gz')==archive_hash
 new=b.files(task);changed={k:{'before':old.get(k),'after':new.get(k)} for k in set(old)|set(new) if old.get(k)!=new.get(k)}
 b.write(revision/'environment-v2.json',{'reason':'Explicit Docker image name; preserve precollection failure; NL2 target module isolation.','changed_files':changed,'original_test_bundle_unchanged':True,'task_semantics_changed':False,'model_calls':0})
 prov['batch50_environment_revision']='isolation-v2';prov['task_file_sha256']=new;prov['adaptations'].append('Environment-v2: explicit image name; precollection error recorded; NL2 preinstalled target modules removed where present.');b.write(task/'provenance.json',prov);b.write(task/'preflight-case.json',case);return case
if __name__=='__main__':
 for ident in sys.argv[1:]:harden(ident);print('HARDENED',ident,flush=True)
