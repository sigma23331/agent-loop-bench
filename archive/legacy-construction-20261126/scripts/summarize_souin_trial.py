#!/usr/bin/env python3
"""Extract factual budget, submission, tests and tool-use evidence from one trial."""
import argparse,json,collections,gzip
from pathlib import Path
from datetime import datetime
p=argparse.ArgumentParser();p.add_argument('directory',type=Path);a=p.parse_args();root=a.directory
case=json.load(open(root/'case.json'));events=[json.loads(l) for l in (root/'requests.jsonl').read_text().splitlines()]
traces=list(root.rglob('trajectory.json'));trace=traces[0] if traces else next(root.rglob('trajectory.json.gz'));trajectory=json.load(gzip.open(trace,'rt') if trace.suffix=='.gz' else open(trace));grade_path=next(root.rglob('verifier/result.json'));grade=json.load(open(grade_path))
submission=json.load(open(next(root.rglob('submission-manifest.json'))))
forwarded=[e for e in events if e['event']=='forwarded' and e.get('generation')]
tools=collections.Counter();timeline=[]
for step in trajectory['steps']:
 if step['source']!='agent' or not step.get('tool_calls'):continue
 actions=[]
 for call in step['tool_calls']:
  name=call['function_name'];tools[name]+=1;args=call.get('arguments',{})
  actions.append({'tool':name,'file_path':args.get('file_path'),'command':args.get('command'),'description':args.get('description')})
 timeline.append({'step_id':step['step_id'],'timestamp':step['timestamp'],'actions':actions})
def timeof(value):return datetime.fromisoformat(value.replace('Z','+00:00'))
start=next(e for e in events if e['event']=='container_image_verified')['time'];verification=next(e for e in events if e['event']=='verification_start')['time']
summary={'budget':case['budget'],'task_digest':case['preflight']['task_digest'],'image_id':case['preflight']['image_id'],'generations_forwarded':len(forwarded),'blocked_requests':sum(e['event']=='blocked' for e in events),'event_counts':dict(collections.Counter(e['event'] for e in events)),'stop_reason':'budget_exhausted' if len(forwarded)==case['budget'] and any(e['event']=='blocked' for e in events) else 'completed_or_other','agent_phase_seconds_imagecheck_to_verification':round((timeof(verification)-timeof(start)).total_seconds(),3),'trial':json.load(open(root/'run.json')),'reward':int(next(root.rglob('verifier/reward.txt')).read_text()),'p2p_passed_events':sum(t['passed'] for t in grade['p2p']),'p2p_failed_events':sum(t['failed'] for t in grade['p2p']),'p2p_bad_modules':[t for t in grade['p2p'] if t['exit_code']],'test_integrity':grade['test_integrity'],'ftp_passed':grade['ftp']['passed'] if grade['ftp'] else None,'ftp_total':grade['ftp']['total'] if grade['ftp'] else None,'ftp_failures':[c for c in grade['ftp']['cases'] if not c['pass']] if grade['ftp'] else [],'changed_files':list(submission['changed']),'deleted_files':submission['deleted'],'tool_calls':dict(tools),'native_metrics':trajectory['final_metrics'],'timeline':timeline,'grade_path':str(grade_path)}
(root/'analysis.json').write_text(json.dumps(summary,indent=2))
print(json.dumps({k:v for k,v in summary.items() if k not in ('timeline','ftp_failures','native_metrics')},indent=2))
