"""Preflight/fingerprint guard for the frozen real-pilot runner."""
import argparse,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import run_real_pilot as r

def validate_case(case,*,check_image=True):
    if not(case.get('preflight')or{}).get('passed'):raise ValueError('Initial/reference controls have not passed')
    for filename,key in [('starter.tar.gz','starter_sha256'),('trusted.tar.gz','trusted_sha256')]:
        p=r.CACHE/case['id']/filename
        if not p.is_file():raise ValueError('Missing prepared task material: '+str(p)+'; prepare and preflight again')
        if r.sha(p)!=case[key]:raise ValueError('Prepared task content changed: '+filename)
    p=Path(case['prompt_source'])
    if r.sha(p)!=case['prompt_sha256']:raise ValueError('Original prompt changed since preflight')
    if check_image and r.image_info(case['image_id'])['id']!=case['image_id']:raise ValueError('Runtime image mismatch')
    return True

def run_checked(ident,provider='gpt',*,repeat=False,budget=50):
    quality_file=r.ROOT/'configs/experiments/task-quality-20261126.json'
    quality=r.read_json(quality_file).get(ident,{})if quality_file.exists()else{}
    if quality.get('blocked_for_new_model_trials'):raise ValueError('Task scope review required before more model spending: '+quality['quality_note'])
    case=r.task(ident);validate_case(case)
    records=[]
    for p in r.SUITE.glob('*/metadata.json'):
        m=r.read_json(p)
        if m.get('probe'):continue
        s=p.parent/'summary.json'
        records.append((m,r.read_json(s)if s.exists()else{}))
    valid=[m for m,s in records if s.get('status')=='scored'and m['provider']==provider]
    if not repeat and any(m['task']['id']==ident for m in valid):raise ValueError('Task already has a primary trial; pass --repeat for a deliberate fresh trial')
    distinct={m['task']['id']for m,s in records if m['provider']=='gpt'}
    if provider=='gpt'and ident not in distinct and len(distinct)>=r.read_json(r.CONFIG)['max_gpt_distinct_tasks']:raise ValueError('Distinct-task limit reached')
    if provider=='gpt':
        status=r.cmd(['codex','login','status'],check=False)
        if b'Logged in using ChatGPT'not in status.stdout+status.stderr:raise ValueError('ChatGPT subscription login required; do not fall back to paid OpenAI API')
    return r.run_trial(ident,provider,budget=budget)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--task',required=True)
    p.add_argument('--provider',choices=['gpt','deepseek'],default='gpt');p.add_argument('--repeat',action='store_true')
    p.add_argument('--check-only',action='store_true');a=p.parse_args()
    if a.check_only:
        validate_case(r.task(a.task));print('Fingerprints and preflight OK; no model call');return
    run_checked(a.task,a.provider,repeat=a.repeat)
if __name__=='__main__':main()
