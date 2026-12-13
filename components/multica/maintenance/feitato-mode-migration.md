# Feitato Mode 的 Multica 能力迁移

原 Mode 的路线按职责交给四个角色和共享 Worker。完整原版仍用于项目级单会话执行和独立仓库维护。普通单卡仍由现有工程 Workflow 接力。以下路径相对于各自 Skill 包，统一命名为 `playbooks/<路线>.md`。

| 原版路线 | 运行入口和承接者 |
| --- | --- |
| authoring-a-skill | Implementer 的 Authoring a skill 从实际目标消费者起步 |
| autonomous-run | Coordinator 持有跨 Run 原任务、退出条件和续接记录 |
| autopilot-full | Coordinator 验明授权，按已批准顺序推进独立验证和合入 |
| autopilot-stack | Coordinator 按真实 PR 依赖验整栈，交操作者合入 |
| babysit | Coordinator 跟进实际 PR 的 CI、评审及停点 |
| bug-fix | Implementer 从原操作面复现与修复 |
| eval | Verifier 接匿名材料、已有 rubric 和独立评分委托 |
| feature | Implementer 实施已审新行为并实测 |
| hillclimb | Coordinator 持有同一冻结指标。Implementer 执行 Hillclimb trial，Verifier 独立复验 |
| investigation | Analyst 整理需求、取证和现行授权 |
| multi-phase-plan | Coordinator 交依赖计划，Analyst 提供范围和验收 |
| opening-a-pr | Implementer 按授权交可复验的 PR 候选 |
| pause-safely | Worker 的 Pause safely 处理四席的显式暂停、旧唤醒和检查点 |
| perf-issue | Implementer 以一致口径处理性能修复；Verifier 用 Performance verification 独立核证 |
| prototype | Implementer 搭获准的隔离原型，交给有权决定者 |
| refactoring | Implementer 以行为基线约束结构调整 |
| runtime-forensics | Implementer 获准后在真实实例取证；Verifier 需要独立复采时共享现场约束 |
| session-pickup | Worker 的 Session pickup 拿真实版本、证据和当前授权，从各席路线接续 |
| shipping | Coordinator 对照同候选门禁和远端交付回执 |
| trace-forensics | Analyst 读取已有采样；Verifier 复核同一主张时使用共享的已有采样约束 |
| visual-parity | Verifier 对照冻结视觉基线及真实用户入口 |
| worktree-cleanup | 原 Mode 的仓库维护专项。Coordinator 受托时交实际授权和路径给可运行该入口的维护者 |

## 共用规约与职责

- **Worker 首读。** 四席各自挂独立 Mode，另共享 [Worker 规约](../../../skills/feitato/feitato-worker-contract/SKILL.md)。受派席读 `worker.md`，核项目工具边界，继而读自己的入口和命中的 Playbook。转换为手工派工或子任务时仍传可取回的任务身份、真实候选和验收，父席按同版本证据回接。
- **原则触发。** 原 Mode 的 [24 项触发](../../../skills/feitato/feitato-mode/SKILL.md#原则索引) 分配到本席原则索引与共同执行触发。Playbook 细化实际决策和调用条件。角色只读取触发的叶 Skill，按实际挂载核身份。
- **原生接力。** 常规状态接力由当前 Workflow 启动接收席。跨任务的获准派工和有界唤醒使用 Multica 的工单与 Run，Worker 查实际材料和授权。暂停在可读检查点留下当前判据；显式恢复前旧唤醒只可核对现场。验收和权限边界由对应角色按既有项目流程处理。

## 验证

交付时以原版路线目录和原则索引为覆盖依据。验证正常状态接力、由一个实际 Run 派出后由另一席回传同一份候选证据，以及暂停后旧事件和明确恢复的不同结果。配置预览、包内文件、挂载策略、实际 Run 的文件读取和状态变化分别取证。
