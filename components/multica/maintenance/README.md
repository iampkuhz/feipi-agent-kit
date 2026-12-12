# Multica 工程配置维护

## 审查声明

- `runtime/config/agents/<角色键>/agent.json` 管逐 Agent 字段，旁边的 `instructions.md` 管职责，共享段在 `runtime/config/collaboration.md`。
- `feitato-implementer` 是唯一工程实现角色。现有平台实例显示名为 Feitato Implementer，按 workspace、runtime 和精确名称复用已有 UUID。确需接管不同名称的实例时，用 `--bind feitato-implementer=<UUID>` 指定。
- `runtime/config/workflows/engineering.json` 使用角色键，安装时转换成目标 runtime 上的 Agent ID。给每个项目选用工作区内唯一的专用名称，用 `--project <UUID>` 绑定。更新已有 Workflow 前，由发布者确认它的实际绑定范围，并指定它唯一绑定的项目。原生 CLI 只返回调用者可见的项目，脚本据此拒绝更新可见的其他项目绑定。
- `runtime/commands/` 每个入口文件对应同名一级命令；`runtime/lib/` 放配置、原生调用、Agent 应用和项目启动实现。仓库级 `scripts/workbench/main.py` 将 Multica 参数转交组件。

## Agent 字段和并发

[agent.example.jsonc](agent.example.jsonc) 以验证席为例，覆盖安装器支持的全部字段。示例用 `//` 写注释。实际声明由 Python 标准 JSON 解析器读取，使用 `.json`，填写前删除注释。运行时、工作区等部署目标由安装参数指定，角色职责由同目录的 `instructions.md` 提供。

`max_concurrent_tasks: 3` 是 Kit 四席当前的显式值。原生 Multica 接受 1–50，新建 Agent 默认 6。有效吞吐还受 daemon 的共享配额、模型账号用量和工作目录模式约束。在 `in_place` 共用目录中提高 Agent 上限不会解除目录锁。调参先核对哪个席位存在排队，再用隔离检出试跑并比较排队时间、失败率和实际并行数。 [Multica 并发说明](https://multica.ai/docs/daemon-runtimes#concurrency-limits)

## 角色的 Skill 入口

| 角色 | 启动和主要场景 | 专项入口及返回路径 |
| --- | --- | --- |
| Analyst | 用 `feipi-multica-manage-tasks` 核对工单与完整线程。读包内 `templates/task.md` 明确问题、范围、验收和目标分支。 | 用户明确要求深化任务时加载 `feitato-sharpen-task`，把改写后的范围与验收写回工单，再按 `references/operations.md` 交实现席。信息不足时留在需求阶段。 |
| Implementer | 从工单 Skill 取已审需求。按项目规约实现、自测、推候选并创建或更新授权的 PR。 | 明确要求 TDD 或缺陷可低成本复现时调用 `feitato-verify-bug-fix-with-tdd`。按包内步骤复现、修复并复验。回工单用 `templates/handoff.json` 与 `templates/delivery.md` 发候选和证据。 |
| Verifier | 从工单 Skill 核对验收目标、PR 和精确候选。在独立检出运行项目验收命令，使用 `templates/delivery.md` 写证据，缺陷交回实现。 | 验收含性能主张时调用 `feitato-verify-benchmarks`，复跑测量并把可复核结果写回工单。验证席禁用含写测试、修复实现或派人改代码的 Skill。 |
| Coordinator | 用工单 Skill 核对接收席、运行、审批、合入及结卡授权。用 `templates/handoff.json` 请求返工或重验。 | 按项目授权推进门禁。当前 Workflow 步骤指定交付核验入口、换列条件和失败停点。 |

四席以 `feipi-multica-manage-tasks` 的 `SKILL.md` 为共用入口，身份、操作、交接和未知结果恢复读包内 `references/operations.md`。核项目时按需读 `references/project-management.md`。只有需从目录反查项目时读 `references/project-setup.md` 并运行 `scripts/project.py`。三项专项 Skill 各自是独立入口，无后续 Skill 调用。包内模板、脚本、原生 CLI 和项目验收命令由对应角色直接使用。

四席均禁止 `feitato-mode`、`feitato-run-complex-workflow` 和安装或创建 Skill 的入口。角色禁止名单也拦住间接调用和委派。比如 `feitato-review-code-comments` 可以继续调用 `feitato-design-code-structure`，后者可以再调用 `feitato-compare-candidates`；整个链条均不进入默认验证席。新增允许项前沿它的实际引用核对完整链条，后续需要调用的 Skill 同样须进入声明。

## 应用和核对

已有四席的项目先应用 Workflow，确认步骤指令已生效，再更新其 Agent。单独更新某个角色前也核对所有消费该角色的项目已应用配套步骤。新项目先装 Agent，再绑定 Workflow，绑定就绪后开始派工。以下分别是新装时的 Agent 和 Workflow 命令。

```bash
./workbench multica agent apply --workspace "$workspace" --runtime "$runtime" --server-url "$server" --preview
./workbench multica agent apply --workspace "$workspace" --runtime "$runtime" --server-url "$server"
./workbench multica workflow apply --workspace "$workspace" --runtime "$runtime" \
  --name "$workflow" --project "$project_id" --preview
./workbench multica workflow apply --workspace "$workspace" --runtime "$runtime" \
  --name "$workflow" --project "$project_id"
```

先用 `./workbench multica skill apply --workspace "$workspace" --profile "$profile"` 将清单中的 Skill 发布至目标工作区。来源为 Kit 的任务协作包及 `skills/feitato/` 下的三项独立专项 Skill。每个包保留本身的内容与附件。运行时可以加 `--cli` 和 `--profile`。Agent 预览和应用默认要求用 `--server-url` 指定 HTTPS 服务，并用同一服务的已登录 `--profile` 或在环境中提供该服务的 `MULTICA_ADMIN_TOKEN`。Agent 用 `--role feitato-implementer` 等参数只应用所选角色。

Multica 的本机禁用接口覆盖执行机报告的路径。Codex 还会独立发现仓库、系统等目录里的 Skill，这些入口按角色指令约束。若必须从进程层面禁止读取，部署需使用专用执行环境、受控的项目 Skill 目录和文件权限。

省略可选资源字段时由平台现状决定。安装以原生响应判定成功，失败时按命令名和退出码定位。选择的凭据和目标工作区需属于同一服务。

## 工程 Workflow

`runtime/config/workflows/engineering.json` 定义代码交付的项目流程。日常工单读写、分派、评论和换列使用 Multica 原生 CLI 或协作 Skill。Kit 的工单命令承接本工程模板的结构化建卡和交付门禁。角色指令只描述长期职责，工程步骤提供该阶段的实际执行入口。

| 去向 | 谁在什么条件下推进 |
| --- | --- |
| 待排期 `backlog` | Kit 的工程建卡默认进入待排期。已在待处理的卡由分析席在负责人明确延期时按 `back_status_key` 退回。待排期无 handler。 |
| 待处理 `todo` | 人工启动，或建卡用 `--start`。实现中遇到范围或验收口径待决时，实现席退回。进入时接给分析席。 |
| 进行中 `in_progress` | 分析席完成需求审查后交实现席。验证发现实现缺陷时回到这一列。 |
| 审核中 `in_review` | 实现席交可取回候选及自测证据。协调席发现已验候选变更时退回重验。 |
| 待合入 | 验证席通过工程门禁写入及读回独立验收回执，交协调席。`engineering_merge_ready` 在安装时解析为目标工作区的实际状态键。 |
| 阻塞 `blocked` | 活动步骤遇到无法继续的外部条件时记录原因并换列。等待合入审批或合入事实的卡由协调席保留在待合入。阻塞解除后由有权成员选恢复列。 |
| 已完成 `done` | 协调席核实已验候选实际合入工单目标分支后由工程结卡命令写入。`done` 本身是终点，无 handler。 |
| 已取消 `cancelled` | 有权成员或经授权调用方决定取消时写入。本工程模板没有自动取消步骤。 |

`next_status_key` 和 `back_status_key` 告诉 Agent 正常和退回方向。设置了 Workflow 的项目会校验**目标状态是否在该 Workflow 内**，并拒绝从已过时的步骤换列；这两个字段并不锁定所有合法的来源和去向。比如 Agent 在 `todo` 直接写入 `in_review`，平台仍可能按目标列派给验证席，跳过实现席。项目需要允许跳过某步时，应明确授权、前置证据和接收条件。把 Run 标为结束也不会使卡片自动进入下一步。

Multica 自带 Default 工作流，原生创建可以从空白或 Delivery、Content、Community 模板起步。工作区可自定义列及其接收方，包括无接力、Agent、Squad、指定成员或项目负责人。项目选定一个 Workflow。已有卡、人工换列或能写状态的自动化都可以进入相应步骤。当前 Kit 安装器发布的是指定 runtime 的 Agent 接力，仓库只随附 `engineering` 的声明。无需代码交付的事项按项目自己定义的 Workflow 或收尾门禁处理。 [Multica Workflow 文档](https://multica.ai/docs/workflows)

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
