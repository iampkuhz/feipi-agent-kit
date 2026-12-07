---
name: principle-migrate-callers-then-delete-legacy-apis
description: 简化或重构内部 API 时，若没有外部兼容依赖且项目能承受协同变更，在同一轮迁完调用方并删除旧接口。
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: shield
color: purple
---

# 迁完调用方就删除旧接口

同步更新测试，让断言覆盖新契约。删除只保护重构前实现细节的测试。
