# feature-packaging 原生Harbor任务

原题未修订。原题面、起点和原测试保持不变；参考解与空解已验证。

范围状态：格式契约与依赖闭包待澄清。原测试要求输出头名称及折行空格的精确形式，并区分charset=UTF-8与charset=utf-8；题面未把这些精确格式逐项说清。只移植题面参考接口还缺解析、序列化等内部辅助实现，这部分与目标功能有关，不能仅凭移植失败判坏题。

统一入口（项目根目录）：

```sh
./scripts/bench-python scripts/validate_harbor_tasks.py --task feature-packaging
```

该入口只运行oracle和nop，不调用模型。`solution/`和`tests/`只供可信控制／验收，不能整体挂载给被测模型。`environment/`只有构建材料，镜像内不保留答案补丁与隐藏测试包。

依赖镜像ID、共享源码位置、原ID及来源链接见provenance.json。参考来源：original_complete_base_before_official_mask。

本轮结论见../../../docs/harbor-batch8-review-20261126.md。
