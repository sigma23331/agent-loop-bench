"""Remove global copies of the target library from source-repair task images."""
import json,sys
from pathlib import Path
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R));from scripts import batch50_native as b
for ident in sys.argv[1:]:
 task=b.TASKS/ident;p=task/'environment/sanitize.py'
 if not p.exists():continue
 case=b.read(task/'preflight-case.json');prov=b.read(task/'provenance.json');repo=prov.get('repository','');module=repo.split('/')[-1].replace('-','_')
 if module not in {'dask','requests','pydantic','sphinx','sympy','hatch','seaborn'}:continue
 marker='# batch50-global-target-isolation-v1'
 if marker not in p.read_text():
  old=b.sha(p);p.write_text(p.read_text()+'\n'+marker+'\nimport site\nfor _base in site.getsitepackages():\n for _p in [Path(_base)/'+repr(module)+',Path(_base)/'+repr(module+'.py')+']:\n  if _p.exists():shutil.rmtree(_p) if _p.is_dir() else _p.unlink()\n')
  rev=R/'resources/batch50/task-revisions'/ident;rev.mkdir(parents=True,exist_ok=True);b.write(rev/'global-target-isolation.json',{'before_sanitizer_sha256':old,'after_sanitizer_sha256':b.sha(p),'module':module,'purpose':'Keep fixed/masked local starting code; remove preinstalled global target implementation; original task and tests unchanged.'})
 case['global_target_modules']=[module];b.write(task/'preflight-case.json',case)
 print('GLOBAL_TARGET_ISOLATED',ident,module,flush=True)
