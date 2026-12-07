# 用类型保障约束

- 同一原始类型承载不同语义时，给各自独立的类型，在创建时校验一次。
- JSON、RPC、CLI 参数、配置、环境变量和数据库行先从系统边界通过解析函数，得到有类型的领域数据。
- 把变体分支处理齐全。有权威 schema 时从它派生类型，避免手写一份平行结构。

TypeScript 写法见 `references/typescript-practices.md`。
