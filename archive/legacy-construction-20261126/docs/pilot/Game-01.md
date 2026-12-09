# Game-01 线稿区域填色游戏题卡

> 历史归档，2026-11-26：此路线已停止作为主线；旧配置和脚本不应直接执行。完整轨迹、重复日志与临时题包已清理，部分元数据无损压缩。文中先前的保留/可回放描述为历史状态，当前可用性以归档根目录 README 和 retention-summary.json 为准。

状态：已实现 [Harbor任务](../../tasks/pilot/Game-01/instruction.md)，已登记pilot。独立trial确认 oracle原始reward=1（17/17），nop=0，临时半成品=0；半成品通过全部公开示例并触发指定断言。预估难度保留，真实模型调用次数与校准尚未验证。

决定：**改编；原题属于从零开发，原始起始文件仅为任务文档/通用运行环境，未提供本题应用实现。**

## 原题证据与起始环境

GameASG-Bench 固定提交 `6427cb6517ce11ff350ec45fcae17b67c5aec245`。已核对以下不同证据，不只阅读游戏简介：

| 来源 | 核实结果 |
| --- | --- |
| [game-spec](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/task/color-palette/game-spec.md) | 开局直接可填色；至少8色、8种不同主题线稿；点击/触摸填满封闭区域，不越黑线；换色保留其他区域，切图变成新白稿；清空先确认、取消保留；数字键选色、左右键循环切图、清空快捷键；进度同步；没有分数、生命或胜负。撤销、保存、编辑模式等属可裁剪P2。 |
| [target](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/task/color-palette/target.md) | 明确要求从零产出 `/envarena/workspace/index.html`，第一方HTML/CSS/JS内联，允许稳定CDN；先做可运行骨架再逐步完成。这是 agent 的开发指令，**不是已经提供骨架**。 |
| [tdd](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/task/color-palette/tdd.md) | 要求 `window.__gameTest.reset/input/getSnapshot/loadScenario`，场景blank/one_region_colored/confirm_after_colored/edit_mode；动作需与真实UI/绘图同状态，不能只改进度。列出边界、无效输入、确认阻塞等不变量。 |
| [docker_run.sh](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/docker_run.sh) | mktemp创建新workspace，仅复制target/game-spec/tdd三份文档后挂载给生成容器。原题属于从零开发，没有线稿应用骨架或必须修改的内部模块。 |
| [Dockerfile](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/Dockerfile) | 通用Python3.12镜像，Node/npm、Chromium、ws、Claude Code2.1.206、Codex0.153.4；不包含本题应用。Node等系统包未逐个锁定精确版本。 |
| [已有静态验收](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/tests/color-palette/checks.json) | 核验公开接口四个方法是否存在；不是填色正确性的完整证明。 |
| [已有浏览器验收](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/tests/color-palette/checks.js) | 检查启动/可见线稿、真实鼠标和触摸、切图循环、清空取消/确认、键盘、无效输入、进度与绘图反馈；还含P2 edit-mode测试。使用公开接口、场景和真实输入，部分定位有启发式、像素变化检查。 |

上游 [README](https://github.com/areal-project/GameASG-Bench/blob/6427cb6517ce11ff350ec45fcae17b67c5aec245/README.md) 将静态检查称L1、浏览器检查称L2；**这不是本项目的难度L1/L2**。已核对源码，未运行上游生成器/评测器，不报告原始成绩。没有本题专属资产、输入线稿或应用锁文件；本题的栅格输入、颜色值及撤销精确定义是新增设计。

## 原要求与改编映射

| 原题已有要求 | 保留内容 | 删减或收窄及原因 | 新增设计及原因 |
| --- | --- | --- | --- |
| 8色及8种主题黑白线稿 | 8种色，8幅可切换线稿，选择可见 | 采用像素线稿，线条无抗锯齿；不评价艺术质量 | JSON黑白栅格及明确的4连通语义，给出可独立观察的填色区域 |
| 点击/触摸整区域填色，不能越线 | 真实鼠标和触摸都工作，可重填已着色区域 | 不要求对任意外部PNG做图像识别 | 原始白格连通性决定区域，颜色改变不能改变拓扑 |
| 无效点击和同色点击无破坏 | 边界、外部、工具空白、同色无变化 | 不保留高层注入动作及任意无效JSON动作接口 | 无效操作也不能压入撤销历史，防止后续操作受影响 |
| 进度与图像同步 | 已着色区域数、当前图、颜色状态 | 使用区域计数，不用像素比、得分或完成弹窗 | 精确 `Filled: X / Y`；白色不进调色板避免计数歧义 |
| 切图加载白稿、清空确认和取消 | 完整保留，确认时阻塞画布和切图 | 不保留每图作品持久化 | 重选当前图不清空；换图清空撤销历史，避免跨图污染 |
| 数字选色、左右循环、清空快捷键 | 1–8、左右键、C，Escape取消 | 不强制编辑配置模式；上游P2 edit-mode测试不移植 | 明确弹窗内键盘锁、按键重复处理及焦点规则 |
| 撤销为可选P2 | 本题选用撤销作为加深行为 | 不做下载、分享、重做、音效和动画 | 填色/确认清空原子撤销、选择不入历史、无效操作不入历史 |
| 单HTML及测试API | 保留可启动且可玩交付 | 不要求单文件、CDN和 `__gameTest`，它们不是玩家流程所必需 | 可执行启动入口与公开绘图区域，浏览器真实操作+截图采样 |

决定改编而非直接搬运：离线Harbor需要稳定资产和可观察的像素语义；本题只约定数据与真实UI，不引入大量仅服务测试的快照字段/场景注入。栅格输入使不同内部实现都能接受确定验收；没有把上游可选撤销说成原题必做。

## 难度探索与范围选择

基础主线“选色→填区域→切图→清空确认/取消”可能 L1 上沿，强模型可用常见 flood-fill 模板完成。推荐再加入原题可选的Undo：重涂区域与清空均是整次操作，取消/同色/黑线点击不入历史，切图清历史；确认弹窗阻塞输入，resize后操作坐标仍正确。这使输入、连通区域、状态历史和绘图需要一致，预估 **L2 下沿**。仍是有限状态的小程序，不因8幅图或验收细节多而估为高难度。

可进一步做“导出作品→重新导入→验证线稿身份/区域版本→继续撤销”，会考查序列化、版本与编辑历史一致性，公开文件上传/下载能验收，预估L2中段。但保存导入和历史迁移大多是新规则，偏离轻量填色体验，本轮不采用。任意抗锯齿线稿识别、自由编辑线条带来的拓扑重建增加算法与图像环境不稳定性，不适合本轮。

任务有真实先后依赖：后一次填色必须以之前图像为基础；Undo必须恢复前一整步；取消弹窗不能污染以后撤销。开发需求一次给齐，无阶段需求变更，不能标L3。强模型模板快速完成风险较高，调用次数待真实试跑；隐藏栅格中加入环、狭窄通道和仅对角接触，替换颜色/点击顺序可检出公开样例特判。

## Harbor 运行与评分实现

已阅读本仓库 Web烟雾题（历史引用未保留，见归档清理清单） 及其环境、task.toml、test.sh、Chromium检查脚本，[Web-01](../../tasks/pilot/Web-01/instruction.md)、[pilot配置](../../configs/experiments/pilot.yaml)、smoke配置（历史引用未保留，见归档清理清单） 和 runner（历史引用未保留，见归档清理清单）。沿用无头Chromium和 `/logs/verifier/reward.txt`；不沿用烟雾题已有应用或固定Node IPC。

实现目录 `tasks/pilot/Game-01/`，结构为 instruction.md、task.toml、environment/、solution/、tests/。初始 `/app` 空，Node22/npm、Chromium、Playwright Core1.65.1、harness工具和公开 `/fixtures/coloring.json`；无应用、参考解、测试脚本或私有样例。无运行时联网，不依赖中文字体。已登记pilot，runner可读取。

采用HTTP启动探测，Playwright真实click/tap/key、resize和截图。区域颜色从实际页面截图采样，不调用Canvas私有状态、JS快照或测试setter；截图按公开色值、格心和RGB容差检查，不做全页像素比对。需PNG读取工具时仅作为验证阶段依赖。所有必做通过reward1，任一业务失败reward0。编号日志、期望/实际、截图与控制台记录；`FAIL app_missing` 与 `ERROR verifier_environment` 分开；验证环境故障不写伪0。先用验证器自带小页面校准截图/DPR/触摸，再运行应用，确定数据，全部等待有超时。建议1CPU/2G、verifier300秒；模型预算及agent时限与试跑一起校准。

## Agent 可见完整题面

### 交付

从零开发一个英文浏览器2D自由填色游戏，没有胜负或计分。创建可执行 `/app/coloring-web`：

```bash
/app/coloring-web --host 127.0.0.1 --port 4173 --data /fixtures/coloring.json
```

任意cwd、含空格的绝对数据路径、指定可用端口1024–65535均工作；前台进程，5秒内GET `/` 返回200且界面就绪，每个交互2秒内稳定，HTTP请求2秒超时，SIGTERM3秒内退出。输入只读。运行离线，初始有Node22/npm、Chromium、Playwright Core，无应用；内部算法、文件拆分与绘图技术不限，不要求公开JS API。

### 输入和线稿规则

JSON根对象有 `palette` 和 `drawings`。palette恰好8个不同大写 `#RRGGBB` 色值，无黑白两色；每色的任一RGB通道与0、255均相差至少24。drawings恰好8幅，数组顺序即目录顺序。每幅 `{id,title,rows}`，id唯一符合 `[a-z][a-z0-9_-]{0,15}`，title为唯一1–40字符英文可打印ASCII；rows是N行N列字符串，N在9–32，每格`#`黑线或`.`可填白格，外边框全部`#`，每图至少两个白色区域。输入有效，不要求处理损坏文件。线稿主题和像素形状以数据为准。

**同一原始白格区域**定义为在输入`.`格之间仅通过上下左右可达的最大连通集合；对角接触不连通。区域身份始终由原始线稿决定，重涂不能把两个区域合并，也不能改变黑线。

### C1 画面和定位

开局直接显示第一幅白稿，默认第一种颜色，无弹窗。绘图表面 role=img，accessible name `Coloring board`，其可见边界与整幅N×N网格一一对应，不能把标题、留白或工具栏包含在这个边界内。所有格子同尺寸、正方形，线稿无旋转、无额外内边距；位于格心的颜色就是该格状态。黑线是`#000000`，未填白格`#FFFFFF`，填色精确使用调色板颜色；允许边缘渲染有抗锯齿，但格心附近必须为对应纯色。

表面可以HTML、SVG或Canvas实现，绘图本身必须可见，不能只提供状态文字。桌面1280×900、移动390×844、deviceScaleFactor=1均支持；棋盘边长288–640px且不超出视口宽度，页面允许垂直滚动，控件不覆盖画布。切换视口或窗口大小后保持当前线稿、颜色、每个区域颜色和撤销历史，点击仍映射到正确格子。

### C2 颜色 线稿和进度

palette按钮名称 `Color 1` 到 `Color 8`，显示相应颜色，唯一选中按钮 aria-pressed=true。drawings目录中按钮名称 `Drawing ID`，显示title，当前项aria-pressed=true。HUD可见 `Drawing: ID`、`Color: HEX`、`Filled: X / Y`，Y是原始白格区域总数，X是当前已涂非白颜色的区域数。

点选颜色只改当前颜色。点击/触摸任意白格或已着色格，将该格所属**整个原始区域**涂为当前颜色，其他区域及全部黑线不变。第一次给白区着色X加1，重涂X不变；同色重涂是无操作。边界、画布外部、工具栏空白不改变图像、进度、选择或历史。

### C3 切图和键盘

选择另一幅图：显示该图白稿，X归0、Y重算，保留当前颜色，清空Undo历史；之后可正常填色。切回之前图也从白稿开始。不保留每图作品。重选当前图是无操作，不能清空作品/历史。

不在对话框时，键盘1–8选对应颜色；ArrowLeft切上一幅、ArrowRight切下一幅，首尾循环；C或c打开清空确认。其他未约定键不改变游戏。只处理非repeat的keydown，按住不连续切图。不要求快捷键在浏览器地址栏生效；在页面非编辑控件、画布获得焦点时均生效。方向键只切图，不触发填色。

### C4 清空确认及阻塞

按钮 `Clear` 打开 role=dialog，名称 `Clear drawing?`，按钮 `Confirm` 和 `Cancel`。打开时图像/进度/历史不变；dialog阻塞画布、调色板、线稿目录、Undo及其快捷键，用户不能从背景产生动作。Escape等价Cancel；Enter不自动确认。连续C不叠加对话框。

Cancel关闭，所有创作状态和历史保留。Confirm将当前图恢复白稿，X=0，保留图和选色并关闭。如果原来有着色，清空作为一个原子可撤销操作；原来已全白，则Confirm不新增历史。关闭后继续创作。对话框外不存在可误触的Confirm/Cancel行为。

### C5 撤销

按钮 `Undo` 撤销最近一次实际改变作品的操作；可用时启用，否则禁用且点击无操作。历史至少保留当前图最近100次有效操作，评测最多100步。每次整区域填色（含重涂为不同色）记一步，确认清空所有区域记一步。Undo恢复该步之前的整幅图和Filled；不撤销当前选色，不改变当前图，不创建新历史。选色、取消清空、边界/外部点击、同色重涂、重选当前图不入历史。清空后Undo必须一次恢复全部旧区域颜色；再Undo能继续撤销清空前的有效操作。切图清空历史，无Redo要求。

### 公开输入

`palette`固定公开示例为 `["#D04040","#30B060","#4050D0","#D0B030","#B040B0","#30B0B0","#D08030","#807060"]`。下表给出公开drawings内容；每个以 `/` 分隔的段就是JSON rows数组的一行，文件提供这些实际数据，不要求应用解析斜线表示法。

| id/title | rows按行 |
| --- | --- |
| house / House | `#########/####.####/###...###/##.....##/#########/#...#...#/#...#...#/#...#...#/#########` |
| boat / Boat | `#########/#...#...#/#...#...#/#...#...#/#########/##.....##/###...###/####.####/#########` |
| flower / Flower | `#########/###...###/###...###/#########/#..#.#..#/#..#.#..#/#########/###...###/#########` |
| window / Window | `#########/#...#...#/#...#...#/#...#...#/#########/#...#...#/#...#...#/#...#...#/#########` |
| kite / Kite | `#########/####.####/###...###/##.....##/#########/##.....##/###...###/####.####/#########` |
| robot / Robot | `#########/#..###..#/#..###..#/#########/###...###/###...###/#########/#..###..#/#########` |
| tree / Tree | `#########/###...###/##.....##/#.......#/#########/####.####/####.####/#########/#########` |
| rocket / Rocket | `#########/####.####/###...###/#########/###...###/###...###/#########/#..###..#/#########` |

### 全部公开操作示例

坐标(r,c)从0起。浏览器点击该格中心，不是调用私有函数。

1. 默认house有3个区域、Filled0/3。选Color2，点击(2,4)，顶部整个区域变绿；左下右下保持白，Filled1/3。再点击同一格无变化。选Color3点(6,2)，左下蓝、顶部绿，Filled2/3。
2. 点击Clear→Cancel，颜色和Filled2/3保留；再次Clear→Confirm，全部白、Filled0/3，当前仍Color3。此示例不执行Undo。
3. ArrowRight进入boat，仍Color3、白稿、Filled0/3；数字1选红，触摸(2,2)，左上区域全红、Filled1/3；ArrowLeft回house，白稿且Undo禁用。
4. 新开页面，给house顶部涂Color2，再Undo，回白稿、Filled0/3，仍Color2。

隐藏输入可更换所有合法栅格、颜色和目录顺序；可含只对角接触、狭窄通道、环形区域、不同N。隐藏操作可交换清空/取消/重涂/Undo/切图顺序，并在移动与桌面视口间切换。所有规则如上；无计时、通关、下载、网络、存档或编辑线稿要求。

## 需求到验收

| 编号 | 输入/真实操作 | 可观察预期 | 边界和兼容性 |
| --- | --- | --- | --- |
| C0 启动 | 不同数据路径/cwd/端口，HTTP和页面就绪，SIGTERM | 入口、时限、只读满足，读到新输入 | 无框架、单文件、__gameTest或Canvas专属要求 |
| C1 线稿与尺寸 | 8图逐一打开，桌面和移动视口，resize已着色图 | 公开边界正确，格心黑白/彩色正确；状态/历史保持且点击正确 | 依据画布region/图元的浏览器边界定位；PNG格心采样RGB各通道±3容差，不比整页图 |
| C2 全区域与拓扑 | 选色点击不规则连通区，检查该区多个远端格及邻区，另测对角接触 | 整区填色、邻区不变、黑线黑；HUD与选色一致 | 隐藏网格由题面4连通定义独立计算，不从应用索取区域答案 |
| C2 重涂与无效输入 | 不同色重涂同区、同色重涂、黑线/画布外/空白工具点击 | 重涂不增加X，无效操作不改变图/HUD/历史 | 通过之后Undo检验历史；不要求具体flood-fill算法 |
| C2 鼠标触摸等价 | 同初态在不同context分别mouse click及touch tap同一格 | 最终全部格色与Filled相同 | 移动touch真实事件，不能用私有输入API替代 |
| C3 目录及键盘 | 每图真实按钮；1–8；左右循环；同图重选；无效键 | 有8主题数据，选色保持，换图白稿/历史清空，同图不清空 | 画布焦点和页面焦点；忽略keydown.repeat；不要求额外全局快捷键 |
| C4 弹窗阻塞 | 已涂色→Clear；尝试背景点击/数字/方向/Undo，再Cancel | 弹窗期间无创作变化，取消后完整恢复可操作 | 背景点击可用真实坐标，不因标准dialog拦截事件而判失败 |
| C4 确认与空清空 | 已涂多区→Confirm；空图再次Confirm | 作品全白，图/选色不变，空清空不增历史 | 弹窗必须真实可见；不把文字提示当阻塞证明 |
| C5 普通撤销 | 多区涂色、重涂、插入无效操作后逐次Undo | 每次恢复最近有效整步，选择不变，最终禁用 | 100步以内，不规定栈结构或快照算法 |
| C5 清空撤销 | 两区不同色→Clear→Confirm→Undo→Undo | 第一次Undo恢复两区原色；第二次撤销清空前最后填色 | **C5.undo_clear_atomic**，保证清空历史和填色历史连续 |
| C0–C5 公共流程 | 执行全部四个公开示例及换数据流程 | 全部可见结果符合，任一必做失败reward0 | 只对公开规则打分，不将上游P2编辑模式带入 |

为兼容不同实现，验收只使用题面要求的名称、角色、颜色和几何映射；不限定class、绘图元素种类、像素缓存或JS结构。画布内容和HUD必须同时正确，不能仅改其中一方。纹理/抗锯齿差异通过远离边界采样及容差处理。

## 半成品

半成品把每次有效填色正确加入Undo栈，但清空时执行 `history=[]`，认为清空等同于新建作品。它能通过全部公开示例：示例2只观察确认清空，示例4只撤销普通填色。隐藏 **C5.undo_clear_atomic** 清空后Undo应恢复两个区域，半成品Undo已禁用或保持白稿，原始reward预期0。这是常见的清空按钮误复用切图重置逻辑的错误。

## 自行取舍及待决定事项

已自行将任务命名为线稿填色、采用数据驱动像素线稿、保留8图8色、选用原P2撤销、增强resize保持状态、取消高层测试API要求。均已标明新增与删减。**没有必须由用户决定的问题。** 若坚持“电路谜题”，应另选有电路规则的来源或另标原创设计，不能把它当本来源原要求。调用次数、最终难度和运行预算待试跑校准。

## 实现与独立 trial 记录

交付入口 `coloring-web`；Agent题面为 [instruction.md](../../tasks/pilot/Game-01/instruction.md)。已先写题面与仅含工具/公开数据的environment，再实现solution与tests；初始镜像不复制solution/tests。Node参考解也支持直接从solution目录启动，页面全部英文。

| 独立trial | 原始reward | 检查通过数 | 评分及日志 |
| --- | --- | --- | --- |
| oracle `oracle-complete` | 1 | 17/17 | [reward](../../runs/pilot-Game-01-checks/oracle-complete/Game-01__JjNo9a4/verifier/reward.txt)、[逐项检查](../../runs/pilot-Game-01-checks/oracle-complete/Game-01__JjNo9a4/verifier/checks.json)、stdout（历史引用未保留，见归档清理清单） |
| nop `nop-complete` | 0 | 0/1 | [reward](../../runs/pilot-Game-01-checks/nop-complete/Game-01__KY5Do3K/verifier/reward.txt)、[逐项检查](../../runs/pilot-Game-01-checks/nop-complete/Game-01__KY5Do3K/verifier/checks.json)、stdout（历史引用未保留，见归档清理清单） |
| partial `partial-complete` | 0 | 15/17 | [reward](../../runs/pilot-Game-01-checks/partial-complete/Game-01__uNtSfMF/verifier/reward.txt)、[逐项检查](../../runs/pilot-Game-01-checks/partial-complete/Game-01__uNtSfMF/verifier/checks.json)、stdout（历史引用未保留，见归档清理清单） |

半成品实际结果：全部公开示例通过；清空后Undo错误禁用，公开输入及隐藏输入上的清空撤销断言均检出。 原始reward为0，非测试环境异常。修改只发生在临时副本 `/var/folders/2l/lggr82yn6gl92txwfqxgmpb40000gn/T/agent-loop-Game-01-partial-6ag13lc5/Game-01`；与正式任务比较，仅 `solution/client.js` 不同。[补丁](../../runs/pilot-Game-01-checks/partial.patch)、[正式文件SHA256](../../runs/pilot-Game-01-checks/task-files.sha256.json)、[结果汇总](../../runs/pilot-Game-01-checks/final-results.json)。

以下为项目根目录下实际执行的最终构建、配置读取与trial命令；早期调试记录保留，以上表格是最终结论：

```bash
docker build --progress=plain -t agent-loop-bench-game-01-preflight tasks/pilot/Game-01/environment
/Users/sigma2331/.local/share/uv/tools/harbor/bin/python -m scripts.run_smoke --config configs/experiments/pilot.yaml --task Game-01 --list
/Users/sigma2331/.local/bin/harbor run -p tasks/pilot/Game-01 -a oracle --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-Game-01-checks --job-name oracle-complete
/Users/sigma2331/.local/bin/harbor run -p tasks/pilot/Game-01 -a nop --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-Game-01-checks --job-name nop-complete
/Users/sigma2331/.local/bin/harbor run -p /var/folders/2l/lggr82yn6gl92txwfqxgmpb40000gn/T/agent-loop-Game-01-partial-6ag13lc5/Game-01 -a oracle --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-Game-01-checks --job-name partial-complete
```

人工查看了页面截图；最终公开流程截图（历史引用未保留，见归档清理清单）。自动验收通过真实Chromium公开界面，截图用于几何/像素证据及诊断，不使用VLM或全页相似度评分。

已运行初始镜像隔离检查（历史引用未保留，见归档清理清单）：`/app`为空，仅约定输入，镜像无应用入口、solution或tests；[镜像ID](../../runs/pilot-Game-01-checks/initial-image-id.txt)。已在一次性容器移除Playwright进行环境故障检查（历史引用未保留，见归档清理清单），得到明确ERROR、退出码2且无伪reward；nop则明确FAIL app_missing并得到0。

验证器覆盖8幅公开线稿及替换拓扑、真实触摸/鼠标、100步历史、同色/无效点击不入历史、模态阻塞、空清空及resize保持状态。公开示例仅断言其明确展示的结果；清空后Undo的完整要求由独立隐藏操作场景检验。

待解决/未验证：没有阻塞实现验收的环境问题；尚未进行真实模型受限调用预算试跑，难度与调用次数仍待校准。Harbor曾提示远端模型价格表获取失败并回退本地表，不影响这批oracle/nop及原始reward。

本机预览参考解（项目根目录运行，打开 http://127.0.0.1:4173，Ctrl+C停止）：

```bash
node tasks/pilot/Game-01/solution/server.cjs --host 127.0.0.1 --port 4173 --data "$PWD/tasks/pilot/Game-01/environment/coloring.json"
```
