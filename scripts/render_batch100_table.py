"""Render the one human-reading table from the frozen index and reference review."""
import argparse
from collections import Counter
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'configs/batch100'
TABLE = ROOT / 'docs/batch100-table-20261127.md'
OVERVIEW = ROOT / 'docs/batch100-report-20261127.md'
DIFFICULTIES = {'easy': '简单', 'medium': '中等', 'hard': '困难'}
FUNCTIONAL_TYPES = {
    'data_access_storage': '数据访问与存储',
    'text_document_codec': '文本、文档与编解码',
    'data_structures_validation_config': '数据结构、校验与配置',
    'scientific_data_analysis': '科学计算与数据分析',
    'developer_tools_languages': '开发工具与编程语言',
    'application_network': '应用规则与网络接口',
    'systems_execution': '系统操作与执行控制',
}
DELIVERY_TYPES = {
    'package_from_scratch': '从零实现软件包',
    'standalone_implementation': '实现独立函数或程序',
    'starter_project_completion': '补全给定项目骨架',
    'masked_feature_restoration': '恢复仓库中被移除的功能',
    'existing_repository_change': '修改已有仓库',
}
REFERENCE_TYPES = {
    'original_complete_base_before_mask': '上游实现',
    'official_gold_patch': '官方解',
    'official_patch': '官方解',
    'official_task_solution': '官方解',
    'official_publisher_installation': '官方镜像实现',
    'matched_upstream_adapter': '上游实现',
    'matched_upstream_release': '上游实现',
    'upstream_course_implementation': '公开课程实现',
    'upstream_with_compatibility': '上游实现＋兼容补充',
    'existing_model_submission': '历史模型提交',
    'self_authored': '自建解',
}


def read(path):
    return json.loads(path.read_text())


def link(label, path):
    if not (ROOT / path).exists():
        raise ValueError(f'Missing table link: {path}')
    return f'[{label}](../{path})'


def cell(value):
    return value.replace('|', '\\|').replace('\n', ' ')


def difficulty_table(heading, counts):
    rows = [
        f'| {heading} | ' + ' | '.join(DIFFICULTIES.values()) + ' | 合计 |',
        '|---|---:|---:|---:|---:|',
    ]
    for label, subtotal in counts.items():
        numbers = [subtotal[difficulty] for difficulty in DIFFICULTIES]
        rows.append('| ' + ' | '.join(map(str, [label, *numbers, sum(numbers)])) + ' |')
    return rows


def table_text(index, review):
    tasks = index['tasks']
    view = index['catalogue_view']
    records = {row['display_id']: row for row in review['tasks']}
    expected = {f'T{number:02d}' for number in range(1, 101)}
    if (len(tasks) != 100 or len(review['tasks']) != 100 or set(records) != expected
            or set(view) != expected or {task['display_id'] for task in tasks} != expected):
        raise ValueError('Expected one catalogue and reference row per frozen task')
    stats = review['statistics']
    verified = sum(row['status'] == 'validated' for row in records.values())
    measured = sum('historical_model_result' in task for task in tasks)
    if (index['evidence_totals'] != stats or stats['validated_total'] != verified
            or stats['remaining_without_validated_reference'] != len(tasks) - verified
            or stats['historical_deepseek_flash_b50_tasks'] != measured):
        raise ValueError('Counts differ from the task rows')
    difficulties = Counter(task['difficulty'] for task in tasks)
    difficulty_counts = '、'.join(f'{label} {difficulties[key]} 道' for key, label in DIFFICULTIES.items())
    functional_counts = {label: Counter() for label in FUNCTIONAL_TYPES.values()}
    delivery_counts = {label: Counter() for label in DELIVERY_TYPES.values()}
    source_totals = Counter(task['benchmark'] for task in tasks)
    source_counts = {name: Counter() for name, _ in source_totals.most_common()}
    for task in tasks:
        difficulty = task['difficulty']
        item = view[task['display_id']]
        functional_counts[FUNCTIONAL_TYPES[item['functional_type']]][difficulty] += 1
        delivery_counts[DELIVERY_TYPES[item['delivery_type']]][difficulty] += 1
        source_counts[task['benchmark']][difficulty] += 1
    out = [
        '# 百题总表',
        '',
        f'100 道冻结题，{verified} 道有参考解通过原验收，{len(tasks) - verified} 道尚无通过记录。'
        f'模型实测 {measured} 道，正式满分 '
        f'{sum(task.get("historical_model_result", {}).get("reward") == 1 for task in tasks)} 道。',
        '',
        f'- **静态难度**按题面、改动范围和环境要求估计。{difficulty_counts}。',
        '- **参考解通过**表示隔离的答案从该题冻结起点跑过原 Harbor 评分器，并有空起点对照。'
        '点状态可看证据。离线打包表示改过安装方式，其他适配注明用途。',
        '- **模型实测**填写那一次 DeepSeek Flash + Claude Code 的正式分和实际请求数。空白表示这版题没有该实验记录。',
        '',
        '[项目总览](batch100-report-20261127.md) · [十题行为复核](sample10-feedback-review-20261127.md)'
        ' · [机器索引](../configs/batch100/combined-index.json)'
        ' · [逐题参考解台账](../configs/batch100/reference-review.json)',
        '',
        '## 题型统计',
        '',
        '按题面要求实现的主要功能归类，每题记一类。'
        '例如 T57 的仓库是 FastAPI，这题要求读取模型字段和配置，因此归入数据结构、校验与配置。',
        '',
        *difficulty_table('题型', functional_counts),
        '',
        '数据访问与存储涵盖数据库查询、文件读写和结构化数据交换。文本、文档与编解码涵盖文字处理、文档转换和压缩格式。'
        '开发工具与编程语言涵盖构建、测试和解释器。系统操作与执行控制涵盖内核、并发、调度和重试。',
        '',
        '## 任务形态统计',
        '',
        '按起始代码和交付范围来看同一批题。比如 T38 的题型是「开发工具与编程语言」，任务形态是「补全给定项目骨架」。'
        'T53 的题型是「科学计算与数据分析」，任务形态是「实现独立函数或程序」。',
        '',
        *difficulty_table('任务形态', delivery_counts),
        '',
        '## 题源与难度',
        '',
        *difficulty_table('题源', source_counts),
        '',
        '## 逐题查阅',
        '',
        '| 题号 | 题源 | 要做什么 | 题型 | 任务形态 | 领域 | 静态难度 | 参考解 | 模型实测 | 分数怎么读 |',
        '|---|---|---|---|---|---|---|---|---|---|',
    ]
    for task in tasks:
        identifier = task['display_id']
        item, ref = view[identifier], records[identifier]
        origin = ref.get('origin')
        if ref['status'] == 'validated':
            kind = REFERENCE_TYPES[ref['kind']]
            if ref.get('upstream_version'):
                kind += ' ' + ref['upstream_version']
            adapts = '（离线打包）' if ref.get('packaging_adaptation') else ''
            if ref.get('adapted') and not adapts and ref['kind'] != 'upstream_with_compatibility':
                adapts = item.get('reference_adaptation', '（有适配）')
            summary = ref['controls']['oracle']['summary']
            status = link(f'已验证／{kind}{adapts}', summary)
        else:
            reason = ref.get('reason_zh', '仍需找到可复跑的实现')
            status = (link('尚无通过记录', origin) if origin else '尚无通过记录') + '。' + reason
        result = task.get('historical_model_result')
        measured = (f'{result["reward"]:g} 分 · {result["attempts"]} 请求' if result else '')
        fields = [
            link(identifier, task['task_path'] + '/instruction.md'), task['benchmark'], item['summary'],
            FUNCTIONAL_TYPES[item['functional_type']], DELIVERY_TYPES[item['delivery_type']],
            '／'.join(task['category_labels']),
            DIFFICULTIES[task['difficulty']], status, measured, item.get('scoring_note', ''),
        ]
        out.append('| ' + ' | '.join(map(cell, fields)) + ' |')
    return '\n'.join(out) + '\n'


def overview_with_counts(text, stats):
    marker = '<!-- REFERENCE_COUNTS -->'
    ending = '<!-- /REFERENCE_COUNTS -->'
    before, found, rest = text.partition(marker)
    _, closed, after = rest.partition(ending)
    if not found or not closed:
        raise ValueError('Project overview is missing the reference-count markers')
    paragraph = (
        f'入库时 {stats["validated_at_intake"]} 道已有完整正负对照。'
        f'本轮开始前累计 {stats["validated_before_this_supplement"]} 道通过，'
        f'这次新增 {stats["validated_this_supplement"]} 道。'
        f'目前 **{stats["validated_total"]} 道已验证**，'
        f'还差 **{stats["remaining_without_validated_reference"]} 道**。'
        f'本轮为 {stats["missing_cases_reviewed_this_supplement"]} 个原缺口逐题保留了验收结果或具体卡点。'
    )
    return before + marker + '\n' + paragraph + '\n' + ending + after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    review = read(CONFIG / 'reference-review.json')
    rendered = table_text(read(CONFIG / 'combined-index.json'), review)
    overview = OVERVIEW.read_text()
    updated_overview = overview_with_counts(overview, review['statistics'])
    if args.check:
        if TABLE.read_text() != rendered or overview != updated_overview:
            raise SystemExit('百题总表或总览与机器台账不一致。')
        print('百题总表、项目总览与机器台账一致。')
    else:
        TABLE.write_text(rendered)
        if overview != updated_overview:
            OVERVIEW.write_text(updated_overview)


if __name__ == '__main__':
    main()
