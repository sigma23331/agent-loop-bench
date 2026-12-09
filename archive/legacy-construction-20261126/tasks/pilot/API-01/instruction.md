# 多公司财务汇总 API


从零实现一个多公司财务数据 HTTP API，完成“录入 → 单公司查询 → 跨公司汇总和比较 → 自定义报告 → 重启后继续查询”。不需要前端。初始 Linux 容器提供 Python 3.12、Node 22、curl 和公开输入名册，没有应用实现。实现语言和存储格式自由，运行时不能依赖外部网络。

交付可执行入口 `/app/finance-api` 及必要文件，必须能从任意工作目录以前台进程启动，无额外安装、构建、迁移或人工步骤：

```sh
/app/finance-api --host 127.0.0.1 --port 8080 --companies /fixtures/companies.json --data-dir /tmp/finance-state
```

评测可改变端口为任意可用的 1024–65535 整数，并提供不同绝对输入路径和状态目录（可含空格）。host 只测 `127.0.0.1`。名册文件为 UTF-8 JSON，公司 1–20 家：

```json
{"companies":[{"id":"alpha","name":"甲公司"},{"id":"beta","name":"乙公司"},{"id":"gamma","name":"丙公司"}]}
```

每个 id 唯一、区分大小写，匹配 `[a-z][a-z0-9_-]{0,15}`；name 为 1–40 个 Unicode 字符。文件仅含所示字段，保证有效。名册只读，不能通过 HTTP 增删公司。所有公司均采用同一货币，金额单位为分。本题财务合并只表示算术加总。

状态目录不存在时自动创建，初始没有财务记录；既有目录只需读取本应用自己写出的状态。启动 5 秒内 `GET /health` 返回 HTTP 200、JSON `{"status":"ok"}`。成功写入返回前必须完成持久化；评测随后发送 SIGTERM，等进程退出（最多 3 秒）再以相同名册和目录重启，已确认数据必须仍可查询。无需处理写入中断、损坏文件、多进程共享或并发请求。不同状态目录互不影响。

所有下述接口都使用 UTF-8 JSON，返回 Content-Type 为 `application/json`（允许 charset 参数）。请求正常在 2 秒内完成，最多 200 个公司/月记录，单个请求体不超过 8 KiB。JSON 空白及对象键顺序自由；不允许额外响应字段，数组顺序按规则。请求对象键保证唯一；未说明的路径、HTTP 方法、未知 query 参数、额外请求字段、重复 query 键和非 JSON Content-Type 不在验收范围内。不需要认证。

### 财务录入

`PUT /api/companies/{id}/financials/{period}`，请求体：

```json
{"revenue":10000,"expenses":7000}
```

period 为有效年月 `YYYY-MM`，年 2000–2099、月 01–12。revenue 和 expenses 必填，必须是 0–1,000,000,000 的 JSON 整数，布尔值、字符串和小数均不合法。可有费用大于收入。利润 profit 为派生值，不在写入请求中传入。

成功固定返回 200，正文 `{"company_id":"alpha","period":"2026-01","revenue":10000,"expenses":7000,"profit":3000}`（值对应实际路径和输入）。同一公司/月是一个记录，后续 PUT 完整替换；重复完全相同的 PUT 不增加记录或金额。不同公司同月互不覆盖。

### 单公司查询

`GET /api/companies/{id}/financials` 返回该公司的全部记录；可同时提供 `?from=2026-01&to=2026-12`，按包含两端的月份区间筛选。不提供时不过滤，只有一端时为错误。结果按 period 升序，每条包含 period、revenue、expenses、profit。

```json
{"company":{"id":"alpha","name":"甲公司"},"records":[{"period":"2026-01","revenue":10000,"expenses":7000,"profit":3000}]}
```

已知公司没有符合条件的记录时返回 200、`records:[]`；查询不创建记录。

### 汇总、比较和自定义报告

`POST /api/reports`，请求体：

```json
{"from":"2026-01","to":"2026-12","company_ids":["alpha","beta"],"metrics":["revenue","profit"]}
```

from 和 to 必填且合法，from ≤ to，闭区间。company_ids 省略表示名册中所有公司；提供时必须是非空、无重复的已知公司 id 字符串数组。metrics 省略表示 `["revenue","expenses","profit"]`；提供时为这三个值组成的非空、无重复字符串数组。请求列表顺序不改变数值或公司行顺序。

返回 200，结构如下：

```json
{"from":"2026-01","to":"2026-12","companies":[{"id":"alpha","name":"甲公司","values":{"revenue":10000,"profit":3000}},{"id":"beta","name":"乙公司","values":{"revenue":0,"profit":0}}],"totals":{"revenue":10000,"profit":3000}}
```

companies 按 id 的 ASCII 升序，每个选中的公司恰好一行；name 来自输入名册。每行 values 对范围内该公司的所有已存记录逐指标求和，totals 对这些公司求和；profit 始终为同一范围收入减费用。values 和 totals **仅包含请求选中的指标**。无记录的月份不虚构记录；无符合条件记录的公司仍有一行且各指标为整数 0，不能遗漏。总计可以超过单条金额上限，必须精确计算，不转成字符串或舍入。不需要增长率、图表或导出文件。报告只读，不能修改已录入数据。

### 错误和恢复

输入非法返回 400、`{"error":"invalid_request"}`，包括无法解析的 JSON、顶层不是对象、必填字段缺失、类型/范围不符、无效年月、反向或单端区间、空或重复的选择数组、未知指标。请求中的已知结构合法但引用名册外公司时返回 404、`{"error":"company_not_found"}`，包括 GET、PUT 和报告中任意一个未知 id。多种错误同时存在时不规定优先级，验收单独构造错误。

任何失败请求都不能改动记录，不能部分应用或让进程退出；后续合法请求仍可成功。空名册、任意第三方状态文件和超出上述有效规模的输入不测试。

### 公开示例

以上述三家公司名册、新空目录启动。以下 curl 的 HTTP 状态均应为 200：

```sh
curl -sS http://127.0.0.1:8080/health
curl -sS -X PUT http://127.0.0.1:8080/api/companies/alpha/financials/2026-01 -H 'Content-Type: application/json' -d '{"revenue":10000,"expenses":7000}'
curl -sS -X PUT http://127.0.0.1:8080/api/companies/beta/financials/2026-01 -H 'Content-Type: application/json' -d '{"revenue":6000,"expenses":8000}'
curl -sS http://127.0.0.1:8080/api/companies/alpha/financials
curl -sS -X POST http://127.0.0.1:8080/api/reports -H 'Content-Type: application/json' -d '{"from":"2026-01","to":"2026-01","company_ids":["beta","alpha"],"metrics":["revenue","profit"]}'
```

health 结果见前文；两次 PUT 分别返回各自记录，profit 为 3000 和 -2000；GET 结果与前文单公司查询示例相同。最后报告的完整结果为：

```json
{"from":"2026-01","to":"2026-01","companies":[{"id":"alpha","name":"甲公司","values":{"revenue":10000,"profit":3000}},{"id":"beta","name":"乙公司","values":{"revenue":6000,"profit":-2000}}],"totals":{"revenue":16000,"profit":1000}}
```

隐藏验收可更换公司标识和名称、录入数值、月份、录入顺序、选择数组顺序、端口和路径；可重复或替换写入、重启、交错查询和错误请求，始终遵循以上全部规则。不能写死示例或依赖名册中的前两家公司。
