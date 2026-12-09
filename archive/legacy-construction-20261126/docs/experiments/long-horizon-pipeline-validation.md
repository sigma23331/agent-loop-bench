# Agent Loop Bench 长程构题流程验证

> 历史归档，2026-11-26：此路线已停止作为主线；旧配置和脚本不应直接执行。完整轨迹、重复日志与临时题包已清理，部分元数据无损压缩。文中先前的保留/可回放描述为历史状态，当前可用性以归档根目录 README 和 retention-summary.json 为准。

## 结论摘要

- **流程已走通到跨题盲跑、同版不限对照、独立配对和断网轨迹回放。** 3 个独立原题，8 个冻结版本，14 场模型试跑，848 次网关生成转发。补充的 GitHub 调研和重复测量使用 0 次模型生成。
- **B=50 有真实核心失败，稳定难度目标尚未复现。** 最强候选是 Sorted Containers 性能版，首组 reward 0/1，独立复验 0/0。首次成功轨迹的第 28 次源码已通过终验。性能约束已让 Agent 采用分块索引，但当前证据没有证明通过必须跨过 50 次调用。

## 原题池

本地 NL2Repo-Bench 固定在 `781a1da1ee41fb8edb0bed22f586d69111610edf`。档位和声明用例数来自该版本的 `test_files/task_difficulty.csv` 与各题目录。规模使用下列上游发布版本的 Python 物理行数，包含注释与空行。已复现的 jsonlines 和 retrying 均为 Easy，首批采用三个独立的 Medium/Hard 原题。[基准论文](https://proceedings.mlr.press/v306/ding26j.html) · [固定版题目文件](https://github.com/multimodal-art-projection/NL2RepoBench/tree/781a1da1ee41fb8edb0bed22f586d69111610edf/test_files)

| 顺序与来源 | 原项目规模侧证 | 核心组件、共享状态与上游测试 | 常见方案、区分行为及环境成本 | 决定 |
|---|---|---|---|---|
| 1. sortedcontainers，Hard，2.4.0 | 4,265 行，基准声明 296 例 | SortedList/SortedKeyList 的顺序、SortedDict 的映射与实时视图、SortedSet 的成员集合与位置索引。上游 test_keysview、test_itemsview、test_valuesview 在已捕获视图按切片删除后观察映射与索引。[固定版](https://github.com/grantjenks/python-sortedcontainers/tree/a1f52d6713dd2c2713a881d4f4d86ed68ff71cab) | bisect 加内置容器覆盖基础顺序。等键但不等值的连续删除、映射合并后旧视图和键区间的一致性可以稳定黑盒验证。运行仅需标准库。 | 首题，保留四类容器和三种实时视图 |
| 2. tinydb，Medium，4.8.2 | 2,170 行，基准声明 204 例 | Query、Table、Storage 和 CachingMiddleware。查询缓存复用与更新失效依赖写入路径，跨表 ID 和关闭刷盘可通过重开检查。对应 test_query_cache、test_query_cache_with_mutable_callable、test_multiple_tables。[固定版](https://github.com/msiemens/tinydb/tree/10644a0e07ad180c5b756aba272ee6b0dbd12df8) | 字典加 JSON 能覆盖简单 CRUD。复用结构化查询、更新匹配记录、读取同一缓存键、关闭后重开可暴露失效或刷新问题。标准库运行。 | 第二题，持久化链与第一题独立 |
| 3. voluptuous，Medium，0.15.2 | 3,076 行，基准声明 152 例 | Schema 编译、容器递归、默认值与删除规则、错误路径和组合验证器。已验证文档及路径错误跨组件传递。对应 test_remove、test_extra_with_required、test_inclusive_defaults、test_exclusive。[固定版](https://github.com/alecthomas/voluptuous/tree/dcaaf3dd68be156253518a045feb1c4172dbd2d5) | 递归 isinstance 能覆盖常见类型检查。嵌套路径、转换后输出、默认值和移除规则互动可用确定性的字典和错误路径检查。标准库运行。 | 候补，公开规格须对齐错误语义 |

## 题卡 1 · NL2R-SORTED-01

- 交付可从 `/app` 离线安装的 `sortedcontainers`。保留顺序列表、键函数、映射、集合及实时可编辑视图。公开检查包含等键条目的顺序和查询，随后修改已取得的视图并检查映射，也检查集合位置与成员操作。
- 隐藏组合 A 延用先前取得的视图，执行映射原地合并及视图步进切片删除，再读映射、顺序和键区间。对应上游的实时视图删除及 test_ior。
- 隐藏组合 B 对相同排序键的不同记录连续更新、查询、删除，检查相等值与同键值的区别、区间端点和剩余顺序。对应上游模键模块的 test_update_order_consistency、test_count 和 test_index。
- 两个 Partial 分别让映射原地合并漏更新顺序索引，以及让有键列表的 count 按键计数。两者均须保留公开行为。Oracle 应通过全部验收，Nop 应报包入口缺失。
- 发布版接口用作自然语言规格出现冲突时的基准。保留可公开观察的容器行为，替换 Python 3.10 为现有 3.12，使用离线构建，删去文档站点、发布工具与第三方基准矩阵。内部布局断言排除在验收范围外。候选难度待实测。
- 带键有序序列可在首轮设计中让字典和集合共享索引。公开流程可帮助模型发现同步问题，冻结验收用于测实际修正是否跨过第 50 次生成请求。

## 题卡 2 · NL2R-TINYDB-01

- 交付可离线安装的 TinyDB 兼容包，保留文档 ID、默认表与命名表、查询组合、可观察的 LRU 查询缓存、存储协议、JSON 落盘和可嵌套缓存中间件。公开夹具穿过建表、查询、更新、删除、关闭和重开。
- 隐藏缓存场景用调用计数观察容量、命中和失效，用闭包输入变化检查 map 查询每次执行，并在更新后检查先前缓存的查询。隐藏持久化场景用两层中间件和不同表，对缓冲写、关闭刷盘、独立进程重开及 ID 递增做连续检查。
- 两个 Partial 分别跳过写入的查询缓存失效和底层关闭前的刷盘。Oracle、Nop 和两个 Partial 采用与首题相同的通过门槛。
- Python 3.12 替代原解释器，用离线构建替代原安装入口。保留上游可观察规格，排除 YAML 扩展实例、类型检查插件、内部缓存字段及私有函数断言。用公共接口的计数探针替代部分内部断言。简单 CRUD 能一次覆盖普通演示，双缓存分层、跨表重开和可变映射才是组合差异。候选难度待实测。

## 题卡 3 · NL2R-VOLUP-01

- 交付离线可安装的 Voluptuous 兼容包。保留递归 Schema、字段标记、合成验证器、Schema 扩展及推断、异常路径和函数装饰器。公开夹具走过字典默认值、转换、移除项、默认额外字段处理和返回值验证。
- 两个隐藏组合检查嵌套默认值经子 Schema 转换后进入子列表，以及子 Schema 同时报告两个错误时每个错误保留父路径和下标。两个 Partial 分别只给根字典填默认值、只对首个聚合错误传递路径。均须通过公开夹具。
- 采用固定发布版接口解决原自然语言规格把 tuple 当作固定位置、把 validate 当作普通调用等差异。固定位置属于 ExactSequence，validate 实际是装饰器。采用 Python 3.12，替换联网构建，剔除私有候选排序函数断言和微基准耗时断言，保留公开可观察的候选优先级。保留宽范围的验证器是为了覆盖同原规格的实际模块联动。

## 冻结和无模型验收

三份任务均使用 Harbor 0.26.0、Docker Desktop 29.4.0、Python 3.12 和 Claude Code 2.1.329。三个运行镜像从已锁定的 Python pilot 镜像派生，删除旧公开夹具并加新公开夹具，预装固定版本的 setuptools、wheel、pytest 及其普通依赖。构建断言目标包未安装，断网预检核对初始工作目录、公开文件散列及 `/tests`、`/solution` 不存在。三个验收器在隔离目录离线构建并安装提交，先检查安装路径及公开用例，再运行独立的组合与上游行为检查。Pytest 输出保留业务失败的测试 ID。

| 任务 | Oracle / Nop / Partial A / Partial B 原始 reward | Oracle 保留的发布版用例与组合 | 两个 Partial 的直接证据 | worker 耗时（秒，分别计） |
|---|---|---|---|---|
| NL2R-SORTED-01 | 1 / 0 / 0 / 0 | 272 + 5 | 合并后旧视图缺 3 个新键。按同键计数得到 5、应为 2，并触发上游模键 test_count。 | 11.66 / 8.15 / 9.16 / 9.16 |
| NL2R-TINYDB-01 | 1 / 0 / 0 / 0 | 199 + 2 | 删除后同一查询键仍返回旧行，并触发 4 个同类上游检查。两层中间件关闭后重开缺两表，并触发 2 个同类上游刷盘检查。 | 8.11 / 6.62 / 8.14 / 8.15 |
| NL2R-VOLUP-01 | 1 / 0 / 0 / 0 | 146 + 2 | 内层缺 timeout 默认值。第二个子错误丢失父路径。这两个对照各只触发目标断言。 | 7.61 / 6.61 / 8.10 / 11.61 |

三个 Nop 的直接失败均为缺少 Python 构建入口。全部六个 Partial 通过同版本公开夹具，使用两个独立副本和断网容器。控制均无外发生成请求。安装失败与应用断言失败在日志分组区分，无 reward 或 Harbor 异常另记为执行故障。

| 任务 | Harbor 任务 SHA-256 | 镜像 SHA-256 | 收据 |
|---|---|---|---|
| NL2R-SORTED-01 | `88540ef6e48dbc151236be0a79116b9a34fb95815ada4880f6d3df4c1686d445` | `99623ac9457da4d078aa68239d741b41c1db02674f63710a93b97d3975750b89` | 已归档 |
| NL2R-TINYDB-01 | `b2874d217c74dc38ff82c33c1ff7a188dfd8733b7beb129aacc05ccce641ec38` | `eba873f63cbfd9a7c6806dc91c6e5e86d7c98e691c92387f904b87289039f73c` | 已归档 |
| NL2R-VOLUP-01 | `7049297450b35a8da45ca019a8e128153a812993fd469ec83097c03e0a1e2af4` | `55fff12933a96ab80ed9dd7d367d5dbcc1b89e0c4bdcf2a17044ccf87149352a` | 已归档 |

Sorted Containers 的首次 Partial 收据脚本误要求 pytest 摘要带连字符。原日志已有目标失败和正确 reward，修复解析后重新验读原始日志。TinyDB 一次 Partial 构建未命中注入锚点，保留该轮 Oracle、Nop 和另一个 Partial 的实际执行，随后在新容器完整重跑。两件事均发生在对应题的首次模型盲跑之前。

基准规格取固定提交，但排序题的官方 GHCR 封装镜像拉取遇到大层下载截断。验收依据是固定上游发布版和可执行发布版测试，封装镜像内部版本和发布版测试之间的逐例对应仍未核实。三份规格、源代码压缩包及校验清单已归档。此前 DATA-01-REVISION 第 4 次调用写出的首个实现恢复执行权限后复验得 1，Web-01-SINGLE 的两份首实现各得 1。这些历史结果只作为上游筛选和轨迹复验的参照。[DATA-01-REVISION 回放](../../runs/pilot-DATA-01-REVISION-call04-replay-glo0hi8s/replay-result.json) · [Web-01-SINGLE 笔记](../pilot/Web-01-single.md)

## Sorted Containers 初轮校准与 v2 假设

v1 的有效单提示会话收到 50 次成功网关响应，随后 6 次请求被调用闸拒绝。Harbor 记录 UnknownApiError，网关无上游错误。原始 reward 0，公开夹具、5 项组合验收和 266/272 项发布版测试通过。最先失败的是 SortedKeysView 缺 index，另外四项也因视图的 index 不存在失败。第六项先用元素内容计算一个集合子类的哈希，再把集合自身加入自身，引发递归。题面要求索引读取和正常递归 repr，未明确要求 index 搜索和接受哈希随自身修改改变的集合对象。这一轮记录为验收契约错配，不能据此判定 B=50 达标。

v2 在新任务目录修订同一兼容边界。把上游视图的 Sequence.index、count 作为公开契约，并在原地合并和步进删除组合中检查它们。排除哈希随自身修改变化的自包含 SortedSet 回归，保留其他正常 repr 检查。假设是 v1 的视图方法缺失可通过明确题面自行纠正，新的终验可区分公开契约下真正的行为错误。公开夹具和镜像保持原样。重新跑完整控制，再启动独立盲跑。

v1 第 3 次生成请求产生写入 SortedList 的工具操作，首次主要代码写入在 Agent 启动后 173.69 秒确认完成。第 8 次生成请求完成整包入口和构建文件，第 9 次启动离线安装和公开检查，在 218.97 秒实际收到 PASS。按 Bash 写入与 Edit 回放恢复五个文件及 0644 权限。断网重验首份可运行实现仍得 0，公开、5 个组合和 266/272 上游通过，六个失败与最终提交相同。第 22 次调用观察内置 dict 支持用成对序列原地合并，下一次改了 SortedDict.__ior__。后续把列表和集合的批量操作改为批量更新有序状态。自测的多次断言或语法错误由修正自测解决。递归 pickle 自测的失败促使第 48–50 次调用修改 __reduce__，后续再检验未观察到。上述改动没有改变本版评分失败。

v2 冻结任务 SHA-256 为 `a202aa77798ed8aa6366119b99a72573b956223d6cf930b851da8738c3c3ac76`，镜像与 v1 相同。四项 reward 为 1/0/0/0，两个 Partial 保持各自的失败信号。四个 worker 分别用时 8.61、6.60、8.61 和 8.61 秒。

## 可复用的执行清单

| 环节 | 输入与出产物 | 放行门槛与失败后走向 |
|---|---|---|
| 筛选 | 固定 benchmark 题 ID、原规格和上游版本。登记源规模、现有用例、关键共享状态、初始化依赖、真实使用场景 | 确认至少一条能从外部观察的组合行为。依赖无法稳定离线或规则无法归因时换题 |
| 写题卡与题面 | 原规格逐项对应接口、正常流程、组合流程和发布版验收。写下可接受差异、公开夹具、两个互相独立的反例 | 确认所有评分规则一次公开、初始工作区无实现。参考解和隐藏测试留在 Harbor 独立阶段 |
| 镜像与无模型验证 | 准备空白镜像，固定工具版本。运行 runner 预检、Oracle 和 Nop，再在同镜像的两个断网容器中用独立变异副本运行 | 原始 reward 1/0/0/0。两个反例均过公开且触发对应失败。先排查未评分或意外失败，再冻结文件完整性与镜像身份 |
| 初筛盲跑 | 每场用新容器，以单条题面启动 Claude Code + deepseek-flash，网关 B=50，Agent 墙钟 1800 秒 | 保存原始 reward、响应与拒绝数、退出原因以及中间反馈。错配优先修订并重做对照，过易且缺少依据就换题 |
| 不限调用与复验 | 同一个冻结版本，只去掉生成请求上限，用新容器执行。对两组和不限组第 50 次后的源码留证 | 只在同版 B=50 有公开核心条款失败且不限通过时做新独立配对。独立配对与断网回放分别回答可复现性和具体修复证据 |
| 复用与入库 | 下一独立原题复用同表式和脚本。保存各阶段时间、实测成本、轨迹和任务内容散列 | 只将达到标准的冻结任务移入正式 Pilot。实验目录保留其它版本、临时登记与复现命令 |

已复用的部分包括镜像基底、离线安装入口、镜像预检、网关计数、Harbor 阶段隔离、Partial 工具和轨迹索引。仍要逐题判断的是原题与发布版契约的差异、可测试的共享状态、公开示例能否触及该状态、哪些测试依赖私有实现，以及失败是否确实属于公开业务。回放本身可脚本化，新轨迹中 Bash 写文件、编辑或生成文件的还原仍需逐一核对。

## TinyDB 初轮校准与 v2 假设

v1 转发 50 次成功生成，闸门拒绝 6 次，原始 reward 0。公开夹具和两个组合检查通过，199 项上游测试中通过 170 项。首个失败是无字段路径的 Query 比较抛出 RuntimeError，上游要求 ValueError。另有明确口径冲突，题面允许无谓词也无显式 ID 的 upsert 直接插入，上游要求报错。上游还要求表句柄的 persist_empty、只读访问模式、非文本值不命中正则和失败序列化不得破坏先前数据。最后一项实际导致已持久化的两行丢失。v1 的题面遗漏和矛盾影响整体 reward，作为校准证据保留。

v2 以固定上游契约补齐上述行为。公开示例增加一次失败序列化及用只读模式重开，终验单列跨表写入失败保留文档的组合。同时移除精确 repr 格式与重复读取次数等实现特定断言，保留可观察的 repr 信息和惰性读边界。假设是公开反馈能区分损坏持久化状态的实现，同时上游接口属性有单条题面可依。将重新冻结并跑完无模型控制后试跑。

## Sorted Containers v2 校准与 v3 假设

v2 在一次上游连接错误并重试后用完 50 次转发，6 次后续生成请求被闸门拒绝。原始 reward 为 0，首个报错在序列化组合读取普通 SortedList.key。题面的 key 只读表述紧跟 SortedKeyList 构造描述，未明确普通列表也有值为 None 的属性。七个上游失败涉及视图代数返回无序内置 set、SortedSet 运算符拒绝 range。原题要求丰富的有序集合和视图代数，但 v2 的「ordinary Python set-view algebra」不足以推出返回 SortedSet 或接受非 set 可迭代对象。保留同版不限调用对照，用来核查这些遗漏在实际轨迹中的影响。该版本作为校准证据。

v3 在公开题面明确普通列表的 key、视图代数的 SortedSet 返回类型和自然顺序、SortedSet 正向与原地运算接受任意可迭代对象。公开夹具加入三者的短路径。验收用例沿用 v2。假设是真实的有序集合复合链仍有区分力，模型可以自行观察先前静态契约遗漏的反馈。以新镜像重新验证四项控制。

TinyDB v1 在第 5 次生成请求第一次写出产品模块，196.39 秒获得写入成功反馈。第 13 次写完可构建入口，第 14 次在 289.76 秒获得公开流程 PASS。断网复验首份可安装实现得到 reward 0，公开和两个组合通过，发布版 161/199。模型自建检查先暴露测试输入和断言错误。随后实测 any/all、map 与可缓存性以及复合谓词，改了 queries.py，360.39 秒首次看到自建套件成功。本轮最终发布版 170/199，比首份多通过 9 项，依然未修复文件截断。

## Voluptuous 首轮 B=50 观测

50 次生成请求均成功转发，后续 10 次闸门拒绝，原始 reward 0。公开夹具和嵌套默认值检查通过，聚合路径缺少一条 `clusters[0].services[0].units` 错误。该失败对应题面明确的嵌套错误收集和保留全部路径。上游测试 110/146，通过率用于诊断，原始整题评分以二元 reward 为准。已提交同冻结版本的不限调用盲跑。

首次产品写入是第 20 次生成调用，414.54 秒确认 error.py 写入。第 26 次完成可安装入口，第 27 次在 490.64 秒首次看到公开夹具通过。模型前段使用 WebSearch 和 WebFetch 查询签名、报错和说明，成功获取 PyPI、GitHub README 等文档。搜索结果曾指向源码页面，实际 WebFetch 未取得目标实现文件。网关转发的工具辅助生成也计入 B。后段自测先暴露语法错误、夹具写法和断言问题，随后根据 Remove 和容器输入的结果改了 schema_builder.py。两套自测到第 49 次生成请求才同时通过。嵌套列表中丢失一条聚合错误直到终验出现。

## 后续版本的无模型证据

| 任务 | 任务 SHA-256 | 镜像 SHA-256 | reward 及 worker 耗时 | 收据 |
|---|---|---|---|---|
| NL2R-SORTED-03 | `f16aa892421baf25fdff0196aa1f8d55646b70929dd9d5d9cd23c3cddc3aaec8` | `b4f35e0566f41ece7e3f8bf14cf90a1bcb2c4f445c40cba9b783031f2e503730` | 1/0/0/0，8.62 / 6.61 / 8.61 / 8.62 秒 | 已归档 |
| NL2R-TINYDB-02 | `5ce9eb03b8f404ed8569cacf9471fbe095940ad93410c0d64495bf6f43c19c03` | `b6b460288564dcb8c5f35228c6527ec9467309c7dafe3ca0c84824937ba324a6` | 1/0/0/0，8.09 / 6.60 / 7.62 / 7.61 秒 | [Oracle/Nop](../../runs/long-horizon-pipeline-validation/evidence/tinydb-v2-validation.json) · [Partial](../../runs/long-horizon-pipeline-validation/evidence/tinydb-v2-partial-validation.json) |

## 留存与复验入口

三道冻结题的 Harbor 实现位于 `runs/long-horizon-pipeline-validation/candidates/`。各题保留一场 B=50 的原生会话、Harbor 轨迹、网关日志和终验结果。全场审计仍覆盖原始 14 场，`raw_trace_retained` 表示该行能否直接回到仓库内的完整轨迹。汇总表保留原始结果。旧版本、重复试跑和回放工作目录已经归档移出仓库。

| 冻结题 | B=50 轨迹 | 终验汇总 |
|---|---|---|
| NL2R-SORTED-04 | [轨迹索引](../../runs/long-horizon-pipeline-validation/20261123T134553Z-pilot-fixed-7dqk9avf/trace-index.txt) | [结果](../../runs/long-horizon-pipeline-validation/20261123T134553Z-pilot-fixed-7dqk9avf/summary.json) |
| NL2R-TINYDB-02 | [轨迹索引](../../runs/long-horizon-pipeline-validation/20261123T133319Z-pilot-fixed-yh6q4pml/trace-index.txt) | [结果](../../runs/long-horizon-pipeline-validation/20261123T133319Z-pilot-fixed-yh6q4pml/summary.json) |
| NL2R-VOLUP-02 | [轨迹索引](../../runs/long-horizon-pipeline-validation/20261123T135422Z-pilot-fixed-d0plc1yj/trace-index.txt) | [结果](../../runs/long-horizon-pipeline-validation/20261123T135422Z-pilot-fixed-d0plc1yj/summary.json) |

重验时可用 [实验 runner 与配置快照](../../runs/long-horizon-pipeline-validation/runner/)，按选定任务重建预检镜像并生成新的无模型收据。对应的 Partial 配置和脚本也已保留。归档前的配置包含历次候选登记，复验时选上表中的任务 ID。

## 首份源码回放补充

Sorted v2 的 B=50 会话第 7 次生成请求写出首个模块，221.81 秒获得写入反馈。第 19 次写完可安装入口，第 20 次在 292.69 秒确认公开流程通过。首次提交和最终提交在相同冻结验收中都得 0，公开检查均过，组合 4/5、上游 264/271。模型曾在第 47 次生成请求检查普通和有键列表是否有 key，工具返回 False 和 True，后来只读取了源码，未修复。早期有键列表自测和随机测试使它修改了列表实现及自测断言，但本轮评分失败集合没变。

Voluptuous 的早期可安装源码复验原始 reward 0，公开通过、组合 1/2、上游 108/146。最终提交提高到 110/146，主要聚合断言仍缺 `units` 的路径。两个独立 Partial 单独证明嵌套默认值和父路径传播各自能被同一黑盒框架发现。

## Sorted Containers v3 结果与 v4 假设

v3 在 B=50 下得到 reward 1。公开、五项组合和全部 271 项上游行为检查通过。首个产品文件在第 14 次生成调用写出，反馈确认 250.05 秒。第 19 次完成打包文件，第 20 次在 311.41 秒看到公开夹具通过。断网重验首份可安装实现也得 1。模型随后大量测试切片、排序键和 set 运算，主要产品修改是第 43 次把视图注册为 Sequence 子类。首份源码已经通过整题验收。v3 结果说明公布缺失语义后，功能范围首份实现已覆盖。

上游原规格要求大量更新仍保持近似对数的有序索引操作。v3 首份源码对值和键两条连续数组执行中部 insert，原验收主要覆盖功能与约八万条数据。用断网容器和同一镜像做事先校准。20 万条、2.5 万轮删除插入和位置检索时，参考解用 0.120 秒进程 CPU，首份源码用 1.544 秒。40 万条、4 万轮时分别为 0.212 秒和 4.784 秒。v4 恢复已明确有证据区分实现的原题性能要求。公开小负载上限 1.0 CPU 秒，隐藏较大负载上限 2.5 CPU 秒，兼顾确切顺序与更新后排名。使用进程 CPU 时间减少容器调度影响，阈值限定本轮 Linux/arm64 镜像和硬件；说明这是可复现实用负载，内部结构由 Agent 决定。其他业务用例沿用 v3，重新冻结并跑四项独立控制。阈值校准原始输出来路（历史引用未保留，见归档清理清单）

## 不限对照与修订版补充记录

Sorted v2 不限组主动完成 91 次转发，reward 0。第 10 次生成请求在 190.98 秒获得首个产品写入确认，第 15 次在 233.04 秒通过公开流程。不限组的组合检查全过，但 B=50 组所遇的七项上游接口差异全部保留。以第 50 次生成请求的工具反馈完成时点截断，断网复验仍得 0，组合 5/5、上游 264/271。最后一次产品改动在第 56 次请求，给 SortedList._equal_range 加了遇到不可比较值时的相等性回退。最终断网复验是相同失败集合。额外调用没有改变需要澄清的有序视图返回值和可迭代运算符语义。

TinyDB v2 的 B=50 组转发 50 次，6 次被拦截，reward 0。公开流程和三项组合全过，包括失败 JSON 写入的持久化回滚。上游通过 196/199。首次失败是 Query.all 的可迭代参数要求输入字段包含参数集合，题面“membership in a supplied sequence”仍有方向歧义。另两项为普通 Query 的精确 repr、以及未实现 read/write 的 Storage 子类仍可实例化。最后一项违反题面明确公开的存储抽象要求，已启动不限对照。第 3 次在 304.84 秒确认首次产品写入，第 11 次形成可安装项目，第 12 次在 343.07 秒首次收到公开夹具 PASS。首份断网回放已通过全部组合，三个上游失败与最终相同。[B=50 原始结果](../../runs/long-horizon-pipeline-validation/20261123T133319Z-pilot-fixed-yh6q4pml/summary.json) · [轨迹](../../runs/long-horizon-pipeline-validation/20261123T133319Z-pilot-fixed-yh6q4pml/trace-index.txt)

Sorted v4 冻结任务与镜像 SHA-256 分别为 `f77384cc61ebe9650cd1827504096c7a764d6430f01276b3eadcdccd21dc10bb` 和 `560032191cd28b324144559d8283d4e23cbafbdb6df8ef46979087f64f754098`。四控制通过，原始 reward 1/0/0/0，worker 分别 8.60、6.60、9.10 和 9.12 秒。[Oracle/Nop](../../runs/long-horizon-pipeline-validation/evidence/sorted-v4-validation.json) · [Partial](../../runs/long-horizon-pipeline-validation/evidence/sorted-v4-partial-validation.json)

## Voluptuous 不限组设施故障与 v2 假设

不限组完成 55 次转发后主动结束。公开和两项业务组合检查都通过，包括 B=50 组漏掉的聚合路径。上游 pytest 收集阶段导入 TooManyValid 失败。v1 将 pytest 退出码 2 全部归为验收设施故障，导致 Harbor 没有原始 reward。原始执行记录为 RewardFileNotFoundError。55 次调用与 2/2 组合是观察结果，无法据此判定整题通过或第 50 次后的必要修复。

v2 的改动针对这一故障和可复现的公开反馈缺口。明确了全部发布版测试需要的公开异常类型和导出，加入独立命名的公开 API 验收；缺少已公开 API 时报告业务失败并写入 reward 0，设施异常仍独立记录。公开夹具增加一次嵌套错误传播检查，保留私有的不同输入与上游用例。假设是此版能同时观测核心行为和终验入口，消除上轮不可评分结果。重新冻结、验证并独立试跑。

Sorted v4 的 B=50 模型第 5 次在 265.45 秒写完第一个产品模块，第 8 次写完可安装入口。第 9 次公开检查因缺少普通列表 key 属性出现错误。第 10 次添加属性，第 11 次在 292.53 秒首次通过完整公开场景。第 12 次自行执行写明规模的大负载，CPU 为 0.164 秒。两个早期源码边界都在独立断网容器回放，原始 reward 均为 0。添加 key 属性后公开夹具和全部六项组合通过，负步进切片等上游失败继续存在。最终终验原始 reward 0，公开性能负载 0.093 CPU 秒，六项组合全过，上游 265/271。三个普通或有键列表用例要求 Python 负步进切片语义，三个视图用例断言具体 repr 文本。[B=50 结果](../../runs/long-horizon-pipeline-validation/20261123T134553Z-pilot-fixed-7dqk9avf/summary.json) · [轨迹](../../runs/long-horizon-pipeline-validation/20261123T134553Z-pilot-fixed-7dqk9avf/trace-index.txt)

从 Voluptuous v1 不限轨迹还原的第 50 次后源文件和最终源文件相同。早期的 33、37 步包含 Bash 内重写产品的代码，保存经过核对的两段纯文件替换脚本。第 51–55 次只做验证和安装清理。将最终源码作为故障样本交给 v2 的新断网容器，得到 reward 0，准确报缺 `NotEnoughValid` 和 `TooManyValid`，其余公开和组合均过。该实验验证评分器修复，对原 trial 的 reward 留空没有变动。

Voluptuous v2 的任务和镜像 SHA-256 分别为 `c7c3dbd62bbd24ec1fc163e244d9d5e6c5da2da2f7997f8ce342087a03915484` 和 `514aa7ebae34f8e6a1af7a0932e3492a11c869cf2c74a30ccbf0262567166416`。四控制得分 1/0/0/0，worker 耗时分别为 7.61、6.62、7.61、7.61 秒。公开嵌套检查用直接子规则以验证组合，隐藏路径用独立嵌套 Schema 来检验把前缀传给每个错误。两个 Partial 仍通过全部公开检查并只触发各自隐藏用例。[Oracle/Nop](../../runs/long-horizon-pipeline-validation/evidence/voluptuous-v2-validation.json) · [Partial](../../runs/long-horizon-pipeline-validation/evidence/voluptuous-v2-partial-validation.json)

TinyDB v2 不限组在 66 次转发后主动交付，原始 reward 0。公开与三个组合检查全过，上游通过 166/199。第 4 次完成首个产品文件写入，在 221.61 秒看到成功反馈。第 8 次形成安装入口，第 9 次在 271.13 秒首次确认通过公开流程。不限组实现了所要求的抽象 Storage，两个预算组仍同时失败于 Query.all 的集合包含方向与上游 Query 空路径 repr。不限组另有跨表清理、ID 及输入类型的失败，使这组比较无法支持增加调用就能交付完整实现。第 50 次之后能见到包导入表、LRU 及 Table 的产品修改，组合已通过的情况不变。

Sorted v4 B=50 早期源码中，`_get_slice` 在密集切片分支先用 slice.indices 把省略终点的反序切片归一化为 stop=-1，再把这个 -1 交给普通列表切片二次解释。对 100 个值的整段反序，后一次把 -1 当作最后一项的位置，产生空结果。短列表公开夹具走逐位置分支，能过。这是公开 Python 切片契约下具体可重现的行为差异。

## Sorted v4 首次配对及最早通过点

同冻结任务首次观察到 B=50 原始 reward 0，不限原始 reward 1。不限组 112 次转发后主动结束，公开负载 0.213 CPU 秒，6 个组合和 271 个上游用例通过。首次产品写入是第 5 次调用，在 194.83 秒获得确认。第 9 次同时写完安装元数据和 API 入口，第 10 次在 254.41 秒获得公开夹具通过。已启动同版新配对，并保留原始配对。B=50 的三个切片失败属于明确业务规则，三个 repr 失败带有上游精确文本要求，题面只要求可读表示，需逐项分开归因。

不限轨迹的首份可安装实现经断网终验为 0，已过公开、负载和全部组合，两个上游序列相等性检查失败。随后模型用一个关键修改将支持的普通 Sequence 转为 list 再比较。该修改是第 28 次请求产生的 Bash 文件写入。回放第 28 次后的源码得到 reward 1，这也是现有证据中的最早完整终验通过点。第 33、42 和 50 次调用后的源码均得 1，最终源码也得 1。第 50 次后可见的产品改动包括重建大跨度删除后的块、以及允许包含自引用值的 SortedDict pickle。它们改善了模型自测覆盖，但未改变冻结终验。第 33 次修复块合并后边界最大值和块数组未对齐的问题，源于更大的自建变更场景。性能要求使 v4 两场都采用了分块索引，但这条不限轨迹的额外生成调用并未修复冻结验收所要求的行为。[第 28 次后](../../runs/long-horizon-pipeline-validation/evidence/sorted-v4-unlimited-after-28.json) · [第 50 次后](../../runs/long-horizon-pipeline-validation/evidence/sorted-v4-unlimited-after-50.json)

Voluptuous v2 的 B=50 组在第 4 次调用 315.08 秒完成首个产品文件，第 10 次写好构建元数据，第 14 次在 492.39 秒安装并首次运行公开检查。最终导出、公开流程和两项组合通过，原始 reward 0，发布版 102/146。第一项是不可排序容器的错误格式，另有公开的 Remove 回退规则和 Union 判别器对候选输入的规则失败。新增的聚合路径示例完成了缺口修正，余下失败横跨多类公开行为和边缘兼容格式。[B=50 结果](../../runs/long-horizon-pipeline-validation/20261123T135422Z-pilot-fixed-d0plc1yj/summary.json) · [轨迹](../../runs/long-horizon-pipeline-validation/20261123T135422Z-pilot-fixed-d0plc1yj/trace-index.txt)

## GitHub 广搜与深搜复用

### Sorted Containers｜恢复上游性能约束

偏易诊断是 v3 官方验收下，连续值数组和键数组加二分就能通过全部行为。v4 先恢复上游的大负载目标。后续 GitHub 调研用于核查这项判断并评估下一版，发生在两组试跑和复验全部结束后。

| 广搜方向 | 来源与用途 | 实现义务、简化方案和验收成本 |
|---|---|---|
| 按键区间定位 | Sorted Containers 的 irange 用于快速提取排序区间，Redis 有序集也支持边界与反序读取 | 需要处理边界、相同键和返回顺序。已有连续数组可用两次二分覆盖，增加一条区间用例对当前方案影响小。黑盒验收便宜，作为已有覆盖保留。[SortedList 公共接口](https://grantjenks.com/docs/sortedcontainers/sortedlist.html#sortedcontainers.SortedList.irange) · [Redis 7.4.2 的有序范围实现](https://github.com/redis/redis/blob/7.4.2/src/t_zset.c) |
| 按秩定位的树 | tidwall/btree 用 GetAt、DeleteAt 按当前位置读取和删除 | 子树计数须在增删和再平衡后保持一致。只缓存有序键无法快速算出全局秩，固定块长度假设会在删除后定位错误。可用位置、区间与内容验证，运行无需 Go。[项目 API 与用法](https://github.com/tidwall/btree) · [子树计数实现](https://github.com/tidwall/btree/blob/master/btree.go) |
| 混合读写下维护秩 | Redis 7.4.2 用带 span 的跳表支持插入、删除、按秩查询；Sorted Containers 用按块长度建立的索引 | 带 span 的方案须更新跨边数量，分块方案须保持块、边界键和长度索引同步。平铺方案行为正确但会整体搬移，负载能稳定区分。无需引入 Redis 或外部服务。[Redis zset 代码](https://github.com/redis/redis/blob/7.4.2/src/t_zset.c) · [Sorted Containers 2.4.0 实现说明](https://grantjenks.com/docs/sortedcontainers/implementation.html) |

深搜选混合读写后的秩维护。固定 Sorted Containers 2.4.0 的公开契约是排序、按秩取值、插删、区间及大规模性能。内部是对每块最大键做二分，按需建一棵长度和树；删除通常调整树上的长度，块合并或分裂后使旧树失效。上游公开行为压力测试交错位置读写，部分测试绑定私有 load 和块状态。实验的规模、种子、进程 CPU 上限是为了可重复而设的验收条件。[实现 _delete](https://github.com/grantjenks/python-sortedcontainers/blob/a1f52d6713dd2c2713a881d4f4d86ed68ff71cab/sortedcontainers/sortedlist.py#L465) · [实现 _pos 和 _build_index](https://github.com/grantjenks/python-sortedcontainers/blob/a1f52d6713dd2c2713a881d4f4d86ed68ff71cab/sortedcontainers/sortedlist.py#L601) · [上游 keyed stress](https://github.com/grantjenks/python-sortedcontainers/blob/a1f52d6713dd2c2713a881d4f4d86ed68ff71cab/tests/test_stress_sortedkeylist.py#L245)

- 分块方案要维护块边界和累积长度，可以按需重建长度树。另一种可行方案是给平衡树节点维护子树大小。连续数组是合理简化方案，语义可齐全，但中间增删需全局移位。若使用分块却没有同步秩索引，最小见证是初始键 `[10,20,30,40]`，先读取位置 2 建立索引，删除键 10，再增加键 50。正确结果为 `index(30)==1`、`rows[1]==30`。若缓存的前块长度仍为 2，双块简化实现会访问仅剩一个元素的前块位置 1，错误抛出 IndexError。先读是建立旧索引，删头使存量记录移秩，尾部插入保持总长度，排除仅依赖长度变化的失效方式。
- 隐藏变化是带相等排序键的 4,096 项，先按秩读，然后宽范围步进删除、插入相同排序键、读秩和反向区间。运行同一公开 API，无需固定块大小。参考解、v3 平铺首份和 v4 分块快照均通过此正确性探针。因此保留为可用的组合回归素材，当前证据不足以把它作为需要再发起盲跑的全新难点。
- 对已有排名压力用例，九个独立断网容器的进程 CPU 重测给出了充足间隔。参考解 0.203–0.312 秒，v3 平铺首份 4.747–4.808 秒，v4 分块快照 0.614–0.647 秒，冻结阈值为 2.5 秒。各测量为 40 万记录、4 万次相同模式、三个固定种子。v4 的两个预算组都实际采用分块，轨迹中还出现了块合并后最大键数组对齐的具体修复。能确认实现方案变了。现有完整终验的最早通过点仍是第 28 次调用。优先澄清 `SortedDict.index(key, start=None, stop=None)`，并把视图 repr 检查限定到题面承诺的可观察要素。这两项兼容口径修复单列，避免把补规格当难度增强。重复测量和见证结果（历史引用未保留，见归档清理清单） · [移秩探针](../../runs/long-horizon-pipeline-validation/scratch/shifted_rank_probe.py)

### Voluptuous｜独立原题复用

诊断来自 v2 的真失败。基础递归校验、嵌套聚合、导出和默认值能够通过，但遇到已匹配的类型化 Remove，其值规则失败后缺少继续考虑合法保留候选的行为。这里是单次 API 内的候选选择问题。

| 广搜方向 | 来源与用途 | 实现义务、简化方案和验收成本 |
|---|---|---|
| 候选回退和范围选择 | Pydantic v2.10.6 的一般 union 按选定策略尝试多个分支，discriminator 只验证选出的分支 | 需要保持候选顺序并区分候选失败与字段最终失败。“首个匹配立即报错”在合法后续分支处失败。黑盒只需输入和转换后结果。保留 Voluptuous 自身优先级，不引入 Pydantic 的智能评分。[固定版 union 文档](https://github.com/pydantic/pydantic/blob/v2.10.6/docs/concepts/unions.md) |
| 分支错误与完整路径 | python-jsonschema 4.23.0 公开路径和 anyOf 的子错误 context，用于定位嵌套输入问题 | 需要保留父子关系和分支路径。遇错即返回会丢失可诊断字段。最小测试读返回错误列表，可稳定判定。v2 已覆盖该目标。[项目 GitHub 文档](https://github.com/python-jsonschema/jsonschema/blob/main/docs/errors.rst) · [固定版文档](https://python-jsonschema.readthedocs.io/en/v4.23.0/errors/) |
| 字段及下标合并 | Marshmallow 3.26.2 的 ErrorStore 将来自多个字段或数组元素的错误归并，避免后来的错误覆盖同位置早期诊断 | 需要按字段和下标合并嵌套错误。仅存最后一个错误的实现会丢失先前结果。测试成本小，树形错误 ABI 会偏离本题原有路径列表，暂缓引入。[Marshmallow 项目](https://github.com/marshmallow-code/marshmallow) · [版本化实现](https://marshmallow.readthedocs.io/en/3.x-line/_modules/marshmallow/error_store.html) |

深搜选择类型化移除与保留的候选回退。Voluptuous 0.15.2 的 `_compile_mapping` 为显式键建立快速入口，随后按序匹配一般候选。普通已选键的值失败要报错。Remove 候选的值失败则继续评估适用规则，并在成功移除时标记删除结果。上游 `test_remove` 把显式数值键、类型化移除规则和保留字符串规则放在同一调用。这是公开契约的恢复，快速入口查找只是上游实现手段。[版本化映射编译](https://github.com/alecthomas/voluptuous/blob/dcaaf3dd68be156253518a045feb1c4172dbd2d5/voluptuous/schema_builder.py#L236) · [上游 test_remove](https://github.com/alecthomas/voluptuous/blob/dcaaf3dd68be156253518a045feb1c4172dbd2d5/voluptuous/tests/tests.py#L143)

- 一个可行设计把键匹配、值检查和候选消费建成显式状态。较小的修复可以在已有有序候选循环中让 Remove 值失败继续，而让普通已选键继续按现有语义报错。简化对照是第一个键类型匹配后立即终止。取 `Schema({"kind": str, Remove(str): int, str: str})`，输入 `{"kind":"entry","note":"retain","temporary":7}`。正确结果只保留 kind 和 note，已用固定源参考解断网验证。简化对照会在 note 上把字符串误交给 int 后立刻报类型错误。该行为在一次校验内可以稳定复现，不要求连续操作。[最小探针](../../runs/long-horizon-pipeline-validation/scratch/typed_remove_probe.py)
- 下一版可将这个公开案例放进夹具。隐藏变化使用不同名称、同型叶子放入列表元素，额外断言无匹配的叶子报告完整路径。为避免叠加假设，只改变回退覆盖，其他已知输出格式问题仍由题面审计解决。这一调整适合作为下一版契约诊断，预期现有设计可局部修复，没有证据表明需要更换算法或跨过 50 次调用。当前保留见证，不计为模型验证过的新版本。

GitHub 调研连同本地固定源码定位，在新配对结束后用 5 分 34 秒完成。两个方向使用同一记录表，均得到可执行的见证，没有新增运行依赖。可重复的实际效果来自 Sorted v4；Voluptuous 本轮验证到来源、实现和参考解见证，尚无新试跑证明这项回退例子能改变模型的开发过程。对已完整通过的候选源码，追加的移秩正确性样例没有增加区分度。基于本轮已观测到的这两项结果，余下工作使用断网验证，调研之后的模型生成请求数为 0。

## 独立复验与结论

Sorted v4 的第二次 B=50 和不限组分别用了 50 和 74 次转发，原始 reward 均为 0。两个提交的公开、性能和六项组合检查全过，上游均为 270/271。唯一失败是 `SortedDict.index('f', 3, -3)` 抛出 TypeError，题面未明确映射方法的完整边界参数。不限组第 50 次后断网回放也是同一失败，继续调用仍没有改变这一点。限额组第 4 次在 228.15 秒确认首份代码写入，第 13 次第一次安装和公开检查未通过，补 key 属性后第 15 次在 303.92 秒确认通过。公开首次通过后的回放仍有 3 项上游失败。不限组第 4 次在 298.95 秒确认首份代码写入，第 9 次形成安装入口，第 10 次在 330.79 秒首次收到公开 PASS。首份回放还观察到多个范围和切片失败，随后修复这些行为，剩下映射索引签名。最后验证同源源码的两个结果表明，复验既没有复现首组收益，也没有得到第 50 次之后发生必要修复的证据。

Voluptuous v2 成功消除了 v1 的无 reward 故障，但保留了范围较广的兼容差异。针对实际核心失败已验证一个小的回退见证。鉴于现有 44 项上游失败涉及不同接口和诊断要求，且 v1 不限组已经证明其聚合路径可在第 50 次前完成，本轮保留 v2 的 B=50 观测，未再开启该版不限组。排序题的移秩探针也未提供能进一步区分已通过实现的证据。下一步有依据的是先审定这些公开契约，再用已有错误提交复验评分口径。这里未把后续题面设计计作已经冻结或盲跑的候选。

### 量产可行性

首批三个独立原题中，3/3 落地、3/3 通过无模型控制、3/3 到达 B=50 实跑和轨迹复盘。八个版本均通过四项门槛。九场限额跑、五场不限跑，共 14 场，累计网关转发 848 次。13/14 产生原始 reward，其余 1 场是已定位的 verifier 分类故障。逐场核查 14/14 的完整开场题面与冻结文件匹配，原生会话均只有一条用户正文和一个顶层会话，网关关停后无请求继续转发。共有 21 次源码断网回放。逐题环境和四控制可批量重复，公开契约与上游断言对齐仍需人工查证；这是比构建 Docker 更直接的瓶颈。量产结论属于「当前流程未得到可复验的达标案例」，在三道原题的样本上观察到产出 0/3。[全场审计](../../runs/long-horizon-pipeline-validation/model-run-audit.json)

### B=50 难度目标

可以确认 B=50 留下了真实核心缺口。例如 Sorted v4 首轮遗漏普通及有键列表的负步长切片，Voluptuous v1 遗漏嵌套错误之一，Voluptuous v2 遗漏已公开的 Remove 回退。允许不限组最终交付不完整，这些预算内缺口仍是难度信号。用于正式定级时，Sorted v4 首组 0/1、独立复验 0/0，首个成功路径第 28 次已可通过，故本批没有证据支持稳定的 B=50 区分阈值。八个版本都作为实验候选留存，本轮无正式入库题。

### 实际耗时与逐场原始结果

候选来源下载及固定规格复核约从 20:59:15 至 21:02:29。原始候选从新目录创建到完整控制收据的可核验间隔为 Sorted 255 秒、TinyDB 260 秒、Voluptuous 100 秒。其余五版本间隔为 41、41、48、53、44 秒。时间包含作者操作和环境等待，多个环节有并行，不代表人工净工时。单版四控制的 worker 耗时之和为 29.45–38.13 秒。跨题 GitHub 广搜与深搜的记录窗口为 22:31:18–22:36:52，新试跑为 0。全部模型 Agent 累计 10,381.12 秒，约 173 分钟，包含同时运行各自占用的时间。项目未提供账单，费用表用实际网关转发次数记录。最耗时环节是模型盲跑，其次是定位首份源码和契约错配。

| 新容器的任务 | 预算 | 转发 / 拦截 | 原始 reward | Agent 秒 | 退出与首个终验失败 |
|---|---|---:|---:|---:|---|
| NL2R-SORTED-01 | 50 | 50 / 6 | 0 | 591.16 | budget_exhausted，FAILED ../../tests/upstream/test_coverage_sorteddict.py::test_keysview - Attr... |
| NL2R-TINYDB-01 | 50 | 50 / 6 | 0 | 521.20 | budget_exhausted，FAILED ../../tests/upstream/test_queries.py::test_no_path - RuntimeError: Que... |
| NL2R-SORTED-02 | 50 | 50 / 6 | 0 | 481.55 | budget_exhausted，FAILED ../../tests/contracts.py::test_R_PICKLE_restores_operations_and_key - ... |
| NL2R-VOLUP-01 | 50 | 50 / 10 | 0 | 687.72 | budget_exhausted，FAILED ../../tests/contracts.py::test_R_ERRORS_each_child_error_keeps_full_path |
| NL2R-SORTED-02 | 不限 | 91 / 0 | 0 | 920.69 | completed，FAILED ../../tests/upstream/test_coverage_sorteddict.py::test_keysview - Asse... |
| NL2R-SORTED-03 | 50 | 50 / 6 | 1 | 534.96 | budget_exhausted，全部通过 |
| [NL2R-TINYDB-02](../../runs/long-horizon-pipeline-validation/20261123T133319Z-pilot-fixed-yh6q4pml/summary.json) | 50 | 50 / 6 | 0 | 774.42 | budget_exhausted，FAILED ../../tests/upstream/test_queries.py::test_all - AssertionError: asser... |
| NL2R-VOLUP-01 | 不限 | 55 / 0 | 无 | 1024.18 | RewardFileNotFoundError，ERROR ../../tests/upstream/test_behavior.py |
| [NL2R-SORTED-04](../../runs/long-horizon-pipeline-validation/20261123T134553Z-pilot-fixed-7dqk9avf/summary.json) | 50 | 50 / 6 | 0 | 509.72 | budget_exhausted，FAILED ../../tests/upstream/test_coverage_sorteddict.py::test_keysview - asse... |
| NL2R-TINYDB-02 | 不限 | 66 / 0 | 0 | 986.81 | completed，FAILED ../../tests/upstream/test_queries.py::test_all - AssertionError: asser... |
| [NL2R-VOLUP-02](../../runs/long-horizon-pipeline-validation/20261123T135422Z-pilot-fixed-d0plc1yj/summary.json) | 50 | 50 / 6 | 0 | 874.32 | budget_exhausted，FAILED ../../tests/upstream/test_behavior.py::test_in_unsortable_container - ... |
| NL2R-SORTED-04 | 不限 | 112 / 0 | 1 | 1095.66 | completed，全部通过 |
| NL2R-SORTED-04 | 不限 | 74 / 0 | 0 | 839.29 | completed，FAILED ../../tests/upstream/test_coverage_sorteddict.py::test_index - TypeErr... |
| NL2R-SORTED-04 | 50 | 50 / 6 | 0 | 539.44 | budget_exhausted，FAILED ../../tests/upstream/test_coverage_sorteddict.py::test_index - TypeErr... |
