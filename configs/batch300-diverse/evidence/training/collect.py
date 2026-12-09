"""Collect only upstream successful runs for held-out NodeBB tasks. No task execution."""
import concurrent.futures
import gzip
import hashlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(sys.argv[1])
OUT = Path(sys.argv[2])
OUT.mkdir(exist_ok=True, parents=True)
BASE = 'https://scaleapi-results.s3.amazonaws.com/'
REV = '66f92766bba642462d4bbe5479e83f91f9211862'
SHORT = '05f2236193 0c81642997 0f788b8eaa 397835a05a 4327a09d76 6489e9fd9e 6ea3b51f12 70b4a0e2ae 767973717b bad1564301 f083cd559d f48ed3658a'.split()

def get(url):
    return subprocess.check_output(['curl','-fsSL','--retry','2','--max-time','90',url])

def sha(data):
    return hashlib.sha256(data).hexdigest()

def inventory(run):
    q = urlencode({'list-type':'2','prefix':f'swe-bench-pro/{run}/traj/instance_NodeBB__NodeBB-'})
    tree = ET.fromstring(get(BASE+'?'+q))
    assert tree.findtext('{*}IsTruncated')=='false'
    return [(x.findtext('{*}Key'),int(x.findtext('{*}Size'))) for x in tree.findall('{*}Contents')]

tasks = {p.name:p for p in (ROOT/'v2/tasks').glob('*NodeBB*') if p.name.split('-')[1][:10] in SHORT}
scores = {p.parent.name:json.loads(p.read_bytes()) for p in (ROOT/'traj').glob('*/eval_results.json')}
eligible = {key:[] for key in tasks}
with concurrent.futures.ThreadPoolExecutor(5) as pool:
    for model, objects in zip(scores,pool.map(inventory,scores)):
        for key, size in objects:
            task = key.split('/')[-2]
            if task in tasks and key.endswith('.traj') and scores[model].get(task) is True:
                eligible[task].append((size,model,key))
inventory_file=OUT/'upstream-options.json'
inventory_file.write_text(json.dumps(eligible,indent=2))
if '--probe' in sys.argv:
    size,model,key=min(item for opts in eligible.values() for item in opts)
    raw=json.loads(get(BASE+key)); print(size,model,list(raw)); print({k:len(v) for k,v in raw.items() if hasattr(v,'__len__')}); print([list(m) for m in raw.get('trajectory',[])[:3]]); print([(m.get('role'),list(m)) for m in raw.get('history',[])[:5]])
    sys.exit()

def collect_entry(key):
    size, model, object_key = min(eligible[key])
    source_bytes = get(BASE+object_key)
    if len(source_bytes) != size:
        raise ValueError('incomplete trajectory')
    source = json.loads(source_bytes)
    messages = []
    pending = {}
    observed_calls = set()
    for m in source['history']:
        role = m.get('role')
        if role == 'user' and not messages:
            messages.append({'role':'user','content':m['content']})
        elif role == 'assistant':
            calls = []
            for call in m.get('tool_calls') or []:
                fun = call['function']
                if call['id'] in observed_calls:
                    raise ValueError('reused tool id')
                observed_calls.add(call['id'])
                calls.append({'id':call['id'],'type':'function','function':{'name':fun['name'],'arguments':fun['arguments']}})
            if calls:
                if pending: raise ValueError('unpaired before next assistant')
                pending={c['id']:c for c in calls}
                messages.append({'role':'assistant','tool_calls':calls})
        elif role == 'tool' and pending:
            ids=m.get('tool_call_ids') or []
            if len(ids)!=1 or ids[0] not in pending:
                raise ValueError('unpaired result')
            pending.pop(ids[0])
            messages.append({'role':'tool','tool_call_id':ids[0],'content':m['content']})
    if len(observed_calls)<3 or messages[0]['role']!='user' or pending:
        raise ValueError('no full trajectory')
    task=tasks[key]
    return {'instance_id':key,'benchmark':'SWE-bench Pro','repository':'NodeBB/NodeBB',
            'task_commit':REV,'packaged_task':'v2/tasks/'+key,'task_prompt_sha256':sha((task/'instruction.md').read_bytes()),
            'trace_url':BASE+object_key,'trace_sha256':sha(source_bytes),'trace_bytes':size,
            'grader_revision':'published original SWE-bench Pro run','reward':1,'rerun':False,
            'grade_evidence':f'https://github.com/scaleapi/SWE-bench_Pro-os/blob/{REV}/traj/{model}/eval_results.json',
            'tool_calls':len(observed_calls),'messages':messages}

records=[]
audits=[]
def attempt(key):
    try: return key,collect_entry(key),None
    except (ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        return key,None,str(error)
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    for key,row,error in pool.map(attempt,sorted(eligible)):
        if row: records.append(row)
        else: audits.append({'instance_id':key,'reason':error})
with gzip.open(OUT/'nodebb-sft.jsonl.gz','wt',encoding='utf-8') as f:
    for row in records:
        f.write(json.dumps(row,ensure_ascii=False)+'\n')
(OUT/'trajectory-audit.json').write_text(json.dumps({'accepted':[{k:v for k,v in r.items() if k!='messages'} for r in records],'skipped':audits},indent=2))
print('accepted',len(records),'skipped',audits)
