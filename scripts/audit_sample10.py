"""Check launch counts, freeze records, submission deltas and native verifier rewards."""
import ast
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'runs/20261127-sample10'
PLAN = ROOT/'configs/experiments/batch50-sample10-execution-20261127.json'


def read(path):
    if path.exists():
        return json.loads(path.read_text())
    with gzip.open(str(path)+'.gz','rt') as stream:
        return json.load(stream)


def check_case(row):
    dest = OUT/'model'/row['display_id']
    summary = read(dest/'summary.json')
    controller = summary['controller']
    requests = [json.loads(line) for line in (dest/'controller/requests.jsonl').read_text().splitlines()]
    admitted = [e for e in requests if e['event'] == 'forwarded' and e['generation']]
    attempts = len(admitted)
    assert [e['generation_index'] for e in admitted] == list(range(1, attempts+1))
    assert attempts == controller['request_attempts'] == controller['model_calls'] <= 50
    assert controller['post_freeze_write_blocked'] and summary['lifecycle']['separate_verification']
    frozen = read(dest/'controller/submission-manifest.json')
    assert hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest() == summary['submission_sha256']
    changes = read(dest/'changes.json')
    omission_file = dest/'omitted-cache-paths.json'
    omitted = set(read(omission_file)) if omission_file.exists() else set()
    assert all(k.split('/')[0] in {'.mypy_cache','.ruff_cache'} for k in omitted)
    assert all(changes[k]['after'] == frozen[k] for k in omitted)
    with tarfile.open(dest/'changed-files.tar.gz') as tar:
        assert {m.name for m in tar} == {k for k,v in changes.items() if v['after'] is not None and k not in omitted}
        for m in tar.getmembers():
            digest = 'link:'+m.linkname if m.issym() else hashlib.sha256(tar.extractfile(m).read()).hexdigest()
            assert digest == changes[m.name]['after'] == frozen[m.name]
    trial = ROOT/summary['trial_result']
    verifier = trial.parent/'verifier'
    score = float((verifier/'reward.txt').read_text())
    assert score == summary['reward'] == read(trial)['verifier_result']['rewards']['reward']
    info = dict(id=row['display_id'],task=row['task_id'],instance=row['instance_id'],prompt_sha256=row['original_prompt_sha256'],
                source_revision=row['source_version'],model=admitted[0]['model'],harness=controller['controller_version'],
                harbor=summary['harbor_version'],attempts=attempts,identical_retries=sum(e['identical_attempt']>1 for e in admitted),
                stop=controller['freeze_reason'],reward=score,submission_sha256=summary['submission_sha256'],
                changed_files=len(changes),verifier=str(verifier.relative_to(ROOT)))
    if (verifier/'score.json').exists():
        raw=read(verifier/'score.json')
        assert raw['reward']==score
        info.update({k:raw[k] for k in ['passed','errors','failures','skipped','install_exit_code','ok_points','p2p_exit_code','official_evo_resolution'] if k in raw})
        info['failed_cases']=[e for e in raw.get('test_cases',[]) if e['status'] in ('failed','error')]
        if 'ok_points' in raw:
            text = (verifier/'ok.txt').read_text(errors='replace')
            info['ok_summary'] = text.partition('Point breakdown')[2].partition('Score:')[0].strip().splitlines()
    else:
        config=read(ROOT/row['task_path']/'tests/config.json')
        required=set(ast.literal_eval(config['fail_to_pass'])+ast.literal_eval(config['pass_to_pass']))
        if not (verifier/'output.json').exists():
            message = (verifier/'test-stdout.txt').read_text(errors='replace')
            assert score == 0 and 'ERROR: Failed to apply test patch' in message
            info.update(required=len(required), passed=None, failed_cases=None,
                        assessment='unscored_test_patch_failed')
            return info
        cases=read(verifier/'output.json')['tests']
        passed={c['name'] for c in cases if c['status']=='PASSED'}
        info.update(required=len(required),passed=len(required & passed),failed_cases=sorted(required-passed))
        assert (not info['failed_cases'])==bool(score)
    return info


def main():
    rows=read(PLAN)['tasks']
    assert len(rows)==len(set(r['task_id'] for r in rows))==10
    starts=list(OUT.glob('model/*/start.json'))
    assert len(starts)==10
    results=[check_case(r) for r in rows]
    report=dict(paid_starts=len(starts),total_attempts=sum(r['attempts'] for r in results),
                passes=sum(bool(r['reward']) for r in results),stops=dict(Counter(r['stop'] for r in results)),
                results=results)
    (OUT/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(report['paid_starts'],report['total_attempts'],report['passes'],report['stops'])


if __name__=='__main__':
    main()
