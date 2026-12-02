---
name: feipi-skill-govern
description: 创建、重构或审计 Skill，明确触发条件、执行步骤和交付结果，并用实际任务验证是否达到用户目标。
disable-model-invocation: false
icon: shield
color: purple
---

# Skill 工程治理

处理 Skill 的创建、重构和审计。普通业务执行走对应 Skill。先确定目标源码、预期结果和授权范围。明确全仓授权时按 registry 确定目标集合。

1. 从本 Skill 根读 `references/governance-process.md`，沿目标的正式入口和消费者建立问题基线。只请求审计时，交问题、位置、依据和建议。
2. 已授权修改时，按照该流程修复所属规约、实现及必要消费者。
3. 验收时读 `references/workflow.md` 中与本次改动相关的检查。按 `references/quality-checklist.md` 核对交付，给出逐项结果、证据和未解决项。

| 遇到的任务 | 从本 Skill 根按需读取 |
| --- | --- |
| 新建或调整分发结构 | `references/development-layout.md`；需要脚手架时用 `scripts/init_skill.sh` |
| 命名或归类 | `references/naming-conventions.md`、`references/skill-classification.md` |
| 写入口、指令或引用 | `references/entry-writing.md`；涉及指令强度时读 `references/instruction-language.md` |
| 修改触发、元数据或图标 | `references/frontmatter-policy.md`；选图时读 `references/skill-icons.md` |
| 审计外部迁入的候选 | `references/migration-policy.md` |
| 需要跨阶段恢复或交接 | `references/governance-artifacts.md` |
| 需要用户确认候选 | `references/manual-review.md` |
| 有生效改动需记录版本 | `references/version-changelog-policy.md` |

项目迁移的起稿、译写、派发和交审走项目指定的迁移 Skill。Kit 校验命令见 `references/workflow.md`「本仓库的必要检查」。
