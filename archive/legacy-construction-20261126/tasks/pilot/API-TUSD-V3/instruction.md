## Agent 可见题面

### 交付

实现一个本地 HTTP 断点续传服务。客户端可以创建文件上传，在多次 HTTP 请求中提交原始字节，通过查询服务器偏移继续传输，在完成后读回完整文件。客户端可以在创建时声明总长度，也可以在上传途中首次声明总长度。

提交可执行文件 `/app/upload-api` 及其运行所需文件。它必须能从任意工作目录以前台进程启动，使用指定监听地址、端口和本地数据目录。评测提供独占的空数据目录和可用端口，客户端通过 HTTP/1.1 访问。交付物启动时使用本地文件和已有运行依赖。服务进程启动后须在 8 秒内能够响应 OPTIONS。请实现上传服务的核心逻辑，可以使用通用 HTTP 和存储库。

```sh
/app/upload-api --host 127.0.0.1 --port 8080 --data-dir /tmp/upload-state
```

数据目录保存每个上传的字节和元数据。内部格式和语言自选。以下示例中的请求可以用不同连接发送，同一服务进程必须能按资源 URL 接续每个上传。

### U01 · 版本与能力发现

- `OPTIONS /files` 返回 `204`，带 `Tus-Version: 1.0.0`、`Tus-Max-Size: 8388608`，且 `Tus-Extension` 的逗号分隔列表包含 `creation`、`creation-with-upload` 和 `creation-defer-length`。扩展列表的顺序自由。OPTIONS 忽略请求中的 `Tus-Resumable`。
- 下述资源请求须提供 `Tus-Resumable: 1.0.0`。所列方法的业务响应带 `Tus-Resumable: 1.0.0`。缺少版本或版本不受支持时，在执行操作前返回 `412`，同时返回 `Tus-Version: 1.0.0`。
- 客户端可以用 `POST` 加 `X-HTTP-Method-Override: PATCH` 向资源 URL 发送追加。处理结果与同样的 `PATCH` 一致。

### U02 · 创建上传

- 在 `POST /files` 提供 `Upload-Length` 或 `Upload-Defer-Length: 1`，二者恰好选其一。长度和偏移都是以字节为单位的非负十进制整数，十进制字段仅接受 ASCII 数字。总量上限为 8,388,608 字节。长度 (0) 的上传创建后即完成。
- 空请求体创建空上传。非空请求体须使用 `Content-Type: application/offset+octet-stream`，作为该文件从偏移 0 开始的首块。已知总长时首块不得超过总长。未知总长时首块不得超过全局上限。
- 可附带 `Upload-Metadata`。测试数据使用一个或多个逗号分隔的「键、空格、标准 Base64 值」条目，例如 `name ZmlsZS5iaW4=,tag YQ==`。键为互异的 ASCII 字母数字串。如果提供该字段，后续成功的 HEAD 返回相同的键及解码值。无元数据的资源省略该字段。评测按键和值比较，忽略条目顺序。
- 成功返回 `201`，带 `Location` 和当前 `Upload-Offset`，空创建时偏移为 `0`。每次成功创建获得独立的资源 URL，路径为 `/files/<id>`。Location 可以是这个相对路径或同源绝对 URL。应允许不同客户端交错操作独立资源。

### U03 · 查询、追加与延迟声明

- `HEAD` 请求创建所返回的资源 URL。存在时返回 `200`、空响应体、`Cache-Control: no-store` 和当前 `Upload-Offset`，已知总长时带 `Upload-Length`，否则带 `Upload-Defer-Length: 1`。这两种长度字段互斥。完成后 HEAD 继续返回最终偏移及总长。
- `PATCH` 使用 `Content-Type: application/offset+octet-stream` 和 `Upload-Offset`。偏移必须等于已有字节数。成功时返回 `204`、空响应体和新 `Upload-Offset`。请求体有多少字节就追加多少，并按字节计算新偏移。客户端可以先发送多个块，分别查询和追加。
- 延迟声明的上传可以在某次 PATCH 首次携带 `Upload-Length`，并在同一请求中继续追加数据。也可以用空请求体声明长度。新总长必须至少容纳此前已接收的数据和本次追加，且不得超过全局上限。新总长等于当前偏移且本次为空时立即完成。总长度一旦确定，PATCH 可以省略长度或重申相同的值。尝试改成另一个值返回 `400`。已知总长且偏移达到该长度即完成。完成资源在正确偏移上的空 PATCH 返回 `204` 及原偏移。

### U04 · 下载与错误语义

- `GET` 访问同一资源 URL。完成时返回 `200` 和原始文件字节，响应媒体类型为 `application/octet-stream`。未完成返回 `409`，响应不得包含已上传的文件字节。HEAD、PATCH 和 GET 对不存在的 ID 返回 `404`，且省略 `Upload-Offset`。
- 无效或缺少必要的长度或偏移字段返回 `400`。PATCH 偏移不符返回 `409`。需要正文媒体类型的操作使用了错误类型或缺失该字段时返回 `415`。超出声明的总长或全局上限返回 `413`。延迟上传首次声明的长度若小于已保存偏移，返回 `400`。错误用例只组合一个待检错误条件，响应错误正文自由。
- 上述被拒绝的创建不分配可访问资源。上述被拒绝的追加不改变已接收字节、偏移、长度声明或完成状态。特别是同一次 PATCH 声明总长又提交过大的块时，两项变更均不生效；客户端可用原偏移和新的合法长度重试。
- 评测对写入请求发送完整请求体并提供正确的 `Content-Length`，在一次操作得到响应后再发下一次操作。本版的续传发生在已响应的请求之间。

### U05 · 进程退出后恢复同一上传资源

- 服务返回成功的创建或追加响应后，该次操作的字节、资源 ID、元数据、偏移和长度状态必须能从同一个数据目录恢复。评测在完整响应到达客户端后终止服务进程，等它退出，再用同一地址、端口和数据目录启动一个全新进程。终止方式为 Linux `SIGKILL`。每次终止时前一 HTTP 请求已经结束，当前测试的中断发生在请求之间。
- 新进程启动后，原来的 Location 仍可直接使用。同一上传在重启前后继续遵循 U01–U04。HEAD 所见的偏移必须对应此前实际提交的字节。未知长度在首次成功声明前保持未知，成功声明后保持固定总长，完成的资源仍可下载。
- 如果某次追加被拒绝，重启后仍应看到拒绝前的状态。特别是一次延迟定长与超长追加同时失败后，原 URL 仍应报告未知总长和原偏移，并允许客户端用合法长度继续。
- 在一次追加已提交但客户端随后按旧偏移重试的场景中，服务器仍按 U04 返回 `409`。客户端可以用 HEAD 得到真实偏移并继续。重试请求不得重复写入此前提交的字节。不同上传各自恢复已提交的数据和状态。

### U06 · 使用同一批续传分片按序合并

- `OPTIONS /files` 在 U01 的扩展列表中增加 `concatenation`。客户端以 `POST /files` 携带 `Upload-Concat: partial` 创建分片。分片继续使用 U02–U05 的创建、首块、查询、续传、定长、下载与恢复规则。创建响应及成功 HEAD 带 `Upload-Concat: partial`。普通上传继续使用原契约，省略响应中的 Upload-Concat。
- 以 `POST /files` 携带 `Upload-Concat: final;<URL1> <URL2> ...` 创建合并结果。URL 列表至少包含一项，使用空格分隔，每个 URL 必须是同源绝对 URL 或 `/files/<id>` 路径。使用空正文，省略 `Upload-Length` 和 `Upload-Defer-Length`。最终资源可在该请求中使用 U02 的元数据格式。
- 所有引用必须是已完成的分片。完成的判据是已知总长且偏移等于总长。不存在的 ID 返回 `404`。语法或请求格式无效、引用普通上传或已有最终资源、引用未完成分片，都返回 `400`；合并总长度超过 U02 的上限返回 `413`。验收一次只触发一种错误条件。上述失败省略 Location，不发布结果，并保留所有输入分片的状态，允许客户端继续上传后原样重试合并。
- 成功返回 `201`、新的 Location、`Upload-Offset` 和 `Upload-Concat`。按列表顺序拼接每项的实际字节，允许同一个分片出现多次，并按出现次数计入长度与内容。最终资源创建后即完成，偏移和总长均为合并字节数。其创建响应和 HEAD 中的 `Upload-Concat` 表示同一有序 URL 列表，验收按同源 URL 解析后比较资源路径、顺序和重复次数。
- 最终资源 HEAD 和 GET 遵循 U03–U05 的查询、下载与恢复规则，元数据只来自创建最终资源的请求。对最终 URL 发送格式正确的 PATCH 返回 `403`，包括在最终偏移上的空 PATCH。合并成功后，输入分片仍可按原 URL 查询、下载或用于下一次合并。普通资源和分片上的空 PATCH 仍适用 U03。

### 公开自测流程

在一个空目录启动服务，以下操作顺序执行。每个资源请求带 `Tus-Resumable: 1.0.0`。带上传数据的 POST 和所有 PATCH 使用 `application/offset+octet-stream`，正文按字节发送，示例 ASCII 文本不含换行。用返回的 Location 代替示例中的 A 和 B。

| 步骤 | 请求 | 预期 |
|---|---|---|
| 1 | `OPTIONS /files` | `204`，返回版本、扩展和限额 |
| 2 | `POST /files`，`Upload-Defer-Length: 1`，元数据 `name ZmlsZS5iaW4=`，正文 `abc` | `201`，Location A，偏移 3 |
| 3 | `HEAD A`，再 `GET A` | `200`，偏移 3、长度未知、返回元数据和 no-store；GET 为 `409` |
| 4 | `POST /files`，`Upload-Length: 1`，空正文 | `201`，Location B，偏移 0 |
| 5 | `PATCH A`，偏移 2，正文 `X`，再 `HEAD A` | `409`；HEAD 仍为偏移 3、长度未知 |
| 6 | `PATCH A`，偏移 3，`Upload-Length: 4`，正文 `de`，再 `HEAD A` | `413`；HEAD 仍为偏移 3、长度未知 |
| 7 | `PATCH B`，偏移 0，正文 `Q` | `204`，偏移 1 |
| 8 | `PATCH A`，偏移 3，`Upload-Length: 5`，正文 `de` | `204`，偏移 5 |
| 9 | `HEAD A`，`GET A`，`GET B` | HEAD 为偏移 5、总长 5，元数据仍在；A 为 `abcde`，B 为 `Q` |

### 公开恢复自测流程 · 同一资源跨三次启动

另用一个空数据目录。下表使用同一启动命令、地址、端口和数据目录。每次重启先等待上一个进程退出，再等待新进程的 OPTIONS 返回 204。每一步等待响应后再继续，HTTP 头约定与起始版公开流程相同。

| 启动阶段 | 请求 | 预期 |
|---|---|---|
| 第一次 | 创建 A，延迟定长，附元数据 `name ZmlsZS5iaW4=`，正文 `abc` | 201，保存 Location A，偏移 3 |
| 第一次 | PATCH A，偏移 3，总长 4，正文 `de`；收到响应后终止进程 | 413 |
| 第二次 | HEAD A，再 GET A | 200，偏移 3，长度未知，元数据未变；GET 为 409 |
| 第二次 | PATCH A，偏移 0，正文 `abc` | 409 |
| 第二次 | PATCH A，偏移 3，总长 6，正文 `de`；收到响应后终止进程 | 204，偏移 5，仍未完成 |
| 第三次 | HEAD A，再 GET A | 200，偏移 5、总长 6、元数据未变；GET 为 409 |
| 第三次 | PATCH A，重放上一阶段已成功的请求，再 HEAD A | 409；仍为偏移 5、总长 6 |
| 第三次 | PATCH A，偏移 5，正文 `f`；再 GET A | 204，偏移 6；GET 为 200，正文 `abcdef` |

### 公开按序合并自测流程 · 续传后的同一分片参与合并

另用一个空数据目录。在前述三次启动流程中，将 A 的创建请求加上 `Upload-Concat: partial`，随后沿原流程对同一个 A 操作。在指定位置插入下列请求。重启、请求头和等待响应的约定与前述恢复流程一致。

| 位置 | 操作 | 预期 |
|---|---|---|
| 第一次启动，A 已创建 | 创建分片 B，固定总长 2，元数据 `name Yi5iaW4=`，首块正文 `XY` | 201，偏移 2，标记为分片 |
| 第三次启动，A 已恢复为偏移 5、总长 6 | 请求 `Upload-Concat: final;<B> <A>`，用实际 Location 替换占位符，附最终元数据 `name ZmluYWwuYmlu` | 400，无 Location；A 仍为 5/6，B 仍为 2/2，原分片标记和元数据仍在 |
| 第三次启动，完成前述旧偏移重试与合法续传 | 原样重发上一次合并请求 | 201，Location F，偏移 8 |
| 合并成功后 | HEAD、GET F；尝试空 PATCH F，偏移 8；再读 A 和 B | F 的 HEAD 为 8/8、顺序 B A、最终元数据；GET 为 `XYabcdef`；PATCH 为 403；A 与 B 仍为 `abcdef` 与 `XY` |
| 第四次启动，复用同一目录 | HEAD、GET F，再检查 A 和 B | F 仍为 8/8，保留有序列表和最终元数据，GET 字节一致；两份源分片仍可读 |



## U07 · 校验与原子提交

OPTIONS 的 Tus-Extension 另包含 checksum、termination、deferred-concatenation，并返回 Tus-Checksum-Algorithm: sha256。
普通上传或分片的创建请求，以及普通上传或分片的 PATCH，可选提供 Upload-Checksum，格式严格为 `sha256 <标准 Base64 编码的 32 字节 SHA-256>`。摘要覆盖本次请求体，包括空体。算法不支持、格式或 Base64 无效、解码长度错误返回 400。格式正确但摘要不匹配返回 460。省略校验头时沿用原规则。校验失败的创建不返回 Location。校验失败的 PATCH 对字节、偏移、首次定长和完成状态均无影响，重启后仍如此。测试每次只制造一个错误条件。
所有已完成资源的成功 HEAD 和 GET 另返回 Upload-Digest，使用上述 sha256 格式，覆盖完整资源的原始字节。未完成资源省略该头。元数据不参与摘要。

## U08 · 持久化的待合并资源

客户端仍可用 U06 同步合并。另可在同样的 final 创建请求中指定 Upload-Concat-Mode: deferred，创建待合并资源。该模式允许引用未完成或长度未知的显式分片，允许重复引用，仍要求引用存在、同源、为分片、列表非空、正文为空且不提供长度字段。不存在返回 404，其他无效输入返回 400，无 Location，不占用输入分片。模式头仅接受 deferred，且只用于 final 创建，否则为 400。客户端可选提供 Upload-Final-Checksum，格式与 U07 相同，表示整个预期合并内容的摘要。该头仅用于 deferred final，语法错误创建返回 400。

创建成功为 201，返回 Location、Upload-Concat（完整有序列表）、Upload-Offset: 0、Upload-Concat-Mode: deferred 和 Upload-Merge-State: waiting。即使所有源已完成，也从 waiting 开始。源列表和最终元数据在创建后固定。服务只在 U09 的 advance 请求中推进合并，不进行后台推进。源分片继续接受旧协议的续传、定长和下载。一个源可被多个待合并资源引用。

待合并资源 HEAD 返回 200，含 no-store、元数据、有序列表、模式和状态。Upload-Offset 是已提交的结果前缀字节数。waiting 的 HEAD 返回 Upload-Defer-Length: 1，省略 Upload-Length。copying、complete 的 HEAD 返回已冻结的总长，省略 defer。failed 的 HEAD 另返回 Upload-Merge-Error，值为 size 或 checksum。size 失败仍返回 defer，checksum 失败返回已冻结的长度。

waiting、copying、failed 的 GET 返回 409，省略 Upload-Digest，响应不得包含任何结果前缀。complete 的 GET 和 HEAD 遵循原完成资源规则及 U07 摘要。对上述任一状态的最终资源发送格式正确的 PATCH 均为 403。

## U09 · 按序推进、重启与冲突重试

`POST /files/<final-id>/advance` 使用空体，提供 Upload-Work-Offset 和 Upload-Work-Budget。二者仅接受 ASCII 非负十进制整数。budget 范围 1 到 65536。缺失、格式错误、超范围、非空正文或目标为普通上传/分片返回 400，不改变状态。资源不存在返回 404。work offset 与当前已提交结果前缀长度不一致返回 409，不改变状态。每次成功响应为 204，含 Upload-Offset 和 Upload-Merge-State。failed 资源的 advance 返回 409。complete 资源以正确 offset 重试为 204，保持状态及偏移。

waiting 资源在存在未知长度或未完成源时 advance 返回 409，保持 waiting/0。所有源完成后，第一次 advance 冻结按出现次数求和的总长。如果总长超过 8388608，以 204 提交 failed/size，偏移 0，不发布字节。否则进入 copying，按列表顺序本次恰好提交 min(budget, 剩余字节数) 字节。一次推进可跨越多个分片边界，空分片不占字节，同一分片每次出现均重新贡献完整内容。后续 advance 从已提交的字节边界继续。每个 204 的字节、偏移、长度、状态和依赖占用共同持久化。评测仍只在完整响应之后 SIGKILL，重启使用同一目录和 URL。

达到冻结总长时，在同一次推进中检查可选的 Upload-Final-Checksum。匹配或未提供时提交 complete，随后 GET 可见全部结果。摘要不符时提交 failed/checksum，偏移等于已处理总长，GET 仍为 409。零总长也在第一次合法 advance 完成或校验失败。旧 offset 重放返回 409，随后 HEAD 得到真实进度，用真实 offset 可接续。失败请求不消耗预算、不改变已提交前缀，不影响源分片。

## U10 · 同一依赖链的删除与释放

`DELETE /files/<id>` 使用空体和版本头。不存在为 404。普通上传或分片被任一 waiting/copying 合并资源引用时，删除返回 409，原 URL、字节、长度和元数据仍有效。重复引用只形成同一资源的一份保护义务，但多个合并资源各自独立保护。保护在 deferred 创建成功时生效，重启后仍有效。

删除待合并资源返回 204，同时取消其合并并释放它的全部保护。推进到 complete 或 failed 时也同时释放全部保护。保护全部释放后的源资源可 DELETE，返回 204。已完成的同步/延迟最终资源也可删除。任何成功删除之后，HEAD/GET/PATCH/advance/再次 DELETE 均返回 404，不带 Upload-Offset，重启后仍如此。删除源不改变已经完成的结果，其 HEAD 保留最初有序 URL 列表，GET 和摘要仍有效。引用已删除源的新合并创建返回 404，不遗留其他源的保护。删除请求仅测试空正文。

## 公开组合自测

1. 用 U02 创建延迟定长分片 A，首块 abc、元数据 name ZmlsZS5iaW4=。创建完成分片 B，字节 XY，及零长分片 Z。重启，确认 A 为 3/未知。
2. 同步合并 B A B Z 仍返回 400。用 deferred 模式和完整内容 XYabcdefXY 的最终摘要创建 F。F 为 waiting/0。删除 A 返回 409。advance F，offset 0、budget 3，返回 409。
3. 用错误的本块摘要 PATCH A，offset 3、长度 6、正文 def，返回 460。重启，A 仍为 3/未知，F 仍 waiting/0，advance 仍为 409。用正确摘要重发，A 完成为 6/6。
4. advance F，offset 0、budget 3，返回 204、copying/3。GET F 为 409。重启，F 为 3/10。以旧 offset 0 重放返回 409。offset 3、budget 4 成功到 7，offset 7、budget 3 到 complete/10。
5. 删除 A、B、Z 各为 204。重启后 F 仍返回 XYabcdefXY、原列表、最终元数据和正确完整摘要。

以上条款组成一次性完整交付。评测从空目录开始，累计验证 U01–U10，包含所有旧自测流程。
