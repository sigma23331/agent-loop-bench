# 原生 Harbor 任务

统一入口：`scripts/validate_harbor_tasks.py`。注册：`configs/experiments/harbor-controls.json`。

目前9道已完成原生接入并通过参考解／空解评分一致性检查。范围复核结论见 configs/experiments/harbor-quality-review.json；原生可运行不表示所有题已质量入库。

每个新任务应提供 `instruction.md`、`task.toml`、`environment/`、`solution/`、`tests/` 和版本／来源／适配记录。尽量保留原题与原验收，通过各自环境适配统一生命周期，而不是统一改写题目。

当前入口只运行无模型控制。共享pytest验收器用于Python题；其他语言可以提供原测试脚本。实际模型运行、订阅认证和B=50预算控制须另外接入验证后启用。

详细结果与限制见 [requests接入说明](../../docs/harbor-native-requests-report-20261126.md)。

[最新八题接入与范围复核](../../docs/harbor-batch8-review-20261126.md)。

2026-11-26后续：新增受限DeepSeek／Claude Code原生适配，已完成两道原题的增预算诊断；不是修订版B50标定。三题题面版本及数据见../../docs/prompt-clarifications-and-deepseek-20261126.md。

三题prompt-v2已各完成一次DeepSeek B50，原生模型及预算边界核查见../../docs/deepseek-prompt-v2-b50-20261126.md。质量与单次难度观察仍分开记录。
