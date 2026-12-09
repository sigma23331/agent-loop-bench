"""Update the expansion ledger and produce verified intake and combined indices."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import batch50_native as baseline
from scripts.annotate_batch50_domains import NL as OLD_NL_LABELS
from scripts.batch100_p1 import P1_LINKS

ROOT = baseline.ROOT
CONFIG = ROOT / 'configs/batch100'
OLD_CONFIG = ROOT / 'configs/batch50'
CONFIG_ARCHIVE = ROOT / 'archive/project-history-20261127'
RUN = ROOT / 'runs/batch100-preflight'
CLASS_NAMES = {'easy': '简单', 'medium': '中等', 'hard': '困难', 'unclassified': '待判'}
TARGET = {'easy': 5, 'medium': 25, 'hard': 20}
GAPS = {'ML', 'SCI', 'NET'}
SEED = 20261127
REFERENCE_DIR = ROOT / 'resources/batch100/references'

NL2_LABELS = {
    'fastapi-users': ('NET', 'framework', 'user_management', 'FastAPI 用户管理'),
    'flask-restful': ('NET', 'framework', 'rest_resources', 'Flask REST 资源'),
    'databases': ('DATA', 'database', 'async_connectors', '异步数据库访问'),
    'deslib': ('ML', 'inference', 'dynamic_selection', '动态集成选择'),
    'stable-baselines3': ('ML', 'training', 'reinforcement_learning', '强化学习训练框架'),
    'pytorch-grad-cam': ('ML', 'evaluation', 'gradient_attribution', '梯度归因'),
    'tsfresh': ('SCI', 'dataframe', 'time_series_features', '时间序列特征提取'),
    'ydata-profiling': ('SCI', 'dataframe', 'exploratory_reports', '探索性分析报告'),
    'pandarallel': ('SCI', 'dataframe', 'parallel_operations', '数据帧并行运算'),
    'graphneuralnetwork': ('ML', 'training', 'graph_neural_networks', '图神经网络'),
    'deepdiff': ('UTIL', 'structures', 'deep_comparison', '嵌套数据比较'),
    'more-Itertools': ('UTIL', 'structures', 'iterator_composition', '迭代器组合'),
    'sortedcontainers': ('UTIL', 'structures', 'sorted_containers', '有序容器'),
    'requests-html': ('NET', 'http', 'html_sessions', 'HTML 会话与解析'),
    'tablib': ('DATA', 'storage', 'tabular_exchange', '表格数据交换'),
    'xlrd': ('DATA', 'storage', 'spreadsheet_reader', '电子表格读取'),
    'pytz': ('UTIL', 'structures', 'time_zones', '时区转换'),
    'jsonlines': ('TEXT', 'parsing', 'json_lines', 'JSON Lines 读写'),
    'retrying': ('UTIL', 'structures', 'retrying', '重试装饰器'),
    'cachier': ('UTIL', 'structures', 'function_cache', '函数结果缓存'),
    'bleach': ('TEXT', 'normalization', 'markup_cleaning', '标记清理'),
    'boltons': ('UTIL', 'structures', 'python_collections', 'Python 通用集合与辅助方法'),
    'decouple': ('UTIL', 'config', 'configuration_values', '配置读取与转换'),
    'wsgidav': ('NET', 'protocol', 'webdav', 'WebDAV 服务'),
    'ftfy': ('TEXT', 'normalization', 'unicode_correction', 'Unicode 文本纠正'),
    'docopt-ng': ('DEV', 'language', 'cli_parsing', '命令行参数解析'),
    'structlog': ('DEV', 'testing', 'structured_logging', '结构化日志'),
    'pathlib2': ('UTIL', 'filesystem', 'pathlib_compat', '路径操作兼容层'),
    'rich-click': ('DEV', 'language', 'rich_cli', '命令行格式化与帮助界面'),
    'tqdm': ('DEV', 'language', 'progress_indicators', '进度显示与执行集成'),
    'emoji': ('TEXT', 'normalization', 'emoji_codes', '表情符号与别名转换'),
    'pypinyin': ('TEXT', 'normalization', 'mandarin_romanization', '中文转写'),
    'autopep8': ('DEV', 'language', 'python_formatting', 'Python 代码格式化'),
    'ipytest': ('DEV', 'testing', 'notebook_pytest', '笔记本测试入口'),
    'unittest-parametrize': ('DEV', 'testing', 'unittest_parameters', '测试参数化'),
    'pysondb-v2': ('DATA', 'database', 'json_records', 'JSON 记录持久化'),
    'verifiers': ('ML', 'evaluation', 'feedback_and_rewards', '模型评测与奖励接口'),
}
SYM_NAMES = {'nullspace': '多项式矩阵零空间', 'inverse': '符号矩阵逆', 'smtlib': 'SMT-LIB 表达式'}
PRO_LABELS = {
    'flipt-io/flipt': ('NET', 'framework', 'flag_service', '功能开关服务'),
    'NodeBB/NodeBB': ('APP', 'content', 'discussion_forum', '论坛功能'),
    'navidrome/navidrome': ('APP', 'content', 'music_library', '音乐库服务'),
    'internetarchive/openlibrary': ('APP', 'content', 'library_catalogue', '馆藏平台功能'),
    'element-hq/element-web': ('APP', 'content', 'chat_client', '聊天客户端'),
}


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, prefix=path.name + '.',
                            suffix='.partial', delete=False) as stream:
        partial = Path(stream.name)
        try:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
            stream.flush()
            partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)


def markdown_cell(value):
    return str(value or '—').replace('|', '\\|').replace('\n', ' ')


def config_location(path):
    archived = CONFIG_ARCHIVE / path.relative_to(ROOT)
    if not path.exists() and not path.is_symlink() and archived.is_file():
        return archived
    return path


def check_old():
    for name, expected in read(CONFIG / 'old-baseline.json')['sha256'].items():
        if baseline.sha(config_location(ROOT / name)) != expected:
            raise ValueError(f'Old frozen index or experiment differs: {name}')
    result = subprocess.run(
        [sys.executable, str(ROOT / 'scripts/validate_batch50.py')],
        check=True, text=True, stdout=subprocess.PIPE,
    )
    return result.stdout.strip()


def label(row, prov):
    source = row['source']
    instance = row['instance_id']
    repo = row.get('repository') or prov.get('repository') or instance
    if source == 'nl2':
        labels = dict(OLD_NL_LABELS, **NL2_LABELS)
        return labels.get(instance)
    if source == 'evo':
        return {
            'psf/requests': ('NET', 'http', 'requests_evolution', 'HTTP 客户端兼容性演进'),
            'pydantic/pydantic': ('UTIL', 'validation', 'model_evolution', '模型与类型校验演进'),
            'dask/dask': ('SCI', 'dataframe', 'distributed_processing', '分布式数组和表格演进'),
            'modin-project/modin': ('SCI', 'dataframe', 'dataframe_compatibility', '数据帧 API 兼容性'),
            'iterative/dvc': ('ML', 'training', 'experiment_versioning', '数据与实验版本演进'),
        }.get(repo)
    if source == 'feature':
        leaf = instance.split('.')[2].removeprefix('test_')
        if repo == 'sympy/sympy':
            return ('SCI', 'symbolic', leaf, SYM_NAMES.get(leaf, leaf))
        if repo == 'mwaskom/seaborn':
            return ('SCI', 'dataframe', 'visualization_' + leaf, '统计绘图／' + leaf)
        if repo in ('pydata/xarray', 'pandas-dev/pandas', 'astropy/astropy'):
            return ('SCI', 'dataframe', leaf, '科学数组与数据分析／' + leaf)
        if repo in ('mlflow/mlflow', 'optuna/optuna', 'Netflix/metaflow',
                    'scikit-learn/scikit-learn', 'Lightning-AI/pytorch-lightning'):
            return ('ML', 'training', leaf, '机器学习开发与实验／' + leaf)
        if repo == 'pydantic/pydantic':
            return ('UTIL', 'validation', leaf, '调用参数模式生成')
        if repo == 'fastapi/fastapi':
            return ('NET', 'framework', leaf, 'Web 框架兼容层')
        if repo == 'sphinx-doc/sphinx':
            return ('DEV', 'documentation', leaf, '文档构建／' + leaf)
        if repo in ('pypa/hatch', 'pypa/packaging'):
            return ('DEV', 'packaging', leaf, 'Python 项目工具／' + leaf)
    if source == 'longcli':
        if instance == '61810_net':
            return ('NET', 'protocol', 'e1000_driver', '虚拟网卡收发与描述符环')
        if instance.startswith('61810_'):
            return ('SYS', 'concurrency', 'user_threads', '用户态线程和调度')
        if instance.startswith('cmu'):
            return ('DATA', 'database', instance, '数据库系统项目')
        if instance.startswith('ap'):
            return ('DEV', 'language', instance, 'C++ 课程项目')
    if source == 'pro':
        return PRO_LABELS.get(repo)
    if source == 'marathon':
        if instance == 'vliw-kernel-optimization':
            return ('SYS', 'utilities', 'vliw_scheduling', 'VLIW 向量指令调度与优化')
        return ('SYS', 'utilities', 'zstd_decoder', 'Zstandard 解码器')
    if source == 'scicode':
        return ('SCI', 'expressions', 'numerical_method_' + instance,
                (ROOT / row['task_path'] / 'instruction.md').read_text().splitlines()[0].removeprefix('# '))
    return None


def difficulty(row, prov, ready):
    tier = row.get('difficulty', 'unclassified')
    confidence = row.get('difficulty_confidence', 'medium')
    metrics = row.get('metrics', {})
    method = 'static-scope-v2'
    if row['source'] in {'feature', 'evo', 'pro'}:
        basis = (
            f"手写补丁 {metrics.get('authored_patch_lines', '未知')} 行，"
            f"{metrics.get('authored_patch_file_count', '未知')} 个文件、"
            f"{metrics.get('authored_patch_directory_count', '未知')} 个目录。"
        )
    elif row['source'] == 'nl2':
        basis = (
            f"从空仓库实现，题面 {metrics.get('prompt_characters', '未知')} 字符，"
            f"{metrics.get('explicit_api_definitions', '未知')} 项显式 API，"
            f"{metrics.get('declared_test_cases', '见静态指标')} 项声明测试。"
        )
    elif row['source'] == 'longcli':
        basis = (f"项目补全。源目录中的实现标记及跨组件要求见原题面，"
                 f"静态指标 {metrics.get('implementation_placeholders', metrics.get('placeholder_count', '待人工判读'))}。")
        if tier == 'unclassified' and row['instance_id'] == '61810_thread':
            tier = 'medium'
            confidence = 'low'
            basis = '按系统题缺失标记的备用口径。公开题面涉及用户态上下文保存与切换、线程调度和共享状态。'
    elif row['source'] == 'marathon':
        tier, confidence = 'hard', 'medium'
        basis = '按系统题备用口径。独立实现帧解析、熵解码、序列重建、校验和及字典支持。'
        if row['instance_id'] == 'vliw-kernel-optimization':
            basis = '按系统题备用口径。单文件需要协调指令槽、向量化、数据依赖和并行访存。原题要求在多输入上正确且标准输入低于 1250 个周期。'
    elif row['source'] == 'scicode':
        cases = sum(prov['test_counts'].values())
        apis = len(prov['test_counts'])
        size = (ROOT / ready['task_path'] / 'instruction.md').stat().st_size
        tier = 'easy' if apis <= 10 and cases <= 100 and size < 50000 else 'medium'
        confidence = 'low'
        basis = f"按旧从零实现阈值分类，{apis} 项函数、{cases} 项数值测试、{size} 字节题面。算法知识门槛另议。"
    else:
        raise ValueError('unclassified sources')
    return tier, confidence, basis, method


def queue():
    names = ('initial-queue.json', 'pending-queue.json', 'additional-queue.json')
    result = {}
    for name in names:
        path = config_location(CONFIG / name)
        if path.is_file():
            for row in read(path):
                key = row['source'] + '-' + row['instance_id']
                result[key] = row
    return result


def sources_for(row, links):
    key = {'FeatureBench V1.1': 'FeatureBench', 'SWE-bench Pro V2': 'SWE-bench Pro'}.get(
        row['benchmark'], row['benchmark'])
    return links[key]


def source_versions(path):
    return {
        source: subprocess.check_output(['git', '-C', str(ROOT.parent / 'reference_bench' / directory),
                                         'rev-parse', 'HEAD'], text=True).strip()
        for source, directory in path.items()
    }


def declared_target_key(row, dataset):
    instance = row['instance_id']
    if row['benchmark'] == 'FeatureBench V1.1':
        item = dataset.get(instance, {})
        return {'acceptance_targets': set(item.get('FAIL_TO_PASS', []))}
    if row['benchmark'] == 'SWE-EVO':
        item = dataset.get(instance, {})
        prs = item.get('PRs')
        if isinstance(prs, str):
            try:
                prs = json.loads(prs)
            except ValueError:
                prs = [prs]
        return {'release_pair': {instance}, 'pull_requests': {
            str(value) for value in (prs or [])}}
    if row['benchmark'] == 'SWE-bench Pro V2':
        return {'upstream_change': {instance.rsplit('-v', 1)[0]}}
    return {'source_goal': {instance.casefold()}}


def repository_group(row):
    if row['benchmark'] == 'SWE-bench Pro V2':
        return row['repository']
    return row['repository_family']


def goal_scope(row, peers, dataset, digest):
    key = declared_target_key(row, dataset)
    matched = []
    for previous in peers:
        other = declared_target_key(previous, dataset)
        equivalent = any(
            values and values <= other.get(kind, set()) for kind, values in key.items()
        )
        if equivalent:
            matched.append(previous['display_id'])
    return {
        'old_shared_goal': bool(matched),
        'old_goal_matches': matched,
        'scope_fingerprint': {kind: sorted(values) for kind, values in key.items()},
        'instruction_sha256': digest,
        'goal_check': '核对相同仓库家族的官方目标测试、修复提交或发行对，并比对冻结题面的指纹。',
    }


def assemble():
    candidates = queue()
    exclusions_file = CONFIG / 'excluded-from-freeze.json'
    exclusions = read(exclusions_file) if exclusions_file.is_file() else {}
    attempts = defaultdict(list)
    for path in sorted((RUN / 'attempts').glob('*/*.json')):
        record = read(path)
        attempts[record['source_key']].append(dict(record, path=str(path.relative_to(ROOT))))
    links = dict(read(OLD_CONFIG / 'source-links.json'), **P1_LINKS)
    taxonomy = read(OLD_CONFIG / 'taxonomy.json')
    top = {entry['id']: entry for entry in taxonomy['nodes']}
    source_commits = source_versions({
        'FeatureBench V1.1': 'FeatureBench', 'NL2RepoBench': 'NL2RepoBench',
        'SWE-bench Pro V2': 'SWE-bench_Pro-os', 'SWE-EVO': 'SWE-EVO', 'LongCLI-Bench': 'longcli-bench'})
    old = read(OLD_CONFIG / 'selection.json')['selected']
    with gzip.open(OLD_CONFIG / 'source-rows.json.gz', 'rt') as source:
        dataset = {item['instance_id']: item
                   for group in json.load(source).values() for item in group}
    old_hashes = {
        baseline.sha(ROOT / row['task_path'] / 'instruction.md'): row['display_id'] for row in old
    }
    ledger = []
    ready = []
    for key, original in candidates.items():
        runs = sorted(attempts.get(key, []), key=lambda entry: entry['attempt'])
        entry = dict(original, source_links=sources_for(original, links), attempts=runs)
        runs_finished = [run for run in runs if run.get('finished')]
        qualified = next((run for run in reversed(runs_finished) if run.get('eligible')), None)
        entry['state'] = (
            'ready' if qualified else runs[-1]['status'] if runs else 'pending')
        entry['latest_reasons'] = runs[-1].get('reasons', []) if runs else []
        if key in exclusions:
            removal = exclusions[key]
            entry.update(state='deferred', latest_reasons=[removal['reason']],
                         frozen_exclusion=removal)
        elif qualified:
            entry['task_path'] = qualified['task_path']
            path = ROOT / qualified['task_path']
            prov = read(path / 'provenance.json')
            cat = label(entry, prov)
            if not cat:
                entry.update(state='scope_pending', latest_reasons=['暂无可核对的任务功能分类。'])
            elif (old_id := old_hashes.get(baseline.sha(path / 'instruction.md'))):
                entry.update(state='duplicate', latest_reasons=[f'题面 SHA-256 与旧题 {old_id} 一致。'])
            else:
                a, b, c, title = cat
                middle = next(value for value in top[a]['children'] if value['id'] == f'{a}.{b}')
                leaf = f'{a}.{b}.{c}'
                existing = next((value for value in middle.get('children', []) if value['id'] == leaf), None)
                if existing:
                    title = existing['label']
                else:
                    middle.setdefault('children', []).append({'id': leaf, 'label': title})
                tier, confidence, basis, method = difficulty(entry, prov, qualified)
                row = {field: value for field, value in entry.items()
                       if field not in {'attempts', 'latest_reasons', 'state'}}
                repo = entry.get('repository') or prov.get('repository') or entry['instance_id']
                family = repo
                if entry['source'] == 'longcli' and entry['instance_id'].startswith('61810_'):
                    family = 'mit-pdos/xv6-riscv-course-family'
                peers = [x for x in old if repository_group(x) == family]
                report = goal_scope(row, peers, dataset, baseline.sha(path / 'instruction.md'))
                row.update(
                    repository=repo, repository_family=family,
                    category_ids=[a, f'{a}.{b}', leaf],
                    category_labels=[top[a]['label'], middle['label'], title],
                    classification_basis='按题面要求实现的功能归类。',
                    difficulty=tier, difficulty_confidence=confidence, difficulty_basis=basis,
                    difficulty_policy=method, model_calibration='not_run', model_calls=0,
                    reference_evidence='A' if qualified['reference_available'] else 'B',
                    reference_kind=prov['reference_kind'], controls=qualified['controls'],
                    preflight_attempt=qualified['attempt'], preflight_details=qualified['scoring_details'],
                    task_id=qualified['task_id'],
                    source_commit=prov.get('source_commit') or source_commits.get(entry['benchmark']),
                    base_commit=prov.get('base_commit') or entry.get('base_commit'),
                    **report,
                )
                row['task_form'] = row.get('task_form') or 'from_scratch'
                row['old_repository_peers'] = [x['display_id'] for x in peers]
                if report['old_shared_goal']:
                    entry.update(state='duplicate',
                                 latest_reasons=['可能共享旧题目标 ' + ', '.join(report['old_goal_matches'])])
                else:
                    ready.append(row)
        ledger.append(entry)
    return ledger, ready, taxonomy, attempts


def choose(ready):
    available = [row for row in ready if row['difficulty'] in TARGET]
    chosen = []
    counts = Counter()
    domains = Counter()
    forms = Counter()
    families = Counter()
    sources = Counter()
    hashes = set()
    while len(chosen) < 50:
        possible = []
        for candidate in available:
            if candidate['instruction_sha256'] in hashes:
                continue
            duplicate = False
            for existing in chosen:
                if existing['repository_family'] != candidate['repository_family']:
                    continue
                for key, targets in candidate['scope_fingerprint'].items():
                    prior = set(existing['scope_fingerprint'].get(key, []))
                    if targets and prior and (set(targets) <= prior or prior <= set(targets)):
                        duplicate = True
            if not duplicate:
                possible.append(candidate)
        if not possible:
            break
        def priority(row):
            tier = row['difficulty']
            domain = row['category_ids'][0]
            form = row['task_form']
            family = row['repository_family']
            source = row['benchmark']
            return (
                counts[tier] >= TARGET[tier], sources[source] > 0,
                not (form == 'repository_evolution' or domain in GAPS),
                row['reference_evidence'] != 'A',
                families[family] >= 3, domains[domain], sources[source], forms[form],
                row['rank'], row['selection_hash'],
            )
        row = min(possible, key=priority)
        chosen.append(row)
        available.remove(row)
        hashes.add(row['instruction_sha256'])
        counts[row['difficulty']] += 1
        domains[row['category_ids'][0]] += 1
        forms[row['task_form']] += 1
        families[row['repository_family']] += 1
        sources[row['benchmark']] += 1
    return chosen


def sample_plan(rows):
    seen = [set(), set(), set()]
    pending = list(rows)
    sampled = []
    for _ in range(min(10, len(rows))):
        def priority(row):
            values = (row['benchmark'], row['difficulty'], row['reference_evidence'])
            novelty = tuple(value in seen[i] for i, value in enumerate(values))
            tie = hashlib.sha256(f"{SEED}:{row['task_id']}".encode()).hexdigest()
            return (sum(novelty), novelty, tie)
        row = min(pending, key=priority)
        values = (row['benchmark'], row['difficulty'], row['reference_evidence'])
        for i, value in enumerate(values):
            seen[i].add(value)
        sampled.append({key: row[key] for key in ('display_id', 'task_id', 'task_path', 'benchmark',
                       'difficulty', 'reference_evidence', 'instruction_sha256')})
        pending.remove(row)
    return {'seed': SEED, 'locked_at': baseline.now(), 'selection': sampled, 'substitutions': [],
            'algorithm': 'Greedy unrepresented source/difficulty/reference evidence strata, then fixed-seed SHA-256 tie-break.',
            'details_inspected_at_lock': False}


def history():
    execution = read(ROOT / 'configs/experiments/batch50-sample10-execution-20261127.json')
    results = read(ROOT / 'runs/20261127-sample10/results.json')['results']
    old_rows = read(OLD_CONFIG / 'selection.json')['selected']
    notes = defaultdict(list)
    for change in execution['substitutions']:
        notes[change['original']].append(dict(change,
            evidence='configs/experiments/batch50-sample10-execution-20261127.json'))
    notes['T07'].append({'status': 'formal_reward_0_patch_conflict',
                         'diagnostic_reward': 1,
                         'evidence': 'runs/20261127-sample10/T07-diagnostic.json'})
    scope_risks = {
        'T04': '题面例子归一为普通空格，原断言要求保留换行；其余精确接口分组见复核。',
        'T16': '两项 id0 为题面明确要求；直接调用未列接口 apply_source_workaround 的范围存疑。',
        'T23': '提前退出的控制器结果为空；无法据此判断主动交卷意图。',
        'T32': '正式唯一失败为 discriminator 缺失；发布说明线索间接，本地 R47 为另一组断言。',
        'T33': '原评分只指定三条 F2P，P2P 为空；R19–22 的额外公开失败单列。',
        'T37': '26 项 Self 范围内的失败与 85 项跨文件回归计数分别保留。',
        'T48': '异步谓词的精确导出位置及函数.retry 的统计归属需独立复核。',
    }
    for identifier, summary in scope_risks.items():
        notes[identifier].append({'status': 'behavior_or_scoring_scope_observation',
                                  'summary': summary,
                                  'evidence': 'docs/sample10-feedback-review-20261127.md'})
    for row in old_rows:
        identifier = row['display_id']
        row['batch_selection_pointer'] = 'configs/batch50/selection.json'
        row['repository_group'] = repository_group(row)
        row['reference_evidence'] = 'A' if row['reference_available'] else 'B'
        row['historical_observations'] = notes[identifier]
        result = next((record for record in results if record['id'] == identifier), None)
        if result:
            row['historical_model_result'] = {
                k: result[k] for k in ('id', 'reward', 'model', 'attempts', 'verifier', 'stop')}
            row['historical_model_result']['evidence'] = 'runs/20261127-sample10/results.json'
    return old_rows


def markdown_table(path, rows, add_ids):
    path.parent.mkdir(parents=True, exist_ok=True)
    header = '# 冻结百题总表' if add_ids else '# 百题扩容预检进度'
    table = [header, '', '| 题号 | 题源 | 实例 | 三级分类 | 题型 | 静态难度 | 证据 |',
             '|---|---|---|---|---|---|---|']
    for row in rows:
        values = [row.get('display_id'), row['benchmark'], row['instance_id'],
                  ' / '.join(row['category_labels']), row['task_form'],
                  CLASS_NAMES[row['difficulty']], row['reference_evidence']]
        table.append('| ' + ' | '.join(markdown_cell(x) for x in values) + ' |')
    path.write_text('\n'.join(table) + '\n')


def isolate_references(chosen):
    from shutil import move

    locked = []
    for row in chosen:
        if row['reference_evidence'] != 'A':
            continue
        task = ROOT / row['task_path']
        original_solution = task / 'solution'
        where = REFERENCE_DIR / row['display_id']
        where.mkdir(parents=True, exist_ok=True)
        solution = where / 'solution'
        if original_solution.is_dir() and not solution.exists():
            move(original_solution, solution)
        if original_solution.exists() or not (solution / 'solve.sh').is_file():
            raise ValueError(f'Unverifiable reference isolation for {row["display_id"]}')
        provenance = read(task / 'provenance.json')
        record = {
            'display_id': row['display_id'], 'task_id': row['task_id'],
            'kind': row['reference_kind'], 'source_links': row['source_links'],
            'source_commit': row['source_commit'], 'base_commit': row.get('base_commit'),
            'reference_source': provenance.get('reference_source'),
            'original_reference_sha256': (provenance.get('reference_patch_sha256')
                                          or provenance.get('original_solution_sha256')),
            'solution': str(solution.relative_to(ROOT)), 'solution_sha256': baseline.files(solution),
            'controls': row['controls'], 'status': 'validated', 'model_calls': 0,
        }
        record['adapted'] = row['reference_kind'] in {
            'matched_upstream_adapter', 'original_complete_base_before_mask', 'official_patch'}
        record['adaptation_notes'] = provenance.get('adaptations', [])
        write(where / 'origin.json', record)
        row['reference_index'] = str((where / 'origin.json').relative_to(ROOT))
        locked.append(record)
    write(REFERENCE_DIR / 'intake-index.json', locked)


def main():
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument('--freeze', action='store_true')
    args = command.parse_args()
    ledger, ready, taxonomy, attempts = assemble()
    chosen = choose(ready)
    if args.freeze and len(chosen) != 50:
        raise SystemExit(f'Need 50 qualified, currently {len(chosen)}')
    selection_path = CONFIG / 'selection.json'
    if args.freeze and selection_path.exists():
        raise SystemExit('Selection is already frozen')
    selected_rows = read(selection_path)['selected'] if selection_path.is_file() else []
    if args.freeze:
        for number, row in enumerate(chosen, 51):
            row['display_id'] = f'T{number}'
        selected_rows = chosen
    if selected_rows:
        keys = {row['task_id']: row['display_id'] for row in selected_rows}
        for candidate in ledger:
            case = candidate.get('task_path')
            active_id = keys.get(Path(case).name) if case else None
            if active_id:
                candidate.update(selection_disposition='selected', display_id=active_id)
            elif candidate['state'] == 'ready':
                candidate['selection_disposition'] = 'qualified_reserve'
    state = {
        'clock': baseline.now(), 'target_new': 50, 'target_total': 100, 'static_ready': len(ready),
        'unique_attempted': len(attempts), 'preparation_attempts': sum(len(x) for x in attempts.values()),
        'native_trial_count': len(list((RUN / 'controls').glob('**/summary.json'))),
        'ready_difficulty_counts': dict(Counter(x['difficulty'] for x in ready)),
        'ready_source_counts': dict(Counter(x['benchmark'] for x in ready)),
        'ready_domain_counts': dict(Counter(x['category_ids'][0] for x in ready)),
        'ready_form_counts': dict(Counter(x['task_form'] for x in ready)),
        'ready_repository_counts': dict(Counter(x['repository_family'] for x in ready)),
        'ready_reference_counts': dict(Counter(x['reference_evidence'] for x in ready)),
        'preflight_states': dict(Counter(x['state'] for x in ledger)), 'model_calls': 0,
        'remaining_candidates': [x['source'] + ':' + x['instance_id'] for x in ledger if x['state'] == 'pending'],
    }
    write(CONFIG / 'candidate-ledger.json', ledger)
    write(CONFIG / 'progress.json', state)
    write(CONFIG / 'taxonomy.json', taxonomy)
    markdown_table(RUN / 'checkpoint-progress.md', selected_rows or chosen, add_ids=False)
    if args.freeze:
        old_check = check_old()
        isolate_references(chosen)
        manifest = []
        for row in chosen:
            path = ROOT / row['task_path']
            manifest.append({
                'display_id': row['display_id'], 'task_id': row['task_id'],
                'task_path': row['task_path'], 'task_inputs': baseline.files(path),
                'base_image_id': read(path / 'preflight-case.json')['base_image_id'],
                'control_paths': row['controls'],
            })
        merged = history() + chosen
        assert len({row['display_id'] for row in merged}) == 100
        assert len({row['instance_id'] for row in merged}) == 100
        write(CONFIG / 'selection.json', {
            'batch_id': '20261127-expansion-50', 'model_calls': 0, 'new_count': 50,
            'difficulty_target': TARGET, 'difficulty_actual': dict(Counter(row['difficulty'] for row in chosen)),
            'selected': chosen, 'state': 'selected_pending_deep_audit',
        })
        write(CONFIG / 'final-manifest.json', {'task_count': 50, 'frozen_old_integrity': old_check, 'tasks': manifest})
        write(CONFIG / 'combined-index.json', {'task_count': 100, 'tasks': merged})
        write(CONFIG / 'audit-sample.json', sample_plan(chosen))
        markdown_table(ROOT / 'docs/batch100-table-20261127.md', merged, add_ids=True)
    print(json.dumps({k: v for k, v in state.items() if k != 'remaining_candidates'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
