# 配置与台账索引

查百题从 `batch100/combined-index.json` 开始，核对参考解看 `reference-review.json`，查难度标准看 `batch50/difficulty-policy.json`。准备实验时从 `experiments/multimodel/paired.json` 和 `paired-tasks.json` 开始。 [实验文件逐项说明](experiments/README.md) · [中文项目总览](../docs/batch100-report-20261127.md)

## batch100/ · 百题现状和新增五十题证据

| 文件 | 用途 |
|---|---|
| [combined-index.json](batch100/combined-index.json) | T01–T100 的机器索引，含题源、难度、题型、任务形态、参考解索引和历史模型成绩入口。 |
| [reference-review.json](batch100/reference-review.json) | 逐题记录参考解来源、原评分器结果、复跑证据和未通过原因。 |
| [selection.json](batch100/selection.json) | 新增 T51–T100 的正式选题记录，含入库理由、难度和预检证据。 |
| [final-manifest.json](batch100/final-manifest.json) | 新增 50 道冻结题的文件指纹、镜像标识和对照路径，供复跑与校验。 |
| [verified-final.json](batch100/verified-final.json) | 完整校验摘要，含旧批检查结果、十题历史成绩指纹和补解复核数量。 |
| [old-baseline.json](batch100/old-baseline.json) | 扩容前锁定的 27 项旧配置与实验清单 SHA-256，以及当时的环境与磁盘基线。 |
| [candidate-ledger.json](batch100/candidate-ledger.json) | 新批 109 个候选的来源、尝试、状态和入选结果。 |
| [cohort-substitutions.json](batch100/cohort-substitutions.json) | 两次换题的旧题、新题、替换理由和对照证据。 |
| [excluded-from-freeze.json](batch100/excluded-from-freeze.json) | 按原任务索引换出的两题，供构建脚本排除并保留原题指纹。 |
| [source-probes.json](batch100/source-probes.json) | 早期接入 SciCode、SWE-Marathon 和 SWE-Lancer 的探针、失败和入库决定。 |
| [audit-sample.json](batch100/audit-sample.json) | 入库深查的固定种子、抽样范围与十题名单。 |
| [audit-findings.json](batch100/audit-findings.json) | 十题入库深查与定向风险复核的发现、处理决定及证据。 |
| [reference-trusted-test-overlap.json](batch100/reference-trusted-test-overlap.json) | 部分参考解与原受信测试的文件内容重合核对及原生验收证据。 |
| [reference-upstream-lock.json](batch100/reference-upstream-lock.json) | 已定位的上游参考版本、来源和指纹，供指定版本复跑。 |
| [taxonomy.json](batch100/taxonomy.json) | 新批细分领域的分类树和标签定义。 |
| [storage-final.json](batch100/storage-final.json) | 新批预检和补解阶段的镜像、磁盘、清理和峰值内存记录。 |

## batch50/ · 旧五十题的冻结清单与方法依据

| 文件 | 用途 |
|---|---|
| [difficulty-policy.json](batch50/difficulty-policy.json) | 现行 `static-scope-v2` 难度阈值、补丁统计排除项和人工判定规则。 |
| [scope-annotations.json](batch50/scope-annotations.json) | 部分 LongCLI 题按原题面作出的工作量判定、理由与题面指纹。 |
| [selection.json](batch50/selection.json) | T01–T50 的正式选题记录与原预检结果。 |
| [final-manifest.json](batch50/final-manifest.json) | 旧 50 道冻结题的输入 SHA-256 和原题面、原测试保留标记。 |
| [runtime-lock.json](batch50/runtime-lock.json) | 旧批实际使用的镜像名、内容标识和可用的拉取或构建线索。 |
| [freeze-revisions.json](batch50/freeze-revisions.json) | 冻结前后的环境整理及 Dockerfile 指纹，记录题面和测试语义是否改变。 |
| [final-validation.json](batch50/final-validation.json) | 旧批最终验收的通过状态、题数、难度与正负对照统计。 |
| [completion-audit.json](batch50/completion-audit.json) | 旧批交付要求、复跑记录以及交付物和脚本的当时指纹。 |
| [candidate-ledger.json](batch50/candidate-ledger.json) | 旧批 66 个有台账的候选及其预检、入选、候补或暂缓状态。 |
| [catalogue.json](batch50/catalogue.json) | 五个来源的 1,014 条静态候选记录，供找题和扩容估算。 |
| [source-links.json](batch50/source-links.json) | 旧批各题源的论文、代码与数据入口。 |
| [source-rows.json.gz](batch50/source-rows.json.gz) | FeatureBench 和 SWE-EVO 的原始发布数据行，供固定版本题包复现。 |
| [background-metrics.json](batch50/background-metrics.json) | 起始代码的行数、文件、语言等技术背景，供旧批交付统计使用。 |
| [domain-annotations.json](batch50/domain-annotations.json) | 旧批候选的细分领域、辅助标签、仓库家族和标注依据。 |
| [taxonomy.json](batch50/taxonomy.json) | 旧批细分领域和辅助标签的定义。 |
| [policy.json](batch50/policy.json) | 旧批构建时的目标、来源和难度配额、预检并发、超时及资源约束。 |
| [storage-after.json](batch50/storage-after.json) | 旧批收尾后的磁盘及保留镜像记录，供交付报告追溯。 |

早期候选队列、阶段进度、清理记录、旧难度规则和预实验镜像锁按原目录结构收录在[配置归档](../archive/project-history-20261127/README.md)。
