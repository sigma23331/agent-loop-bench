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
