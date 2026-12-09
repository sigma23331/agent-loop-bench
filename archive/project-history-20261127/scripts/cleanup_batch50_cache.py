"""Prune only newly-created cache records attributable to batch50's unique build steps."""
import json,subprocess,shutil,datetime
from pathlib import Path
R=Path(__file__).resolve().parents[1];C=R/'configs/batch50'
start=json.loads((C/'policy.json').read_text())['created_at'][:19].replace('T',' ')
allrows=[json.loads(x) for x in subprocess.check_output(['docker','buildx','du','--format','json'],timeout=90).decode().splitlines()]
new={x['ID']:x for x in allrows if x['CreatedAt'][:19]>=start}
tokens=['/tmp/sanitize.py','/tmp/target-modules.json','/tmp/overlay.tar.gz','/tmp/delete.json','rm -rf /tests /solution /root/.cache && mkdir -p /tmp/home && chown -R 1000:1000 /app /tmp/home']
seeds={k for k,x in new.items() if any(t in x.get('Description','') for t in tokens)};owned=set(seeds)
# Link new ancestors/descendants to unique batch50 steps; never cross pre-batch records.
while True:
 old=len(owned)
 for k,x in new.items():
  ps=set(x.get('Parents') or [])
  if k in owned:owned.update(ps & new.keys())
  elif ps & owned:owned.add(k)
 if len(owned)==old:break
ids=sorted(k for k in owned if new[k].get('Reclaimable'))
if not ids:print('NO ATTRIBUTABLE RECLAIMABLE CACHE');raise SystemExit(0)
expr='id~=^('+ '|'.join(ids)+')$';before=[json.loads(x) for x in subprocess.check_output(['docker','buildx','du','--format','json','--filter',expr],timeout=90).decode().splitlines()]
assert {x['ID'] for x in before}<=set(ids)
assert all(x['CreatedAt'][:19]>=start for x in before)
free=shutil.disk_usage(R).free
result=subprocess.run(['docker','buildx','prune','--force','--filter',expr,'--timeout','90s'],capture_output=True,text=True,timeout=120)
report={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'seed_count':len(seeds),'selected_ids':ids,'selection_proof':'New records connected by cache parent relationships to batch50 unique sanitizer/overlay/target-isolation steps; earlier cache excluded.','matched_before':len(before),'exit_code':result.returncode,'stdout_tail':result.stdout[-3000:],'stderr':result.stderr[-1500:],'host_free_bytes_delta':shutil.disk_usage(R).free-free,'models_called':0}
p=C/'cache-cleanup-history.json';history=json.loads(p.read_text()) if p.exists() else [];history.append(report);p.write_text(json.dumps(history,ensure_ascii=False,indent=2)+'\n');print(json.dumps({k:report[k] for k in ['seed_count','matched_before','exit_code','stdout_tail','stderr','host_free_bytes_delta']},ensure_ascii=False))
