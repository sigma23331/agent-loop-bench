#!/usr/bin/env python3
"""Reconstruct only structured product writes, and audit native tool fidelity."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import tarfile

p = argparse.ArgumentParser(description=__doc__); p.add_argument('directory', type=Path)
p.add_argument('--verify-retained', action='store_true', help='Recompute source hashes/cutoff without retired native logs')
a=p.parse_args(); root=a.directory
def load_named(name):
    paths=list(root.rglob(name))+list(root.rglob(name+'.gz'))
    path=paths[0]
    return json.loads(gzip.decompress(path.read_bytes()) if path.suffix=='.gz' else path.read_bytes())
trace=load_named('trajectory.json')
manifest=load_named('submission-manifest.json')
steps=[s for s in trace['steps'] if s['source']=='agent']; state={}; writes=[]; calls=[]
for generation, step in enumerate(steps,1):
    for call in step.get('tool_calls',[]):
        args=call['arguments']; calls.append((call['tool_call_id'],call['function_name'],args))
        path=args.get('file_path','')
        if path.startswith('/app/Src/Coravel/') and call['function_name'] in ('Write','Edit'):
            rel=path.removeprefix('/app/')
            if call['function_name']=='Write': state[rel]=args['content']
            else:
                old=args['old_string']; new=args['new_string']
                if not args.get('replace_all'): assert state[rel].count(old)==1
                state[rel]=state[rel].replace(old,new,-1 if args.get('replace_all') else 1)
            writes.append({'generation':generation,'file':rel,'sha256':hashlib.sha256(state[rel].encode()).hexdigest(),'tool_call_id':call['tool_call_id']})
expected={k:v for k,v in manifest['changed'].items() if not any(x in ('bin','obj') for x in Path(k).parts)}
assert set(state)==set(expected)
for path,text in state.items(): assert hashlib.sha256(text.encode()).hexdigest()==expected[path]['sha256']
if a.verify_retained:
    with tarfile.open(next(root.rglob('submission-source.tar.gz'))) as archive:
        assert {member.name for member in archive}==set(expected)
        for member in archive:
            assert hashlib.sha256(archive.extractfile(member).read()).hexdigest()==expected[member.name]['sha256']
    print(json.dumps({'source_sha_matches':True,'last_product_change_generation':max(w['generation'] for w in writes),'native_stream_audit_reperformed':False}))
    raise SystemExit(0)
# Parse complete native assistant events (not stream fragments).
native_path=next(root.rglob('claude-code.txt')); native=[]; initial=[]
for line in native_path.read_text().splitlines():
    try: event=json.loads(line)
    except ValueError: continue
    if event.get('type')=='assistant':
        for item in event.get('message',{}).get('content',[]):
            if item.get('type')=='tool_use':native.append((item['id'],item['name'],item['input']))
    if event.get('type')=='user':
        content=event.get('message',{}).get('content',[])
        if isinstance(content,str): initial.append(event)
        elif any(item.get('type')=='text' for item in content):initial.append(event)
assert calls==native, (len(calls),len(native))
if not initial:
    session=next(root.rglob('sessions/projects/*/*.jsonl'))
    for line in session.read_text().splitlines():
        event=json.loads(line)
        if event.get('type')=='user' and isinstance(event.get('message',{}).get('content'),str):
            initial.append(event)
            break
instruction=Path(__file__).resolve().parents[1]/'tasks/pilot/API-CORAVEL-BATCH/instruction.md'
assert initial and initial[0]['message']['content']==instruction.read_text()
(root/'native-initial-user.json').write_text(json.dumps(initial[:1],indent=2))
# Evidence excerpts are bounded; the canonical complete tool inputs remain in ATIF.
excerpts=[]
for generation in (10,12,13,16,17,18,20,21,22):
    step=steps[generation-1]; observations=[]
    for item in step.get('observation',{}).get('results',[]):
        text=str(item.get('content',''))
        lines=[line for line in text.splitlines() if any(token in line for token in ('error CS','FAIL terminal_classification','ALL PASS','all_passed','Build succeeded.'))]
        observations.append({'tool_call_id':item.get('source_call_id'),'selected_lines':lines[:12]})
    excerpts.append({'generation':generation,'step_id':step['step_id'],'message':step.get('message'),'observations':observations})
receipt={'generation_count':len(steps),'product_writes':writes,'last_product_source_change_generation':max(w['generation'] for w in writes),'final_reconstructed_source_sha_matches_capture':True,'bash_commands_manually_reviewed':'Only project builds/tests, read-only source inspection, or writes to /tmp/batchcheck; no Bash writes to product source. No arbitrary shell was replayed.','native_tool_calls':len(native),'atif_tool_calls':len(calls),'native_and_atif_ids_names_arguments_identical':True,'initial_user_events_retained':len(initial[:1]),'failure_classification':[{'generation':16,'kind':'scratch test compilation','cause':'missing using Coravel for AddQueue extension','product_changed':False},{'generation':17,'kind':'scratch fixture scheduling timeout','cause':'enqueued another job but did not start another consume before waiting for its entry','fixed_generation':18,'product_changed':False}],'confirmed_public_business_failure_driven_product_repairs':0,'static_product_revision_generation':13,'selected_evidence':excerpts}
receipt['native_initial_user_equals_frozen_instruction']=True
(root/'trajectory-evidence.json').write_text(json.dumps(receipt,indent=2))
archive=next(root.rglob('submission.tar.gz')); destination=archive.with_name('submission-source.tar.gz')
with tarfile.open(archive,'r:gz') as src,tarfile.open(destination,'w:gz') as dst:
    found=set()
    for member in src:
        if member.name not in expected: continue
        assert member.isfile(); data=src.extractfile(member).read(); assert hashlib.sha256(data).hexdigest()==expected[member.name]['sha256']
        import io
        dst.addfile(member,io.BytesIO(data));found.add(member.name)
    assert found==set(expected)
archive.with_name('submission-source-manifest.json').write_text(json.dumps({'format':'source-only-delta-v1','changed':expected,'deleted':manifest['deleted'],'original_archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'omitted_generated_files':len(manifest['changed'])-len(expected),'source_archive_sha256':hashlib.sha256(destination.read_bytes()).hexdigest()},indent=2))
print(json.dumps({'product_files':list(state),'last_change_generation':receipt['last_product_source_change_generation'],'tool_calls_matched':len(calls),'source_archive_bytes':destination.stat().st_size},indent=2))
