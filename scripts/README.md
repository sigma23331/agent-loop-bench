# 脚本入口

## 日常维护

维护百题库通常用下面三个入口。从项目根目录用 `./scripts/bench-python -B scripts/<脚本名>` 运行。完整示例见[中文项目总览](../docs/batch100-report-20261127.md)。

| 目的 | 入口 |
|---|---|
| 核对冻结题包、验收和十题证据 | [verify_batch100.py](verify_batch100.py) |
| 用 Harbor 重跑空起点或参考解 | [replay_batch100_reference.py](replay_batch100_reference.py) |
| 核对百题总表和机器台账 | [render_batch100_table.py](render_batch100_table.py)，可加 `--check` |

## 准备新实验

| 目的 | 入口 |
|---|---|
| 预览或运行经授权的多模型对照 | [run_multimodel.py](run_multimodel.py)，默认预览 |
| 用本地模拟检查多模型入口 | [check_multimodel.py](check_multimodel.py) |

## 按需查阅

- 扩题时用 [expand_batch100.py](expand_batch100.py) 准备候选题和验收，[checkpoint_batch100.py](checkpoint_batch100.py) 更新收题台账。补解验收后用 [finalize_batch100_references.py](finalize_batch100_references.py) 汇总参考解证据。
- 查旧十题实验先看[行为复核](../docs/sample10-feedback-review-20261127.md)。[audit_sample10.py](audit_sample10.py) 核对旧实验记录，百题校验会调用它。
- [run_sample10.py](run_sample10.py)、[run_real_pilot.py](run_real_pilot.py) 和 [run_smoke.py](run_smoke.py) 是旧实验入口，其中的代码仍被当前流程直接或间接调用。更早的构题、试跑与一次性清理脚本见[历史脚本归档](../archive/project-history-20261127/README.md)。
