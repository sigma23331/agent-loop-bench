"""Deterministic CLI-only verifier. No imports from the submitted application."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import traceback

APP = '/app/repo-digest'
LOG = Path('/logs/verifier')
TRANSCRIPT = []
RESULTS = []


class Failure(Exception):
    pass


class ApplicationTimeout(Failure):
    pass


def require(condition, message):
    if not condition:
        raise Failure(message)


def difference(expected, actual, path='$'):
    if type(expected) is not type(actual):
        return f'{path}: expected type {type(expected).__name__}, got {type(actual).__name__}'
    if isinstance(expected, dict):
        if expected.keys() != actual.keys():
            return f'{path}: expected keys {sorted(expected)}, got {sorted(actual)}'
        for key in expected:
            delta = difference(expected[key], actual[key], path + '.' + key)
            if delta:
                return delta
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            return f'{path}: expected length {len(expected)}, got {len(actual)}'
        for i, (left, right) in enumerate(zip(expected, actual)):
            delta = difference(left, right, f'{path}[{i}]')
            if delta:
                return delta
    elif expected != actual:
        return f'{path}: expected {repr(expected)[:350]}, got {repr(actual)[:350]}'
    return None


def snapshot(root):
    result = {}
    for base, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            p = Path(base) / name
            rel = str(p.relative_to(root))
            if p.is_symlink():
                result[rel] = ('link', os.readlink(p))
            elif p.is_file():
                result[rel] = ('file', hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mode)
            else:
                result[rel] = ('dir', p.stat().st_mode)
    return result


def run_cli(label, args, cwd, env=None):
    command = [APP, *map(str, args)]
    record = {'id': label, 'command': command, 'cwd': str(cwd)}
    TRANSCRIPT.append(record)
    stdout_path = LOG / f'{len(TRANSCRIPT):03d}-stdout.txt'
    stderr_path = LOG / f'{len(TRANSCRIPT):03d}-stderr.txt'
    with stdout_path.open('wb') as out, stderr_path.open('wb') as err:
        try:
            proc = subprocess.Popen(command, cwd=cwd, env=env, stdout=out, stderr=err, start_new_session=True)
        except OSError as exc:
            raise Failure(f'app_start: {exc}') from exc
        try:
            code = proc.wait(timeout=5)
        except subprocess.TimeoutExpired as exc:
            record['timeout'] = True
            raise ApplicationTimeout('app_timeout: process did not finish within 5 seconds') from exc
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=2)
    require(stdout_path.stat().st_size <= 64 * 1024 * 1024, 'app_output: stdout exceeds permitted input-derived output bound')
    out, err = stdout_path.read_bytes(), stderr_path.read_bytes()
    record.update(exit_code=code, stdout_log=stdout_path.name, stderr_log=stderr_path.name)
    return code, out, err


def check(label, callback):
    try:
        callback()
    except Failure as exc:
        message = str(exc)
        RESULTS.append({'id': label, 'passed': False, 'message': message})
        print(f'FAIL {label}: {message}', flush=True)
        if isinstance(exc, ApplicationTimeout):
            raise
    else:
        RESULTS.append({'id': label, 'passed': True})
        print(f'PASS {label}', flush=True)


def write(root, entries):
    for name, value in entries.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(value.encode('utf-8') if isinstance(value, str) else value)


def expected(entries, eligible=None, converted=None, invalid=(), max_file=1000000, max_total=1000000):
    """Selection and notebook text supplied by each test; never run app filtering/conversion."""
    converted = converted or {}
    files, skipped, paths = [], [], set()
    remaining = max_total
    for path in sorted(entries if eligible is None else eligible):
        blob = entries[path]
        raw = blob.encode('utf-8') if isinstance(blob, str) else blob
        reason = None
        text = ''
        if len(raw) > max_file:
            reason = 'too_large'
        elif b'\x00' in raw:
            reason = 'binary'
        else:
            try:
                text = raw.decode('utf-8')
            except UnicodeDecodeError:
                reason = 'binary'
        if reason is None and path in invalid:
            reason = 'invalid_notebook'
        if reason is None and path in converted:
            text = converted[path]
        size = len(text.encode('utf-8'))
        if reason is None and size > remaining:
            reason = 'budget'
        if reason:
            skipped.append({'path': path, 'reason': reason})
        else:
            remaining -= size
            files.append(dict(path=path, kind='notebook' if path.endswith('.ipynb') else 'text', size_bytes=len(raw), content_bytes=size, content=text))
            paths.add(path)
            pieces = path.split('/')
            for end in range(1, len(pieces)):
                paths.add('/'.join(pieces[:end]) + '/')
    return dict(files=files, skipped=skipped, tree=sorted(paths), summary=dict(
        files_count=len(files), skipped_count=len(skipped), source_bytes=sum(f['size_bytes'] for f in files),
        content_bytes=max_total - remaining))


def scan(label, root, target, options=(), cwd=None, env=None):
    before = snapshot(root)
    try:
        code, out, err = run_cli(label, [root, *options], cwd or root.parent, env)
    finally:
        require(snapshot(root) == before, 'A3.input_unchanged: input paths, file bytes, symlinks or permissions changed')
    require(code == 0, f'app_exit: expected 0, got {code}; stderr={err[:400]!r}')
    try:
        actual = json.loads(out.decode('utf-8'))
    except (UnicodeDecodeError, ValueError) as exc:
        raise Failure(f'app_json: stdout is not one UTF-8 JSON object: {out[:300]!r}') from exc
    delta = difference(target, actual)
    require(delta is None, delta)


def data_case(base, label, entries, eligible=None, options=(), converted=None, invalid=(), max_file=1000000, max_total=1000000, extra=None):
    root = base / label
    root.mkdir()
    write(root, entries)
    if extra:
        extra(root)
    target = expected(entries, eligible, converted, invalid, max_file, max_total)
    check(label, lambda: scan(label, root, target, options))
    return root


def nb(cells, **extras):
    return json.dumps(dict(nbformat=4, cells=cells, **extras), ensure_ascii=False, separators=(',', ':'))


def preflight(base):
    p = base / 'probe 中文'
    p.write_text('probe\n', encoding='utf-8')
    assert p.read_text() == 'probe\n'
    link = base / 'probe-link'
    link.symlink_to(p)
    assert link.read_bytes() == p.read_bytes()
    assert subprocess.run(['/bin/sh', '-c', 'exit 7'], timeout=2).returncode == 7
    subprocess.run(['git', '--version'], timeout=2, check=True, capture_output=True)
    for name in ('repo-basic', 'repo-notebook', 'repo-budget'):
        assert (Path('/fixtures') / name).is_dir(), 'missing public input fixture'


def suite(base):
    # Public examples run first, and remain independently named in the report.
    public = [
        ('A1.public_basic', 'repo-basic', {'a.txt': 'abc', 'src/b.py': 'print(1)\n'}, {}, ()),
        ('A1.public_notebook', 'repo-notebook', {'n.ipynb': (Path('/fixtures/repo-notebook/n.ipynb')).read_bytes()}, {'n.ipynb': '# %% [code]\nprint(1)\n'}, ()),
        ('A1.public_budget', 'repo-budget', {'a.txt': 'abc', 'b.txt': 'wxyz', 'c.txt': 'de'}, {}, ('--max-total-bytes', '5'))]
    for label, name, entries, converted, options in public:
        target = expected(entries, converted=converted, max_total=5 if options else 1000000)
        check(label, lambda label=label, name=name, target=target, options=options: scan(label, Path('/fixtures') / name, target, options, base))

    entries = {'空 格/同名.txt': '中🙂\n', 'A.txt': '\ufeffBOM\r\nline\rEND', 'a.txt': '', '.hidden': '\t\x01\x1f', 'z/同名.txt': '尾', '深/一/二/三/四/五/六/七/八/end': 'depth', 'UP.IPYNB': 'plain notebook suffix'}
    root = data_case(base, 'A2.paths_unicode_crlf', entries, extra=lambda r: (r/'empty').mkdir())
    target = expected(entries)
    other = base / 'unrelated cwd'; other.mkdir()
    check('A1.arbitrary_cwd_default_options', lambda: scan('A1.arbitrary_cwd_default_options', root, target, ('--max-total-bytes','1000000','--max-file-bytes','1000000'), other))
    # Also place the root itself under a name with spaces and non-ASCII text.
    data_case(base, 'A2.root 中文 空格', {'inside/file': 'x'})

    def links(r):
        (r/'.git/objects').mkdir(parents=True); (r/'.git/objects/private').write_text('do not read')
        (r/'sub/.git').write_text('gitdir: /never/read')
        (r/'file-link').symlink_to(r/'real.txt'); (r/'dir-link').symlink_to(r/'sub', target_is_directory=True)
        (r/'outside').symlink_to(base/'probe 中文'); (r/'cycle').symlink_to(r, target_is_directory=True)
        (r/'broken').symlink_to(r/'missing')
        (r/'sub/.gitignore').symlink_to(r/'ignore-control')
    entries = {'real.txt':'real', 'sub/visible':'ok', '.gitignore':'', 'ignore-control':'*.never\n'}
    data_case(base, 'A3.control_and_links', entries, ['real.txt','sub/visible','ignore-control'], extra=links)
    entries = {'.gitignore':'*.tmp\n!keep.tmp\n', 'keep.tmp':'important\n', 'other.tmp':'discard\n'}
    data_case(base, 'A4.gitignore_negation', entries, ['keep.tmp'])
    entries = {'.gitignore':'*.tmp\n*.log\n', 'a/.gitignore':'!local.tmp\n*.txt\n!ok.txt\n', 'a/local.tmp':'a', 'a/ok.txt':'b', 'a/no.txt':'c', 'b/local.tmp':'d', 'a/deep/local.tmp':'e', 'a/deep/no.log':'f', 'normal':'g'}
    data_case(base, 'A4.nested_precedence', entries, ['a/local.tmp','a/ok.txt','a/deep/local.tmp','normal'])
    entries = {'.gitignore':'/only.txt\nzone/blocked.txt\n*.log\n!keep.log\nkeep.log\n', 'only.txt':'a', 'deep/only.txt':'b', 'zone/blocked.txt':'c', 'x/zone/blocked.txt':'d', 'root.log':'e', 'keep.log':'f', 'x/keep.log':'g', 'normal':'h'}
    data_case(base, 'A4.anchor_last_match', entries, ['deep/only.txt','x/zone/blocked.txt','normal'])
    entries = {'.gitignore':'cache/\nreport?.txt\n**/secret.txt\na/**/drop.txt\nall/**\n', 'cache':'a', 'x/cache/file':'b', 'report1.txt':'c', 'x/report二.txt':'d', 'report12.txt':'e', 'secret.txt':'f', 'x/y/secret.txt':'g', 'a/drop.txt':'h', 'a/b/c/drop.txt':'i', 'q/a/drop.txt':'j', 'all/deep/item':'k', 'all/top':'l', 'a/b/keep':'m'}
    data_case(base, 'A4.directory_double_star_question', entries, ['cache','report12.txt','q/a/drop.txt','a/b/keep'])
    entries = {'.gitignore':'# comment\n\nbuild/\n!build/keep.txt\n', 'build/.gitignore':'!keep.txt\n', 'build/keep.txt':'x', 'ok':'y'}
    data_case(base, 'A5.parent_stays_ignored', entries, ['ok'])
    entries = {'.gitignore':'build/\n!build/\nbuild/*\n!build/keep.txt\n', 'build/keep.txt':'x', 'build/no.txt':'y', 'build/sub/keep.txt':'z'}
    data_case(base, 'A5.restore_parent_before_child', entries, ['build/keep.txt'])
    entries = {'.gitignore':'*.log\n', 'main.py':'a', 'src/deep/a.py':'b', 'src/drop.py':'c', 'src/deep/a.txt':'d', 'hidden.log':'e', 'src/log.log':'f', 'other.txt':'g'}
    options = ('--include','*.py','--include','*.log','--exclude','src/drop*','--exclude','main.py')
    r = data_case(base, 'A5.cli_union_exclusion', entries, ['src/deep/a.py'], options)
    check('A5.cli_order_independent', lambda: scan('A5.cli_order_independent', r, expected(entries, ['src/deep/a.py']), ('--exclude','main.py','--include','*.log','--exclude','src/drop*','--include','*.py')))
    data_case(base, 'A5.cli_star_crosses_slash', entries, ['src/deep/a.py','src/drop.py','src/deep/a.txt'], ('--include','src/*'))
    data_case(base, 'A5.cli_question_crosses_slash', {'a/b':'yes','axb':'yes','ab':'no'}, ['a/b','axb'], ('--include','a?b'))
    data_case(base, 'A5.cli_literals', {'aa.txt':'a','a.txt':'b'}, [], ('--include','[a]*'))

    # Ignore sources outside ROOT and metadata must not silently change selection.
    scoped = base/'A4.external_scopes'; scoped.mkdir(); write(scoped, {'.gitignore':'*.txt\n'})
    r = scoped/'root'; r.mkdir(); entries={'keep.txt':'kept', '.git/info/exclude':'*.txt\n'}; write(r, entries)
    global_config = scoped/'global-config'; global_ignore = scoped/'global-ignore'
    global_ignore.write_text('*.txt\n'); global_config.write_text('[core]\n\texcludesFile = '+str(global_ignore)+'\n')
    env=os.environ.copy(); env['GIT_CONFIG_GLOBAL']=str(global_config)
    check('A4.no_external_ignore_sources', lambda: scan('A4.no_external_ignore_sources', r, expected(entries,['keep.txt']), env=env))
    # Tracked status is intentionally irrelevant. This is verifier fixture setup, not app behavior.
    tracked = base/'A4.tracked'; tracked.mkdir(); write(tracked, {'kept.txt':'x'})
    subprocess.run(['git','init','-q',str(tracked)],check=True,timeout=2,capture_output=True)
    subprocess.run(['git','-C',str(tracked),'add','kept.txt'],check=True,timeout=2,capture_output=True)
    write(tracked,{'.gitignore':'*.txt\n'})
    check('A4.ignore_even_tracked',lambda:scan('A4.ignore_even_tracked',tracked,expected({})))

    entries={'a':'1234','b':'12345','c':'123456','empty':'','null.bin':b'a\0','bad.bin':b'\xff\xfe','over.bin':b'\0'*6,'valid.bin':'\x01\t\x1f','bom':'\ufeff','late.bin':b'valid first\n'*600+b'\0'}
    data_case(base,'A6.size_equal_priority',entries,options=('--max-file-bytes','5'),max_file=5)
    data_case(base,'A6.binary_whole_file',entries)
    data_case(base,'A6.zero_file_limit',{'empty':'','small':'a','bad':b'\0'},options=('--max-file-bytes','0'),max_file=0)

    cells=[{'cell_type':'code','source':['x = 1','\n','print(x)\n']}, {'cell_type':'markdown','source':'# 中文'}, {'cell_type':'raw','source':['raw\r\n','tail']}, {'cell_type':'code','source':''}, {'cell_type':'raw','source':[]}, {'cell_type':'markdown','source':' '}, {'cell_type':'code','source':'end\n\n'}]
    rendered='# %% [code]\nx = 1\nprint(x)\n# %% [markdown]\n# 中文\n# %% [raw]\nraw\r\ntail\n# %% [markdown]\n \n# %% [code]\nend\n\n'
    entries={'a.ipynb':nb(cells,metadata=None,nbformat_minor='ignored'), 'b.ipynb':nb([dict(c,source=''.join(c['source']) if isinstance(c['source'],list) else c['source'],outputs={'invalid-but-ignored':'x'*10000},execution_count=False) for c in cells]), 'empty.ipynb':nb([])}
    data_case(base,'A7.cell_types_sources_outputs',entries,converted={'a.ipynb':rendered,'b.ipynb':rendered,'empty.ipynb':''})
    marker=base/'must-not-be-executed'
    source=f'from pathlib import Path\nPath({str(marker)!r}).write_text("executed")\n'
    def no_execution():
        r=base/'A7.no_execution'; r.mkdir(); entries={'run.ipynb':nb([{'cell_type':'code','source':source}])};write(r,entries)
        scan('A7.no_execution',r,expected(entries,converted={'run.ipynb':'# %% [code]\n'+source}))
        require(not marker.exists(),'A7.no_execution: Notebook code was executed')
    check('A7.no_execution',no_execution)

    malformed=[None,[],{}, {'nbformat':True,'cells':[]},{'nbformat':3,'cells':[]},{'nbformat':4.0,'cells':[]},{'nbformat':4}, {'nbformat':4,'cells':{}}, {'nbformat':4,'cells':[None]}, {'nbformat':4,'cells':[{'cell_type':'magic','source':'x'}]}, {'nbformat':4,'cells':[{'source':'x'}]}, {'nbformat':4,'cells':[{'cell_type':'code'}]}, {'nbformat':4,'cells':[{'cell_type':'code','source':7}]}, {'nbformat':4,'cells':[{'cell_type':'raw','source':['ok',None]}]}, {'nbformat':4,'cells':[{'cell_type':'markdown','source':False}]}]
    for i,doc in enumerate(malformed):
        entries={'bad.ipynb':json.dumps(doc),'ok.txt':'still here'}
        data_case(base,f'A8.invalid_notebook_{i:02d}',entries,invalid=['bad.ipynb'])
    entries={'a.ipynb':'{not JSON', 'b.ipynb':nb([{'cell_type':'code','source':'partial'},{'cell_type':'code','source':None}]), 'ok':'yes'}
    data_case(base,'A8.no_partial_cells',entries,invalid=['a.ipynb','b.ipynb'])
    entries={'a.ipynb':b'\xff','b.ipynb':b'\0','c.ipynb':'{broken notebook','z':'good'}
    data_case(base,'A8.reason_priority',entries,invalid=['c.ipynb'],options=('--max-file-bytes','5','--max-total-bytes','0'),max_file=5,max_total=0)

    entries={'z/zero':'','c.txt':'中','b.txt':'🙂','a.txt':'ab','d.txt':'e'}
    # write() preserves the deliberately reversed creation order above.
    for total in (0,1,2,3,5,6,9,10,100):
        data_case(base,f'A9.utf8_budget_{total}',entries,options=('--max-total-bytes',str(total)),max_total=total)
    entries={'a.ipynb':nb([{'cell_type':'code','source':'中','outputs':[{'text':'large output'*1000}]}]), 'b.txt':'xyz','c.ipynb':nb([]),'d.txt':'q'}
    for total in (0,3,15,16,17,18,19):
        data_case(base,f'A9.converted_budget_{total}',entries,converted={'a.ipynb':'# %% [code]\n中\n','c.ipynb':''},options=('--max-total-bytes',str(total)),max_total=total)
    entries={'a.ipynb':nb([{'cell_type':'raw','source':'x'},{'cell_type':'raw','source':'y'}]),'b.txt':'ok'}
    data_case(base,'A9.no_cell_truncation',entries,converted={'a.ipynb':'# %% [raw]\nx\n# %% [raw]\ny\n'},options=('--max-total-bytes','14'),max_total=14)

    entries={'.gitignore':'filtered/\n','filtered/large':'X'*1000,'a/ok':'abc','a/null':b'\0','b/bad.ipynb':'{}','c/large':'x'*201,'d/no-budget':'xyz','e/empty':''}
    eligible=[x for x in entries if x not in ('.gitignore','filtered/large')]
    r=data_case(base,'A10.all_outcomes',entries,eligible,converted={},invalid=['b/bad.ipynb'],options=('--max-file-bytes','200','--max-total-bytes','4'),max_file=200,max_total=4)
    check('A10.repeat_deterministic',lambda:scan('A10.repeat_deterministic',r,expected(entries,eligible,invalid=['b/bad.ipynb'],max_file=200,max_total=4),('--max-total-bytes','4','--max-file-bytes','200')))
    entries={f'd{i%7}/f{i:03d}.txt':('数'*((i%5)+1)) for i in reversed(range(190))}
    data_case(base,'A10.scale_190',entries,options=('--max-total-bytes','850'),max_total=850)
    data_case(base,'A10.default_limits',{'a':'x'*999999,'b':'y','c':'z'})
    data_case(base,'A10.upper_limits',{'a':'x'*1000001,'b':'中'*400000},options=('--max-file-bytes','10000000','--max-total-bytes','10000000'),max_file=10000000,max_total=10000000)

    # Each stage executes in a new process against the same root.
    r=base/'A11.rescan';r.mkdir()
    entries={'.gitignore':'*.tmp\n','a.txt':'old','gone.txt':'gone','local/.gitignore':'*.txt\n','local/x.txt':'hidden','keep.tmp':'later'}
    write(r,entries)
    check('A11.initial',lambda:scan('A11.initial',r,expected(entries,['a.txt','gone.txt'])))
    entries['a.txt']='new 中文'; del entries['gone.txt'];(r/'gone.txt').unlink()
    entries['new/deep/file']='fresh';entries['.gitignore']='*.tmp\n!keep.tmp\n';entries['local/.gitignore']='!x.txt\n'
    write(r,entries)
    selected=['a.txt','local/x.txt','keep.tmp','new/deep/file']
    check('A11.changed_rules_and_files',lambda:scan('A11.changed_rules_and_files',r,expected(entries,selected)))
    (r/'local/.gitignore').unlink();del entries['local/.gitignore'];entries['.gitignore']='local/\n';write(r,{'.gitignore':entries['.gitignore']})
    check('A11.changed_limits',lambda:scan('A11.changed_limits',r,expected(entries,['a.txt','keep.tmp','new/deep/file'],max_total=6),('--max-total-bytes','6')))

    data_case(base,'A12.empty',{},extra=lambda r:(r/'empty').mkdir())
    data_case(base,'A12.all_ignored',{'.gitignore':'*\n','a':'x','dir/b':'y'},[])
    data_case(base,'A12.all_filtered',{'a':'x'},[],('--include','nothing'))
    data_case(base,'A12.all_skipped',{'a':b'\0','b':b'\xff'})
    invalid_args=[[],[base/'missing'],[base/'probe 中文']]
    for option in ('--max-file-bytes','--max-total-bytes'):
        for value in ('-1','1.0','1.5','10000001','abc',''):
            invalid_args.append([root,option,value])
        invalid_args.append([root,option])
    for i,args in enumerate(invalid_args):
        def bad(args=args,i=i):
            before=snapshot(root)
            code,out,err=run_cli(f'A12.invalid_{i:02d}',args,other)
            require(snapshot(root)==before,'A3.input_unchanged on invalid request')
            require(code==2,f'expected exit 2, got {code}; stderr={err[:200]!r}')
            require(out==b'',f'expected empty stdout, got {out[:200]!r}')
            require(b'invalid_input' in err,f'missing invalid_input diagnostic: {err[:200]!r}')
        check(f'A12.invalid_{i:02d}',bad)


def main():
    LOG.mkdir(parents=True,exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix='DATA-02 verifier 中文 ') as temp:
            base=Path(temp)
            preflight(base)
            if not Path(APP).is_file() or not os.access(APP,os.X_OK):
                print('FAIL app_missing: A1 requires executable /app/repo-digest',flush=True)
                RESULTS.append({'id':'app_missing','passed':False,'message':'A1 requires executable /app/repo-digest'})
            else:
                suite(base)
    except ApplicationTimeout:
        pass
    except Exception:
        print('ERROR verifier_environment: unexpected checker/setup failure',file=sys.stderr)
        traceback.print_exc()
        return 2
    finally:
        (LOG/'cli-transcript.json').write_text(json.dumps(TRANSCRIPT,ensure_ascii=False,indent=2))
        (LOG/'checks.json').write_text(json.dumps(dict(total=len(RESULTS),passed=sum(x['passed'] for x in RESULTS),checks=RESULTS),ensure_ascii=False,indent=2))
    return 0 if RESULTS and all(x['passed'] for x in RESULTS) else 1


if __name__=='__main__':
    try:
        status = main()
    except Exception:
        print('ERROR verifier_environment: checker infrastructure or log write failure', file=sys.stderr)
        traceback.print_exc()
        status = 2
    sys.exit(status)
