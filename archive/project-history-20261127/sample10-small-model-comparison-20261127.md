# 小模型同题行为对照清单

状态为待指定模型、提供方与费率。三道冻结题各配对既有 DeepSeek Flash 一次记录，用于比较同一题上何时出现可见反馈、下一步做了什么、最终交付什么。此样本按研究问题定向选择，适用范围为同题行为比较。[十题行为复核](../../docs/sample10-feedback-review-20261127.md) · [冻结执行清单](../../configs/experiments/batch50-sample10-execution-20261127.json)

|顺序／题号|固定任务 ID、工作区及题面 SHA-256 前缀|DeepSeek 基线与配对观察|
|---|---|---|
|1 · T38|longcli-cs61_fa24_scheme · /app · 0d69cb02a09f|四个目标文件有改动，R11 首见公开 doctest 失败，R36 三组全过，37 请求，官方 28/28。比较多文件实现后首次验证时点、失败后复测与公开／官方覆盖。|
|2 · T23|nl2-tinydb · /workspace · 77df3249f296|R9 行为样例失败，R10–14 转向多个行为探查，R15 正常空结果退出，正式 186/204。保留为自测覆盖及退出记录的对照。R15 上游返回 HTTP 200，现有摘要无法解释空结果或确认交卷动机。配对时记录两边的退出码、最后请求状态、结果文本是否为空及关闸原因。|
|3 · T37|feature-pydantic__pydantic.e1dcaf9e.test_types_self.3ae7e16d.lv1 · /testbed · efcf7501ef62|R30 静态识别缺方法，R35 运行遇到列表模式异常；50 请求，无最终差异。比较能否从直接线索走到可验证改动。Self 文件内 26 个失败另记；跨文件回归 85 项单列。|

**复用参数**

1. 按 `display_id` 读取冻结清单中的 `task_path`、`source_version`、`original_prompt_sha256` 和完整 `task_file_sha256`。沿用原题、执行环境提示、公开材料、隐藏测试和评分器。每题从干净工作区用独立新会话启动，并写入独立新输出目录。重建起点时核对包哈希、镜像和工作区，登记任何差异。下表给出原运行镜像 ID 和从冻结题面与归档运行代码重建的完整控制器输入 SHA-256。[归档运行代码与指纹](../../runs/20261127-sample10/runtime-sha256.json) · [T38](../../runs/20261127-sample10/model/T38/summary.json) · [T23](../../runs/20261127-sample10/model/T23/summary.json) · [T37](../../runs/20261127-sample10/model/T37/summary.json)
2. 使用 Claude Code 2.1.131 的 bare 模式，仅启用 mcp__offline__run_task；内建工具为空，无持久会话。任务容器断网、UID/GID 1000:1000，工作区与控制器分离，模型不可读 /tests 或 /solution。工具命令时限 120 秒。小模型走支持同一 Claude Code 消息与工具协议的预算网关。[控制器配置](../../runs/20261127-sample10/model/T38/controller/controller-config.json) · [执行环境及提示拼接](../../src/deepseek_harbor_agent.py)
3. 每题 B=50、最多 1800 秒，并发最多两题。网关在转发生成请求前计数，重试计入，同一请求可关联多条命令。允许第 50 次请求关联的动作，尝试第 51 次时关闸并冻结。退出或到时也冻结，关闸后阻断写入。Harbor 0.26.0 独立验收冻结提交，每题一次，Harbor 重试 0。原运行入口硬编码了 `deepseek-flash`、凭据入口和旧输出目录。接入时同步设置模型路由、控制器模型名、账本模型标签及新输出目录，用无模型预算探针检查关闸行为，正式启动前核对目标模型设置。[原运行入口](../../scripts/run_sample10.py) · [冻结及预算探针](../../runs/20261127-sample10/probe)
4. 小模型名称、精确版本、提供方、接入方式、上下文与输出限制、输入／输出／缓存单价及后续费用上限均待指定。运行规模为 3 次启动，最多 150 次生成请求。费用按实际各类 token 用量乘对应单价汇总；请求上限本身无法给出美元上限。本轮新增付费启动 0，调用费用 0。
5. 逐题保留生成号、命令完成事件行号与输出摘要，记录首次可见验证、首次失败、下一动作、最后验证、结束原因、提交差异和原始 Harbor 分数。分列样例、公开测试与隐藏验收；空输出或测试作者不明时记“无法确认”。T23 优先核对已知查询子类、缓存失效等明确要求；T37 先看 Self 直接验收，再看回归。这些复核要点仅供事后编码，不加进模型题面。

|题号|起点镜像 ID（sha256）|完整控制器输入 SHA-256（重建）|
|---|---|---|
|T38|`d25f65c7755862de2771e8a7dac4f7ed22d9ea4b0eaa5b2b64e2dd81b0482b94`|`b5195b32f4cef7bca5ce15ea3522a5f614d18e202ba09ac56700ff5df67937c5`|
|T23|`f9c6054d421db36bc459a49308dd60b7f8b25a51075002081d8dcc54c38fe951`|`7d9f8f2223a51987b4c2ea303d669e3c10f320103e3ca11bb1d7f209406be8a1`|
|T37|`4752896a017a3439e6838f6259925187a58bf6a41050f15898f1c83980b03e40`|`5e6c83ef1f819b5574d5bc74b2269bf3ce6eeb54e6cab094b5d0c7742d56a247`|

在项目根目录导出按对照顺序排列的冻结配置。命令只读取本地清单。

```sh
jq -e --argjson ids '["T38","T23","T37"]' '
  . as $frozen
  | {budget, seconds, concurrency,
     tasks: [$ids[] as $id | $frozen.tasks[] | select(.display_id == $id)]}
  | select(.tasks | map(.display_id) == $ids)
' configs/experiments/batch50-sample10-execution-20261127.json
```
