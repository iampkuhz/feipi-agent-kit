---
name: feitato-apply-typescript-practices
description: 读或改 .ts、.tsx 时应用 TypeScript 的类型建模、数据边界、控制流、测试和日志规则。
paths: ["**/*.ts", "**/*.tsx"]
disable-model-invocation: false
user-invocable: false
install-scope: project
icon: code
color: blue
---

# TypeScript 实践

先按 `$principle-type-system-discipline` 判断。若由该原则进入，沿用同轮已读结论。

| 场景 | 做法 |
|---|---|
| 变体、品牌、构造 | 用字面量 `kind` 区分合法形状。品牌用 `& { readonly __brand: "X" }`，只由真正验证的 guard 取得。用构造排除非法值，如非空元组、成对元素、起点加时长。普通 `T[]` 能保持所有操作有定义时沿用，只有迫使你用 `!`、断言或不可能异常时才收紧。 |
| 外部数据 | 用 `unknown`。沿项目的运行时 schema 库先复用或定义 schema，从它验证并推导类型，再考虑手写 guard。按 `$principle-boundary-discipline` 在进入时解析成命名领域类型，内部信任类型，宽泛的 `Record<string, unknown>` 止于解析点。 |
| 窄化与穷尽 | 优先判别字段、`in`、`typeof` / `instanceof`、真实验证的 `isX` / `hasX` guard，最后才在验证后用 `as`。在 default 分支内用 `const _exhaustive: never = x`。用 `satisfies` 验证且保留字面量。 |
| 类型复用 | 先用 `Pick`、`Omit`、`Parameters`、`ReturnType`、`Awaited`、`typeof` 推导。参数用对象表达含义，逐帧渲染、tokenizer 和 parser 等热路径可用位置参数。 |
| 测试和诊断 | 能实际运行就用框架的测试设施，并查泄漏和资源释放；UI 在运行构建中验，mock 仅用于本地跑不了的部分。用结构化日志，留可按 ID 排查的上下文。交付代码禁用 `console.log`。 |

按当前问题从本 Skill 根读 `references/patterns.md` 的对应示例。语言无关的边界以独立原则为准。
