# Game-02 六边格召唤战术游戏题卡

> 历史归档，2026-11-26：此路线已停止作为主线；旧配置和脚本不应直接执行。完整轨迹、重复日志与临时题包已清理，部分元数据无损压缩。文中先前的保留/可回放描述为历史状态，当前可用性以归档根目录 README 和 retention-summary.json 为准。

状态：已实现 [Harbor任务](../../tasks/pilot/Game-02/instruction.md)，已登记pilot。独立trial确认 oracle原始reward=1（19/19），nop=0，临时半成品=0；半成品通过全部公开示例并触发指定断言。预估难度保留，真实模型调用次数与校准尚未验证。

决定：**改编；原题属于从零开发，原始起始文件仅为任务文档/通用运行环境，未提供本题应用实现。**

## 原题证据与起始状态

GameASG-Bench 固定提交 `6427cb6517ce11ff350ec45fcae17b67c5aec245`。

| 原始文件 | 已核实内容 |
| --- | --- |
| [game-spec](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/task/ancient-beast/game-spec.md) | 回合制六边格1v1，核心priest召唤不同单位；行动队列、移动/路径/射程预览、能力/能量/生命/资源、等待或延后、召唤限制、死亡移出队列、状态效果、胜负/统计/重开；无效动作无副作用。P2包括2v2、联网、掉落、升级、完整种族库等。 |
| 同规格的范围约束 | 菜单章节希望至少一方可电脑控制，后面的Scope Reduction明确允许computer **or hot-seat**。本题选择后者，明确删减电脑练习及计时选项，而不声称保留所有原P1。 |
| [target](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/task/ancient-beast/target.md) | 从零写单个内联HTML/JS/CSS index.html，允许稳定CDN，要求自行分阶段留下可运行产物；该指令没有提供现成骨架。 |
| [tdd](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/task/ancient-beast/tdd.md) | 公开 `window.__gameTest` 四方法；合法场景预置、语义棋格目标、动作和快照；不能直接设生命、资源、胜负或位置。包含非当前单位拒绝、召唤上限、等待、胜利锁、面板阻塞。 |
| [生成脚本](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/docker_run.sh) | mktemp新workspace，仅复制target/game-spec/tdd，挂载到生成容器。没有原游戏源码、角色库或待修复实现。 |
| [Dockerfile](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/Dockerfile) | 通用Python3.12、系统Node/npm/Chromium、ws和Claude Code/Codex；不是依赖原Ancient Beast应用才能运行的修改题。 |
| [静态检查](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/tests/ancient-beast/checks.json) | 接口、快照及动作派发等源文本模式检查；不能把这些模式作为唯一正确实现。 |
| [浏览器检查](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/tests/ancient-beast/checks.js) | 真实启动、hover/方向焦点、移动/能力/召唤、队列等待、非当前/死亡单位、胜利锁和重开、阻塞面板；还测可选掉落/升级/联网等。结合接口场景、真实指针和公开几何，部分行为依赖场景注入。 |

这是实际任务规格，不是仅引用原应用的“灵感来源”。[README](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/README.md) 的L1静态/L2浏览器是评测层名称，不是本项目难度分级。证据局限：未运行上游容器、生成或测试，不报告其成绩；没有本实例专属应用/美术/精确Node锁文件。原规格不固定数值平衡、路径算法、单位库和计分公式，下文都明确为新增设计。

## 原要求到推荐范围

| 原题已有要求 | 保留 | 删减及理由 | 新增约定及理由 |
| --- | --- | --- | --- |
| 菜单启动1v1及规则选项 | 两名真人热座，同屏操作；初始召唤资源和上限可设 | 无电脑AI、2v2、联网、房间、聊天；按Scope Reduction取hot-seat，避免AI策略成为额外产品 | 两方A/B、资源和上限范围、地图JSON；确定且可重复 |
| 六边格、占位与移动/目标预览 | 真六边格、最短可达路径、障碍/单位阻挡 | 所有单位单格；无多格体型、特殊穿越、强制朝向动画 | 轴坐标、邻接、距离、移动预算；角色差异由移动、射程、生命和保护体现 |
| 核心召唤、多个差异化单位 | Core及Scout/Guard/Ranger三种召唤角色 | 不实现完整种族库、掉落、升级、陷阱 | 固定统计、费用、上限、生成ID、新单位下轮入队；减少测试猜测 |
| 回合、等待/结束、非当前不能行动 | 显示剩余队列、轮次，Wait与End turn不同 | 无实时计时、超时胜负；省去不稳定墙钟逻辑 | 排序规则、每轮一次Wait、等待保留全部已消耗额度 |
| 能力/费用/伤害与状态 | 攻击和Shield，保护真实吸收伤害 | 无范围伤害、连锁控制、复杂叠加；保留一个完整状态效果 | 伤害结算、能量重置、护盾消耗/到期顺序 |
| 死亡、终局、统计、重开 | 核心死亡或投降结束；死亡出队，结果锁和干净重开 | 不额外实现总积分、存档、回放；用胜者/击杀/存活满足简化统计 | 原子结算及重开参数/ID重置，防止残局污染 |
| 鼠标/触摸、预览、信息面板 | 同等语义的真实click/tap；阻塞单位详情 | 不强制方向键焦点、快捷键、音效或全屏 | 公开棋格/角色/面板名称，检验真实图形和可见表格同步 |
| 单HTML和公开测试API | 从零可启动、完整用户流程 | 不要求单HTML、__gameTest及loadScenario | 启动时选择合法地图，从菜单开始正常对局，所有中间状态通过UI达到 |

本题没有直接采用上游大量快照字段。少数明确的ARIA名称和表格是玩家可查询界面，不提供任意设状态的捷径。通过地图输入缩短合法操作链，不预置胜利、不直接削血。

## 难度上限及选择

单纯两枚棋子轮流攻击可落在L1；只给固定动画不构成战术游戏。推荐范围保留“寻路/占位 → 移动预算 → 能力费用/护盾/死亡 → 动态队列 → 终局锁”和“召唤 → 后续轮次入队 → 资源/上限变化”的真实依赖。Wait让已经消耗的预算跨队列位置保留，召唤/死亡又改变后续可行动集合。需要协调规则引擎、队列、六边格空间、渲染和输入，预估 **L2 上沿**，明显强于小型数据对比网页。

加深方向之一：保留原题多格单位，使移动和召唤同时验证整片占位、路径朝向、目标射程；通过狭窄走廊、转角、相邻单位和失败回退可从公开棋盘验收。它仍是L2上沿，会显著扩大规则及测试面，且原规格未固定体型/旋转细节。本轮选择单格差异角色，先把队列和资源链验收稳定。

另一方向是原P2回放：记录合法输入并重放，重放结果与原对局一致；能检验动作序列化、确定性和状态重建，仍可属L2。若要L3，需要真正分阶段交付、后续新增能力或规则并兼容之前存档/回放；当前静态Harbor题不具备这种需求演进，不能把多轮战斗叫长周期工程。

强模型可以用六边格和回合游戏模板搭起外观，但难以仅靠模板覆盖Wait、召唤下一轮入队、盾到期、死亡出队和无副作用拒绝的组合。公开两核心地图很小，硬编码风险通过隐藏换障碍、起点、ID、棋盘尺寸、菜单资源及操作顺序降低。操作阶段有强状态依赖，开发需求无后续变化；实际调用次数、等级及时间预算待模型试跑校准。

## Harbor 环境与评分实现

已阅读本仓库 Web烟雾题（历史引用未保留，见归档清理清单） 及其Dockerfile/task.toml/test.sh/Chromium检查脚本，[Web-01](../../tasks/pilot/Web-01/instruction.md)、[配置](../../configs/experiments/pilot.yaml)、smoke配置（历史引用未保留，见归档清理清单） 和 runner（历史引用未保留，见归档清理清单）。沿用Node22/npm、Chromium、Playwright Core1.65.1和harness工具，初始 `/app` 空。只提供公开 `battles.json`，无游戏实现、参考解、隐藏局面、测试或预期输出。运行离线，英文控件，无必需第三方库。

实现目录 `tasks/pilot/Game-02/{instruction.md,task.toml,environment/,solution/,tests/}`。已登记pilot，runner可读取。计划1CPU/2G、verifier600秒，agent预算随模型试跑校准。测试通过CLI启动和浏览器真实操作，从菜单进入地图，所有战斗操作经公开控件，不调用私有规则函数或注入残局。独立规则计算用于出题侧预期，不依赖应用快照提供答案。

日志使用G编号、动作序列、预期/实际、棋盘截图、控制台及进程输出。`FAIL app_missing` 是应用缺失，`ERROR verifier_environment` 是浏览器/验证器自身故障；后者不伪写reward0。确定输入和动作，动作/就绪/HTTP/退出均有超时；先自检ARIA定位和Chromium。全必做通过 `/logs/verifier/reward.txt=1`，任一规则失败0，不以某个单一通关视频替代完整行为验收。

## Agent 可见完整题面

### G0 交付及数据

从零实现一个英文的本地双人热座六边格召唤战术游戏，两名玩家轮流操作同一浏览器。创建可执行入口：

```bash
/app/tactics-web --host 127.0.0.1 --port 4173 --data /fixtures/battles.json
```

任意cwd、可能含空格的绝对数据路径、指定可用端口1024–65535；前台运行，5秒内HTTP `/` 返回200且菜单可用，单次HTTP2秒，UI操作2秒内完成并稳定，SIGTERM3秒退出。输入只读。环境有Node22/npm、Chromium及Playwright Core，无应用。运行离线，框架/绘图/内部API不限，无需测试专用JS接口。

JSON `{"battles":[...]}`，1–6个地图、数组可乱序。每项：`id`唯一小写字母开头的1–16位字母/数字/下划线/连字符；`title`唯一1–40字符英文可打印文本；`width`4–9，`height`3–7；`blocked`为不重复 `{q,r}` 数组；`cores`恰好两个 `{id,side,q,r}`，side分别A/B，id符合地图id同样语法且地图内唯一。初始id不能匹配 `a-s[0-9]+` 或 `b-s[0-9]+`，这些留作召唤ID。全部坐标在界内，核心不重叠、不在障碍上；忽略单位占位时非障碍格整体连通。输入仅提供满血核心，不预置受伤、护盾、能量、队列或胜负。只要求合法输入。

菜单有combobox `Battle`（按id ASCII升序、显示title，初选最小id），数字输入 `Starting resources`（整数3–12，默认6）、`Summon cap`（每方活着的非核心单位数量上限1–4，默认2），按钮 `Start battle`。固定两真人、无计时。开始后菜单退出交互，双方初始资源同设定值，核心满血满能量。不同菜单设置必须影响实际规则。

### G1 棋盘 坐标及可见界面

轴坐标 q=0..width-1，r=0..height-1；六邻居为 `(q+1,r),(q-1,r),(q,r+1),(q,r-1),(q+1,r-1),(q-1,r+1)`。距离 `max(abs(dq),abs(dr),abs(dq+dr))`。棋盘是真实可见的2D六边格，不用方格冒充。显示障碍、单位侧别、ID、当前单位、已选动作、合法目标及hover路径/目标预览。单位不能重叠或进入障碍。

棋盘region `Battlefield`，每个可见棋格都是可点击/触摸的button，名称恰为 `Hex q,r`，含障碍格；禁止动作通过游戏规则拒绝，不能从DOM中删除相关格子。每格在视口中为真实六边形，中心间距至少32px。每个活单位有真实可见棋子图元role=img，名称 `Unit ID`，边界位于所占棋格内；不是透明或隐藏的状态标记。死单位图元移除。可用SVG、Canvas配套可访问控件或HTML实现，不指定class、组件或私有JS变量。

1280×900 DPR1下棋盘及必要控件可滚动观察，不被遮挡。额外用触摸上下文在同视口测试tap，无须手机布局。任何棋盘动作后，图形位置/状态、下列表格、HUD和队列必须同步。

可见 `Units` 表格列：`ID/Side/Kind/Hex/HP/Energy/Shield/State`。HP和Energy使用 `current/max`，Hex是`q,r`，Shield是整数；State为Alive或Dead，死者Hex显示`—`，HP为0/max。每场全部已产生单位按id升序保留在表中便于查看战绩。行可点击选为查看对象，但不能赋予其行动权限。

HUD显示 `Round: N`、`Current: ID`、`Moves left: M`；`Resources`表格列`Side/Available/Summoned/Cap/Kills`，按A/B顺序。`Turn queue`有序列表只列本轮尚未结束行动的活单位ID，包含当前项和已Wait后移项，并显示 `Next round` 边界。当前项始终第一，当前单位图形有可见高亮。

### G2 固定单位与动作

| Kind | HP | Max energy | 每轮移动格数 | Initiative | Attack damage | Attack range | 召唤资源费 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Core | 6 | 3 | 2 | 4 | 2 | 2 | 不可召唤 |
| Scout | 2 | 2 | 3 | 5 | 1 | 1 | 2 |
| Guard | 4 | 2 | 1 | 2 | 2 | 1 | 3 |
| Ranger | 3 | 2 | 2 | 3 | 2 | 3 | 3 |

当前单位的控制按钮：`Move`、`Attack`、`Shield`（仅Core/Guard）、`Summon Scout`、`Summon Guard`、`Summon Ranger`（仅Core）、`Wait`、`End turn`。按钮可禁用非法动作，并在可见状态区说明原因；若仍可点击，必须拒绝且无业务副作用。不存在的能力不必显示。`Cancel action` 或Escape取消目标选择，既不消费额度也不结束回合。

点击Move后，显示所有可达目标。移动路径只能经过空的非障碍格，目标也必须为空；当前格不是移动目标。最短路径长度不得超过剩余移动格数；允许多次移动并累计扣除实际最短路长度，移动不扣能量、不自动结束当前单位。若多条最短路任选其一。hover某合法目标显示将采用的连续路径，确认后清除预览，棋子到目标；不能按直线六边距离穿过障碍/单位。

Attack先进入目标选择，点敌单位所在格才执行。攻击范围按上述六边距离，不受中间障碍或单位遮挡；无视线规则。每轮每单位至多一次Attack，成功扣1能量；攻击不是自动结束回合。无目标、己方、空格、超距、已攻击、能量不足均拒绝。伤害先消耗目标Shield，再扣HP，最低0。攻击后可见 `Hit TARGET: D` 提示，D为实际HP损失；目标图元/其旁可见HP及表格同步更新，不能只有日志变化。

Core/Guard可以Shield，成功扣1能量，将自身盾值设为2，每轮至多一次；再次使用拒绝。盾不叠加；被攻击扣相应盾值，剩余伤害再扣血。盾余量一直持续至该单位**下一轮第一次成为当前单位时**清零，Wait后本轮重新成为当前单位不能提前清盾。盾大于0时棋盘有可见护盾标识。

### G3 回合及等待

第1轮起，将所有活且本轮可行动单位按Initiative降序、同值id ASCII升序构成队列。首项为当前单位。其余单位只能查看；点击非当前单位不得让其移动、攻击、施盾或召唤，当前动作仍由HUD所标当前单位执行。

每单位在**每轮第一次成为当前单位**时，能量恢复最大、移动恢复表中上限，Attack/Shield/Summon本轮使用标记及Wait标记清零，并清除上轮剩余盾。这些重置只做一次。已经Wait后回到队首仍属同一轮，保留剩余能量、移动、使用标记和护盾。

Wait只在队列还存在另一单位、且当前单位本轮未Wait时可用；将当前单位放到剩余队列末尾、标记已Wait，不把它当结束行动。第二次Wait或只剩自己时拒绝。End turn移除当前单位本轮队列项，推进下一项。队列耗尽后轮数加1，按所有存活单位及上轮新召唤单位重建队列。每次推进清除目标/路径选择，查看选择也回到新当前单位。

已死亡单位立即移出本轮队列，不能在后续行动。每次动作只结算一次；快速重复点击必须按届时规则处理，不能重放已经完成的一次攻击/召唤。

### G4 召唤和资源

仅当前Core能召唤，每轮至多成功一次；成功同时消费1能量和单位表中召唤资源费。选择候选时显示种类、费用、可用性和合法位置，选择本身不扣费。目标必须是距Core恰好1的界内空非障碍格，当前己方活非核心数严格小于Cap且资源/能量足够。其他选择拒绝，无费用、ID、单位、队列或使用标记变化。资源本场不自动恢复；死亡不退款，但释放活单位上限。

成功创建满血/满能量无盾单位。A方ID依次a-s1、a-s2，B方b-s1、b-s2；每方计数仅在成功召唤时加1，本场死亡不复用ID。新单位立刻占位、计入活数量和表格，显示 `Ready next round`，**不进入当前轮队列，不允许立即行动**。下轮按其Initiative正常入队。全部召唤单位单格。

### G5 死亡 终局 重开与面板

HP降0，单位图元和占位消失、从待行动队列移除，在表格保留Dead记录；造成击杀的一方Kills加1。非核心死亡后战斗继续。任何Core死亡，或当前一方点击 `Concede`，立即结束并令另一方获胜；投降不杀死单位、不额外增加Kills。

结果dialog `Battle result` 显示 `Winner: A` 或B，以及双方 `Kills` 和 `Survivors`（当时存活单位数，含Core）。结束时所有移动、攻击、护盾、召唤、Wait、End turn、Concede及资源/队列/轮次/击杀变化被冻结；鼠标、触摸和键盘不能继续战斗。

结果按钮 `Restart battle` 用本场原地图和菜单参数完整重建初始对局，Round1、仅两个满血满能量Core、原资源、0Kills、召唤ID计数归0，无旧盾/队列/结果/错误提示；`Back to menu` 返回菜单，保留上次菜单选择，之后Start正常全新开始。无局间存档要求。

战斗中选择单位后按钮 `Inspect unit` 打开 `Unit details` dialog，展示该单位完整可见数据，按钮 `Close` 或Escape关闭。期间所有背景战斗动作（包括End turn和Concede）被阻塞，关闭后恢复原回合及预算；面板不能消费任何资源或刷新额度。

所有无效动作可改变可见错误消息或预览，但**不能改变位置、HP、能量、盾、资源、动作使用标记、ID计数、轮次、队列、击杀或终局**。可见消息至少明确区分不可达/目标非法/已使用/资源不足/上限/非当前/面板阻塞/战斗结束等实际发生原因；具体英文措辞自由。界外没有可点棋格，无需提供非法坐标注入接口。

### 公开输入及全部示例

`/fixtures/battles.json`：

```json
{"battles":[{"id":"crossing","title":"Crossing","width":4,"height":3,"blocked":[{"q":1,"r":1}],"cores":[{"id":"a-core","side":"A","q":0,"r":1},{"id":"b-core","side":"B","q":3,"r":0}]}]}
```

1. 默认参数开始。Round1，a-core当前，队列a-core,b-core，双方资源6、召唤数0/2。Move→Hex1,0：最短路1格，a-core到1,0，剩余移动1、能量3。Attack→Hex3,0：距离2合法，b-core变4/6，a-core能量2/3。End turn后当前b-core。B点击Concede，Winner A，两方Kills0、Survivors1；Restart回到原初始状态。
2. 新局默认参数，a-core选择Summon Scout→Hex0,0。资源A=4，能量a-core=2，a-s1满血占0,0、Ready next round；当前轮队列仍a-core,b-core。A End turn、B End turn后Round2队列a-s1,a-core,b-core，a-s1当前、移动3。以上没有Wait操作。
3. 新局，a-core点击Shield，能量2、盾2，棋盘护盾可见。打开Inspect unit再Close，回合/额度不变。End turn使B当前；选择b-core查看不自动造成任何攻击。

隐藏用例可换所有合法地图、ID、障碍、核心起点、菜单资源和Cap，按不同顺序操作；包括绕路、其他单位堵路、花费预算后Wait、重返队首、召唤上限/余额不足、伤害与盾到期、死者队列清理、核心击杀、结果锁、重开。全部中间状态通过正常操作取得，不要求测试专用快照、直接改血或特殊通关按钮。无电脑AI、计时、联网、升级、掉落、多格体型、音效、美术复刻或持久记录要求。

## 需求到验收

| 编号与行为 | 输入或操作步骤 | 公开可观察结果 | 边界及兼容性 |
| --- | --- | --- | --- |
| G0 启动菜单及参数 | 任意cwd/数据路径/端口；多地图乱序；设置资源3/12、Cap1/4后开始 | 按ID地图选择、参数生效；就绪/退出/只读符合时限 | 不要求私有API/单HTML/框架；隐藏地图只有合法完整初态 |
| G1 几何与反馈 | 检查格/障碍/单位；hover目标后点击移动；触摸另做同动作 | 真六边格、图元在格内、路径显示后清除，真实棋子/Units/HUD同步 | 不固定SVG或绘图库；截图作证据，角色几何和表格检查避免读私有状态 |
| G2 寻路与额度 | 目标直线近但绕路长、被单位堵住、刚好够步、连续两次移动 | 只按可通行最短路扣预算；非法不动不扣；不自动推进队列 | 多条等长路均接受，不能硬编码唯一路径 |
| G2 攻击与Shield | 花能量攻击、同轮再攻击、空/己方/超距目标；加盾后受击、轮次推进 | 费用/伤害/一次限制一致，盾先吸收，自己下轮首次激活清余盾 | 攻击无LoS，不把障碍挡住远程误判正确规则；0HP不负数 |
| G3 非当前权限 | 查看另一方/已结束单位，选Move/Attack/召唤，观测实际执行主体 | 只能当前单位行动，查看不换HUD或行动权限 | 检验可见当前ID和实体位置；不要求某种选中对象内部结构 |
| G3 等待保留预算 | A移动/攻击→Wait→B End turn→A回队首，再尝试攻击/剩余移动 | 能量/移动/已使用标记/盾不重置；已Wait不能再Wait | **G3.wait_preserves_action_budget**；状态跨队列位置连续 |
| G3 轮次和动态队列 | End turn直到耗尽；活召唤加入下一轮；死亡单位即移除 | 新轮排序、预算刷新一次；当轮不能提前插入新单位 | 同Initiative按id，队列只显示本轮未完成活单位 |
| G4 召唤原子性 | 可负担合法位；占位/障碍/超距/Cap满/余额不足后再合法召唤 | 成功精确扣费和ID；失败无状态/计数/使用标记变化 | 验证后续合法动作仍可用，防止失败时先扣费用或消耗标记 |
| G4 新单位与释放上限 | 合法召唤→试图立即行动→下一轮行动→战斗击杀非核心→再次召唤 | 新单位当轮无权、下轮正常；死者释放Cap但不退款/复用ID | 所有预置满血，过程经正常回合到达，不直接注入死者 |
| G5 终局与统计 | 正常攻击链击杀核心；另测双方当前投降 | 胜者/击杀/存活正确，死核心出占位/队列；投降不加击杀 | 不要求复杂评分、计时胜负或消灭全部召唤单位 |
| G5 终局锁及重开 | 结果后尝试背景动作，再Restart；另Back to menu→Start | 终局所有业务数据冻结；新局完整恢复且召唤ID从1开始 | 不以结果弹窗挡住鼠标作为唯一证据，还查底层可见数值/队列未变化 |
| G5 阻塞详情 | 查看单位→Inspect→背景棋格/End turn/Concede→Close/Escape | 面板内所有业务状态不变；关闭后原预算继续 | 原生dialog或等价ARIA均接受，不限定遮罩class |
| G0–G5 全流程 | 三个公开例、换图及长操作链 | 全必做正确才reward1，任一失败0 | 不沿用原P2联网/掉落等检查，不因不同UI布局误拒绝 |

自动验收可通过每个Hex按钮、可见图元与表格查询定位，hover路径无需固定坐标/唯一路径。常见UI事件序列由Playwright实际执行。对于禁用按钮，验收其禁用/可见原因与状态不变即可；不强迫click超时报错的实现走通某个私有拒绝分支。每次合法/非法动作前后比较公开不变量，可更换数据复验。编写验证器时仍需校验真实棋盘反馈，不接受只在Units表中模拟战斗的页面。

## 半成品及检出

半成品在每次单位成为队首时统一调用“开始回合”初始化，恢复全部能量/移动并清空Attack/Shield/Summon标记，没有区分本轮Wait后恢复与新轮首次激活。所有公开示例都只正常End turn推进，没有Wait，因此能通过公开示例。

隐藏 **G3.wait_preserves_action_budget**：公开地图A移动到1,0并攻击B（剩余移动1、能量2、Attack已用）→Wait→B End turn。仍处Round1，A回来应保留这些值，第二次Attack拒绝。半成品恢复移动2/能量3且可再次攻击，断言失败，原始reward预期0。此错误会影响后续伤害、资源和胜负，说明队列与行动额度是真实依赖，不是仅增加菜单按钮。

## 自行取舍及待决定事项

已自行采用hot-seat、不计时、单格四类单位、固定规则数值、输入地图而非状态注入、可见击杀/存活而非总分、无联网和美术复刻；逐项标明了保留/删减/新增。**没有必须由用户做决定的问题。** 若以后需要更强版本，优先考虑多格占位或确定性回放，不用堆单位数量。当前等级/预算和真实模型调用次数均待试跑校准。

实现核对修正：公开地图B核心由(3,1)改为(3,0)。原示例A移动到(1,0)后至(3,1)的六边距离为3，超过射程2；改后距离为2。规则、推荐范围及难度不变，题面/输入/公开示例同步。

## 实现与独立 trial 记录

交付入口 `tactics-web`；Agent题面为 [instruction.md](../../tasks/pilot/Game-02/instruction.md)。已先写题面与仅含工具/公开数据的environment，再实现solution与tests；初始镜像不复制solution/tests。Node参考解也支持直接从solution目录启动，页面全部英文。

| 独立trial | 原始reward | 检查通过数 | 评分及日志 |
| --- | --- | --- | --- |
| oracle `oracle-verified` | 1 | 19/19 | [reward](../../runs/pilot-Game-02-checks/oracle-verified/Game-02__mX9XVkq/verifier/reward.txt)、[逐项检查](../../runs/pilot-Game-02-checks/oracle-verified/Game-02__mX9XVkq/verifier/checks.json)、stdout（历史引用未保留，见归档清理清单） |
| nop `nop-verified` | 0 | 0/1 | [reward](../../runs/pilot-Game-02-checks/nop-verified/Game-02__9RYDvcB/verifier/reward.txt)、[逐项检查](../../runs/pilot-Game-02-checks/nop-verified/Game-02__9RYDvcB/verifier/checks.json)、stdout（历史引用未保留，见归档清理清单） |
| partial `partial-verified` | 0 | 17/19 | [reward](../../runs/pilot-Game-02-checks/partial-verified/Game-02__HpTp7US/verifier/reward.txt)、[逐项检查](../../runs/pilot-Game-02-checks/partial-verified/Game-02__HpTp7US/verifier/checks.json)、stdout（历史引用未保留，见归档清理清单） |

半成品实际结果：三个公开示例全部通过；Wait返回后移动/能量及能力标记错误刷新，另触发护盾跨Wait保持断言。 原始reward为0，非测试环境异常。修改只发生在临时副本 `/var/folders/2l/lggr82yn6gl92txwfqxgmpb40000gn/T/agent-loop-Game-02-partial-slr7d225/Game-02`；与正式任务比较，仅 `solution/client.js` 不同。[补丁](../../runs/pilot-Game-02-checks/partial.patch)、[正式文件SHA256](../../runs/pilot-Game-02-checks/task-files.sha256.json)、[结果汇总](../../runs/pilot-Game-02-checks/final-results.json)。

以下为项目根目录下实际执行的最终构建、配置读取与trial命令；早期调试记录保留，以上表格是最终结论：

```bash
docker build --progress=plain -t agent-loop-bench-game-02-preflight tasks/pilot/Game-02/environment
/Users/sigma2331/.local/share/uv/tools/harbor/bin/python -m scripts.run_smoke --config configs/experiments/pilot.yaml --task Game-02 --list
/Users/sigma2331/.local/bin/harbor run -p tasks/pilot/Game-02 -a oracle --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-Game-02-checks --job-name oracle-verified
/Users/sigma2331/.local/bin/harbor run -p tasks/pilot/Game-02 -a nop --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-Game-02-checks --job-name nop-verified
/Users/sigma2331/.local/bin/harbor run -p /var/folders/2l/lggr82yn6gl92txwfqxgmpb40000gn/T/agent-loop-Game-02-partial-slr7d225/Game-02 -a oracle --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-Game-02-checks --job-name partial-verified
```

人工查看了页面截图；最终公开流程截图（历史引用未保留，见归档清理清单）。自动验收通过真实Chromium公开界面，截图用于几何/像素证据及诊断，不使用VLM或全页相似度评分。

已运行初始镜像隔离检查（历史引用未保留，见归档清理清单）：`/app`为空，仅约定输入，镜像无应用入口、solution或tests；[镜像ID](../../runs/pilot-Game-02-checks/initial-image-id.txt)。已在一次性容器移除Playwright进行环境故障检查（历史引用未保留，见归档清理清单），得到明确ERROR、退出码2且无伪reward；nop则明确FAIL app_missing并得到0。

验证器覆盖19个场景，包括绕路长度超过预算、部分护盾吸收、待行动死者移除及上限释放、不同单位射程/伤害、终局锁和重开；结果读取兼容可访问表格或带双方指标的文本区块，不要求参考解的私有状态。

待解决/未验证：没有阻塞实现验收的环境问题；尚未进行真实模型受限调用预算试跑，难度与调用次数仍待校准。Harbor曾提示远端模型价格表获取失败并回退本地表，不影响这批oracle/nop及原始reward。

本机预览参考解（项目根目录运行，打开 http://127.0.0.1:4173，Ctrl+C停止）：

```bash
node tasks/pilot/Game-02/solution/server.cjs --host 127.0.0.1 --port 4173 --data "$PWD/tasks/pilot/Game-02/environment/battles.json"
```
