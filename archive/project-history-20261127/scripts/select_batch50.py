"""Select a reproducible 10/25/15 cohort from evidence-qualified runnable candidates."""
import collections,gzip,hashlib,json,sys
from pathlib import Path
R=Path(__file__).resolve().parents[1];C=R/'configs/batch50';sys.path.insert(0,str(R));from scripts import batch50_native as b
SOURCES=['NL2RepoBench','FeatureBench V1.1','SWE-EVO','LongCLI-Bench','SWE-bench Pro V2'];TARGET={'easy':10,'medium':25,'hard':15}

def quality(rows,domains):
 bc=collections.Counter(x['benchmark'] for x in rows);dc=collections.Counter(domains[x['task_id']]['category_ids'][0] for x in rows);fc=collections.Counter(domains[x['task_id']]['repository_family'] for x in rows)
 return (sum(bc[s]==0 for s in SOURCES),10-len(dc),sum(max(0,n-5)**2 for n in fc.values()),sum((bc[s]-10)**2 for s in SOURCES),sum(n*n for n in dc.values()),sum(n*n for n in fc.values()))

def main():
 ledger=b.read(C/'candidate-ledger.json');domains={x['task_id']:x for x in b.read(C/'domain-annotations.json')};pool=[x for x in ledger if x['eligible'] and x['difficulty'] in TARGET and x['task_id'] in domains]
 counts=collections.Counter(x['difficulty'] for x in pool);target=dict(TARGET)
 if counts['easy']<10:raise RuntimeError('Not enough evidence-qualified easy candidates')
 if counts['hard']<15:target['medium']+=15-counts['hard'];target['hard']=counts['hard']
 if any(counts[k]<v for k,v in target.items()):raise RuntimeError('Insufficient stratified candidates '+str(counts))
 chosen=[]
 for tier in ['easy','hard','medium']:
  remain=[x for x in pool if x['difficulty']==tier]
  for _ in range(target[tier]):
   bc=collections.Counter(x['benchmark'] for x in chosen);dc=collections.Counter(domains[x['task_id']]['category_ids'][0] for x in chosen);fc=collections.Counter(domains[x['task_id']]['repository_family'] for x in chosen)
   candidate=min(remain,key=lambda x:(bc[x['benchmark']],dc[domains[x['task_id']]['category_ids'][0]],fc[domains[x['task_id']]['repository_family']],x['selection_hash']));chosen.append(candidate);remain.remove(candidate)
 # Joint quota-preserving exchanges improve source/domain/family balance.
 while True:
  current=quality(chosen,domains);best=None;best_score=current;selected={x['task_id'] for x in chosen}
  for i,a in enumerate(chosen):
   for z in pool:
    if z['task_id'] in selected or z['difficulty']!=a['difficulty']:continue
    trial=chosen[:i]+[z]+chosen[i+1:];score=quality(trial,domains)
    if score<best_score:best_score=score;best=(i,z)
  if best is None:break
  chosen[best[0]]=best[1]
 chosen.sort(key=lambda x:({'easy':0,'medium':1,'hard':2}[x['difficulty']],x['benchmark'],x['selection_hash']))
 assert len(chosen)==50 and len({x['task_id'] for x in chosen})==50
 assert set(x['benchmark'] for x in chosen)==set(SOURCES)
 assert collections.Counter(x['difficulty'] for x in chosen)==target
 for i,x in enumerate(chosen,1):x.update(display_id='T'+str(i).zfill(2),**domains[x['task_id']],model_calibration='not_run',selection_status='selected')
 selected={x['task_id'] for x in chosen}
 for x in ledger:x['selection_status']='selected' if x['task_id'] in selected else 'qualified_reserve' if x['eligible'] else 'deferred_preflight'
 report={'schema_version':1,'batch_id':'20261126-static50','created_at':b.now(),'target_count_after_preflight':50,'difficulty_target':TARGET,'difficulty_actual':dict(collections.Counter(x['difficulty'] for x in chosen)),'source_counts':dict(collections.Counter(x['benchmark'] for x in chosen)),'reference_available_count':sum(x['reference_available'] for x in chosen),'reference_unavailable_count':sum(not x['reference_available'] for x in chosen),'static_difficulty_policy':'static-scope-v2','model_calls':0,'difficulty_empirically_calibrated':False,'selection_method':'Runnability/cost-first candidate acquisition; fixed source/difficulty stratification and deterministic coverage/family balancing; seed20261126 hash tie-break. Not a representative random sample of source benchmarks.','prepared_count':len(ledger),'qualified_count':sum(x['eligible'] for x in ledger),'selected':chosen}
 b.write(C/'selection.json',report);b.write(C/'candidate-ledger.json',ledger);print(json.dumps({k:v for k,v in report.items() if k!='selected'},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
