"""Time-bounded intake for a broader original SWE-EVO release task."""
import json,sys,shutil,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import run_real_pilot as r

def main():
    ident='evo-conan';d=r.CACHE/ident;d.mkdir(parents=True,exist_ok=True)
    out=r.SUITE/'intake-conan';out.mkdir(exist_ok=True)
    record=r.read_json(r.REF/'audit/tasks'/ident/'record.json');image=record['environment']['image']
    local=r.docker('image','inspect',image,check=False).returncode==0
    if not(out/'ownership.json').exists():r.write_json(out/'ownership.json',{'image':image,'was_present_before_intake':local,'remove_if_created_this_campaign':not local})
    if not local:
        pulled=r.docker('pull','--quiet','--platform','linux/amd64',image,timeout=240)
        (out/'pull.txt').write_bytes(pulled.stdout+pulled.stderr)
    info=r.image_info(image)
    source=d/'starter';reference=d/'reference';trusted=d/'trusted'
    r.extract_container(image,'/testbed',source)
    # We need a normal Python runtime and a regular-file source tree for the frozen snapshot protocol.
    python='/opt/miniconda3/envs/testbed/bin/python'
    check=r.docker('run','--rm','--pull=never','--network=none','--platform','linux/amd64',image,python,'--version',check=False)
    if check.returncode:raise ValueError('Official image uses an unsupported interpreter layout')
    r.clean_tree(source)
    links=[str(p.relative_to(source))for p in source.rglob('*')if p.is_symlink()]
    if links:raise ValueError('Source has symlinks unsupported by this pilot snapshot: '+str(links[:5]))
    shutil.copytree(source,reference)
    r.cmd(['git','apply',str(r.REF/'audit/tasks'/ident/'test.patch')],cwd=reference)
    tests=sorted({name.split('::')[0]for name in record['tests']['FAIL_TO_PASS']+record['tests']['PASS_TO_PASS']})
    trusted.mkdir()
    # Keep the original test contents, including conftest files and fixture data.
    shutil.copytree(reference/'conans/test',trusted/'conans/test',dirs_exist_ok=True)
    if(reference/'conftest.py').exists():shutil.copy2(reference/'conftest.py',trusted/'conftest.py')
    r.cmd(['git','apply',str(r.REF/'audit/tasks'/ident/'gold.patch')],cwd=reference)
    for q,name in[(source,'starter'),(trusted,'trusted'),(reference,'reference')]:r.archive(q,d/(name+'.tar.gz'))
    case={'id':ident,'benchmark':'SWE-EVO','package':'conan','instance_id':record['instance_id'],
      'base_commit':record['starting_code']['base_commit'],'image':image,'image_id':info['id'],'architecture':info['architecture'],
      'workspace':'/testbed','python':python,'path':'/opt/miniconda3/envs/testbed/bin:/usr/local/bin:/usr/bin:/bin','pythonpath':'/testbed',
      'prompt_source':str(r.REF/'audit/tasks'/ident/'prompt.md'),'prompt_sha256':record['original_prompt_sha256'],
      'record_source':str(r.REF/'audit/tasks'/ident/'record.json'),'tests':tests,'install':False,
      'reference_kind':'dataset_gold_patch','command_timeout':120,'agent_timeout':3600,'verifier_timeout':600,
      'starter_sha256':r.sha(d/'starter.tar.gz'),'trusted_sha256':r.sha(d/'trusted.tar.gz'),'preflight':None,
      'adaptations':['offline original image; source Git history omitted',
         'run original files covering all 72 F2P and 649 P2P records; broader-file result kept separately from required-ID review',
         'custom offline MCP tool; 2CPU/4GiB/512MiB workspace/256MiB tmp; file-level verifier timeout600s for intake']}
    reg=r.entries();reg[ident]=case;r.write_json(r.REGISTRY,reg)
    for q in(source,reference,trusted):shutil.rmtree(q)
    print('PREPARED',ident,flush=True)
    r.preflight([ident]);(d/'reference.tar.gz').unlink(missing_ok=True)
    r.write_json(out/'summary.json',{'preflight':r.task(ident)['preflight'],'required_F2P':72,'required_P2P':649,'selected_test_files':len(tests),'image_id':info['id']})
if __name__=='__main__':
    try:main()
    except Exception as exc:
        out=r.SUITE/'intake-conan';out.mkdir(parents=True,exist_ok=True)
        r.write_json(out/'summary.json',{'status':'intake_incomplete','error':type(exc).__name__+': '+str(exc)[:1200]})
        print('INTAKE_INCOMPLETE',type(exc).__name__,str(exc)[:700],flush=True)
        raise
