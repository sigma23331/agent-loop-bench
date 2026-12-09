# 任务级训练补题 A

`train-selected.json` 入选 18 道任务级记录，包括 8 道 NL2RepoBench 和 10 道 SciCode。SciCode 优先取 6 道官方开发集题，另取 4 道未进入本地评测且与评测主任务不同的官方题。每条记录直接保留原始题面字段、起点、三级中文标签、静态难度和官方验收定位。所有分数和轨迹字段均为空。本轮未运行测试、求解、镜像构建或训练。

此次以冻结百题、上一版新增题以及本轮 A/B/C 全部评测候选作为保护集，兼顾云端训练基线 1000 个条目。NL2 比较官方题 ID、项目仓库及包别名，SciCode 比较科学题 ID、原始文本指纹及主要科学任务家族。记录粒度保持一题一条，合并时应保留 SciCode 的问题级家族，因为数据集所有题共用一个上游仓库。

NL2 的原题面、验收命令、测试路径和声明用例数逐文件对照固定 Git 提交。基础镜像 SHA-256 通过 GHCR HEAD 固定。本轮尚未核对镜像内测试字节和安装条件。公开仓库的许可证问询仍开放，复核的原作者材料未发现明确训练禁令。这些记录用于用户批准的内部划分。[NL2RepoBench 固定来源](https://github.com/multimodal-art-projection/NL2RepoBench/tree/781a1da1ee41fb8edb0bed22f586d69111610edf) · [上游许可证问询](https://github.com/multimodal-art-projection/NL2RepoBench/issues/18)

SciCode 的固定数据集卡声明 Apache-2.0，复核的数据卡和官方 FAQ 未发现明确训练禁令。用官方 Drive HDF5 的字节范围读取所有入选题的组元数据，组成员数与原始案例声明逐题一致。题面字段不含参考实现、测试代码或数值答案。完整原文件 SHA-256 未在本轮重算。[官方数据卡](https://huggingface.co/datasets/SciCode1/SciCode) · [官方 FAQ](https://scicode-bench.github.io/faq/)

保留以下排除判断。SciCode 空间滤波 I/II 与本地评测的 III 同任务家族。CG 与 Gauss–Seidel 与固定集的线性迭代求解重合，Gram–Schmidt 与固定集的 QR 主任务重合。多体步骤和同类热力学后验量的题通过主要输出量筛分。NL2 的 `pypinyin` 与云端 `mozillazg/python-pinyin` 同仓，`sklearn` 与本地 `scikit-learn` 评测候选同仓，`stamina` 与冻结重试题共享直接依赖及主目标，`uiautomator` 的设备假设缺乏可独立验证的材料。安全敏感、供应环境或评分条件不可核验的候选未接纳。SWE-Marathon 的 upstream canary 题没有补入训练。
