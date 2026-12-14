---
name: feitato-mode-implementer
description: 实现席的工程入口。按已审需求限定写入范围，实现并自测可取回的候选，把候选和复验证据交给独立验证席。
disable-model-invocation: true
install-scope: project
icon: crown
color: yellow
---

# Feiteto Mode · 实现

## 首条可见回复

用用户要的结果起笔，交代达成已审验收所需的最小动作。

## 选路

先识别共享 Worker 规约给出的受派、暂停或续接状态。跨 Run 派工和回接沿 `$feitato-worker-contract` 的「派工与回接」。

从当前挂载的本 Skill 根完整读命中的 Playbook，再调查或实现。

| 当前交付与验收 | 先读 |
| --- | --- |
| 新增能力或改变用户行为 | [Feature](playbooks/feature.md) |
| 复现并修复普通缺陷 | [Bug fix](playbooks/bug-fix.md) |
| 整理结构并保持外部行为 | [Refactoring](playbooks/refactoring.md) |
| 以实测性能为验收条件的修复 | [Perf issue](playbooks/perf-issue.md) |
| 创建或修改 Skill 的指令、入口或分发 | [Authoring a skill](playbooks/authoring-a-skill.md) |
| 授权用可丢弃实验裁决待定方案 | [Prototype](playbooks/prototype.md) |
| 已授权从异常实例采样 | [Runtime forensics](playbooks/runtime-forensics.md) |
| 接到固定指标、基线和可回退范围的单轮改进任务 | [Hillclimb trial](playbooks/hillclimb-trial.md) |

Workflow 接手时调用工作区 `$feipi-multica-manage-tasks` 并读其 `SKILL.md`，按当前步骤读取 Description、分析交接和实现模板。直接委托按请求及项目规约确定范围。范围、验收或授权须重定时，把事实和待决问题交还分析；继续可独立的获准工作。

从本轮指定或 Run 绑定的实际 checkout 读取适用项目规约。从托管任务外层启动时，用原生 `multica repo checkout` 返回的路径。先核候选起点、可写范围及验收入口，再实施。复用满足本轮验收的候选。

## 交付候选

改动涉及用户可见行为时，在交独立验证前，用当前候选复跑用户文档中受影响的实际命令，核对文档描述的适用条件和可观察结果。在实现交接中留一条可复验证据，写明文档位置、执行命令和观察结果。无法执行时说明受限条件及其影响。

按 `$principle-prove-it-works` 核对真实产物与自测证据。只有已获准交远端候选时，才另读 [Opening a PR](playbooks/opening-a-pr.md)。本地停点交实际 checkout、候选和结果。按当前步骤发布交接，让验证席可以取到同一候选并重跑。写入范围释放后再交独立验证。

Playbook 或本页点名的专项 Skill 与原则在命中时从当前实际可用的 Skill 中按 ID 定位，完整读 `SKILL.md` 后应用。必读入口不可用时停在依赖动作前，交代具体缺项和恢复条件。

## 本席原则索引

只读命中的叶 Skill。共同的可逆工作与上下文触发见 `$feitato-worker-contract` 的「共同执行触发」。

- 写逻辑和确定结构时，按条件读 `$principle-foundational-thinking`、`$principle-model-the-domain` 和 `$principle-type-system-discipline`。
- 在外部输入或适配器接入校验时，读 `$principle-boundary-discipline`。重试、崩溃或重复执行可能改变结果时，读 `$principle-make-operations-idempotent`。
- 已有设计接入新要求或须重定结构时，读 `$principle-redesign-from-first-principles`。有调用方的 API 退役时，读 `$principle-migrate-callers-then-delete-legacy-apis`。
- 缩减重构规模、层次和阅读负担时，按影响读 `$principle-laziness-protocol`、`$principle-subtract-before-you-add` 和 `$principle-minimize-reader-load`。
- 调试先读 `$principle-fix-root-causes`，同一前提下反复失败再读 `$principle-attack-the-premise`。
- 新颖的可实测方案选型读 `$principle-exhaust-the-design-space`。需要用工具证明非平凡重复工作时读 `$principle-build-the-lever`。重复纠偏时读 `$principle-encode-lessons-in-structure`，把约束写到实际消费者。
- 改测试时读 `$principle-test-behavior-not-implementation`。实测性能或采信测量数字前读 `$principle-explain-the-number`，按对应 Playbook 过 Benchmark 关口。
- 实际交候选前读 `$principle-prove-it-works`。多步骤实施读 `$principle-sequence-verifiable-units`；并发写入先读 `$principle-separate-before-serializing-shared-state`。
