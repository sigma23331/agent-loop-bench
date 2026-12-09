"""Assemble a versioned static release from reviewed Harbor packages and two frozen indices."""
import argparse
import ast
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from importlib.metadata import version

from harbor.models.task.task import Task
from harbor.models.task.verifier_mode import resolve_verifier_environment_definition

def read(path):
    return json.loads(path.read_bytes())

def write(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def names(value):
    return re.sub('[^a-z0-9]','',value.lower().rstrip('/').split('/')[-1])

def records(d):
    if isinstance(d,list):return d
    for key in ('tasks','rows','candidates','selected','reserve','records'):
        if isinstance(d.get(key),list):return d[key]
    raise ValueError(list(d))

def group_counts(rows, field):
    return dict(sorted(Counter(r[field] for r in rows).items()))

def balance(pool,n,existing=()):
    # Spread across task families, difficulty and functional domains. Deterministic ties.
    fam=Counter(x['repository_family'] for x in existing)
    diff=Counter(x['difficulty'] for x in existing)
    domain=Counter(tuple(x.get('category_ids',[])[:2]) for x in existing)
    selected=[]
    while pool and len(selected)<n:
        def priority(x):
            d=x['difficulty']
            return (fam[x['repository_family']], diff[d]/{'easy':.18,'medium':.48,'hard':.34}.get(d,.1),
                    domain[tuple(x.get('category_ids',[])[:2])],x['task_id'])
        choice=min(pool,key=priority)
        pool.remove(choice)
        fam[choice['repository_family']]+=1
        diff[choice['difficulty']]+=1
        domain[tuple(choice.get('category_ids',[])[:2])]+=1
        selected.append(choice)
    return selected

def clean_md(s):
    return str(s).replace('|','／').replace('\n',' ').strip()

def task_files(d):
    return {str(p.relative_to(d)):sha(p) for p in sorted(d.rglob('*')) if p.is_file()}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('project',type=Path);parser.add_argument('production',type=Path)
    args=parser.parse_args()
    root=args.project; build=Path(__file__).resolve().parent; stage=build/'release'
    cfg=stage/'configs/batch300-diverse'; docs=stage/'docs/batch300-diverse'; taskroot=stage/'tasks/batch300-diverse'
    for d in (cfg,docs,taskroot): d.mkdir(parents=True,exist_ok=True)
    old=read(root/'configs/batch100/combined-index.json')['tasks']
    prior=read(root/'configs/batch300/combined-index.json')['tasks'][100:]
    training=[]
    for p in sorted(args.production.glob('batch-??.jsonl')):
        entries=[json.loads(line) for line in p.read_text().splitlines()]
        training.extend(entries)
    assert len(training)==len({(r['source'],r['task_id']) for r in training})==1000
    train_names={names(r['repo']) for r in training}
    indexes={}; packages={}; pools=defaultdict(list); seen={(r['benchmark'],r['instance_id']) for r in old}
    omit=set(read(build/'omit.json')); reject=[]; hashes={sha(root/r['task_path']/'instruction.md') for r in old}
    for side in 'abc':
        indexes[side]=records(read(build/side/'index.json'))
        for r in indexes[side]:
            r=dict(r)
            path=build/side/'tasks'/r['task_id']
            key=r['benchmark'],r['instance_id']
            if r['task_id'] in omit:
                reject.append([*key,'outside selected functional scope']);continue
            if key in seen or names(r['repository']) in train_names or sha(path/'instruction.md') in hashes:
                reject.append([*key,'duplicate instance/prompt or training repository']);continue
            seen.add(key);hashes.add(sha(path/'instruction.md'))
            r.setdefault('repository_family',r.get('repository_group') or r['repository'])
            r['task_path']='tasks/batch300-diverse/'+r['task_id']
            packages[r['task_id']]=path
            pools[r['benchmark']].append(r)
    # Keep at least 10 of each prior supplementary benchmark if original supply permits.
    target=min(180,sum(map(len,pools.values())))
    originals=[]
    priority=['SWE-Marathon','LongCLI-Bench','SWE-EVO','SciCode','NL2RepoBench','FeatureBench V1.1','SWE-bench Pro V2']
    quotas=[4,12,8,20,52,48,36]
    for name,n in zip(priority,quotas):
        originals.extend(balance(pools[name],min(n,target-len(originals))))
    while len(originals)<target:
        available=[k for k,v in pools.items() if v]
        bench=min(available,key=lambda k:sum(r['benchmark']==k for r in originals))
        originals.extend(balance(pools[bench],1,[r for r in originals if r['benchmark']==bench]))
    used_repos={names(x['repository']) for x in old+originals}
    n=200-len(originals); selected_prior=[]
    for bench,count in [('SWE-smith',n//2),('DeNovoSWE',n-n//2)]:
        eligible=[x for x in prior if x['benchmark']==bench and names(x['repository']) not in used_repos|train_names and sha(root/x['task_path']/'instruction.md') not in hashes]
        picks=balance(eligible,count)
        assert len(picks)==count,(bench,len(picks),count)
        selected_prior+=picks
        used_repos.update(names(x['repository']) for x in picks)
    prior_by_id={r['display_id']:r for r in selected_prior}
    originals.sort(key=lambda x:(x['benchmark'],x['task_id']))
    stream=iter(originals); new=[]
    for i in range(101,301):
        key=f'T{i}';row=prior_by_id.get(key)
        if row is None:row=next(stream)
        new.append(dict(row,display_id=key))
    # Remove superseded staging-only candidates from earlier idempotent builds.
    keep={r['task_id'] for r in originals}
    for d in taskroot.iterdir():
        if d.is_dir() and d.name not in keep: shutil.rmtree(d)
    rows=old+new
    assert len({x['task_id'] for x in rows})==len({(x['benchmark'],x['instance_id']) for x in rows})==300
    # Verify published frozen reference manifests byte for byte.
    sys.path.insert(0,str(root/'configs/batch300/construction'))
    from verify_release import old_tree
    from overlap import audit
    base=read(root/'configs/batch300/baseline.json')
    assert all(base[k]==v for k,v in old_tree(root,old).items())
    assert sha(root/'configs/batch100/combined-index.json')==base['combined_index_sha256']
    fingerprints=[]; hashes=set(); shell=set(); binary_cache={}
    def copy_asset(source,dest):
        path=Path(source)
        if path.name.endswith(('.whl','.tar.gz','.tgz','.h5','.zip','.gz')):
            key=(path.name,sha(path),path.stat().st_mode & 0o777)
            if key in binary_cache:
                os.link(binary_cache[key],dest);return dest
            binary_cache[key]=dest
        return shutil.copy2(source,dest)
    for r in new:
        package=packages.get(r['task_id'])
        if package:
            destination=taskroot/r['task_id']
            if not destination.exists():shutil.copytree(package,destination,copy_function=copy_asset)
        else:destination=root/r['task_path']
        assert not any(p.is_symlink() for p in destination.rglob('*')),destination
        h=task_files(destination)
        assert all(k in h for k in ['task.toml','instruction.md','tests/test.sh']),destination
        assert h['instruction.md'] not in hashes
        hashes.add(h['instruction.md']);r['instruction_sha256']=h['instruction.md']
        task=Task(destination)
        assert task.instruction.strip()
        if task.config.verifier.environment_mode=='separate':
            assert resolve_verifier_environment_definition(task.config,task.paths)
        for path,ih in h.items():
            if path.endswith('.sh') and ih not in shell:
                subprocess.run(['/bin/bash','-n',str(destination/path)],check=True); shell.add(ih)
        fingerprints.append(dict(display_id=r['display_id'],task_id=r['task_id'],task_path=r['task_path'],task_inputs=h))
    assert version('harbor')=='0.26.0'
    def pkg(r):
        return (stage if r['task_id'] in packages else root)/r['task_path']
    for r in new:
        r.setdefault('goal',r.get('title') or r['instance_id'])
        r.setdefault('model_calls',0);r.setdefault('controls',{})
        if r['task_id'] in packages and (pkg(r)/'provenance.json').exists():
            r['provenance']=r['task_path']+'/provenance.json'
    pairs=audit(new,training,old,root,pkg)
    assert not any(side=='train' for x in pairs for side,_ in x['same_repository_leaf'])
    write(cfg/'overlap-review.json',pairs)
    write(cfg/'combined-index.json',dict(task_count=300,tasks=rows))
    write(cfg/'final-manifest.json',dict(task_count=200,tasks=fingerprints))
    write(cfg/'selection.json',{'old_count':100,'replaced':len(originals),'retained':len(selected_prior),'retained_ids':sorted(prior_by_id),'not_selected':reject+[[r['benchmark'],r['instance_id'],'above available seats'] for pool in pools.values() for r in pool]})
    stats={k:{f:group_counts(v,f) for f in ('benchmark','task_form','difficulty')} for k,v in [('old100',old),('prior_added200',prior),('new200',new),('all300',rows)]}
    write(cfg/'distribution.json',stats)
    write(cfg/'verified-final.json',dict(harbor=version('harbor'),harbor_task_parses=200,frozen_task_files=base['old_files'],unique_instances=300,cloud_train_tasks=1000,new_train_repository_matches=0,runtime_trials=0,training_runs=0))
    header=['# 多来源 300 题总表','','冻结的 T01–T100 沿用原记录。T101–T300 为本版本编号，跨版本请用题目实例 ID 对照。','','| 编号 | 来源 | 仓库或家族 | 静态难度 | 题目 |','|---|---|---|---|---|']
    for r in rows:
        desc=r.get('goal') or r.get('title') or r['instance_id']
        header.append('| '+' | '.join([r['display_id'],r['benchmark'],clean_md(r['repository']),{'easy':'简单','medium':'中等','hard':'困难'}.get(r['difficulty'],r['difficulty']),f'[{clean_md(desc)[:160]}](../../{r["task_path"]}/instruction.md)'])+' |')
    (docs/'table.md').write_text('\n'.join(header)+'\n')
    print(json.dumps(stats['new200'],ensure_ascii=False))
if __name__=='__main__':main()
