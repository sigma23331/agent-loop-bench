"""Attach reviewed three-level paths using the frozen batch300 taxonomy."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
TAXONOMY = Path('/Users/sigma2331/Desktop/\u4ee3\u7801/agent-loop-bench/configs/batch300/taxonomy.json')
LEAVES = {
    'arguably':'DEV.packaging.cli_framework', 'autopep8':'DEV.packaging.formatting',
    'cachier':'UTIL.structures.function_cache', 'cherry':'ML.training.reinforcement_learning',
    'coverage_shield':'DEV.testing.reporting', 'dbutils':'DATA.database.sql_client',
    'dictdatabase':'DATA.storage.key_value', 'docopt-ng':'DEV.packaging.cli_framework',
    'emoji':'TEXT.normalization.emoji_codes', 'gitingest':'DEV.packaging.version_control',
    'graphneuralnetwork':'ML.training.graph_neural_network', 'icecream':'DEV.language.runtime_inspection',
    'mechanicalsoup':'NET.framework.crawling', 'pathlib2':'UTIL.filesystem.operations',
    'pdfplumber-stable':'TEXT.extraction.pdf_content', 'plac':'DEV.packaging.cli_framework',
    'pss':'DEV.language.path_matching', 'pyautogui':'SYS.devices.desktop_controls',
    'pylama':'DEV.language.syntax_tools', 'pyperclip':'SYS.devices.desktop_controls',
    'pysondb-v2':'DATA.database.document', 'pytest-cov':'DEV.testing.pytest_plugins',
    'pytestify':'DEV.language.syntax_tools', 'python-patterns':'DEV.language.compatibility',
    'python-pytest-cases':'DEV.testing.unittest_parameters',
    'pythonprojecttemplate':'SCI.expressions.array_computation',
    'pytorch-grad-cam':'ML.training.model_instrumentation', 'pytz':'SCI.expressions.timezone_calculations',
    'rich-click':'DEV.packaging.cli_framework', 'stable-baselines3':'ML.training.reinforcement_learning',
    'stamina':'UTIL.structures.retry', 'structlog':'OPS.system_management.observability',
    'tqdm':'UTIL.structures.iterator_composition', 'trimming':'DATA.storage.tabular_exchange',
    'tsfresh':'SCI.dataframe.analysis', 'arxiv-mcp-server':'APP.content.content_management',
    'autojump':'SYS.utilities.unix', 'more-Itertools':'UTIL.structures.iterator_composition',
    'mootdx':'DATA.storage.data_interchange', 'uiautomator':'SYS.devices.desktop_controls',
    'wasm-simd':'DEV.language.wasm_simd', 'rust-java-lsp':'DEV.language.language_servers',
    'rust-c-compiler':'DEV.language.compiler',
}


def load_labels():
    labels = {}
    remaining = list(json.loads(TAXONOMY.read_text())['nodes'])
    while remaining:
        node = remaining.pop()
        labels[node['id']] = node['label']
        remaining.extend(node.get('children', []))
    for node in json.loads((HERE / 'taxonomy_additions.json').read_text()):
        assert '.'.join(node['id'].split('.')[:-1]) in labels
        labels[node['id']] = node['label']
    return labels


def attach(row, leaf=None):
    labels = load_labels()
    parts = (leaf or LEAVES[row['instance_id']]).split('.')
    keys = ['.'.join(parts[:i]) for i in range(1, 4)]
    row['category_ids'] = keys
    row['category_labels'] = [labels[key] for key in keys]
    return row


if __name__ == '__main__':
    rows = json.loads((HERE / 'nl2-index.json').read_text())
    for row in rows:
        attach(row)
        location = HERE / 'tasks' / row['task_id'] / 'provenance.json'
        location.write_text(json.dumps(row, ensure_ascii=False, indent=2) + '\n')
    (HERE / 'nl2-index.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2) + '\n')
    (HERE / 'index.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2) + '\n')
    print('Attached taxonomy to', len(rows), 'tasks')
