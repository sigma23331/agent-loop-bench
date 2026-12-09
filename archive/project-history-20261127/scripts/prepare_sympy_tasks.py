"""Prepare four original FeatureBench tasks, sharing one pinned SymPy source."""
import json,sys,shutil,tarfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import run_real_pilot as r

def main():
    root=r.CACHE/'sympy-intake';root.mkdir(exist_ok=True)
    exported=r.CACHE/'feature-extra-rows.json'
    if exported.exists():
        rows=json.loads(exported.read_text())
    else:
        rows=[]
        for intake in sorted((r.ROOT/'tasks/pilot').glob('feature-sympy-*/intake.json')):
            meta=r.read_json(intake);d=intake.parent
            rows.append({'instance_id':meta['instance_id'],'base_commit':meta['base_commit'],'repo':meta['repo'],
              'FAIL_TO_PASS':meta['F2P'],'PASS_TO_PASS':meta['P2P'],'repo_settings':json.dumps(meta['original_environment']),
              'patch':(d/'mask.patch').read_text(),'test_patch':(d/'delete-tests.patch').read_text(),
              'problem_statement':(d/'instruction.md').read_text()})
        if len(rows)!=4:raise ValueError('Four fixed task intake records are required')
    commit=rows[0]['base_commit'];source=root/'source'
    if not source.exists():
        blob=root/'source.tar.gz'
        r.cmd(['curl','-L','--fail','--retry','2','--max-time','180','-o',blob,
               'https://codeload.github.com/sympy/sympy/tar.gz/'+commit],timeout=200)
        r.unpack(blob.read_bytes(),root/'unpacked')
        next((root/'unpacked').iterdir()).rename(source);(root/'unpacked').rmdir()
        source_digest=r.sha(blob);blob.unlink()
        r.write_json(root/'source-origin.json',{'repo':'https://github.com/sympy/sympy','commit':commit,'download_sha256':source_digest})
    build=root/'build';build.mkdir(exist_ok=True)
    (build/'Dockerfile').write_text('FROM reference-bench-audit-python:20261126\nUSER root\nRUN python -m pip install --no-cache-dir mpmath pytest-timeout pytest-split pytest-doctestplus hypothesis flake8 flake8-comprehensions\n')
    image='agent-loop-real-sympy:20261126'
    result=r.docker('build','--pull=false','-t',image,str(build),timeout=240)
    (root/'build.log').write_bytes(result.stdout+result.stderr)
    info=r.image_info(image);registry=r.entries()
    for row in rows:
        short=row['FAIL_TO_PASS'][0].rsplit('/',1)[-1].removesuffix('.py').removeprefix('test_')
        ident='feature-sympy-'+short;d=r.CACHE/ident;d.mkdir(exist_ok=True)
        starter=d/'starter';trusted=d/'trusted'
        for p in(starter,trusted):
            if p.exists():shutil.rmtree(p)
        shutil.copytree(source,starter);trusted.mkdir()
        (d/'mask.patch').write_text(row['patch']);(d/'delete-tests.patch').write_text(row['test_patch'])
        r.cmd(['git','apply',str(d/'mask.patch')],cwd=starter)
        # Match the official Lv1 construction: remove F2P files, retain the original public regression tests.
        for name in row['FAIL_TO_PASS']:(starter/name).unlink(missing_ok=True)
        files=row['FAIL_TO_PASS']+row['PASS_TO_PASS']
        for name in files+['conftest.py','sympy/conftest.py']:
            p=source/name
            if p.exists():
                target=trusted/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
        r.clean_tree(starter);r.clean_tree(trusted)
        r.archive(starter,d/'starter.tar.gz');r.archive(trusted,d/'trusted.tar.gz');r.archive(source,d/'reference.tar.gz')
        taskdir=r.ROOT/'tasks/pilot'/ident;taskdir.mkdir(parents=True,exist_ok=True)
        (taskdir/'instruction.md').write_text(row['problem_statement'])
        (taskdir/'mask.patch').write_text(row['patch']);(taskdir/'delete-tests.patch').write_text(row['test_patch'])
        cfg=json.loads(row['repo_settings'])
        case={'id':ident,'benchmark':'FeatureBench V1.1','package':'sympy','instance_id':row['instance_id'],
             'base_commit':commit,'image':image,'image_id':info['id'],'architecture':info['architecture'],
             'workspace':'/testbed','python':'/opt/pytest-proj/.venv/bin/python',
             'path':'/opt/pytest-proj/.venv/bin:/usr/local/bin:/usr/bin:/bin','pythonpath':'/testbed',
             'prompt_source':str(taskdir/'instruction.md'),'prompt_sha256':r.sha(taskdir/'instruction.md'),
             'record_source':str(taskdir/'intake.json'),'tests':files,'install':False,
             'reference_kind':'original_complete_base_before_official_mask','command_timeout':120,'agent_timeout':2400,
             'verifier_timeout':cfg.get('timeout_run',600),'starter_sha256':r.sha(d/'starter.tar.gz'),
             'trusted_sha256':r.sha(d/'trusted.tar.gz'),'preflight':None,
             'adaptations':['native ARM64 reconstructed Python environment; dependency versions frozen in image',
                  'original Lv1 mask and F2P deletion; hidden tests restored only in separate verifier',
                  'git history omitted; custom offline command MCP tool; original test files/criteria retained']}
        r.write_json(taskdir/'intake.json',{'source_benchmark_commit':'08b25d95421f65d4600d387c5cf74e5bb3756a20',
                   'instance_id':row['instance_id'],'base_commit':commit,'repo':row['repo'],
                   'F2P':row['FAIL_TO_PASS'],'P2P':row['PASS_TO_PASS'],'original_environment':cfg,
                   'original_prompt_sha256':case['prompt_sha256'],'source_origin':r.read_json(root/'source-origin.json')})
        registry[ident]=case;r.write_json(r.REGISTRY,registry)
        shutil.rmtree(starter);shutil.rmtree(trusted)
        print('PREPARED',ident,flush=True)
    shutil.rmtree(source);shutil.rmtree(build)
    r.preflight([x for x in registry if x.startswith('feature-sympy-')])
    for ident in registry:
        if ident.startswith('feature-sympy-'):
            (r.CACHE/ident/'reference.tar.gz').unlink(missing_ok=True)
    print('SymPy intake/preflight finished; expanded source and reference copies removed.',flush=True)
if __name__=='__main__':main()
