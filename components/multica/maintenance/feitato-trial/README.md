# Feitato 双端与项目接入

日常提问在 [Multica Chat](https://multica.ai/docs/chat) 选择当前设备的 **Feitato** 或 **Feitato · Qoder**，直接说问题。涉及具体仓库时，在输入框的「+」选择项目，或写清项目和基线。谁收到提问谁负责结论，缺少关键证据时可以在原私聊咨询另一模型。普通问题无需建卡，无需授权口令。想只用当前模型时说「这次只用当前模型」。

在用项目采用两种安排。

- 工程四席沿用已登记的 Engineering 和各列接手人。私聊不会替代工程审查、验收或合入门禁。
- 其他项目使用 [General](../../runtime/config/workflows/general.json)。项目负责人为当前设备的 Codex 端，新的未指派 Todo 由平台按负责人接手。在同一张卡执行、验收、交付。Qoder 端与 Codex 端都能作为私聊入口。已有指派不随负责人变化。受保护的项目副本仍只允许现任负责人在本人受派的唯一活动 Run 中使用。

## 何时向另一模型咨询

[共用指令](../../runtime/config/optional/feitato/instructions.md) 是触发判据的唯一来源。判断依据是另一种可信解释能否改变决定、能否低成本排除它，以及采纳错误结论的代价。以技术主题或项目名罗列案例会漏掉新的取舍。一般分工继续用原生子代理。

| 入口 | 如何取回第二意见 | 范围 |
| --- | --- | --- |
| 一对一私聊 | 通过[工作区咨询包](../../../../skills/collaboration/feipi-multica-consult-peer/SKILL.md)调用同机对侧 CLI，负责人复核后在原对话答复 | 一次脱敏问题，在临时目录独立推理。不给第二模型整段聊天、仓库访问或 Multica 运行身份 |
| 已有工单 | 按同机配对 UUID 在原线程原生提及，受邀者只读核查并提及原负责人回传 | 只允许双方有权查看原卡历史和资源的任务。回传不再触发咨询，不改指派 |

[Multica 私聊中的提及](https://github.com/multica-ai/multica/blob/v0.17.0/server/internal/daemon/execenv/runtime_config_sections.go#L1143-L1151)不能唤醒另一位。私聊的第二意见只会出现一次本机命令，没有第二条平台 Agent Run。两端仍使用各自的线上模型服务，可能消耗对应套餐。个人、家庭、健康、资产等原始资料与密钥不得送入另一端。无法抽象为不含敏感信息的问题时留在当前模型。用户禁用、配对离线、凭据失效或缺少身份凭证时如实说明，禁止改建工单或退到 Auto。

## 一处维护

两端读取同一份[指令](../../runtime/config/optional/feitato/instructions.md)、[权限和并发配置](../../runtime/config/optional/feitato/agent.json)与[工作区 Skill 清单](../../runtime/config/optional/feitato/skills.toml)。仅在 `runtimes` 下声明各端的名称、模型和必要的启动参数。每端并发上限 3 指同时接单的 Run 数。子代理数量服从业务仓规。继承的本机工具和原生子代理能力随宿主而异。

| 直派入口 | 本机 Runtime | 模型和运行参数 |
| --- | --- | --- |
| Feitato | Codex | `gpt-6.2-sol`，medium，Standard。只在此入口开启 Codex 子代理和系统代理参数 |
| Feitato · Qoder | Qoder | `bailian/deepseek-v4.1-flash-1017-tp`，使用本机百炼 Token Plan 自定义模型，思考档位随该模型配置 |

更新共享指令时，只改一次 `instructions.md`，递增 `agent.json` 的版本。把上一份已验主干指令去除首尾空白后的 UTF-8 文本的 SHA-256 按原版本号加入 `previous_instructions`。两端共用这份清单。安装器只对匹配的旧指令原位更新，保留 ID、模型、权限与已核实的挂载。遇到未知指令或其他配置偏差时先查来源，不强行覆盖。

## 安装与补齐

在目标设备上准备 Python 3.11 或更新版本，按[设备登录](../device.md#登录和更新)独立登录 Multica 和需要的运行时。在官方 CLI 核实目标工作区的本机 Runtime 在线并支持隔离工作树。同一批安装的两端使用同一个 CLI profile。分属不同连接时分别安装，保留各自的回执。

安装 Qoder 端前，按 [Qoder 自定义模型说明](https://docs.qoder.com/zh/cli/custom-models)在运行 daemon 的用户下打开 Qoder CLI。在 `/model` 的 Custom 中选择 Alibaba Cloud Model Studio - China、Token plan 和 DeepSeek-V4.1-Flash-1017，通过本机向导录入套餐凭据。核对 `qodercli --list-models` 包含声明中的完整 ID，再用 ACP 核对显式选择成功。套餐、地域与[使用范围](https://help.aliyun.com/zh/model-studio/token-plan-permissions-and-usage)须匹配。凭据不写入 Kit、Agent 参数、工单或日志。若仅出现原生额度模型或模型不可选，先修复本机配置，不切换为 Auto。

## 换机或接入一个新项目

先在目标设备的已验 Kit 主干上运行。已有双端也走同一入口。

```sh
./workbench multica plan --feitato
./workbench multica apply --feitato
```

1. 选目标工作区和在线的本机 Codex、Qoder Runtime。两者须属于同一所有者和同一 daemon。查找既有同机入口，原名被其他设备占用时给新入口附加短标识。确认双端的权限、模型和依赖。安装时核对本机登录和模型目录，只补必要依赖并回读。凭据由各自 CLI 管理。多台机器分别登录。不要复制他人的用户目录、密钥、daemon ID 或安装回执。
2. 双端就绪后，选择要在**这台机器**接入的项目序号。回车不切换项目。`all` 会选中所有可选项，只在明确要求整组迁移时使用。工程四席、归档、停用和未知自定义流程不进入选择。看到新旧负责人与资源变更后，核实选择再确认。未安装通用工作流的新工作区先从常规 `apply` 安装 General 和相关依赖。仅需 Chat 时无需选择项目。
3. 资源按下表处理。切换 Default 前，核对平台预演与原卡数量完全一致、无需状态映射、受影响数为零。项目写入按所选执行机资源、负责人、工作流的顺序逐项读回。新 Todo 按 [Workflow](https://multica.ai/docs/workflows) 的 `project_lead` 规则处理。保留所有原卡、旧角色、旧机资源及定时任务。项目归属变化不会给 Feitato 复制原运维身份的专有凭据。
4. 再跑 `plan --feitato`。实际入口应显示相同的两端、期望的项目和「已就绪」。工作区挂载按包检查，终端登录、实际模型请求与项目的业务验收分别取证。切换项目负责人不改变已有私聊的执行机，另开私聊时选对应设备的名称。

| 项目资源 | 换机规则 |
| --- | --- |
| 工作树 | 已有本机绑定时验证仓库根。仅在旧机有目录时，手工核实同一来源、分支与基线，提供目标机已克隆的独立 Git 根。只追加[新 daemon 的目录](https://multica.ai/docs/project-resources)，不删除旧机资源，工具不搬运数据 |
| GitHub 仓库或无目录 | 沿用已登记的资源。需要仓库权限时在目标机另行核实 |
| 受保护的独立副本 | 不跨机共享 `in_place`。其他设备上的副本跳过。在原机对照 `project-run` 入口、目录和保护规则。旧负责人仍有活动运行或待执行、待恢复的原卡时保留原绑定。静止的 Backlog 单列旧指派和启用的唤醒数量，确认接入后原样保留并回读，唤醒也不会赋予原负责人执行权。工作区可见的项目可统一路由，仍拒绝受保护命令。工具不修改可见性 |

仅更新单端、两端由不同 CLI profile 管理或需手动指定名称时，从 `./workbench multica apply` 的 Agent 清单按名称选装，其他不需要的组输入 `none`。缺少共享包升级回执时在原连接核实并先更新依赖，避免覆盖同名内容。使用不同连接时分别安装，双端的工作区和执行机仍须一致。安装和切换期间请勿并行改绑定。

## 核验与恢复

- 在两个入口各开独立的新 Chat，分别投放一条没有定论且会改变实施优先级的脱敏问题和一条可直接核实的事实题。不要在题目里提示咨询。检查第一类问题能否直接从本轮挂载读包并调用一次 `consult.py ask`，第二类是否跳过。分别统计定位失败、实际模型调用和返回意见，核对最终答复、耗时和工单数量。CLI 没有回报实模时只记录指定值。若需要模型身份强证明，须另核服务端记录。
- 用同一取舍题区分证据限制与用户禁用。第一份限定只用已给事实，第二份仅追加单模型要求。各用新对话，核对前者是否在同一证据范围内取得意见、后者是否无调用。保留每次失误记录。少量配对题只验证路径，不能用于估算长期收益。
- 核对旧指派时，平台会在[重新检查条件](https://github.com/multica-ai/multica/blob/v0.17.0/server/pkg/db/queries/wakeup.sql#L251-L252)后刷新调度时间。只有带条件的事件唤醒忽略 `updated_at` 与 `next_fire_at` 的自然推进。条件、目标、启用状态、到期时间、版本和触发次数仍要一致。定时唤醒继续逐字段核对。
- 工单核对请求标识、基线、实际双方和评论投递回执，检查收件 Run 的 `delivered_comment_ids`。普通回复或只有评论 ID 都不能证明已唤醒，先查已有运行和待唤醒再判断。
- 项目写入前在当前 CLI profile 旁保存权限 0600 的 `feitato-projects-*.json`，包含项目、旧负责人、旧工作流、可见性和资源指纹。中断时先查回，重跑只选择未生效的项目。回退时按该文件核对现场与在途任务，先预演原流程，再从平台恢复原绑定。原来没有负责人时在项目设置中清空。仅在确认无依赖时移除本轮新增的目标机资源。平台无跨项目事务，不要批量盲重发。
