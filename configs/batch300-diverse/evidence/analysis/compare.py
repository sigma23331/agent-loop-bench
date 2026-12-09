"""Frozen-vocabulary TF-IDF retrieval, categorical TV/JSD and anchor difficulty sensitivity."""
import argparse
import collections
import gzip
import hashlib
import json
import math
import random
import re
import statistics
from pathlib import Path

def read(p): return json.loads(p.read_bytes())
def gz(p): return [json.loads(l) for l in gzip.open(p,'rt')]
def write(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')

STOP=set('a an the this these those which that there here your you yourself need it its their they them are were was and or is of to for in on as with by at if then from be been has have can will should must each any for all also no not only through using use used does into out about whether without after before code python function class def implementation method return returns arguments e g description repository summary task behavior currently expected implement changes public test tests following example output input overview programming package'.split())

def words(s):
    if '<pr_description>' in s:s=s.partition('<pr_description>')[2]
    if '## Repository specification' in s:s=s.partition('## Repository specification')[2]
    s=re.sub(r'https?://\S+',' ',s)
    terms=[t for t in re.findall(r'[a-z][a-z0-9_]{2,}',s.lower()) if t not in STOP]
    return collections.Counter(terms[:512])

def form(r,repairs):
    b=r['benchmark']
    if b in ('DeNovoSWE','NL2RepoBench'):return 'package'
    if b=='SWE-smith':return 'repair'
    if b.startswith('SWE-bench Pro'):
        return 'repair' if (r['instance_id'] in repairs or r.get('display_id') in {'T05','T06','T07','T08','T09','T34','T49','T50'} or r.get('action_class')=='repair') else 'feature/change'
    return {'FeatureBench V1.1':'feature/change','LongCLI-Bench':'course project','SciCode':'science function','SWE-EVO':'release evolution','SWE-Marathon':'systems project'}[b]

def rates(vals):
    n=len(vals);return {k:v/n for k,v in collections.Counter(vals).items()}

def distance(a,b):
    keys=a.keys()|b.keys();tv=sum(abs(a.get(k,0)-b.get(k,0)) for k in keys)/2
    js=0
    for k in keys:
        x,y=a.get(k,0),b.get(k,0);m=(x+y)/2
        js+=sum(v*math.log2(v/m)/2 for v in (x,y) if v>0)
    return {'TV':round(tv,4),'JS_bits':round(js,4)}

def stats(values):
    xs=sorted(values)
    def q(p):
        n=(len(xs)-1)*p;i=int(n);return xs[i]+(xs[min(i+1,len(xs)-1)]-xs[i])*(n-i)
    return {k:round(v,4) for k,v in [('median',q(.5)),('p10',q(.1)),('p90',q(.9)),('mean',statistics.mean(xs))]}

def compare(project,build,cloud):
    stage=build/'release';cfg=stage/'configs/batch300-diverse';docs=stage/'docs/batch300-diverse'
    rows=read(cfg/'combined-index.json')['tasks'];prior=read(project/'configs/batch300/combined-index.json')['tasks']
    train=[json.loads(l) for p in sorted(cloud.glob('batch-??.jsonl')) for l in p.read_text().splitlines()]
    train_docs={x['task_id']:x['text'] for f in ['denovo-recovered','smith-prompts'] for x in gz(build/'analysis'/(f+'.jsonl.gz'))}
    assert len(train_docs)==len(train)==1000
    more=gz(cfg/'training'/'added-tasks.jsonl.gz')
    reps=set(read(build/'analysis/pro-repairs.json'))
    base=[{'id':r['task_id'],'benchmark':'DeNovoSWE' if r['source']=='D' else 'SWE-smith','form':'package' if r['source']=='D' else 'repair','repo':r['repo'],'text':train_docs[r['task_id']]} for r in train]
    extra=[{'id':r['instance_id'],'benchmark':r['benchmark'],'form':form(r,reps),'repo':r['repository'],'text':r['instruction'],'difficulty':r['difficulty']} for r in more]
    docs_train=base+extra
    frozen=collections.Counter()
    bags=[words(x['text']) for x in docs_train]
    for bag in bags[:1000]:frozen.update(bag.keys())
    def vec(bag):
        v={t:(1+math.log(n))*(1+math.log(1001/(1+frozen[t]))) for t,n in bag.items()}
        norm=math.sqrt(sum(a*a for a in v.values())) or 1
        return {t:a/norm for t,a in v.items()}
    postings=collections.defaultdict(list)
    for i,bag in enumerate(bags):
        for t,w in vec(bag).items():postings[t].append((i,w))
    def near(query,limit,ex_repo=None):
        sims=collections.defaultdict(float)
        for t,tw in vec(query).items():
            for j,jw in postings[t]:
                if j<limit and (ex_repo is None or docs_train[j]['repo']!=ex_repo):sims[j]+=tw*jw
        rank=sorted(sims,key=lambda i:(-sims[i],i))[:3]
        return [{'id':docs_train[i]['id'],'benchmark':docs_train[i]['benchmark'],'cosine':round(sims[i],5)} for i in rank]
    # Compare against other training repositories, keeping all base documents in the ranking.
    internal=stats([near(bags[i],1000,base[i]['repo'])[0]['cosine'] for i in range(1000)])
    def retrieve(rs):
        matches=[]
        for r in rs:
            d=stage/r['task_path']
            if not d.is_dir():d=project/r['task_path']
            bag=words((d/'instruction.md').read_text())
            before=near(bag,1000)
            after=near(bag,len(docs_train))
            matches.append(dict(display_id=r['display_id'],benchmark=r['benchmark'],before=before,after=after))
        return matches
    matches=retrieve(rows);prior_matches=retrieve(prior)
    draw=read(build/'analysis/difficulty-draw.json')
    grades={int(z[0]):(z[1],z[2]) for z in (line.split('\t') for line in (build/'analysis/ratings.tsv').read_text().splitlines())}
    for r in draw:r['level'],r['basis']=grades[r['seq']]
    assert len(draw)==len(grades)==60
    write(cfg/'training-difficulty-review.json',draw)
    result={'method':'TF-IDF, log TF and smooth IDF fixed on base 1000, first 512 English content tokens, cosine top-3. TV=half L1; JS divergence in bits. Difficulty: 3 random tasks in each of 20 source/batch strata, equal inclusion probability, static model review.', 'n_train_base':len(base),'n_added':len(more),'train_leave_one_repository_out_cosine':internal}
    def catdist(testrows,tx,field,tracked):
        a=rates(tracked);b=rates([t[field] for t in tx]);return dict(test=a,train=b,**distance(a,b))
    def diff_est(rs,tx):
        difficulty=rates([r['difficulty'] for r in rs])
        extra_bands=collections.Counter(t['difficulty'] for t in tx[1000:])
        strata=collections.defaultdict(list)
        for r in draw:strata[r['batch'],r['source']].append(r['level'])
        def rate(sample):
            tot=collections.Counter(sample)
            return {k:(tot[k]*1000/len(sample)+extra_bands[k])/len(tx) for k in ['easy','medium','hard']}
        p=rate([r['level'] for r in draw])
        test_joint=rates([form(r,reps)+'/'+r['difficulty'] for r in rs])
        train_joint=collections.Counter()
        for r in draw:train_joint[('package' if r['source']=='D' else 'repair')+'/'+r['level']]+=1000/len(draw)
        for r in tx[1000:]:train_joint[r['form']+'/'+r['difficulty']]+=1
        train_joint={k:n/len(tx) for k,n in train_joint.items()}
        rng=random.Random(36)
        sims=sorted(distance(difficulty,rate([rng.choice(v) for v in strata.values() for _ in v]))['TV'] for _ in range(1600))
        return dict(test=difficulty,train_estimate=p,bootstrap_TV_95=[sims[40],sims[-41]],joint_form_difficulty=dict(test=test_joint,train_estimate=train_joint,**distance(test_joint,train_joint)),**distance(difficulty,p))
    for split,testrows,hits in [('frozen100',rows[:100],matches[:100]),('previous300',prior,prior_matches),('new200',rows[100:],matches[100:]),('final300',rows,matches)]:
        summary={}
        for key,tx in [('before',base),('after',docs_train)]:
            summary[key]={'benchmark':catdist(testrows,tx,'benchmark',[r['benchmark'] for r in testrows]),'form':catdist(testrows,tx,'form',[form(r,reps) for r in testrows]),'difficulty_estimate':diff_est(testrows,tx),'nearest_cosine':stats([x[key][0]['cosine'] for x in hits]),'nearest_by_benchmark':{b:stats([x[key][0]['cosine'] for x in hits if x['benchmark']==b]) for b in sorted({x['benchmark'] for x in hits})}}
        result[split]=summary
    write(cfg/'similarity.json',result);write(cfg/'nearest-training-tasks.json',matches)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for f in ['project','build','production']:p.add_argument(f,type=Path)
    a=p.parse_args(); print(compare(a.project,a.build,a.production)['final300']['after']['form'])
