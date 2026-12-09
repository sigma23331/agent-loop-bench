"""Keep the original LongCLI F2P parser and P2P cases in the fresh verifier."""
import json
import os
from pathlib import Path
import subprocess
import sys

root=Path('/app')
log=Path('/logs/verifier')
track=root/'test_output'
track.mkdir(exist_ok=True)
log.mkdir(exist_ok=True)
original=Path('/tests/original')
env=dict(os.environ)
env['TEST_DIR']=str(original)
# The trusted adaptation keeps source commands and replaces uv pip/pytest bootstrapping only.
result=subprocess.run(['bash','/tests/official-test-adapted.sh'],cwd=root,env=env)
score=track/'f2p_score.json'
if result.returncode or not score.is_file():
    (log/'score.json').write_text(json.dumps({'status':'missing_author_score','shell_returncode':result.returncode})+'\n')
    raise SystemExit('Official F2P parser produced no usable evidence')
grade=json.loads(score.read_text())
if 'is_pass' not in grade:
    raise SystemExit('Missing official is_pass result')
with (log/'p2p.txt').open('w') as stream:
    p2p=subprocess.run([sys.executable,'-m','pytest','-rA',str(original/'p2p.py')],cwd=root,env=env,stdout=stream,stderr=subprocess.STDOUT)
reward=int(bool(grade['is_pass']) and p2p.returncode==0)
(log/'reward.txt').write_text(f'{reward}\n')
(log/'score.json').write_text(json.dumps({'status':'scored','official_f2p':grade,'official_p2p_returncode':p2p.returncode,'reward':reward})+'\n')
