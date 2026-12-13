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

从当前挂载的本 Skill 根完整读命中的 Playbook，再调查或实现。

| 当前交付与验收 | 先读 |
| --- | --- |
| 新增能力或改变用户行为 | [Feature](playbooks/feature.md) |
| 复现并修复普通缺陷 | [Bug fix](playbooks/bug-fix.md) |
| 整理结构并保持外部行为 | [Refactoring](playbooks/refactoring.md) |
| 以实测性能为验收条件的修复 | [Perf issue](playbooks/perf-issue.md) |
| 创建或修改 Skill 的指令、入口或分发 | [Authoring a skill](playbooks/authoring-a-skill.md) |

Workflow 接手时调用工作区 `$feipi-multica-manage-tasks` 并读其 `SKILL.md`，按当前步骤读取 Description、分析交接和实现模板。直接委托按请求及项目规约确定范围。范围、验收或授权须重定时，把事实和待决问题交还分析；继续可独立的获准工作。

从本轮指定或 Run 绑定的实际 checkout 读取适用项目规约。从托管任务外层启动时，用原生 `multica repo checkout` 返回的路径。先核候选起点、可写范围及验收入口，再实施。复用满足本轮验收的候选。

## 交付候选

按 `$principle-prove-it-works` 核对真实产物与自测证据。只有已获准交远端候选时，才另读 [Opening a PR](playbooks/opening-a-pr.md)。本地停点交实际 checkout、候选和结果。按当前步骤发布交接，让验证席可以取到同一候选并重跑。写入范围释放后再交独立验证。

Playbook 或本页点名的专项 Skill 与原则在命中时从当前实际可用的 Skill 中按 ID 定位，完整读 `SKILL.md` 后应用。必读入口不可用时停在依赖动作前，交代具体缺项和恢复条件。
