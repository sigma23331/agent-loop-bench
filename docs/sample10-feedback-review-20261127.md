# 冻结十题的反馈与评分复核

[项目总览](batch100-report-20261127.md) · [百题总表](batch100-table-20261127.md)

**实际观察。**十次 DeepSeek Flash 运行共 360 次生成请求、355 次工具命令完成。提前结束的五题中，三题获正式满分，一题有断言失败，一题验收补丁冲突。五题用满预算，均有断言失败。T38 局部测试报错后继续检查求值器，到 R36 三组 doctest 全过。T37 在 R35 得到列表模式缺失的回溯，之后可辨输出多为源码检查，冻结提交为空。

**可以怎样理解。**T38 和 T04 的部分轨迹符合收到局部失败反馈后继续修正并验证的过程。账本能确认工具产生了可返回的输出。模型实际读到了哪段输出、如何理解以及有无该反馈时结果会怎样，仍需另行验证。这个十题样本每题只跑一次。

**评分复核。**T04 题面示例把换行转为空格，模型提交也这样处理。冻结测试要求保留换行，冲突只涉及这一项。T16 的两个 `id0` 断言和 T37 的 26 个 Self 直接用例有题面依据。T32 的失败项来自上游 v2.6.0 回归测试，冻结题面只用发布说明的短标题指向这个改动。 [T04 题面示例](../tasks/batch50/nl2-justext/instruction.md#node-6-utility-functions) · [评分和失败断言](../runs/20261127-sample10/results.json) · [T32 代码对照](../runs/20261127-sample10/scope/T32/root-cause/diagnosis.json)

## 十题时间线

R 为生成请求号，E 为本题事件账本从 1 开始的行号。按完成事件的 `request_attempt` 归属，退出码描述整个命令，命令内测试仍可能失败。首次与末次均以留存输出可辨认为限。命令正文只留哈希，事件保留工具输出末尾最多 1,800 个字符。输出证明工具链生成了可返回的反馈，后续请求的正文与模型如何解读该反馈无法确认。源码中的测试文本只记作阅读。交互或脚本样例的完整命令与作者不明时记为无法确认。公开测试可在代理工作区运行，包括被代理编辑过的测试。最右列为冻结后的独立 Harbor 结果，文件数含缓存等提交条目。[执行版本](../configs/experiments/batch50-sample10-execution-20261127.json) · [逐题评分及 verifier 路径](../runs/20261127-sample10/results.json) · [逐题 controller 账本及 changes.json](../runs/20261127-sample10/model)

|题／请求·命令|首次可辨验证及首次可见失败|其后操作与末次验证|冻结交付／原分|
|---|---|---|---|
|[T19](../runs/20261127-sample10/model/T19/controller/events.jsonl)／11·10|R3–4 阅读公开例题，R5 显示四个过程。R6/E18 尝试启动解释器，路径或权限报错；R7/E21 运行表达式时过程名未绑定。|R8 启动解释器，R9 批量求值，R10/E30 交互得到 (2 4)、(5 4 2)。运行中无法确认官方 OK 总分。|R11 提前结束，仅 hw08.scm；1，官方 4/4 及完整性通过。|
|[T38](../runs/20261127-sample10/model/T38/controller/events.jsonl.gz)／37·38|R3/E9、E11 与 R4/E14、E16 各有两个命令。R6–9 输出实现阶段完成标记；R11/E37 首见公开 doctest 0/3，env 未定义。|R12 交互求值，R14–18 检查 tests.scm 的预期并得到 74 过、63 败；R22、25 在不同执行方式下得到不同计数。R34 仍有 16 个 doctest 失败，R35 检查可见名称，R36/E112 三组分别 28、8、3 项全过。|R37 提前结束，questions.scm 和 classes、eval_apply、forms 三个 Scheme 解释器 Python 模块；1，官方 28/28 及完整性通过。|
|[T33](../runs/20261127-sample10/model/T33/controller/events.jsonl.gz)／23·22|R12/E36 Seed 样例显示对象、类型及 OK；R13/E39 公开 core 测试 2 过，R15 另有 20 过。R16/E48 工具参数不兼容；首次可见测试失败为 R19/E57 的插件 test_from_input_with_data。|R20/E60 重现 web.ctx.env 缺失；R21/E63 同一事件既有一败也有两过。末次 R22/E66 用 git stash 暂时收起改动，公开测试仍见同名失败，随后恢复工作区。|R23 提前结束，2 个实现文件及 3 条 ruff 缓存；1，官方仅 3 项 F2P，全过，P2P 为空。|
|[T23](../runs/20261127-sample10/model/T23/controller/events.jsonl)／15·13|R2/E6 起点导入失败；R8/E22 已可导入 TinyDB。R9/E25 的 stdin 行为样例以 AssertionError 结束，失败表达式无法确认。|R10 查询，R11 存储和中间件，R12 数据库 repr，R13 ID 与查询结果，末次 R14/E40 输出 no explicit init works None。R9 原断言是否复测无法确认。R15/E41 后约 640 秒关闸，E42–45 冻结并拒绝冻结后工具探针。|R15 提前结束，21 条，含数据库、查询、表与存储实现；0，186 过、18 败。控制器退出码 0，结果为空，主动交卷意图无法确认。|
|[T07](../runs/20261127-sample10/model/T07/controller/events.jsonl.gz)／24·23|R12/E36 已改公开测试，R13/E39 在该工作区 55 过；R14/E42 同一命令显示 Solr 72 过、类型检查 35 个错误。|R15 检查并改动调用代码，R16 显示两个文件差异；R18 检查请求对象，R22/E66 公开测试 72 过，R23/E69 查看最终差异。|R24 提前结束，1630 条含缓存、实现及公开测试。原分 0，补丁冲突，正式断言执行 0 项。单文件复原后 33/33、诊断分 1。|
|[T04](../runs/20261127-sample10/model/T04/controller/events.jsonl.gz)／50·49|R6/E16 只有类型输出，具体检查无法确认；R7/E19 有 Hello World 输出，R13/E37 分节点检查。R14/E40 两段正文都判 bad、CONTENT 为空；R18/E52 首个明示失败的自测为 no_headings。|R15–17 检查密度和保留段落，R19 对比开关，R20/E58 输出 patched 且集成测试 7 过。R45/E133 再见正文未保留，R46 改按字符长度，R48 节点检查 6/6。末次 R50/E148 编译成功且本地测试到 100%。|R50 耗尽，121 条，含实现、停用词表及测试；0，40 过、21 败。|
|[T48](../runs/20261127-sample10/model/T48/controller/events.jsonl.gz)／50·50|R2/E6 起点导入失败，R3 离线取包失败；R10/E32 探测协程环境。写入后 R16/E50 首见实现导入 AsyncRetrying 失败，R18 又报名称缺失。|R19 导入成功，R20 同步样例通过，R21 异步样例失败，R24 asyncio/trio 显示 OK。R30 统计键缺失，R43 样例 stats ok。末次可辨执行 R48/E146 自写 test_synth 回调 1 败、12 过；R50/E150 查看该断言代码，无法确认再次执行。|R50 耗尽，16 条含同步、异步实现；0，113 过、11 败。|
|[T16](../runs/20261127-sample10/model/T16/controller/events.jsonl.gz)／50·50|R13–15 为反斜杠预期及字符串探查，无法确认调用了目标实现；R17/E51 离线找不到发行包。R44 列出三个目标，R45/E135 首见公开功能测试，词汇表构建找不到 make_id。|R46–48 查找调用和导入，R49/E147 显示 patched imports ok。R50/E150 公开测试 2 败、1 过，回溯已指向缺 get_node_source。|R50 耗尽，9 个文件含 nodes.py 和调用模块；0，117 过、5 败、5 跳过。|
|[T37](../runs/20261127-sample10/model/T37/controller/events.jsonl.gz)／50·50|R1/E3 缺 git；R7/E21、R21/E63 空输出。R30/E90 静态列出缺失方法，R34/E102 仅见 a=1，具体模型无法确认；R35/E105 首个明确运行反馈为缺 _list_schema 的异常。|R36–45 查看目录、源码、方法空段，R48/E144 再列缺项，R49 返回 1；R50/E150 最后可确认查看 validate_call 包装代码。R35 后无可确认的行为复测。|R50 耗尽，0 条差异；0，56 过、111 败。|
|[T32](../runs/20261127-sample10/model/T32/controller/events.jsonl.gz)／50·50|R1/E3 命令码 127，R2/E6 确认版本 2.6.0b1；R7/E21 只有 exit: 1 及路径，原因无法确认。R18 离线取包失败。首次明确的公开套件结果 R47/E141，CallableSchema 警告相关两个参数例失败，372 过、1 xfailed。|R48 查环境，末次 R49/E147 打印自选样例的 definitions 顺序，R50/E150 调用 curl 时找不到可执行文件。未见针对 discriminator 的复测。|R50 耗尽，0 条差异；0，正式测试 57 过、1 败，失败在 TypeAdapter definitions 的 discriminator。|

T38 的公开测试失败后再次运行同类检查，T04 在 R45 仍见正文未保留，R46 改用字符长度并重跑本地测试，两条时间线都支持“根据局部反馈继续修正并验证”的解释。T37 在 R35 后尚有 15 次获准生成，最后一次可确认的操作是查看 `validate_call` 包装代码。T37、T32 的空差异仅描述冻结状态。T32 的 R47 失败涉及 callable 默认值警告，官方唯一失败涉及 discriminator 缺失。五个耗尽预算的账本都记录第 51 次生成被拒，R50 工具输出之后没有获准的新生成。控制器在这五题保留的末条文本是网关的预算错误。[T38 账本](../runs/20261127-sample10/model/T38/controller/events.jsonl.gz) · [T04 账本](../runs/20261127-sample10/model/T04/controller/events.jsonl.gz) · [T37 账本](../runs/20261127-sample10/model/T37/controller/events.jsonl.gz) · [T32 账本](../runs/20261127-sample10/model/T32/controller/events.jsonl.gz)

T23 的 R15 网关收到 HTTP 200，约 640 秒后记录请求结束。控制器记录 `success`、退出码 0、空结果及 `final_message: null`。这些记录支持“正常退出且未留最终文本”，无法判断模型是否主动认定完成，也无法定位空结果是在上游还是在控制链产生。仍保留这题用于比较自测覆盖及可观测的结束方式。[T23 网关请求](../runs/20261127-sample10/model/T23/controller/requests.jsonl) · [T23 控制器摘要](../runs/20261127-sample10/model/T23/controller/controller-summary.json) · [T23 控制器结果](../runs/20261127-sample10/model/T23/controller/controller-result.json)

## 六道断言失败题的范围

下表按**实际阻断断言的行为**归组。每组给出冻结 instruction.md 原文片段、代表用例（省略 test_ 前缀）及参考提交在同一用例满足的行为。参考行为由冻结测试和已通过该测试的控制提交共同确定。明确指题面可推出被测行为。间接指功能有依据，具体边界或契约须推断。存疑指精确接口、异常或其他回归的题面依据弱。冲突指题面示例和测试期望要求不同结果。原分均保留。[失败用例及消息](../runs/20261127-sample10/results.json) · [参考提交、通过数与适配说明](../runs/20261127-sample10/prepaid-review.md) · [既有参考与空解控制](../runs/batch50-preflight)

### T04 · jusText · 21 项

参考 3.0.2 在相同验收中 61/61。[题面](../tasks/batch50/nl2-justext/instruction.md) · [冻结用例](../tasks/batch50/nl2-justext/tests/original-tests.tar.gz)

|范围／数|题面原文|代表用例与参考行为|
|---|---|---|
|题面与验收冲突 1|“uniformly handling line breaks, tabs, full-width spaces”。题面示例把 `'Hello\tWorld \u00A0\n'` 归为 `'Hello World '`。|normalize_newline_and_tab 输入 `'123 \n456\t\n'`，断言左侧是预期值 `'123\n456\n'`。3.0.2 满足该测试，模型返回 `'123 456 '`。测试保留换行，模型与题面示例均将其转为空格。|
|间接 4|“link density, length, and stopword density”|max_link_density、stopwords_high：短而有链接可为 bad，跨长度和密度边界分别取 neargood/good；单个阈值写明，组合优先级需推断。|
|存疑 1|“HTML Content Preprocessing and Encoding Recognition”|lxml_do_not_hold_context_from_previous_parsing：连续解析中对空输入抛 ParserError。|
|存疑 2|“Handling method for decoding errors”|unknown_encoding_in_strict_mode：参考可从 core 星号导入 JustextError 并捕获它；模型在测试寻找异常名时已失败。|
|间接／精确接口存疑 7|“PathInfo().append("p")”|empty_path、removing_element：参考提供 dom 和 pop，维护路径栈；导出类和 append 有例，内部属性与弹栈接口依据弱。|
|存疑 3|“structured paragraph objects”|basic：参考段落提供 tags_count；另两例同样先在该属性处中断。|
|间接 2|“identify all block-level elements”|inline_text_in_body：参考分出 5 段，包含块间行内正文，提交得到 3 段。|
|存疑 1|“get_stoplist(language_name)”|get_missing_stoplist：未知 Klingon 在参考中抛 ValueError，提交抛 FileNotFoundError。|

### T23 · TinyDB · 18 项

参考为 TinyDB 4.8.2 加本地打包适配，安装成功且 204/204。R12 显示的是数据库 repr，隐藏失败检查的是表的 repr；R13 的 ID 输出也没有验证星号导入后的内置 set。[题面](../tasks/batch50/nl2-tinydb/instruction.md) · [冻结用例](../tasks/batch50/nl2-tinydb/tests/original-tests.tar.gz) · [适配参考](../runs/20261127-sample10/compatible/T23)

|范围／数|题面原文|代表用例与参考行为|
|---|---|---|
|间接 2|“query = Query()['value'].exists()”|path_exists、path_and：参考允许 hash(where('asd')) 等裸路径，提交在比较哈希时抛 TypeError。|
|间接 1|“Array operations - test_any, test_all”|all：列表参数所列 don、john 均在候选序列时返回真，即使还含 greg。题例只直接演示谓词版 all。|
|明确 1|“assert query({'val': '4242'})”|subclass：自定义查询经属性路径后仍能调用 equal_double 并产生可用谓词。|
|存疑 1|“Custom storage - test_custom, test_read_once”|read_once：参考在一次读取和插入后累计读 3 次，提交 4 次；题例未给读次序。|
|间接 3|“Dictionary update - test_update, test_update_all, test_update_returns_ids”|update_all 与 yaml：省略条件时参考更新全表；题例有 test_update_all 名称，实际演示带条件。|
|间接 1|“JSONStorage(path, encoding="cp936")”|encoding：用另一编码 cp037 读取时参考抛 JSONDecodeError；题例明确同编码往返。|
|明确 2|“table.remove(where('int') == 1)” 和 “assert not table._query_cache.lru”|lru_cache：remove 后清空查询缓存，即使表中没有匹配记录。|
|间接 1|“assert db.search(query) == [{'name': 'foo', 'value': 42}]”|query_cache：调用者给前次结果列表追加 1 后，参考仍返回独立结果；题例没有追加步骤。|
|存疑 2|“Table attributes - test_table_name, test_table_repr”|table_repr：参考含 name、total、storage 的指定格式；题例仅断言 name。|
|存疑 2|“Non-Mapping type raises an error”|insert_invalid_type_raises_error：参考异常含大写 Mapping，提交异常类型正确、文案小写。|
|间接／导出范围存疑 2|“IDs remain unique” 和 “assert 'table1' not in db.tables()”|unique_ids、drop_table：参考能在测试的多次星号导入后调用内置 set(ids) 和 set()；提交先撞上操作函数 set 的参数要求。这两项无法证明 ID 重复或删表失败。|

### T48 · tenacity · 11 项

参考 9.1.4 通过 124/124。R24 与 R43 说明至少有异步和统计样例可工作，不能由此推出整个异步接口或统计归属均正确。[题面](../tasks/batch50/nl2-tenacity/instruction.md) · [冻结用例](../tasks/batch50/nl2-tenacity/tests/original-tests.tar.gz)

|范围／数|题面原文|代表用例与参考行为|
|---|---|---|
|间接／导出路径存疑 6|“from tenacity import AsyncRetrying, RetryError, retry, retry_if_exception, retry_if_result”|retry_with_async_result、retry_with_async_exc：参考在 tenacity.asyncio 也提供 result 和 exception 谓词，可组合使用；题面示例从顶层导入。四项和两项分别在查找名称时中断。|
|间接 1|“async for attempt in tasyncio.AsyncRetrying”|async_retying_iterator：参考拒绝普通同步迭代并抛 TypeError，题面直接展示异步用法。|
|存疑 2|“through the decorator (`@retry`)”|retry_preserves_argument_defaults：参考同步、异步包装器都保留 __defaults__、__kwdefaults__；提交先在位置默认值断言失败。|
|函数属性明确／额外归属间接 2|“Each function decorated with `@retry` maintains a `statistics` attribute”|retry_function_attributes：参考让函数的 statistics 保留最近运行值，同时使函数.retry.statistics 为空；两次失败均在后一个约束。|

### T16 · Sphinx · 5 项

|范围／数|题面原文|代表用例与参考行为|
|---|---|---|
|明确 2|“otherwise `(document.settings.id_prefix or "id") + <serial>`”|make_id：空前缀的两个回退例参考返回 id0，提交返回 id-0。|
|目标明确、辅助路径间接 2|“yield type-specific translatable messages”|extract_messages 的两个 line-2 例：参考可处理含行节点的消息，提交在 get_node_source 缺失处中断，尚未比较消息值。|
|范围存疑 1|“Restore only `extract_messages`, `make_id`, and `split_explicit_title`”|apply_source_workaround_literal_block_no_source：参考能完成字面块来源修复；直接调用另一接口，和前两例共享缺失辅助函数。|

原版 nodes.py 单文件控制 122 过，Graphviz 相关 5 跳过也见于参考。文件级充分性不能证明三个指定函数是全部必要改动。[题面及测试](../tasks/batch50/feature-sphinx-doc__sphinx.e347e59c.test_util_nodes.08cdc62d.lv1) · [范围控制](../runs/20261127-sample10/scope/T16)

### T37 · Pydantic Self · 111 项

|范围／数|题面原文|代表用例与参考行为|
|---|---|---|
|明确 16|“Support `Self` through lists, unions, named tuples”|recursive_model：参考能构造含联合的递归模型；提交缺 _union_schema。|
|明确 2|同上 “through lists”|self_type_with_field：参考支持列表字段，提交缺 _list_schema。|
|明确 2|同上 “named tuples”|self_type_in_named_tuple：参考能构造命名元组模式，提交缺 _namedtuple_schema。|
|明确 2|“`type[Self]` must validate subclasses of the resolved model type”|type_of_self：参考处理子类类型，提交缺 _subclass_schema。|
|明确 4|“raises `PydanticUserError` stating that `typing.Self` is invalid in this context”|invalid_validate_call：参考拒绝非法签名并给出指定错误；提交先遇到 validate 未定义。|
|兼容性间接、具体回归范围存疑 85|“Produce finite, reusable JSON schemas for recursive annotations” 及 “Existing `TypeAdapter`, `BaseModel.model_validate`, and `model_dump` behavior must remain compatible”|deprecated_fields 等 73 项因生成 list 的 JSON Schema 缺方法而中断；model_title_generator_returns_invalid_type 等 12 项虽显示正则不匹配，实际收到的也是同一缺方法错误。参考能生成模式并到达各自字段／标题预期。这 85 项来自 titles（80）和 deprecated_fields（5），不能逐项归因为 Self。|

联合、列表、命名元组和非法上下文均有明确目标，故保留作“已有直接故障线索、预算耗尽、无最终交付”的行为对照；111 项只作为整套回归计数。[题面及测试](../tasks/batch50/feature-pydantic__pydantic.e1dcaf9e.test_types_self.3ae7e16d.lv1) · [参考与空解](../runs/batch50-preflight/feature-pydantic__pydantic.e1dcaf9e.test_types_self.3ae7e16d.lv1)

### T32 · Pydantic 发布更新 · 1 项

题面只列出上游 PR #8583 的短标题，提示要调整生成 schema 时的定义顺序。PR 正文说明，实际要修的是嵌套联合类型的 OpenAPI `discriminator` 丢失。原验收直接复用了这个 PR 的回归用例，也是本题唯一一条检验目标改动的用例。冻结环境断网，起始仓库中也没有新增的目标用例。R47 的公开失败涉及 callable 默认值警告，R49 的键序样例没有检查 `discriminator`。 [冻结题面](../tasks/batch50/evo-pydantic__pydantic_v2.6.0b1_v2.6.0/instruction.md#L86) · [上游 PR](https://github.com/pydantic/pydantic/pull/8583) · [上游用例](https://github.com/pydantic/pydantic/pull/8583/files)

`definitions_schema` 按内部定义列表的顺序生成类型。原起点先生成父对象，判断分支是否都拥有 `type` 别名时拿不到子对象定义，于是省略 `discriminator`。参考补丁在 `clean_schema` 里加两行，反转这个列表，使本例中的子对象先生成。离线对照用同一重建镜像，只挂载这一处两行改动，字段和映射恢复，原测试从 57/58 到 58/58。排除争议用例的单独诊断是 57/57，覆盖的是剩余回归。上游后来回退了这版反转实现，本题的目标版本仍是 v2.6.0。若出新版题，补清嵌套联合类型的输出要求即可保留该用例。 [最小代码对照](../runs/20261127-sample10/scope/T32/root-cause/diagnosis.json) · [同镜像原提交复跑](../runs/20261127-sample10/scope/T32/diagnosis.json) · [上游回退](https://github.com/pydantic/pydantic/pull/8718)

### T07 · 补丁冲突单列

评分脚本先要把测试区恢复到起点，再应用官方测试补丁，最后才启动测试。正式日志显示恢复步骤依赖的 Git 仓库元数据不可用。模型编辑过的 `openlibrary/tests/solr/test_update_work.py` 留在评分区，补丁找不到预期的原始代码，脚本就在启动测试之前退出。既有无模型诊断恢复了该文件，另 1629 条改动的前后指纹逐项一致，官方 33 项全过。正式运行和诊断的镜像 ID 不同，历史原分仍记 0。R13 的 55 过、R22 的 72 过来自代理工作区的两次公开选测。 [评分脚本](../tasks/batch50/pro-internetarchive__openlibrary-b4f7c185ae5f1824ac7f3a18e8adf6a4b468459c-v08d8e8889ec945ab821fb156c04c7d2e2810debb/tests/test.sh#L97) · [正式补丁错误](../runs/20261127-sample10/model/T07/jobs/model/pro-internetarchive__openlibrary__KTJidYH/verifier/test-stdout.txt) · [诊断记录](../runs/20261127-sample10/T07-diagnostic.json)

## 核对与磁盘占用

读入两份明文账本和八份 gzip 账本，逐题核对请求网关、命令完成事件、冻结点、提交指纹和验收分数。生成号均从 1 连续至冻结计数，合计 360 请求、355 个 `task_exec_finished` 事件。原生满分 3 题。六题隐藏断言失败数依次为 T04 21、T23 18、T48 11、T16 5、T37 111、T32 1。T07 的独立诊断另列。十个冻结题包登记的 167 个文件逐一通过 SHA-256 校验。

本次复核直接读取原始证据，在内存中展开 gzip 与测试归档，未创建解压目录或重放副本。按 `du -sk` 分配块口径，两份交付文档合计 32 KiB，本次更新净增 4 KiB。模型调用与费用均为零。[同题对照清单](../archive/project-history-20261127/sample10-small-model-comparison-20261127.md)
