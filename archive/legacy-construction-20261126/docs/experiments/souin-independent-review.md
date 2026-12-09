# Souin 初步测试独立审核

> 历史归档，2026-11-26：此路线已停止作为主线；旧配置和脚本不应直接执行。完整轨迹、重复日志与临时题包已清理，部分元数据无损压缩。文中先前的保留/可回放描述为历史状态，当前可用性以归档根目录 README 和 retention-summary.json 为准。

> 2026-11-25 项目整合更新：本报告及相关产物现统一位于 `/Users/sigma2331/Desktop/代码/agent-loop-bench`。完整模型轨迹和重复运行日志已按用户要求删除，不再可回放；保留精简轨迹证据、分析、原始评分、预算记录、提交差异及独立审核。文中先前的完整轨迹保留描述为历史状态。路径与清理记录见 [整合记录](../../runs/integration-20261125/README.md)。

审核人：独立 sub-agent `souin_independent_review`。日期：2026-11-25。本报告记录实查证据与待满足条件；没有运行证据的项保持待补，不以设计意图视为通过。审核人不编写本题参考实现。

## 基线恢复与版本固定

当前已核对项目构题政策、审核清单、ABC 静态筛选报告、逐文件指标及官方训练元数据。原来源为 `task_darkweak_souin__debug_profiling`，任务要求恢复 debug/pprof 路由。ABC 数据未携带 Git 历史，因此不能把 ABC 文件快照直接称为上游完整 commit。

待核验：上游仓库 URL、完整 commit SHA、标签与文件树指纹；ABC 快照与上游逐文件差异；被挖空范围的恢复依据；任何额外构建/语义修复的独立登记。禁止随意选最新版本后声称恢复了同一基线。保留全部选定源码、模块和原测试，不得用减范围换取通过。

## 原生测试范围与核心覆盖率

静态资料中整仓 35 个测试候选文件、122 个声明；按嵌套 Go module 边界排除后 root module 为 17 个候选文件、36 个声明。这些不是运行通过的测试数。`go test ./...` 不会自然遍历嵌套 module，故必须登记 root 与所有独立 module 的原测试运行矩阵，区分实际用例、子测试、跳过与失败。ABC 注入的 `test_connect.py`、`test_function.py` 及任务级验收不算原生测试。

覆盖率分母必须在测量前声明。核心生产包应包含无测试/零覆盖文件，不能只平均被运行包的百分比；使用覆盖 statement 加权汇总，并注明 Go 工具报告是 statement coverage（不冒称逐行覆盖率）。需分报 root、所选核心范围及嵌套模块；仅用原测试的覆盖率与补测后的覆盖率分开。若原生覆盖率不足 70%，该门槛没有通过，不能隐式改成补测后达标。

待实查：具体命令、Go/toolchain/dependency 固定、JSON 测试事件、coverage profile 与核心文件清单、失败是否原有缺陷。原测试文件须固定散列用于 P2P，不能因容器或竞态失败而删除。

## 离线运行与确定性

待核验：所有依赖、Go 自动工具链和运行时资产预装后，禁止外网条件下可构建、运行原测试并启动产品；只设置 `GOPROXY=off` 不等于网络隔离。Go 多 module 的 local replace 与实际使用版本需确认，避免 root 改动未被插件消费。任何 Redis/数据库/上游模拟服务只能承担服务协议，不得代替产品缓存键、失效、重试或状态逻辑。

重点审查真实时间/sleep、随机端口与种子、并发压力测试、pprof 采样耗时、依赖容器启动等待。一次成功不支持“100% 确定性”。

## 修改题与验收准入

冻结题面到达后逐条反向核对：600–1,200 词，背景不泄露内部定位，外部入口/字段/错误顺序/状态变化可确定，兼容旧行为；跨模块修改存在因果传播而非纯文件数量。参考解应保留既有核心而非通过整体替换架构规避目标。

验收必须独立运行：冻结旧测试 P2P 与隐藏新测试 FTP 分离；Nop 的每个 FTP 在应用正常启动后因业务断言失败，Oracle 全部通过；4–6 个错误对照各有目标断言且不是无效或等价突变；合法变体通过。隐藏黑盒断言不得导入被测内部辅助，不得要求题面未承诺行为。测试失败与环境失败分别记录。验收文件、参考答案、对照、结果不能进入 agent 可见初始文件树。

仅在以上检查完成后允许用户授权的一版 `deepseek-flash B=15`，不追加第二版或 B=50。B=15 失败只支持该配置下未完成，不能单独推出长程推理难度。

## ABC 快照静态实查（已提取源，只读）

实查路径 `/private/tmp/souin-pilot-work/abc/darkweak_souin`，未修改源文件。共 21 个非 vendor `go.mod`，含根 module 与 20 个嵌套 module。

- 去除 `/* ... */` 块注释后，根 module 的 Test 声明由 36 降为 **30**；整仓由 122 降为 **116**。这只是更准确的活跃声明提示，仍需 `go test -json -count=1` 证明真正运行。根目录 16 个 `_test.go`，其中 4 个 surrogate 测试文件的测试整体处于块注释内，`tests/mock.go` 是夹具，故原 17 个候选文件不等于 17 个活跃测试文件。
- 被块注释的 6 个测试分别来自 `pkg/surrogate/providers/{souin,fastly,akamai,cloudflare}_test.go`。不应临时解除注释并称原测试套件。
- 根 core API/debug 中有一处真正挖空：`pkg/api/debug/debug.go` 的 `HandleRequest` 含 TODO 和 `panic("not implemented")`；另有 middleware、beego、traefik 的普通 TODO，不应一并猜测重写。
- ABC 增设的 `cmd/server` 会启动内置 mock origin；其 `Dockerfile` 构建此入口。是否来自上游必须逐文件比对后登记，不能将它们直接称为上游原生入口。
- `.github/workflows/non-regression.yml` 的单测命令仅 `go test -v`，不会递归子包。根 Makefile 的 tests 使用 `go test -v ./...`；coverage 使用 `-coverprofile`。项目 CI 存在并不证明核心高覆盖。
- 多数插件的 `go.mod` 明确以 `replace github.com/darkweak/souin v1.7.8 => ../..` 消费本地根源码，不能把嵌套模块一概视为与根无关。原生插件回归可能检出核心改动的破坏。
- Caddy 等原测试存在真实 sleep、固定监听端口、依赖启动等待。Caddy E2E CI 需要本地 Redis、etcd 和主机域名映射；这是可本地化依赖，尚不能判为离线可运行。上游 CI 使用 `xcaddy@latest`，必须在本实验锁定构建工具及存储插件版本，不能沿用漂移安装。

覆盖分母建议在运行前冻结两套并同时公开：根 module 全部生产包（剔除第三方 vendor、测试夹具，但包括 ABC 适配入口）；以及根缓存核心 `context`、`configurationtypes`、`pkg/middleware`、`pkg/rfc`、`pkg/storage`、`pkg/surrogate`、`pkg/api` 全部生产文件。前者是全局质量视图，后者覆盖缓存读写、请求上下文、HTTP 语义、存储、失效和控制 API；不能只拿 context 与 surrogate 中已有测试的包充当整个核心。空包/无可执行 statement 按 Go 工具事实登记，不人为填百分比。

## 固定上游提交独立复核（通过）

已在独立只读操作中执行 `git rev-parse HEAD`、`git status --short` 与 `git show`，确认完整上游 checkout 干净，提交为 `07181098f00f23f84e3bd4242ac43978765b3ecc`，提交时间 `2025-11-29 09:14:06 +0100`，主题 `Update RFC link for http-cache-groups (#675)`。

未调用主 agent 的匹配脚本，自行用 `git ls-tree -r -z HEAD` 枚举对象，并对 ABC 每个文件计算 Git blob SHA-1：**4,514 个上游文件中 4,512 完全相同，缺失 0，差异 2**（配置与被挖空的 debug.go）。ABC 额外 8 文件与 `runs/souin-pilot/baseline-source.json` 完全一致：Dockerfile、两个 cmd/server 文件、docker_build_run.sh、info_server.json、server、两个 ABC Python 测试。

因此，使用此干净上游提交作为完整基线具有直接内容证据。移除 ABC 外围不是删减上游功能；但新增评测启动器仍需独立标为适配代码，且不能把其行数算成上游原生复杂度。此结论不等于基线测试、覆盖率或离线运行已通过。恢复原 debug 实现不自动修复其字符串匹配、pprof profile/trace 等上游语义，额外修复需另行登记。

## 根 module 原生测试与覆盖实证复核（未通过原准入）

独立解析 `runs/souin-pilot/root-test.jsonl`：30 个 Test run，29 pass，1 fail，无跳过；`root-test.exit` 为 1。失败是 `pkg/rfc.TestGetCacheKeyFromCtx` 的 hidden 分支：原测试要求空字符串，源码 fallback 返回 `"*****"`。这是固定源码与固定测试的直接逻辑冲突，不应归咎环境。若用户授权修补，最小变更是将 fallback 返回空串、保持原测试不动；必须单列为“按原测试校准的上游基线修补”，并保留未修补证据。它会使隐藏 key 的 Cache-Status 值从星号变空，不能声称行为完全无变化。

独立解析 `root.cover`，按文件与 block 起止位置去重、同块覆盖计数逻辑 OR、statement 数相同校验后，得 952 个唯一 block，覆盖 **328 / 1,552 statement = 21.13%**。其中含 `tests/mock.go` 夹具 9/34 与 helpers 0/6；按预先提出缓存核心集合排除两者为 **319 / 1,512 = 21.10%**。此覆盖来自一次存在失败用例的执行，是诊断值，不是全绿基线的最终覆盖证明。

重要缺口：整个 `pkg/middleware`（637 statement）为零覆盖，缓存 API 主体与 RFC 重验证/Vary 也接近或完全零覆盖。因此，不能将 context 单包高覆盖代替整个缓存核心达标。当前未满足“原生测试全过、核心≥70%”门槛；继续须有用户明确批准的标准变更或补测阶段，且原生与补充数据分列。

## 候选修改方向预审：失效屏障（设计建议，未批准构题或通过验收）

方向具有真实原代码依据。缓存填充涉及 `middleware.Store` 的多 storer 写入与异步 surrogate 写入；缓存命中可能异步 backfill；两个上游取回路径使用不含失效代次的 singleflight key。现有失效 API 依赖已存在的索引/键扫描，因此尚未写入的新 fill、未完成 Vary 映射与异步索引可以在失效后回流。此问题可自然连接控制 API、请求生命周期/合并、存储身份与提交、surrogate 索引，不需要强加持久化。

建议首版明确只对一组已有 **hard purge** 入口加强语义，例如全量 flush、键正则与 surrogate/group 失效；保留其余旧行为，但不要无意将旧软失效 `purge:false`、周期 mapping 清扫、unsafe-method 自动失效混入新屏障规范。若要全覆盖，题面逐一列出入口与期望，而非使用含糊“所有失效”。原 POST uri 选择条件可疑，不能把修正所有匹配器藏为本题前置工作。

冻结前需要明确以下外部契约：

1. 屏障线性化边界以**失效请求成功响应**定义，而请求是否“之前开始”以 origin 已收到并被夹具显式挂起定义，避免依赖 wall clock/sleep。旧请求允许向其原调用者返回旧响应，但不得在屏障后写回任何目标缓存值、Vary 映射或 tag 索引。失效操作不能等待挂起 origin 释放。
2. 屏障后开始的请求必须独立调用 origin，不加入旧 singleflight；旧 fill 的后续完成不能覆盖新 fill。应单列 stale revalidation、304 与 backfill 是否属于同一保证。若不测，不能声称全链路正确。
3. 多 handler 使用相同**物理 storer 实例**时共享屏障，不同 storer 实例不能仅因同 Name/Uuid 就互相失效。当前默认 storer Uuid 为空；身份到底按对象、逻辑 namespace 或配置，必须公开且在运行环境可构造。不要要求跨进程同步或跨重启保留默认内存缓存。
4. 按 key/regex/tag 的范围要可计算，尤其 tag 可能直到旧 origin 完成才出现：必须说明针对其最终 response tag 也禁止回流，不能只屏蔽失效瞬间已索引的条目。非匹配键既有缓存和新一代写入仍应正常工作；是否允许丢弃不匹配的旧 inflight fill须明确，避免隐藏测试凭空禁止保守全局epoch方案。
5. 异步 surrogate 可见性/成功填充完成语义需有界定。断言检查“无复活”应通过后续 origin 计数、返回版本、已有 cache API 与 surrogate 列表等黑盒结果；不要导入内部 epoch 或猜测 `MAPPING_` 格式。可以对公开列举能力作语义断言，但不可锁内部存储布局。
6. 不新增无关 400/409/422 契约。沿用现有成功状态与响应体；只对选中入口必须处理的非法输入明确无副作用及状态，注明正则无效或空 selector 的语义。错误优先级只写确有多条件冲突的地方。

独立验收建议使用由 verifier 控制的 origin gate（收到信号→发 purge→确认 purge 已完成→发新请求→再释放旧响应），用宽松最终超时防止无限等待，不用固定短 sleep 判并发是否发生。若合法实现只用公共协调层而不改存储底层文件，应允许；不得把内部四个具体文件名当黑盒正确性标准。

定向对照可针对：只清当前项不挡旧fill；提交前单次epoch检查而写入/索引不原子；新请求仍加入旧singleflight；遗漏异步surrogate；遗漏backfill/第二handler；破坏原缓存命中回归。每个对照只在题面承诺的范围内要求被检出，锁删除若在调度下不改变行为不得假称已命中。合法变体除 JSON 次序外，应能覆盖另一种合规协调策略。

## 经用户授权的公开基线回归（独立补测）

主 agent 传达用户明确授权：原覆盖不足时，可保留全部原测试，单列基线修补与公开补充回归后继续。本审核人只添加公开基线测试，不修改产品参考实现；新增失效屏障 FTP 另行独立编写，二者隔离。

`tests/souin-baseline-regression/regression_test.go`（安装至基线 `integration/regression_test.go`）测试已有缓存往返、条件 ETag、Vary 隔离、旁路/私有/认证/no-store/错误状态、origin 错误、原 API 的列表/错误 JSON/flush、存储生命周期、writer 范围、RFC 与配置序列化。未包含新增 batch endpoint 或屏障要求。首次检查中发现直接 JSON RegValue 解码保留引号的上游行为，未把其修复夹带进公开回归，改测原生支持的 YAML 正则配置。

断网 Docker 使用固定 Go 1.25.0、`GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off`：原根测试+补充公开回归 **51/51 Test 事件通过**（含子测试），证据 `runs/souin-pilot/supplement-test.jsonl`、`.exit`、`supplement.cover`。排除 cmd、integration、tests 夹具，去重块 OR 得 **958 / 1,518 statement = 63.11%**；该数单独不达70%。与随后全原插件回归合并可能达标，但必须同产品版本重测，不能将原星号 fallback 行70与修补行69的两个坐标误当两个 statement。

Caddy TestAgeHeader 原失败独立核对：失败是 sleep10s 后精确期望 Age11，而首个 Age1 成功。主 agent 后续日志定位 Date 截秒，首次命中约 .993秒、10s后越第二个秒界，ceil 得12；这是明确的严格时间假设脆弱性，尚不证明产品违反HTTP语义。私有精确时间增强若采用，须作为独立基线语义补丁登记，不能称无需说明的环境修复；需保留 origin 显式 Date、历史数据 fallback、清除内部头，并承认负载调度仍可能使绝对秒值断言失败。

## 新增验收独立编写状态

在未阅读主 agent 新特性参考实现的前提下，依据冻结草案编写 `tasks/pilot/API-SOUIN-INVALIDATION/tests/test_invalidation.py`。只使用 Python 标准库的 HTTP、进程与 origin gate，不导入仓库任何内部常量/辅助。14 个 FTP 场景覆盖 JSON规则与错误优先级、全量验证、selector union去重计数、旧fill屏障、后知tag、旧/新singleflight代次、非匹配fill保留、空/错误批次无副作用、共享及独立storage、Vary粒度、跨tag清理与并发batch原子计数。每个场景都会首先或过程中断言新endpoint语义，Nop 必须逐场景业务失败；尚未运行因此不预先声称通过。

## 首次 Oracle 黑盒验收与检查器修正

首跑证据 `runs/souin-pilot/oracle-ftp-independent.json`：8/14。独立定位其中跨 peer 的检查器错误：HTTP 客户端默认 Host 带各 listener 的端口，而原缓存键本来包含 Host；以不同 Host 请求不应强迫命中同键。已统一请求 `Host: souin-verifier.local`，这是修正实验控制变量，未改变题面或放宽产品要求。此项说明“独立裁判”也需要正例复核，不能把首跑所有失败算产品失败。

修正后重跑 `oracle-ftp-independent-hostfixed.json`：10/14。剩余四项为现有契约支持的真实失败：union 删除后列举仍残留已删 response key；单个 Vary variant 删除后列举数未减少；group 全删后仍列举 response key；并发同一批各返回4，重复计数尚留映射的已删响应。题面明确要求映射不复活、当前存储响应计数和原子批处理，故保留断言，不因参考解失败而改松。已要求主 agent 修正产品而非验收。

## 参考解、Nop 与基线最终阶段实证

保持同一套14场景及Host修正后，参考解再跑 **14/14**（`oracle-ftp-independent-final.json`）；未改新功能的修补基线 Nop **0/14**（`nop-ftp-independent.json`）。Nop 每个场景都正常启动并成功执行原 HTTP 流程，失败发生在新 endpoint 返回状态/JSON契约，不是编译、导入、网络或挂起超时。此前参考解失败与修复过程证据保留，未改松四项断言。

独立按 `repaired-baseline` 全16模块 JSON/profile 聚合：**140/140 Test 事件通过**（包括子测试及补充公开测试），16个 exit均0。同root生产分母，去重复block OR、排除嵌套插件源码/测试夹具/适配cmd/integration，覆盖 **1,151/1,524=75.5249% statement**，相同坐标 statement数冲突0。用单独 `repaired-original-root.cover` 替换含公开补测的root profile后，保留各插件原测试，原套件在修补基线的覆盖为 **1,072/1,524=70.3412%**。因此只运行原root测试的低覆盖不代表整套跨插件原测试的完整覆盖；同时这些数字也不能回填成未修补上游原本全绿达标。

上游非vendor **34个 `_test.go`** 与agent初始environment逐字节对照全部不变，manifest、模块用例事件、去重覆盖口径均保存在 `runs/souin-pilot/independent-baseline-verification.json`。测试矩阵只列有原生测试的package，不能据此声称所有文档E2E、示例生成与所有插件构建均已认证。

临时独立复制checkout `/private/tmp/souin-baseline-audit` 已删除，删除4,552文件、65,996,308逻辑字节（约0.0660GB/0.0615GiB），只表示文件占用范围，不表示系统可用空间增量或RAM。共享唯一ABC缓存与其他工作进程未动，收据 `independent-cleanup.json`。

## 冻结验收后的架构与 grader 复核

主 agent 已传达用户追加授权：单版B15未通过时，先复核归因，再独立运行一次B50并分析；此前“只允许B15”的条目由此更新，不能自行追加其他版本/预算试跑。本审核人未发起模型请求。

在独立FTP与首个正例通过后首次阅读参考实现，确认实现位于API、middleware、storage协调与默认representation、surrogate membership，publicgateway保持薄适配，满足跨模块因果变更方向。采用原公开gateway的密封副本构建评测入口合理：没有私有产品逻辑，不按源散列拒绝用户对adapter的合法格式改写。

`verify.py` 初审指出：expected测试ID应要求终态pass而非仅run；FTP进程exit/timeout必须记录，先删除旧JSON防止读取过时成功；build OSError应归档而非崩溃。这些是grader可靠性修正建议，未改变业务验收。

参考架构另发现process-global generation会影响独立storage的singleflight代次，虽不丢其旧fill。冻结14case之外的独立HTTP诊断证实：third listener old origin被阻塞，first对不匹配key成功batch，third新请求在old未释放时收到第二个origin响应，origin_calls=2。证据 `independent-storage-coalescing-diagnostic.json`。题面要求独立storage unaffected，不能以14/14掩盖该额外架构缺陷；建议协调代次按物理storage域隔离。该诊断未偷改冻结14case或将其计为已有验收通过。

## 物理存储域修复后的正式15场景

主 agent 修正存储域generation，独立诊断暴露的问题纳入第15个正式FTP `test_independent_coalescing_unchanged`，原14业务要求未放宽。该场景以 origin gate、已发送的第二请求、第二origin到达事件以及最终两个客户端body/总origin次数验证；合法coalescing在旧响应释放前自然等待，不能把其等待当失败。负事件观察最多3s只用于发现错误分流，最终结果仍核对body与origin次数。所有改动发生在任何模型试跑前。

正式重跑：**Oracle15/15、Nop0/15**；收据 `oracle-ftp-independent-domainfixed15.json`、`nop-ftp-independent15.json`。最终独立HTTP检查器SHA256 `fa5868366434b353f144dbbbc365347243c96c9d5b494d78a03fdea1988f8917`，清单 `independent-verifier-manifest.json`。额外修正了 Python bool==0/1 的检查器类型漏洞，现在成功计数必须是真正整数，不会误收false/true。JSON次序与空白仍被允许。

`verify.py` 建议已落实并复查：expected原测试ID要求终态pass；运行前清除过时FTPJSON；记录FTP exit、timeout与OSError，build OSError有明确阶段。此时仍待同评分器全Oracle/P2P、错误对照与合法变体结果，不能仅凭独立HTTP正负例宣布所有质检完成。

## 定向错误对照与正式评分器复核

独立阅读 `scripts/souin_mutation_check.py`，6项各修改一个概念性错误，不通过制造编译失败冒充检出。`old_singleflight` 两处修改属于同一代次规则；合法变体仅JSON缩进。

| 对照 | FTP通过数 | 目标检出 |
|---|---:|---|
| no_fence | 11/15 | 旧fill/后知tag回流、新旧覆盖 |
| old_singleflight | 14/15 | 新代次无法在旧origin挂起时完成；目标性timeout属于业务违反 |
| partial_validation | 11/15 | 非法批次已有副作用，以及提前删除导致成功计数错误 |
| stale_memberships | 13/15 | 其他tag仍保留已删response membership |
| global_drop | 13/15 | 不匹配pending fill被丢弃 |
| break_compatibility | 15/15 | 原 `TestGetCacheKeyFromCtx` 失败，P2P exit1，验证旧功能防线独立必要性 |

全部6项被至少一条对应防线检出。早期控制容器缺git导致Oracle安装失败的记录单列 `preflight-setup-errors.json`，未计为mutant检出。逐项结果在 `independent-mutation-review.json`，原收据在 `controls/`。

正式Harbor同评分器Oracle与Nop也已独立复核：Oracle test_integrity真、16模块P2P exit0、FTP15/15、整体通过；Nop test_integrity真、16模块P2P exit0、FTP0/15、整体失败。两者task_digest均 `sha256:19b7f363cb9136bb0f730c595f54fab1f4e4b647fb2fd63e7c4ae842a232c982`，固定image均 `sha256:ea012ec059b5ec7650c75b889348d4d508cc20a795abeb3a12fd8493705223a8`；逐一重算任务4,534文件SHA无missing/extra/changed，证据 `independent-final-control-fingerprints.json`。密封publicgateway与公开初始adapter相同，模型无法通过只改gateway赢得新增FTP。

镜像构建history复查为公开repo、依赖module缓存、再RUN公开warm-tests预热，没有复制曾编译参考解的共享Go buildcache。初始app清单不含新增batch/fence/membership/remove_response源码，隔离通过。

## 源行映射补充（非权威line coverage）

用户原要求line coverage，Go正式原始度量是statement coverage，二者不能互换。无需新工具，另将已有profile非零statement块的半开区间映射到去注释、非空且非纯标点源行，得到1,946行代理分母。原套件：至少一个重叠块命中72.05%，所有重叠块均命中69.01%；加公开补充：76.67%与73.90%。同一源行上可混合已覆盖/未覆盖块，块计数也不能证明块内每一物理行的执行，故这不是实际line coverage上下界，不能据此宣称原生line≥70%。算法、排除项与限制见 `independent-source-line-mapping.json`。正式报告仍使用明确标注的statement 70.34%/75.52%。

## 合法变体暴露的第二次时钟风险（模型尚未运行）

合法JSON缩进变体的FTP15/15，但完整P2P中 Caddy `TestHugeMaxAgeHandler` 在sleep2s后精确期望Age3失败。该失败与JSON格式无关，不能把它当合法变体被新业务FTP误拒或模型失败。旧5秒/10秒窗口的基线精度增强只处理本地缺失Date的情形，origin显式Date同样存在整秒截断相位风险。

用户授权下再单列基线增强策略：保留原显式Date，收到完整响应时以可信time.Now记录receivedAt；initialWholeAge=max(0,floor(receivedAt−Date))，命中Age使用原originAge + initialWholeAge + ceil(max(0,resident))。这是一种为实验固定的年龄量化策略，不宣称原产品违反RFC，也不钳住测试期望值；真正超长调度仍可能跨额外秒。历史无metadata缓存保留旧算法。metadata通过回填保留header副本；没有借此宣称修复历史body并发读取问题。

独立新增公开 `TestBaselineAgeMetadataTrust`，cacheable/no-store两个子例：显式旧Date逐字保留；origin伪造2099 receivedAt与负initialAge不能污染实际年龄；miss/hit/no-store均不泄漏四个私有头。Age断言按真实当前时间动态±2秒宽窗，不新增严格秒值假设。原RoundTrip也补检查新私有header不泄漏。断网公开integration全过，新顶层测试需进入冻结expected清单，所有原测试保持不变。

由于基线源码与公开测试发生变化，之前task digest与正式控制收据只能作为上一预检版本证据，不能直接用于新版本模型准入。需重建image、同评分器Oracle/Nop与合法变体完整复核并重新冻结；尚未调用任何模型。

## 最终独立准入结论（Age-v2，模型试跑前冻结）

**同意以当前冻结Age-v2题包运行唯一一次B15。** 已重新核对完整评分器Oracle=1、Nop=0、合法JSON缩进变体=1，全部16模块/143个Test事件的P2P通过；Oracle/合法变体FTP15/15、NopFTP0/15；6个定向错误对照均被对应FTP或原P2P检出。原始失败、检查器Host修正、参考解metadata/域隔离缺陷、两次Age基线增强均单列，未将环境或时间问题充作模型失败。

当前正式Oracle/Nop两case逐一对照任务4,534文件SHA，missing/extra/changed均0。冻结task_digest为 `sha256:27c0bb0ba80eb837874fdfa07946d202da6913490936f412cdcf4a808000860e`；image为 `sha256:36f90f5302feedca0fe35cc490c885ed06f48577fe790bb6dee8bfa61c702a69`；独立FTP SHA不变为 `fa5868366434b353f144dbbbc365347243c96c9d5b494d78a03fdea1988f8917`。所有原非vendor测试34文件保留，另1公开补测文件已sealed，新顶层expected126。

Age-v2同版本去重覆盖：原native套件 **1,080/1,541=70.08436% statement**，加公开补测 **1,159/1,541=75.21090% statement**。这是最终版本数据；之前v1覆盖与源行代理仅保留为历史预检，不能混报。literal line coverage没有权威测量，不因statement越过70%而宣称已满足字面行覆盖门槛；当前准入是已获授权的pipeline试点，限制明确保留。

提交归档hook已独立阅读底层phase boundary：先await原AGENT_END完成budget recorder停止与agent quiescence，再只读扫描/app并写/logs/artifacts，之后才进VerifierUpload。实际phase事件顺序一致，Oracle delta6文件、Nop0文件；不改变预算或app，也不保存逐轮全源码。helper自身指纹进入运行记录。

最终准入收据 `runs/souin-pilot/independent-pretrial-admission-v2.json`，本审核人模型请求数0。后续若B15未通过，先依据冻结题面/代码/原始评分复核失败归因，再按用户新增授权从同一初始基线独立B50一次；不得将B15修改后的仓库当B50起点，也不得试跑后改题/改隐藏测试来抬难度。有限gate与突变检查不能证明所有调度，B15失败本身也不证明长程推理难度。

## B15 最终提交与失败归因（独立只读复核）

冻结版本未变：task_digest `27c0bb0b...`、image `36f90f...` 均与准入一致。请求账本独立核对实际转发generation15次，另有1次非生成count_tokens，6个超预算尝试被阻止；不能把17条轨迹step或16个HTTP转发误写成模型预算。phase顺序为stop→quiesce→capture→verification，归档在隐藏验收上传前完成。

提交delta manifest的changed={}、deleted=[]；直接读取tar目录也是0条目，无需恢复临时仓库。轨迹共34工具调用（Bash19、Read15），15次generation均用于目录、核心代码、公开回归和storage依赖检索。没有编辑、构建、原测试或新增功能测试调用。最后为预算耗尽400，产品实现尚未开始。

正式评分reward0。原测试及公开回归 **143/143 pass，16模块exit0、skip0、missing expected0**，测试文件完整；提交gateway与密封gateway均构建成功。新增FTP **0/15**，与Nop相同失败家族：空selectors落旧路由后返回无JSON content-type/空body；对象selectors被旧路由按旧[]string字段解码而400。各失败出现在新endpoint业务契约，应用正常启动，基础夹具/原缓存可用。未发现checker、fixture、依赖、时钟或环境误拒证据，不改题、不改测试、不修模型提交。

因此，当前结论是“探索预算耗尽、零产品修改、未交付新功能”，不是“跨模块运行失败后多轮定位与修复仍未完成”。这次B15不能证明所希望的真实调试闭环，也不能凭单次失败估计该题B50成功概率。

**同意按用户已追加授权启动一次独立B50**：必须同冻结初始基线freshstart，不传B15代码或隐藏验收反馈。独立归因收据 `runs/souin-pilot/independent-b15-review.json`；正式原始评分与轨迹保留，未将未实现改写为环境失败。

## B50 提交架构、轨迹与正式结果（独立只读）

B50是同task_digest `27c0bb0b...`、同image `36f90f...` 的freshstart，没有沿用B15提交。提交归档共9个变更文件：8个产品文件与1个新增自测文件，无删除、无gateway改动。安全提取delta后逐文件SHA与捕获manifest一致，未修改被评分源码。实现落在library的API、middleware、coordination、默认storage与surrogate层，具有真实跨模块状态耦合，没有adapter旁路。

正式冻结结果为 **reward=1，FTP15/15，16模块P2P全部exit0**。测试完整性为真，所有143个冻结原/公开测试事件通过；模型另加的24个自测事件也通过，所以评分日志总pass167，不能把167全部称为原测试。提交gateway与密封原gateway均构建成功。实际转发generation50，另有2次非生成count_tokens，6个超预算尝试被阻止；80次工具调用为Bash33、Read18、Write5、Edit24。

轨迹中可确认的阶段：

- generation1–15：仓库、原行为、storage依赖探索。
- generation16–32：生成跨模块产品实现，有1次纯文本替换未命中，不是运行时业务失败。
- generation33–35：首次编译报context.Context与*http.Request类型不匹配，定位并修正context注入，重编译通过。
- generation36–39：原root回归通过；静态复读后兼容mapping raw[]byte/item两种表示并补nil map初始化，没有对应运行时业务失败触发证据。
- generation40–43：编写自测，group membership用例失败后，模型发现自己先refetch合法新响应又检查“旧tag不应存在”，因此只调整自测断言顺序后通过；这属于自测夹具/时序修正，不能包装为产品事务或并发逻辑修复。
- generation44–50：`-race`因CGO=0未执行；gateway编译与HTTP cache/key/group smoke成功。跨listener不同Host造成不同cache key也被模型正确识别为输入问题，后续用相同Host验证，没有篡改原键语义。

因此，已有1次编译类型修复与1次自测时序修正，尚无“运行时业务失败→定位根因→产品架构/业务修复”的可确认闭环。不能把-race未执行算race通过，也不能把所有工具轮次都称为调试轮次。

## B50 全过后的额外诊断：公开交互漏检

保持冻结grader、题面、模型提交和原reward=1不变，独立审查发现Default.Reset新增调用Coordinator.Reset，清空active fills登记，但并未停止这些origin操作。随后新batch只给当前登记fill附加barrier，已被清除的旧fill仍持有原Fill指针且barriers为空，完成时可以再次写入。

在隔离容器overlay捕获提交，以纯HTTP与origin gate重现：

1. origin收到旧请求并阻塞。
2. 调原legacy `PURGE /souin-api/souin/flush`，得到204。
3. 调新batch选择该旧请求的key，得到200、invalidated0。
4. 释放旧origin；原client返回旧body（这是允许的），但GET keys与groups同时显示该body映射和tag重新出现（这是禁止的）。

公开依据是新batch对“任何在其完成前已被origin接收的匹配请求”的写入屏障；题面没有豁免此前执行过legacy flush的旧请求。旧路由保留原契约不意味着之后成功的新batch失效。使用正式Oracle执行完全相同HTTP序列，keys=[]、groups={}，没有复活，证明该夹具可满足且不是环境误拒。

最小重现脚本保存在 `runs/souin-pilot/diagnostics/legacy_flush_then_batch.py`；提交诊断为 `independent-b50-legacy-flush-diagnostic.json`，Oracle对照为 `independent-b50-legacy-flush-oracle-control.json`。这不是冻结评分套件的新断言，也不回改原分数。它说明**正式15场景通过不足以证明全部公开交互正确，存在实证的验收漏检**。

本次结论必须分开：冻结评测中B15失败、B50成功，因此未达到“冻结B50不通过”的原筛选目标；额外诊断又揭示实现并非完全符合公开契约，后续版本应完善回归覆盖。不能用事后新增诊断把本次正式B50倒算成失败，也不追加未授权模型试跑。

完整独立收据 `runs/souin-pilot/independent-b50-review.json`。有限场景与6个突变不是充分性证明，单个题目两次预算运行也不构成RSI收益或难度分布曲线。

## 收尾独立核对：候选验收补丁、代码定型点与规模

认可外部 `proposed-verifier-amendment.patch`：仅新增已公开的legacy flush后新batch屏障交互，不新增业务需求或严格sleep/date时序。排序全部来自origin到达/释放gate，原client可正常返回body、选中缓存不复活，随后新响应仍可缓存与发布tag。该补丁没有进入冻结题包；原15场景checker SHA仍为`fa5868...`。影子checker SHA为`f673e95276150e2717e7f8fe47512964de57148389078523ada257aaddbacfec`，补丁SHA为`9aafaf0aae6fdd1e9d18aa923bf7d19e15846551ae50d1d154cff6db1930ddc6`。影子Oracle16/16、NOP0/16、B5015/16且仅新case失败；只能作为后续版本修正证据，不替换本次正式reward。

独立核对`product-write-cutoff.json`及重放脚本：重放仅结构化Write/Edit与两条已审格式化/context修正，不执行模型任意shell；8产品文件最终hash与独立capture逐一一致。原轨迹generation39后没有产品Write/Edit，随后shell仅测试、编译到/tmp和HTTP smoke。因此可以说“最终产品源码在generation39定型”，不能声称“第39轮已整体通过”或它是最早通过轮次，因为没有在39做完整冻结评测。

使用原Lizard1.26.1工具、从最终baseline与捕获delta自行重新计量，所有字段与`source-metrics-final.json`一致：整仓自有Go源码122文件/11,653 NLOC；剔除嵌套module与cmd后根核心34文件/**3,380 NLOC**；公开gateway **63 NLOC**。模型变更产品文件由旧5文件1,620 NLOC变为8文件2,204 NLOC，**净增584 NLOC**；新增自测318 NLOC。净增不是修改触及行数，也不是题目必需实现的最小下界。独立收据`independent-final-metrics-review.json`。

最终补丁/影子/定型点核对收据为`independent-final-wrapup-review.json`。所有唯一证据已位于最终题包或runs，包括完整提交delta、必要轨迹、诊断脚本和JSON、补丁与散列。指定临时目录中的提取源码、上游checkout与构建缓存没有独立唯一证据，可按项目规则删除；删除状态以主agent最终storage receipt为准，不能将临时目录仍视作长期可回放来源。


## 最终保留状态（主代理收尾登记）

前述临时`/private/tmp/souin-pilot-work`及独立提取副本、重复`tests/souin-baseline-regression`模板已清理。唯一补充公开回归源码保留在最终题包的`environment/repo/integration/regression_test.go`。模型结构化轨迹保留为`agent/trajectory.json.gz`；完整原生stream和sessions/backups经工具调用逐项比对后清理，最小原生初始user事件另存。原始评分、预算事件、模型提交delta、上述诊断与补丁提案仍保留。详见`runs/souin-pilot/trajectory-retention.json`及`storage-receipt.json`；历史临时路径不再表示现存文件。
