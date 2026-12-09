"""Independent read-only checks after installation; never executes tasks."""
import collections
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

root=Path(sys.argv[1]);cfg=root/'configs/training1200';old=root/'configs/batch300-diverse'
def gz(p):
    with gzip.open(p,'rt') as f:return [json.loads(l) for l in f]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def normal(s):return re.sub(r'[^a-z0-9]','',s.casefold().split('/')[-1])
t=json.loads((old/'combined-index.json').read_text())['tasks'];v=json.loads((cfg/'verification.json').read_text())
prior=gz(old/'training/combined-index.jsonl.gz');current=gz(cfg/'combined-index.jsonl.gz')
rows=gz(cfg/'new116.jsonl.gz');assert len(rows)==116 and len(t)==300 and len(current)==1200
assert [(x['task_id'],x['source'],x['line'],x['repository']) for x in prior]==[(x['task_id'],x['source'],x['line'],x['repository']) for x in current[:1084]]
assert {r['task_id'] for r in rows}.isdisjoint({r['task_id'] for r in prior+t})
protected={normal(r['repository']) for r in t}|{normal(r['repository']) for r in gz(old/'training/added-tasks.jsonl.gz')}
assert len({r['instruction_sha256'] for r in rows})==116
assert all(normal(r['repository']) not in protected for r in rows)
for r,ref in zip(rows,current[1084:]):
    assert r['task_id']==rows[ref['line']-1]['instance_id']==ref['task_id'] and ref['manifest_root']=='project'
    assert (root/ref['manifest']).is_file()
    assert r['instruction_sha256']==hashlib.sha256(r['instruction'].encode()).hexdigest()
    assert r['trajectory_available'] is False and r['trajectory'] is None
    assert r['source'] and r['goal'] and r['difficulty_basis']
d=json.loads((cfg/'distribution.json').read_text())
probs=d['training']['1200'];dist=sum(abs(probs['counts'].get(k,0)/1200-d['test_counts'].get(k,0)/300) for k in probs['counts'])/2
assert abs(dist-probs['TV'])<1e-10 and sum(d['test_counts'].values())==300
h=hashlib.sha256();n=0
for r in t:
    for p in sorted((root/r['task_path']).rglob('*')):
        if p.is_file():h.update(str(p.relative_to(root)).encode()+b'\0'+bytes.fromhex(digest(p)));n+=1
assert h.hexdigest()==v['test_tree_sha256'] and n==v['test_files']
assert digest(old/'combined-index.json')==v['test_index_sha256']
for k,h in v['sha256'].items():assert digest(cfg/k)==h
for f in [root/'docs/training1200.md',root/'docs/training1200-table.md']:
    assert all((f.parent/k).is_file() for k in re.findall(r'\]\(([^)]+)\)',f.read_text()) if not k.startswith('https:'))
print('verified',len(current),'training rows;',len(rows),'new;',n,'frozen test files; TV',round(dist,6))
