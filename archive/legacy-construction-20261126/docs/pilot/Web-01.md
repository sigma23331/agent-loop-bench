# Web-01 社区数据对比网站题卡

> 历史归档，2026-11-26：此路线已停止作为主线；旧配置和脚本不应直接执行。完整轨迹、重复日志与临时题包已清理，部分元数据无损压缩。文中先前的保留/可回放描述为历史状态，当前可用性以归档根目录 README 和 retention-summary.json 为准。

状态：已实现 [Harbor 任务](../../tasks/pilot/Web-01/instruction.md)，已登记 pilot。最终独立 trial 确认 oracle 原始 reward=1（22/22），nop=0，临时半成品=0（20/22）；半成品通过完整公开流程并触发指定 A9 断言。预估 L2 中上，真实模型调用次数与难度校准尚未验证。

## 原题证据与采用结论

**结论：改编。原题属于从零开发网站，不是修改现有社区应用，也没有证据表明 000002 附带专属应用骨架。** 改编保留其交互主线，并把数据、保存语义及浏览器可观察接口明确下来。来源是实际 benchmark 条目，非仅有应用链接的“灵感来源”。

WebGen-Bench 证据固定到提交 `c89e0743438e458d617cebaf7a682e0e66e41049`，按 `id="000002"` 核对，不仅依据文件行号。

| 原题证据 | 核实结果与证据边界 |
| --- | --- |
| [原始条目](https://github.com/mnluzimu/WebGen-Bench/blob/c89e0743438e458d617cebaf7a682e0e66e41049/data/test.jsonl#L2) 的 instruction | 开发基于 Web 的 neighborhood mapping 应用，对比不同地区的人口、经济和犯罪数据；提供交互图表及可定制仪表盘布局；背景 ivory，组件 forest green。没有指定地图服务、地理坐标、数据源、计算公式或框架。 |
| 同条目 ui_instruct | 五项自然语言验收：主页展示三类比较入口；搜索并选择两个社区，人口数据并排对比；修改图表时间范围并更新；交换人口和经济区块，保存并展示布局；核对配色。没有规定拖拽、保存触发条件、刷新后恢复、持久化位置、DOM 选择器或像素级图表格式。 |
| [README](https://github.com/mnluzimu/WebGen-Bench/blob/c89e0743438e458d617cebaf7a682e0e66e41049/README.md) | 项目目标是从零生成交互网站；公开多种生成 baseline 和 UI/外观评测流程。Node、pm2、浏览器及 WebVoyager 是运行/评测工具，不能据此推断所有被测应用使用同一前端模板或固定依赖版本。 |
| README 指向的 [OpenHands 生成入口](https://github.com/mnluzimu/OpenHands-WebGen-Fork/blob/034e7c00556b08fd4930f55461ab9b42e0a063b4/src/test_webgen-bench/test_webgen_bench.py#L61-L101) | 为条目指定 workspace，在通用 OpenHands runtime 中提示创建 TypeScript/HTML/CSS 网站并要求 npm install / npm run dev；此脚本未复制 000002 的专属实现。删除旧目录代码存在，但本轮没有执行它，不将其视为容器已清空的运行证明。 |
| [Bolt 入口](https://github.com/mnluzimu/WebGen-Bench/blob/c89e0743438e458d617cebaf7a682e0e66e41049/src/automatic_bolt_diy/eval_bolt_diy.py) 和 [生成驱动](https://github.com/mnluzimu/WebGen-Bench/blob/c89e0743438e458d617cebaf7a682e0e66e41049/src/automatic_bolt_diy/automatic_web_gen.py) | 从条目读取 instruction 送入 Bolt.diy，下载生成代码。没有在本条目中交付待修复的社区网站；Bolt 的通用模板机制不能等同于本题已有应用。 |
| [UI 评测入口](https://github.com/mnluzimu/WebGen-Bench/blob/c89e0743438e458d617cebaf7a682e0e66e41049/src/ui_test_webgen/ui_eval_with_answer.py)、[结果统计](https://github.com/mnluzimu/WebGen-Bench/blob/c89e0743438e458d617cebaf7a682e0e66e41049/src/ui_test_webgen/compute_acc.py) | 每项 ui_instruct 生成一个浏览器任务；WebVoyager 以 headless 模式交互，最多15次操作，回答 YES/PARTIAL/NO。统计分别计1/0.5/0，另记启动失败。不是固定断言的 Harbor 二值评分。 |
| [外观评测提示](https://github.com/mnluzimu/WebGen-Bench/blob/c89e0743438e458d617cebaf7a682e0e66e41049/src/grade_appearance_webgen/prompt.py) | 根据截图对渲染、内容、布局和美观作1–5分评价。本题保留可客观检查的配色与可用性，不沿用美观主观分。 |

**缺失证据：**公开条目没有 000002 专属起始代码、输入数据、地图资产或依赖锁文件。仓库提供 outputs.zip 作为生成结果归档，本轮未解包，也未运行上游 baseline、其 runtime 或评测器；不能声称核对过其中 000002 的成品/轨迹或复现其原始分数。任务需求、从零生成的设计及通用评测机制已核实；原始实例容器快照及实际运行结果仍待核实。

## 原要求与保留删减新增设计

| 原题已有要求 | 本题保留 | 删减或收窄与理由 | 为独立开发及自动验收新增 |
| --- | --- | --- | --- |
| 地区/社区之间的数据对比 | 两个社区同时比较，搜索后可更换任一侧 | 只比较两侧；不要求在线 GIS、瓦片、地理编码、地图缩放或边界图形。原条目未提供地理数据，这些依赖会增加环境成本 | 离线社区清单、稳定 ID、左右选择与重复选择拒绝规则；社区选择视图代替地理地图 |
| 人口、经济、犯罪三类数据 | 三个面板都显示两社区的月度数据 | 人口取人口数，经济取月度记录中的家庭收入中位数，治安取案件数；不添加教育、年龄结构、预测或风险排名 | 指标字段、单位、整数范围及缺失值语义；不跨月求和人口或平均中位数 |
| 搜索选择社区、并排比较 | 名称/ID 子串搜索，左右栏同时可见 | 不接外部搜索服务，不做模糊拼写纠正 | 搜索只过滤候选，不隐式改变选择；无结果和同社区选择的可见反馈 |
| 图表修改时间范围后更新 | 一个公共月份范围联动三个面板 | 月精度、有限输入数据；不做实时流或任意图表编辑 | 左闭右闭范围、统一月份轴、按月表格和横条图使用同一结果，缺失留空不伪造0 |
| 人口/经济显示交换，布局定制并保存 | 两者换位，治安保持第三；保存后可恢复 | 不要求拖拽、任意网格编辑或多个布局模板 | 显式保存/未保存区分、同 origin 刷新和新页面恢复、保存幂等与浏览器上下文隔离 |
| ivory 背景、forest green 组件 | 页面背景与主保存按钮使用指定颜色 | 不做截图相似度、字体、阴影或美观评分 | 明确 CSS 色值及可见范围，只检与题面对应的元素 |
| 可运行交互网站与自然语言 UI 验收 | 浏览器完成整个流程 | 不绑定上游 Node/框架模板、pm2 或 WebVoyager 判定 | 最小启动协议、输入 schema、可访问名称、超时、确定数据、浏览器黑盒二值验收 |

以上精确 schema、横条图、明确保存机制和错误行为都是新增设计。原题没有明确要求刷新持久化，但保存后的恢复是本题对“布局保存”的具体定义。**只持久化布局**；没有把数据筛选、社区选择或搜索词也加入保存范围。

## 难度探索与推荐范围

原题有两条真实依赖：社区选择和时间范围共同决定三个图表及比较数据；布局变化决定后续保存与恢复结果。推荐版本把两条依赖合并：换位、保存、筛选和刷新以不同顺序操作时，数据与面板身份不能错配，未保存布局不能覆盖已保存布局。

| 版本或加深方向 | 可以考查什么及公开验收方式 | 预估与选择 |
| --- | --- | --- |
| 基础对比页 | 下拉选择两个社区，显示静态三类数字；浏览器读取结果 | L1。常见 dashboard 模板可以快速完成，缺少时间与状态依赖；不推荐。 |
| 推荐版本 | 搜索/选择与月份范围联动三面板；缺失数据一致；交换面板后数据不串位；显式保存与恢复 | L2 中上。通过换社区、改范围、换位、保存、未保存修改和刷新组合检验；所有规则一次给定，可在一次工程交付中完成。 |
| 同一核心的进一步加深 | 多个命名布局分别保存/加载；加载后仍使用当前社区与时间范围，删除/覆盖一个布局不影响另一个 | L2 上沿。可经浏览器检验多份持久状态、作用域和加载后的视图重算；但原题只要求一次布局交换和保存，多模板管理会增加新产品规则，本轮不采用。 |
| 数据导入后布局迁移 | 保存包含指标身份的布局，替换数据集/指标，再恢复并处理缺失字段 | 可能更复杂，但引入原题没有的导入、版本兼容及迁移协议；需额外生命周期设计，本轮不采用。 |
| 阶段式需求演进 | 先交付网站，再下发新指标/新布局规则并要求旧状态兼容和修复 | 可以构成 L3，但依赖分阶段发题、产物保留和阶段评分；现有静态 Harbor 单题不直接表达。不能因 localStorage 跨刷新存在就标 L3。 |

保留横条图而不要求任意图表类型，是为使数值与可见图元能同时稳定观察；加入地图瓦片、真实公共数据或主观视觉评判不会增加同等清晰的工程依赖。推荐版本不要求下载地图或图表资源，环境成本接近 Web 烟雾题。

**强模型快速完成风险：**HTML/SVG、状态对象和 localStorage 都是常见模板，强模型有可能在少量调用内完成。真正区别在于共享筛选、缺失与0的区别、换位后按指标身份更新、草稿/已保存布局分离。隐藏用例换社区 ID、名称、数值、月份、缺失位置和操作顺序，可检测写死样例。任务本身复杂度为 L2，操作阶段有状态依赖但无需求演进；调用次数及最终难度须经真实试跑校准，不能从 oracle 分数推断。

## Harbor 初始环境与评分计划

已阅读最接近的 Web 烟雾题题面（历史引用未保留，见归档清理清单）、task.toml、Dockerfile、server.cjs、tests/test.sh 和 Chromium 检查脚本，以及 smoke 配置（历史引用未保留，见归档清理清单）、[pilot 配置](../../configs/experiments/pilot.yaml)、runner（历史引用未保留，见归档清理清单） 与 README（历史引用未保留，见归档清理清单）。烟雾题修改现有便签应用，通过 Playwright 检查保存/未保存/覆盖后的刷新行为。本题复用浏览器与评分路径，但初始环境没有应用实现。

实现目录为 `tasks/pilot/Web-01/{instruction.md,task.toml,environment/,solution/,tests/}`，ID 按本题指定大小写保留为 Web-01。初始 `/app` 为空；沿用 Node 22/npm、系统 Chromium、Playwright Core 1.65.1、Noto CJK 中文字体和现有 harness 工具。Playwright 是可用浏览器工具，镜像不含测试脚本。仅提供下文 `/fixtures/neighborhoods.json` 输入，不预装应用、数据服务、地图资产、参考解或隐藏输出；没有必需的前端第三方依赖。

参考解只在 oracle 阶段进入；隐藏输入、操作和期望只在 verifier 阶段进入。已登记现有 Claude Code/deepseek-flash/B=8，runner --list 可读取。采用1 CPU、2G、agent 120秒、verifier 300秒、构建1800秒；保留 Chromium 首次构建可能较慢的环境预算。

验证器通过启动 CLI 和页面公开入口验收；全部必做行为通过才写 `/logs/verifier/reward.txt` 为1，否则0。每项失败日志标 A1–A12，附操作、预期/实际、截图和浏览器控制台记录。区分 `FAIL app_missing`、启动失败、UI 超时和行为错误；Chromium 自检、端口探针或验证器数据构造失败报告 `ERROR verifier_environment`，不伪造成有效0分。不得用外网、随机在线数据、源码导入、localStorage 私有键或框架状态进行评分。

## 推荐 Agent 可见题面

### 目标与交付入口

从零开发一个离线社区数据对比网站。用户搜索并选择左右两个社区，按月份比较人口、家庭收入中位数和案件数，调整图表时间范围，交换人口/经济面板，并显式保存布局供刷新后恢复。不需要地理地图、账户、外部 API 或数据库。

容器提供 Node 22/npm、Chromium、Playwright Core 1.65.1 和 Noto CJK 中文字体，没有应用实现。可以用原生前端或自选框架；交付后不需要额外安装、构建或人工初始化，运行时不能依赖外部网络。

交付可执行 `/app/neighborhood-web` 及必要文件，从任意 cwd 启动前台服务：

```sh
/app/neighborhood-web --host 127.0.0.1 --port 4173 --data /fixtures/neighborhoods.json
```

评分可更换1024–65535内的可用端口及绝对数据文件路径，路径可含空格/Unicode；host 只测127.0.0.1。启动5秒内 `GET /` 返回200，浏览器打开后5秒内出现可操作页面；每次用户操作2秒内反映到页面，刷新或同 origin 新页面5秒内恢复。单个 HTTP 请求最多2秒，收到 SIGTERM 后3秒内退出。不要求 Node IPC、固定开发服务器、固定应用 API、SSR 或指定存储格式。

输入在启动前准备，只需支持合法 schema；同次服务运行不变，不测试坏 JSON、进程崩溃恢复或多客户端同时写布局。不得改写输入文件。隐藏用例可为新服务换一份合法数据；不能只返回公开样例常量。

### 输入数据和初始页面

数据结构如下，公开样例文件完整内容为：

```json
{
  "months": ["2026-01", "2026-02", "2026-03"],
  "neighborhoods": [
    {"id":"cedar","name":"Cedar Grove","series":[
      {"month":"2026-01","population":1000,"median_income":30000,"crime_count":2},
      {"month":"2026-02","population":1100,"median_income":32000,"crime_count":0},
      {"month":"2026-03","population":1200,"median_income":null,"crime_count":3}
    ]},
    {"id":"river","name":"River Bend","series":[
      {"month":"2026-01","population":800,"median_income":28000,"crime_count":1},
      {"month":"2026-03","population":900,"median_income":29000,"crime_count":2}
    ]},
    {"id":"summit","name":"Summit Park","series":[
      {"month":"2026-01","population":600,"median_income":40000,"crime_count":4},
      {"month":"2026-02","population":650,"median_income":41000,"crime_count":5},
      {"month":"2026-03","population":700,"median_income":42000,"crime_count":6}
    ]}
  ]
}
```

输入边界：

- months 为1–12个不同的 `YYYY-MM`，年份2000–2099，真实月份；输入数组不一定有序，月份可以不连续。页面按升序使用该列表，不凭空补出未列入 months 的月份。
- neighborhoods 为2–8个社区。id 唯一，满足 `[a-z][a-z0-9_-]{0,15}`；name 为1–40个 Unicode 字符、不含控制字符和首尾空白，名称也唯一。社区数组可以任意排列。
- series 为0到 months 长度条记录，month 必须来自 months，同一社区无重复 month；顺序任意。三个指标字段均存在，值为0–1,000,000,000的整数或 null。0是有效值；null 表示该指标缺失；整条月份记录缺失表示三个指标都缺失。
- 三个指标标签/字段/单位分别是：人口/population/人，经济/median_income/元，治安/crime_count/件。收入是各月输入的中位数，不要求再次计算中位数，也不对跨月指标求和或平均。

全新浏览器上下文默认左、右分别为按 id ASCII 升序的前两个社区，开始/结束月份分别为最早/最晚月份。默认面板从上到下为人口、经济、治安。若已有本应用保存的布局，只恢复布局，其余仍用上述默认值；无需兼容外部改写或损坏存储。

### 社区搜索与选择

提供两个 textbox，可访问名称分别为“搜索左侧社区”和“搜索右侧社区”。对应候选列表使用可访问名称“左侧社区候选”“右侧社区候选”的 region。每个结果是按钮，可访问名称严格为 `name (id)`，例如 `Cedar Grove (cedar)`；分组后可定位同名候选按钮，不需要 testid 或 CSS 类。

查询去掉首尾空白，对 name 或 id 作子串匹配，ASCII 大小写不敏感，非 ASCII 字符按原样匹配；空查询展示全部候选，按 id 升序。查询没有结果时相应 region 显示“无匹配社区”。改变搜索词本身不能改变已选社区、月份范围或布局；已选社区被查询过滤掉也仍然有效。

点击结果将该侧切换到目标社区，并更新三个面板的全部表头、图例、数据和图元。若目标就是另一侧当前社区，保持原来两侧及全部数据不变，并显示 role=alert 的“请选择不同社区”；下一次成功选择后清除该提示。重复选择本侧已有社区允许，结果保持一致。点击后是否清空搜索词自由，评分不依赖这一点。

### 公共时间范围和三面板联动

提供可访问名称“开始月份”“结束月份”的两个 combobox，选项为 months 升序，显示/值为 `YYYY-MM`。它们可以是原生 select 或具备等价可操作语义的组件；选择后立即更新，不要求另设提交按钮。

范围包含开始和结束月份，只展示 months 中处于该范围的月份。每次选择一个边界后，若开始晚于结束，视为一次非法操作：保留此前生效的范围和结果，显示 role=alert 的“开始月份不能晚于结束月份”；两个控件恢复为此前有效值。下一次有效边界操作后清除该错误。开始等于结束合法，只显示一个月。

三个面板分别为可访问名称“人口”“经济”“治安”的 region，各有同名可见标题；为便于明确布局顺序，三个面板单列从上到下展示，允许页面纵向滚动。每个面板包含该指标的横条图和 table，表格可访问名称分别为“人口对比数据”“经济对比数据”“治安对比数据”。

每张表的三列表头依次为“月份”、左侧 `name (id)`、右侧 `name (id)`；每行对应一个范围内月份，升序。数值单元格用未分组的十进制整数显示，不加货币符号或单位；缺失值显示字符 `—`（U+2014）。单位显示在面板标题附近即可。两边都有缺失也必须保留月份行；0显示为0，不能当作缺失。三张表及图表必须来自同一社区选择与同一生效范围。

### 可观察的横条图

每个面板实际绘制横条图：按月份升序展示两社区的数据；图例可见左右社区的 `name (id)`，文字须能经页面可访问文本读取；Canvas 可配套 HTML/SVG 文本图例，不要求特定容器。同一面板当前范围内两社区的全部正数共用线性比例尺，0为共同起点；最大正数对应该图表当前最大条长，条长与数值成比例。三个指标各自缩放，不要求跨面板共用比例。

为让不同实现可通过公开浏览器入口检查，每根**正数**条具有 role=img，可访问名称严格为 `YYYY-MM id VALUE`，例如 `2026-01 cedar 1000`；这些名称在各自面板内唯一。可访问图元的边界必须对应可见条形本体，不能用覆盖整图的容器或隐藏文本代理。允许 HTML、SVG 或其他实现；使用 Canvas 时也须提供与实际图元对应、可定位且边界一致的可访问元素。

最大正数条在1280px宽视口下至少120 CSS px宽；各条可见高度至少4 CSS px。评分以最大条宽 W 归一化：每根条宽应为 `W × value / max_positive`，允许 `2 CSS px + 5% × W` 的绘图误差；不要求固定像素、字体或确切条高。相同正数须等长。图表内0和缺失值不画正长度条，只通过表格区分；无需给它们设置 role=img。全为0或缺失时，显示“无正值”，不画伪造条形。

切换社区或月份范围后，不得残留旧社区、旧月份的条、图例或表格行。这里不要求 hover、动画、图表库或固定 DOM 层级；可访问名称、可见图元及数值才是验收接口。

### 布局草稿与保存

提供按钮“交换人口与经济”“保存布局”。点击交换按钮仅交换人口/经济面板的完整位置，治安始终第三；每次点击切换一次。标题、图表、表格及其后续更新必须跟随指标身份，不得只交换标题或错配数据。交换和保存均不得改变当前左右社区或月份范围。

“保存布局”明确提交当前面板顺序。保存成功后显示 role=status 的“布局已保存”；交换导致草稿顺序与已保存顺序不同时显示“布局未保存”；换回已保存顺序后显示“布局已保存”。全新上下文把默认顺序视为初始已保存布局。重复保存同一布局幂等。

浏览器同 origin 刷新，以及同一浏览器上下文新开页面，恢复**最后一次点击保存**的顺序；未保存换位不得覆盖已保存布局。新的独立浏览器上下文使用默认顺序。只要求单个页面顺序操作，不要求两个已打开页面实时同步。存储实现自由，评分不读取私有 storage key。

刷新后左右社区、范围和搜索词回到默认值，只有已保存布局恢复；页面当前不刷新时的搜索、筛选或社区切换不得隐式保存布局，也不得丢失未保存草稿。布局保存不应写入输入文件。

### 配色与可用性

页面主要背景为 ivory，即 `#fffff0`；至少覆盖 body 的页面底色。“保存布局”可见按钮背景为 forest green，即 `#228b22`，文字须可读。其他图表系列可使用不同颜色，但必须有明确社区图例；不要求全部组件统一色块。评分不检查美观、像素级截图相似度或指定字体。

在1280×900、deviceScaleFactor=1 的 Chromium 中，所有控件、表格与图表能通过正常纵向滚动操作，不被遮罩挡住或互相覆盖，不依赖鼠标拖拽才能完成必做流程。按钮、textbox、combobox、table、region、img、status 和 alert 使用原生语义或等价 ARIA；可访问名称按上文用于用户和浏览器定位。未规定的 CSS、框架、API、存储键和页面路由自由，不需要移动端专项适配。

### 公开操作示例

使用上文公开数据，在全新浏览器上下文打开 `/`：

1. 初始 cedar 对 river，范围2026-01至2026-03；人口表三行分别为1000/800、1100/—、1200/900。经济2026-03为—/29000，治安2026-02为0/—。三个面板按人口、经济、治安排列。
2. 在“搜索右侧社区”输入 `SUM`，候选只剩 `Summit Park (summit)`；点击后右侧换为 summit，其他控件状态不变。
3. 将开始月份改为2026-02，结束仍为2026-03。三张表都只剩两行；人口为1100/650、1200/700，经济为32000/41000、—/42000，治安为0/5、3/6。
4. 此时人口最大正数为1200，四条的相对长度按1100:650:1200:700；经济按32000:41000:42000绘制三条，治安按5:3:6绘制三条，0不画正长度条。
5. 点击“交换人口与经济”，变为经济、人口、治安，筛选和数据不变；点击“保存布局”，看到“布局已保存”。刷新后仍为经济、人口、治安，但社区回到cedar/river，范围回到完整三个月，搜索为空。

隐藏用例会更换合法输入及操作顺序，覆盖单月份、0、null、整月缺失、无搜索结果、非法范围、未保存刷新、重复保存和新浏览器上下文。所有规则均已公开；不要求外部数据或题面未列出的业务功能。

## 需求到验收

下表已落实为验证器的22个场景检查，覆盖 A1–A12。通过浏览器可访问界面、可见几何/样式和启动 HTTP 观察，不读取应用内部状态；一个场景包含多次操作和多项数据/图元断言。

| ID与需求 | 输入或操作步骤 | 可观察预期 | 边界及避免误拒绝 |
| --- | --- | --- | --- |
| A1 启动和真实输入 | 任意 cwd、含空格/中文的新数据路径、不同可用端口启动；HTTP探测并打开页面；末尾SIGTERM | 启动/页面就绪符合时限，GET /为200；默认社区按ID排序，范围按月份排序；正常退出，输入文件不变 | 无固定IPC、框架、API或构建器假设；隐藏数据启动前准备，不热替换 |
| A2 默认数据与缺失 | 乱序社区/series/months，单月份、两社区和空series；部分null与0 | 三面板同一月份轴、正确表头和值；null/缺行是—，0保留；不添加未列出的中间月份 | 比较表格结构/单元格文本，不匹配整个页面HTML；允许文本节点分割和任意CSS布局实现 |
| A3 搜索语义 | 分别搜索名称/ID中间子串、ASCII混合大小写、首尾空格、中文；搜索无结果后清空 | 各侧候选按ID排序，无结果显示指定文本；搜索不改变有效社区或结果 | 候选按钮按region作用域定位；不约束点击后搜索词是否清空 |
| A4 社区切换与重复拒绝 | 左右分别换社区；选择另一侧已有社区，再选择合法社区；选本侧当前社区 | 非法重复选择给alert并保留原状态；合法选择后三表、图例、条形全更新并清除提示 | 可在同一数据中多次往返；不要求输入框等于已选名称，数据表头标识选择 |
| A5 时间范围与错误恢复 | 改两边界、单月、起始晚于结束，再恢复有效值；月份列表有间隔 | 三表/三图同步；包含边界；非法操作回退控件与结果并给alert，有效操作后清除 | 每次边界动作后等待2秒内稳定；不通过内部状态或固定日期控件实现定位 |
| A6 真实图表与尺度 | 最大值不在首行；相等值、0、null、全无正值；先读表，再读每个可访问图元可见边界 | 正数条数量、名称和值对应；宽度比例和最低可见尺寸正确；全无正值有提示，0/缺失无伪条 | 允许HTML/SVG/Canvas等价图元；按公开误差和比例，不检查path字符串、固定颜色/像素位置或截图相似度 |
| A7 联动及旧数据清理 | 保持范围切换社区，再保持社区缩范围，随后扩大；重复不同顺序 | 三面板表头/月份/数值/图例/图元均一致，已排除条和旧行不残留 | 可滚动至各面板检查，不强求首屏展示全数据；用新数据防止固定条形图通过 |
| A8 完整面板换位 | 设非默认社区/范围，交换两次；在交换状态再次改社区和范围 | 视觉与可访问顺序同步换位；治安第三；各指标内容、单位和后续重算正确，筛选不丢失 | 仅三个指定region的视觉和阅读顺序，不比较内部组件树；不要求拖拽 |
| A9 显式保存与草稿恢复 | 默认→交换→保存→再交换但不保存→刷新；另测未保存交换后筛选再刷新 | 恢复已保存经济/人口/治安顺序；未保存草稿和筛选不能隐式覆盖保存；状态提示正确 | **指定断言 A9.unsaved_layout_not_committed**；只从刷新后的region顺序判断，不读localStorage |
| A10 保存幂等与隔离 | 保存同一布局两次；同上下文新页；全新上下文；保存另一顺序后再新页 | 同上下文恢复最后显式保存；独立上下文默认；搜索/社区/范围刷新后默认；保存不改当前数据 | 不要求服务进程重启、端口迁移或已打开页面实时同步；浏览器origin保持一致 |
| A11 配色和可操作性 | 在1280×900检查body与保存按钮计算样式；滚动操作所有指定控件与面板 | ivory/forest green相应RGB；无必做流程被遮挡，文本可见可读，图表和表格不互相覆盖 | 检查指定元素，不做整页美观/VLM判分、不要求无控制台警告；失败截图只作证据 |
| A12 完整公开流程与通用数据 | 走完整公开示例；另用不同ID/Unicode名称、1和12个月、8社区、较大整数执行选择→筛选→交换→保存→刷新 | 完整流程成立，所有数值来自输入；保存后重建视图时布局和指标身份一致 | 隐藏输入只按公开schema变化，不加入认证、GIS、响应式专项或后台持久数据库要求 |

验证器先用自带小页面检查 Chromium/Playwright、原生控件、自定义 ARIA combobox/table 和 SVG 可访问图元，再启动被测应用；同时自检 Noto CJK 字体与本地 HTTP。端口、进程、HTTP、页面就绪和每个操作均设独立超时；首次应用超时后终止并回收进程，不重复耗尽总预算。数据与操作固定；每个隔离场景使用新浏览器上下文。图表几何测量前将相应面板滚入视口，等待2秒内最终状态，不依赖动画中间帧。保存/布局场景保持同origin，隔离场景用独立context，不把换端口后无法读旧localStorage误判为失败。

可访问控件可为原生HTML或自定义ARIA；验证器按公开角色和操作语义定位，而不是只接受某个框架、特定class、原生select专属调用、SVG rect或应用私有对象。表格解析应按行列抽取可见文本；图元读取可见边界，必要时保留截图作人工审查证据。

## 半成品与检出方式

**半成品：每次点击“交换人口与经济”就把新顺序写入持久存储；“保存布局”按钮只负责显示成功提示。** 搜索、过滤、图表和其他行为正确，当前页面的未保存提示仍按内存中最后显式保存的顺序计算。这是常见的把组件状态自动同步到 localStorage、却没有分离持久草稿与已提交状态的错误。

它能通过全部公开操作示例：公开流程在换位后立即点击保存，自动写入和显式提交得到相同的结果，刷新也看似正常。

隐藏 A9 在同一新浏览器上下文依次操作：

1. 默认人口、经济、治安；交换并保存，得到已保存经济、人口、治安。
2. 再交换一次，当前草稿变成人口、经济、治安，显示布局未保存；不点击保存。
3. 刷新。正确结果必须为经济、人口、治安，半成品却恢复人口、经济、治安。

由 `A9.unsaved_layout_not_committed` 检出，**预期原始 reward=0**。隐藏用例只改变公开操作的顺序，没有新增规则。已在临时任务副本加入一行换位时自动写 localStorage 的代码，其余任务文件与正式版本完全相同。最终 trial 验证公开流程通过，A9.unsaved_layout_not_committed 及 A9.filters_do_not_commit_or_discard_draft 失败，原始 reward=0；正式参考解未被修改。

## 仍需决定的问题

没有阻塞设计的问题。已自行决定：改编而非直接照搬；离线社区选择代替地理地图；三类月度原始指标；带表格的可访问横条图；两面板交换；只显式持久化布局；保留客观配色并删除主观外观评分。预估 L2 中上，实际调用预算是否需要调整、难度是否成立，留待模型试跑记录。本轮已完成 Harbor 正负对照，真实模型试跑及调用次数尚未验证。

## 实际执行命令与日志

以下命令从项目根目录执行。最终结果以 `*-complete` 三个独立 trial 为准。

```sh
docker build --progress=plain -t agent-loop-bench-web-01-preflight tasks/pilot/Web-01/environment
node --check tasks/pilot/Web-01/tests/check.cjs
node --check tasks/pilot/Web-01/environment/install-font.cjs
node --check tasks/pilot/Web-01/solution/server.cjs
node --check tasks/pilot/Web-01/solution/client.js
bash -n tasks/pilot/Web-01/solution/solve.sh tasks/pilot/Web-01/tests/test.sh
/Users/sigma2331/.local/share/uv/tools/harbor/bin/python -m scripts.run_smoke --config configs/experiments/pilot.yaml --task Web-01 --list
/Users/sigma2331/.local/bin/harbor run -p tasks/pilot/Web-01 -a oracle --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-Web-01-checks --job-name oracle-complete
/Users/sigma2331/.local/bin/harbor run -p tasks/pilot/Web-01 -a nop --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-Web-01-checks --job-name nop-complete
/Users/sigma2331/.local/bin/harbor run -p /var/folders/2l/lggr82yn6gl92txwfqxgmpb40000gn/T/agent-loop-Web-01-partial-q24sewlm/Web-01 -a oracle --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-Web-01-checks --job-name partial-complete
```

| 最终 trial | 原始 reward | 实际行为结果 | 评分和日志 |
| --- | --- | --- | --- |
| oracle | 1 | 22/22，通过完整公开流程及隐藏场景 | [reward](../../runs/pilot-Web-01-checks/oracle-complete/Web-01__WEJMBth/verifier/reward.txt)、断言日志（历史引用未保留，见归档清理清单）、[逐项检查](../../runs/pilot-Web-01-checks/oracle-complete/Web-01__WEJMBth/verifier/checks.json)、[操作与控制台](../../runs/pilot-Web-01-checks/oracle-complete/Web-01__WEJMBth/verifier/browser-events.json) |
| nop | 0 | app_missing，缺少 /app/neighborhood-web | [reward](../../runs/pilot-Web-01-checks/nop-complete/Web-01__mTx7zyQ/verifier/reward.txt)、断言日志（历史引用未保留，见归档清理清单）、[逐项检查](../../runs/pilot-Web-01-checks/nop-complete/Web-01__mTx7zyQ/verifier/checks.json)、[操作与控制台](../../runs/pilot-Web-01-checks/nop-complete/Web-01__mTx7zyQ/verifier/browser-events.json) |
| 临时半成品 | 0 | 20/22，公开流程通过，两项 A9 未保存布局规则失败 | [reward](../../runs/pilot-Web-01-checks/partial-complete/Web-01__Vx7CxjP/verifier/reward.txt)、断言日志（历史引用未保留，见归档清理清单）、[逐项检查](../../runs/pilot-Web-01-checks/partial-complete/Web-01__Vx7CxjP/verifier/checks.json)、[操作与控制台](../../runs/pilot-Web-01-checks/partial-complete/Web-01__Vx7CxjP/verifier/browser-events.json) |

三个最终 trial 均无 Harbor exception。每个 verifier 目录还保存各数据集的应用 stdout/stderr；半成品失败截图为该目录的 failure-编号.png。最终公开流程截图（历史引用未保留，见归档清理清单）与隐藏数据截图（历史引用未保留，见归档清理清单）已实际查看，中文可读、图表与表格可见、面板无重叠；半成品公开流程截图（历史引用未保留，见归档清理清单）记录其通过公开流程后的状态。

[临时副本路径](../../runs/pilot-Web-01-checks/partial-task-path.txt)、[唯一缺陷补丁](../../runs/pilot-Web-01-checks/partial.patch)及[最终任务文件 SHA256](../../runs/pilot-Web-01-checks/task-files.sha256.json)已保存。临时副本文件比较确认只有 solution/client.js 的预定一行差异，未改动正式任务。

### 初始环境检查与已解决问题

执行 `docker run --rm --pull=never agent-loop-bench-web-01-preflight node -e` 形式的文件系统/字体断言，确认 /app 为空，只有 /fixtures/neighborhoods.json 公开输入，无 /solution、/tests、字体安装脚本或 deb 临时文件残留，Playwright Core 为1.65.1，字体家族匹配 Noto Sans CJK SC。字体安装脚本只在镜像构建阶段使用，完成后删除。

首次截图发现烟雾基础镜像没有中文字形，已补装 Noto CJK；同时明确图例须有可访问的可见文字，Canvas 可配套 HTML/SVG 图例，避免验证器假定图表库或内部容器。字体包固定为 Debian bookworm 的 1:20220127+repack1-1，正常 TLS 下载、按官方 SHA256 校验；本机代理使大包完整传输中断，最终改为分段下载，构建成功。没有关闭证书验证。

保留的早期 oracle/oracle-final、nop、partial 为字体修复前调试记录；`*-verified` 三次因字体探针误用了泛化语言标签 zh 而报告 ERROR verifier_environment，没有有效 reward，未当作应用0分。已确认字体存在，探针改为实际可匹配的 Noto Sans CJK SC:lang=zh-cn 后，最终 `*-complete` 三次完整验证通过。

没有待解决的环境问题或未完成的指定对照。真实模型试跑、调用预算校准和不同被测模型的成功率仍未验证。
