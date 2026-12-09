# Web-02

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
