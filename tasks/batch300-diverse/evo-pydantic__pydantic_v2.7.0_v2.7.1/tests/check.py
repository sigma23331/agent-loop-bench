"""Run selected official test files and evaluate exact SWE-EVO test IDs."""
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys
import original_evo_grading as grading

here=Path('/tests')
root=Path('/testbed')
logs=Path('/logs/verifier')
logs.mkdir(parents=True,exist_ok=True)
spec=json.loads((here/'config.json').read_text())
env=dict(os.environ)
env['PYTHONPATH']='/testbed/src:/testbed'
env['PYTHONDONTWRITEBYTECODE']='1'
if spec['recompile']:
    with (logs/'build-extension.txt').open('w') as stream:
        build=subprocess.run([sys.executable,'setup.py','build_ext','--inplace'],cwd=root,env=env,stdout=stream,stderr=subprocess.STDOUT)
    if build.returncode:
        raise SystemExit('Could not build source extension with the fixed author environment')
files=sorted({node.split('::',1)[0] for key in ('FAIL_TO_PASS','PASS_TO_PASS') for node in spec[key]})
with (logs/'pytest.txt').open('w') as stream:
    test=subprocess.run([sys.executable,'-m','pytest',*spec['options'],*files],cwd=root,env=env,stdout=stream,stderr=subprocess.STDOUT)
parser=getattr(grading,spec['parser'])
text=(logs/'pytest.txt').read_text(errors='replace')
status=parser(text) if len(inspect.signature(parser).parameters)==1 else parser(text,None)
if not status:
    raise SystemExit('Official parser found no test outcomes')
report=grading.get_eval_tests_report(status,spec)
resolved=grading.get_resolution_status(report)
reward=int(resolved==grading.ResolvedStatus.FULL.value)
(logs/'score.json').write_text(json.dumps({'official_report':report,'resolution':resolved,'pytest_returncode':test.returncode,'reward':reward})+'\n')
(logs/'reward.txt').write_text(f'{reward}\n')
