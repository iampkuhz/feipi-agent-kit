---
name: feitato-worker-contract
description: Feitato 四席共用的 Worker 规约。接收或派出任务时核对范围和回执，按当前授权暂停、续接及复核证据。
disable-model-invocation: true
install-scope: project
icon: shield
color: yellow
---

# Feiteto Worker · 接手、派工与回接

从当前实际挂载的本 Skill 根解析路径。本轮原生加载的完整正文来自对应挂载包时，已满足入口阅读要求。仅有名称、正文不全或来源不符时，从挂载包补读 `SKILL.md`。受派接手或明确续接时，先完整读 [Worker](worker.md)，再按简报完整读本席入口和命中的 Playbook。普通角色任务仍沿本席入口。进入任务动作前执行 Worker 的输入核对。

- **发出委派或收结果。** 先读 [派工与回接](references/delegation.md)，核对当前项目和宿主支持的委派方式。
- **明显暂停或收到恢复指令。** 暂停读 [Pause safely](playbooks/pause-safely.md)，恢复读 [Session pickup](playbooks/session-pickup.md)。先核当前有效指令，只在本轮授权内继续推进。
- **共同执行触发。** 在首次项目动作前读 [执行触发](references/execution-triggers.md)。在命中的动作前按本席原则索引和 Playbook 完整读相应叶 Skill。
- **共同取证。** 已有采样只读诊断或已明确授权现场采样时，按所选角色 Playbook 从本包读 [运行证据](references/forensics.md) 的对应章节。
