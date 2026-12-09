# feature-sympy-puiseux 原生Harbor任务

原题未修订。原题面、起点和原测试保持不变；参考解与空解已验证。

范围状态：本轮未发现明显范围冲突。要求完整有理数与Puiseux运算系统，测试围绕构造、规范化、表示、算术、幂和求导。参考接口移植缺_pow_pint、_cmp等内部辅助函数时会失败；堆栈均回到目标运算调用链，属于自然实现工作，不能据此判题目有错。此前GPT已两次独立通过，仍不等于DeepSeek难度已标定。

统一入口（项目根目录）：

```sh
./scripts/bench-python scripts/validate_harbor_tasks.py --task feature-sympy-puiseux
```

该入口只运行oracle和nop，不调用模型。`solution/`和`tests/`只供可信控制／验收，不能整体挂载给被测模型。`environment/`只有构建材料，镜像内不保留答案补丁与隐藏测试包。

依赖镜像ID、共享源码位置、原ID及来源链接见provenance.json。参考来源：original_complete_base_before_official_mask。

本轮结论见../../../docs/harbor-batch8-review-20261126.md。
