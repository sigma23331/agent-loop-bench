# Web-02 监管政策浏览与筛选网站题卡

> 历史归档，2026-11-26：此路线已停止作为主线；旧配置和脚本不应直接执行。完整轨迹、重复日志与临时题包已清理，部分元数据无损压缩。文中先前的保留/可回放描述为历史状态，当前可用性以归档根目录 README 和 retention-summary.json 为准。

状态：已实现 [Harbor任务](../../tasks/pilot/Web-02/instruction.md)，已登记pilot。独立trial确认 oracle原始reward=1（15/15），nop=0，临时半成品=0；半成品通过全部公开示例并触发指定断言。预估难度保留，真实模型调用次数与校准尚未验证。

决定：**改编；原题属于从零开发。已核实的生成入口没有复制000005专属应用；原始实例容器快照仍未核实。**

## 原题证据及起始状态

按 `id=000005` 核对 [WebGen-Bench 原始条目](https://github.com/mnluzimu/WebGen-Bench/blob/c89e0743438e458d617cebaf7a682e0e66e41049/data/test.jsonl#L5)，固定提交 `c89e0743438e458d617cebaf7a682e0e66e41049`，不是仅凭行号或项目名称。原文要求 regulatory-policy dashboard，浏览和分析政策、查看相关数据与图表、筛选和排序；背景 lavender，UI indigo。

同条目的七项 `ui_instruct` 分别验收：选择政策后展示对应图表；按政策类型、日期、相关度等筛选；按日期、名称、相关度排序；在 overview、related data、visualizations 间导航并指示当前区块；首条政策详情清楚相关；搜索政策；规定配色。

[README](https://github.com/mnluzimu/WebGen-Bench/blob/c89e0743438e458d617cebaf7a682e0e66e41049/README.md) 提供网站生成 baseline 和评测流程。其链接的 [OpenHands 生成脚本](https://github.com/mnluzimu/OpenHands-WebGen-Fork/blob/034e7c00556b08fd4930f55461ab9b42e0a063b4/src/test_webgen-bench/test_webgen_bench.py) 为条目创建 workspace，向 agent 下发创建 TypeScript/HTML/CSS 网站及 npm install / npm run dev 的请求，没有复制 000005 专属实现。这支持“从零生成”的任务分类，不是修改已有政策网站；通用 runtime 不等于空运行时。

[上游 UI 验收](https://github.com/mnluzimu/WebGen-Bench/blob/c89e0743438e458d617cebaf7a682e0e66e41049/src/ui_test_webgen/ui_eval_with_answer.py) 将自然语言操作交给无头浏览器 agent，最多15步，回答 YES/PARTIAL/NO；[统计脚本](https://github.com/mnluzimu/WebGen-Bench/blob/c89e0743438e458d617cebaf7a682e0e66e41049/src/ui_test_webgen/compute_acc.py) 对应1/0.5/0。不是本题将使用的确定性断言。

证据缺口：未提供 000005 专属起始源码、政策数据、指标公式、数据服务或依赖锁文件；没有运行上游生成器、容器和评测器，也未核验归档成品。因此原始实例的实际容器内容与运行成绩待核实。已定位到真实题面和已有验收，不属于只有应用链接的“灵感来源”。

## 保留 删减与新增

| 原题已有要求 | 本题保留 | 删减或收窄及理由 | 新增约定及理由 |
| --- | --- | --- | --- |
| 浏览、分析监管政策 | 政策列表、选择与完整详情 | 离线目录，不连接真实监管网站；来源没给在线接口 | JSON 输入和稳定 ID；使隐藏数据可替换 |
| 类型、日期、相关度筛选；关键词搜索 | 所有条件可组合，立即更新列表 | 日期固定为发布日期，相关度固定为输入分值；原文未定义算法 | AND 语义、包含边界、搜索字段、非法区间恢复；防止验收猜业务规则 |
| 按日期、名称、相关度排序 | 三种排序及确定的同值顺序 | 每种只要求一个方向，足够覆盖排序机制 | ID 次序作最终 tie-break；跨实现结果一致 |
| overview / related data / visualizations 导航 | 同一政策的三个英文页签 | 不要求多路由或独立页面 URL | 选择、筛选、页签之间的状态保持和失效回退 |
| 对应政策数据及图表 | 月度检查数、合规数、合规率、汇总和柱形图 | 原题没有具体指标；不假装这些指标来自原题 | 数值 schema、加权汇总、0与缺失区分；形成可检验的数据分析流程 |
| 清晰的政策内容 | 展示输入标题、类型、日期、相关度、摘要、正文 | 不评价法律内容质量，不生成政策解释 | 英文数据和文本完整展示；不截断有效内容、不把输入当 HTML 执行 |
| lavender / indigo | 背景及主要控件配色 | 不做主观美观或截图相似度评分 | 固定两个 CSS 色值，仅核验实际可见元素 |
| 可运行网站 | 从零交付可启动应用 | 不绑定上游框架、单页结构或 npm 工作流 | 启动入口、时限、ARIA 名称和数据路径；供 Harbor 黑盒验收 |

选择“改编”而非直接搬运：虽然原题从零开发，但缺少能够独立自动验收的数据和分析规则。下文的检查数量、公式、精确交互语义都是本题设计，不能标成上游原要求。

## 难度上限与推荐范围

核心依赖是“列表条件决定有效政策集合 → 排序决定顺序和回退选择 → 同一选择决定三个页签的内容 → 明细决定汇总和图表”。推荐版要求这些结果一致，复杂度预估 **L2 下沿**：涉及数据读取、组合查询、选择生命周期、分析计算和视图同步，但规模小、规则一次给齐，强模型可用常见 dashboard 模板快速搭起主体。

更轻版本仅做搜索列表及静态详情，属于 L1。可加深为“选择多个政策，合并不同月份的检查数据并生成比较视图”，它会考查筛选后比较集合的有效性、月份对齐和共同分母，能通过页面选取/取消及读表验收，预估 L2 中段。暂不采用：原题未要求跨政策汇总，且本题已有足够完整的单政策流程。

另一个方向是收藏筛选并恢复、替换目录后迁移收藏。能考查持久状态与数据版本一致性，但新增产品协议较多；增加持久化不自动成为 L3。在线抓取、自然语言政策解释和主观图表质量会增加不稳定性，本轮不选。静态题面没有后续阶段下发或需求演进，不标 L3。

任务本身的复杂度与操作依赖分开记录：多视图有状态联动，开发阶段没有需求变化。隐藏输入换 ID、文字、分值、发布日期、月份和分母，换操作顺序；可检出硬编码公开数据。实际模型调用次数和等级留待试跑，不能用断言数量估难度。

## Harbor 环境与验收实现

已阅读 Web 烟雾题（历史引用未保留，见归档清理清单）、其 Dockerfile、task.toml、test.sh、Chromium 检查脚本，以及 [Web-01](../../tasks/pilot/Web-01/instruction.md)、smoke 配置（历史引用未保留，见归档清理清单）、[pilot 配置](../../configs/experiments/pilot.yaml) 和 runner（历史引用未保留，见归档清理清单）。烟雾题是现有便签修复，本题复用运行/浏览器/评分方式，起始没有应用。

实现目录 `tasks/pilot/Web-02/`，沿用 `instruction.md/task.toml/environment/solution/tests`。以本卡 ID `Web-02` 为准。初始 `/app` 为空，仅 Node 22/npm、Chromium、Playwright Core 1.65.1、harness 工具和下文公开 JSON；运行时不需网络、数据库、API 密钥、字体下载或第三方前端库。参考解不入初始镜像；隐藏输入及期望仅在 verifier 阶段进入。

使用 Playwright 真实操作控件和页签，HTTP 检查启动，读取公开表格、可访问名称与图元可见边界；不读私有 JS、localStorage、框架状态或固定 CSS class。全必做行为通过才写 `/logs/verifier/reward.txt=1`，否则0。每条失败写 W 编号、操作、预期/实际和截图；应用缺失写 `FAIL app_missing`，Chromium/自检/验证器故障写 `ERROR verifier_environment`，后者不伪装为业务失败。测试确定输入，不依赖当前日期，进程、HTTP、就绪与操作均超时；建议 verifier 300秒、1CPU/2G。已实现参考解与验证器，并在pilot登记；实际trial见文末。

## Agent 可见题面

以下内容可独立下发。题面中文，网页所有控件、状态和示例数据使用英文。

### 交付和启动

从零开发一个离线监管政策 dashboard。在 `/app` 创建可执行入口 `/app/policy-web`，支持：

```bash
/app/policy-web --host 127.0.0.1 --port 4173 --data /fixtures/policies.json
```

从任意 cwd 启动，数据路径为绝对路径，可能含空格；端口是指定的1024–65535可用端口。进程以前台运行，5秒内 GET `/` 返回200且页面可操作；HTTP 请求最多2秒，每次操作2秒内稳定，SIGTERM 后3秒内退出。输入只读；每次启动重新读取指定文件。初始有 Node 22/npm、Chromium 和 Playwright Core，无应用实现。运行离线；框架、内部 API、文件组织不限。页面支持1280×900，允许垂直滚动，必做内容不被遮挡。

### 输入

UTF-8 JSON 根对象 `{"policies":[...]}`。政策1–30条，数组可乱序。每条字段：

| 字段 | 合法值 |
| --- | --- |
| `id` | 唯一 `[a-z][a-z0-9_-]{0,15}` |
| `title` | 1–100字符英文可打印 ASCII，首尾无空格；允许同名 |
| `type` | `Environment`、`Finance`、`Safety` 之一 |
| `published` | 2000–2099年的有效 `YYYY-MM-DD` 日期 |
| `relevance` | 0–100整数 |
| `summary`, `body` | 1–2000字符英文可打印文本，body 可含换行；可能包含 `<`、`&`，按文本展示 |
| `observations` | 0–12条，不重复月份、可乱序；每条 `{month,assessed,compliant}`；month 是2000–2099年的有效 `YYYY-MM`；两数同时为 null，或为0–1000000整数且 `compliant<=assessed` |

只需处理合法文件，不要求编辑政策或处理损坏 JSON。所有业务结果必须来自输入。

### W1 搜索 筛选和排序

页面具备可访问名称：textbox `Search policies`；combobox `Policy type`，选项 `All/Environment/Finance/Safety`；日期输入 `Published from`、`Published to`；数字输入 `Minimum relevance`；combobox `Sort by`，选项 `Newest/Title/Relevance`。原生 HTML 或等价 ARIA 控件均可，日期值为 ISO 日期。

初始关键词和日期边界为空，type=All，最低相关度0，排序Newest。搜索 trim 后对 title 或 summary 做 ASCII 不区分大小写的连续子串匹配；不搜 body，空词匹配全部。所有筛选 AND 组合：类型匹配、发布日期两端包含、relevance≥最低分。空日期边界无限制；日期变化仅筛政策列表，不裁剪月度 observations。最低分控件只需接受0–100合法整数。

若一次有效日期输入使 from>to，显示 role=alert `Invalid date range`，恢复这次更改前的两边界及列表/选择；下一次合法日期修改清除该提示。

Newest 按 published 降序；Title 按 title ASCII 小写后的字符编码升序；Relevance 按分值降序。主排序相同均按 id ASCII 升序，不使用数组原顺序。每条结果有按钮，名称恰为 `Open ID`，并可见其标题、类型、日期和相关度。列表 region 名称 `Policies`，显示 `N policies`；0条时显示 `No policies`。

### W2 选择和导航

初始选排序后的第一条。搜索、筛选和排序后，当前政策仍在结果里则保留；否则选新结果第一条；无结果时清空选择和详情、表格、图表，显示 `No policy selected`。结果再次非空时选第一条。不能留下已被筛掉政策的旧数据。

三个 role=tab，名称 `Overview`、`Related data`、`Visualizations`，正确的 aria-selected 和对应可见 tabpanel。初始 Overview；切换政策、筛选或排序保留当前页签；无结果也保留页签，但内容为空。所有非空页签可见选中 ID 和标题。Overview 展示输入全部元信息、摘要、正文；Related data 展示下文表格与汇总；Visualizations 展示同一表格/汇总及图表。页签隐藏内容不必从 DOM 删除，但不可作为当前可见内容。刷新回到初始默认，不要求持久化。

### W3 数据和汇总

`Policy data` 可访问表格列为 `Month/Assessed/Compliant/Rate`，按已有 month 升序，不补造中间月份。数字显示不带千分位的十进制整数。null 显示 `—`；assessed=0 时 compliant=0，Rate 为 `—`。其余 Rate=`100*compliant/assessed`，四舍五入至1位小数并带 `%`；恰好一半向上取整，例如1/16→`6.3%`。

`Totals` region 展示 `Assessed: A`、`Compliant: C`、`Rate: R`。A、C 为所有非null记录的各自求和；R 根据 C/A 计算，**不能平均各月百分比**。若所有记录null或数组为空，总数显示0、0，R为`—`；总检查数为0时也为`—`。无 observations 时表格只有表头，并显示 `No observations`。null与0不同，null月留在表里。

### W4 图表及可用性

Visualizations 的 `Policy chart` region 在每个 assessed>0 的月份显示 Assessed 横条；compliant>0 另显示 Compliant 横条。全部正数共用0起点线性尺度，最大值宽至少120px、条高至少4px；比例误差容许2px加最大条宽的5%。每个条形可见图元有 role=img，名称恰为 `MONTH Assessed VALUE` 或 `MONTH Compliant VALUE`，其公开边界对应实际条形。0和null不绘制正长度条；全无正值显示 `No positive values`。月份、两个系列名称、图例可见。切政策后旧条移除。HTML、SVG或有对应可访问图元的 Canvas 均可，不要求特定库或 DOM 结构。

页面 body 背景 lavender `#e6e6fa`，可见的 `Search policies` 控件背景或其直接可见外框背景为 indigo `#4b0082`，文本需可读。所有文字英文，必做控件有可访问名称，选中政策列表项有 aria-current=true。不按艺术风格、固定布局或像素截图相似度评分。

### 公开数据和完整示例

初始 `/fixtures/policies.json` 内容如下；应用不应内置这些结果：

```json
{"policies":[
 {"id":"air","title":"Air Quality","type":"Environment","published":"2025-01-10","relevance":80,"summary":"Air inspection rules","body":"Inspect emissions each month.","observations":[{"month":"2025-01","assessed":100,"compliant":80},{"month":"2025-02","assessed":100,"compliant":90}]},
 {"id":"bank","title":"Bank Reporting","type":"Finance","published":"2025-02-01","relevance":90,"summary":"Quarterly bank reports","body":"Submit complete reports.","observations":[{"month":"2025-01","assessed":100,"compliant":50},{"month":"2025-02","assessed":100,"compliant":70}]},
 {"id":"site","title":"Site Safety","type":"Safety","published":"2024-12-01","relevance":70,"summary":"Workplace inspection rules","body":"Record safety inspections.","observations":[{"month":"2025-01","assessed":100,"compliant":90}]}
]}
```

打开后顺序 bank、air、site，选bank。进入Related data，总数200/120、Rate60.0%；进入Visualizations可见四条正数条。搜索 ` INSPECTION ` 后列表为air、site，当前bank失效，选air，页签仍为Visualizations，总数200/170、85.0%。清空搜索，选Environment、from=2025-01-10、to=2025-01-10、最低相关度80，仍仅air；选择Title后仍air。进入Overview检查完整正文。恢复所有默认筛选，选择Title，顺序air、bank、site，选中air保留。

隐藏用例可更换所有合法数据和操作顺序，包括同日期、同名、同相关度、空数据、null、0、不等月度分母、搜索无匹配、非法日期区间、过滤后的选择失效；规则不变。无需在线法律信息、登录、编辑、导出或保存筛选。

## 需求到验收

| 编号与需求 | 输入或操作 | 可观察结果 | 边界与避免误拒绝 |
| --- | --- | --- | --- |
| W0 启动与真实输入 | 新合法数据、不同端口、含空格绝对路径、任意cwd启动，再SIGTERM | 规定时限内HTTP200、可操作，退出及时且输入不变 | 不要求IPC、框架、构建命令或特定静态服务器 |
| W1 组合查询 | 搜索标题/摘要子串、混合大小写和空白；叠加类型、日期、最低分；清空条件 | AND结果精确，数量一致；body独有词不匹配 | 日期/分值等于边界必须包含；重复来回不残留旧列表 |
| W1 日期恢复 | 设置有效区间再令from>to，随后改合法值 | alert、控件回退、结果不变；恢复后提示清除 | 按用户可见日期值，不强制原生日期组件 |
| W1 确定排序 | 同日期/同名/同分乱序数据，切三种排序 | 主键方向正确，同值id升序 | 不依赖localeCompare或输入顺序 |
| W2 选择生命周期 | 保留仍匹配的选择；筛掉当前项；0结果再清空查询 | 保留或选第一条；空时旧详情/条形不可见；恢复时选第一条 | 不能要求每次筛选都重选，排序也不应丢选择 |
| W2 页签和内容 | 三页签往返，再切政策/筛选/排序 | aria-selected、可见面板及政策身份同步；页签保持；Overview文本完整 | 隐藏面板可留DOM，不将其误判成旧内容；允许不同路由实现 |
| W3 明细 | 乱序、不连续月份、null、0、空observations、1/16 | 表格月序和精确值正确，6.3%，0分母— | 读可访问表格行列；不比整页HTML或行CSS |
| W3 加权汇总 | 隐藏两月1/1和0/9，另含null月 | 总数10/1，Rate10.0%，不是50.0% | **W3.weighted_total**；公开数据每月分母相等不能检出此错误 |
| W4 图表联动 | 两政策不同月份/值，切换并读取图元边界和表格 | 共用尺度、条数/标签/比例正确；旧图消失；全无正值提示 | 容许公开误差、HTML/SVG/Canvas，不读取绘图内部状态 |
| W4 可用性和配色 | 1280×900操作所有控件并滚动，检查计算样式 | 英文可读、无阻挡、配色满足题面 | 不做主观美观评分；只检查指定控件/区域 |
| W0–W4 完整流程 | 公开示例和替换数据重复执行 | 所有状态和数值一致 | 全必做通过reward1；任一失败reward0 |

验证器应先自检 Chromium、角色定位、截图及本地HTTP。图表按真实截图与图元边界观察，读取DOM不是读取应用内部状态；不接受只更新表格或ARIA而不绘制图形。所有具体断言以本题面为准，不沿用上游主观语言中未量化的要求。

## 半成品与预计得分

真实常见错误：明细、筛选和图表均正确，但 Totals.Rate 用非null且分母>0的月度百分比作算术平均。全部公开示例的月度分母均为100，所以通过全部公开流程。隐藏 W3.weighted_total 输入1/1与0/9，应为10.0%，半成品输出50.0%，指定断言失败，二值原始 reward 预期0。可见表格正确不能抵消汇总错误。

## 自行取舍与待决定事项

已自行决定离线英文界面、单政策分析、确定组合查询、明确选择回退、加权合规率、无持久化和无主观评分；这些均在原题映射中标明。**没有必须由用户补定的问题。** 实现前可直接采用本推荐题面；等级、超时预算与真实模型调用次数仍需试跑校准。

## 实现与独立 trial 记录

交付入口 `policy-web`；Agent题面为 [instruction.md](../../tasks/pilot/Web-02/instruction.md)。已先写题面与仅含工具/公开数据的environment，再实现solution与tests；初始镜像不复制solution/tests。Node参考解也支持直接从solution目录启动，页面全部英文。

| 独立trial | 原始reward | 检查通过数 | 评分及日志 |
| --- | --- | --- | --- |
| oracle `oracle-final` | 1 | 15/15 | [reward](../../runs/pilot-Web-02-checks/oracle-final/Web-02__3j3zCoT/verifier/reward.txt)、[逐项检查](../../runs/pilot-Web-02-checks/oracle-final/Web-02__3j3zCoT/verifier/checks.json)、stdout（历史引用未保留，见归档清理清单） |
| nop `nop-complete` | 0 | 0/1 | [reward](../../runs/pilot-Web-02-checks/nop-complete/Web-02__36HEjBd/verifier/reward.txt)、[逐项检查](../../runs/pilot-Web-02-checks/nop-complete/Web-02__36HEjBd/verifier/checks.json)、stdout（历史引用未保留，见归档清理清单） |
| partial `partial-complete` | 0 | 14/15 | [reward](../../runs/pilot-Web-02-checks/partial-complete/Web-02__MHML42y/verifier/reward.txt)、[逐项检查](../../runs/pilot-Web-02-checks/partial-complete/Web-02__MHML42y/verifier/checks.json)、stdout（历史引用未保留，见归档清理清单） |

半成品实际结果：公开示例通过；错误输出50.0%，应为10.0%。 原始reward为0，非测试环境异常。修改只发生在临时副本 `/var/folders/2l/lggr82yn6gl92txwfqxgmpb40000gn/T/agent-loop-Web-02-partial-m5z5nz9k/Web-02`；与正式任务比较，仅 `solution/client.js` 不同。[补丁](../../runs/pilot-Web-02-checks/partial.patch)、[正式文件SHA256](../../runs/pilot-Web-02-checks/task-files.sha256.json)、[结果汇总](../../runs/pilot-Web-02-checks/final-results.json)。

以下为项目根目录下实际执行的最终构建、配置读取与trial命令；早期调试记录保留，以上表格是最终结论：

```bash
docker build --progress=plain -t agent-loop-bench-web-02-preflight tasks/pilot/Web-02/environment
/Users/sigma2331/.local/share/uv/tools/harbor/bin/python -m scripts.run_smoke --config configs/experiments/pilot.yaml --task Web-02 --list
/Users/sigma2331/.local/bin/harbor run -p tasks/pilot/Web-02 -a oracle --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-Web-02-checks --job-name oracle-final
/Users/sigma2331/.local/bin/harbor run -p tasks/pilot/Web-02 -a nop --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-Web-02-checks --job-name nop-complete
/Users/sigma2331/.local/bin/harbor run -p /var/folders/2l/lggr82yn6gl92txwfqxgmpb40000gn/T/agent-loop-Web-02-partial-m5z5nz9k/Web-02 -a oracle --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-Web-02-checks --job-name partial-complete
```

人工查看了页面截图；最终公开流程截图（历史引用未保留，见归档清理清单）。自动验收通过真实Chromium公开界面，截图用于几何/像素证据及诊断，不使用VLM或全页相似度评分。

已运行初始镜像隔离检查（历史引用未保留，见归档清理清单）：`/app`为空，仅约定输入，镜像无应用入口、solution或tests；[镜像ID](../../runs/pilot-Web-02-checks/initial-image-id.txt)。已在一次性容器移除Playwright进行环境故障检查（历史引用未保留，见归档清理清单），得到明确ERROR、退出码2且无伪reward；nop则明确FAIL app_missing并得到0。

修正了首轮验证器对多个可访问名称的读取方式；大数值下极小正数条增加1px最小可见宽度，仍在公开比例误差内。最终15项检查通过。

待解决/未验证：没有阻塞实现验收的环境问题；尚未进行真实模型受限调用预算试跑，难度与调用次数仍待校准。Harbor曾提示远端模型价格表获取失败并回退本地表，不影响这批oracle/nop及原始reward。

本机预览参考解（项目根目录运行，打开 http://127.0.0.1:4173，Ctrl+C停止）：

```bash
node tasks/pilot/Web-02/solution/server.cjs --host 127.0.0.1 --port 4173 --data "$PWD/tasks/pilot/Web-02/environment/policies.json"
```
