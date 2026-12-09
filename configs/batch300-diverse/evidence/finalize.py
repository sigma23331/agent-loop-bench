"""Build a local extension of the pinned training manifest, with restoration evidence."""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
project=Path(sys.argv[1]);cloud=Path(sys.argv[2]);build=Path(__file__).resolve().parent
release=build/'release';cfg=release/'configs/batch300-diverse';docs=release/'docs/batch300-diverse'
training=cfg/'training';training.mkdir(exist_ok=True)
def read(p):return json.loads(p.read_bytes())
def write(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
def digest(b):return hashlib.sha256(b).hexdigest()
def norm(s):return re.sub('[^a-z0-9]','',s.casefold().split('/')[-1])
def dump(p,rows):
    with gzip.open(p,'wt',encoding='utf-8') as fp:
        for r in rows:fp.write(json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n')
def corpus(p):return [json.loads(l) for l in gzip.open(p)]
test=read(cfg/'combined-index.json')['tasks']
base=[(f.name,i,r) for f in sorted(cloud.glob('batch-??.jsonl')) for i,r in enumerate(map(json.loads,f.read_text().splitlines()),1)]
original=json.load(gzip.open(project/'configs/batch50/source-rows.json.gz'))
lookup={r['instance_id']:r for rs in original.values() for r in rs}
refs=project.parent/'reference_bench'
sft=corpus(build/'training/nodebb-sft.jsonl.gz');sftids={r['instance_id']:i for i,r in enumerate(sft,1)}
assert len(sftids)==12
extra=[];testrepos={norm(r['repository']) for r in test};testids={r['instance_id'] for r in test}
baseids={r['task_id'] for _,_,r in base}
featureids={r['instance_id'] for r in original['feature']}
for side in 'abc':
    selected=read(build/side/'train-selected.json')
    if not isinstance(selected,list):selected=next(x for x in selected.values() if isinstance(x,list) and x and isinstance(x[0],dict) and 'instance_id'in x[0])
    for raw in selected:
        r=dict(raw);b=r['benchmark'];k=r['instance_id'];src=r.get('source')
        if b=='SciCode':assert ('SciCode',k) not in {(t['benchmark'],t['instance_id']) for t in test}
        else:assert norm(r['repository']) not in testrepos,(b,k,r['repository'])
        assert k not in baseids and (b,k) not in {(t['benchmark'],t['instance_id']) for t in test}
        if b=='SWE-bench Pro V2':
            p=refs/'SWE-bench_Pro-os'/src['path']/'instruction.md';ins=p.read_text();assert digest(ins.encode())==src['file_sha256']['instruction.md']
            r['action_class']='repair' if k.split('-')[1][:10] in ['00c70ce7b0','0c81642997','0f788b8eaa','1ea9481af6','2657804c1f','6489e9fd9e','8168c6c407'] else 'feature/change'
        elif b in ['FeatureBench V1.1','SWE-EVO']:
            row=lookup[k];ins=row['problem_statement']
            h=r.get('prompt_sha256') or (src.get('field_sha256',{}).get('problem_statement') if isinstance(src,dict) else None)
            if h:assert digest(ins.encode())==h,(b,k)
            r['project_frozen_row']={'file':'configs/batch50/source-rows.json.gz','array':'feature' if k in featureids else 'evo','key':k}
        elif b=='NL2RepoBench':ins=(refs/'NL2RepoBench'/'test_files'/k/'start.md').read_text()
        else:ins=r.get('instruction') or r.get('problem_statement') or r.get('prompt')
        assert isinstance(ins,str) and len(ins)>25,(k,'incomplete prompt')
        r.update(instruction=ins,instruction_sha256=digest(ins.encode()),split='train',trajectory_available=k in sftids,trajectory_row_in_nodebb_sft=sftids.get(k))
        extra.append(r)
assert 0<len(extra)<=200 and len({(r['benchmark'],r['instance_id']) for r in extra})==len(extra)
assert len({r['instruction_sha256'] for r in extra})==len(extra)
assert all(k in {r['instance_id'] for r in extra} for k in sftids)
assert not ({r['instruction_sha256'] for r in extra}&{digest(((release if (release/t['task_path']).exists() else project)/t['task_path']/'instruction.md').read_bytes()) for t in test})
dump(training/'added-tasks.jsonl.gz',extra)
shutil.copy2(build/'training/nodebb-sft.jsonl.gz',training)
shutil.copy2(build/'training/trajectory-audit.json',training)
train_index=[dict(source=r['source'],task_id=r['task_id'],repository=r['repo'],manifest=f'production/{filename}',line=i) for filename,i,r in base]+[dict(source=r['benchmark'],task_id=r['instance_id'],repository=r['repository'],manifest='added-tasks.jsonl.gz',line=i) for i,r in enumerate(extra,1)]
dump(training/'combined-index.jsonl.gz',train_index)
info={'base_revision':'e75473a9f458488772a4c9342e290f38c2456948','base_url':'https://github.com/sigma23331/agent-loop-data','base_manifests':{f.name:digest(f.read_bytes()) for f in sorted(cloud.glob('batch-??.jsonl'))},'base_count':1000,'added_count':len(extra),'training_count':len(train_index),'with_trajectory':len(sftids),'awaiting_trajectory':len(extra)-len(sftids),'sources':dict(Counter(x['benchmark'] for x in extra)),'sha256':{p.name:digest(p.read_bytes()) for p in training.glob('*.gz')}}
write(training/'summary.json',info)
# Preserve all frozen taxonomy nodes and attach row paths from the three adapters.
tree=read(project/'configs/batch300/taxonomy.json')
for r in test:
    level=tree['nodes']
    for i,(key,label) in enumerate(zip(r['category_ids'],r['category_labels'])):
        node=next((x for x in level if x['id']==key),None)
        if node is None:
            node={'id':key,'label':label,'introduced_in':'batch300-diverse'};level.append(node)
        if i<2:level=node.setdefault('children',[])
write(cfg/'taxonomy.json',tree)
print(info['sources'],info['training_count'])
