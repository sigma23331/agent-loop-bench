"""Read-only verification of retained pilot artifacts; never calls a model."""
import csv,hashlib,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import run_real_pilot as r

def main():
    trials=[]
    for p in sorted(r.SUITE.glob('*/metadata.json')):
        trials.append((p.parent,r.read_json(p),r.read_json(p.parent/'summary.json')))
    g=[x for x in trials if x[1]['provider']=='gpt'and not x[1].get('probe')]
    d=[x for x in trials if x[1]['provider']=='deepseek'and not x[1].get('probe')]
    valid=[x for x in trials if not x[1].get('probe')and x[2]['status']=='scored']
    vg=[x for x in g if x[2]['status']=='scored']
    assert len(g)==15 and len(vg)==14 and len(d)==3 and len(valid)==17
    counts=Counter(m['task']['id']for _,m,_ in vg)
    assert len(counts)==9 and sum(n-1 for n in counts.values())==5
    assert len({m['task']['benchmark']for _,m,_ in d})==3
    assert {m['model']for _,m,_ in vg}=={'gpt-6.1-sol'}
    assert {m['reasoning_effort']for _,m,_ in vg}=={'medium'}
    assert {m['runner_sha256']for _,m,_ in valid}=={r.sha(r.SELF)}
    for run,m,s in valid:
        score=r.read_json(run/'evaluation/score.json');review=r.read_json(run/'validation-review.json')
        assert s['reward']==score['reward']and s['reward']in(0,1)
        assert m['budget']==50 and 0<s['request_attempts']<=50
        assert s['post_freeze_write_blocked']and review['passed']
        state=r.read_json(run/'state.json');assert state['frozen']and state['gate_closed']
        assert m['task']['preflight']['initial_reward']==0 and m['task']['preflight']['reference_reward']==1
        assert not any((run/n).exists()for n in ['raw-events.jsonl','raw-stderr.txt','prompt.txt','submission.tar.gz'])
        manifest=r.read_json(run/'submission-manifest.json')
        for change in r.read_json(run/'changes.json'):
            if change['kind']=='deleted':assert change['path']not in manifest
            else:
                p=run/'changes'/change['path'];assert r.sha(p)==change['after_sha256']==manifest[change['path']]
        if m['provider']=='deepseek':
            assert s['forwarded_generations']==s['request_attempts']<=50
            mate=next(gm for _,gm,_ in vg if gm['task']['id']==m['task']['id'])
            for k in ['prompt_sha256','starter_sha256','trusted_sha256','image_id','tests']:
                assert m['task'][k]==mate['task'][k],(m['task']['id'],k)
    for path in ['diagnostics/feature-sympy-smtlib-scope/summary.json','diagnostics/feature-fastapi-scope/summary.json']:
        s=r.read_json(r.SUITE/path);assert s['model_calls']==0 and s['original_reward_unchanged'if'original_reward_unchanged'in s else'original_score_unchanged']==0
    integrity=r.read_json(r.SUITE/'diagnostics/featurebench-integrity.json');assert integrity['matches_official']
    with(r.SUITE/'results.csv').open(encoding='utf-8-sig',newline='')as f:csvrows=list(csv.DictReader(f))
    assert len(csvrows)==len(trials)==20
    assert {x['运行编号']for x in csvrows}=={run.name for run,_,_ in trials}
    with(r.SUITE/'task-screening.csv').open(encoding='utf-8-sig',newline='')as f:tasks=list(csv.DictReader(f))
    assert len(tasks)==9 and all(t['论文'].startswith('https://')and t['代码'].startswith('https://')and t['数据集或原题入口'].startswith('https://')for t in tasks)
    report={'passed':True,'checked_at':r.now(),'valid_gpt_trials':14,'gpt_infrastructure_invalid':1,
       'valid_deepseek_trials':3,'distinct_gpt_tasks':9,'gpt_repeats':5,'small_budget_probes':2,
       'all_budgets_frozen_submissions_scores_and_paired_inputs_checked':True,
       'all_retained_changed_files_match_frozen_manifest':True,'csv_rows_match_runs':True,
       'diagnostic_successes_excluded_from_model_scores':True,'model_calls_in_this_verification':0}
    r.write_json(r.SUITE/'verification.json',report);print(report)
if __name__=='__main__':main()
