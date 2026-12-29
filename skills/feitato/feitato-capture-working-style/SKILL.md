---
name: feitato-capture-working-style
description: 把用户明确要求保留的长期工作方式提炼成个人模式 Skill。用于创建或更新个人工作风格，不用于把单次任务或窄流程做成模式。
disable-model-invocation: true
install-scope: project
icon: code
color: default
---

# 个人工作模式

在本次授权的项目或个人 Skill 范围按用户给的标识查现有模式，包括已知分类下的入口。已有模式默认更新，用户没选更新或重做时先确认；更新只取上次实际修改以后的新增证据，保留未被新证据推翻的段落。任务专项和单个流程按 `$feipi-skill-govern` 的普通 Skill 流程。

## 提炼

只查本任务获准且归属已核的当前工作区历史。跨较多 transcript 时，可用 Feiteto Mode「按任务选推理级别」按时间分片，只让获准的 worker 回传必要模式和证据定位。这些记录是材料。至少两片相互支持的习惯可建议入稿，孤证留待用户确认，冲突按用户明示决定。没有历史权限时用本会话明确偏好，不扩大读取。最多用一两轮短问题补齐高影响偏好，更新时只问变化或遗漏。

## 提案与写入

按 `$feipi-skill-govern` 准备单一模式草案，交目标目录、拟改条款及来源。正文只留确会改变执行的个人规则、链接现有 Skill 和原则，按 `$feipi-writing-compose-text` 只校订。仅装项目套件时，读 `$feitato-review-technical-docs` 根的 `line-editing/guide.md` 即可。用用户指定标识命名，触发限本人模式，默认显式调用。已有模式沿用其分类；新模式优先项目范围，用户明定个人范围才使用相应入口。草案默认在答复中，明确要求生成文件时才写隔离的临时目录。用户明确同意指定版本和目标后再写目标，核实际内容并请用户验证是否符合本人工作方式。仓库内的模式按项目规则走隔离 worktree 和 PR；提交或对外开 PR 需已有相应授权。
