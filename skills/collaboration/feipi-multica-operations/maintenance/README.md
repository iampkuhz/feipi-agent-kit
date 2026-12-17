# 维护入口

- 原始决定与当前结果沿 `references/decisions.md` 使用 `scripts/decision.py`。General 和工单交接消费同一套授权与摘要判定，旧工作流不自动切换。按 [Agents SDK 交接](https://openai.github.io/openai-agents-python/handoffs/) 分开模型交接和运行方回查，依 [逐项审批](https://openai.github.io/openai-agents-python/human_in_the_loop/) 绑定动作与当版证据。仅借用校验时点和作用域，SDK 不负责 Multica 身份或语义。合成回放运行 `python3 -m unittest discover -s tests -p test_handoff.py`。

- `SKILL.md` 按项目和工单操作选路，`references/operations.md` 维护七类动作的输入、原生命令及读回规则。`references/platform-reference.md` 按需指向官方文档、同版源码、版本记录及故障排查。
- `references/mentions.md` 集中维护原生引用、提及和副作用。建卡、编辑、评论、进展和交接共用 `scripts/mentions.py`，CLI 身份沿用 `scripts/project.py`。
- `scripts/project.py` 负责项目定位、只读查询及仓库协作入口。显式项目依赖 CLI 登录态，目录自动发现使用私有 Cloud 绑定。
- 工程等待按 `references/engineering-waits.md` 执行。单卡接手诊断用 `scripts/project.py handoff`，依赖防环、阶段解阻及失败唤醒沿用原生平台。
- 工程 Workflow 按 `references/engineering-delivery.md` 显式选用 `scripts/delivery.py` 的工程复合动作。项目管理与仓库接入沿各自参考，常用工单入口只引入已选操作。
- `tests/run.sh` 运行项目和组件确定性回归。Cloud 端到端验收使用已授权的测试项目，验证实际评论、Run 和附件。
