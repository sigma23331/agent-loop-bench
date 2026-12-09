# Souin：已有代码库上的选择性失效屏障

> 历史归档，2026-11-26：此路线已停止作为主线；旧配置和脚本不应直接执行。完整轨迹、重复日志与临时题包已清理，部分元数据无损压缩。文中先前的保留/可回放描述为历史状态，当前可用性以归档根目录 README 和 retention-summary.json 为准。

状态：**保留作本次冻结试跑复现，暂不建议正式入库。** B15=0、B50=1；独立额外诊断发现legacy flush与新屏障交互漏检。下一版验收补丁另附，不覆盖原成绩。见[实验报告](../experiments/souin-evolution-pilot-20261125.md)。

- 官方来源：ABC-Bench `task_darkweak_souin__debug_profiling`，上游 `darkweak/souin`。
- 固定上游：`07181098f00f23f84e3bd4242ac43978765b3ecc`。4514个上游文件与ABC比对，4512相同；另外2个是配置与被挖空的profiling实现。8个ABC额外启动/验收/二进制文件不当作上游功能。
- 恢复策略：保留完整上游文件树，恢复原profiling实现与配置；不删除插件、旧测试或已有功能。实验基线另外单列隐藏键表示校准与Age精度策略，详见来源收据及基线补丁。
- 固定任务：`sha256:27c0bb0ba80eb837874fdfa07946d202da6913490936f412cdcf4a808000860e`。
- 固定镜像：`sha256:36f90f5302feedca0fe35cc490c885ed06f48577fe790bb6dee8bfa61c702a69`。
- 题面984英文词，高层目标、外部契约与兼容红线三段。公开薄HTTP适配器仅调用真实缓存库；评分器用其同版密封副本重建，避免只改适配器通过。

## 范围与耦合

| 能力 | 旧行为保留/新增 | 可观测验收 |
|---|---|---|
| 原缓存、Vary、ETag、状态、配置与各框架集成 | 保留全部原测试文件；实验基线明确记录修补 | 16个含测试模块、116个原测试顶层函数；补测后126个顶层函数/143个测试事件 |
| 新批量失效、完整Schema、整批验证 | 新增；重复对象成员使用末值、非法UTF8与语法400、语义422、方法405 | `test_schema`、`test_atomic_validation` |
| 去重计数、变体及全分组引用清理 | 新增；不删除非匹配缓存 | union/count、Vary selectivity、group cleanup、concurrent batches |
| 在途旧请求不能复活已失效内容 | 新增；晚到标签也须协调 | inflight key、late group、new generation、selective pending |
| 同物理存储的跨处理器共享、独立存储不受影响 | 新增；包括独立存储的请求合并 | storage identity/peer、independent pending/coalescing |

参考解变更6个产品文件，涉及API、请求执行/合并、存储表示与分组索引四层。文件数是参考实现证据，不能声称所有合法实现必然需要相同布局。允许短时共享元数据锁，但失效不能等待被阻塞的origin；不要求默认内存缓存跨重启持久化。

## 验收与独立审核

- Agent初始环境只有完整基线、旧测试和公开补充回归，没有新增FTP或参考解。
- 34个原测试文件逐字不变；增加1个公开回归测试文件，不冒充原生测试。
- P2P完整性检查文件SHA与原顶层测试终态pass，避免删除/跳过测试。
- FTP由独立sub-agent先读题面编写，通过真实HTTP和独立origin gate控制顺序，不导入产品私有常量/辅助。
- Oracle=1、Nop=0、合法JSON变体=1；三者P2P均143/143，FTP分别15/15、0/15、15/15。
- 六个定向错误实现全部被检出，包括新功能全过但旧行为退化的对照。
- 核心正式指标为Go **statement coverage**：原测试70.08%，公开补充后75.21%；不将其改称权威行覆盖率。

完整证据：[冻结准入](../../runs/souin-pilot/frozen-admission.json.gz)、[独立准入](../../runs/souin-pilot/independent-pretrial-admission-v2.json)、[独立审核](../experiments/souin-independent-review.md)。

## 原有环境的实际边界

21个Go module不能用一次根目录`go test ./...`覆盖。逐模块运行所有包含原测试的包；没有原测试的示例/插件另记构建状态。Go-zero示例缺生成文件，Skipper示例的依赖API不匹配，Tyk锁文件需要整理，Traefik override存在原始构建问题；均未删除源码，也不把这些无测试目标伪装成已通过。

固定实验环境的原测试和全部验收可在断网Docker中运行。没有据此宣称仓库所有历史集成/E2E、外部存储部署组合都已全面验证，或所有线程调度下都具有数学意义上的确定性。
