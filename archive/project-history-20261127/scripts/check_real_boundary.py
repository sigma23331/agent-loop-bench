"""Exercise real pilot freeze with synthetic requests; zero paid model calls."""
import io,json,sys,time,contextlib,hashlib
from pathlib import Path
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import run_real_pilot as r

def emit(run,name,**fields):
    original=sys.stdin;out=io.StringIO()
    try:
        sys.stdin=io.StringIO(json.dumps({'hook_event_name':name,**fields}))
        with contextlib.redirect_stdout(out):r.hook(run)
    finally:sys.stdin=original
    return out.getvalue()

def main():
    case=r.task('nl2-jsonlines');run=r.SUITE/('boundary-control-'+r.datetime.now(r.timezone.utc).strftime('%H%M%S'));run.mkdir(parents=True,exist_ok=False)
    container='al-control-'+uuid4().hex[:10]
    r.write_json(run/'state.json',{'container':container,'workspace':case['workspace'],'python':case['python'],
          'command_timeout':120,'budget':50,'pre_count':0,'post_count':0,'gate_closed':False,'frozen':False})
    try:
        r.make_container(case,container)
        assert r.task_exec(run,'touch too_early').get('blocked')
        for i in range(1,51):
            emit(run,'PreModelRequest',model='synthetic')
            if i==1:
                denial=json.loads(emit(run,'PreToolUse',tool_name='apply_patch'))
                assert denial['hookSpecificOutput']['permissionDecision']=='deny'
            if i==49:
                assert r.task_exec(run,'printf valid_at_49 > submission.txt')['exit_code']==0
                code="import subprocess,sys; subprocess.Popen([sys.executable,'-c',\"import time;from pathlib import Path;time.sleep(2);Path('late.txt').write_text('invalid')\"],start_new_session=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)"
                assert r.task_exec(run,r.shlex.join([case['python'],'-c',code]))['exit_code']==0
            emit(run,'PostModelRequest',status='completed')
        emit(run,'PreModelRequest',model='synthetic')
        assert r.task_exec(run,'printf corrupt > submission.txt').get('blocked')
        manifest=r.read_json(run/'submission-manifest.json')
        assert manifest['submission.txt']==hashlib.sha256(b'valid_at_49').hexdigest()
        time.sleep(2.2)
        assert r.docker('exec',container,'test','!','-e',case['workspace']+'/late.txt',check=False).returncode==0
        before=r.sha(run/'submission.tar.gz')
        with r.state_lock(run)as state:r.freeze(run,state,'second_freeze')
        assert r.sha(run/'submission.tar.gz')==before
        state=r.read_json(run/'state.json');assert state['included_attempts']==50
        r.write_json(run/'summary.json',{'passed':True,'actual_model_calls':0,'included_attempts':50,
             'request_attempt_hooks':51,'native_tool_denied':True,'late_writer_killed':True,
             'last_readonly_request_retains_previous_code':True,'post_freeze_write_blocked':True,
             'repeat_freeze_is_idempotent':True,'runner_sha256':r.sha(r.SELF)})
        print('All real-runner synthetic boundary controls passed; actual_model_calls=0')
    finally:
        r.docker('rm','-f',container,check=False)
        r.clean_run(run)
if __name__=='__main__':main()
