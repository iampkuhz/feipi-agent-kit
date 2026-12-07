---
name: feitato-run-complex-workflow
description: 为大型迁移、跨领域改动或无人值守任务设计可审计的工作流。没有合适的窄路线时使用，先交计划，再按授权逐项验证。
disable-model-invocation: true
install-scope: project
icon: git-branch
color: blue
---

# 设计并运行复杂工作流

原则路径从同一项目的 `.agents/skills/` 根解析。使用前完整读取命中的文件。

1. **立任务。** 创建待办，先核已加载的 Feiteto 原则。独立启用且未加载时，读 `$feitato-mode`「原则索引」；再把下列阶段列入待办。已有适用窄路线时交回该路线。
2. **定范围和停点。** 查实际工作区，按项目规则读适用专项，核定首轮操作、夹具和验证入口。按 `feitato-mode/references/principles/prove-it-works.md` 写可证伪的完成条件，估算工作单元、工时和阻断。默认从严；难回退或波及面广的改动提高门禁和证据要求，低风险可逆项可减。完成条件、量化范围和门禁强度齐备后才开跑。长跑前交框架与取舍，数小时的运行设一个检查点，按 `feitato-mode/references/principles/never-block-on-the-human.md` 推进已获准的可逆步骤。只授权计划时止于计划；无人值守前确认能续跑或唤醒同一任务、读回记录、响应停止并交证据，缺一则留有界进展与恢复点。
3. **先交工作流。** 按 `feitato-mode/references/principles/foundational-thinking.md` 切成可独立落地的单元，先试最高风险的未知项，先立验证装置并捕获改前基线，再做功能。难回退的设计交 `$feitato-design-code-structure`，由它处理竞案；机械工作或已定结构按 `feitato-mode/references/principles/laziness-protocol.md` 跳过重复竞案。按 `feitato-mode/references/principles/separate-before-serializing-shared-state.md` 只在独立边界并行，各用独立 worktree 或分支，沿 Feiteto「派工与回接」选择推理级别。把阶段、门禁和具体动作写入计划，再逐项回填执行待办。

4. **按实验推进。** 按 `feitato-mode/references/principles/sequence-verifiable-units.md` 先写假设，只做最小改动，每项在真实产物上与基线和完成条件对照；有进展才保留，失败则在授权内撤回本项。验产物而非自报，异常轻易通过先查测法。委派要有独立评审；绕门禁则重置该项并收紧契约，门禁本身错误另修。逐项判定已验证、未验证或无定论，后两者不能放行。按 `$feitato-record-task-progress` 随每项记录决策与证据，适合入库时在授权内将轨迹和 diff 一起交审。

   **主动查找缺陷。** 沿计划中的用户入口，用现有驱动和隔离数据组合边界输入或操作。逐项记录实际结果、独立预期和复现步骤，同根问题合成一个单元。确认缺陷且已授权修复时，按 `feitato-mode/SKILL.md`「选路」接续适用路线，普通缺陷走 Bug fix，已有实测的性能偏差走 Perf issue。将同操作面自验设为专项交回点，收到证据并过本工作流的门禁后推进该项已授权的 PR。缺证据或预期未定时记具体缺项，继续其余场景，最后交覆盖情况和可复查发现。

5. **验收交回。** 用真实产品核整体验收条件。按 `feitato-mode/references/principles/encode-lessons-in-structure.md` 把反复出现的纠正落为门禁或工具。交工作流、门禁强度及理由、决策轨迹路径、已验证项与余项。
