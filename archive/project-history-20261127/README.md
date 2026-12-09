# 历史阶段与技术材料

当前从[中文项目总览](../../docs/batch100-report-20261127.md)开始。这里保存早期阶段说明，以及将来可能用到的配对计划。

- [三题小模型同题计划](sample10-small-model-comparison-20261127.md)记录待指定的模型与费用、冻结输入、请求上限及比较方法。
- [旧五十题交付](../../docs/batch50-report-20261127.md)和[真实题预实验](../../docs/gpt-pilot-report-20261126.md)保留原报告和旧路径，供历史审计和表格链接使用。
- [旧阶段说明压缩包](previous-docs.tar.gz)按原目录结构保留 11 月 26–27 日的阶段计划、进度、题面修订和早期评分复核。档内路径按当时的项目根目录解释。
- [可直接查阅的历史运行](runs/)保留六组仍被路径引用的早期实验和对照。项目根目录下的 `runs/` 有对应兼容链接。另有十组早期探针逐文件核对后收入[旧运行压缩包](previous-runs.tar.gz)，档内沿用原来的 `runs/` 相对路径，可与旧阶段说明一起解到单独目录查阅。
- [历史脚本](scripts/)保留早期构题、试跑与清理脚本的原始内容，脚本中相对路径按归档前的项目结构解释。现用命令见[脚本入口](../../scripts/README.md)。
- [归档的实验配置](experiment-configs/)收录旧版 B50 对照方案、Harbor 迁移与质量复核、早期 `pilot.yaml`。当前配置和仍由复核入口读取的清单见[实验配置索引](../../configs/experiments/README.md)。 [移动与校验记录](layout-cleanup-20261128.json)
- [归档的构建配置](configs/)按原路径收录旧 50 题的早期难度规则与清理记录、新批的预检队列与 Docker 快照，以及早期真实题逐任务镜像锁。冻结校验仍核对旧批原有 SHA-256。 [保留文件用途](../../configs/README.md) · [本次归档清单与指纹](config-cleanup-20261128.json)
- [更早的人工构题归档](../legacy-construction-20261126/README.md)含 Souin、Coravel 等历史项目。旧运行授权已结束。

初期真实题预实验做了 9 次首轮 GPT 运行、5 次独立复跑和 3 次 DeepSeek 对照。随后将 9 道任务迁入原生 Harbor，对参考与空起点各运行一次，另有 8 次范围诊断。再后的 DeepSeek B200 诊断分别在 52 和 92 次请求提前结束，均未通过。补清包装、JSON Lines 和重试库题面后的 B50 另有三次历史运行。不同版本与不同控制链的成绩各归原记录。 [早期实测](../../runs/20261126-real-pilot/) · [原生迁移](../../runs/20261126-harbor-batch8/) · [B200 诊断](../../runs/20261126-deepseek-completion-original/) · [题面修订对照](../../runs/20261126-deepseek-prompt-v2-b50/comparison.json)
