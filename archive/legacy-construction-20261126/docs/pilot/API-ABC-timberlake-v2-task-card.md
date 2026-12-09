# ABC Timberlake v2：完整采集与恢复版

> 历史归档，2026-11-26：此路线已停止作为主线；旧配置和脚本不应直接执行。完整轨迹、重复日志与临时题包已清理，部分元数据无损压缩。文中先前的保留/可回放描述为历史状态，当前可用性以归档根目录 README 和 retention-summary.json 为准。

> 清理说明（2026-11-25）：按用户要求，已删除本轮旧题包、中间审核/诊断材料、原始运行目录及上游下载副本。本文件保留最终结论和已知问题；文内历史运行标识仅作记录，不能再据此访问原始收据或回放。最新题包未因清理改动，已知题面/验收问题仍需另行修正。

## 本轮约束

用户于 2026-11-24 要求补回已省略功能，外部服务本地模拟，采集、文件发现、重试与恢复由被测程序实现；保留全部旧验收；重新生成一次性题面、参考解和测试，审核后统计规模，**本轮不运行模型**。

后续遵循 [出题范围与功能保留规范](task-construction-policy.md)：不得擅自删减、弱化或替换已经选定的功能和验收。任何范围变化先取得用户明确同意。最终保留任务 ID 为 API-ABC-TIMBERLAKE-V2；旧任务和原始试跑已按清理要求删除。

## 完整交付

- 一次性完整题面：[instruction.md](../../tasks/pilot/API-ABC-TIMBERLAKE-V2/instruction.md)。第 1–6 节与旧版逐字一致，第 7–12 节增加恢复职责。初始说明仅更正了“外部服务全部由 ingestion 替代”的旧边界描述。
- 参考解：[solution](../../tasks/pilot/API-ABC-TIMBERLAKE-V2/solution/IMPLEMENTATION.md)。入口 job-tracker 与独立 job-notifier，Python 标准库实现，不使用 Hadoop/S3/工作流/队列 SDK。
- 原有验收：[tests/check.py](../../tasks/pilot/API-ABC-TIMBERLAKE-V2/tests/check.py)，与旧版文件字节一致，25 项保留。
- 新增验收：[tests/acquisition.py](../../tasks/pilot/API-ABC-TIMBERLAKE-V2/tests/acquisition.py)，D01–D34；累计入口 verify.py，正式 test.sh 计算整题 reward。
- 公开模拟器：environment/fixtures/mock_upstream.py，只提供 HTTP 响应、请求日志、故障脚本和幂等效果去重，不实现 tracker/采集算法。旧 sleepjob.jhist/conf.xml/LICENSE 夹具保留。

## 原功能、恢复方式与验收

| 原职责 | 本版题面与参考责任 | 主要新验收 |
|---|---|---|
| RM/Proxy 列表、详情、配置、计数器、任务采集 | §7；transport/upstream/collector 主动逐项请求，完整快照成功后发布；修补 null/ 作业名，输出公共链接 | D01、D02、D28 |
| 超时、非 JSON、非成功响应、standby 地址更新、禁止自动重定向 | §7；持久退避和失败阶段，网络有限超时；RM/Proxy 独立地址 | D03、D04、D31 |
| 运行中与历史轮询、首轮回填和近期重叠窗口 | §7；独立 live/history 检查点和截止时间，公平推进；历史窗口、最新作业优先和数量上限 | D10、D14、D19、D20、D33 |
| 30 ticks 未见后 GONE 与重现 | §7；lastSeen 持久化，直接 ingestion 原规则不变 | D08 |
| HDFS 日志目录探测与历史文件发现 | §7；本地文件系统 HTTP facade，只替代连接协议；UTC 日期/序号目录、匹配文件、逐文件读取由程序完成 | D01、D05、D07、D20 |
| 历史解析、配置、错误及重试统计 | 旧 §6 保留；主动采集接入同一编译器、source receipts、flow、命令和 journal | D05、D06、D22、D27；旧 C18–23 |
| 独立归档 JSON 格式与 S3 查询 | §8；构造对象键、冷读 fallback、flow prefix 列表、SUCCESS/CPU/计数器转换 | D09、D23 |
| 旧详情淘汰、成功作业索引上限与按需重载 | §8；释放 full-source bundle，保留 locator 并重新请求；近期成功索引受 jobLimit 限制，归一化持久视图与冻结快照按旧契约保留 | D11、D34 |
| 真正的 kill PUT 与本地终态更新 | §9；在现有租约/收据系统中 dispatch，真实请求、202 后共同提交，远端成功但本地未提交时同 key 重试 | D12、D21、D26、D30 |
| 独立 Slack bot | §10；独立进程只消费 SSE，持久游标/phase/outbox，重连、过滤旧/root、格式化与 webhook 重试 | D15、D16、D18、D24、D25 |
| 静态页面、路由与调试开关 | §11；本地可用列表/详情/flow/kill/SSE 页面，--debug 与诊断 API | D17、D29；页面交互另做源码审核 |
| 必须自行实现的核心与允许依赖 | §12；IMPLEMENTATION.md，依赖和源码审核；不禁止通用 JSON/XML/HTTP/SQLite 能力 | D32 与出题侧源码审核 |

所有恢复链消费同一 cluster/job。主动历史输入/归档 materialization 进入既有 source 序号和事务；kill 改变同一 canonical job；查询快照、flow、SSE 和 notifier 均消费其结果。没有用额外无关题目填规模。

## 明确的协议适配与兼容决定

外部协议使用确定性本地 HTTP facade，未要求重新实现 Hadoop 部署、HDFS 二进制传输或 AWS 认证 SDK。主动请求、文件发现、转换、调度、重试和恢复保留在被测程序中。多地址 CLI 的配置能力转为持久 collector 配置；Go 专属 pprof 转为可移植 --debug/state；页面保留相关交互，不要求原视觉样式和前端构建工具。

旧 manual ack 必须不改 job state，因此恢复的“202 后立即本地 KILLED”放在新增 dispatch/legacy kill 路径；不改旧验收。冷 GET 不产生全局 revision，与 POST archive materialization 区分。旧持久 job/快照不可因缓存淘汰而删除，所以淘汰完整 source bundle，并在详情访问时真正外部重载；不能拿已有 canonical 数据冒充重载。

归档 counter 同名跨 map/reduce 只输出一次，progress 使用旧题统一的 0..1 表示。保留原归档 CPU 时间语义，修正源代码重复 counter/progress 表示不一致，未静默沿用已知缺陷。

## 实际规模与难度定位

统计使用 scripts/code_metrics.py，lizard 1.26.1；不计测试、模拟器、文档和第三方代码。

| 范围 | 有效代码 | 函数 | CCN 总和 |
|---|---:|---:|---:|
| 旧参考服务 | 772 | 57 | 281 |
| 恢复后服务端，含共享 transport，不含 notifier/UI | 1375 | 98 | 521 |
| 独立 notifier | 142 | 11 | 40 |
| 非 UI 必做实现合计 | **1517** | **109** | **561** |
| webui.py 内嵌 UI 资源，单列 | 49 | 不计入 Python 算法函数 | 不作算法复杂度比较 |
| 整个参考交付包 | 1566 | 109 个 Python 函数 | 561 |

非 UI 实现约为旧解的 1.97 倍，已接近 Sorted/Voluptuous 的约 1500 行参考量级；服务端单独为 1375 行。函数数仍低于这两者的 134/180，单个 route 函数 CCN 高达 80，不能把相近总行数或 CCN 当作同样结构难度。

这是一份已观察合格解的规模；不能证明它是最小解，也未证明模型会需要长修复轨迹。当前定位为“原功能恢复、契约与无模型审核完成、实际非 UI 规模接近 1500，长程难度待实测”。本轮模型请求为 0，不追加 B=50。

构建阶段参考包非 UI 共 1517 行、109 个函数；当时完成正反对照及 Linux 验证。中间审核报告及原始收据已清理，验收复核发现的问题见下方最终 B=50 总结。


## 2026-11-24：后续唯一一次 B=50

用户随后授权对本完整恢复版执行一次 B=50，四类新架构/浏览器/性能/夹具改造继续搁置。正式结果 43/59、reward=0；修正确定的检查器问题后 47/59，排除未明确规格的诊断口径为 51/59。预算用满，但第 38 次之后产品代码未再修改；未交付独立 notifier 和实现说明。结论为完成负担增加、持续核心业务修复证据不足。轨迹摘要、验收问题及不同口径的评分见 [B=50 报告](../experiments/abc-timberlake-v2-b50-validation.md)。本节不覆盖上述功能恢复阶段的无模型审核记录。
