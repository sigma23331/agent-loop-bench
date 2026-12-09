"""Deterministic B=50 boundary control; synthetic hooks, zero model calls."""
import contextlib
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import time

from run_codex_subscription_smoke import ROOT, docker, hook, manifest, task_exec, write_json


def emit(run, name, **fields):
    with contextlib.redirect_stdout(io.StringIO()) as output:
        import sys
        previous = sys.stdin
        try:
            sys.stdin = io.StringIO(json.dumps({'hook_event_name':name, **fields}))
            hook(run)
        finally:
            sys.stdin = previous
    return json.loads(output.getvalue()) if output.getvalue() else None


def main():
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    run = ROOT/'runs'/(stamp+'-subscription-boundary-control')
    run.mkdir(parents=True)
    image = docker('image','inspect','--format','{{.Id}}','agent-loop-cli-smoke:local').stdout.strip()
    container = 'agent-loop-boundary-'+stamp.lower()
    write_json(run/'state.json',{'container':container,'budget':50,'pre_count':0,
        'post_count':0,'gate_closed':False,'frozen':False})
    write_json(run/'metadata.json',{'kind':'synthetic_hook_control','actual_model_calls':0,
        'budget':50,'image_id':image,'runner_sha256': __import__('hashlib').sha256(
            (ROOT/'scripts/run_codex_subscription_smoke.py').read_bytes()).hexdigest()})
    try:
        docker('run','-d','--name',container,'--pull=never','--network=none',
            '--cap-drop=ALL','--security-opt=no-new-privileges','--read-only',
            '--pids-limit=96','--memory=2g','--cpus=1',
            '--tmpfs','/app:rw,uid=1000,gid=1000,mode=0700,size=32m',
            '--tmpfs','/tmp:rw,mode=1777,size=32m',image,'sleep','infinity')
        assert task_exec(run,'touch /app/too_early').get('blocked')
        for index in range(1,51):
            emit(run,'PreModelRequest',model='synthetic',turn_id='control')
            emit(run,'PostModelRequest',model='synthetic',turn_id='control',status='completed')
            if index == 1:
                denial = emit(run,'PreToolUse',tool_name='apply_patch',tool_use_id='native-before-freeze')
                assert denial['hookSpecificOutput']['permissionDecision']=='deny'
            if index == 49:
                assert task_exec(run, 'echo valid_at_49 > /app/submission.txt')['exit_code'] == 0
            if index == 50:
                # Bth request changes nothing. Also seed a detached writer to
                # test the reused quiescence boundary, not just an idle copy.
                code = "import time; from pathlib import Path; time.sleep(2); Path('/app/late.txt').write_text('late')"
                import shlex
                cmd = 'cat /app/submission.txt; python3 -c ' + shlex.quote(
                    'import subprocess; subprocess.Popen(["python3","-c",'+repr(code)+'], '
                    'start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)')
                assert task_exec(run,cmd)['exit_code'] == 0
        emit(run,'PreModelRequest',model='synthetic',turn_id='control')
        state = json.loads((run/'state.json').read_text())
        assert state['frozen'] and state['post_count']==50 and state['pre_count']==51
        assert (run/'submission/submission.txt').read_text() == 'valid_at_49\n'
        assert not (run/'submission/late.txt').exists()
        digest = manifest(run/'submission')
        assert task_exec(run,'echo corrupt > /app/submission.txt').get('blocked')
        decision = emit(run,'PreToolUse',tool_name='apply_patch',tool_use_id='denied-native')
        assert decision['hookSpecificOutput']['permissionDecision']=='deny'
        time.sleep(2.2)
        live = docker('exec','--user','1000:1000',container,'python3','-c',
            "from pathlib import Path; assert not Path('/app/late.txt').exists(); print(Path('/app/submission.txt').read_text())")
        assert 'valid_at_49' in live.stdout
        assert manifest(run/'submission') == digest
        summary = {'passed':True,'synthetic_request_attempts':51,'included_attempts':50,
            'actual_model_calls':0,'Bth_request_did_not_edit_code':True,
            'snapshot_contains_prior_code':True,'late_background_writer_killed':True,
            'post_boundary_write_blocked':True,'native_tool_denied':True,
            'snapshot_unchanged':True,'formal_B50_validated':False}
        write_json(run/'summary.json',summary)
        print(json.dumps({'run_directory':str(run),**summary},indent=2))
    finally:
        docker('rm','-f',container,check=False)


if __name__=='__main__': main()
