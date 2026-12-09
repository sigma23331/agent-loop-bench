"""Validate the existing audited FastAPI original task in a reconstructed image."""
import json,sys,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import run_real_pilot as r

def main():
    ident='feature-fastapi';d=r.CACHE/ident;d.mkdir(exist_ok=True)
    record=r.read_json(r.REF/'audit/tasks'/ident/'record.json')
    cfg=r.read_json(r.REF/'audit/tasks'/ident/'repo_settings.json')
    build=d/'build';build.mkdir(exist_ok=True)
    shutil.copytree(r.REF/'audit/sources/feature-fastapi',build/'reference',dirs_exist_ok=True)
    r.clean_tree(build/'reference')
    install=' '.join(r.shlex.quote(x)for x in cfg['pip_packages'])
    dockerfile='FROM reference-bench-audit-python:20261126\nUSER root\nCOPY reference /opt/reference-install\nRUN python -m pip install --no-cache-dir '+install+' && python -m pip install --no-cache-dir -e "/opt/reference-install[all]" && python -m pip install --no-cache-dir anyio==4.9.0 && python -m pip uninstall -y fastapi && rm -rf /opt/reference-install /root/.cache\n'
    (build/'Dockerfile').write_text(dockerfile)
    image='agent-loop-real-fastapi:20261126'
    result=r.docker('build','--pull=false','-t',image,str(build),timeout=480)
    (d/'build.log').write_bytes(result.stdout+result.stderr)
    info=r.image_info(image)
    starter=d/'starter';trusted=d/'trusted';reference=d/'reference'
    for p in(starter,trusted,reference):
        if p.exists():shutil.rmtree(p)
        p.mkdir()
    shutil.copytree(r.REF/'audit/sources/feature-fastapi-start',starter,dirs_exist_ok=True)
    shutil.copytree(r.REF/'audit/sources/feature-fastapi',reference,dirs_exist_ok=True)
    shutil.copytree(reference/'tests',trusted/'tests')
    if(reference/'conftest.py').exists():shutil.copy2(reference/'conftest.py',trusted/'conftest.py')
    for p,name in((starter,'starter'),(trusted,'trusted'),(reference,'reference')):
        r.clean_tree(p);r.archive(p,d/(name+'.tar.gz'))
    case={'id':ident,'benchmark':'FeatureBench V1.1','package':'fastapi','instance_id':record['instance_id'],
          'base_commit':record['starting_code']['base_commit'],'image':image,'image_id':info['id'],'architecture':info['architecture'],
          'workspace':'/testbed','python':'/opt/pytest-proj/.venv/bin/python',
          'path':'/opt/pytest-proj/.venv/bin:/usr/local/bin:/usr/bin:/bin','pythonpath':'/testbed',
          'prompt_source':str(r.REF/'audit/tasks'/ident/'prompt.md'),'prompt_sha256':record['original_prompt_sha256'],
          'record_source':str(r.REF/'audit/tasks'/ident/'record.json'),
          'tests':record['tests']['FAIL_TO_PASS']+record['tests']['PASS_TO_PASS'],'install':False,
          'reference_kind':'original_complete_base_before_official_mask','command_timeout':120,'agent_timeout':2400,
          'verifier_timeout':1200,'starter_sha256':r.sha(d/'starter.tar.gz'),'trusted_sha256':r.sha(d/'trusted.tar.gz'),
          'adaptations':['native ARM64 environment rebuilt from original dependency constraints; installed reference package removed',
                        'original masked start; hidden F2P tests restored only in independent verifier; git history omitted'],
          'preflight':None}
    case['adaptations'].append('AnyIO pinned to 4.9.0 within original constraints; avoids a verified deprecation-warning collection failure')
    registry=r.entries();registry[ident]=case;r.write_json(r.REGISTRY,registry)
    for p in(starter,trusted,reference,build):shutil.rmtree(p)
    print('PREPARED',ident,flush=True)
    r.preflight([ident]);(d/'reference.tar.gz').unlink(missing_ok=True)
if __name__=='__main__':main()
