"""Independent post-score checks; never overwrite original scores."""
import json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import run_real_pilot as r

def passed_ids(p):
    return set(re.findall(r'^PASSED (.+)$',p.read_text(errors='replace'),re.M))if p.exists()else set()

def main():
    audits=[]
    for summary in sorted(r.SUITE.glob('*/summary.json')):
        run=summary.parent
        if not(run/'metadata.json').exists():continue
        meta=r.read_json(run/'metadata.json');s=r.read_json(summary)
        if meta.get('probe')or s['status']!='scored':continue
        ident=meta['task']['id'];original=r.SUITE/'preflight'/ident/'reference/verifier.txt'
        required=passed_ids(original);actual=passed_ids(run/'evaluation/verifier.txt');missing=required-actual
        isolation=r.read_json(run/'isolation.json')
        changes=r.read_json(run/'changes.json')if(run/'changes.json').exists()else[]
        config_changes=[c['path']for c in changes if Path(c['path']).name in ['conftest.py','pytest.ini','pyproject.toml','setup.cfg','tox.ini']]
        review={'reviewed_at':r.now(),'original_reward':s['reward'],
          'included_attempts_within_budget':0<s['request_attempts']<=meta['budget'],
          'post_freeze_write_blocked':s.get('post_freeze_write_blocked')is True,
          'offline_nonroot_readonly_container':isolation['network']=='none'and isolation['user']=='1000:1000'and isolation['read_only_root'],
          'reference_passed_test_ids':len(required),'candidate_passed_test_ids':len(actual),
          'missing_reference_passed_ids':len(missing),'missing_examples':sorted(missing)[:12],
          'successful_score_has_all_reference_passed_ids':not missing if s['reward']==1 else None,
          'candidate_test_configuration_changes':config_changes,
          'score_consistent_with_log':bool(required)and(not missing if s['reward']==1 else True),
          'note':'Exact original passed test IDs are checked for successful scores; test configuration changes are flagged for review. Original scores remain unchanged.'}
        review['passed']=all(review[k]for k in ['included_attempts_within_budget','post_freeze_write_blocked','offline_nonroot_readonly_container','score_consistent_with_log'])
        r.write_json(run/'validation-review.json',review);audits.append({'run':run.name,**review})
    r.write_json(r.SUITE/'validation-summary.json',audits)
    print('Reviewed',len(audits),'runs;',sum(not a['passed']for a in audits),'inconsistencies')
if __name__=='__main__':main()
