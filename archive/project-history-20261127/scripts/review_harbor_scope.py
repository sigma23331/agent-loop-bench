"""Original-task scope diagnostics in temporary native Harbor oracle variants.

No task is repaired here. Formal task inputs remain byte-identical; diagnostic
variants apply only declared original interfaces and run the unchanged verifier.
"""
import argparse
import ast
import asyncio
import difflib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import prepare_harbor_batch as prep
from scripts import validate_harbor_tasks as native


def declarations(text):
    current = None; result = {}; errors = []
    for token in re.finditer(r'Path:\s*`?(/testbed/[^`\s]+)`?|```python\s*\n(.*?)```', text, re.S):
        if token.group(1):
            current = token.group(1).removeprefix('/testbed/')
        elif current:
            try: tree = ast.parse(token.group(2))
            except SyntaxError as exc:
                errors.append(str(exc)); continue
            names = []
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    names.append(node.name)
                elif isinstance(node, ast.ClassDef):
                    names.extend(node.name + '.' + n.name for n in node.body
                                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
            result.setdefault(current, set()).update(names)
    assert not errors, errors
    return {file: sorted(names) for file, names in result.items()}


def node_index(code):
    functions = {}; classes = {}
    def visit(node, prefix=''):
        if isinstance(node, ast.ClassDef):
            name = prefix + node.name; classes[name] = node
            for child in node.body: visit(child, name + '.')
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(isinstance(d, ast.Name) and d.id == 'overload' for d in node.decorator_list): return
            name = prefix + node.name
            # Runtime methods inside conditional branches can have alternatives.
            # SymPy also defines repeated dispatch functions and conditional
            # implementations. The fixed declared targets here are unique.
            functions[name] = node
        else:
            for child in ast.iter_child_nodes(node): visit(child, prefix)
    visit(ast.parse(code))
    return functions, classes


def slice_function(code, node):
    start = min([node.lineno] + [d.lineno for d in node.decorator_list]) - 1
    return ''.join(code.splitlines(True)[start:node.end_lineno])


def restore_declared(masked, original, names):
    original_index, _ = node_index(original)
    before_functions, _ = node_index(masked)
    result = masked
    for name in names:
        assert name in original_index, name
        functions, classes = node_index(result)
        code = slice_function(original, original_index[name])
        lines = result.splitlines(True)
        if name in functions:
            old = functions[name]
            a = min([old.lineno] + [d.lineno for d in old.decorator_list]) - 1
            lines[a:old.end_lineno] = [code + '\n']
        elif '.' in name:
            owner = name.rsplit('.', 1)[0]
            assert owner in classes, 'Missing class shell: ' + owner
            lines[classes[owner].end_lineno:classes[owner].end_lineno] = ['\n' + code + '\n']
        else:
            lines += ['\n\n' + code + '\n']
        result = ''.join(lines)
    after_functions, _ = node_index(result)
    for name in names:
        assert ast.dump(after_functions[name], include_attributes=False) == ast.dump(original_index[name], include_attributes=False), name
    for name in before_functions.keys() - set(names):
        assert ast.dump(before_functions[name], include_attributes=False) == ast.dump(after_functions[name], include_attributes=False), name
    return result


def source_roots(ident, work):
    if ident.startswith('feature-sympy-'):
        original, _ = prep.sympy_source()
        masked = work / 'masked'; shutil.copytree(original, masked)
        mask = ROOT / 'tasks/pilot' / ident / 'mask.patch'
        prep.run('git', 'apply', str(mask), cwd=masked)
        record = prep.read(ROOT / 'tasks/pilot' / ident / 'intake.json')
        for rel in record['F2P']: (masked / rel).unlink(missing_ok=True)
        prep.clean(masked)
    else:
        original = prep.REF / 'audit/sources' / ident
        masked = prep.REF / 'audit/sources' / (ident + '-start')
    return original, masked


async def review(ident, output, exports=False, previous_context=False):
    case = next(c for c in prep.read(prep.REGISTRY)['tasks'] if c['id'] == ident)
    formal = ROOT / case['path']; provenance = prep.read(formal / 'provenance.json')
    declared = declarations((formal / 'instruction.md').read_text())
    target = output / (ident + ('-previous-gpt-context' if previous_context else '-with-exports' if exports else ''))
    target.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='scope-' + ident + '-', dir=prep.CACHE) as tmp:
        work = Path(tmp); original, masked = source_roots(ident, work)
        assert prep.manifest(masked) == provenance['starter_file_sha256']
        restore_files = {}; patch = []; table = []
        previous_run = None
        if previous_context:
            for metadata in sorted((ROOT / 'runs/20261126-real-pilot').glob('*/metadata.json')):
                m = prep.read(metadata); result = prep.read(metadata.parent / 'summary.json')
                if m['task']['id'] == ident and m['provider'] == 'gpt' and not m.get('probe') and result['status'] == 'scored':
                    previous_run = metadata.parent; break
            assert previous_run, ident
            mask = ROOT / 'tasks/pilot' / ident / 'mask.patch'
            changed = [line[6:] for line in mask.read_text().splitlines() if line.startswith('+++ b/')]
            restore_files.update({rel: (original / rel).read_bytes() for rel in changed if (original / rel).is_file()})
        for rel, names in declared.items():
            before = (masked / rel).read_text()
            if previous_context:
                before_for_restore = (original / rel).read_text()
                gold = (previous_run / 'changes' / rel).read_text()
            else:
                before_for_restore = before; gold = (original / rel).read_text()
            after = restore_declared(before_for_restore, gold, names)
            restore_files[rel] = after.encode()
            before_index, _ = node_index(before)
            for name in names:
                table.append({'path': rel, 'interface': name, 'missing_at_start': name not in before_index})
            patch.extend(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                            fromfile='a/' + rel, tofile='b/' + rel))
        if exports:
            assert ident == 'feature-fastapi'
            rel = 'fastapi/_compat/__init__.py'
            before = (masked / rel).read_text()
            after = before + '\nfrom .main import _get_model_config as _get_model_config\nfrom .main import _is_model_field as _is_model_field\n'
            restore_files[rel] = after.encode()
            patch.extend(difflib.unified_diff(before.splitlines(True), after.splitlines(True), fromfile='a/' + rel, tofile='b/' + rel))
        (target / 'declared-restoration.patch').write_text(''.join(patch))
        prep.write(target / 'declared-interfaces.json', {'declared': declared, 'interfaces': table,
            'package_export_scaffolding': exports, 'formal_task_modified': False, 'model_calls': 0,
            'previous_run': str(previous_run) if previous_run else None, 'original_context_restored': previous_context})
        variant = work / (ident + '-declared-only')
        shutil.copytree(formal, variant)
        shutil.rmtree(variant / 'solution'); (variant / 'solution').mkdir()
        prep.archive_files(restore_files, variant / 'solution/declared.tar.gz')
        (variant / 'solution/solve.sh').write_text('#!/bin/bash\nset -euo pipefail\ntar xzf /solution/declared.tar.gz -C ' + provenance['workspace'] + '\n')
        (variant / 'solution/solve.sh').chmod(0o755)
        p = prep.read(variant / 'provenance.json')
        p['diagnostic_only'] = True
        p['task_input_sha256'] = {str(f.relative_to(variant)): prep.sha(f) for f in sorted(variant.rglob('*')) if f.is_file() and f.name != 'provenance.json'}
        prep.write(variant / 'provenance.json', p)
        c = dict(case, id=ident, path=str(variant), compare_baseline=False)
        score = await native.control(c, 'oracle', target)
        prep.write(target / 'scope-summary.json', {'kind': 'previous_gpt_interfaces_in_original_context' if previous_context else 'declared_original_interfaces_only',
            'model_calls': 0, 'formal_task_modified': False, 'formal_provenance_sha256': prep.sha(formal / 'provenance.json'),
            'package_export_scaffolding': exports, 'declared_interfaces': declared,
            'diagnostic_reward': score['reward'],
            'declared_only_reward': None if previous_context else score['reward'],
            'previous_run': str(previous_run) if previous_run else None, 'test_counts': {k: score[k] for k in ('tests','passed','failures','errors','skipped')},
            'control_summary': str((target / ident / 'oracle/summary.json').relative_to(output)),
            'interpretation': 'Correct declared interfaces are sufficient for this test selection.' if score['reward'] else
                'Declared original implementations alone are insufficient. Review failing dependency paths before judging whether scope is unfair.',
            'warning': 'Oracle-assisted diagnostic, not a model success. No repaired task was published.'})
    return score


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--with-exports', action='store_true')
    parser.add_argument('--previous-gpt-in-original-context', action='store_true')
    args = parser.parse_args()
    os.environ.update(HARBOR_TELEMETRY='0', OTEL_SDK_DISABLED='true', PYTHONDONTWRITEBYTECODE='1')
    asyncio.run(review(args.task, args.output.resolve(), args.with_exports, args.previous_gpt_in_original_context))


if __name__ == '__main__': main()
