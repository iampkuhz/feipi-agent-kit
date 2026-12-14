# Multica 隔离平台适配

补丁基于 Multica `v0.15.0` 的 `2e230d5e40549caa4ccafa71fb444274dfaccfbd`。适配的 CLI 和服务端配对使用，服务端还须显式设置 `MULTICA_KIT_BACKLOG_TAKE=1`。此入口供独立环境验证。Kit Cloud 的托管服务与现有 CLI 继续使用只读扫描。

- **复用原生换列、Workflow 与分析席入队。** 入口沿用工单行锁和原生任务入队准备，在同一事务查授权元数据、预期版本、Workflow、依赖和整卡在途 Run。Run 行的操作标记由同一事务持久化，响应丢失后按原标记查询。任务只有提交后才通知执行器。
- **隔离范围为无有序阶段、无启用用户 Wakeup 的卡。** 手工依赖使用依赖工单行锁。整卡检查包括 `deferred`、已有的 Wakeup Run 和其他 Agent 的 Run。
- **复跑使用实际 CLI profile 和独立数据库。** 下列测试在独立 PostgreSQL 内运行服务端 Handler 和原生任务队列。定时测试使用 loopback 隔离成员凭据，经具名 profile 启动真实 Workbench 进程。测试读回已排队的原生分析席 Run。

```bash
# KIT_CHECKOUT 指向本 PR 的 Kit checkout。
git clone --branch v0.15.0 --depth 1 https://github.com/multica-ai/multica.git ./isolated-multica
cd isolated-multica
git apply --unidiff-zero "$KIT_CHECKOUT/components/multica/backlog/platform/multica-v0.15.0.patch"
cd server
# DATABASE_URL 指向新建的独立 PostgreSQL 测试库。
go run ./cmd/migrate up
go build -o ../multica-isolated ./cmd/multica
go build -o ../multica-server-isolated ./cmd/server
KIT_TEST_MULTICA="$PWD/../multica-isolated" KIT_TEST_WORKBENCH="$KIT_CHECKOUT/workbench" \
  go test ./internal/handler -run '^TestBacklogTake' -count=1 -v
```

在按项目配置的隔离试点中复制 `project.example.json`，登记隔离卡 UUID 和具名 `cli_profile`，将 `enabled` 与 `dispatch_enabled` 都设为 `true`。调度与停用沿用 [Backlog 说明](../README.md)。实际 Kit 启用取决于同等服务端能力在 Kit 环境可用、隔离验收通过及项目负责人确认。
