"""Oracle-assisted post-score scope check; no model calls, no score overwrite."""
import ast,json,shutil,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import run_real_pilot as r

TARGETS={'_decimal_to_Rational_prec','int_valued'}
def functions(code):
    lines=code.splitlines(True);out={}
    for n in ast.parse(code).body:
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))and n.name in TARGETS:
            start=min([n.lineno]+[d.lineno for d in n.decorator_list])-1
            out[n.name]=''.join(lines[start:n.end_lineno])
    if set(out)!=TARGETS:raise ValueError('Could not identify the two declared helper implementations')
    return out
def replace_functions(code,replacements):
    lines=code.splitlines(True);repls=[]
    for n in ast.parse(code).body:
        if isinstance(n,ast.FunctionDef)and n.name in replacements:
            start=min([n.lineno]+[d.lineno for d in n.decorator_list])-1
            repls.append((start,n.end_lineno,replacements[n.name]+'\n'))
    assert len(repls)==2
    for start,end,value in sorted(repls,reverse=True):lines[start:end]=[value]
    return ''.join(lines)

def main():
    case=r.task('feature-sympy-smtlib');run=next(p.parent for p in r.SUITE.glob('*gpt-feature-sympy-smtlib/summary.json'))
    out=r.SUITE/'diagnostics/feature-sympy-smtlib-scope';out.mkdir(parents=True,exist_ok=True)
    candidate=(run/'changes/sympy/core/numbers.py').read_text();candidate_targets=functions(candidate)
    prompt=Path(case['prompt_source']).read_text();assert '_auto_infer_smtlib_types'not in prompt
    with tempfile.TemporaryDirectory(prefix='al-scope-check-',dir=r.CACHE)as tmp:
        work=Path(tmp);gold=work/'gold';only=work/'only';model_context=work/'model-with-context'
        r.unpack((r.CACHE/case['id']/'starter.tar.gz').read_bytes(),gold)
        r.cmd(['git','apply','--reverse',str(r.ROOT/'tasks/pilot/feature-sympy-smtlib/mask.patch')],cwd=gold)
        original_targets=functions((gold/'sympy/core/numbers.py').read_text())
        # Perfect implementations of exactly the two requested helpers in the real masked start.
        r.unpack((r.CACHE/case['id']/'starter.tar.gz').read_bytes(),only)
        file=only/'sympy/core/numbers.py';file.write_text(file.read_text()+'\n\n'+'\n\n'.join(original_targets.values())+'\n')
        r.archive(only,work/'only.tar.gz')
        a=r.grade(case,(work/'only.tar.gz').read_bytes(),out/'perfect-declared-helpers-only')
        # Preserve GPT's actual two implementations, restore every other masked context function.
        shutil.copytree(gold,model_context)
        file=model_context/'sympy/core/numbers.py';file.write_text(replace_functions(file.read_text(),candidate_targets))
        r.archive(model_context,work/'model.tar.gz')
        b=r.grade(case,(work/'model.tar.gz').read_bytes(),out/'gpt-helpers-with-original-context')
        r.archive(gold,work/'gold.tar.gz')
        c=r.grade(case,(work/'gold.tar.gz').read_bytes(),out/'full-original-control')
        result={'kind':'post_score_oracle_assisted_scope_diagnostic_not_model_trial','model_calls':0,
          'original_run':run.name,'original_score_unchanged':r.read_json(run/'summary.json')['reward'],
          'declared_helpers':sorted(TARGETS),'missing_context_symbol_not_in_prompt':'_auto_infer_smtlib_types',
          'perfect_declared_helpers_only_reward':a['reward'],'gpt_helpers_with_original_context_reward':b['reward'],
          'full_original_control_reward':c['reward'],
          'test_archive_sha256_unchanged':case['trusted_sha256'],
          'conclusion':'Scope mismatch confirmed: perfect declared helpers still fail; GPT helpers pass when unrelated masked context is restored.'if a['reward']==0 and b['reward']==1 and c['reward']==1 else'Further review required',
          'warning':'Oracle-assisted contexts are diagnostic artifacts only; do not count them as model successes or feed them into later trials.'}
        r.write_json(out/'summary.json',result);print(json.dumps(result,ensure_ascii=False),flush=True)
    print('Temporary expanded source and diagnostic archives removed.',flush=True)
if __name__=='__main__':main()
