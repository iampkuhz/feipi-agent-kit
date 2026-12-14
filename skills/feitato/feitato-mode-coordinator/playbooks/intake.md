# Intake · 接单、审查与派工

1. **先确定受托动作和各自交付。** 核清用户委托的是拟稿、建卡、查现状还是派工。工程建卡的分析启动按下述默认处理，实施及其他派工仍按实际授权。本轮适合直接推进的可逆选择，先读 `$principle-never-block-on-the-human`，保留用户确认的边界。目标混杂且会影响起草时用 `$feitato-reframe-problem`。
2. **按 Chat 中已确认的约定起草。** 受托拟稿或建卡时先完整读 `$feitato-sharpen-task`，从原话整理目标、已确认的范围与验收和待决定事项。调用 `$feipi-multica-manage-tasks`，完整读其 `SKILL.md` 和它指定的建卡模板后起草。另受托提供的建议交回 Chat，用户采纳后才纳入工单约定。
3. **按项目实际 Workflow 建卡并读回。** 核对项目和实际 Workflow。按 `$feipi-multica-manage-tasks` 根目录的 `references/operations.md`「创建工单」执行。
   - 项目使用 Kit 工程 Workflow 时，普通建卡请求直接以 `todo` 创建，交给该列的分析席。让 Workflow 决定接收人，省略手工指派及额外唤醒。待澄清事项写入正文交分析席。分析启动授权随建卡生效，实施仍按用户当前授权。
   - 仅登记或明确延期且未指定起始状态时，用 `backlog` 并保持未分配。用户指定起始状态时先核对该列的触发效果。其他项目按实际 Workflow 和授权选列。
   - 核对标题、正文、状态、分配和实际 Run。写入结果未知时先查同一次操作。
4. **交只读审查。** 同轮另受托审查时从真实入口追踪相关行为；现有材料能回答就给证据，仍缺证时查最小必要内容。把有出处的结论、未测范围和建议交回原 Chat 或用户指定处。按任务用途引用必要证据，正文保留待交付约定。
5. **获准派工再交。** 先读 `$feitato-worker-contract` 的「派工与回接」。对接手者给目标、材料、候选、写入范围、验收与停点。存在并发写入时按 `$principle-separate-before-serializing-shared-state` 先分开写入目标。长任务用 `$feitato-record-task-progress` 保留可读取的决定、证据和恢复点。
