# Coravel 独立审核

> 历史归档，2026-11-26：此路线已停止作为主线；旧配置和脚本不应直接执行。完整轨迹、重复日志与临时题包已清理，部分元数据无损压缩。文中先前的保留/可回放描述为历史状态，当前可用性以归档根目录 README 和 retention-summary.json 为准。

日期：2026-11-25。审核人：独立 sub-agent `independent_review`。本轮先读执行计划、功能保留规范和审核清单，再阅读 ABC 提取源码；**尚未阅读 Oracle，也未运行模型**。当前是冻结前静态审核，不是试跑准入批准。

## 来源、范围与原测试矩阵

审核对象为共享 ABC 压缩包按需提取的 `task_jamesmh_coravel__demo_cache/jamesmh_coravel`。提取工作副本 `/private/tmp/coravel-pilot-work/abc/jamesmh_coravel` 是临时路径，不能作为永久证据链接。原 ABC 任务遮蔽 Demo 缓存控制器；恢复上游版本和逐文件差异仍由主流程完成。此时未独立证明 base commit、运行通过数或覆盖率。

原 CI `.github/workflows/dotnet.yml`（实际名称以来源 manifest 为准）的测试矩阵为：

| 项目 | 框架 | 静态 C# 文件 / 测试属性提示 | 验证范围 |
|---|---|---:|---|
| `Src/UnitTests/CoravelUnitTests/CoravelUnitTests.csproj` | net8.0 | 61 / 104 | 缓存、调度、事件、队列等核心单测 |
| `Src/UnitTests/MailerUnitTests/MailerUnitTests.csproj` | net8.0 | 11 / 61 | Mailer 与相关渲染单测 |
| `Src/IntegrationTests/Tests/Tests.csproj` | net8.0 | 11 / 17 | TestMvcApp 集成与缓存、调度、邮件 smoke |

104+61+17=182 是对 `[Fact]` 等属性的静态计数，不是实际运行用例数，也未扣除跳过、理论展开或发现差异。应保留三个项目的所有源码、测试及资源；`Src/All.sln` 还包括 CLI、数据库缓存驱动、Mailer、TestMvcApp 等构建项目，不能只测试队列就声称全仓基线完整。数据库驱动未发现独立测试项目，须明确其“构建”与“业务集成认证”边界。

快照内 `Src/UnitTests/CoravelUnitTests/coverage.json` 含旧 Windows 路径，且方法签名与当前源码不同。它不是本轮覆盖率证据，不得复用。新覆盖率分母建议先固定为队列产品源文件、任务包装、队列注册以及实际调用的事件分发，而不是运行后只挑已覆盖文件。另报完整 Coravel 库覆盖率，避免用局部高覆盖替代整库。

## 既有机制与耦合证据

| 能力 | 现有源码 / 实际依赖 |
|---|---|
| 多入口入队 | `IQueue` 暴露 Action、async、invocable、payload、cancellable invocable、broadcast；`Queue` 统一保存 `ActionOrAsyncFunc` |
| 执行 | `ConsumeQueueAsync` 先取出全部当前任务，再通过 `Task.WhenAll` 并行执行；不存在每批串行消费者或持久队列 |
| 取消 | 仅 cancellable invocable 返回 `CancellationTokenSource`；`Queue` 将 token 注入 `ICancellableTask.Token`，调用方取消后仍会调用 invocable，由业务自行观察 token |
| 事件 | `Queue` 发 consumption started/ended、task started/completed/failed；`Dispatcher` 通过 DI scope 逐个等待 listener，事件 listener 可以阻塞生产调用链 |
| 指标 | 等待数来自实际 `_tasks` 容器，运行数由 `InvokeTask` 增减；`QueueMetrics` 是取样对象，不是动态视图 |
| 停机 | `QueuingHost.StopAsync` 停止定时信号，调用 `ConsumeQueueOnShutdown`；后者取消登记 token 再 drain；host 继续等待 `IsRunning` 清零 |
| 生命周期 | invocable 用异步 DI scope；consume 完毕才清理并 Dispose 本次 token；不能在取消确认时任意 Dispose 仍运行任务持有的 token |

相关源码静态物理行数：`Queuing` 12 文件 / 532 行，`Tasks` 1 文件 / 39 行，`Events` 6 文件 / 164 行；包括空白与注释，**不是 NLOC**。整仓约 5,314 NLOC 包含大量与本变更无关的调度、缓存、Mailer、CLI 和样例，不能当本题相关核心体量。

机制是真实的，但状态责任高度集中在 `Queue.cs`。候选需求可能通过 Queue 中的批次登记/线性化、`IQueue` 新入口和一个事件类型完成，现有 `QueuingHost`、任务包装与 `Dispatcher` 未必必须改动。因此暂不能确认“至少 4 个产品文件的因果联动”门槛；新增 DTO、接口签名和 event 的文件数不能替代四个独立状态模块的证据。不应为了门槛强制拆文件，或额外堆持久化/重试/热重载需求。应先尝试紧凑合法架构，再决定该候选是否适合目标；这不是建议删去已选功能。

## 候选状态转换表（须由正式契约确定）

以下是独立审核用的语义骨架，尚不是已批准公共 API。批次身份应由不可混淆的句柄/代次界定；如果允许名称复用，旧句柄、旧运行任务和新代必须隔离。

| 先前状态 | 操作 / 观察 | 合法后续状态与边界 |
|---|---|---|
| 批次开放、任务待开始 | 入队完成 | 有唯一任务身份、归属批次；计入等待数 |
| 批次开放、任务待开始 | 执行取得开始资格 | 转为运行，等待数减少，运行数增加；开始事件与实际 body 的顺序须公开 |
| 批次开放、任务待开始 | 取消批次确认 | 任务不得取得新的开始资格；是否立即移除/何时发取消终态须明确 |
| 批次开放、任务运行且可取消 | 取消批次确认 | 协作 token 已取消；可仍运行直至任务响应；不得提前计为已结束 |
| 批次开放、任务运行且不可取消 | 取消批次确认 | 已开始工作继续；不撤销副作用；最终完成/失败的优先级须明确 |
| 运行且 token 已取消 | 正常返回 / 匹配 token 的取消异常 / 其他异常 | 各对应何种唯一终态须明确；不能由测试临时选择“取消优先” |
| 任务已终态 | 重复取消、晚到完成或失败处理 | 不重复终态，不重新入队，不使计数负值或污染新批次 |
| 批次已取消 | 新入队 / 重复取消 | 拒绝或立即取消的选项须固定；不能默默归入一个同名新批次 |
| 停机开始 | 批次取消 / 新旧入口入队 | 接受边界、返回值及 drain 责任须固定；无关 legacy 任务仍遵循原行为 |
| 停机 drain 中 | 运行任务退出 | 终态恰一次、运行数最终为零，等待数最终为零，host 可退出 |

需要明确“取消确认”是仅发出请求、已阻止未来开始，还是所有终态发布完毕。不能同时要求取消调用等待不可取消任务结束，又用未释放该任务的测试等待取消返回。并发入队与取消必须有可实现的线性化边界；允许重叠操作取任一合法次序，非重叠调用按观察顺序约束。

旧单任务取消只要求 token 到达 invocable，并不阻止 body 进入；现有 `CanCancelInvocable` 与 `CanCancelInvocablesForShutdown` 明确依靠 invocable **被调用**后观察取消。新增批次的“未开始不执行”不能偷偷改写 legacy 单任务取消，使这些测试失效。

`QueueTaskStarted` 发生在 body 前且 listener 被 await。应公开“开始”的边界与 started listener 内取消的语义。隐藏测试不能先在 started listener 挂起任务，再把该任务当作尚未开始并要求 body 一定不运行，除非正式契约明确如此。也不应强制不同任务的 started/terminal 事件总序。

## 独立验收设计

所有以下用例仅用公开接口、任务 body 记录、事件监听和 barrier；不读私有字段，不依赖锁种类。超时只报告死锁或目标操作不完成。正常控制顺序为进入确认 → 操作完成 → 释放屏障 → 等待所有消费结束 → 核对事件和计数。

公开 FTP 建议三个场景：

1. 已确认一个可取消任务进入后，另入同批待执行任务及无关 legacy 任务；取消批次；确认 token 到达，释放运行任务，再 drain。核对目标待执行 body 从未运行、无关 body 恰一次、各终态恰一次、最终计数归零。
2. 已运行可取消任务，另有待执行批次和 legacy cancellable invocable；启动正式 `IHostedService.StopAsync`，与批次取消交错。任务收到 token 后主动退出；核对旧 invocable 仍被调用并见取消、无关工作完成、host 能退出。
3. 旧批次仍有运行任务时取消并创建独立新批次；新任务先完成，再释放旧任务。核对旧完成不改变新批次的统计/事件，且旧取消不影响新任务。

隐藏 FTP 建议 12 个机制组合（实际必须由正式契约逐项授权）：

| ID | 操作组合 / 主要见证 |
|---|---|
| H01 | 全部待执行时取消；等待数、body 记录和取消终态一致 |
| H02 | 运行中协作任务；取消确认时 token 已可观察，不提前释放运行数 |
| H03 | 重复取消；返回语义稳定、事件不重复 |
| H04 | 已取消句柄重新入队；按规定拒绝或终止，无开始 |
| H05 | 两个同名/不同身份批次；按规定证明隔离 |
| H06 | 运行中不可取消任务；明确允许继续，完成后唯一终态 |
| H07 | 取消与非取消异常先后；按公开优先级判唯一终态 |
| H08 | 单任务 token 在批次取消前取消、批次再取消；不重复终态 |
| H09 | 旧单任务取消在批次取消后；不抛意外 Dispose 异常、不误伤无关任务 |
| H10 | 旧 shutdown 在批次取消之前、中间、之后各取受控顺序；不漏 drain、不双执行 |
| H11 | 两个 consume 调用并发；每任务最多一次，计数最终归零 |
| H12 | started/terminal listener 的契约允许重入操作；无死锁或终态重复 |

H12 只有题面承诺 listener 重入时才可作为隐藏要求；否则应作诊断并单列。新旧 API 均需要测试，不能只验证一个新增 async delegate 入口。payload、DI scope 释放、error handler 与 broadcast 保留由原 P2P 和定向补测共同承担；补测不得冒充原生测试。

## 质检与当前结论

- **来源与完整基线：待补。** 未运行原测试、未定位上游 commit、未完成遮蔽恢复审核。
- **真实旧机制存在：静态通过。** 取消、事件、指标、停机消费同一任务资源，有真实交错风险。
- **相关核心足够厚 / 四文件因果联动：未证明。** 必须先做紧凑架构检查，不能用整仓体量作结论。
- **规格、验收、Oracle、合法变体、错误对照：待补。** 尚未提交正式题面，未阅读 Oracle。
- **模型准入：未批准。** 当前所有静态发现都不能替代断网同镜像 Oracle/Nop/4–6 个成功构建错误对照/合法变体与预登记重复运行。

后续需要对“仅过滤等待任务、漏运行取消、重复终态、计数泄漏、全局误取消、破坏 legacy shutdown”分别构建成功后验证目标检出。合法变体至少应包括不同批次登记结构和不固定跨任务事件顺序的实现。Nop 的 missing API 应以可理解功能缺失记录；编译/依赖/夹具错误不能当作有效业务不变量检出。冻结后如发现漏检，保留正式 reward 并单列诊断，遵循 Souin 的评分边界。

## 独立压缩审核：冻结前方向判定

主流程已定位上游提交 `4072e041820f2d14529276340abb7150a83945da`，与 `d4fafffd9a1c4d82eee594eeeea7cb135f142f5b` 有相同 tree `46002d88e958320bd343bbe494a407152b74d692`。已阅读 [来源比对](../../runs/coravel-pilot/source-match.json) 和 [源码清单](../../runs/coravel-pilot/source-inventory.json)：586 个 ABC 文件中，576 个与上游相同，5 个 Demo 文件改变，5 个 ABC 部署/测试文件新增，上游没有缺失文件。源码计量由主流程报告：队列预定义分母 14 文件 / 493 NLOC，`Queue` 197、host 67、任务包装 35 NLOC；Coravel 主库 2,130 NLOC。这些数字补充而不替代前述独立物理行统计；本审核没有重新运行 Lizard。

压缩问题是：在保留全部 legacy 功能的前提下，是否必须让四个既有状态模块共同改变？以下给出一个无需这种改动的可行构想。它是针对当前候选方向的设计反例，**不是已编译合格解或正式 Oracle**；尚无冻结 API，不能声称它已满足不存在的正式题面。

1. 在现有 `Queue` 内保存批次记录和 task-Guid→元数据登记。批次身份用独立对象或 Guid；元数据只含所属批次、waiting/started/terminal 状态和原有可取消 token。批次记录可作为 Queue 的内部嵌套类型，不需要新的产品模块或公开 DTO。
2. 对入队、取得开始资格、取消标记和终态认领使用一把短时状态锁。锁只保护状态，不等待 task body 或事件 listener。取消先关闭目标批次的后续入队/开始资格，再向已登记的运行 token 发取消；调用 token callback 必须在锁外，防止 callback 重入死锁。并发取消/入队通过同一线性化点决定胜者。
3. 保留 `ActionOrAsyncFunc` 作为原有可调用对象，仍通过其 `Guid` 和 `Invoke()` 执行，不要求增加 batch 字段。元数据在 Queue 内可查；`Dispatcher` 仍只广播事件，不承担新状态；`QueueMetrics` 仍只是两个计数值的载体。
4. 已取出但尚未取得开始资格的任务也在登记内，因此不是只扫 `_tasks`。`InvokeTask` 认领 started 或 cancelled 之一；被取消的待执行任务跳过 body。队列内的已取消记录可以做 tombstone，也可以在取消时重建待执行集合；前者需要从逻辑 waiting 计数排除 tombstone。它们都是公开允许的数据结构选择。
5. 运行任务仍由原执行包装在 `finally` 释放运行计数并认领唯一终态。取消仅改变协作 token 与待执行资格，不伪造任务已经退出；正常返回、匹配 token 的取消异常和其他异常按最终正式契约分类。重复取消与迟到退出都通过同一终态认领规则幂等处理。
6. 新批次 cancellable invocable 继续进入 Queue 统一的 `_tokens` 登记，且登记必须在任务发布前完成，避免旧 enqueue-then-register 窗口被放大。保留 legacy 入口的既有调用约定；legacy token 在执行前取消仍调用 invocable。新增批次的待执行抑制只作用于已显式归批的任务。
7. `IQueue` 只需增加明确的新入口；如契约需要独立取消终态，新 event 文件可承载 Guid/批次身份。它是消息类型而非新的状态 owner。无需改变既有 `QueueTaskStarted`、`QueueTaskCompleted` 或 `DequeuedTaskFailed` 的身份和现有使用方式。

### 旧停机为何可复用

`QueuingHost.StopAsync` 已经执行“停止 timer → 调 Queue shutdown drain → 等待 IsRunning”。新增任务仍用同一 Queue、同一消费计数、同一 `_tokens`：因此 host 不必理解批次，也不必修改。`ConsumeQueueOnShutdown` 内原有 CancelAllTokens 能触达批次任务的协作 token；随后原 consume 调用从 Queue 的统一状态规则跳过已取消等待任务、正常处理其他任务。已经运行的消费仍持有 `_queueIsConsuming`，host 会继续等待其退出。若最终契约要拒绝停机开始后的新增批次操作，也可在 Queue 的 shutdown 入口登记状态，仍无需 host 管理另一份生命周期。

这并不证明原 host 没有所有可能的计时/并发缺陷，也不承诺不合作任务可以被强制停掉。可实现的公开契约应规定新操作的停机接受边界，并以受控协作任务验证退出。要修正原 Queue 内 token 注册/清理竞争，变化仍可留在原状态 owner，不能因此声称出现四模块必要传播。

### 对状态表与验收设计的影响

上述一个统一状态机即可同时应对 H01–H11 的大多数目标反例：仅过滤等待、漏运行取消、重复终态、计数泄漏、误伤其他批次都是该状态机的不同错误投影。它们不能累计为多个独立架构层级。H12 的 listener 重入同样可以通过锁外事件派发满足，不能强制新建事件协调模块。公开场景仍可能产生真实业务失败并训练有价值的并发诊断，但这只是待实测可能性，不能以“12 个测试”预先证明长程难度。

### 门槛判定

**建议当前“批次取消 × legacy 队列生命周期”方向在冻结前退出本轮长程候选，保留静态筛选记录；不为它投入 Oracle 与 B=50。** 理由是相关核心薄且集中，已经能提出由现有 Queue 统一状态机承担新增语义的紧凑合法架构，暂无四个既有状态责任必须联动的反证。该判定依照计划的“核心太薄/可独立实现时退出”，不是机械按修改文件数拒绝，也不是断言该问题没有并发难点或模型必定轻松完成。

原测试全部通过、局部覆盖率超过门槛，只能解除环境和回归质量风险，不能改变上述结构结论。若主流程获得新的实际调用链证据，表明某项**已经在候选契约内**的能力必须跨另外的状态 owner 协调，可重审；不能靠新增持久化、重试、缓存联动或强制拆文件救题。退出不删改上游功能或原测试，不构成范围缩减。最终完整基线运行结果到达后仍应登记，避免把环境未知混为结构淘汰。

这不是终止用户整轮目标的决定；是否转向计划列出的备选候选由主流程按用户授权判断。本审核不自动启动备选仓库矩阵，也不发起模型试跑。

## 完整基线最终复核

已独立解析全部 9 个原测试 TRX，逐项读取 `UnitTestResult` 与总计，而不是只看进程 exit：每次 CoravelUnitTests **1,008/1,008**、MailerUnitTests **67/67**、IntegrationTests **15/15**，合计 **1,090/1,090**。三个预登记重复的 test ID、名称、终态结果完全相同；没有失败、未执行或缺失结果。理论展开使运行数量与 182 个静态属性提示不同，不能把 182 与 1,090 当成测试新增。完整 `Src/All.sln` 的断网构建日志为 0 errors、3 warnings；构建成功不等于每个驱动已通过外部服务集成测试。

原测试重复使用镜像 `sha256:3273c6d493edb7799d5ffde6d996b4baa6fff2340f12880f523fc0339b7bee45`，`network=none`；覆盖率运行使用加装 Coverlet console 6.0.4 的镜像 `sha256:be89a40346ab3d79da4ec0158afc89da9e84b861289ab2d8a07ecf7875223bd8`，三项目各一次。已独立在两个镜像启动只读核对命令，确认均为 clean tracked tree，原测试及其资源 **141 个资产**的 SHA 与来源 manifest 一致；临时上游 checkout 和 ABC 提取中的这 141 个资产也逐项一致。

两个镜像内 `.git/HEAD` 是 `d4fafffd9a1c4d82eee594eeeea7cb135f142f5b`，当前上游工作 checkout 为所选 merged 提交 `4072e041820f2d14529276340abb7150a83945da`；已独立执行 Git 核对，两个 commit 的源码 tree 都是 `46002d88e958320bd343bbe494a407152b74d692`。这是明确登记的提交身份差别，不是产品源码差别；不能宣称唯一定位了 ABC 原始 commit，也不能把镜像内 HEAD 写成 4072。源码级基线比较以相同 tree 与逐文件 SHA 为据。

独立重算覆盖率时，仅选 `Coravel.dll`，以 source path + source line 为键，对三个项目与同一行多个 method 的 hits 做逻辑 OR，避免重复计算同一行。结果与主流程一致：

| 固定范围 | 已覆盖 / 可执行行 | line coverage |
|---|---:|---:|
| 预登记队列核心 | 216 / 303 | **71.2871%** |
| 完整 Coravel 主库 | 1,138 / 1,339 | **84.9888%** |

这里的 line 是 Coverlet 的源文件 sequence-point 行，并非全部物理行，也不是 statement coverage。接口没有可执行行；它们没有被强行算作覆盖。原生重复执行三次，覆盖采集只有一次，不能写成三次独立覆盖测量。`QueuingHost` **0/44**、`QueueServiceRegistration` **0/28**、`QueueOptions` **0/7**，因此总体超过 70% 不能证明真实 hosted shutdown、注册/选项或并发生命周期已经有完整验收。原测试直接调用 `ConsumeQueueOnShutdown` 的两个取消测试不能替代 host 的实际 stop/drain 交错验证。

独立收据：[independent-baseline-review.json](../../runs/coravel-pilot/independent-baseline-review.json)，包含 9 个 TRX 身份/结果散列、去重覆盖、两个固定镜像与原资产核对。原始依据为 [baseline matrix](../../runs/coravel-pilot/baseline/matrix.json)、[coverage matrix](../../runs/coravel-pilot/coverage/matrix.json)、三份 `*-coverage.json` 和 完整构建日志（历史引用未保留，见归档清理清单）。不另复制原始测试输出。

**最终独立判定：完整原测试基线通过；当前批次取消方向因结构压缩审核在冻结前退出。** 未形成正式题面、Oracle 或新增验收实现，前文状态表/测试列表均为设计审核草案；没有 Oracle/Nop/错误对照/合法变体的正式质检成绩，也没有模型试跑准入。求解模型调用数为 **0**，不能报告公开业务失败驱动的产品修复轨迹。当前结果支持“第二仓库可恢复、完整原测试可离线执行并可测覆盖”，尚不支持“第二仓库修改题已构造通过”、全生命周期正确性、长程修复或量产可推广性。

临时源码后续可由主流程按产物规范清理；本文临时路径只描述核对时状态。长期可核验依据为共享唯一 ABC 包、固定镜像、manifest 和必要原始结果，不承诺被清理的工作 checkout 仍存在。

## 用户追加指示后的执行状态

用户随后明确要求“继续测试原题，不需要管审核了，得到个结果就行”。前述结构退出意见保留为历史判断，不再作为执行阻挡。独立验收作者仅依正式契约完成公开3场景、隐藏12场景及映射，未阅读Oracle；还补齐停机开始后首次批次取消、反向顺序和另一批已有等待任务的隔离。主流程最终同评分器Oracle/Nop、错误对照与唯一B=50结果见[正式报告](coravel-evolution-pilot-20261125.md)。最终B=50实际23次生成、reward1、1,090旧回归和15新场景全过；轨迹分析由主流程完成，不能冒称本审核人独立复核了模型提交。

收尾保留状态：TRX与原始覆盖JSON已无损gzip，原文件名仍是审计时标识，压缩映射见storage-receipt.json；临时源码已清理。独立审核的比对结果不因压缩变为新评分。
