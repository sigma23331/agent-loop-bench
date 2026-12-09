# 项目约定

- 本目录是唯一执行项目。由 [中文项目总览](docs/batch100-report-20261127.md) 进入，逐题查 [百题总表](docs/batch100-table-20261127.md) 和 `configs/batch100/combined-index.json`。
- T01–T100 的编号、题面、环境、原评分及历史成绩冻结。新参考解和诊断留在独立的 `resources/batch100/references/`、`runs/batch100-references/`。先固定来源和指纹，使用同版本的空起点和原评分器验收，记录答案种类、所有适配及失败原因。可用 `scripts/replay_batch100_reference.py` 复跑，无模型控制不算模型实测。
- 原生 Harbor 0.26.0 是当前统一执行流程。两个 `tasks/smoke` 仅用于框架检查。静态难度、参考解验证和模型实测分别记。题面范围、验收疑点和事后诊断保留原证据，原分不可覆盖。训练和测试要按仓库或任务家族隔开。
- 历史模型运行授权均已结束。新实验另行确认题单、额度和模型版本，独立输出并核对请求预算闸。不得自动恢复归档的 `archive/project-history-20261127/experiment-configs/pilot.yaml` 旧路线、扩大题库或重跑已完成实验。
- 冻结十题的原始请求及工具事件、结束原因、提交差异、原成绩和独立诊断均属研究数据。保留筛选、换题、参考解及重放的必要证据。仅回收可重建或确认重复的临时内容。全量 ABC 数据唯一共享缓存位于 `/private/tmp/abc-bench-shared-cache`。本项目内清理须按证据和引用核对。
- 50 题无模型构建保留 10 简单／25 中等／15 困难的冻结清单。勿重跑旧扫描来覆盖 67 题历史筛选台账。其他既有约定及历史说明见 [归档索引](archive/project-history-20261127/README.md)。`archive/legacy-construction-20261126` 中的 Souin 和 Coravel 已完成，材料供查阅。
