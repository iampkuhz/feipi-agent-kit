---
name: feipi-pstack-migrate-agent-skills-tmp
description: 临时负责 Pstack 与 Feiteto 的 Agent Skill 候选迁移，处理起稿、翻写、修订、派发、续审和交审。
disable-model-invocation: false
icon: shield
color: purple
---

# FeiPi Pstack Agent Migration Skill TMP

从当前已加载的 Skill 根读取本包规程。Governance 指已安装的 `$feipi-skill-govern`，从其 Skill 根读取对应 Reference、脚本或模板。包内命令里的 `skill_root` 指当前已加载的 Skill 根绝对路径。文档中的 <project_root> 指执行本轮任务的 Kit 工作区根；本包规约仍从加载根读取。

**输入。** 待审 Skill ID 和文件相对于该 Skill 根的路径。固定原件、当前候选、适用依赖和授权范围从项目材料取得。

**输出。** 完成逐文件迁移后，依次交付四份 Markdown 中间产物：固定原件、原件解读、隔离候选、迁移审阅稿。过程证据用于复核与接续。用户明确批准后才进入正式写回。

1. **开工。** 从 Skill 根读 `references/intake.md`「接手与开工」。先辨明本轮是新写、指定修订、续审、确认还是回看，再取对应输入。有正文要翻译时，由实际译写者先执行 `references/candidate.md`「翻译前加载术语」。
2. **按文件分工。** 读 `references/intake.md`「总控与单文件会话」。总控按「文件状态与派发」和「配对会话消息排队」分配任务、核收回执；单文件会话组织子 Agent 完成预检、起稿、核验及获批后的写回。用户明确确认实际交审版本后，文件会话读同文件「批准后写回 Git 工作树」。
3. **起稿或改稿。** 读 `references/candidate.md`「术语与调用核查」「先核承接再删重复」，再按本轮动作读取其余审阅小节。实际工作只写本轮授权的隔离目标。
4. **核对阶段门禁。** 单文件会话在领取后、首稿冻结及交审前，按 `references/handoff.md`「自动检查派发、分组与交审」安排子 Agent 核对。准备交审材料时读同文件「单文件事项与交付检查」，有阻断时回传实际范围和恢复条件。
5. **整批收口。** 本轮逐文件迁移全部完成并进入批次验收时，读 `references/batch.md`「整批收口待办」和「复验项目入口」。

本入口随本轮候选迁移启用。项目收口、未结事项完成转交后停用；批准记录和历史证据由项目保留。
