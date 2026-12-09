# feature-sympy-inverse 原生Harbor任务

原题未修订。原题面、起点和原测试保持不变；参考解与空解已验证。

范围状态：明确接口与额外上下文待定。题面明确只实现列出的接口，但遮蔽涉及46个文件，目标测试含Matrix／DDM／SDM等入口。放回声明接口仍46项失败；保留旧GPT声明接口并恢复其余原上下文后92项通过、25项跳过。内部导入接线与真正超出题面的工作还须分开。

统一入口（项目根目录）：

```sh
./scripts/bench-python scripts/validate_harbor_tasks.py --task feature-sympy-inverse
```

该入口只运行oracle和nop，不调用模型。`solution/`和`tests/`只供可信控制／验收，不能整体挂载给被测模型。`environment/`只有构建材料，镜像内不保留答案补丁与隐藏测试包。

依赖镜像ID、共享源码位置、原ID及来源链接见provenance.json。参考来源：original_complete_base_before_official_mask。

本轮结论见../../../docs/harbor-batch8-review-20261126.md。
