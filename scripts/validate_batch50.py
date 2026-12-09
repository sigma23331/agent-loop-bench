"""Read-only integrity validation for the frozen50; no Docker/model calls by default."""
import argparse,hashlib,json,sys
from pathlib import Path
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R))
from scripts.finalize_batch50 import manifest
from harbor.models.task.config import TaskConfig
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--runtime',action='store_true',help='Additionally verify retained local runtime content IDs using Docker');a=p.parse_args()
f=json.loads((R/'configs/batch50/final-manifest.json').read_text());s=json.loads((R/'configs/batch50/selection.json').read_text());assert len(f['tasks'])==50
assert {x.name for x in (R/'tasks/batch50').iterdir() if x.is_dir()}=={x['task_id'] for x in f['tasks']}
for row in f['tasks']:
 task=R/'tasks/batch50'/row['task_id'];assert manifest(task)==row['task_inputs'],'Frozen package changed: '+row['task_id'];TaskConfig.model_validate_toml((task/'task.toml').read_text())
for row in s['selected']:
 prov=json.loads((R/row['task_path']/'provenance.json').read_text())
 if prov.get('source_context'):
  archive=Path(prov['source_context'])/'source.tar.gz';assert hashlib.sha256(archive.read_bytes()).hexdigest()==prov['source_archive_sha256'],'Shared source changed: '+row['task_id']
 for mode,c in row['controls'].items():
  x=json.loads((R/c['summary']).read_text());assert x['model_calls']==0 and x['native_harbor'] and x['status']=='completed' and x['reward_value']==(1 if mode=='oracle' else 0)
if a.runtime:
 import subprocess
 for row in json.loads((R/'configs/batch50/runtime-lock.json').read_text())['images'].values():
  if row['public']:continue
  j=json.loads(subprocess.check_output(['docker','inspect',row['locked']]))[0];assert j['Id']==row['content_id']
print('PASS:50 frozen Harbor packages, native controls, zero solver calls'+(', local runtime IDs' if a.runtime else ''))
