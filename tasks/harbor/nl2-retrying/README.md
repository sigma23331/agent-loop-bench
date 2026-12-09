# nl2-retrying 原生Harbor任务

原题未修订。原题面、起点和原测试保持不变；参考解与空解已验证。

范围状态：回调时机待澄清。原测试要求after_attempts在前两次失败后调用，最后成功时不再次调用；题面对“每次重试后”的措辞不足以清楚区分这一时机。任务基本范围相符，参考实现同样来自历史生成结果。

统一入口（项目根目录）：

```sh
./scripts/bench-python scripts/validate_harbor_tasks.py --task nl2-retrying
```

该入口只运行oracle和nop，不调用模型。`solution/`和`tests/`只供可信控制／验收，不能整体挂载给被测模型。`environment/`只有构建材料，镜像内不保留答案补丁与隐藏测试包。

依赖镜像ID、共享源码位置、原ID及来源链接见provenance.json。参考来源：historical_generated_implementation_with_control_only_install_metadata。

本轮结论见../../../docs/harbor-batch8-review-20261126.md。
