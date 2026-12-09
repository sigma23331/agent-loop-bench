"""Remove only completed batch50's newly-pulled per-task images; no global prune."""
import json,subprocess,shutil
from pathlib import Path
R=Path(__file__).resolve().parents[1];C=R/'configs/batch50';O=R/'runs/batch50-preflight'
def run(*args):return subprocess.run(args,capture_output=True,text=True)
before=json.loads((C/'storage-before.json').read_text());old={x['Repository']+':'+x['Tag'] for x in before['docker_images']};actions=[]
log=C/'resource-cleanup.json';prior=json.loads(log.read_text()) if log.exists() else []
for p in (R/'tasks/batch50').glob('*/preflight-case.json'):
 c=json.loads(p.read_text());tag=c['base_image'];modes=['oracle','nop'] if c['reference_available'] else ['nop']
 if tag in old or not tag.startswith(('ghcr.io/multimodal-art-projection/nl2repobench/','ghcr.io/scaleapi/swe-bench_pro-v2:')):continue
 if not all((O/c['id']/mode/'summary.json').exists() for mode in modes):continue
 if any(json.loads((O/c['id']/mode/'summary.json').read_text()).get('status') not in ['completed','infrastructure_error','runner_error'] for mode in modes):continue
 users=run('docker','ps','-aq','--filter','ancestor='+tag)
 if users.stdout.strip():continue
 inspect=run('docker','image','inspect',tag)
 if inspect.returncode:continue
 ident=json.loads(inspect.stdout)[0]['Id'];free=shutil.disk_usage(R).free;r=run('docker','image','rm',tag)
 a={'task_id':c['id'],'image':tag,'image_id':ident,'removed':r.returncode==0,'reason':'Per-task official image can be re-pulled; local task and original tests retained.','observed_free_bytes_delta':shutil.disk_usage(R).free-free};actions.append(a)
log.write_text(json.dumps(prior+actions,ensure_ascii=False,indent=2)+'\n');print(json.dumps(actions,ensure_ascii=False))
