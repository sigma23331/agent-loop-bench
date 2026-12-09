# Agent Loop Bench

用 Harbor 在 Linux 容器中测评同一个 DeepSeek 模型在 Claude Code、Codex CLI 和 OpenCode 下的表现。第一阶段先验证一道 CLI 题和一道用无头 Chromium 评分的本地 Web 题，再记录每题的模型调用预算和评分。

## 复跑两道烟雾题

从新环境开始时，先启动 Docker Desktop 或可用的 Linux Docker daemon，然后确认 Docker 与 Harbor 的版本。这里使用已经验收的 Harbor `0.26.0`。从项目根目录执行：

```bash
docker info --format '{{.ServerVersion}} {{.OSType}}/{{.Architecture}}'
uv tool install 'harbor==0.26.0'
harbor --version
```

如果 `harbor` 已安装，可直接检查版本。如果当前终端找不到 `uv` 安装的 Harbor，可将其工具目录加入 `PATH`，例如本机使用 `export PATH="$HOME/.local/bin:$PATH"`。

先预览实验配置，再运行全部七组。运行器优先使用环境变量 `DEEPSEEK_API_KEY`，其次读取项目根目录的 `.env`，最后在交互式终端提示隐藏输入。`.env` 已加入 Git 忽略规则，其中的 `DEEPSEEK_API_KEY=` 一行填写实际值即可，格式见 `.env.example`。实验 YAML 会复制到运行目录，凭证应放在上述本地入口。

```bash
uv run --no-project --with 'PyYAML==6.0.3' python -m scripts.run_smoke --list
uv run --no-project --with 'PyYAML==6.0.3' python -m scripts.run_smoke
```

首次构建 Web 镜像需要下载 Chromium，本机首次验证时约需 9 分钟。只想复跑两道题的 Claude Code `B=8` 对照，可运行：

```bash
uv run --no-project --with 'PyYAML==6.0.3' python -m scripts.run_smoke --harness claude-code --budget 8
```

配置在 `configs/experiments/smoke.yaml`。编辑各题、各 harness 下的 `budgets` 列表即可设置调用上限。`--budget` 选择已配置的预算，`--task cli-csv-to-json` 和 `--harness codex` 也可以用于筛选。`--list` 不启动 Docker 或调用模型。

## 项目结构和结果文件

| 路径 | 用途 |
| --- | --- |
| `tasks/smoke/` | Harbor 题面、环境、参考解和验证器。CLI 校验 CSV 转 JSON，无头 Chromium 校验 Web 保存行为 |
| `configs/experiments/smoke.yaml` | 两道题、模型和经过验证的预算组合 |
| `src/request_recorder.py` | 记录并限制向 DeepSeek 发出的生成请求，每个 trial 独立计数 |
| `scripts/run_smoke.py` | 读取配置，逐组启动 Harbor trial 和请求入口，保存结果 |
| `scripts/summarize_runs.py` | 读取现有结果，重新生成 `summary.md` 和 `summary.json` |
| `runs/<运行目录>/` | 保存配置、版本、汇总和逐 trial 结果，默认在 VS Code 项目树可见 |

每次结束时终端会打印 `Summary:` 路径。打开 `summary.md` 可按题目、harness、模型和预算对照。`config.yaml` 是本次配置快照，`metadata.json` 保存 Harbor 和 Docker 版本以及本次选中的组合。`<任务>/<harness>/b<预算>/requests.jsonl` 记录实际请求，Harbor 原始结果、轨迹与验证日志位于同层的 `jobs/trial/`。

`completed` 表示正常结束且已评分，`budget_exhausted` 表示请求入口触发了预算。即使 Harbor 将 agent 退出记为异常，表中的 `reward` 仍取自验证器原始文件。`—` 表示没有原始分数。要验证某次上限确实生效，可用 `summary.json` 的 `first_blocked_request_id` 在 `requests.jsonl` 找到 `blocked` 事件，再确认这个 ID 没有对应的上游记录。`summary.json` 也单独记录工具结果、连接错误、HTTP 错误、流错误和相同请求重复次数。相同请求重复次数匹配同一路径和完全相同的请求体，可用于排查重试。

重新生成汇总时，把终端打印的运行目录传给脚本即可，无需重跑模型。

```bash
python3 -m scripts.summarize_runs runs/<实际运行目录>
```

## 操作记录

### 第 0 步 · 确定运行环境

#### 0.1 核对工作区和 Docker 运行位置

已通过，依据是 VS Code 集成终端的命令输出。

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `pwd -P` | 查看终端当前目录的实际路径 | `/Users/<user>/Desktop/代码` |
| `uname -srm` | 查看终端系统、内核版本和架构 | `Darwin 24.6.0 arm64` |
| `docker context show` | 查看 Docker CLI 当前使用的 context | `desktop-linux` |
| `docker context inspect --format '{{.Endpoints.docker.Host}}'` | 查看 context 配置的 Docker 连接地址 | `unix:///Users/<user>/.docker/run/docker.sock` |
| `printf 'DOCKER_HOST=%s\n' "${DOCKER_HOST:+set}"` | 检查是否通过环境变量指定 Docker 地址 | 空 |
| `printf 'DOCKER_CONTEXT=%s\n' "${DOCKER_CONTEXT:+set}"` | 检查是否通过环境变量指定 Docker context | 空 |
| `docker info --format 'Server={{.ServerVersion}} OS={{.OSType}} Arch={{.Architecture}} Platform={{.OperatingSystem}}'` | 向 daemon 查询版本、系统、架构和平台 | `Server=29.4.0 OS=linux Arch=aarch64 Platform=Docker Desktop` |

工作区路径位于本机 Mac。从当前终端启动 Harbor 时，Harbor 进程也会在 Mac 上运行。Docker daemon 在本机 Docker Desktop 的 Linux VM 中，后续任务容器由它启动。已确认 daemon 可连接，尚未启动任务容器。

#### 0.2 检查 `uv` 和 Harbor

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `pwd -P` | 确认当前项目目录 | `/Users/<user>/Desktop/代码/agent-loop-bench` |
| `command -v uv && uv --version` | 确认 `uv` 的来源和版本 | `/opt/homebrew/bin/uv`，`uv 0.13.5 (Homebrew 2026-10-22 aarch64-apple-darwin)` |
| `command -v harbor && harbor --version` | 检查当前终端能否找到并运行 Harbor | 无输出，当前 `PATH` 未找到 `harbor` |

检查时仍激活着 `SWE-Bench-verified/.venv`。`uv` 来自 Homebrew，可以退出该虚拟环境后用它安装 Harbor。

#### 0.3 安装并验证 Harbor

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `uv tool install harbor` | 把 Harbor 安装到由 `uv` 管理的独立工具环境 | 安装了 `harbor==0.26.0`，并生成 `harbor` 可执行文件。`uv` 提示 `~/.local/bin` 未加入 `PATH` |
| `command -v harbor` | 查看当前 shell 找到的 Harbor 路径 | 无输出 |
| `harbor --version` | 确认 CLI 可启动并显示版本 | `zsh: command not found: harbor` |

安装已完成，CLI 启动待验证。[Harbor Quickstart](https://github.com/harbor-framework/docs/blob/main/quickstart.mdx#installation)

#### 0.4 让当前终端找到 Harbor

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `command -v harbor` | 确认当前 zsh 找到的 CLI 入口 | `/Users/<user>/.local/bin/harbor` |
| `harbor --version` | 验证 CLI 可以启动并记录版本 | `0.26.0` |

第 0 步通过。后续以 Harbor `0.26.0` 为准。若在新终端中找不到 Harbor，可运行 `export PATH="$HOME/.local/bin:$PATH"`。

### 第 1 步 · 跑通官方 Hello World 样例

#### 1.1 在临时目录准备任务骨架

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `mktemp -d` | 创建样例的临时目录 | 路径末尾为 `tmp.Q22VZTfEVR` |
| `mkdir -p` 和两段 `cat` | 创建 `my-task/` 并写入题面和配置 | `find` 确认存在 `instruction.md` 和 `task.toml` |

[Harbor Quickstart](https://github.com/harbor-framework/docs/blob/main/quickstart.mdx#your-first-evaluation)

#### 1.2 定义任务容器

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `mkdir -p` 和 `cat` | 写入并查看 `environment/Dockerfile` | 输出确认 `FROM python:3.12-slim` 和 `WORKDIR /app` |

#### 1.3 写参考解

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `bash -n "$quickstart_dir/my-task/solution/solve.sh"` | 检查参考解的 Bash 语法 | 检查通过，后续 `printf` 打印了 `solve.sh syntax OK` |

#### 1.4 写验证器

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `mkdir -p` 和 `cat` | 创建 `tests/test.sh`，检查 `/app/hello.txt` 并写入分数 | 脚本已就位，容器内评分待验证 |
| `bash -n "$quickstart_dir/my-task/tests/test.sh"` | 检查验证器的 Bash 语法 | 检查通过，后续 `printf` 打印了 `test.sh syntax OK` |

#### 1.5 运行 `oracle`

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `harbor run -p ./my-task -a oracle` | 构建任务容器，执行参考解后运行验证器 | 1 次 trial，0 个异常，平均分 `1.000`，耗时 37 秒。结果在临时目录下的 `jobs/2026-11-19__22-08-41/result.json` |

#### 1.6 查看 `oracle` 的评分证据

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `find` | 列出本次 job 的结果、评分文件和验证器日志 | 找到 job 根目录的 `result.json`，以及 trial 目录 `my-task__avbsdMu/` |
| `find` 配合 `cat` | 打开评分文件和验证器标准输出 | trial 下 `verifier/reward.txt` 为 `1`，`verifier/test-stdout.txt` 显示 `PASS: /app/hello.txt has the expected content` |

#### 1.7 运行 `nop`

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `harbor run -p ./my-task -a nop` | 在新任务容器中运行空操作，再用同一个验证器评分 | 1 次 trial，0 个异常，平均分 `0.000`，耗时 5 秒。结果在 `jobs/2026-11-19__22-12-56/result.json` |
| `find` 配合 `cat` | 查看 `nop` 的评分文件和验证器输出 | 分数为 `0`，验证器输出 `FAIL: /app/hello.txt is missing` |
| `open "$quickstart_dir/my-task"` | 从 Finder 打开临时样例目录 | 用户已执行，终端未显示报错 |

第 1 步通过。`oracle` 得 1 分，`nop` 得 0 分，两次运行都无异常，且已找到原始分数和验证器输出。

#### Hello World 样例怎么测

样例文件在 `$quickstart_dir/my-task/`。运行 `open "$quickstart_dir/my-task"` 可在 Finder 查看。

| 文件 | 在测评中的作用 |
| --- | --- |
| `instruction.md` | 给 agent 描述目标，创建内容为 `Hello, world!` 的 `hello.txt` |
| `task.toml` | 设置 agent、验证器、镜像构建的超时和容器资源 |
| `environment/Dockerfile` | 定义任务容器从哪个镜像启动以及工作目录 `/app` |
| `solution/solve.sh` | 由 `oracle` 执行，创建 `/app/hello.txt`。`nop` 执行空操作 |
| `tests/test.sh` | Harbor 在 agent 阶段结束后运行它。它检查文件是否存在及内容是否匹配，并写出分数 |

两次运行各用一个新任务容器，使用同一个验证器。job 目录根部的 `result.json` 是汇总。每个 trial 下的 `verifier/reward.txt` 是原始分数，`verifier/test-stdout.txt` 说明检查结果。`oracle` 的通过证明参考解可被验收，`nop` 的零分提供空操作对照。

### 第 2 步 · CLI CSV 转 JSON 题

#### 2.1 定义接口并准备题目文件

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `mkdir -p` 和 `cat` | 在 `tasks/smoke/cli-csv-to-json/` 下写入题面、任务配置和 Dockerfile | 已创建 |
| `find` | 列出这轮创建的三个文件 | 确认存在 `instruction.md`、`task.toml` 和 `environment/Dockerfile` |

#### 2.2 写参考解和验证器

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `mkdir -p` 和 `cat` | 创建参考解、验证入口和三个验收用例 | 已创建 `solution/solve.sh`、`tests/test.sh` 和 `tests/check.py` |
| `bash -n` 和 `find` | 检查两个 Bash 脚本的语法并核对任务文件 | 输出 `Both shell scripts passed syntax checks`，共列出六个文件 |

#### 2.3 在容器里做三组对照

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `harbor run -p "$cli_task" -a oracle` | 在新容器执行参考解，再运行验证器 | 原始分数 `1`，三项均通过 |
| `harbor run -p "$cli_task" -a nop` | 在新容器执行空操作，再运行验证器 | 原始分数 `0`，三项均因入口文件缺失而失败 |
| `cp -R`、`cat`、`harbor run -p ../sample-only -a oracle` | 用临时副本验证只会输出题面样例的实现 | 原始分数 `0`，题面样例通过，其余两项失败 |
| `find` 配合 `cat` | 读取每组 trial 保存的分数和标准输出 | 已核对三组证据 |
| 读取三组 job 的 `result.json` | 核对完成次数、异常数和平均分 | 各完成 1 次 trial，均无异常。平均分依次为 `1.0`、`0.0`、`0.0` |

第 2 步通过。

**复跑命令**

在 `agent-loop-bench/` 根目录执行。每次生成一个临时目录。完成后终端仍停留在项目根目录。

```bash
cli_task="$(pwd -P)/tasks/smoke/cli-csv-to-json"
cli_check_dir="$(mktemp -d)"

cp -R "$cli_task" "$cli_check_dir/sample-only"
cat > "$cli_check_dir/sample-only/solution/solve.sh" <<'EOF'
#!/usr/bin/env bash
set -eu

cat > /app/csv_to_json.py <<'PYTHON'
print('[{"name":"Lee, Sam","code":"007"}]')
PYTHON
EOF

(
  cd "$cli_check_dir" || exit 1
  mkdir oracle nop sample-only-check

  printf '\n=== oracle ===\n'
  (cd oracle && harbor run -p "$cli_task" -a oracle)

  printf '\n=== nop ===\n'
  (cd nop && harbor run -p "$cli_task" -a nop)

  printf '\n=== sample-only ===\n'
  (cd sample-only-check && harbor run -p ../sample-only -a oracle)
)
```

- `pwd -P` 生成任务的绝对路径，使前两组在进入临时目录后仍能指向同一道题。`mktemp -d` 创建独立的运行目录，三个子目录让各组的 `jobs/` 易于定位。
- `cp -R` 复制整道题到 `sample-only/`。紧接着的 heredoc 只替换副本的 `solution/solve.sh`，使它安装一个恒定输出样例 JSON 的 CLI。副本继续使用同一套测试。
- `harbor run -p` 指定任务目录，`-a` 选择 agent。Harbor 根据 Dockerfile 准备容器。`oracle` 执行该任务目录里的参考解，写出 `/app/csv_to_json.py`。`nop` 执行空操作。三组均由 Harbor 随后调用 `tests/test.sh`。
- `tests/test.sh` 调用 `check.py`。后者为每项用例写入一份临时 CSV，启动 CLI 子进程，检查退出状态，解析 stdout 为 JSON 并比较预期值。三个用例都通过时，脚本写 `1`，任一用例失败时写 `0`。这样能区分完整转换、没有实现和只写死了样例三种行为。

**读取验收证据**

```bash
for run in oracle nop sample-only-check; do
  printf '\n=== %s ===\n' "$run"
  find "$cli_check_dir/$run/jobs" -type f \
    -path '*/verifier/reward.txt' -exec cat {} \;
  find "$cli_check_dir/$run/jobs" -type f \
    -path '*/verifier/test-stdout.txt' -exec cat {} \;
done
```

`find` 递归查找 trial 下的两个文件，`-exec cat {} \;` 输出每个匹配文件的内容。`verifier/reward.txt` 是验证器写下的原始分数，`verifier/test-stdout.txt` 记录逐用例的通过或失败原因。运行时的 job 汇总另外给出 trial 数、异常数和平均分。

### 第 3 步 · 接入同一个 DeepSeek 模型

#### 3.1 验证 DeepSeek Anthropic 接口和 Harbor CLI 参数

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `harbor run --help` | 核对当前安装版本支持的 agent、模型和环境变量参数 | 用户终端缺少 `rg`。用 `grep` 核对 Harbor `0.26.0` 支持 `-a`、`-m`、`--agent-env` 和 `--jobs-dir` |
| Python 标准库向 `/anthropic/v1/messages` 发一个最小请求 | 验证 DeepSeek 密钥和 `deepseek-flash` 是否能通过 Anthropic 兼容接口使用 | `HTTP 200 model=deepseek-flash type=message` |

密钥通过当前 shell 的环境变量注入。探测输出仅保留 HTTP 状态、返回模型和消息类型。[DeepSeek Claude Code 接入指南](https://api-docs.deepseek.com/quick_start/agent_integrations/claude_code/)

#### 3.2 用 DaoCloud 拉取 Linux Node 镜像

Docker Hub 直连拉取 Node 镜像层时出现 `unexpected EOF`。改用 DaoCloud 的 Docker Hub 镜像入口后，几秒内完成下载并成功启动容器。[DaoCloud 镜像使用说明](https://github.com/DaoCloud/public-image-mirror)

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `docker pull --platform linux/arm64 m.daocloud.io/docker.io/library/node:22-bookworm-slim` | 从 DaoCloud 拉取 Linux ARM64 的 Node 22 镜像 | 拉取成功。摘要为 `sha256:e9f565d32859f0cbfb52125eafe8be39390f24dac302dc3cdf566e8ba3ab21ee` |
| `docker run --rm --pull=never "$node_mirror" node -p 'process.version + " " + process.platform + "/" + process.arch'` | 启动刚拉取的镜像，确认 Node 版本和平台 | `v22.23.5 linux/arm64` |

#### 3.3 使用已验证的 Node 镜像构建 CLI 环境

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| 将 Dockerfile 第一阶段改为 `FROM m.daocloud.io/docker.io/library/node:22-bookworm-slim AS node_runtime`，执行 `docker build --progress=plain` | 让任务镜像从已验证的来源取得 Node.js 和 npm | 构建成功，产物标记为 `agent-loop-cli-smoke:local` |
| `docker run --rm --pull=never agent-loop-cli-smoke:local ...` | 确认最终镜像的 Python、Node.js、npm 和工作目录 | 七个工具均可找到。Python `3.12.16`、Node `v22.23.5`、npm `10.9.9`，工作目录 `/app` |

在项目根目录执行的完整命令如下。

```bash
docker build --progress=plain \
  -t agent-loop-cli-smoke:local \
  tasks/smoke/cli-csv-to-json/environment &&
docker run --rm --pull=never agent-loop-cli-smoke:local bash -ec '
  for tool in python3 node npm npx curl bash ps; do
    command -v "$tool" || exit 1
  done
  python3 --version
  node --version
  npm --version
  pwd
'
```

1. `docker build` 以 `tasks/smoke/cli-csv-to-json/environment` 为构建上下文，默认读取其中的 `Dockerfile`。Dockerfile 从 `node_runtime` 阶段复制 Node 二进制和 npm 文件到 Python 镜像，再装入 `curl`、`procps` 和 `libatomic1`。`--progress=plain` 保留各构建步骤的文本输出，方便定位失败。`-t agent-loop-cli-smoke:local` 为产物加上本地标签。
2. `&&` 让后面的容器检查仅在本次构建成功时执行，避免把上次构建留下的同名镜像误当成本次产物。日志中的 `naming to docker.io/library/agent-loop-cli-smoke:local` 是本地镜像标签的完整写法。以上命令没有执行 `docker push`。
3. `docker run` 从这个镜像启动临时容器。`--pull=never` 只使用本地镜像，`--rm` 在命令结束后清理容器，构建出的镜像仍可复用。`bash -ec` 执行引号内的脚本，遇到失败时退出。循环逐个检查七个工具能否在容器的 `PATH` 中找到，版本命令进一步确认 Python、Node 和 npm 能启动，`pwd` 验证 Dockerfile 的 `WORKDIR /app` 已生效。

#### 3.4 在任务镜像里预装 Claude Code

`environment/Dockerfile` 使用 npm 镜像 `https://registry.npmmirror.com/`，显式安装固定版本 `2.1.329` 的 Claude Code 主包和与容器架构匹配的 Linux 原生包。把两个包放在同一条安装命令中，确保原生包是必装项。构建阶段执行一次 `claude --version`，再从产物启动新容器检查。

```bash
docker build --progress=plain -t agent-loop-cli-smoke:local \
  tasks/smoke/cli-csv-to-json/environment &&
docker run --rm --pull=never agent-loop-cli-smoke:local bash -ec '
  claude --version
  node -p "process.platform + \"/\" + process.arch"
  pwd
'
```

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `docker build` | 构建带有固定版本 Claude Code 的任务镜像 | npm 添加 2 个包，耗时约 33 秒。构建阶段输出 `2.1.329 (Claude Code)` |
| `docker run --rm --pull=never` | 在独立的新容器中确认 Claude Code 可启动 | 输出 `2.1.329 (Claude Code)`、`linux/arm64`、`/app` |

Harbor `0.26.0` 的适配器会检查镜像里已有的 Claude Code 版本，已安装版本符合要求时会跳过在线安装。

#### 3.5 验收 DeepSeek + Claude Code

| 命令或记录 | 用途 | 实际结果 |
| --- | --- | --- |
| `harbor run -p tasks/smoke/cli-csv-to-json -a claude-code -m deepseek-flash --jobs-dir "$claude_jobs"` | 用预装 Claude Code 的容器运行同一道 CLI 题。通过环境变量注入 DeepSeek 端点和密钥 | Job `2026-11-20__15-35-00`，1 次 trial，0 个异常，平均分 `1.000` |
| `agent/claude-code.txt` 中的原始事件和 `agent/sessions/` 中的会话记录 | 核对 Claude Code 版本、响应模型及工具执行结果 | Claude Code `2.1.329`，assistant 响应模型为 `deepseek-flash`，5 个工具结果，涉及 `Bash`、`Edit`、`Write` |
| `verifier/reward.txt` 和 `verifier/test-stdout.txt` | 核对原始分数和逐用例结果 | 分数 `1`，三个用例全部通过 |

原始结果保存在临时目录 `agent-loop-claude.DtA0Pa/2026-11-20__15-35-00/`，trial 目录名为 `cli-csv-to-json__U2fymsd`。DeepSeek + Claude Code 已通过接入验收。

#### 3.6 在同一任务镜像里预装 Codex CLI

Codex 使用 DeepSeek 的 Responses API，基础地址为 `https://api.deepseek.com`，生成请求发往 `/responses`。[DeepSeek Codex 接入指南](https://api-docs.deepseek.com/quick_start/agent_integrations/codex/) · [DeepSeek Responses API](https://api-docs.deepseek.com/guides/responses_api/)

| 命令 | 用途 | 实际结果 |
| --- | --- | --- |
| `npm install --global --registry=https://registry.npmmirror.com/ @openai/codex@0.171.0` | 用已验证的 npm 镜像下载固定版本及 Linux 原生包 | 添加 2 个包，约 28 秒 |
| `docker build --progress=plain -t agent-loop-cli-smoke:local tasks/smoke/cli-csv-to-json/environment` | 根据更新后的 Dockerfile 构建共享任务镜像 | 构建成功 |
| 在新容器中运行 `codex --version`、`claude --version` 和 `pwd` | 核对两个 CLI 和镜像工作目录 | `codex-cli 0.171.0`、`2.1.329 (Claude Code)`、`/app`。Codex 首次启动输出一条临时目录清理警告，命令整体退出码为 `0` |

#### 3.7 验收 DeepSeek + Codex CLI

| 命令或记录 | 用途 | 实际结果 |
| --- | --- | --- |
| 向 `https://api.deepseek.com/responses` 发最小请求 | 核对 Responses API 返回的模型 | `HTTP 200 model=deepseek-flash status=completed` |
| `harbor run -p tasks/smoke/cli-csv-to-json -a codex -m deepseek-flash --ak web_search=disabled --jobs-dir "$codex_jobs"` | 通过 `OPENAI_BASE_URL` 使用 DeepSeek Responses API 跑同一道 CLI 题 | Job `2026-11-20__15-41-30`，1 次 trial，0 个异常，平均分 `1.000` |
| `agent/trajectory.json` 和 `agent/sessions/` | 核对客户端版本、会话模型及工具执行结果 | Codex CLI `0.171.0`，回合上下文记录 `deepseek-flash`，5 个 `exec_command` 工具结果 |
| `verifier/reward.txt` 和 `verifier/test-stdout.txt` | 核对原始分数和逐用例结果 | 分数 `1`，三个用例全部通过 |

原始结果保存在临时目录 `agent-loop-codex.uchFHR/2026-11-20__15-41-30/`，trial 目录名为 `cli-csv-to-json__pGgqXEL`。模型证据来自直接 API 探测与 Codex 会话记录，trial 本身未保存上游 HTTP 响应头。

#### 3.8 在同一任务镜像里预装 OpenCode

| 命令或记录 | 用途 | 实际结果 |
| --- | --- | --- |
| `npm install --global --registry=https://registry.npmmirror.com/ opencode-ai@1.19.6` | 在共享任务镜像固定 OpenCode 版本 | 添加 2 个包，约 21 秒，镜像构建成功 |
| 在新容器中运行 `opencode --version`、`command -v stdbuf`、`pwd` | 核对 OpenCode、Harbor 适配器所需工具及工作目录 | `1.19.6`、`/usr/bin/stdbuf`、`/app` |
| 用占位凭证和显式 provider 配置运行 `opencode models deepseek` | 确认 OpenCode 能识别实验的模型选择器 | 模型目录包含 `deepseek/deepseek-flash`。仅验证模型注册，真实 trial 待运行 |

#### 3.9 验收 DeepSeek + OpenCode

| 命令或记录 | 用途 | 实际结果 |
| --- | --- | --- |
| `harbor run -p tasks/smoke/cli-csv-to-json -a opencode -m deepseek/deepseek-flash --base-url https://api.deepseek.com --api-format openai_chat_completions --api-key-name DEEPSEEK_API_KEY --jobs-dir "$opencode_jobs"` | 用 DeepSeek 的 Chat Completions API 跑同一道 CLI 题 | Job `2026-11-20__15-51-32`，1 次 trial，0 个异常，平均分 `1.000` |
| `agent/trajectory.json`、`agent/opencode.txt` 和 OpenCode 会话数据库 | 核对客户端版本、assistant 消息的模型和已完成工具操作 | OpenCode `1.19.6`，4 条 assistant 记录均为 provider `deepseek`、模型 `deepseek-flash`。5 个工具操作完成，包含 4 次 `bash` 和 1 次 `write` |
| `verifier/reward.txt` 和 `verifier/test-stdout.txt` | 核对原始分数和逐用例结果 | 分数 `1`，三个用例全部通过 |

Job 保存在临时目录 `agent-loop-opencode.ffOenR/2026-11-20__15-51-32/`，trial 目录名为 `cli-csv-to-json__vnoa4tK`。

#### 第 3 步验收结果

| 任务 | Harness | 版本 | 模型 | Trial | 异常 | 分数 |
| --- | --- | --- | --- | --- | --- | --- |
| `cli-csv-to-json` | Claude Code | `2.1.329` | `deepseek-flash` | 1 | 0 | 1.0 |
| `cli-csv-to-json` | Codex CLI | `0.171.0` | `deepseek-flash` | 1 | 0 | 1.0 |
| `cli-csv-to-json` | OpenCode | `1.19.6` | `deepseek-flash` | 1 | 0 | 1.0 |

第 3 步通过。以上是未施加统一模型调用预算的接入验证。工具结果数量属于执行记录，模型生成请求数将在预算阶段单独核对。

### 第 4 步 · 模型调用预算

#### 4.1 统一计数口径并核对已有轨迹

一次实际向上游发起的生成请求占用一轮。请求在转发前原子地占用一个名额，保证并发请求也无法突破上限。工具操作、健康检查和元数据请求不占用名额。阻止的请求和上游失败另外记账。重试如果重新发往上游，也占用一个名额。上游连接失败时保留已占名额，因为本地无法总是判断请求是否已到达服务端。

| Harness | 生成请求入口 | 已有 ATIF `llm_call_count` 合计 | 原生日志交叉核对 | 工具结果 |
| --- | --- | --- | --- | --- |
| Claude Code | `POST /anthropic/v1/messages` | 6 | 6 个不同的 `deepseek-flash` assistant 消息 ID | 5 |
| Codex CLI | `POST /responses` | 5 | 5 条 `token_count` 事件，作为客户端侧线索 | 5 |
| OpenCode | `POST /chat/completions` | 4 | 4 条 `step_finish` 事件 | 5 |

以上三次试跑没有入口请求日志，无法据此核对失败请求或重试。ATIF 的 `llm_call_count` 用于和请求日志对照。[Harbor ATIF 轨迹规范](https://github.com/harbor-framework/harbor/blob/main/rfcs/0001-trajectory-format.md)

| 命令或检查 | 用途 | 实际结果 |
| --- | --- | --- |
| 启动仅监听 `127.0.0.1` 的临时 HTTP 服务，在任务镜像里用 `curl` 请求 `host.docker.internal` | 确认 Linux 任务容器能连接到 Mac 上的请求入口 | `GET /healthz` 返回 HTTP `204`。未使用密钥或调用模型 |
| 查阅已安装的 Harbor `0.26.0` 单步 trial 实现 | 核对异常后的验证器行为 | 是否运行验证器取决于异常的 `should_grade` 策略。实际预算拦截后的评分必须用真实 trial 验证 |

#### 4.2 记录真实生成请求

`src/request_recorder.py` 在 Mac 上监听回环地址，三个 harness 从任务容器通过 `host.docker.internal` 连接。记录器把三种生成协议转发给 DeepSeek，保留流式响应。每次转发写入一条 `forwarded` 事件，用 `request_id` 关联上游状态和流结束或错误。日志不保存请求内容、响应正文或密钥。`generation=false` 的请求单独保留，核对模型调用时只数 `forwarded` 且 `generation=true` 的记录。

| 检查 | 用途 | 实际结果 |
| --- | --- | --- |
| 用临时本机模拟上游验证记录器 | 核对三条生成路由、非生成路由、增量 SSE、HTTP 错误转发、鉴权和日志字段 | 全部通过，三条生成转发和一条非生成转发，日志未包含测试凭证或请求内容 |
| 三个 harness 各运行一次并对照同一轮的请求日志与 ATIF | 核对客户端轨迹和真实上游请求能否对账 | 三个 trial 均完成、无异常、得分 `1`。记录器共向 DeepSeek 发出 13 个生成请求，全部返回 HTTP `200` |

| Harness | 入口转发数 | ATIF 调用数 | 分数 |
| --- | --- | --- | --- |
| Claude Code | 3 | 3 | 1 |
| Codex CLI | 6 | 6 | 1 |
| OpenCode | 4 | 3 | 1 |

OpenCode 的内部日志记录了一次 `agent=title` 的标题生成，使用的也是 `deepseek-flash`。这和多出的入口请求一致。主任务轨迹只记录 3 次生成。所有发往 DeepSeek 的生成都会占用预算，标题生成也包括在内。

**在哪里看文件**

这次用 `mktemp -d` 把完整结果存到了 macOS 临时目录 `agent-loop-observe.0yWeRB`，所以它不会自动显示在项目文件树里。要浏览这次结果，可执行以下命令在 Finder 中打开目录。

```bash
open "${TMPDIR:-/tmp}/agent-loop-observe.0yWeRB"
```

先打开顶层的 `requests.jsonl`，再在 `jobs/claude-code/`、`jobs/codex/` 或 `jobs/opencode/` 中选择一个运行。

| 文件位置 | 看什么 |
| --- | --- |
| `requests.jsonl` | 三个 harness 的请求记录。同一个 `request_id` 有多条事件。只数 `event=forwarded` 且 `generation=true` 的行，每行代表一次发向上游的生成请求 |
| `jobs/<harness>/result.json` | 该 harness 的测评汇总，包括 trial 数、异常数和分数 |
| `jobs/<harness>/cli-csv-to-json__…/agent/trajectory.json` | 本次做题的轨迹、工具操作和轨迹中的模型调用数 |
| `jobs/<harness>/cli-csv-to-json__…/verifier/reward.txt` | 验证器写出的原始分数 |
| `jobs/<harness>/cli-csv-to-json__…/verifier/test-stdout.txt` | CSV 题三个验收用例分别是否通过 |

#### 4.3 为每个 trial 设置入口上限

启动记录器时传入 `--budget B`。每个 trial 启动一个新的记录器进程，调用次数从零开始。只有三个生成端点会占用名额。记录器用同一把锁检查并占用名额，确保并行请求不会超限。预算耗尽时，本地返回 HTTP `400` 和 `budget_exhausted`，同时追加一条 `blocked` 记录。该请求不会建立上游连接。

| 命令或检查 | 用途 | 实际结果 |
| --- | --- | --- |
| 对本地模拟上游并发发送 12 个生成请求，记录器设为 `--budget 1` | 验证多个请求同时到达时的上限 | 1 个到达上游，11 个被拦截。非生成请求仍可转发 |
| 对本地模拟上游并发发送 9 个生成请求，记录器设为 `--budget 8` | 检查第 9 个请求没有发往上游 | 8 个到达上游，1 个被拦截。非生成请求仍可转发 |
| 三个 harness 分别用 `--budget 1` 跑真实 CLI trial | 核对真实请求拦截、停止原因和验证器评分 | 三组均只转发 1 次。初版用 HTTP `403` 拦截，Codex 将其当成认证失败并跳过评分，因此把预算耗尽响应改成 HTTP `400` |

首轮 `B=1` 证据位于临时目录 `agent-loop-budget.wB6JhG`。三组被拦截的请求 ID 都没有上游事件。

| Harness | 转发 | 拦截请求数 | Harbor 异常 | 原始评分快照 |
| --- | --- | --- | --- | --- |
| Claude Code | 1 | 1 | `UnknownApiError` | `1`，三项均通过，Harbor 汇总未计入该分数 |
| Codex CLI | 1 | 6 | `AgentAuthenticationError` | 无，Harbor 跳过验证器 |
| OpenCode | 1 | 1 | `NonZeroAgentExitCodeError` | `0`，验证器运行并记录未通过。已转发的流遇到 `BrokenPipeError` |

改成 HTTP `400` 后，用虚拟密钥实际运行了一次 Codex `B=0`。Job `codex-b0` 只记录 1 次本地拦截、0 次上游转发。Harbor 将退出分类为 `NonZeroAgentExitCodeError`，验证器运行并写入原始分数 `0`，汇总也收录了该分数。

#### 4.4 在终端复跑预算试验

在项目根目录的 VS Code zsh 终端粘贴下面整段命令。**预算就在代码块的第一行**。先用 `budget=1` 跑一次，第二次把第一行改为 `budget=8`。脚本会把这个值传给记录器的 `--budget`，每个 harness 单独计数。

```zsh
budget=1
(
  if [[ -z "${DEEPSEEK_API_KEY:-}" ]]; then
    read -rs 'DEEPSEEK_API_KEY?DeepSeek API key: '
    printf '\n'
  fi
  [[ -n "$DEEPSEEK_API_KEY" ]] || exit 1
  export DEEPSEEK_API_KEY

  budget_dir="$(mktemp -d "${TMPDIR:-/tmp}/agent-loop-budget.XXXXXX")" || exit 1
  task="tasks/smoke/cli-csv-to-json"
  recorder_url="http://host.docker.internal:8765"

  run_one() (
    harness="$1"
    run_dir="$budget_dir/$harness"
    mkdir -p "$run_dir" || exit 1

    python3 src/request_recorder.py --port 8765 \
      --budget "$budget" --log "$run_dir/requests.jsonl" &
    recorder_pid=$!
    trap 'kill "$recorder_pid" 2>/dev/null; wait "$recorder_pid" 2>/dev/null' EXIT

    for attempt in {1..25}; do
      kill -0 "$recorder_pid" 2>/dev/null || exit 1
      curl -fsS http://127.0.0.1:8765/healthz >/dev/null 2>&1 && break
      sleep 0.2
    done
    curl -fsS http://127.0.0.1:8765/healthz >/dev/null || exit 1

    case "$harness" in
      claude-code)
        unset ANTHROPIC_API_KEY CLAUDE_CODE_OAUTH_TOKEN CLAUDE_FORCE_OAUTH CLAUDE_CODE_USE_BEDROCK
        export ANTHROPIC_BASE_URL="$recorder_url/anthropic"
        export ANTHROPIC_AUTH_TOKEN="$DEEPSEEK_API_KEY"
        export CLAUDE_CODE_SUBAGENT_MODEL=deepseek-flash
        harbor run -p "$task" -a claude-code -m deepseek-flash \
          --jobs-dir "$run_dir/jobs" --job-name "b$budget"
        ;;
      codex)
        unset CODEX_API_KEY CODEX_AUTH_JSON_PATH CODEX_FORCE_AUTH_JSON
        export OPENAI_BASE_URL="$recorder_url"
        export OPENAI_API_KEY="$DEEPSEEK_API_KEY"
        harbor run -p "$task" -a codex -m deepseek-flash --ak web_search=disabled \
          --jobs-dir "$run_dir/jobs" --job-name "b$budget"
        ;;
      opencode)
        harbor run -p "$task" -a opencode -m deepseek/deepseek-flash \
          --base-url "$recorder_url" --api-format openai_chat_completions \
          --api-key-name DEEPSEEK_API_KEY \
          --jobs-dir "$run_dir/jobs" --job-name "b$budget"
        ;;
    esac
  )

  for harness in claude-code codex opencode; do
    run_one "$harness"
  done

  printf '\nBudget results directory: %s\n' "$budget_dir"
  open "$budget_dir"
)
```

#### 4.5 验收新版预算试验

| task_id | harness | harness_version | model_id | budget | model_calls | stop_reason | reward | elapsed_seconds |
| --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: |
| cli-csv-to-json | claude-code | 2.1.329 | deepseek-flash | 1 | 1 | budget_exhausted | 1 | 9.49 |
| cli-csv-to-json | codex | 0.171.0 | deepseek-flash | 1 | 1 | budget_exhausted | 0 | 13.97 |
| cli-csv-to-json | opencode | 1.19.6 | deepseek-flash | 1 | 1 | budget_exhausted | 0 | 7.10 |
| cli-csv-to-json | claude-code | 2.1.329 | deepseek-flash | 8 | 3 | completed | 1 | 17.23 |
| cli-csv-to-json | codex | 0.171.0 | deepseek-flash | 8 | 5 | completed | 1 | 29.79 |
| cli-csv-to-json | opencode | 1.19.6 | deepseek-flash | 8 | 4 | completed | 1 | 11.91 |

`B=1` 的结果在临时目录 `agent-loop-budget.1KprAS`。Claude Code、Codex CLI 和 OpenCode 分别有 6、1 和 1 条 `blocked` 记录。全部被拦截的请求 ID 都没有 `forwarded`、`upstream_response` 或 `upstream_error`，三个验证器都写出了 `reward.txt`。Claude Code 的已落盘实现通过了三个用例，Harbor 因 `UnknownApiError` 将它排除在 job 平均分之外。OpenCode 的第一个已转发流在本地写回时记录了 `BrokenPipeError`，单独保留为流错误。

`B=8` 的结果在临时目录 `agent-loop-budget.Gwt4fO`。三个 trial 均在八次以内正常结束，未触发拦截。第九次请求的边界已用模拟上游验证。`elapsed_seconds` 来自 Harbor 的 trial 起止时间。Codex 的版本以轨迹和会话记录为准，trial 元数据的版本字段误收录了一条临时目录清理警告。

第 4 步通过。`model_calls` 和预算耗尽来自记录器的生成转发与拦截事件，`reward` 来自试题验证器的原始文件。

### 第 5 步 · 无头 Chromium 本地 Web 题

#### 5.1 创建便签页和浏览器验证器

题目位于 `tasks/smoke/web-save-and-reload/`。原始便签页在点击保存后会显示 `Saved`，但没有写入持久存储。参考解把内容写入浏览器的 `localStorage`。校验由 Playwright 驱动真正的 Linux Chromium，在页面上输入带 Unicode 和换行的随机文本、点击保存并刷新。还检查未保存草稿不会覆盖上次内容，以及第二次保存可以替换第一次的内容。

| 命令或文件 | 用途 | 实际结果 |
| --- | --- | --- |
| `environment/app/`、`environment/Dockerfile` 和 `solution/solve.sh` | 提供本地应用、Chromium 环境和参考解 | 文件已创建 |
| `node --check` 和 `bash -n` | 检查应用、验证器和参考解的语法 | 通过 |
| `harbor run -p tasks/smoke/web-save-and-reload -a oracle` | 在 Linux 容器里验证参考解的浏览器行为 | 1 次 trial，0 个异常，分数 `1`。全程约 9 分 15 秒，其中首次环境准备约 9 分 10 秒，验证器约 3 秒 |
| `harbor run -p tasks/smoke/web-save-and-reload -a nop` | 验证初始缺陷会被浏览器发现 | 1 次 trial，0 个异常，分数 `0`。应用和 Chromium 启动均通过，保存后刷新时文本为空 |

`test-stdout.txt` 会输出 `PASS app_start`、`PASS browser_start Chromium …` 和各浏览器断言。如果失败，日志中的 `FAIL app_start`、`FAIL browser_start` 或 `FAIL browser_assertion` 对应三个排查阶段。

`oracle` 原始结果位于临时目录 `agent-loop-web.Oq3YOC/oracle/`。验证器成功启动应用和无头 Chromium `156.0.8078.79`，保存后刷新、丢弃未保存草稿和替换旧便签三项断言全部通过。

`nop` 原始结果位于 `agent-loop-web.Oq3YOC/nop/web-save-and-reload__8mtm3YV/`。`verifier/test-stdout.txt` 记录 `PASS app_start`、`PASS browser_start Chromium 156.0.8078.79` 和 `FAIL browser_assertion: saved note after reload`。

#### 5.2 用 DeepSeek + Claude Code 跑一次真实 Web trial

| 命令或检查 | 用途 | 实际结果 |
| --- | --- | --- |
| 用 `--budget 8` 启动请求记录器，以 `claude-code` 和 `deepseek-flash` 运行 Web 题 | 验证同一个调用预算可以从 CLI 题迁移到浏览器验收任务 | 向 DeepSeek 转发 8 次，拦截 6 次。被拦截的请求没有上游记录，停止原因为 `budget_exhausted`，trial 耗时 35.46 秒 |
| 检查 `requests.jsonl`、`agent/trajectory.json` 和 `verifier/` | 核对调用数、工具操作、浏览器日志和原始评分 | Claude Code `2.1.329`，8 个已记录的工具结果。Chromium `156.0.8078.79`，应用和浏览器均启动成功，三项断言全部通过，原始分数为 `1` |

Harbor 将预算耗尽后的退出记录为 `UnknownApiError`，因此 job 汇总没有计入分数。验证器仍对已落盘的修复评分，`verifier/reward.txt` 为 `1`。第 5 步通过。

#### 在哪里看这次 Web trial 的轨迹

轨迹位于结果目录的 `jobs/<job 名>/<trial 名>/agent/trajectory.json`。这次可以直接在 VS Code 打开。

```bash
web_run="${TMPDIR:-/tmp}/agent-loop-web-agent.bLlEbL"
trial="$web_run/jobs/claude-web-b8/web-save-and-reload__i7qaGqy"
open -a "Visual Studio Code" "$trial/agent/trajectory.json"
```

先看 `agent` 中的版本和模型，再看 `steps`。`source=agent` 是 agent 的回合，`tool_calls` 是发出的工具操作，`observation.results` 是对应结果。评分在同一 trial 的 `verifier/reward.txt`，浏览器日志在 `verifier/test-stdout.txt`。

这次轨迹最后一条 `agent` 记录是预算耗尽的错误，Harbor 仍给它标了 `llm_call_count=1`。因此轨迹合计为 `9`，实际转发是 `8`。核对预算时以运行目录顶层的 `requests.jsonl` 为准。

### 第 6 步 · 封装可复跑的测评入口

| 检查 | 用途 | 实际结果 |
| --- | --- | --- |
| `scripts.run_smoke --list` | 查验配置矩阵和筛选条件 | 全量列出七项，CLI `B=1` 筛选列出三个 harness |
| 用虚拟密钥和 `B=0` 运行完整封装 | 验证两道题、三个 harness、独立预算、评分和文件输出 | 四个 Docker trial 均完成本地拦截与评分，每个都是 0 次上游请求、原始分数 `0`。检查产物未发现虚拟上游密钥 |
| 用前面七次真实运行的原始产物验证 `scripts.summarize_runs` | 核对版本、耗时、调用数、停止原因和原始分数 | 七行汇总与第 4、5 步的测评证据一致 |

封装入口部署在 Mac 上，容器只收到当次请求入口的临时令牌。真实 DeepSeek 密钥只用于入口联系上游。使用真实密钥复跑的七个 trial 都生成了原始评分，全部调用数符合配置上限。复跑命令和文件导航见文档开头。[最终复跑对照表](runs/20261120T092908Z-encathpx/summary.md)

## 第一阶段总结

### 总体流程

先用 Harbor 官方 Hello World 样例验证 `oracle` 和 `nop` 的评分链路，再建立自己的 CLI 和 Web 烟雾题。CLI 题增加了写死样例的对照，Web 题在真实无头 Chromium 中检查编辑、保存和刷新。三种 harness 使用同一个 `deepseek-flash` 模型，先跑通各自的协议，再统一经请求入口计数和限额。最后把已验证组合写入 `smoke.yaml`，每次复跑保存配置快照、版本、请求日志、Harbor 原始结果和对照表。

最终复跑覆盖 CLI 题的三个 harness、两种预算，以及 Web 题的 Claude Code `B=8`，共七个 trial。CLI 的三个 `B=1` trial 各转发 1 次，后续请求均在入口拦截，验证器仍产出分数。比如 Codex `B=1` 的请求 `60c9519f691e4c7a914d2e1bade62b8c` 只有 `blocked` 事件，没有上游事件。CLI 的 `B=8` 三组均正常结束并得 `1`。Web trial 转发 8 次并触发预算，Harbor 最终记录 `AgentTimeoutError`，但对已落盘修复运行了验证器，Chromium 三项行为断言全部通过，原始分数为 `1`。[最终复跑对照表](runs/20261120T092908Z-encathpx/summary.md) · [Codex B=1 请求日志](runs/20261120T092908Z-encathpx/cli-csv-to-json/codex/b1/requests.jsonl)

### 实现技术

| 部分 | 技术和作用 |
| --- | --- |
| 任务和执行环境 | Harbor `0.26.0`、Linux Docker 和每题的 Dockerfile。镜像预装固定版本的 harness，用独立容器执行和评分 |
| 模型连接 | Claude Code 使用 Anthropic Messages，Codex CLI 使用 Responses，OpenCode 使用 Chat Completions，三个协议均接入 `deepseek-flash` |
| 预算和日志 | Python 请求入口保留 SSE 流，在转发前原子占用名额。`requests.jsonl` 记录生成、上游响应、网络错误和拦截。ATIF 轨迹用于检查工具操作 |
| 题目验证 | CLI 用 Python 解析 JSON、比较期望值。Web 用 Node.js 启动本地页面，由 Playwright 驱动无头 Chromium 做交互断言。两题都将原始评分写入 `verifier/reward.txt` |
| 批量运行 | YAML 声明题目和组合，Python 逐 trial 启动 Harbor 并生成 Markdown 和 JSON 汇总。凭证从环境注入 |

### 批量建题时复用的步骤

1. **先写验收规则。** 为每题定好入口、输入输出、可观察行为和边界条件。沿用 `instruction.md`、`task.toml`、`environment/`、`solution/`、`tests/` 结构。
2. **按题型复用环境和验证器。** CLI 题沿用调用程序、解析输出并比较结果的结构。Web 题沿用启动本地服务、等待就绪、用 Chromium 操作页面并分阶段记录失败的结构。每个 trial 用干净容器，避免沿用上次的文件或浏览器状态。
3. **先做正负对照。** 每题用 `oracle` 验证参考解得分、用 `nop` 验证初始状态失败，再选择一个只对样例有效的实现或常见错误版本，确认用例能识别特判。查看原始评分和验证器日志，区分题目失败与环境故障。
4. **小批真实试跑后加入矩阵。** 先用一个已接通的组合确认轨迹、请求和评分都落盘，再把题目及各 harness 的预算加入实验 YAML。以入口的 `forwarded` 计实际调用，以 `blocked` 判断耗尽，以 `verifier/reward.txt` 取分数。
5. **保留批次证据。** 每批保存 `config.yaml`、`metadata.json`、`summary.md`、`summary.json` 和逐 trial 原始文件。遇到无评分或异常，从 `jobs/trial/` 和请求日志一起定位，再决定是否重跑该组合。

### 十题 pilot 统一复跑

使用安装了 Harbor 0.26.0 和 PyYAML 的同一个 Python 环境，从项目根目录运行：

```bash
python -m scripts.run_pilot --list
python -m scripts.run_pilot --validate
python -m scripts.run_pilot --validated runs/<通过的无模型验收目录>
```

入口读取 `configs/experiments/pilot.yaml`，串行运行 Claude Code + deepseek-flash、B=8、agent 480 秒。镜像由 `agent-loop-bench-<小写任务ID>-preflight` 本地标签提供；预检比对公开夹具和工作目录，运行前核对实际镜像 ID。可重复传入 `--task` 选择子集。验收收据绑定所选任务、镜像和 runner 源码。Web 与 Game 镜像使用 Node 进行预检和进程清理，额外核对 Chromium 和 Playwright。缺镜像会记录环境准备失败。旧版烟雾入口仍用于历史烟雾配置。

### Claude Code 原始日志压缩

Pilot 和 smoke runner 在 Harbor 进程退出后，将已有 `result.json` 的 trial 中的 `agent/claude-code.txt` 无损压缩为 `agent/claude-code.txt.gz`。校验通过后才删除原文本。可用 `gzip -dc <日志路径>` 查看原始事件。旧运行可用 `python -m scripts.compress_agent_logs runs` 批量压缩。
