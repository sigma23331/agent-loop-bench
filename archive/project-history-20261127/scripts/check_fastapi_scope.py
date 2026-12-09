"""Isolate the four requested FastAPI interfaces from unrelated masked context."""
import ast,sys,tempfile,shutil,textwrap
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import run_real_pilot as r

TARGETS={'fastapi/_compat/main.py':{'_get_model_config','_is_model_field'},
         'fastapi/_compat/v1.py':{'get_model_fields','with_info_plain_validator_function'}}
def get_functions(code,names):
    lines=code.splitlines(True);out={}
    for n in ast.walk(ast.parse(code)):
        if isinstance(n,ast.FunctionDef)and n.name in names:
            assert n.name not in out
            start=min([n.lineno]+[d.lineno for d in n.decorator_list])-1
            out[n.name]=''.join(lines[start:n.end_lineno])
    assert set(out)==names
    return out
def replace(code,functions):
    lines=code.splitlines(True);edits=[]
    for n in ast.walk(ast.parse(code)):
        if isinstance(n,ast.FunctionDef)and n.name in functions:
            start=min([n.lineno]+[d.lineno for d in n.decorator_list])-1
            edits.append((start,n.end_lineno,functions[n.name]+'\n'))
    assert len(edits)==len(functions)
    for a,b,new in sorted(edits,reverse=True):lines[a:b]=[new]
    return ''.join(lines)

def main():
    case=r.task('feature-fastapi');run=next(p.parent for p in r.SUITE.glob('*gpt-feature-fastapi/summary.json'))
    out=r.SUITE/'diagnostics/feature-fastapi-scope';out.mkdir(parents=True,exist_ok=True)
    base=r.REF/'audit/sources/feature-fastapi'
    with tempfile.TemporaryDirectory(prefix='al-fastapi-scope-',dir=r.CACHE)as tmp:
        work=Path(tmp);only=work/'perfect-only';context=work/'model-with-context'
        r.unpack((r.CACHE/case['id']/'starter.tar.gz').read_bytes(),only)
        shutil.copytree(base,context);r.clean_tree(context)
        for rel,names in TARGETS.items():
            oracle=get_functions((base/rel).read_text(),names)
            supplied=get_functions((run/'changes'/rel).read_text(),names)
            target=only/rel;target.write_text(target.read_text()+'\n\n'+'\n\n'.join(oracle.values())+'\n')
            target=context/rel;target.write_text(replace(target.read_text(),supplied))
        exports=only/'fastapi/_compat/__init__.py'
        exports.write_text(exports.read_text()+'\nfrom .main import _get_model_config as _get_model_config\nfrom .main import _is_model_field as _is_model_field\n')
        r.archive(only,work/'only.tar.gz');a=r.grade(case,(work/'only.tar.gz').read_bytes(),out/'perfect-four-helpers-with-exports')
        r.archive(context,work/'model.tar.gz');b=r.grade(case,(work/'model.tar.gz').read_bytes(),out/'gpt-four-helpers-with-original-context')
        result={'kind':'post_score_oracle_assisted_scope_diagnostic_not_model_trial','model_calls':0,
          'original_run':run.name,'original_reward_unchanged':r.read_json(run/'summary.json')['reward'],
          'declared_interfaces':TARGETS,'perfect_four_helpers_with_exports_reward':a['reward'],
          'gpt_four_helpers_with_original_context_reward':b['reward'],
          'scope_note':'The original prompt explicitly excludes broader annotation analysis; unrelated annotation helpers remain deleted in the provided mask.',
          'test_archive_sha256_unchanged':case['trusted_sha256'],
          'warning':'Oracle-assisted contexts are diagnostics only; never count these as independent model successes.'}
        # JSON cannot serialize sets; keep stable explicit interface lists.
        result['declared_interfaces']={k:sorted(v)for k,v in TARGETS.items()}
        r.write_json(out/'summary.json',result);print(result,flush=True)
if __name__=='__main__':main()
