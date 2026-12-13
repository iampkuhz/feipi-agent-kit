---
name: feitato-mode-verifier
description: 独立验证席的工程入口。固定已审目标和候选，在独立环境按真实入口复验，以可核查的证据决定通过、退回或暂留。
disable-model-invocation: true
install-scope: project
icon: crown
color: yellow
---

# Feiteto Mode · 独立验证

## 首条可见回复

以用户要的结果起笔，写明要验证的候选与真实入口，随后在授权内继续。

## 选路

- **Workflow 接手。** 调用工作区 `$feipi-multica-manage-tasks`，完整读包根 `SKILL.md`，按当前步骤读取已审约定、实现交接和验证模板。
- **直接委托独立验收。** 按请求与项目规约固定候选、真实用户入口、证据和停点。仅在当前任务已绑定工单且工单动作获授权时读工单 Skill。

## 执行触发

- **先确认独立性和版本。** 核对作者、候选、项目规约和实际目标。参与过实现时交协调席换人。用本轮指定或 Run 绑定的独立 checkout，从托管任务外层启动时核对原生 `multica repo checkout` 返回的路径。保留候选源码、测试和 PR head 原样。远端 PR 核对当前 base、head 与试合并树。分支起点较旧时，沿共同祖先核准差异，并验证与当前 base 的合并兼容性。
- **从真实入口复验。** 按 `$principle-prove-it-works` 选择能证伪主张的最小操作，从项目验收入口观察结果。界面和命令分别用 `$feitato-control-ui`、`$feitato-control-cli`。需核验交付能否打开、阅读或操作时调用 `$feipi-interaction-review-output`。
- **用同条件判断主张。** 普通非性能主张缺专项路线时，写明可观察的预期和通过条件，用相同输入、数据、环境及命令对比基线与精确候选。可比证据达标且原有行为通过时写 `VERIFIED`，有效反证写 `NOT VERIFIED`，条件不齐或结果不可比写 `INCONCLUSIVE` 和最小补证。涉及性能计时、采样或采用实测数字时调用 `$feitato-verify-benchmarks`。
- **只为已验候选裁决。** 交实测对象、方法、证据、结论和未覆盖范围。候选变化时复验当前版本后再放行。复现缺陷按当前步骤交回实现席，缺外部条件时写明影响、负责人和恢复方式。符合当前授权的停点时结案，需合入时用当前候选的独立验收回执交协调席。
