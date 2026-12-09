"""Render allocation diagnostics with distinct full and comparable-set denominators."""
from collections import Counter
from pathlib import Path
import json
from assemble import BUILD, CONFIG, BASE, DOCS, load, save
from distribution import old_form, BANDS, REPAIRS

idx=load(CONFIG/'combined-index.json')
old,new=idx['tasks'][:100],idx['tasks'][100:]
oldview=idx['catalogue_view']
cal=[json.loads(line) for line in (BUILD/'calibration/review.jsonl').read_text().splitlines()]
counts=Counter((old_form(r,oldview),r['difficulty']) for r in old)
counts.update((r['pool'],r['difficulty']) for r in new)
train=Counter((r['source'],r['level']) for r in cal)
forms={'D':'从零实现软件包','S':'既有仓库修复','other':'其他保留形态'}
n=len(idx['tasks'])
known=sum(v for (s,b),v in counts.items() if s!='other')
keys=sorted(counts.keys() | train.keys())
tv=sum(abs(counts[k]/n-train[k]/len(cal)) for k in keys)/2
tv_supported=sum(abs(counts[k]/known-train[k]/len(cal)) for k in keys if k[0]!='other')/2
columns=[dict(form=s,level=b,test_count=counts[s,b],test_percent=100*counts[s,b]/n,
              train_anchor_count=train[s,b],train_anchor_percent=100*train[s,b]/len(cal)) for s,b in keys]
repos=Counter(r['repository'] for r in new)
snap=dict(old=100,new=len(new),total=n,training_manifest=1000,training_calibration=40,
          sampled_from=609,unknown_calibration=train['S','unknown'],remaining_other=n-known,
          full_joint_total_variation=tv,supported_subset_joint_total_variation=tv_supported,
          supported_subset_n=known, bands=columns,increment_by_source=dict(Counter(r['pool'] for r in new)),
          increment_by_level=dict(Counter(r['difficulty'] for r in new)),new_repo_counts=dict(repos),
          retained_repair_anchors=sorted(REPAIRS))
save(CONFIG/'distribution.json',snap)
bands={'easy':'易','medium':'中','hard':'难','unknown':'未知'}
lines=['# 300 题构造报告','',
       f'保留旧库 100 道，新增 {len(new)} 个 Harbor 0.26.0 静态题包。新增题逐包通过配置解析和文件指纹检查。训练基线使用 1000 条去重候选，训练增补 0 道。','',
       '[300 题逐题表](table.md) · [机器索引](../../configs/batch300/combined-index.json) · [冻结指纹](../../configs/batch300/final-manifest.json) · [训练锚配对](../../configs/batch300/anchor-pairs.json)','',
       '## 选题与可比性','',
       f'云端收录 DeNovoSWE 与 SWE-smith 各 500 道。按批次和来源从 609 道预筛任务中抽 40 道，用固定版本原始规格与验收信息做静态判断。旧库的 42 道软件包从零实现与 {len(REPAIRS)} 道以缺陷修复为主要目标的任务纳入对齐层，其余 {n-known} 道保留原编号和分类。S 层是交付形态的近似，40 道锚中也含一例 PR 新功能。旧库 15 道既有仓库变更包含多种目标，严格修复采用逐题口径。','',
       '优先将两个可比层的最终题数配平，再按来源内校准难度选择候选。分档未知的一道训练锚只在配额计算时按同来源其他已分档题的比例处理。下表按原标注保留未知项。仓库覆盖和固定种子用于打破同层平局。历史难度沿用旧口径。','',
       '|交付形态|静态难度|训练锚数 / 40|锚题比例|测试数 / 300|测试比例|差值（百分点）|','|---|---|---:|---:|---:|---:|---:|']
for c in columns:
    tr,te=c['train_anchor_percent'],c['test_percent']
    lines.append(f"|{forms[c['form']]}|{bands[c['level']]}|{c['train_anchor_count']}|{tr:.1f}%|{c['test_count']}|{te:.1f}%|{te-tr:+.1f}|")
lines += ['',f'按形态与静态难度联合统计，整库对 40 个训练锚的总变差距离为 {tv:.3f}；仅在 {known} 道可比题内重新归一化后为 {tv_supported:.3f}。0 表示所列单元格比例相同。两个值均描述本次构造，不能视作对完整训练集的等价性检验。多个任务来自同一仓库，评级误差与选样偏差会影响距离。','',
          '## 题包、评分及证据','',
          'DeNovoSWE 使用含完整规格的固定原始任务行、上游起点、镜像 digest 和作者验收用例清单。SWE-smith 分别锁定作答起点和恢复目标用例的评分起点。逐题 provenance 与 verifier 配置记录适配及版本。保留两类原有结果尺度，库级对照时可按是否达到满分统计，并保留分数原值。','',
          '本批未解题、未运行 Docker、未回放空解或参考解。新增题均标记 static_checked_runtime_pending。旧百题中已有 93 道参考验收通过，7 道尚缺；12 月 8 日汇总覆盖旧库 60 道、有效评分 56 道。历史证据分别链接至原批次。','',
          '[旧库逐题参考证据](../../configs/batch100/reference-review.json) · [历史实测汇总](../../runs/20261207-deepseek50-new/analysis.md) · [训练锚审阅与不确定性](../../configs/batch300/calibration/训练锚校准.md)','',
          '## 排重与保留的风险','',
          '新增题先核对作者实例、仓库及别名、版本与测试或补丁指纹。近义目标通过题面和训练锚比对，跨仓文本另保存加权 Jaccard 召回。训练行有些只提供短标题，因此自动结果无法排除全部跨仓行为迁移。旧题 T84 Box 与训练 addict 共享嵌套字典和点号访问，保留历史编号并作为敏感性分析对象。','',
          f'新增题覆盖 {len(repos)} 个仓库；最集中仓库占新增题 {max(repos.values())}/{len(new)}。训练中的 500 道 SWE-smith 来自 93 仓，题源相同也可能存在仓库覆盖偏差。建议分析时按仓库聚合或分层。','',
          '[重叠复核](../../configs/batch300/overlap-review.json) · [候选决策](../../configs/batch300/candidate-ledger.json) · [原始训练清单](https://github.com/sigma23331/agent-loop-data/tree/e75473a9f458488772a4c9342e290f38c2456948/production)','',
          'DeepSWE 与 FrontierSWE 在先前试点中属于长程挑战候补，当前训练样本不足以支持同形态、同约束的配对。本轮从两类具有直接训练锚的题源补题。Optuna 和 scikit-learn 增补候选缺匹配轨迹或完整的目标验收，训练快照维持原版本。']
(DOCS/'report.md').write_text('\n'.join(lines)+'\n')
