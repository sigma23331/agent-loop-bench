# 在 Windows 上运行 70 题难度标测

按顺序完成四件事：在 Mac 上传经审核的项目文件并单独转移冻结材料，在 Windows 装好 WSL 环境，查新 Key 的可用额度，最后对已通过本机预检的题做小规模正式试跑。搭环境、查余额、检查镜像和运行 `preflight` 均消耗 0 次生成请求。`pilot` 和 `run` 会发出计费请求。

这批计划包含 70 个唯一 `pool_id`。17 道有 Harbor 题包，26 道指向固定提交中的记录，27 道指向项目里的记录。迁移时按实际预检结果决定可跑范围。缺起始源码、验收器、依赖或镜像的题继续保留阻塞状态。原 Mac 实验的成绩和轨迹保留在原目录，Windows 从新的运行账本开始。

## 1. 在 Mac 准备 GitHub 仓库和材料包

在 GitHub 网页创建一个空的 **Private** 仓库，例如 `agent-loop-bench`。当前项目目录没有 Git 元数据。以下命令在 **Mac 终端**执行，把 `YOUR_ACCOUNT` 换成 GitHub 用户名。按组织规定或上游许可审核拟上传的源码、题包、验收器、参考解、归档和记录。私有仓库的协作者也能读取已提交的数据。受限材料请走你有权使用的私下传输渠道。

```bash
cd "$HOME/Desktop/代码/agent-loop-bench"
git init -b main
git config core.autocrlf false
git status --short --ignored
git add -- .gitignore .env.example README.md AGENTS.md requirements-analysis.txt docs scripts src
# 审查并确认下列目录可上传后，再逐个加入。需要私下传的材料保留原相对路径。
git add -- configs tasks resources archive
git diff --cached --stat
git diff --cached --name-only
git check-ignore .env runs/20261209-pool70-deepseek/pending.jsonl.gz
```

提交前检查暂存列表，确认只有可分享的文件。`.env`、旧运行日志、历史轨迹、Docker 导出和认证文件留在本机。`.env.example` 只保留空 Key 和示例配置。可以先用下面的命令排查形似凭据的文本，它只列文件名，输出需要逐项核对。若发现真密钥，暂停提交，移出暂存区并轮换该 Key。曾以截图或聊天转发过的密钥也应轮换。

```bash
git grep --cached -I -l -E 'sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9_]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----' -- .
git diff --cached --check -- README.md docs/windows-pool70.md
git commit -m "Add Agent Loop Bench and Windows calibration guide"
git remote add origin https://github.com/YOUR_ACCOUNT/agent-loop-bench.git
git push -u origin main
```

用 GitHub 的登录或凭据管理器处理 Git 认证。模型 API Key 与 GitHub 认证是两套凭据。保持冻结文件的字节和换行符，题包需要通过哈希校验。

`runs/` 被 Git 忽略。另打一个材料包，保留内部目录结构。执行前确认你有权把这些材料转移到目标电脑。这个包包含冻结清单、历史对照的小型索引、已恢复的题包及其材料收据。

```bash
COPYFILE_DISABLE=1 tar --exclude='*.log' -czf "$HOME/Desktop/pool70-materials.tar.gz" -C runs \
  20261209-pool70-deepseek/pending.jsonl.gz \
  20261209-pool70-deepseek/pending.md \
  20261209-pool70-deepseek/history.jsonl.gz \
  20261209-pool70-deepseek/packages \
  20261209-pool70-deepseek/stage
shasum -a 256 "$HOME/Desktop/pool70-materials.tar.gz"
```

把材料包和打印的 SHA-256 一起传到 Windows。Mac 的 `deepseek/`、`control/`、`plan.json`、`pilot.json`、`image-locks/` 和报告继续留作原实验的证据。若未来有可迁移的冻结镜像，可通过 `docker image save` 单独导出，并在 Windows 用 `docker image load` 恢复后比对镜像 ID。此前清理已经移除了部分镜像，导出命令要求本地确实还有对应镜像。

## 2. 在 Windows 配置 Ubuntu 和 Docker

先打开 **管理员 PowerShell**。已有 Ubuntu 时先用 `wsl -l -v` 检查，列表里的目标发行版要显示 `VERSION 2`。首次安装后按提示重启并设置 Ubuntu 用户名和密码。 [Microsoft WSL 安装文档](https://learn.microsoft.com/windows/wsl/install)

```powershell
wsl --install -d Ubuntu-24.04
wsl --update
wsl -l -v
```

启动 Docker Desktop，在设置中启用 **Use the WSL 2 based engine**，然后到 **Resources → WSL Integration** 打开 Ubuntu 的集成并应用。Docker Desktop 使用 Linux 容器模式。之后的命令都在 **Ubuntu 终端**运行，项目放在 `~/work`。WSL 集成会提供 Docker CLI。 [Docker Desktop 的 WSL 2 文档](https://docs.docker.com/desktop/features/wsl/)

```bash
sudo apt update
sudo apt install -y git curl ca-certificates python3 python3-venv
docker version
docker info --format '{{.OSType}}/{{.Architecture}} CPUs={{.NCPU}} MemoryBytes={{.MemTotal}}'
docker compose version
docker buildx version
```

`docker version` 应显示 `Server`，`docker info` 应显示 `linux`。记下架构，普通 Intel 或 AMD Windows 电脑通常显示 `x86_64`。先串行运行。为 Docker 和 WSL 留足内存，尤其是编译类题，遇到 OOM 先查看容器退出状态和 `docker stats --no-stream`。本项目启用轨迹保留时，在输出所在文件系统可用空间低于 40 GiB 会停发新任务。也检查 Windows 上放置 Docker 数据盘的盘符，WSL 里的 `df -h .` 不能代替 Windows 宿主磁盘的检查。

## 3. 拉取项目并安装固定版本

```bash
mkdir -p ~/work
cd ~/work
git clone -c core.autocrlf=false https://github.com/YOUR_ACCOUNT/agent-loop-bench.git
cd agent-loop-bench
python3 -m venv .venv
.venv/bin/python -m pip install 'harbor==0.26.0' -r requirements-analysis.txt
export AGENT_LOOP_PYTHON="$PWD/.venv/bin/python"
export PATH="$HOME/.local/bin:$PATH"
./scripts/bench-python --version
.venv/bin/harbor --version
```

下面安装评测固定的 Claude Code `2.1.131`。它在本项目中负责代理控制，正式生成经项目网关发送给 DeepSeek。本流程的凭据是网关的 Key，从终端环境注入。以后每次重开 Ubuntu 终端，进入项目目录后重新执行上面两行 `export` 并核对版本。 [Claude Code 固定版本安装说明](https://code.claude.com/docs/en/setup#install-a-specific-version)

```bash
curl -fsSL https://claude.ai/install.sh -o /tmp/agent-loop-claude-install.sh
bash /tmp/agent-loop-claude-install.sh 2.1.131
claude --version
```

将材料包放到 Windows 的 Downloads。把 `YOUR_WINDOWS_USER` 换成实际 Windows 用户目录名。先与 Mac 打印的整包 SHA-256 比对，再解包。

```bash
bundle='/mnt/c/Users/YOUR_WINDOWS_USER/Downloads/pool70-materials.tar.gz'
sha256sum "$bundle"
mkdir -p runs
tar -xzf "$bundle" -C runs
sha256sum runs/20261209-pool70-deepseek/pending.jsonl.gz
```

清单校验值应为 `8a2daecb16db0ac22203c84eea20a28367e5a8ce6ac9163134be808651fef406`。`prepare` 还会校验 70 个唯一 ID。若固定云端记录也在你的另一个 Git 仓库里，把那个仓库拉到 WSL，并在运行 `prepare` 时附加 `--cloud-git /home/你的Ubuntu用户名/work/材料仓库`。该仓库需要保留 `pending.jsonl.gz` 中 locator 指向的固定提交，仅有最新分支有时不够。

## 4. 用新 Key 先查额度

若新 Key 来自**原共享网关**，现有 70 题入口仍适用，它要求模型请求名 `deepseek-v4.1-flash` 和实际返回的模型标识 `deepseek-v4-1-flash-261017`。该网关当前配置是明文 HTTP，执行本节余额查询也会把 Bearer Key 发往该服务器。先确认新 Key 确实签发给这个地址，并且允许在当前网络使用 HTTP。优先在提供方账户后台查看余额。若新 Key 来自**不同提供方或不同地址**，先在其官方控制台查余额，记下币种、计费单位、是否共享额度，以及有效期。当前入口的余额查询绑定旧网关，换地址或只改 `.env` 无法切换。新服务需要匹配 Anthropic Messages 的流式响应和工具调用协议、固定模型身份，以及能供脚本安全暂停的余额接口。只有 OpenAI Chat Completions 接口时，接入兼容层后须重新验收，再独立评测。

确认可以用原网关后，在 Ubuntu 的项目目录执行以下命令。粘贴 Key 时终端会隐藏输入，Key 只存在于当前终端环境。此处从版本配置读取地址，查询使用 `/v1` 后缀。

```bash
export BENCH_CUSTOM_BASE_URL="$(./scripts/bench-python -c \
  'import json; print(json.load(open("configs/experiments/multimodel/deepseek50-new-20261207.json"))["models"][0]["base_url"].rstrip("/") + "/v1")')"
read -rsp '粘贴新 API Key 后按回车：' BENCH_CUSTOM_API_KEY
printf '\n'
export BENCH_CUSTOM_API_KEY
test -n "$BENCH_CUSTOM_API_KEY" && printf 'API Key 已加载\n'
./scripts/bench-python -c 'import json; from scripts.check_deepseek33_ready import balance; print(json.dumps(balance(), indent=2))'
```

`total_available` 是该接口报告的可用额度单位，`total_granted` 和 `total_used` 是授予和使用额度。共享账户的变化还可能来自其他使用者。额度单位与生成请求没有一比一关系，余额为正也不能保证跑完。看到 `401/403` 先核对 Key、地址和权限，看到 `402` 或余额为 0 就暂停。余额接口不可用时，先查询服务方后台并排查接口，再运行正式批次。遇到填写提示时重新输入即可，避免把 Key 贴进命令、文件或截图。

## 5. 恢复镜像并做零模型预检

```bash
./scripts/bench-python scripts/run_pool70_calibration.py prepare
./scripts/bench-python scripts/run_pool70_calibration.py preview
```

`prepared` 是当前材料和基础镜像已就绪的题，`preflight_passed` 是已完成无模型预检的题。缺什么可查看 `runs/20261209-pool70-deepseek/report.md` 的阻塞列表及 `materials.json`。预览会显示 70 题、每题 50 次、总计上限 3,500 次和输出路径。70 是计划数量，以预检通过名单来选实际运行题。

先取一个已冻结的 `linux/amd64` 镜像验证恢复链，以下示例对应项目 `tasks/` 里已有 Harbor 题包的一道 DeNovoSWE 题。严格保留 digest。镜像源拒绝下载或内容指纹不同就保留阻塞证据。SciCode 的旧 `scicode-cpu` 是本地锁定的 `linux/arm64` 镜像，普通 x64 Windows 需要恢复该准确镜像并验证 ARM64 容器能运行。换成新构建的 x64 镜像需要另行验证和记录实验差异。

```bash
trial_id='DeNovoSWE::bambinos_formulae_pr115'
image='aweaiteam/denovoswe@sha256:7bb78a42ca7fcafece3139ae4fc15049ca12d6d2f87df5284e1cb210dbf6a034'
docker pull --platform linux/amd64 "$image"
docker image inspect --format '{{.Id}} {{.Architecture}}' "$image"
./scripts/bench-python scripts/run_pool70_calibration.py prepare
./scripts/bench-python scripts/run_pool70_calibration.py preflight --id "$trial_id"
./scripts/bench-python scripts/run_pool70_calibration.py preview --id "$trial_id"
```

示例预期镜像 ID 为 `sha256:7bb78a42ca7fcafece3139ae4fc15049ca12d6d2f87df5284e1cb210dbf6a034`，架构为 `amd64`。预检用无模型空提交检查冻结提交、解题容器隔离、独立评分和正常零分，输出 `ready` 后这个 ID 才可正式试跑。预检可以在未加载 Key 的终端运行。若预检失败，先看 `control/` 下的收据和 Harbor 日志，再修材料、Docker 或评分链路，分数留空。

## 6. 小规模正式试跑、批量运行及断点继续

这一步会消耗新 Key 的额度。先确认预览里的模型和 ID，选至多 3 道通过预检的题，尽量覆盖不同材料来源。首次只测一题时，使用上一节预检通过的 `trial_id`。可以重复传 `--id` 来指定增加的试跑题，每道最多 50 次生成请求，发送后的网络重试也计数。

```bash
./scripts/bench-python scripts/run_pool70_calibration.py pilot --id "$trial_id"
cat runs/20261209-pool70-deepseek/pilot.json
```

看到 `accepted: true` 后，检查题目的 `summary.json` 里确有模型返回标识、工具反馈、冻结提交和独立评分。试跑得到的有效成绩会直接计入本批，即使是正常零分。余额仍可用且你确认扩大范围后执行以下命令。未通过预检的题仍会留在报告里。

```bash
./scripts/bench-python scripts/run_pool70_calibration.py preflight
./scripts/bench-python scripts/run_pool70_calibration.py preview
./scripts/bench-python scripts/run_pool70_calibration.py run
```

网络断开或需要停机时，用 `Ctrl+C` 后等待进程收尾。恢复后在原 WSL 项目目录重新加载环境和 Key，检查余额、`preview` 和 `pause.json`。试跑阶段中断时用原 `pilot` 命令，正式阶段用原 `run` 命令。账本会跳过已有有效评分的题，环境或传输故障仅在剩余请求预算内恢复，并保留各次记录。余额耗尽、余额无法查询或者提供方错误时脚本会暂停。关机或休眠会中断运行，长批次期间保持 Windows 通电和联网。

```bash
./scripts/bench-python scripts/run_pool70_calibration.py report
git status --short
docker system df
df -h .
unset BENCH_CUSTOM_API_KEY
```

结果在 `runs/20261209-pool70-deepseek/`。`results.jsonl` 是逐题结果，`report.md` 汇总各题源的有效分母、通过数、故障和加权结果。`deepseek/` 里有逐次 `summary.json`、请求计数、评分证据和可用的压缩轨迹。备份时保留实验目录及目录结构，用私下渠道转移。运行期间保留计划、请求日志及当前锁定镜像。Windows 上用任务管理器和 `docker stats` 观察内存，脚本里的 macOS `memory_pressure` 检查在 WSL 上会跳过。完成后可按镜像 ID 清理本批新增、确认可恢复且没有其他任务引用的镜像，避免全局 `prune` 清掉其他项目的数据。历史 Mac 结果应与 Windows 结果分开保存，比较时注明覆盖范围、网关、实际模型身份及机器环境。
