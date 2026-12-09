"""Evidence-based batch50 candidate ledger; static tiers never use model scores."""
import collections,gzip,json,re,sys
from pathlib import Path
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R));from scripts import batch50_native as b

def textlog(root):
 out=[]
 for p in root.rglob('pytest.txt*'):
  out.append(gzip.open(p,'rt').read() if p.suffix=='.gz' else p.read_text())
 return '\n'.join(out)
def latest_controls(task):
 root=b.OUT/task.name;choices=[(0,root)]
 for p in root.glob('attempt-*'):
  if p.is_dir() and p.name.split('-')[-1].isdigit():choices.append((int(p.name.split('-')[-1]),p))
 for n,p in sorted(choices,reverse=True):
  if (p/'oracle').exists() or (p/'nop').exists():return n,p
 return None,None

def inspect_task(task):
 prov=b.read(task/'provenance.json');case=b.read(task/'preflight-case.json');n,controlroot=latest_controls(task)
 row={'task_id':task.name,'benchmark':prov['benchmark'],'instance_id':prov['instance_id'],'task_path':str(task.relative_to(R)),'reference_available':case['reference_available'],'reference_kind':prov['reference_kind'],'attempt':n,'preflight_status':'pending','eligible':False,'reasons':[],'model_calls':0}
 if controlroot is None:return row
 modes=['oracle','nop'] if case['reference_available'] else ['nop'];summaries={mode:b.read(controlroot/mode/'summary.json') for mode in modes if (controlroot/mode/'summary.json').exists()};row['controls']={m:{'summary':str((controlroot/m/'summary.json').relative_to(R)),'reward':s.get('reward_value'),'status':s.get('status')} for m,s in summaries.items()}
 if len(summaries)!=len(modes):row['reasons'].append('Controls incomplete');return row
 for mode,s in summaries.items():
  a=s.get('lifecycle',{});sc=s.get('score',{})
  if s.get('status')!='completed' or not a.get('offline') or not a.get('hidden_tests_and_solution_absent') or not a.get('separate_verifier_after_agent_stopped'):row['reasons'].append(mode+': native lifecycle/runner failure')
  if case['kind']!='official-pro' and sc.get('status')!='scored':row['reasons'].append(mode+': verifier did not produce a scored result')
  if mode=='oracle' and s.get('reward_value')!=1:row['reasons'].append('Reference did not pass')
  if mode=='nop' and s.get('reward_value')!=0:row['reasons'].append('Unchanged starter unexpectedly passes')
 if case['kind']=='longcli':
  sc=summaries['nop'].get('score',{})
  if sc.get('p2p_exit_code')!=0:row['reasons'].append('Original starter fails P2P regression/integrity checks')
  row['reference_status']='unavailable_not_synthesized'
 elif task.name.startswith('nl2-'):
  a=summaries['nop'].get('lifecycle',{})
  if not a.get('target_implementation_absent'):row['reasons'].append('Target-package absence not yet verified')
  log=textlog(controlroot/'nop');missing=set(re.findall(r"ModuleNotFoundError: No module named ['\"]([^'\"]+)",log));allowed=set(case.get('target_modules',[]));outside=sorted(x for x in missing if x.split('.')[0] not in allowed)
  if outside:row['reasons'].append('Missing non-target module(s): '+', '.join(outside))
  if 'ERROR: file or directory not found:' in log:row['reasons'].append('Original test path not found')
  row['reference_status']='unavailable_not_synthesized';row['expected_missing_target_modules']=sorted(missing)
 else:row['reference_status']='reference_passed' if summaries.get('oracle',{}).get('reward_value')==1 else 'reference_failed'
 row['eligible']=not row['reasons'];row['preflight_status']='runnable_candidate' if row['eligible'] else 'excluded_or_pending_correction';return row

def main():
 catalog=b.read(b.CFG/'catalogue.json');index={(x['benchmark'],x['instance_id']):x for x in catalog};rows=[]
 for task in sorted(b.TASKS.iterdir()):
  if not (task/'preflight-case.json').exists():continue
  row=inspect_task(task);meta=index.get((row['benchmark'],row['instance_id']),{});row.update({k:meta.get(k) for k in ['repository','task_form','difficulty','difficulty_confidence','metrics','selection_hash']});rows.append(row)
 b.write(b.CFG/'candidate-ledger.json',rows)
 print('PREPARED',len(rows),'ELIGIBLE',sum(x['eligible'] for x in rows));print('BY_SOURCE',dict(collections.Counter(x['benchmark'] for x in rows if x['eligible'])));print('BY_TIER',dict(collections.Counter(x['difficulty'] for x in rows if x['eligible'])))
 for row in rows:
  if row['reasons']:print('PENDING',row['task_id'],'; '.join(row['reasons']))
if __name__=='__main__':main()
