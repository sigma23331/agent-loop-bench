# 本地训练补充集

冻结云端 1,000 题，另纳入 84 个独立任务，合计 1,084 题。新增 12 道有可恢复的上游成功轨迹，其余 72 道可用于后续轨迹采集。

[合并训练索引](../../configs/batch300-diverse/training/combined-index.jsonl.gz) · [新增题的数据、起点和验收定位](../../configs/batch300-diverse/training/added-tasks.jsonl.gz) · [12 条工具轨迹](../../configs/batch300-diverse/training/nodebb-sft.jsonl.gz) · [清单指纹](../../configs/batch300-diverse/training/summary.json)

以上三个压缩文件每行一条 JSON。合并索引的 manifest 和 line 字段定位原云端清单或本地补充清单，行号从 1 起。新增题用 instruction 字段作提示，source 等定位信息包含评分材料，应放在评测侧。NodeBB 轨迹保留原始可见用户消息、助手工具调用和工具返回，不含思考字段。成功标记取原 SWE-bench Pro 发布运行；新版 V2 验收此次没有重放。

| 来源 | 仓库或家族 | 题目 | 难度 | 轨迹 |
|---|---|---|---|---|
| NL2RepoBench | arxivmcpserver | 实现论文检索、缓存和下载管理的 MCP 服务 | medium | 待采集 |
| NL2RepoBench | autojump | 实现学习目录访问历史并选择跳转地址的命令行工具 | medium | 待采集 |
| NL2RepoBench | flasky | 实现社交博客的应用、数据模型、视图和 REST 接口 | hard | 待采集 |
| NL2RepoBench | gitingest | 实现准备代码仓库目录树及文件内容摘要的工具 | medium | 待采集 |
| NL2RepoBench | mootdx | 实现 Tongda 信证券历史数据读取、协议和数据转换接口 | hard | 待采集 |
| NL2RepoBench | moreitertools | 实现 Python 的惰性迭代组合与多类迭代器实用方法 | hard | 待采集 |
| NL2RepoBench | synthetic | 实现文档到结构化机器学习训练数据的转换工具 | hard | 待采集 |
| NL2RepoBench | verifiers | 实现语言模型交互环境及可校验奖励的组件 | hard | 待采集 |
| SciCode | scicode:incomplete_cholesky | 计算指定矩阵的不完全 Cholesky 分解 | medium | 待采集 |
| SciCode | scicode:periodic_electrostatics | 用 Ewald 求和计算周期点电荷体系的能量 | hard | 待采集 |
| SciCode | scicode:canonical_internal_energy | 用蒙特卡洛求 Lennard–Jones 粒子系的平均内能 | hard | 待采集 |
| SciCode | scicode:nbody_gravitational_trajectories | 模拟牛顿引力下多体位置和速度演化 | hard | 待采集 |
| SciCode | scicode:neutrino_flavor_oscillation | 计算三味中微子的振荡概率 | hard | 待采集 |
| SciCode | scicode:driven_damped_pendulum | 计算受驱阻尼单摆的演化及采样统计 | medium | 待采集 |
| SciCode | scicode:stochastic_predator_prey_dynamics | 模拟双种群捕食与被捕食过程并测定周期 | hard | 待采集 |
| SciCode | scicode:variational_quantum_eigensolver | 用变分量子本征求解器估算双原子模型基态能量 | hard | 待采集 |
| SciCode | scicode:layered_material_interaction | 计算双层材料的 Kolmogorov–Crespi 层间势能 | hard | 待采集 |
| SciCode | scicode:lattice_spin_phase_transition | 用二维 Ising 晶格模拟并估计相变温度 | hard | 待采集 |
| SWE-bench Pro V2 | nodebb/nodebb | Title: Post cache access and slug existence checks behave inconsistently | hard | 待采集 |
| SWE-bench Pro V2 | nodebb/nodebb | Lack of support for retrieving topics in ascending order by last post date | easy | 有 |
| SWE-bench Pro V2 | nodebb/nodebb | Title: Unable to accept post in post queue when the topic get merged | medium | 有 |
| SWE-bench Pro V2 | nodebb/nodebb | Title: Topic Thumbnails Not Removed on Topic Deletion | medium | 有 |
| SWE-bench Pro V2 | nodebb/nodebb | Duplicate topics created when multiple concurrent create requests are issued by the same user | medium | 待采集 |
| SWE-bench Pro V2 | nodebb/nodebb | Pinned topic ordering can behave inconsistently | medium | 待采集 |
| SWE-bench Pro V2 | nodebb/nodebb | List operations do not support removing multiple distinct elements in a single call | medium | 有 |
| SWE-bench Pro V2 | nodebb/nodebb | Cannot retrieve selected fields from objects using `db.getObject` or `db.getObjects` | hard | 有 |
| SWE-bench Pro V2 | nodebb/nodebb | Title Post upload paths are stored inconsistently without the files/ prefix | hard | 有 |
| SWE-bench Pro V2 | nodebb/nodebb | Title: Lack of unified bulk increment support for sorted sets across databases | medium | 有 |
| SWE-bench Pro V2 | nodebb/nodebb | Add support for min/max score ranges in sortedSetsCardSum | medium | 有 |
| SWE-bench Pro V2 | nodebb/nodebb | Enable Bulk Field Increments Across Multiple Objects | hard | 有 |
| SWE-bench Pro V2 | nodebb/nodebb | Title: Uploaded group and user cover and profile images are not fully cleaned up from disk when removed or on account deletion | hard | 待采集 |
| SWE-bench Pro V2 | nodebb/nodebb | Improve Database Sorted Set Count Performance | hard | 待采集 |
| SWE-bench Pro V2 | nodebb/nodebb | Support array input in meta.userOrGroupExists | easy | 有 |
| SWE-bench Pro V2 | nodebb/nodebb | Title: Posts referencing other topics leave no trace on the referenced topics | hard | 待采集 |
| SWE-bench Pro V2 | nodebb/nodebb | Title: Add support for retrieving sorted-set members *with scores` in the database layer | medium | 有 |
| SWE-bench Pro V2 | nodebb/nodebb | Title: Feature Request: Add PUT /chats/:roomId/:mid for editing chat messages | hard | 有 |
| SWE-EVO | conan-io/conan | Add Conan lockfile requirement removal and extend build-environment handling | hard | 待采集 |
| SWE-EVO | dask/dask | Add Dask backend dispatch for dataframe/array IO and handle array edge cases | hard | 待采集 |
| SWE-EVO | dask/dask | Update Dask array and dataframe behavior and remove unsupported reduction options | hard | 待采集 |
| SWE-EVO | dask/dask | Make Dask CLI entry-point loading resilient and preserve input dataframe immutability | medium | 待采集 |
| SWE-EVO | dask/dask | Add Dask cgroup-v2 CPU detection and fix CSV exclusive create/append modes | medium | 待采集 |
| SWE-EVO | dask/dask | Restore Dask configuration overrides and repair one-dimensional array reductions | hard | 待采集 |
| SWE-EVO | dask/dask | Upgrade Dask compatibility for pandas 2.2 and SciPy 1.12 | hard | 待采集 |
| SWE-EVO | dask/dask | Repair Dask dataframe query planning and groupby value counts | hard | 待采集 |
| SWE-EVO | iterative/dvc | Fix DVC stage checksum when the working directory is implicit | easy | 待采集 |
| SWE-EVO | iterative/dvc | Improve formatting of multi-line DVC metrics output and tag behavior | hard | 待采集 |
| SWE-EVO | iterative/dvc | Allow DVC checkout and removal to cope with dangling symbolic links | medium | 待采集 |
| SWE-EVO | iterative/dvc | Add the missing trailing newline in Markdown DVC metric diffs | medium | 待采集 |
| SWE-EVO | iterative/dvc | Preserve false-valued configuration parameters in DVC lock data | medium | 待采集 |
| SWE-EVO | iterative/dvc | Add revision selection and update comparison behavior in DVC plots | hard | 待采集 |
| SWE-EVO | iterative/dvc | Handle untracked targets in the DVC params_show API | easy | 待采集 |
| SWE-EVO | iterative/dvc | Continue multi-stage DVC reproduction and retain cache-pull gating | easy | 待采集 |
| SWE-EVO | iterative/dvc | Extend DVC Hydra composition and validate module-directory configuration | medium | 待采集 |
| SWE-EVO | iterative/dvc | Avoid unnecessary changes to write protection for external DVC outputs | easy | 待采集 |
| SWE-EVO | modin-project/modin | Repair the Modin sort_values cache behavior | medium | 待采集 |
| SWE-EVO | modin-project/modin | Update Modin Unidist and pandas groupby compatibility | medium | 待采集 |
| SWE-EVO | modin-project/modin | Pin the supported NumPy version and align Modin groupby semantics | hard | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 实现遥测事件处理与批次发送 | medium | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复生成式评测的 Judge 构建与评分器 CLI | hard | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复评估来源信息与跟踪检索工具 | medium | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复 JSON Path 导航与筛选 | easy | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复生成式评测指标的构建、配置和计算 | hard | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复 NumPy 数据集的模式、摘要和装载接口 | medium | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复生成式评分器定义及输入校验 | medium | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复检索器依赖模式 | medium | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复评估来源和自定义评分器序列化 | medium | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复评测结果处理与命令行展示 | easy | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复内存跟踪记录的管理接口 | medium | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复跟踪记录的 JSON 和 Protobuf 序列化 | hard | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复评测数据集的标识及实验跟踪接口 | hard | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复提示模板版本与模型运行记录的关联 | medium | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复 Trace 对象与分布式跟踪协调接口 | hard | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复 Protobuf JSON 中的数据类型保真 | hard | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复已记录模型的查找及 Git 元数据 | medium | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复集成配置的读取和转换接口 | easy | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复跟踪数据相关性计算 | medium | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复项目内命令定义文件的读取与管理 | easy | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复图像制品及异步日志记录 | hard | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复 Claude Code 跟踪组件的五个接口 | medium | 待采集 |
| FeatureBench V1.1 | mlflow/mlflow | 恢复生成式 Judge 与自定义评分器的创建流程 | hard | 待采集 |
| FeatureBench V1.1 | optuna/optuna | 恢复试验心跳和按限重试 | medium | 待采集 |
| FeatureBench V1.1 | linkedin/liger-kernel | 恢复融合线性 Jensen–Shannon 散度算子 | hard | 待采集 |
| FeatureBench V1.1 | linkedin/liger-kernel | 恢复优化的 LayerNorm 及函数入口 | medium | 待采集 |
| FeatureBench V1.1 | linkedin/liger-kernel | 恢复基于卷积的多词元注意力 | hard | 待采集 |
