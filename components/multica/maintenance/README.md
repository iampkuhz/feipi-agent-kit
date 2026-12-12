# Multica 工程配置维护

## 审查声明

- `runtime/config/agents/<角色键>/agent.json` 管逐 Agent 字段，旁边的 `instructions.md` 管职责，共享段在 `runtime/config/collaboration.md`。
- `feitato-implementer` 是唯一工程实现角色。现有平台实例显示名为 Feitato Implementer，按 workspace、runtime 和精确名称复用已有 UUID。确需接管不同名称的实例时，用 `--bind feitato-implementer=<UUID>` 指定。
- `runtime/config/workflows/engineering.json` 使用角色键，安装时转换成目标 runtime 上的 Agent ID。给每个项目选用工作区内唯一的专用名称，用 `--project <UUID>` 绑定。更新已有 Workflow 前，由发布者确认它的实际绑定范围，并指定它唯一绑定的项目。原生 CLI 只返回调用者可见的项目，脚本据此拒绝更新可见的其他项目绑定。
- `runtime/commands/` 每个入口文件对应同名一级命令；`runtime/lib/` 放配置、原生调用、Agent 应用和项目启动实现。仓库级 `scripts/workbench/main.py` 将 Multica 参数转交组件。

## 应用和核对

```bash
./workbench multica agent apply --workspace "$workspace" --runtime "$runtime" --preview
./workbench multica agent apply --workspace "$workspace" --runtime "$runtime"
./workbench multica workflow apply --workspace "$workspace" --runtime "$runtime" \
  --name "$workflow" --project "$project_id" --preview
./workbench multica workflow apply --workspace "$workspace" --runtime "$runtime" \
  --name "$workflow" --project "$project_id"
```

运行时可以加 `--cli` 和 `--profile`。Agent 用 `--role feitato-implementer` 等参数只应用所选角色。逐角色可声明模型、推理、服务档位、并发、描述、启动参数、会话开场、调用权限，以及如下资源字段。

| 字段 | 语义 |
| --- | --- |
| `workspace_skills` | 工作区 Skill 精确名单，空列表清空。先完整导入需要的 Skill。 |
| `mcp_servers` | 工作区 MCP 的精确启用名单，空列表清空。执行机本地 MCP 由 runtime 另行管理。 |
| `environment` | Agent 变量名到本机环境变量名的映射，声明后以此集合写入。值通过 stdin 发给原生 CLI。 |
| `disabled_runtime_skills` | 当前本地 Codex/Claude runtime 的禁用清单。每项提供 `root` 和相对 `key`，Claude 插件项另提供 `plugin`。此字段需要明确的 HTTPS `--server-url` 与该服务的 `MULTICA_ADMIN_TOKEN`，通过该服务的 Agent Skill 管理接口应用。 |

省略可选资源字段时由平台现状决定。安装以原生响应判定成功，失败时按命令名和退出码定位。选择的凭据和目标工作区需属于同一服务。

## 工单验收

协调席在合入后运行以下只读检查。命令需要已登录 GitHub CLI，检查 PR 的仓库、目标分支、独立验收绑定的完整 head 及当前远端分支的合入提交可达性。核对成功后由协调席发回执并迁移状态。Multica 的 Workflow 负责状态和派发，其原生状态迁移没有执行本命令的服务端条件。

```bash
./workbench multica verify merge --repo "$repo" --pr "$pr" --base "$base" --head "$reviewed_head"
```

运行本机回归用 `python3 -m unittest discover -s components/multica/tests -p 'test_*.py'`。真实 Agent 工单用独立仓库、工作区资源和角色组，验证实际 Skill 加载、默认主干、指定开发分支及仅推候选停留在未完成状态。
