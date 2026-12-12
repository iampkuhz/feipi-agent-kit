# Multica 工程配置维护

## 审查声明

- `runtime/config/agents/<角色键>/agent.json` 管逐 Agent 字段，旁边的 `instructions.md` 管职责，共享段在 `runtime/config/collaboration.md`。
- `feitato-implementer` 是唯一工程实现角色。现有平台实例显示名为 Feitato Implementer，按 workspace、runtime 和精确名称复用已有 UUID。确需接管不同名称的实例时，用 `--bind feitato-implementer=<UUID>` 指定。
- `runtime/config/workflows/engineering.json` 使用角色键，安装时转换成目标 runtime 上的 Agent ID。给每个项目选用工作区内唯一的专用名称，用 `--project <UUID>` 绑定。更新已有 Workflow 前，由发布者确认它的实际绑定范围，并指定它唯一绑定的项目。原生 CLI 只返回调用者可见的项目，脚本据此拒绝更新可见的其他项目绑定。
- `runtime/commands/` 每个入口文件对应同名一级命令；`runtime/lib/` 放配置、原生调用、Agent 应用和项目启动实现。仓库级 `scripts/workbench/main.py` 将 Multica 参数转交组件。

## Agent 字段默认值

四份角色声明按身份与执行、调用权限、Skill、MCP 和环境排列，列出安装器支持的全部字段。可选字段的 `null` 表示新建时采用平台或 runtime 默认，更新时保留现有值。改成具体值后由 Kit 应用。空列表和空对象是显式值，例如 `mcp_servers: []` 会清除工作区 MCP 绑定，`environment: {}` 会清除 Agent 自定义环境变量。

| 字段 | 默认工程角色声明 |
| --- | --- |
| `name`、`provider`、`max_concurrent_tasks` | 逐角色名称，Codex，最大并发 3 |
| `description`、`model`、`thinking_level`、`service_tier`、`runtime_config`、`custom_args`、`conversation_starters` | `null`，沿用平台或 runtime |
| `permission_mode`、`public_to_workspace`、`public_to_members` | `null`，沿用平台调用范围。设置 `public_to` 时应同时声明成员或工作区范围。 |
| `workspace_skills`、`skill_routes`、`forbidden_skills` | 逐角色声明 |
| `inherit_runtime_skills`、`disabled_runtime_skills` | `false` 和 `[]`，从实际执行机生成禁用项，当前无手工追加路径。 |
| `mcp_servers`、`environment` | `null`，沿用 Agent 或平台现有设置。 |

## 角色的 Skill 入口

| 角色 | 启动和主要场景 | 专项入口及返回路径 |
| --- | --- | --- |
| Analyst | 用 `feipi-multica-manage-tasks` 核对工单与完整线程。读包内 `templates/task.md` 明确问题、范围、验收和目标分支。 | 用户明确要求深化任务时加载 `feitato-sharpen-task`，把改写后的范围与验收写回工单，再按 `references/operations.md` 交实现席。信息不足时留在需求阶段。 |
| Implementer | 从工单 Skill 取已审需求。按项目规约实现、自测、推候选并创建或更新授权的 PR。 | 明确要求 TDD 或缺陷可低成本复现时调用 `feitato-verify-bug-fix-with-tdd`。按包内步骤复现、修复并复验。回工单用 `templates/handoff.json` 与 `templates/delivery.md` 发候选和证据。 |
| Verifier | 从工单 Skill 核对验收目标、PR 和精确候选。在独立检出运行项目验收命令，使用 `templates/delivery.md` 写证据，缺陷交回实现。 | 验收含性能主张时调用 `feitato-verify-benchmarks`，复跑测量并把可复核结果写回工单。验证席禁用含写测试、修复实现或派人改代码的 Skill。 |
| Coordinator | 用工单 Skill 核对接收席、运行、审批、合入及结卡授权。用 `templates/handoff.json` 请求返工或重验。 | CI 和合入走项目授权的工程命令。协调席用 `workbench multica issue close` 核验并写入已完成，出现失败则留在当前阶段并记录原因。 |

四席以 `feipi-multica-manage-tasks` 的 `SKILL.md` 为共用入口，身份、操作、交接和未知结果恢复读包内 `references/operations.md`。核项目时按需读 `references/project-management.md`。只有需从目录反查项目时读 `references/project-setup.md` 并运行 `scripts/project.py`。三项专项 Skill 各自是独立入口，无后续 Skill 调用。包内模板、脚本、原生 CLI 和项目验收命令由对应角色直接使用。

四席均禁止 `feitato-mode`、`feitato-run-complex-workflow` 和安装或创建 Skill 的入口。角色禁止名单也拦住间接调用和委派。比如 `feitato-review-code-comments` 可以继续调用 `feitato-design-code-structure`，后者可以再调用 `feitato-compare-candidates`；整个链条均不进入默认验证席。新增允许项前沿它的实际引用核对完整链条，后续需要调用的 Skill 同样须进入声明。

## 应用和核对

```bash
./workbench multica agent apply --workspace "$workspace" --runtime "$runtime" --server-url "$server" --preview
./workbench multica agent apply --workspace "$workspace" --runtime "$runtime" --server-url "$server"
./workbench multica workflow apply --workspace "$workspace" --runtime "$runtime" \
  --name "$workflow" --project "$project_id" --preview
./workbench multica workflow apply --workspace "$workspace" --runtime "$runtime" \
  --name "$workflow" --project "$project_id"
```

先用 `./workbench multica skill apply --workspace "$workspace" --profile "$profile"` 将清单中的 Skill 发布至目标工作区。来源为 Kit 的任务协作包及 `skills/feitato/` 下表中三项独立 Skill。每个包保留本身的内容与附件。运行时可以加 `--cli` 和 `--profile`。Agent 预览和应用默认要求用 `--server-url` 指定 HTTPS 服务，并用同一服务的已登录 `--profile` 或在环境中提供该服务的 `MULTICA_ADMIN_TOKEN`。Agent 用 `--role feitato-implementer` 等参数只应用所选角色。逐角色可声明模型、推理、服务档位、并发、描述、启动参数、会话开场、调用权限，以及如下资源字段。

| 字段 | 语义 |
| --- | --- |
| `workspace_skills` | 原生命令应用精确允许名单，移除配置以外的工作区绑定。 |
| `skill_routes` / `forbidden_skills` | 分别声明允许 Skill 的使用场景和明确禁止的名字。安装器发布为角色指令，后续调用同样遵循名单。 |
| `inherit_runtime_skills: false` | 查询所选本地 Codex/Claude runtime 的 Skill 清单，按实际路径禁用可继承项，保留既有禁用项。Codex 的同名相对路径会从个人通用目录和 Codex 目录同时禁用。清单失败或包含无法禁用的项时，停止发布。新增执行机 Skill 后重新应用。 |
| `mcp_servers` | 工作区 MCP 的精确启用名单，空列表清空。执行机本地 MCP 由 runtime 另行管理。 |
| `environment` | Agent 变量名到本机环境变量名的映射，声明后以此集合写入。值通过 stdin 发给原生 CLI。 |
| `disabled_runtime_skills` | 当前本地 Codex/Claude runtime 的禁用清单。每项提供 `root` 和相对 `key`，Claude 插件项另提供 `plugin`。此字段需要明确的 HTTPS `--server-url` 与该服务的管理员认证，通过该服务的 Agent Skill 管理接口应用。 |

Multica 的本机禁用接口覆盖执行机报告的路径。Codex 还会独立发现仓库、系统等目录里的 Skill，这些入口按角色指令约束。若必须从进程层面禁止读取，部署需使用专用执行环境、受控的项目 Skill 目录和文件权限。

省略可选资源字段时由平台现状决定。安装以原生响应判定成功，失败时按命令名和退出码定位。选择的凭据和目标工作区需属于同一服务。

## 原生工程工单

用原生属性保存交付仓库和目标分支。建卡参数省略分支时，读取 GitHub 仓库默认分支。创建请求会同时填入属性并关闭单卡的 PR 自动结卡。默认先登记在 Backlog，输入与验收明确且需要自动开工时传 `--start`。

```bash
./workbench multica issue configure --workspace "$workspace" --profile "$profile"
./workbench multica issue create --workspace "$workspace" --profile "$profile" \
  --project "$project_id" --repo "$repo" --title "$title" --description-file "$issue_body" --start
```

发布角色前，先运行 `./workbench multica skill apply --workspace "$workspace" --profile "$profile"`。命令打包声明中的 UTF-8 内容，读回验证每个发布包，重复应用跳过相同内容。角色发布可以通过 `--profile` 使用同一 HTTPS 服务上已登录的管理员身份，或使用 `MULTICA_ADMIN_TOKEN`。Kit 专用角色可以通过 `--name-prefix Kit` 与消费项目的现有共享角色隔离，应用 Workflow 时沿用该前缀。

## 工单验收

验证席复验通过后运行 `workbench multica issue review "$issue" --repo "$repo" --pr "$pr" --head "$reviewed_head"`。命令核对真实 PR 的目标和 head，将独立回执写入原生工单字段，读回后推进待合入。回执能用于本地执行机负责 Git 访问的项目，GitHub App 同步 PR 时还可在工单侧栏看到它。

协调席在合入后运行工程结卡命令。它核对真实项目 Workflow、待合入状态、单卡的 PR 自动结卡开关、独立验收回执、目标分支和实际合入可达性，再写入 Done 并读回。绑定原生工单的执行席使用本轮注入身份，GitHub 读回需要可用的 GitHub CLI 身份。

```bash
"$kit/workbench" multica issue close "$issue" --repo "$repo" --pr "$pr" --head "$reviewed_head"
```

未保存结构化目标的旧卡传分析席确认的 `--base`。只核对 GitHub 的事实时运行 `workbench multica verify merge`。Multica 自身仍允许有权限的成员手工迁移状态。

运行本机回归用 `python3 -m unittest discover -s components/multica/tests -p 'test_*.py'`。真实验收使用独立仓库和试验项目，分别验证默认主干、指定开发分支及仅推候选停留在未完成状态。
