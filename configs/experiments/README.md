# 实验配置索引

| 文件 | 用途 |
|---|---|
| [multimodel/paired.json](multimodel/paired.json) | 当前多模型对照的模型路由、题单指针和默认输出目录。 |
| [multimodel/paired-tasks.json](multimodel/paired-tasks.json) | 当前对照的三道冻结题，含题包指纹和读分备注。 |
| [batch50-sample10-20261127.json](batch50-sample10-20261127.json) | 十题 DeepSeek 历史实验的选题和任务锁定清单。 |
| [batch50-sample10-execution-20261127.json](batch50-sample10-execution-20261127.json) | 十题历史实验的正式执行清单，供原成绩复核和多模型题包索引读取。 |
| [harbor-controls.json](harbor-controls.json) | 早期原生 Harbor 任务及其空起点、参考解验收入口。 |
| [smoke.yaml](smoke.yaml) | 框架冒烟脚本的默认小任务配置。 |
| [gpt-pilot-20261126.json](gpt-pilot-20261126.json) | 已结束的真实题预实验，记录预算、模型、停止时间及有效运行次数。 |
| [real-tasks-20261126.json](real-tasks-20261126.json) | 真实题预实验的任务环境、起始代码和原评分器注册表。 |
| [task-quality-20261126.json](task-quality-20261126.json) | 真实题预实验中的题面范围与评分疑点，供历史结果汇总。 |
| [harbor-quality-review.json](harbor-quality-review.json) | 早期 Harbor 任务范围复核的兼容链接，供旧任务说明继续引用。 |

新实验先用 `multimodel/` 的配置和题单预览。 [预览与核验命令](../../docs/batch100-report-20261127.md#多模型对照实验) · [其他配置](../README.md) · [历史配置归档](../../archive/project-history-20261127/README.md)
