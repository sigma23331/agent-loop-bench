"""Assemble approved static Harbor packages into a new release tree."""
import hashlib
import json
import os
import shutil
import re
from collections import Counter
from pathlib import Path

from distribution import BANDS, PILOT_IDS, allocate, old_form
from overlap import audit
from verify_release import verify, digest

BUILD = Path(__file__).resolve().parent
BASE = Path('/Users/sigma2331/Desktop/代码/agent-loop-bench')
CLOUD = Path('/private/tmp/agent-loop-data-static-e75473/production')
STAGE = BUILD / 'stage'
RELEASE = BUILD / 'release'
CONFIG = RELEASE / 'configs/batch300'
PACKAGE = RELEASE / 'tasks/batch300'
DOCS = RELEASE / 'docs/batch300'
BAND_NAMES = {'easy':'简单', 'medium':'中等', 'hard':'困难'}
FUNCTIONS = {
    'APP':'application_network', 'NET':'application_network', 'DATA':'data_access_storage',
    'DEV':'developer_tools_languages', 'ML':'scientific_data_analysis', 'SCI':'scientific_data_analysis',
    'UTIL':'data_structures_validation_config','OPS':'systems_execution','SYS':'systems_execution',
    'TEXT':'text_document_codec',
}
SMITH_CATEGORY = {'文本、文档与编解码':'TEXT','开发工具与编程语言':'DEV','科学计算与数据分析':'SCI',
                  '应用规则与网络接口':'NET','数据访问与存储':'DATA','系统操作与执行控制':'SYS',
                  '数据结构、校验与配置':'UTIL'}


def load(path):
    return json.loads(path.read_text())


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def cell(value):
    return ' '.join(str(value).split()).replace('|', r'\|')


def linked_copy(source, destination):
    """All staging paths are on the same volume. Retain a single copy of each file."""
    shutil.copytree(source, destination, copy_function=os.link)


def main():
    CONFIG.mkdir(parents=True, exist_ok=True)
    PACKAGE.mkdir(parents=True, exist_ok=True)
    DOCS.mkdir(parents=True, exist_ok=True)
    old_index = load(BASE/'configs/batch100/combined-index.json')
    old = old_index['tasks']
    view = dict(old_index['catalogue_view'])
    old_counts = Counter((old_form(row, view), row['difficulty']) for row in old)
    targets = load(BUILD / 'allocation-input.json')
    train = [json.loads(line) for f in sorted(CLOUD.glob('batch-??.jsonl')) for line in f.read_text().splitlines()]
    train_by_id = {x['task_id']: x for x in train}
    assert len(train_by_id) == len(train) == 1000
    reviews_path = BUILD / 'smith-review.json'
    reviews = load(reviews_path) if reviews_path.exists() else {}
    pool = []
    for source, path in [('D', 'denovo-index.json'), ('S','smith-index.json')]:
        for item in load(STAGE/path):
            row = dict(item, pool=source)
            if source == 'S' and item['instance_id'] in reviews:
                reviewed = reviews[item['instance_id']]
                for key in ('goal','anchor_id','anchor_basis','difficulty','difficulty_basis','difficulty_confidence'):
                    if reviewed.get(key):
                        row[key] = reviewed[key]
            if row['difficulty'] not in BANDS:
                raise ValueError(row['instance_id'])
            pool.append(row)
    exclude_path = BUILD / 'review-exclusions.json'
    excluded = load(exclude_path) if exclude_path.exists() else {}
    excluded.update({k:v.get('reason','独立复核暂缓') for k,v in reviews.items() if v.get('reject')})
    selected = allocate([r for r in pool if r['instance_id'] not in excluded], old_counts, targets)
    # Interleave sources within each freeze checkpoint.
    selected.sort(key=lambda r: (r['instance_id'] not in PILOT_IDS, hashlib.sha256(('release-order:' + r['instance_id']).encode()).hexdigest()))
    anchors, frozen, new = [], [], []
    labels = {n['id']:n['label'] for n in load(BASE/'configs/batch100/taxonomy.json')['nodes']}
    classification = load(BUILD/'taxonomy-map.json') if (BUILD/'taxonomy-map.json').exists() else {}
    for i, item in enumerate(selected, 101):
        id_ = f'T{i}'
        src = STAGE/item['task_path']
        assert src.is_dir(), src
        dst = PACKAGE/item['task_id']
        if not dst.exists():
            linked_copy(src, dst)
        form = 'from_scratch' if item['pool']=='D' else 'repository_change'
        category = item.get('category_ids', [SMITH_CATEGORY.get(item.get('taxonomy'))])
        mapping = classification.get(item['instance_id'],{})
        assert len(mapping.get('category_ids',[])) == len(mapping.get('category_labels',[])) == 3, item['instance_id']
        category = mapping.get('category_ids',category)
        if not category or category[0] not in labels:
            raise ValueError((id_,category))
        if item['pool'] == 'S':
            # Replace these two files independently of their temporary staging hard links.
            t = dst/'task.toml'
            original = t.read_text()
            current = re.sub(r'(?m)^difficulty = ".*"$', 'difficulty = "' + item['difficulty'] + '"', original)
            current = re.sub(r'(?m)^difficulty_confidence = ".*"$', 'difficulty_confidence = "' + item['difficulty_confidence'] + '"', current)
            temp = t.with_suffix('.toml.tmp')
            temp.write_text(current)
            temp.replace(t)
            f = dst/'provenance.json'
            v = load(f)
            v['builder_scope_rating'] = dict(difficulty=v['difficulty'],basis=v['difficulty_basis'])
            for key in ('goal','anchor_id','anchor_basis','difficulty','difficulty_basis','difficulty_confidence'):
                v[key] = item[key]
            v['files_sha256']['task.toml'] = digest(t)
            temp = f.with_suffix('.json.tmp')
            save(temp,v)
            temp.replace(f)
        f = dst/'provenance.json'
        v = load(f)
        v['category_ids'] = category
        v['category_labels'] = mapping['category_labels']
        v['catalogue_functional_type'] = mapping['functional_type']
        temp = f.with_suffix('.json.tmp')
        save(temp,v)
        temp.replace(f)
        anchor = item['anchor_id']
        assert anchor in train_by_id, (id_,anchor)
        assert item['instance_id'] not in train_by_id
        bundle = {str(p.relative_to(dst)):digest(p) for p in sorted(dst.rglob('*')) if p.is_file()}
        row = dict(display_id=id_,task_id=item['task_id'],instance_id=item['instance_id'],
                   task_path=f"tasks/batch300/{item['task_id']}", benchmark=item['benchmark'],
                   repository=item['repository'],repository_family=item['repository'].lower(),
                   source=item['pool'],task_form=form,difficulty=item['difficulty'],difficulty_confidence=item['difficulty_confidence'],
                   category_ids=category,category_labels=mapping.get('category_labels',[labels[category[0]]]),
                   difficulty_basis=item['difficulty_basis'], goal=item['goal'], pool=item['pool'],
                   instruction_sha256=bundle['instruction.md'], model_calls=0, controls={},
                   preflight_status='static_checked_runtime_pending', reference_evidence='not_replayed',
                   reference_status='not_validated',historical_observations=[],
                   base_commit=item.get('parent_commit') or item.get('source',{}).get('start_commit'),
                   source_links={'repository':'https://github.com/'+item['repository'],
                                 'dataset':'https://huggingface.co/datasets/'+('AweAI-Team/DeNovoSWE' if item['pool']=='D' else 'SWE-bench/SWE-smith')},
                   selection_status='static_selected', model_calibration='not_run',
                   provenance=f"tasks/batch300/{item['task_id']}/provenance.json")
        new.append(row)
        view[id_] = dict(summary=item['goal'], functional_type=mapping.get('functional_type',FUNCTIONS[category[0]]),
                         delivery_type='package_from_scratch' if item['pool']=='D' else 'existing_repository_change')
        anchors.append(dict(display_id=id_,instance_id=item['instance_id'],anchor_id=anchor,
                            anchor_repository=train_by_id[anchor]['repo'],anchor_location=train_by_id[anchor]['task'],
                            basis=item.get('anchor_basis',''),difficulty_basis=item['difficulty_basis']))
        frozen.append(dict(display_id=id_,task_id=item['task_id'],task_path=row['task_path'],task_inputs=bundle))
    save(CONFIG/'combined-index.json',dict(task_count=len(old)+len(new),tasks=old+new,catalogue_view=view,
         historical_evidence_index='configs/batch100/combined-index.json',static_analysis='configs/batch300/anchor-pairs.json'))
    save(CONFIG/'final-manifest.json',dict(task_count=len(new),tasks=frozen))
    save(CONFIG/'anchor-pairs.json',anchors)
    save(CONFIG/'overlap-review.json', audit(new, train, old, BASE, lambda row: RELEASE/row['task_path']))
    ids = {r['instance_id']:r['display_id'] for r in new}
    save(CONFIG/'candidate-ledger.json',[dict(instance_id=r['instance_id'],source=r['benchmark'],repository=r['repository'],
         difficulty=r['difficulty'],status='selected' if r['instance_id'] in ids else 'reserve',
         display_id=ids.get(r['instance_id']),reason=excluded.get(r['instance_id'],'分层及同层仓库覆盖抽取' if r['instance_id'] in ids else '本轮分层配额已满')) for r in pool])
    save(CONFIG/'train-additions.json',dict(dataset_revision='e75473a9f458488772a4c9342e290f38c2456948',max_additions=200,
         added=[],reason='候补缺少匹配的真实助手轨迹或评分证据，保留原1000题。'))
    shutil.copy2(BUILD/'baseline.json',CONFIG/'baseline.json')
    check=verify(RELEASE,BASE)
    save(CONFIG/'verified-final.json', check)
    refs={r['display_id']:r['status'] for r in load(BASE/'configs/batch100/reference-review.json')['tasks']}
    history={r['task']:r for r in load(BASE/'runs/20261207-deepseek50-new/analysis.json')['tasks']}
    lines=['# 300 题总表','','旧百题沿用原始证据，新增题的运行状态为静态打包。历史实测栏取 12 月 8 日汇总的两批 DeepSeek 记录。','','|编号|题源|仓库|题面与交付目标|静态难度|参考验收|历史实测|',
           '|---|---|---|---|---|---|---|']
    for r in old+new:
        ident=r['display_id']; model=history.get(ident)
        status='通过' if refs.get(ident)=='validated' else ('未通过' if ident in refs else '待运行')
        observed=(f"{model['reward']}，{model['request_attempts']} 次请求" if model and model['score_status'] in ('passed','model_assertion_failed') else ('缺有效评分' if model else '无'))
        lines.append(f"|{ident}|{cell(r['benchmark'])}|{cell(r['repository'])}|[{cell(view[ident]['summary'])}](../../{r['task_path']}/instruction.md)|{BAND_NAMES[r['difficulty']]}|{status}|{observed}|")
    (DOCS/'table.md').write_text('\n'.join(lines)+'\n')
    checkpoints=[new[:10]]+[new[i:i+20] for i in range(10,len(new),20)]
    save(CONFIG/'checkpoints.json',[dict(ids=[r['display_id'] for r in group],sources=dict(Counter(r['benchmark'] for r in group)),
         static_checks='Harbor 0.26.0 Task, path, JSON, shell/Python syntax, file hashes') for group in checkpoints])
    print(check)


if __name__=='__main__':
    main()
