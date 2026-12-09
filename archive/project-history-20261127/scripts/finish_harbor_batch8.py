"""Summarize immutable native controls and reviewed scope; compact this batch only."""
import ast
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import tarfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'runs/20261126-harbor-batch8'


def read(path): return json.loads(path.read_text())
def write(path, value): path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()


DECISIONS = {
    'nl2-jsonlines': ('contract_clarification', '精确契约待澄清',
        '题面中read()既有逐行读取表述，也有返回整列表的表述；原测试另要求repr含特定包装字符串。空仓库起点合理，但历史生成参考实现不是作者金标准，且最小安装脚手架未验证题面所有文档、依赖和工程要求。',
        '先统一read语义和repr精确格式，再独立复核参考实现覆盖；本轮不改题。', '0.5–2小时；若补工程验收另计1–3小时'),
    'nl2-retrying': ('contract_clarification', '回调时机待澄清',
        '原测试要求after_attempts在前两次失败后调用，最后成功时不再次调用；题面对“每次重试后”的措辞不足以清楚区分这一时机。任务基本范围相符，参考实现同样来自历史生成结果。',
        '明确回调触发时机及参考来源覆盖；不能据此先认定长程难题。', '0.5–1.5小时'),
    'feature-packaging': ('contract_clarification', '格式契约与依赖闭包待澄清',
        '原测试要求输出头名称及折行空格的精确形式，并区分charset=UTF-8与charset=utf-8；题面未把这些精确格式逐项说清。只移植题面参考接口还缺解析、序列化等内部辅助实现，这部分与目标功能有关，不能仅凭移植失败判坏题。',
        '优先审核精确字符串合同；必要的内部辅助函数作为实现责任单列，不静默放宽原测试。', '1–3小时'),
    'evo-requests': ('scope_review_pass', '本轮范围复核通过／通过对照',
        '单个代理URL认证信息丢失修复；原目标测试直接覆盖缺陷，回归测试保持原样，统一入口回归与旧评分一致。',
        '保留作通过对照；不代表整个SWE-EVO难度。', '无需本轮修订'),
    'feature-sympy-nullspace': ('scope_boundary_review', '依赖及验收边界待定',
        '题面列4个DomainMatrix方法，遮蔽跨18个生产文件；原目标文件还直接测试DDM／SDM等接口。只放回4个原始方法仍70项失败；保留旧GPT的4个接口、补回其他原上下文后86项全过。说明原失败不能只归因于这4个接口，仍需判断跨层恢复是否属于题意。',
        '选择保持4个接口范围并补回上下文，或明确加入底层矩阵工作；两条路线均待后续授权，不在本轮修改。', '收窄起点0.5–2小时；补全跨层题面2–4小时'),
    'feature-sympy-inverse': ('scope_boundary_review', '明确接口与额外上下文待定',
        '题面明确只实现列出的接口，但遮蔽涉及46个文件，目标测试含Matrix／DDM／SDM等入口。放回声明接口仍46项失败；保留旧GPT声明接口并恢复其余原上下文后92项通过、25项跳过。内部导入接线与真正超出题面的工作还须分开。',
        '先界定哪些导入／辅助函数属于必要实现，哪些上下文应预先提供；暂缓作能力失败证据。', '收窄起点0.5–2小时；完整补题面约3–6小时'),
    'feature-sympy-puiseux': ('scope_review_pass', '本轮未发现明显范围冲突',
        '要求完整有理数与Puiseux运算系统，测试围绕构造、规范化、表示、算术、幂和求导。参考接口移植缺_pow_pint、_cmp等内部辅助函数时会失败；堆栈均回到目标运算调用链，属于自然实现工作，不能据此判题目有错。此前GPT已两次独立通过，仍不等于DeepSeek难度已标定。',
        '保留作质量候选和通过对照；记录内部辅助实现责任，之后按需做目标模型标定。', '本轮不修订；若希望降低歧义，补说明约0.5–1小时'),
    'feature-sympy-smtlib': ('confirmed_scope_conflict', '确认范围冲突／隔离',
        '实际题面只要求两个数值辅助函数；额外删掉的SMT-LIB类型推断函数使16项测试失败。两个原函数正确仍不能通过；旧独立对照已证明补回无关上下文后GPT两函数可通过。不是单纯缺依赖。',
        '若保留题面，恢复范围外上下文；修后任务较小，是否值得作长程题需重新判断。', '约1–3小时，修后重新标定'),
    'feature-fastapi': ('confirmed_scope_conflict', '确认范围冲突／隔离',
        '题面只要求4个辅助函数，并明确排除更广的注解分析；放入4个原函数及2个包导出后仍5项失败，涉及缺失的注解处理和v2接线。此前保留GPT4函数、恢复其余上下文可通过58项；原始分数未覆盖。',
        '分别解决必要导出接线和被明确排除的上下文缺失；保留题面修起点通常更便宜，但会降低任务工作量。', '约1–3小时，修后重新标定'),
}


def main():
    registry = read(ROOT / 'configs/experiments/harbor-controls.json')['tasks']
    assert len(registry) == 9 and len({c['id'] for c in registry}) == 9
    controls = {}; summaries = []
    for path in sorted(OUT.glob('**/summary.json')):
        d = read(path)
        if d.get('native_harbor') and not d.get('diagnostic_not_model_trial'):
            assert d['baseline_counts_match'] and d['passed_and_failed_test_ids_match']
            assert d['boundary_verified'] and d['frozen_artifact_matches'] and d['separate_verifier_verified']
            assert (d['task_id'], d['mode']) not in controls
            controls[d['task_id'], d['mode']] = (d, path)
            summaries.append(str(path.relative_to(OUT)))
    assert len(controls) == 18
    rows = []; quality = {}
    for case in registry:
        ident = case['id']; task = ROOT / case['path']; p = read(task / 'provenance.json')
        assert sha(task / 'instruction.md') == p['original_prompt_sha256']
        for rel, digest in p['task_input_sha256'].items(): assert sha(task / rel) == digest, (ident, rel)
        oracle, op = controls[ident, 'oracle']; nop, np = controls[ident, 'nop']
        assert oracle['reward'] == 1 and nop['reward'] == 0
        state, label, finding, next_step, effort = DECISIONS[ident]
        quality[ident] = {'quality_state': state, 'quality_label': label,
            'review_level': 'scope_review_only_not_full_publication_audit',
            'finding': finding, 'suggested_next_step': next_step, 'estimated_revision_effort': effort,
            'blocked_for_model_difficulty_screening': state != 'scope_review_pass',
            'formal_task_modified': False, 'new_model_calls': 0,
            'reference_kind': p.get('reference_kind', 'dataset_gold_patch'),
            'oracle_evidence': str(op.relative_to(ROOT)), 'nop_evidence': str(np.relative_to(ROOT))}
        rows.append({'id': ident, 'benchmark': p['benchmark'], 'oracle': {k: oracle[k] for k in ('reward','tests','passed','failures','errors','skipped')},
            'nop': {k: nop[k] for k in ('reward','tests','passed','failures','errors','skipped')}, **quality[ident],
            'source_links': p['source_links']})
    scopes = []
    for file in sorted((OUT / 'scope').glob('*/scope-summary.json')):
        value = read(file); assert value['model_calls'] == 0 and not value['formal_task_modified']
        value['path'] = str(file.relative_to(ROOT)); scopes.append(value)
    assert len(scopes) == 8
    # Diagnostics are explicitly distinct from original model rewards.
    assert sum(x['kind'] == 'declared_original_interfaces_only' for x in scopes) == 6
    assert sum(x['kind'] == 'previous_gpt_interfaces_in_original_context' for x in scopes) == 2
    write(ROOT / 'configs/experiments/harbor-quality-review.json', {'schema_version': 1,
        'review_date': '2026-11-26', 'scope': 'No model calls, no task revisions', 'tasks': quality})
    migration = read(ROOT / 'configs/experiments/harbor-migration.json')
    for c in migration['tasks']:
        c.update(native_status='validated_oracle_nop', native_path='tasks/harbor/' + c['id'],
                 quality_status=quality[c['id']]['quality_label'], quality_state=quality[c['id']]['quality_state'],
                 model_pipeline_validated=False, budget_B50_validated_in_native_pipeline=False)
    write(ROOT / 'configs/experiments/harbor-migration.json', migration)
    write(OUT / 'task-review.json', rows)
    write(OUT / 'batch-summary.json', {'status': 'completed', 'new_tasks_imported': 8,
        'native_tasks_total': 9, 'formal_control_runs': 18, 'scope_diagnostic_runs': 8,
        'model_calls': 0, 'formal_tasks_modified': 0, 'control_evidence': summaries,
        'scope_evidence': [x['path'] for x in scopes], 'quality_counts_all9': dict(Counter(r['quality_state'] for r in rows)),
        'limitations': ['Quality labels describe this scope review, not universal proof of defect-free tasks.',
                        'No new model or native B=50 boundary evaluation.',
                        'Selected tests and adapted environments retain the previous pilot scope; no full author-harness parity claim.']})
    report = ['# 八题原生 Harbor 接入与范围复核\n',
        '日期：2026-11-26。本次新增接入8道，连同requests共9道。**18次正式无模型预检（含requests回归）均与旧评分一致；另做8次独立范围诊断。没有调用被测模型，没有修改正式题面、起始代码或原测试。**\n',
        'oracle是参考解执行，nop是不修改起点。空仓库题在nop中因模块尚未实现而收集失败，是预期起点；不能和缺依赖混为一谈。带跳过的原测试保留原样；不同收集数量不当作完成度。\n',
        '## 逐题结果\n',
        '| 题目 | 参考解 | 空解 | 本轮范围结论 |\n|---|---|---|---|']
    def counts(d):
        return f"{d['passed']}通过、{d['failures']}失败、{d['errors']}错误、{d['skipped']}跳过"
    for r in rows: report.append(f"| {r['id']} | {counts(r['oracle'])} | {counts(r['nop'])} | {r['quality_label']} |")
    report += ['\n本轮新增8题：**1题未发现明显范围冲突，3题需澄清精确契约，2题需决定跨层依赖／验收边界，2题已确认范围冲突。** 这不是把7题直接判成坏题；入库前的问题与处理成本已经具体化。requests继续保留为通过对照。\n',
        '## 怎样理解范围诊断\n',
        '只放回原始参考函数，不等于提供了任意一种完整正确实现。原函数可能调用已被删掉的私有辅助函数；模型可以自己补这些辅助函数，也可以换一种算法。因此，“移植参考函数仍失败”只是信号，还要看缺失部分是否属于题目自然实现责任。\n',
        '| 样本 | 只放回声明接口的原函数 | 原上下文＋旧GPT声明接口 | 解释 |\n|---|---|---|---|',
        '| 零空间 | 16通过、70失败 | 86通过 | 跨18个生产文件，原测试直接包含底层矩阵入口；需明确工作边界 |',
        '| 求逆 | 46通过、46失败、25跳过 | 92通过、25跳过 | 题面限定所列接口，实际还有跨层上下文和导入接线；暂缓归因模型能力 |',
        '| Puiseux | 33通过、10失败、1跳过 | 本轮未追加此对照；此前GPT两次通过 | 失败堆栈回到目标幂、表示、转换等功能的内部辅助方法；未发现明确越界 |',
        '| 数值辅助／SMT-LIB命名样本 | 49通过、16失败、1跳过 | 旧独立对照已通过 | 额外删除了无关打印类型推断上下文，确认冲突 |',
        '| FastAPI（另补2个导出） | 53通过、5失败 | 旧独立对照58通过 | 题面明确排除的注解处理仍被删除，确认冲突；本次另有v2接线缺失 |',
        '| packaging | 3636通过、166失败 | 本轮未做 | 内部解析／写出辅助函数与目标有关；精确格式要求另需澄清 |',
        '\n以上全部是参考辅助诊断，**不能计作GPT新通过、不能覆盖旧模型分数**。临时变体运行后删除，正式题没有修订。\n',
        '## 每题发现与后续工作量\n']
    for r in rows:
        report += [f"### {r['id']}\n", r['finding'] + '\n',
                   f"建议：{r['suggested_next_step']} 预计修订／澄清工作量：{r['estimated_revision_effort']}。这是估计，本轮未实施修订。\n",
                   f"证据：[参考解]({Path(r['oracle_evidence']).relative_to('runs').as_posix()})。\n" if False else
                   f"证据：[参考解](../{r['oracle_evidence']})、[空解](../{r['nop_evidence']})。\n"]
    report += ['## 统一入口及当前边界\n',
        '```sh\n./scripts/bench-python scripts/validate_harbor_tasks.py --list\n./scripts/bench-python scripts/validate_harbor_tasks.py --task feature-packaging\n```\n',
        '不指定task会对已登记9题依次运行oracle/nop，没有选择模型的参数。暂缓题允许做无模型诊断，不等于准许进入模型难度筛选。质量状态见 `configs/experiments/harbor-quality-review.json`；迁移状态见 `configs/experiments/harbor-migration.json`。\n',
        '完整原题处理规则与工时安排见 [流水线和入库规范](benchmark-task-pipeline.md)。新增题应先按题族准备，再统一预检；当前入口支持本批Python任务的原pytest验收布局，不宣称无适配支持所有语言、全部Bench或作者完整轨迹评测。实际模型适配和B=50闸仍未迁入。\n',
        '## 环境、复现与清理\n',
        '复用了原有NL2镜像和共享Python基础镜像；SymPy、FastAPI按旧版本指纹重建依赖。最小镜像没有git，本次改为在可信宿主准备原遮蔽覆盖层、由oracle解包等价参考文件；这是适配器修正，不是改题。所有原测试文件字节校验不变，依赖和镜像指纹另存。\n',
        '8题共享一份约8MB的SymPy原始压缩源码及必要依赖缓存，避免四份整仓库。为后续直接复跑，明确保留两份共享依赖镜像和这一份源码包；它们不是临时解题／验收镜像。其余展开源码、诊断变体、整仓库提交和失败调试副本在保存证据后清理，不执行全局Docker清理。\n',
        '本轮实际单个Harbor控制多在约10–22秒完成；这不含首次适配、依赖重建和语义审核，不能当作新题端到端成本。\n',
        '证据汇总：[批次状态](../runs/20261126-harbor-batch8/batch-summary.json)、[逐题机器记录](../runs/20261126-harbor-batch8/task-review.json)、[最终核查](../runs/20261126-harbor-batch8/completion-check.json)。\n']
    (ROOT / 'docs/harbor-batch8-review-20261126.md').write_text('\n'.join(report))
    # Add reading-only task documentation outside the build context.
    for r in rows:
        task = ROOT / 'tasks/harbor' / r['id']
        if r['id'] == 'evo-requests': continue
        (task / 'README.md').write_text(f"# {r['id']} 原生Harbor任务\n\n原题未修订。原题面、起点和原测试保持不变；参考解与空解已验证。\n\n范围状态：{r['quality_label']}。{r['finding']}\n\n统一入口（项目根目录）：\n\n```sh\n./scripts/bench-python scripts/validate_harbor_tasks.py --task {r['id']}\n```\n\n该入口只运行oracle和nop，不调用模型。`solution/`和`tests/`只供可信控制／验收，不能整体挂载给被测模型。`environment/`只有构建材料，镜像内不保留答案补丁与隐藏测试包。\n\n依赖镜像ID、共享源码位置、原ID及来源链接见provenance.json。参考来源：{r['reference_kind']}。\n\n本轮结论见../../../docs/harbor-batch8-review-20261126.md。\n")
    # Narrow retention: keep native results, score/IDs, manifests and diagnostics;
    # gzip verbose duplicate representations rather than retaining raw checkouts.
    cleanup = {'compressed_logs': [], 'removed_full_checkouts': [], 'setup_failures_compacted': []}
    for p in list(OUT.rglob('*')):
        if p.is_file() and p.name in ('pytest.txt', 'junit.xml'):
            data = p.read_bytes(); target = p.with_suffix(p.suffix + '.gz')
            with gzip.open(target, 'wb', compresslevel=9) as stream: stream.write(data)
            cleanup['compressed_logs'].append({'path': str(p.relative_to(OUT)), 'sha256': hashlib.sha256(data).hexdigest(), 'before_bytes': len(data), 'gzip_bytes': target.stat().st_size})
            p.unlink()
    # Failed packaging oracle due to missing git was an integration error only.
    failed = OUT / 'retrying-packaging-controls/feature-packaging'
    if failed.exists():
        scores = []
        for p in failed.glob('**/verifier/score.json'):
            d = read(p); scores.append({k: d.get(k) for k in ('status','reward','tests','passed','failures','errors','skipped')})
        cleanup['setup_failures_compacted'].append({'path': str(failed.relative_to(OUT)), 'reason': 'Oracle shell required absent git; corrected by equivalent trusted reference archive.', 'raw_score_counts': scores})
        shutil.rmtree(failed)
    # Failed SymPy construction never reached an agent or a score.
    failed = OUT / 'sympy-controls'
    if failed.exists():
        result = read(failed / 'summary.json')
        cleanup['setup_failures_compacted'].append({'path': str(failed.relative_to(OUT)), 'reason': 'Build required absent git; corrected by host-materialized identical masked overlay.', 'error_excerpt': result.get('error','')[:1600]})
        shutil.rmtree(failed)
    for p in list(OUT.glob('**/artifacts/*')):
        if p.is_dir() and p.name in ('testbed','workspace'):
            cleanup['removed_full_checkouts'].append({'path': str(p.relative_to(OUT)), 'logical_bytes': sum(f.stat().st_size for f in p.rglob('*') if f.is_file())})
            shutil.rmtree(p)
    write(OUT / 'retention-summary.json', cleanup)
    # Keep the exact runtime revisions: the only late control change was an
    # extra guard rejecting failed oracle shell commands; grading is unchanged.
    runtime = ROOT / 'scripts/validate_harbor_tasks.py'
    current = runtime.read_text()
    prior = current.replace("    exit_file = trial / 'agent/exit-code.txt'\n    assert not exit_file.exists() or int(exit_file.read_text()) == 0, 'Reference/diagnostic command failed before grading'\n", '')
    with tarfile.open(OUT / 'runtime-sources.tar.gz', 'w:gz') as tar:
        for rel in ['scripts/validate_harbor_tasks.py','scripts/prepare_harbor_batch.py','scripts/review_harbor_scope.py',
                    'scripts/finish_harbor_batch8.py','src/harbor_pytest_verifier_v2.py','src/pilot_boundary.py']:
            tar.add(ROOT / rel, arcname=rel)
        data = prior.encode(); member = tarfile.TarInfo('control-before-extra-oracle-exit-guard.py'); member.size = len(data)
        import io; tar.addfile(member, io.BytesIO(data))
    manifest = {str(p.relative_to(ROOT)): sha(p) for p in (ROOT / 'tasks/harbor').rglob('*') if p.is_file()}
    manifest.update({rel: sha(ROOT / rel) for rel in ['scripts/validate_harbor_tasks.py','scripts/prepare_harbor_batch.py','scripts/review_harbor_scope.py','src/harbor_pytest_verifier_v2.py','configs/experiments/harbor-controls.json','configs/experiments/harbor-quality-review.json']})
    write(OUT / 'runtime-input-manifest.json', manifest)
    print('Finished nine-task registry, scope decisions, Chinese report and compact retention.')


if __name__ == '__main__': main()
