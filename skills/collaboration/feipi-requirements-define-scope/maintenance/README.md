# 定义需求范围

消费方是直接起草需求的用户和 Multica 需求管理入口。调用 ID 依照领域、动作、对象命名。输入为原话、原约定和可访问证据。交回草稿或差异，格式由调用者决定，不依赖外部系统。

[Anthropic 的 write-spec](https://github.com/anthropics/knowledge-work-plugins/blob/main/product-management/skills/write-spec/SKILL.md) 在起草前补读材料。这里保留必要调查，允许一句话需求，不强制完整规格书。验收重点是更正和猜想不会悄悄变成已决定的工作。

运行 `bash tests/run.sh` 检查可独立分发和用例结构。按 `evals/cases.json` 在独立目录只给执行者入口和原始请求，由复核者对照判据审阅输出。另从需求管理入口核对补卡差异。
