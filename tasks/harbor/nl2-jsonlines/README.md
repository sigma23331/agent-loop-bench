# nl2-jsonlines 原生Harbor任务

原题未修订。原题面、起点和原测试保持不变；参考解与空解已验证。

范围状态：精确契约待澄清。题面中read()既有逐行读取表述，也有返回整列表的表述；原测试另要求repr含特定包装字符串。空仓库起点合理，但历史生成参考实现不是作者金标准，且最小安装脚手架未验证题面所有文档、依赖和工程要求。

统一入口（项目根目录）：

```sh
./scripts/bench-python scripts/validate_harbor_tasks.py --task nl2-jsonlines
```

该入口只运行oracle和nop，不调用模型。`solution/`和`tests/`只供可信控制／验收，不能整体挂载给被测模型。`environment/`只有构建材料，镜像内不保留答案补丁与隐藏测试包。

依赖镜像ID、共享源码位置、原ID及来源链接见provenance.json。参考来源：historical_generated_implementation_with_control_only_install_metadata。

本轮结论见../../../docs/harbor-batch8-review-20261126.md。
