"""Rank and freeze the first 70 expansion candidates without altering the source catalogue."""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / 'configs/batch50'
CONFIG = ROOT / 'configs/batch100'
RESERVES = ('box', 'freezegun', 'funcy', 'markupsafe', 'python-dotenv',
            'python-fsutil', 'python-slugify')
NL2 = ('fastapi-users', 'flask-restful', 'databases', 'deslib',
       'stable-baselines3', 'pytorch-grad-cam', 'tsfresh', 'ydata-profiling',
       'pandarallel', 'graphneuralnetwork', 'deepdiff', 'more-Itertools',
       'sortedcontainers', 'requests-html', 'tablib', 'xlrd', 'pytz',
       'jsonlines', 'retrying', 'cachier')
EVO = ('pydantic__pydantic_v2.7.1_v2.7.2', 'psf__requests_v2.12.2_v2.12.3',
       'psf__requests_v2.9.0_v2.9.1', 'dask__dask_2024.3.1_2024.4.0',
       'iterative__dvc_3.43.1_3.44.0', 'iterative__dvc_3.15.0_3.15.1',
       'modin-project__modin_0.27.0_0.27.1', 'pydantic__pydantic_v2.7.0_v2.7.1')
FEATURE = (
    ('sympy__sympy.c1097516.test_nullspace', 'sympy__sympy.c1097516.test_inverse',
     'sympy__sympy.c1097516.test_smtlib'),
    ('fastapi__fastapi.02e108d1.test_compat', 'pydantic__pydantic.e1dcaf9e.test_experimental_arguments_schema'),
    ('mwaskom__seaborn.7001ebe7.test_regression', 'mwaskom__seaborn.7001ebe7.test_statistics',
     'mwaskom__seaborn.7001ebe7.test_scales', 'mwaskom__seaborn.7001ebe7.test_distributions',
     'mwaskom__seaborn.7001ebe7.test_line', 'mwaskom__seaborn.7001ebe7.test_bar'),
    ('pydata__xarray.97f3a746.test_coordinate_transform', 'pydata__xarray.97f3a746.test_range_index',
     'pydata__xarray.97f3a746.test_treenode', 'pydata__xarray.97f3a746.test_backends_chunks'),
    ('optuna__optuna.e7c6f1dd.test_heartbeat', 'Netflix__metaflow.b390a8d4.test_stub_generator',
     'mlflow__mlflow.93dab383.test_numpy_dataset', 'mlflow__mlflow.93dab383.test_trace_manager',
     'mlflow__mlflow.93dab383.test_file_store_logged_model',
     'mlflow__mlflow.93dab383.test_dependencies_schema'),
    ('sphinx-doc__sphinx.e347e59c.test_build_gettext', 'sphinx-doc__sphinx.e347e59c.test_ext_math',
     'sphinx-doc__sphinx.e347e59c.test_ext_doctest'),
)
PRO = ('instance_flipt-io__flipt-f1bc91a1', 'instance_flipt-io__flipt-292fdaca',
       'instance_NodeBB__NodeBB-76c6e302', 'instance_element-hq__element-web-33e8edb3',
       'instance_navidrome__navidrome-0130c6dc', 'instance_internetarchive__openlibrary-0a90f9f0',
       'instance_navidrome__navidrome-27875ba2')
LONGCLI = ('61810_thread', 'ap1400_2_hw26', 'cmu15_445_p0')
EXTERNAL = [('marathon', n) for n in ('zstd-decoder', 'jax-pytorch-rewrite')] + [
    ('scicode', n) for n in ('74', '9', '16', '23', '31', '45', '57', '8')
] + [('lancer', '28565_1001')]

SOURCES = {
    'NL2RepoBench': 'nl2', 'SWE-EVO': 'evo', 'FeatureBench V1.1': 'feature',
    'SWE-bench Pro V2': 'pro', 'LongCLI-Bench': 'longcli',
}
REASONS = {
    'nl2': '补领域或分散仓库家族。公开题提供空仓库起点和原验收。',
    'feature': '优先科学或 AI 软件的仓库级特性；从固定提交重建遮蔽起点。',
    'evo': '补仓库版本演进，优先数据或网络软件；使用 release 对和原回归。',
    'pro': '补跨文件仓库修改、回归定位和工程形态；保留官方独立评分。',
    'longcli': '补带起始代码的项目补全和系统实现；检查原评分及回归。',
    'marathon': 'P1 原生 Harbor 实现题；首题跑通后才考虑引入更多。',
    'scicode': 'P1 科学编码；须交付函数，使用发布版输入与数值断言。',
    'lancer': 'P1 IC 实现探针；先核查可独立评分的离线环境和原验收。',
}


def read(path):
    return json.loads(path.read_text())


def find(catalogue, source, key):
    matches = [row for row in catalogue if SOURCES.get(row['benchmark']) == source
               and (row['instance_id'] == key or
                    (source in {'feature', 'pro'} and row['instance_id'].startswith(key)))]
    if source == 'feature':
        matches = [row for row in matches if row['instance_id'].endswith('.lv1')]
    if len(matches) != 1:
        raise ValueError((source, key, [row['instance_id'] for row in matches]))
    return matches[0]


def main():
    if (CONFIG / 'initial-queue.json').exists():
        raise SystemExit('Initial queue already frozen')
    catalogue = read(OLD / 'catalogue.json')
    old = read(OLD / 'selection.json')['selected']
    old_instances = {row['instance_id'] for row in old}
    versions = read(ROOT.parent / 'reference_bench/manifest.json')
    order = [('nl2', 'box'), ('feature', FEATURE[0][0]), ('evo', EVO[0]),
             ('longcli', LONGCLI[0]), *EXTERNAL[:1], ('scicode', '74'),
             ('lancer', '28565_1001')]
    order += [('feature', a) for group in FEATURE for a in group]
    order += [('evo', a) for a in EVO]
    order += [('pro', a) for a in PRO]
    order += [('longcli', a) for a in LONGCLI]
    order += [('nl2', a) for a in (*RESERVES, *NL2)]
    order += EXTERNAL
    chosen = []
    for source, key in dict.fromkeys(order):
        item = {'source': source, 'instance_id': key, 'selection_reason': REASONS[source]}
        if source in SOURCES.values():
            row = find(catalogue, source, key)
            item.update(row)
            assert item['instance_id'] not in old_instances
            item['old_reserve'] = source == 'nl2' and key in RESERVES
            if item['old_reserve']:
                item['selection_reason'] = '旧批通过基础检查的候补。重新导入并独立预检。'
            item['old_repository_peers'] = [
                p['display_id'] for p in old if p['repository'] == row['repository']]
        else:
            item.update(benchmark={'marathon': 'SWE-Marathon', 'scicode': 'SciCode',
                                   'lancer': 'SWE-Lancer Diamond IC'}[source],
                        difficulty='unclassified')
        item['rank'] = len(chosen) + 1
        item['selection_hash'] = hashlib.sha256(
            f"20261127:{source}:{item['instance_id']}".encode()).hexdigest()
        chosen.append(item)
    # Keep every old reserve plus the first considered candidate from all P1 sources.
    # Additional rows are pre-registered substitutions, after the initial 70.
    initial, next_rows = chosen[:70], chosen[70:]
    assert len(initial) == 70 and {a['instance_id'] for a in initial if a.get('old_reserve')} == set(RESERVES)
    for file, value in [('initial-queue.json', initial), ('pending-queue.json', next_rows)]:
        (CONFIG / file).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    print('initial', len(initial), 'pending', len(next_rows))


if __name__ == '__main__':
    main()
