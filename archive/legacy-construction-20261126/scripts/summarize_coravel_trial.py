#!/usr/bin/env python3
"""Extract raw trial facts without inferring business repairs from tool counts."""
import argparse
from collections import Counter
from datetime import datetime
import gzip
import json
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('directory', type=Path)
a = p.parse_args(); root = a.directory
case = json.loads((root / 'case.json').read_text())
events = [json.loads(line) for line in (root / 'requests.jsonl').read_text().splitlines()]
paths = list(root.rglob('trajectory.json')) + list(root.rglob('trajectory.json.gz'))
trace = paths[0]
trajectory = json.loads(gzip.decompress(trace.read_bytes()) if trace.suffix == '.gz' else trace.read_bytes())
grade_path = next(root.rglob('verifier/result.json')); grade = json.loads(grade_path.read_text())
manifests = list(root.rglob('submission-manifest.json')) + list(root.rglob('submission-manifest.json.gz'))
manifest_path = manifests[0]
submission = json.loads(gzip.decompress(manifest_path.read_bytes()) if manifest_path.suffix == '.gz' else manifest_path.read_bytes())
tools = Counter(); timeline = []
for step in trajectory['steps']:
    if step['source'] != 'agent': continue
    calls = step.get('tool_calls', [])
    actions = []
    for call in calls:
        tools[call['function_name']] += 1
        args = call.get('arguments', {})
        actions.append({'tool_call_id': call['tool_call_id'], 'tool': call['function_name'],
                        'file_path': args.get('file_path'), 'description': args.get('description'),
                        'command_prefix': args.get('command', '')[:200]})
    timeline.append({'step_id': step['step_id'], 'timestamp': step.get('timestamp'), 'actions': actions})
forwarded = [e for e in events if e['event'] == 'forwarded' and e.get('generation')]
ftp = []
for suite in grade['ftp']:
    data = suite.get('scenarios', {})
    ftp.append({'suite': suite['suite'], 'build': suite['build'], 'exit_code': suite.get('exit_code'),
                'passed': sum(c['passed'] is True for c in data.get('cases', [])),
                'total': len(data.get('cases', [])),
                'failures': [c for c in data.get('cases', []) if c['passed'] is not True]})
summary = {'task_digest': case['preflight']['task_digest'], 'image_id': case['preflight']['image_id'],
           'budget': case['budget'], 'generations_forwarded': len(forwarded),
           'blocked_requests': sum(e['event'] == 'blocked' for e in events),
           'event_counts': dict(Counter(e['event'] for e in events)),
           'reward': int(next(root.rglob('verifier/reward.txt')).read_text()),
           'test_integrity': grade['test_integrity'],
           'p2p': grade['p2p'], 'ftp': ftp, 'tool_calls': dict(tools),
           'captured_changed_file_count': len(submission['changed']),
           'changed_source_files': [path for path in submission['changed'] if not any(part in ('bin', 'obj') for part in Path(path).parts)],
           'deleted_files': submission['deleted'],
           'native_metrics': trajectory.get('final_metrics'),
           'stop_reason': 'budget_exhausted' if len(forwarded) == 50 and any(e['event'] == 'blocked' for e in events) else 'completed_or_other',
           'timeline': timeline, 'grade_path': str(grade_path)}
(root / 'analysis.json').write_text(json.dumps(summary, indent=2))
print(json.dumps({k: summary[k] for k in ('generations_forwarded','reward','test_integrity','ftp','tool_calls','stop_reason')}, indent=2))
