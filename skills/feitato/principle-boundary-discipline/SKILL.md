---
name: principle-boundary-discipline
description: 接入校验、错误处理或框架适配器时，在系统边界校验并收窄类型，内部信任领域类型，保持业务函数纯净。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 在系统边界校验

参数、配置、网络或外部 API 的数据跨入系统时，当场校验、收窄类型并处理错误。把原始数据解析为领域类型，公共接口避免暴露传输或框架类型。内部信任类型，省掉重复校验和多余的空值检查。业务逻辑用纯函数，外层只负责调用。

检查当前数据是否正在跨越边界。没有跨越时，再次校验是重复工作。能由薄外层调用纯函数时，就提取该函数。
