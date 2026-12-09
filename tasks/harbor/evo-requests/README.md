# SWE-EVO requests 原生 Harbor 任务

原始ID：`psf__requests_v2.27.0_v2.27.1`。起始提交：`0192aac24123735b3eaf9b08df46429bb770c283`。

用途：统一评测流程的通过对照，不因本次接入而新增长程难度标签。2026-11-26已通过原生Harbor的参考解和空解验证，未调用模型。

- `instruction.md`：原题面，字节不变。
- `environment/`：基于固定本地依赖镜像构建的起始环境。原代码保留，删除Git历史和缓存；不包含参考补丁或隐藏测试包。
- `solution/`：仅供可信oracle对照的原参考补丁，不能发给被测模型。
- `tests/`：可信的原测试包、验收描述及共享pytest验收器，只由Harbor上传到独立验收环境。
- `task.toml`：资源、普通用户、独立验收和提交收集配置。
- `provenance.json`：来源、版本、输入校验码和适配说明。

固定本地基础镜像是 `reference-bench-audit-evo-requests:20261126`，校验ID见provenance。其依赖与上轮相同，含pytest-mock 3.14.0。它是当前本机复现入口，不是已经发布到公开镜像仓库的可移植题包。

标准Harbor任务格式可供原生入口读取。项目推荐统一入口（从项目根目录运行）：

```sh
./scripts/bench-python scripts/validate_harbor_tasks.py --task evo-requests
```

该入口用Harbor公开Job API，固定只运行oracle和nop。除原生任务能力外，还检查停止后台进程、冻结交接和上轮成绩一致性。直接绕过此入口使用Harbor命令，不会自动带上项目的这些附加核查，也不会自动获得B=50请求限制。

结果预期：oracle得分1，203通过、11跳过；nop得分0，201通过、2失败、11跳过。验收保持文件级原测试口径，不声明复现SWE-EVO完整trajectory evaluator。

后续模型运行尚未接入此原生流程。宿主任务目录包含答案与隐藏测试，不能整体挂载给模型；模型只能看到隔离容器里的题面和起始代码。
