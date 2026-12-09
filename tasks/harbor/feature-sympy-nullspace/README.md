# feature-sympy-nullspace 原生Harbor任务

原题未修订。原题面、起点和原测试保持不变；参考解与空解已验证。

范围状态：依赖及验收边界待定。题面列4个DomainMatrix方法，遮蔽跨18个生产文件；原目标文件还直接测试DDM／SDM等接口。只放回4个原始方法仍70项失败；保留旧GPT的4个接口、补回其他原上下文后86项全过。说明原失败不能只归因于这4个接口，仍需判断跨层恢复是否属于题意。

统一入口（项目根目录）：

```sh
./scripts/bench-python scripts/validate_harbor_tasks.py --task feature-sympy-nullspace
```

该入口只运行oracle和nop，不调用模型。`solution/`和`tests/`只供可信控制／验收，不能整体挂载给被测模型。`environment/`只有构建材料，镜像内不保留答案补丁与隐藏测试包。

依赖镜像ID、共享源码位置、原ID及来源链接见provenance.json。参考来源：original_complete_base_before_official_mask。

本轮结论见../../../docs/harbor-batch8-review-20261126.md。
