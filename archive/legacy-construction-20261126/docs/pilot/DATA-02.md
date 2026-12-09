# DATA-02 本地仓库扫描与摘要题卡

> 历史归档，2026-11-26：此路线已停止作为主线；旧配置和脚本不应直接执行。完整轨迹、重复日志与临时题包已清理，部分元数据无损压缩。文中先前的保留/可回放描述为历史状态，当前可用性以归档根目录 README 和 retention-summary.json 为准。

状态：已实现 [Harbor 任务](../../tasks/pilot/DATA-02/instruction.md)，已登记 pilot。最终独立 trial 确认 oracle 原始 reward=1（88/88）、nop=0、半成品=0（84/88）；半成品通过全部三个公开示例并触发指定 A4 断言。预估 L2 中上，真实模型试跑及调用次数仍未验证。

## 来源证据与采用结论

**原题属于从零开发；本题选择改编。** 原题覆盖整个 GitIngest Python 项目，本题提取“本地目录输入 → 按规则选择文件 → 提取文本和 Notebook → 在预算内输出结构与摘要”的完整流程。删除远程服务及内部 Python 接口兼容要求，并明确原题未完全规定的过滤顺序、转换格式和输出协议。来源是 benchmark 的实际任务，不是仅供参考的应用链接。

以下证据固定到 NL2RepoBench 提交 `781a1da1ee41fb8edb0bed22f586d69111610edf`。

| 证据 | 已核实内容及证据边界 |
| --- | --- |
| [原始 start.md](https://github.com/multimodal-art-projection/NL2RepoBench/blob/781a1da1ee41fb8edb0bed22f586d69111610edf/test_files/gitingest/start.md)，Natural Language Instructions | 要求创建 Python GitIngest 项目，覆盖多平台仓库克隆、分支/提交/子路径、私有 Token；本地扫描、大小限制、包含/排除模式、Gitignore；文本、Notebook 和二进制处理；CLI/Web API；示例和测试。另要求可安装包、依赖声明、统一 Python API、FastAPI 请求处理等。 |
| 同文档 Environment Configuration、Architecture、API Usage Guide | 文档列 Python 3.9.23，包含 click 8.1.8、pathspec 0.12.1、FastAPI 0.116.1、pydantic 2.11.7、tiktoken 0.11.0、pytest 等依赖；目录树是待实现结构说明，不能当作已有源码。API 指南规定 `ingest_query` 产生摘要、目录结构和内容，Notebook 支持 code/markdown/raw 及可选输出。 |
| [项目说明](https://github.com/multimodal-art-projection/NL2RepoBench/blob/781a1da1ee41fb8edb0bed22f586d69111610edf/readme.md) 与 [生成入口](https://github.com/multimodal-art-projection/NL2RepoBench/blob/781a1da1ee41fb8edb0bed22f586d69111610edf/openhands/openhands_app.py#L104-L201) | README 明确评测从零生成可运行仓库。入口新建 UUID/workspace，将任务 Markdown 复制进去，再提示按照 start.md 实现整个项目；未复制 GitIngest 应用或项目骨架。通用运行镜像使用 Python 3.12，与任务文档的 3.9.23 环境说明不同。 |
| [测试命令](https://github.com/multimodal-art-projection/NL2RepoBench/blob/781a1da1ee41fb8edb0bed22f586d69111610edf/test_files/gitingest/test_commands.json)、[测试文件清单](https://github.com/multimodal-art-projection/NL2RepoBench/blob/781a1da1ee41fb8edb0bed22f586d69111610edf/test_files/gitingest/test_files.json)、[计数](https://github.com/multimodal-art-projection/NL2RepoBench/blob/781a1da1ee41fb8edb0bed22f586d69111610edf/test_files/gitingest/test_case_count.txt) | 命令依次安装当前项目、gitpython、loguru/strenum/eval-type-backport，再执行 `pytest --continue-on-collection-errors tests`；清单为 tests，声明总数133。计数不证明这些测试已成功执行。 |
| [测试阶段](https://github.com/multimodal-art-projection/NL2RepoBench/blob/781a1da1ee41fb8edb0bed22f586d69111610edf/openhands/post_processor.py#L265-L305) 和 [分数分析](https://github.com/multimodal-art-projection/NL2RepoBench/blob/781a1da1ee41fb8edb0bed22f586d69111610edf/openhands/post_processor.py#L429-L543) | 生成代码经过清理后复制到基于 `ghcr.io/multimodal-art-projection/nl2repobench/gitingest:1.0` 的评测镜像；执行测试命令，从 pytest 输出统计通过数，成功率以声明总数为分母。不是本项目的二值 reward。 |

**仍缺的原题证据：**公开文件树中 gitingest 目录只有上述四个任务文件，没有实际 tests 源码、专属环境 Dockerfile、初始容器文件快照或 trial 结果。本轮未拉取上游评测镜像；133项断言内容、镜像完整预装依赖和镜像内文件状态待核实。可确认公开生成入口属于从零开发，但不能声称逐项复现上游验收，亦不推断隐藏测试覆盖了文档所有要求。

## 原要求与本题取舍

本表的精确协议均为本题新增设计，不冒充原始要求。

| 原题已有要求 | 本题保留 | 删减或收窄及理由 | 新增约定及理由 |
| --- | --- | --- | --- |
| 本地目录和远程 Git 仓库输入 | 本地目录完整扫描流程 | 删除远程克隆、认证、分支/提交、远程子路径；避免网络、私有凭证和平台可用性影响评分 | 绝对路径根目录，无需 Git 初始化；任意 cwd 可调用 |
| 包含/排除模式及 Gitignore | CLI 包含/排除；根和子目录 .gitignore、否定与目录规则 | 不读全局 Git 配置或 .git/info/exclude，不测试跟踪状态；限制模式语法以公开规则独立实现 | 明确两套模式语义、优先级及不可重新包含已忽略父目录 |
| 扫描结构、文件内容、摘要 | 三者同一选择结果，顺序确定 | 不复制美术目录树或自然语言措辞，不做 token 估算；避免格式和分词库绑定 | JSON 文件记录、目录路径列表、精确字节统计 |
| 文件大小限制、二进制跳过、多格式 | UTF-8 文本、空文件、二进制跳过、原始字节大小上限 | 删除多编码猜测和单文件智能截断；它们缺少唯一质量标准 | 大于上限跳过，等于接受；固定二进制判定及跳过原因 |
| Notebook code/markdown/raw 转换及输出控制 | 三类 cell 转为可读文本 | 固定不含 outputs、执行计数或 metadata，不执行 Notebook；保留主要阅读价值，减少渲染差异 | 源码字符串/字符串数组等价，确定的 cell 分隔格式，损坏 Notebook 单文件隔离 |
| 聚合提取结果，原文有各种处理限额 | 文件转换后统一汇总 | 不复刻内部常量及历史输出格式 | **新增总内容预算**：按路径排序、逐文件完整纳入或跳过，后续小文件继续；考查过滤、转换和汇总的一致性 |
| CLI、Web、安装包和统一 Python API | 可启动的公开 CLI | 删除 Web、S3、认证、异步任务和 pip 包/API 内部布局要求；它们不是离线扫描流程必要环节 | 仅固定可执行入口及 JSON，不约束模块名、框架或函数 |
| 示例、测试和错误处理 | 提供公开示例，错误可观察 | 不要求 agent 自建 pytest 套件；不沿用源码导入式评分 | 出题侧确定性黑盒验收、失败行为 ID、二值 reward、进程超时 |

符号链接一律不跟随、输入保持不变、每次重新反映输入变化属于新增运行边界。这样避免目录环、仓库外数据泄漏和隐含缓存协议；不增加持久数据库、守护进程或额外子命令。

## 难度上限与推荐范围

核心依赖是：忽略规则决定候选集；候选集经类型识别和 Notebook 转换决定内容字节数；内容字节数与路径顺序共同决定预算选择；最终文件集又约束目录列表及全部摘要数字。局部实现正确仍可能产生整体不一致，例如按原 Notebook JSON 大小消耗内容预算、先预算后忽略，或把已跳过文件算入摘要。

| 版本 | 行为及可观察深度 | 预估与取舍 |
| --- | --- | --- |
| 基础版 | 递归列举 UTF-8 文件，单文件大小限制，输出内容 | L1。常见遍历模板足以完成，过滤和格式之间依赖较少；不推荐作为本题最终范围。 |
| 推荐版 | 分层 Gitignore/CLI 过滤 → 二进制与 Notebook 提取 → 总预算 → 文件、结构、摘要一致；修改输入后再运行 | L2 中上。多模块结果互相约束，但所有需求一次给定，仍是一次交付；重复调用不构成工程需求演进。无需网络或额外服务，验收稳定。 |
| 可再加深的增量版 | 首次生成持久清单；后续增删改文件、修改忽略规则，再报告 added/changed/deleted，并保证增量产物等同全量重建 | L2 上沿，未自动成为 L3。可经两次 CLI、清单恢复和全量对照验收，考查依赖失效与跨运行一致性；但缓存、清单版本、差异定义均为原题没有明确要求的新产品协议。本轮不选。 |
| 真正阶段演进版 | 先交付摘要格式，再发布新需求要求兼容旧输出、迁移状态并修复前阶段缺陷 | 可能成为 L3，但需要 Harbor 多阶段需求发放与阶段产物保留机制；现有单题静态 instruction/一次 verifier 无法直接表达。它改变评测形式，本轮不采用。 |

推荐版已经取到本地扫描核心内、无需引入新服务的较高深度。继续加入远程 Git/认证会增加环境成本；加入全栈页面主要扩展接口宽度；加入全套内部 API 兼容会变成复刻工程。这些都不如推荐版的行为依赖清晰。

**强模型模板风险：**强模型可能用遍历、JSON 和 pathspec 很快搭出主体，本题不保证耗尽8次调用。真正检查点是模式作用域、忽略父目录、UTF-8 字节边界、转换后预算和跨输出一致性。隐藏输入使用相同公开规则换目录结构、名字、文本、cell 源表示及限额，不能靠公开样例常量通过。任务本身为 L2；执行中的数据处理阶段有依赖，但没有分阶段需求变化。实际模型调用数、成功率和最终等级等待试跑。

## Harbor 环境与评分设计

已对照 CLI 烟雾题（历史引用未保留，见归档清理清单）、Web 烟雾题（历史引用未保留，见归档清理清单）、两题的环境/测试入口、README（历史引用未保留，见归档清理清单）、runner（历史引用未保留，见归档清理清单）、smoke（历史引用未保留，见归档清理清单） 和 [pilot](../../configs/experiments/pilot.yaml)。CLI 烟雾题通过子进程检查 JSON；Web 题通过无头 Chromium 交互。两者最终写 `/logs/verifier/reward.txt`。本题采用 CLI 黑盒路径。

实现目录为 `tasks/pilot/DATA-02/{instruction.md,task.toml,environment/,solution/,tests/}`。初始 `/app` 为空，提供 Python 3.12、Node 22、现有 harness 工具，另预装 pathspec==0.12.1 和 Git（bookworm 发行版包）。它们只是可用工具，不规定使用，也不预装 gitingest 包或源码。公开输入放 `/fixtures/repo-basic`、`/fixtures/repo-notebook`、`/fixtures/repo-budget`，由下文三个示例精确定义；不放预期输出、参考实现或隐藏数据。

采用 1 CPU、2G、agent 120秒、verifier 600秒、构建600秒。验证器总时限由设计稿建议的120秒增至600秒：88次 CLI 调用每次允许5秒，需留足批量预算，避免误拒绝单次均合规的实现；超时应用会在首次单次超时后立即停止并评分0。已登记现有 Claude Code/deepseek-flash/B=8，runner --list 可读取；真实模型尚未试跑。

参考解只进入 oracle 阶段；隐藏目录、断言和预期只进入 verifier。每个检查以确定输入构造临时目录，经公开命令读取 stdout/stderr/退出码，不导入应用内部模块。全部必做行为通过 reward=1，否则0，不按上游133项折算。日志使用 A1–A12 标识。缺入口记录 `FAIL app_missing`，应用非零退出、超时或输出不符记录对应行为；临时目录/测试数据构造/验证器工具故障记录 `ERROR verifier_environment`，不伪造有效0分。已独立运行 oracle、nop 和临时副本半成品，结果及日志见末尾。初始镜像检查确认 /app 为空，无 /solution、/tests 或 gitingest 包；Git 2.39.5、pathspec 0.12.1 可用，只有八个公开输入文件。

## 推荐 Agent 可见题面

### 目标和入口

从零开发一个离线仓库摘要 CLI。输入本地目录，根据忽略和筛选规则提取文本及 Notebook，在内容预算内输出 JSON 摘要。不得执行输入代码或 Notebook，不需要远程仓库、HTTP 服务或自然语言生成模型。

Linux 初始环境提供 Python 3.12、Node 22、Git 和 Python pathspec==0.12.1，没有应用实现。实现语言、模块布局和算法自由；运行时不能依赖外部网络。

交付可执行 `/app/repo-digest` 及必要文件，从任意工作目录直接运行，无额外安装或构建：

```sh
/app/repo-digest ROOT [--include PATTERN ...] [--exclude PATTERN ...] \
  [--max-file-bytes N] [--max-total-bytes N]
```

ROOT 为已存在的绝对目录路径，可以含空格或 Unicode。include/exclude 可重复，出现顺序不影响结果。两个 N 都是十进制非负整数，范围0–10,000,000，默认均为1,000,000。可选参数可在 ROOT 后任意排列。成功在5秒内退出0，stdout 只写一个 UTF-8 JSON 对象，诊断可写 stderr。无效 ROOT、缺参数、非整数或越界限额在5秒内退出2，stdout 为空，stderr 含 `invalid_input`。不约定其余诊断措辞。

评测目录至多200个普通文件（含 .gitignore），总原始字节不超过6 MiB，深度不超过10层；无并发改动、权限故障、硬链接、设备文件。每次运行必须反映当前目录内容和规则，不依赖前一次结果。不要创建、删除或改写 ROOT 内的任何路径，包括隐式 git init；输入可以是非 Git 目录，也可以有 .git 元数据。

### 选择文件

所有输出路径都相对 ROOT，使用 `/`，不带开头 `/` 或 `./`，保留名字的大小写、空格与 Unicode。路径各组件非空且不为 `.`、`..`，不含反斜杠、控制字符或 glob 特殊字符 `*?[]!#`。排序按完整相对路径的 Unicode 码点字典序，区分大小写，不按遍历顺序或 locale 排序。

依次执行以下规则：

1. 不跟随任何符号链接，文件链接、目录链接、断链都静默排除；不读取目标。任何层级名为 `.git` 的文件或目录以及所有 `.gitignore` 控制文件本身都不进入结果；其余点文件按普通文件处理。空目录不输出。
2. 应用 ROOT 及子目录的 `.gitignore`。只读 ROOT 内真实普通文件形式的 .gitignore；不读 ROOT 之外父目录、全局配置、.git/info/exclude，不依据 Git 跟踪状态改变行为。即使 CLI include 没匹配 .gitignore，它仍生效。
3. 对未被忽略的普通文件，应用 CLI include/exclude。没有 include 表示全部候选；有 include 时至少匹配一个才保留；匹配任意 exclude 一律排除。CLI include 不能覆盖 Gitignore，排除优先于包含。CLI 模式仅筛文件，不能因为目录未匹配 include 而停止下探。

Gitignore 支持以下公开子集；不会给出其他语法：

- UTF-8、LF 分行，空行和首字符为 `#` 的行忽略；规则行不含前后空白、反斜杠转义或方括号字符类。
- 非 `!` 规则排除，`!` 前缀规则取消先前排除。同一文件内最后一个匹配规则生效；更深目录 .gitignore 对其子树优先于祖先规则；模式相对其所在目录。
- 去掉 `!` 和末尾目录 `/` 后，若模式有开头或中间 `/`，按该 .gitignore 所在目录锚定；否则可以匹配其下任意层级的单个名字。开头 `/` 只作锚定。
- 末尾 `/` 仅匹配目录；不带末尾 `/` 可以匹配文件或目录。目录一旦被忽略，它的所有后代均排除，不能靠后代的否定规则恢复；必须先用规则恢复该父目录，才可能恢复里面的文件。
- `*` 匹配不含 `/` 的零个或多个字符，`?` 匹配一个非 `/` 字符。`**/name` 可以匹配任意层级含当前层的 name，`a/**/b` 中 `**/` 可以匹配零层或多层目录，`a/**` 匹配 a 内所有后代。双星号只出现在这些完整路径段位置。

例如 `*.tmp` 后接 `!keep.tmp` 会保留 keep.tmp；但 `build/` 后接 `!build/keep.txt` 不会恢复 keep.txt。这与 Gitignore 对已排除父目录的规则一致。

CLI 模式与 Gitignore **不同**：对完整相对文件路径作区分大小写的匹配，`*` 匹配任意长度字符（含 `/`），`?` 匹配一个字符（含 `/`）；其余字符都是字面值。不测试其他通配语法。因此 CLI `*.py` 同时匹配 `main.py` 和 `src/main.py`，`src/*` 也匹配 `src/lib/a.txt`。这些模式只决定筛选，不参与 Gitignore 否定规则。

### 内容提取与预算

对完成上述筛选的普通文件，按相对路径升序逐个处理。`size_bytes` 为该文件原始字节数。以下优先级同时决定唯一跳过原因：

1. 原始大小大于 max-file-bytes：跳过，reason=`too_large`；等于上限继续。
2. 全部字节中含 NUL（0x00），或不能严格解码为 UTF-8：跳过，reason=`binary`。其他有效 UTF-8 控制字符不自动判为二进制。UTF-8 BOM 若存在，作为 U+FEFF 内容保留；普通文本逐字节对应解码，不做换行归一化。
3. 小写扩展名 `.ipynb` 的文件按下述 Notebook 规则转换；不合法则跳过，reason=`invalid_notebook`。其他文件都是 kind=`text`，content 为严格解码结果；空文件合法。
4. 令 content_bytes 为最终 content 的 UTF-8 编码长度。若把完整文件纳入后会超过 max-total-bytes，跳过，reason=`budget`；否则纳入并累加。**预算针对转换后的内容字节，不是原始文件大小、字符数或 JSON 转义长度。** 不截断单个文件，不从中间截 cell。预算不足跳过一个文件后，仍继续尝试后续文件；空内容即使预算为0也可纳入。

被符号链接/控制文件/Gitignore/CLI 筛掉的路径完全不出现在 files、skipped 或统计中。只有完成筛选后的普通文件才可能进入 files 或 skipped。

Notebook 是一个 JSON 对象，`nbformat` 必须为 JSON 整数4，`cells` 必须为数组；每个 cell 必须是对象，cell_type 必须为 code、markdown、raw 之一，并含 source。source 可以是字符串或全为字符串的数组，数组无分隔直接拼接；其他形式无效。JSON 无法解析、缺字段或任何 cell 不合法，整个文件按 invalid_notebook 跳过，不能输出部分 cell。额外字段、outputs、metadata、nbformat_minor 和 execution_count 不影响转换，不需要验证；不执行任何 cell。

按原顺序转换各 cell：拼接后的 source 恰为空字符串则省略；否则追加 `# %% [TYPE]\n`，再原样追加 source，如果 source 不以 LF 结尾则再补一个 LF。TYPE 是原 cell_type，小写。cell 之间不额外加空行。所有片段拼接为 content；输出 kind=`notebook`，路径仍为原 .ipynb。全空 cells 转为空内容。

### JSON 输出

顶层四个字段固定如下，字段顺序及 JSON 空白自由。不要额外添加字段；整数不以浮点数代替。

```json
{
  "files": [
    {"path":"a.txt","kind":"text","size_bytes":3,"content_bytes":3,"content":"abc"}
  ],
  "skipped": [],
  "tree": ["a.txt"],
  "summary": {"files_count":1,"skipped_count":0,"source_bytes":3,"content_bytes":3}
}
```

- files 只列纳入的文件，每项字段固定为 path、kind、size_bytes、content_bytes、content，按 path 升序。
- skipped 每项固定为 `{"path":"b.txt","reason":"budget"}`，只列提取/预算阶段跳过的文件，按 path 升序。
- tree 是纳入文件及其所有非 ROOT 祖先目录组成的无重复路径数组，目录路径带末尾 `/`，文件不带；整体按字符串升序。例如只纳入 `src/lib/a.py`，tree 为 `["src/","src/lib/","src/lib/a.py"]`。不含仅有 skipped 或被过滤文件的目录。
- summary.files_count、skipped_count 分别是两个数组长度；source_bytes 是 files 中 size_bytes 之和；content_bytes 是 files 中 content_bytes 之和。不计 skipped，不计路径、目录和 JSON 包装字节。
- 空目录、全被过滤、全被跳过均允许成功：files/tree 为空，相关统计为0；skipped 是否为空按规则决定。

同样输入和参数必须产生结构上相同的 JSON，不含当前时间、绝对 ROOT、随机 ID 或遍历顺序。隐藏用例可以改变名字、内容、目录结构、大小限额、操作顺序，以及两次运行之间的文件与忽略规则，遵循上述范围。未规定的参数、模式语法、非法 .gitignore 编码及异常文件系统情况不在验收范围。

### 公开示例

镜像提供以下三个目录，只含列出的输入；文本写法中的 `\n` 表示一个 LF。

**示例1：普通扫描。** `/fixtures/repo-basic` 含 a.txt=`abc`、src/b.py=`print(1)\n`、drop.tmp=`x`，以及 .gitignore=`*.tmp\n`。

```sh
/app/repo-digest /fixtures/repo-basic
```

预期：files 依次为 a.txt 和 src/b.py，原样内容，kind 都是 text，size_bytes/content_bytes 分别为3、9；skipped=[]，tree=`["a.txt","src/","src/b.py"]`；summary 为 files_count=2、skipped_count=0、source_bytes=12、content_bytes=12。

**示例2：Notebook。** `/fixtures/repo-notebook` 只含 n.ipynb，其原始字节恰为以下单行 ASCII，末尾没有换行：

```json
{"nbformat":4,"cells":[{"cell_type":"code","source":["print(1)\n"],"outputs":[{"text":"ignore"}]}]}
```

```sh
/app/repo-digest /fixtures/repo-notebook
```

预期：只纳入 n.ipynb，kind=notebook，content=`# %% [code]\nprint(1)\n`，content_bytes=21，size_bytes 和 summary.source_bytes 均为上面那行 JSON 的实际原始字节数；tree=`["n.ipynb"]`，skipped=[]，summary.files_count=1、skipped_count=0、content_bytes=21。

**示例3：预算不足后继续。** `/fixtures/repo-budget` 只含 a.txt=`abc`、b.txt=`wxyz`、c.txt=`de`，均无末尾换行。

```sh
/app/repo-digest /fixtures/repo-budget --max-total-bytes 5
```

预期：纳入 a.txt、c.txt；跳过 b.txt，reason=budget；tree=`["a.txt","c.txt"]`；summary 为 files_count=2、skipped_count=1、source_bytes=5、content_bytes=5。文件内容及各自大小仍按通用 schema 输出。

## 需求到验收

下表属于出题侧验收计划。A1–A12 覆盖上面每项必做行为；示例预期不要求文本级 JSON 字符串相等。

| ID与需求 | 输入或公开操作 | 预期观察结果 | 边界与防误拒绝 |
| --- | --- | --- | --- |
| A1 入口、退出和独立启动 | 从不同 cwd 调用入口，ROOT 含空格/中文，重排选项，跑三个公开示例 | 5秒内退出0，stdout 一个正确 JSON | 不要求 Python 实现、不检查函数/目录布局；诊断允许 stderr |
| A2 递归、路径与文本 | 多层目录、同名文件、中文和空格、点文件、空目录；内容含 CRLF、Unicode、BOM、无末尾 LF及空文件 | 完整相对路径和精确内容；大小按原始 UTF-8 字节；空目录不出现 | 按码点排序；JSON 转义方式、键顺序、空白不影响结果 |
| A3 控制文件和链接 | .git 是文件/目录；各层 .gitignore；指向内部文件、外部文件、循环目录和断链的 symlink | 所有控制/链接路径静默消失，无越界内容，无环；输入前后文件、链接及字节不变 | 不要求扫描链接目标或输出警告；不比较 atime |
| A4 Gitignore 作用域与否定 | 根规则 `*.tmp`、`!keep.tmp`；子目录规则恢复自己的 local.tmp；另测根锚定、末尾目录 /、`?`、`**`、最后匹配规则 | 被恢复文件出现；子规则只影响本子树，根锚定不误伤别处，目录规则不误排同名普通文件 | 按公开语法构造；可用独立 Git 临时副本对照符合本题边界的规则，不读取应用内部 |
| A5 忽略父目录与 CLI 交互 | `build/` 加 `!build/keep.txt`；另测先恢复父目录；include只匹配深层文件、exclude同时匹配、重复include/exclude换序 | 未恢复父目录时子文件始终缺席；恢复后按各规则判定；CLI不恢复Gitignore、不提前剪掉深层路径 | CLI星号跨 `/`，Gitignore星号不跨；不将两套规则混作一种 |
| A6 原始大小与二进制 | 分别大小N−1/N/N+1；N=0；含NUL、非法UTF-8、有效UTF-8控制字符；超大且二进制的文件 | 等于接受，超过too_large优先；其他二进制binary；有效UTF-8文本保留 | 不用扩展名猜二进制；两个失败条件只要按规定优先级给唯一原因 |
| A7 Notebook 合法转换 | code/markdown/raw混排；source字符串和数组等价；空source、仅空白、已有/无末尾LF；outputs放大和变更 | 逐cell精确转换，source表示和outputs变化不改变转换内容；raw/markdown也保留，文件名不改 | 检查原始size变化但转换字节和预算不变；不要求执行、导入nbformat或生成可执行.py |
| A8 Notebook 错误隔离 | 无效JSON、nbformat为bool/3/4.0、缺cells、未知类型、source含非字符串；坏cell放在正常cell之后 | invalid_notebook，整文件无部分内容；同目录正常文件继续处理 | 超大或二进制Notebook按A6优先；不对额外metadata/outputs增加题面没有的校验 |
| A9 总预算顺序与计量 | 文件创建顺序与路径排序相反；中文2–4字节字符；Notebook原始很大但转换短；空内容；各限额组合 | 按路径、转换后UTF-8字节、整文件贪心；恰好用满允许；跳过大的继续小的，预算0允许空内容 | 不接受字符数或原始Notebook大小替代；不要求相同内部读取顺序 |
| A10 结果一致性 | 混合纳入、too_large、binary、invalid_notebook、budget以及已过滤文件；重复扫描 | files、skipped、tree和summary完全一致；数组固定顺序，无绝对路径和时间 | 从公开内容独立算计数/字节，不匹配美术树或摘要文案；默认值和显式默认值等价 |
| A11 输入改变后的重新扫描 | 同一路径先扫描，再改写/删除/新增文件，改根或子.gitignore，换限额再扫描 | 后次结果只反映新输入；旧内容/旧路径消失，树和统计一起更新 | 每次新进程，不要求持久缓存；不规定怎么实现重扫，只验公开结果 |
| A12 输入错误与空结果 | ROOT不存在或为文件、缺参数、负数/小数/超界N；空目录、全忽略、全跳过 | 错误退出2/stdout空/stderr含invalid_input；空结果合法退出0，skipped遵守定义 | 故障输入独立进程；不测试未公开错误分类，不把正常空结果当应用缺失 |

实现验证器时：先独立探测临时文件/子进程能力，所有子进程设5秒超时并清理进程组；案例失败日志给出 ID、命令、退出码和最小预期/实际差异。输入固定，无随机排序或在线下载；可用固定种子生成辅助数据。任何隐藏增强只能换已公开规则下的数据，不能增加忽略语法、Notebook执行或增量清单要求。

## 半成品与检出方式

**半成品：其余推荐行为正确，但把 Gitignore 中的 `!` 行当成不支持的规则而直接跳过，只应用普通排除规则。** 这是常见的“把 ignore patterns 当作单纯黑名单”实现错误。

它能通过全部三个公开示例：示例1只有正向 `*.tmp`，示例2无忽略规则，示例3只检查预算。公开Notebook与预算示例不会掩盖该错误的定义。

隐藏 A4 使用以下确定输入，其他参数默认：

```text
.gitignore  内容为 *.tmp\n!keep.tmp\n
keep.tmp    内容为 important\n
other.tmp   内容为 discard\n
```

正确结果只纳入 keep.tmp，kind=text，size_bytes=content_bytes=10，tree=["keep.tmp"]，summary.files_count=1、skipped_count=0、source_bytes=content_bytes=10。半成品将两者都过滤，返回空文件集，触发 `A4.gitignore_negation`，**预期原始 reward=0**。这不是给一个未公开的新规则，而是检验题面已经明确的否定语义。

已在临时任务副本构造上述单一缺陷：将参考解读取 .gitignore 时跳过注释的条件扩展为同时跳过 ! 行，其余文件与正式任务完全一致。最终 trial 证实三个公开示例全部通过，A4.gitignore_negation 失败；同时检出 A4.nested_precedence、A5.restore_parent_before_child 和 A11.changed_rules_and_files。正式任务未被半成品修改，原始 reward=0。

## 待决定事项

没有阻塞题卡定稿的问题。已自行选择：离线 CLI、分层 Gitignore 子集、固定 Notebook 无输出转换、转换后整文件总预算、JSON结构与统计、无增量清单、预估 L2 中上。实现已沿用这些边界，不需要用户再选择框架或内部架构；模型调用预算和难度等级等待真实试跑校准。

## 实际执行与日志

从项目根目录执行了以下命令。先完成首轮 oracle/nop/partial，再补齐验证器最外层日志写入故障的环境错误分类；以下带 final 的三个 trial 对应最终任务文件。首轮日志保留在同一目录，最终分数与首轮一致。

```sh
docker build --progress=plain -t agent-loop-bench-data-02-preflight tasks/pilot/DATA-02/environment
/Users/sigma2331/.local/share/uv/tools/harbor/bin/python -m scripts.run_smoke --config configs/experiments/pilot.yaml --task DATA-02 --list
/Users/sigma2331/.local/bin/harbor run -p tasks/pilot/DATA-02 -a oracle --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-DATA-02-checks --job-name oracle-final
/Users/sigma2331/.local/bin/harbor run -p tasks/pilot/DATA-02 -a nop --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-DATA-02-checks --job-name nop-final
/Users/sigma2331/.local/bin/harbor run -p /var/folders/2l/lggr82yn6gl92txwfqxgmpb40000gn/T/agent-loop-DATA-02-partial-yctpwunb/DATA-02 -a oracle --n-attempts 1 --max-retries 0 --jobs-dir runs/pilot-DATA-02-checks --job-name partial-final
```

另以 `docker run --rm --pull=never agent-loop-bench-data-02-preflight python3 -c ...` 检查初始镜像隔离、依赖版本和公开输入数量，结果通过；Python AST 与 shell 语法检查通过。临时副本路径保存在 [partial-task-path.txt](../../runs/pilot-DATA-02-checks/partial-task-path.txt)，唯一差异保存在 [partial.patch](../../runs/pilot-DATA-02-checks/partial.patch)，最终任务文件摘要在 [task-files.sha256.json](../../runs/pilot-DATA-02-checks/task-files.sha256.json)。

| 最终 trial | 原始 reward | 行为结果 | 评分和日志 |
| --- | --- | --- | --- |
| oracle | 1 | 88/88，含全部公开示例 | [reward](../../runs/pilot-DATA-02-checks/oracle-final/DATA-02__9iWsQxv/verifier/reward.txt)、断言日志（历史引用未保留，见归档清理清单）、[逐项结果](../../runs/pilot-DATA-02-checks/oracle-final/DATA-02__9iWsQxv/verifier/checks.json)、[CLI记录](../../runs/pilot-DATA-02-checks/oracle-final/DATA-02__9iWsQxv/verifier/cli-transcript.json) |
| nop | 0 | app_missing：/app/repo-digest 不存在 | [reward](../../runs/pilot-DATA-02-checks/nop-final/DATA-02__qouM3ZN/verifier/reward.txt)、断言日志（历史引用未保留，见归档清理清单）、[逐项结果](../../runs/pilot-DATA-02-checks/nop-final/DATA-02__qouM3ZN/verifier/checks.json)、[CLI记录](../../runs/pilot-DATA-02-checks/nop-final/DATA-02__qouM3ZN/verifier/cli-transcript.json) |
| 半成品 | 0 | 84/88；公开示例3/3通过，指定 A4 否定规则断言失败 | [reward](../../runs/pilot-DATA-02-checks/partial-final/DATA-02__oM2bu46/verifier/reward.txt)、断言日志（历史引用未保留，见归档清理清单）、[逐项结果](../../runs/pilot-DATA-02-checks/partial-final/DATA-02__oM2bu46/verifier/checks.json)、[CLI记录](../../runs/pilot-DATA-02-checks/partial-final/DATA-02__oM2bu46/verifier/cli-transcript.json) |

每次 CLI 的原始 stdout/stderr 单独保存在各 verifier 目录的编号文件中，cli-transcript.json 记录对应命令、cwd、退出码和日志文件名。三个最终 trial 均无 Harbor exception。无待解决环境问题；真实模型试跑、模型调用数和难度校准未验证，不影响本次 oracle/nop/半成品验证结论。
