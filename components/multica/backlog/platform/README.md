# Backlog 平台准入约定

Workbench 需要可核验的共享容量和原子派发。当前 Kit Cloud 使用只读扫描。以下约定由合成 CLI 夹具复验，生产启用须由项目负责人在获准 Kit 隔离卡上验证官方等效入口与具名 profile。

## 容量与派发

- **只读准入。** 候选侧探测 `issue backlog-take <issue> --admission`。需要 `kit-backlog-admission-v1` 返回 `ready`，并带 `issue_id`、`workspace_id`、`project_id`、`revision`、`analyst_id`、`runtime_id`。`agent_capacity` 和 `runtime_capacity` 都提供有效 `limit`、`occupied`，占用包括排队、等待、在途和已准入尚未入队的工作。`runtime_online`、`active_work`、`effective_wakeup` 和 `write_domain_busy` 须是已核实的布尔值。整卡工作涵盖其他评论线程，写域覆盖实际会碰撞的执行范围。
- **提交时原子裁决。** 候选侧使用 `--submit --require-admission --runtime-id <runtime>`。同一操作键先查回已有原 Run。对新派发，平台须在同一共享准入边界重验目标绑定、工单版本、授权、依赖、Workflow、在途工作、有效唤醒、写域和两级容量，再占用名额、换列并写入 Run。依赖裁决基于当时的实际关系和各前置卡闭合状态。即使目标 `revision` 未变，依赖已重开也须拒绝为 `dependencies_pending`，计数与明细矛盾时拒绝为 `dependency_snapshot_inconsistent`。多个项目和独立 SQLite 状态库共享同一 Agent 或 Runtime 时，平台须将它们纳入同一个容量核算。
- **回执关联与恢复。** 所有结果必须带本次 `issue_id` 和 `marker`。仅 `dispatched` 可以带 Run ID，且须有有效 Run ID。成功以外的结果须来自 `kit-backlog-admission-v1`。匹配的 `not_admitted` 或 `rejected` 必须给出可识别的原因。只有明确返回 `retryable_not_applied / transaction_rolled_back` 才允许到期后用新键重试。只有原键查回 `unknown / receipt_missing` 且当前资格、时间线与 Run 核对通过，才可最多补送一次，复用原意图和 `--runtime-id`。回执缺字段、含冲突信息或来源不符时保留原键待核。既有 `kit-backlog-take-v1` 仅可凭匹配的 `dispatched` 回执查回历史 Run。探测缺少共享准入保证时只登记候选。

上述命令形状是候选的验收约定。实际官方 CLI 入口和等效字段由 K4 试点核验。适配历史保存在 `multica-v0.15.0.patch`，基线为 `2e230d5e40549caa4ccafa71fb444274dfaccfbd`。

## 合成复跑

从 Kit 根目录运行，下列检查使用真实 `workbench` 进程、独立工单状态库和共享的合成平台队列。

```bash
python3 -m unittest discover -s components/multica/tests -p test_backlog.py -v
```

并发用例让两个进程先读到同一份余量，再分别提交。分别以 Agent、Runtime 和写域作为瓶颈，检查合计一个 Todo Run、另一卡保留 Backlog 和明确的拒绝原因，释放后下一轮可继续。其余用例覆盖同一版本内依赖重开、提交时撤权、同卡其他线程、有效唤醒、提交前中断、两轮间 Runtime 换绑、回执关联、写后失回执和单轮批额度。
