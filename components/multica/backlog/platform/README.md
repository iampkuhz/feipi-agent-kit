# Backlog 平台准入约定

Workbench 需要可核验的共享容量和原子派发。当前 Kit Cloud 使用只读扫描。以下约定由合成 CLI 夹具复验，生产启用须由项目负责人在获准 Kit 隔离卡上验证官方等效入口与具名 profile。

## 容量与派发

- **只读准入。** 候选侧探测 `issue backlog-take <issue> --admission`。需要 `kit-backlog-admission-v1` 返回 `ready`，并带 `issue_id`、`workspace_id`、`project_id`、`revision`、`analyst_id`、`runtime_id`。`agent_capacity` 和 `runtime_capacity` 都提供有效 `limit`、`occupied`，占用包括排队、等待、在途和已准入尚未入队的工作。`runtime_online`、`active_work`、`effective_wakeup` 和 `write_domain_busy` 须是已核实的布尔值。整卡工作涵盖其他评论线程，写域覆盖实际会碰撞的执行范围。
- **提交时原子裁决。** 候选侧使用 `--submit --require-admission --runtime-id <runtime>`。同一操作键先查回已有原 Run。对新派发，平台须在同一共享准入边界重验目标绑定、工单版本、授权、依赖、Workflow、在途工作、有效唤醒、写域和两级容量，再占用名额、换列并写入 Run。多个项目和独立 SQLite 状态库共享同一 Agent 或 Runtime 时，平台须将它们纳入同一个容量核算。提交前读回与平台事务各自有明确用途。
- **明确拒绝可在下轮复核。** `not_admitted` 带原工单和操作键及可识别原因，表示该提交没有派发。容量在读取之后耗尽也能留下拒绝记录。网络结果不明时保留原操作，沿原标记查回。补送前须核对当前绑定与首次持久化的 Runtime 一致，合规时最多用原 `--runtime-id` 补送一次。既有 `kit-backlog-take-v1` 回执可读回历史 Run。探测缺少共享准入保证时只登记候选。

上述命令形状是候选的验收约定。实际官方 CLI 入口和等效字段由 K4 试点核验。适配历史保存在 `multica-v0.15.0.patch`，基线为 `2e230d5e40549caa4ccafa71fb444274dfaccfbd`。

## 合成复跑

从 Kit 根目录运行，下列检查使用真实 `workbench` 进程、独立工单状态库和共享的合成平台队列。

```bash
python3 -m unittest discover -s components/multica/tests -p test_backlog.py -v
```

并发用例让两个进程先读到同一份余量，再分别提交。分别以 Agent、Runtime 和写域作为瓶颈，检查合计一个 Todo Run、另一卡保留 Backlog 和明确的拒绝原因，释放后下一轮可继续。其余用例覆盖提交时撤权、同卡其他线程、有效唤醒、缺容量证据、提交前中断、两轮间 Runtime 换绑、写后失回执和单轮批额度。
