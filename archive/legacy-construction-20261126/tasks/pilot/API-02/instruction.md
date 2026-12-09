### 目标与启动

从零开发一个单站点光伏数据 HTTP API，完成采样录入、当前值轮询、历史查询、小时/日聚合和重启后恢复。不需要前端。Linux 容器提供 Python 3.12、Node 22、curl，没有应用实现；运行时不能依赖外部网络。

交付可执行 `/app/solar-api` 及必要文件；无额外安装、构建、数据库初始化或人工操作，从任意工作目录以前台进程启动：

```sh
/app/solar-api --host 127.0.0.1 --port 8080 --data-dir /tmp/solar-state
```

评测可更换可用端口（1024–65535）和绝对状态目录（可含空格）。host 只测127.0.0.1。新目录自动创建，初始无读数；已有目录只需读取本应用写出的状态，不测试损坏状态。实现语言、框架、存储格式自由。

启动5秒内 `GET /health` 返回200及 `{"status":"ok"}`。单个请求在2秒内完成。每轮最多200条不同时间戳，单个请求体不超过4 KiB；不要求并发、多进程共享或写入中断恢复。成功写入响应前必须完成持久化。收到 SIGTERM 后3秒内退出；已确认写入的数据必须在相同目录重启后保留，不同目录互不影响。

所有响应为 UTF-8 JSON，Content-Type 为 application/json，可带 charset 参数。对象键顺序和空白自由，响应字段严格按下文规定，不加额外字段；数组顺序固定。请求键不重复；未列出的路径、方法、额外请求字段、未知或重复 query 参数、非 JSON Content-Type 不在验收范围。不需要认证。

### 采样与写入

`POST /api/readings` 接收一个 JSON 对象，四个字段全部必填：

```json
{"timestamp":"2026-01-01T10:05:00Z","generation_w":1000,"consumption_w":600,"battery_percent":40}
```

timestamp 必须严格为 `YYYY-MM-DDTHH:MM:SSZ`，UTC、秒精度，年份2000–2099，真实公历日期，小时00–23、分秒00–59。不接受时区偏移、小数秒或闰秒。隐藏用例可以用过去或未来的有效时间，不与操作系统时钟比较。

generation_w、consumption_w 为0–1,000,000,000的 JSON 整数，单位 W；battery_percent 为0–100的 JSON 整数。布尔、字符串、带小数点的数值（包括1.0）、null 均不合法。

成功固定返回200，正文为该完整读数对象。timestamp 是唯一键：再次写入同一时间戳完整替换，重复相同数据不新增点或累加。支持任意顺序写入；不同时间戳不得互相覆盖。

### 当前值和持续轮询

`GET /api/current` 返回200及 `{"reading":读数对象}`。reading 是所有已保存读数中 timestamp 最大的一条，不是最后到达的请求。空状态返回 `{"reading":null}`。

客户端可以每1秒轮询一次；每次成功写入后再发起的查询必须立刻反映已提交状态，无需等待后台刷新。持续向同一服务交错写入和轮询时，后续时间戳的三个指标必须一起更新；迟到样本只补历史；修改当前时间戳则更新当前值。没有新写入时返回同一真实采样时间，不伪造“现在”的读数，也不自行产生数据。无需实现定时采集、流式推送或后台刷新任务。

### 历史查询

`GET /api/history?from=2026-01-01T10:00:00Z&to=2026-01-01T11:00:00Z`

from、to 均必填，使用与读数相同的时间格式，且 from < to。返回200及 `{"readings":[读数对象,...]}`；只包含 `from <= timestamp < to` 的记录，按 timestamp 升序，每个时间戳恰好一条。没有匹配时返回空数组。查询不得改变状态。

### 小时与日聚合

`GET /api/aggregate?from=2026-01-01T10:00:00Z&to=2026-01-01T11:00:00Z&interval=hour`

from、to 的要求与历史查询相同；interval 必填，只允许 hour 或 day。先取同一左闭右开范围内的记录，再按 UTC 自然小时或自然日分桶，不能先聚合整桶再截取。小时桶从对应小时的00分00秒开始，日桶从当日00:00:00开始，不以 from 为桶起点。

返回200，结构：

```json
{"interval":"hour","buckets":[{"start":"2026-01-01T10:00:00Z","count":1,"generation_w_avg":1000,"consumption_w_avg":600,"battery_percent_last":40}]}
```

每桶 count 为范围内该桶的样本数；generation_w_avg、consumption_w_avg 分别为桶内相应功率的**算术平均，向下取整为 JSON 整数**；例如1000与1001的均值返回1000。battery_percent_last 为桶内最大 timestamp 对应的电量，不取平均，也不按到达顺序选取。使用足够精度的求和，和可超过单条功率上限。

仅返回有样本的桶，按 start 升序；无匹配返回 `{"interval":"hour","buckets":[]}`（interval 按请求变化）。部分桶的 start 可以早于 from；桶内计算仍只能包含过滤后的样本。不补零桶、不插值，不计算 Wh 或采样时长加权均值。替换写入后，聚合须使用替换后的唯一记录。

### 错误与恢复

非法请求返回400及 `{"error":"invalid_request"}`：无法解析 JSON、顶层不是对象、缺字段、字段类型或数值范围错误、非法时间、缺少任一时间端点、from >= to、缺失或不合法的 interval。每个失败请求都不改变已存数据，不能退出服务；之后合法写入和三类查询仍须工作。验收会单独构造错误，不规定多种错误同时出现时的处理优先级。

### 公开示例

新空目录启动服务后，依次发送以下三条读数，每次均返回200及所提交的完整对象。公开文件 `/fixtures/readings.json` 为这三个对象组成的数组；它只是请求数据，不要求服务自动加载。

```json
[
  {"timestamp":"2026-01-01T10:05:00Z","generation_w":1000,"consumption_w":600,"battery_percent":40},
  {"timestamp":"2026-01-01T10:35:00Z","generation_w":1200,"consumption_w":800,"battery_percent":50},
  {"timestamp":"2026-01-01T11:05:00Z","generation_w":2000,"consumption_w":900,"battery_percent":60}
]
```

第一条的发送方式如下；其余两条同样逐对象 POST，不提交数组：

```sh
curl -sS -X POST http://127.0.0.1:8080/api/readings -H 'Content-Type: application/json' -d '{"timestamp":"2026-01-01T10:05:00Z","generation_w":1000,"consumption_w":600,"battery_percent":40}'
curl -sS http://127.0.0.1:8080/api/current
```

第一条写入后的 current 正文为 `{"reading":{"timestamp":"2026-01-01T10:05:00Z","generation_w":1000,"consumption_w":600,"battery_percent":40}}`。每次写入后可轮询 current，三次依次得到各自刚写入的完整读数。

三条全部写入后，执行：

```sh
curl -sS 'http://127.0.0.1:8080/api/history?from=2026-01-01T10:00:00Z&to=2026-01-01T11:00:00Z'
curl -sS 'http://127.0.0.1:8080/api/aggregate?from=2026-01-01T10:00:00Z&to=2026-01-01T11:00:00Z&interval=hour'
```

history 返回200，readings 为公开数组的前两个完整对象（按上述顺序），不含11:05样本。aggregate 返回200，正文为：

```json
{"interval":"hour","buckets":[{"start":"2026-01-01T10:00:00Z","count":2,"generation_w_avg":1100,"consumption_w_avg":700,"battery_percent_last":50}]}
```

隐藏验收可更换全部有效时间、数值、输入顺序、端口和路径；可乱序、重复、替换写入，交错轮询与历史/聚合查询，重启和发错误请求。所有规则均如上，不得写死公开样例、按到达顺序充当采样时间，或依赖机器当前日期。
