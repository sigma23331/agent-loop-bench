"""Reuse SWE-EVO's original test selection/log parser/grading functions verbatim."""
import ast,json,hashlib,shutil,sys
from pathlib import Path
R=Path(__file__).resolve().parents[1];S=R.parent/'reference_bench/SWE-EVO/SWE-bench/swebench/harness';sys.path.insert(0,str(R));from scripts import batch50_native as b

def extract(path,names):
 text=path.read_text();tree=ast.parse(text);found={n.name:ast.get_source_segment(text,n) for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in names}
 for n in tree.body:
  if isinstance(n,ast.Assign):
   for t in n.targets:
    if isinstance(t,ast.Name) and t.id in names:found[t.id]=ast.get_source_segment(text,n)
 assert set(names)<=set(found),(names,found.keys());return [found[x] for x in names]
def vendor():
 parts=['from __future__ import annotations','from enum import Enum','from typing import Any','import re']
 parts+=extract(S/'constants/__init__.py',['TestStatus','EvalType','ResolvedStatus','FAIL_TO_PASS','PASS_TO_PASS','FAIL_TO_FAIL','PASS_TO_FAIL','NON_TEST_EXTS'])
 parts+=extract(S/'log_parsers/python_swegym.py',['parse_log_pytest','parse_log_pytest_options','parse_log_pytest_pydantic'])
 parts+=extract(S/'grading.py',['test_passed','test_failed','get_eval_tests_report','compute_fail_to_pass','compute_pass_to_pass','get_resolution_status'])
 parts+=extract(S/'test_spec/python.py',['get_test_directives'])
 p=R/'src/swe_evo_original_grading.py';p.write_text('\n\n'.join(parts)+'\n');return p
if __name__=='__main__':
 original=vendor();import importlib.util,gzip,shlex
 spec=importlib.util.spec_from_file_location('original_grading',original);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 rows=json.load(gzip.open(b.CFG/'source-rows.json.gz','rt'))['evo']
 for task in b.TASKS.glob('evo-*'):
  if not (task/'preflight-case.json').exists():continue
  prov=b.read(task/'provenance.json');row=next(x for x in rows if x['instance_id']==prov['instance_id']);path=task/'tests/verifier-spec.json';v=b.read(path);v['test_files']=m.get_test_directives(row);v['original_pytest_args']=shlex.split(row['test_cmds'])[1:]+['-W','default::DeprecationWarning','-W','default::pytest.PytestDeprecationWarning'];v['official_evo_parser']=row['log_parser'];v['official_evo_required']={'FAIL_TO_PASS':row['FAIL_TO_PASS'],'PASS_TO_PASS':row['PASS_TO_PASS']};v['official_evo_grading_sha256']=b.sha(original)
  b.write(path,v);shutil.copyfile(original,task/'tests/original_evo_grading.py');shutil.copyfile(R/'src/harbor_pytest_verifier_v3.py',task/'tests/check.py');print('EVO_ORIGINAL_GRADING',task.name,len(v['test_files']),flush=True)
