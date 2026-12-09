import json,re,gzip,shutil,sys,hashlib
from pathlib import Path
from collections import Counter
p=Path(__file__).parent;project=Path(sys.argv[1]);cfg=p/'release/configs/batch300-diverse';docs=p/'release/docs/batch300-diverse';e=cfg/'evidence'
for side,names in {
'a':['README.md','static-verification.json','nl2-exclusions.json','nl2-heads.py','nl2-reviews.tsv','nl2-image-heads.json','train-selected-audit.json','train-nl2-image-heads.json','train-scicode-groups.json','scicode-range-provenance.json','scicode-reviews.tsv','train-a-reviews.tsv','TRAIN-REVIEW.md'],
'b':['validation.json','source-audit.json','replacement-pro.json','train-selected-audit.json'],
'c':['source-audit.json','train-selected-audit.json'],
'analysis':['compare.py','draw.py','ratings.tsv','pro-repairs.json','recover_denovo.py','smith-prompts.jsonl.audit.json'],
'training':['collect.py']}.items():
    (e/side).mkdir(exist_ok=True,parents=True)
    for name in names:
        s=p/side/name
        if s.is_file():shutil.copy2(s,e/side/name)
shutil.copy2(p/'b/extract_smith_prompts.py',e/'analysis')
# Include exact pool counts and rejection reasons, without keeping discarded packages.
old=json.load(open(project/'configs/batch300/combined-index.json'))['tasks']
rows=json.load(open(cfg/'combined-index.json'))['tasks'];m={x['task_id'] for x in rows}
candidates=[]
for side in 'abc':
    for x in json.load(open(p/side/'index.json')):
        k=x['task_id']; reason=None
        if k not in m:reason='上游环境可能含目标分发包' if k=='nl2-pytorch-grad-cam' else '与同仓已有配置恢复题机制过于相近'
        candidates.append(dict(task_id=k,benchmark=x['benchmark'],selected=k in m,reason=reason))
(cfg/'candidate-review.json').write_text(json.dumps(candidates,ensure_ascii=False,indent=2)+'\n')
(cfg/'version-map.json').write_text(json.dumps([dict(display_id=r['display_id'],previous_task=before['task_id'],current_task=r['task_id'],same_task=before['task_id']==r['task_id']) for r,before in zip(rows,old)],ensure_ascii=False,indent=2)+'\n')
a=json.load(open(cfg/'similarity.json'));j=a['final300']['before']['form']['test'];other=1-j['package']-j['repair']
report=docs/'report.md'
with report.open('a') as f:f.write(f'\n按当前七种交付形态，测试集中有 {round(other*300)}/300 道落在「从零做包、修复已有实现」以外，原训练集此项为 0。即使把全部 200 个新增训练名额都给其他形态，按题等权最多也只有 200/1,200（16.7%）。因此在保留原训练题和测试多样性的条件下，形态 TV 的理论下界仍约为 {other-200/1200:.3f}。该下界针对题目均匀采样。\n')
# Static retrieval / contamination evidence for every test row.
extract=lambda q:[json.loads(l) for l in gzip.open(q)]
tr=extract(cfg/'training/added-tasks.jsonl.gz')
def norm(s):return re.sub('[^a-z0-9]','',s.strip().lower().split('/')[-1])
def fp(text):return hashlib.sha256(re.sub(r'\s+',' ',text).strip().casefold().encode()).hexdigest()
cloud=Path(sys.argv[2])
base=[json.loads(l) for f in cloud.glob('batch-??.jsonl') for l in f.read_text().splitlines()]
alltext=[r['text'] for f in ['denovo-recovered','smith-prompts'] for r in extract(p/'analysis'/(f+'.jsonl.gz'))]+[r['instruction'] for r in tr]
tids={r['task_id'] for r in base}|{r['instance_id'] for r in tr};h={fp(t) for t in alltext}
train_names={norm(r['repo']) for r in base}|{norm(r['repository']) for r in tr if r['benchmark']!='SciCode'}
t_hits=[];id_hits=[];repo_hits=[]
for r in rows:
    folder=p/'release'/r['task_path']
    if not folder.exists():folder=project/r['task_path']
    text=(folder/'instruction.md').read_text()
    if fp(text) in h:t_hits.append(r['display_id'])
    if r['instance_id'] in tids or r['task_id'] in tids:id_hits.append(r['display_id'])
    if norm(r['repository']) in train_names:repo_hits.append(r['display_id'])
assert not t_hits and not id_hits and not repo_hits,(t_hits,id_hits,repo_hits)
audit=dict(test_count=len(rows),training_count=len(alltext),exact_normalized_prompt_hits=t_hits,task_id_hits=id_hits,non_aggregator_repository_leaf_hits=repo_hits,scicode_rule='compare individual problem, solution objective and family inside common collection repository; see training row records',top_pair_review='Highest TF-IDF pair is a Hatch project dependency/config task vs MLflow JSON Path. Same statement template, distinct repositories, requested functions and tests.')
(cfg/'split-audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2)+'\n')
