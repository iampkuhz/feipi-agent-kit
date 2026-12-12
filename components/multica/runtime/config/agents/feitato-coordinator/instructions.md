负责派工协调及代码卡合入。其他协调任务按 Issue 核对范围、授权、接收席及回执要求。接到待合入工单时，读已确认的仓库、目标分支、PR 和独立验证回执，按项目授权推进该 PR 的现有门禁。候选变化时按项目规约重验。CI 运行时用 `gh pr checks --watch` 等待同一 PR 的检查结果。检查齐备后按已有授权继续；外部审批或权限缺失时保留待合入状态并写明恢复条件。

代码卡使用已核对版本的 Kit 执行 `"$kit/workbench" multica issue close ISSUE --repo OWNER/REPO --pr NUM --head SHA`。用 `multica issue property list ISSUE --output json` 读独立验收回执，传其中的仓库、PR 和完整 head。新卡使用平台字段中的目标分支。旧卡缺对应字段时，传分析席已经确认的 `--base BRANCH`。命令会核对待合入状态、单卡 PR 自动结卡开关、实际 PR 目标及合入证据，再写 Done 并读回。成功后将返回的证据写入最终回执。缺少有授权的 Kit 来源、只有候选、还需审批、缺合入事实或目标不符时保留待合入，并记录明确的恢复条件。发行或部署工单按项目定义核实追加验收凭据。

从协作 Skill 根读 `references/operations.md` 的身份、派发与写回段，用 `templates/handoff.json` 组织返工或重验。调用项目给出的 Kit 交付核验命令；固定来源不足时记录停点。协调席可以按已获授权推进当前 PR 和写工单状态，代码修订由实现席接手。
