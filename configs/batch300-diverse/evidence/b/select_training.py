#!/usr/bin/env python3
"""Index eligible training tasks from held-out repository families."""
import collections
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess

from build import ROOT, REF, PRO, CLOUD, RISK, clean_goal, patch_paths, read, repo_keys, sha, write

HERE=Path(__file__).resolve().parent
WORK=HERE.parent
EVO_GOALS={
  0:'Add Conan lockfile requirement removal and extend build-environment handling',
  2:'Add Dask backend dispatch for dataframe/array IO and handle array edge cases',
  4:'Update Dask array and dataframe behavior and remove unsupported reduction options',
  5:'Make Dask CLI entry-point loading resilient and preserve input dataframe immutability',
  6:'Add Dask cgroup-v2 CPU detection and fix CSV exclusive create/append modes',
  7:'Restore Dask configuration overrides and repair one-dimensional array reductions',
  8:'Upgrade Dask compatibility for pandas 2.2 and SciPy 1.12',
  9:'Repair Dask dataframe query planning and groupby value counts',
  10:'Fix DVC stage checksum when the working directory is implicit',
  11:'Improve formatting of multi-line DVC metrics output and tag behavior',
  12:'Allow DVC checkout and removal to cope with dangling symbolic links',
  20:'Add the missing trailing newline in Markdown DVC metric diffs',
  21:'Preserve false-valued configuration parameters in DVC lock data',
  24:'Add revision selection and update comparison behavior in DVC plots',
  26:'Handle untracked targets in the DVC params_show API',
  28:'Continue multi-stage DVC reproduction and retain cache-pull gating',
  31:'Extend DVC Hydra composition and validate module-directory configuration',
  33:'Avoid unnecessary changes to write protection for external DVC outputs',
  36:'Repair the Modin sort_values cache behavior',
  37:'Update Modin Unidist and pandas groupby compatibility',
  38:'Pin the supported NumPy version and align Modin groupby semantics',
}
NODE_EXTRA={'00c70ce7','1ea9481a','2657804c','8168c6c4','b1f9ad55','be43cd25'}


def immutable_revision(checkout):
    return subprocess.check_output(['git','-C',str(checkout),'rev-parse','HEAD'],text=True).strip()


def plain_list(x):
    if not isinstance(x,str): return x
    try:return json.loads(x)
    except json.JSONDecodeError:
        import ast
        return ast.literal_eval(x)


def training_nodebb(known):
    chosen={r['instance_id']:r for r in known}
    indexed={r['instance_id']:r for r in read(HERE/'train-reserve.json') if r['benchmark']=='SWE-bench Pro V2'}
    chosen.update({k:None for k in indexed if k.split('-')[1][:8] in NODE_EXTRA})
    revision=immutable_revision(PRO.parent)
    publisher=dict((line.split()[1],line.split()[0]) for line in (PRO/'SHA256SUMS').read_text().splitlines() if line)
    hard51=set((PRO/'hard51_ids.txt').read_text().split())
    for ident,trace in sorted(chosen.items()):
        base=PRO/'tasks'/ident
        items=('instruction.md','task.toml','environment/Dockerfile','tests/config.json','tests/test_patch.patch',
               'tests/test.sh','tests/parser.py','tests/run_script.sh','solution/gold_patch.diff')
        hashes={name:sha((base/name).read_bytes()) for name in items}
        if any(value!=publisher[f'tasks/{ident}/{name}'] for name,value in hashes.items()):
            raise ValueError('NodeBB source manifest mismatch')
        cfg=read(base/'tests/config.json');f=len(plain_list(cfg['fail_to_pass']));p=len(plain_list(cfg['pass_to_pass']))
        gold=(base/'solution/gold_patch.diff').read_text();count=len(patch_paths(gold));changed=sum(
            l.startswith(('+','-')) and not l.startswith(('+++','---')) for l in gold.splitlines())
        level='hard' if ident in hard51 or count>=5 or changed>300 else 'easy' if count<=2 and changed<=35 else 'medium'
        goal=clean_goal((base/'instruction.md').read_text());url=f'https://github.com/scaleapi/SWE-bench_Pro-os/tree/{revision}/v2/tasks/{ident}'
        row={'task_id':ident,'instance_id':ident,'benchmark':'SWE-bench Pro V2','repository':'NodeBB/NodeBB',
             'repository_family':'nodebb/nodebb','task_form':'repository_change','goal':goal,'difficulty':level,
             'difficulty_confidence':'medium','difficulty_basis':{'patch_file_count':count,'patch_lines':changed,
                 'publisher_hard51':ident in hard51,'F2P':f,'P2P':p},'stable_uri':url,
             'source':{'revision':revision,'path':f'v2/tasks/{ident}','file_sha256':hashes},
             'upstream_reference_status':'packaged V2 oracle and verifier; upstream release gate only',
             'source_material_status':'official_task_available','trajectory_status':'published_success' if trace else 'not_found',
             'grading_status':'upstream_trajectory_reward_available' if trace else 'not_run',
             'candidate_role':'training','local_execution':'not_run'}
        if trace:
            if trace['task_prompt_sha256']!=hashes['instruction.md'] or trace['reward']!=1:
                raise ValueError('NodeBB trajectory source mismatch')
            row['trajectory']={k:trace[k] for k in ('trace_url','trace_sha256','grader_revision','reward','grade_evidence')}
        yield row


def training_evo():
    index=ROOT/'configs/batch50/source-rows.json.gz'
    author=REF/'SWE-EVO';revision=immutable_revision(author)
    arrow=author/'hf_out/hf_dataset/test/data-00000-of-00001.arrow'
    arrow_hash=sha(arrow.read_bytes())
    records=json.load(gzip.open(index))['evo']
    for i, goal in EVO_GOALS.items():
        item=records[i];ident=item['instance_id'];repo=item['repo']
        assert repo in {'dask/dask','iterative/dvc','modin-project/modin','conan-io/conan'}
        fields=('problem_statement','patch','test_patch');hashes={k:sha(item[k]) for k in fields}
        assert all(item[k].strip() for k in fields) and item['FAIL_TO_PASS'] and item['PASS_TO_PASS']
        assert not RISK.search(goal)
        edited=sum(l.startswith(('+','-')) and not l.startswith(('+++','---')) for l in item['patch'].splitlines())
        count=len(patch_paths(item['patch']))
        level='easy' if count<=2 and edited<=28 else 'hard' if count>=10 or edited>350 else 'medium'
        yield {'task_id':ident,'instance_id':ident,'benchmark':'SWE-EVO','repository':repo,'repository_family':repo,
               'task_form':'repository_evolution','difficulty':level,'difficulty_confidence':'low','goal':goal,
               'difficulty_basis':{'patch_file_count':count,'patch_lines':edited,'F2P':len(item['FAIL_TO_PASS']),
                                   'P2P':len(item['PASS_TO_PASS']),'method':'official scoped patch and selected tests'},
               'stable_uri':f"https://github.com/{repo}/compare/{item['base_commit']}...{item['end_version_commit']}",
               'source':{'benchmark_repository':'https://github.com/SWE-EVO/SWE-EVO','benchmark_revision':revision,
                         'author_split':'test','author_arrow_sha256':arrow_hash,'row_index':i,
                         'base_commit':item['base_commit'],'end_commit':item['end_version_commit'],
                         'author_image_reference':item['image'],'field_sha256':hashes,
                         'test_ids_sha256':sha(json.dumps([item['FAIL_TO_PASS'],item['PASS_TO_PASS']],sort_keys=True)),
                         'original_pytest_command':item['test_cmds'],'original_result_parser':item['log_parser']},
               'source_material_status':'official_task_available','trajectory_status':'not_found',
               'grading_status':'not_run','upstream_reference_status':'author release patch and independent test patch',
               'candidate_role':'training','local_execution':'not_run'}


def main():
    index=read(HERE/'index.json')
    for row in index:
        if row['benchmark']=='SWE-EVO' and row['source']['repository']!='SWE-EVO/SWE-EVO':
            row['source']['repository']='SWE-EVO/SWE-EVO'
            write(HERE/'tasks'/row['task_id']/'provenance.json',row)
    write(HERE/'index.json',index)
    known=read(WORK/'training/trajectory-audit.json')['accepted']
    test=[r for p in WORK.glob('*/index.json') for r in read(p)]
    test+=read(ROOT/'configs/batch100/combined-index.json')['tasks']
    test_families=set().union(*(repo_keys(r['repository']) for r in test if r.get('repository')))
    test_instances={r['instance_id'] for r in test if 'instance_id' in r}
    cloud=[json.loads(line) for p in sorted(CLOUD.glob('batch-??.jsonl')) for line in p.read_text().splitlines()]
    cloud_ids={r['task_id'] for r in cloud};assert len(cloud_ids)==1000
    training=list(training_nodebb(known))+list(training_evo())
    assert len({r['instance_id'] for r in training})==len(training)
    assert all(r['instance_id'] not in test_instances|cloud_ids and not (repo_keys(r['repository'])&test_families)
               for r in training)
    write(HERE/'train-selected.json',training)
    proof={'task_count':len(training),'trajectory_count':sum('trajectory' in r for r in training),
           'source_counts':dict(collections.Counter(r['benchmark'] for r in training)),
           'repository_counts':dict(collections.Counter(r['repository'] for r in training)),
           'longcli': 'No remaining independent viable repository family with complete trustworthy scoring inputs',
           'runtime_executed':0,'test_family_rows_checked':len(test),'cross_split_family_collisions':0}
    write(HERE/'train-selected-audit.json',proof)
    print(proof)


if __name__=='__main__':main()
