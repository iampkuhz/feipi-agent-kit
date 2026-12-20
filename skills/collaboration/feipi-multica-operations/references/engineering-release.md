# 研发版本的归属与交付

从本操作包根运行命令。先按 `references/operations.md`「核对身份与归属」和 `references/decisions.md`「来源」确认本次任务。按本包入口「研发版本」启用，限项目实际绑定的 Kit 工程四席 Workflow（含受管独立设备）。代码提交、验收对象和工具版本仍按项目规约核验。核对未归档项目、工作区、流程末行的受管键、固定四席和双向路由。General、Default、普通审查及其他流程不读写版本字段，不因项目名带「研发」而启用。每次写前重核当前绑定和权限。

## 登记需求

1. **先定位交付。** 只讨论或查询时只读。复用原需求和原父关系，核对原始要求、项目发布计划、分支、当前版本范围及包含已结束项的完整清单。独立补丁、运维、跨版本工具或普通任务沿原入口。明确版本优先，未指定时从项目已确认的当前计划推定，允许唯一仍接收需求且范围匹配的在研版本。日期、最大版本号、相似标题、后台运行或仅有一张 Backlog 不能证明归属。多版冲突或版本未定先独立登记，保留待归类原因，版本确定时自动补挂，无需用户提供卡号或重复同意。
2. **核对唯一父卡和发布卡。** 运行下方 plan，已知版本加 `--version "$version"`。仅在成功且输出非空时读取 JSON，失败保留原错误并停下关联或发布。父卡只维护本版范围、资源、分支和交付结果，Backlog、未指派、无 Run、无主动唤醒，排除在自动取单和重审之外。另有一张直属发布卡，负责整版交付。元数据 `kit_release` 和 `kit_release_ship` 分别在两卡上保存相同的正式版本串，如 v2.1.0，使用不超过 80 字符的发行标识。标记仅定位，核实原文及原始发布决定。不得把已交付但仍在 Backlog 的旧父卡当成在研版本。
3. **新版本只建一次。** 仅获准登记且版本已确认时，需求席在同项目独占登记，按 `templates/task.md`、项目规范和 `references/mentions.md` 准备两份正文。查齐所有别名、既有卡和历史版本后才用 provision。先建静默父卡，再建静默发布子卡，均关闭 PR 自动结卡。已有同版则复用。旧版无标记时必须先从原计划与发布交接核实唯一一对及真实父子关系，确认未结束、无在途或竞争登记，才按下例分别补标并读回。不得批量追溯、改绑、重开或为缺标记另建。半途失败、超时或重名只查原请求，补已确认未执行的步骤。
4. **登记即关联。** 新需求按 `references/operations.md`「创建工单」在原命令加 `--parent "$parent" --pr-auto-complete off`，使用 plan 返回的完整 UUID。原卡无父且未在执行或由唯一分析席本人接手时用 attach。已有原生父关系不重复写。核对项目、父 ID、负责人及实际执行，沿原授权启动一次；只登记始终静默。回传需求卡和版本父卡，省去用户手工整理。

~~~sh
plan=$(python3 scripts/release.py plan --project "$project") && test -n "$plan" && printf '%s\n' "$plan"
python3 scripts/release.py provision --project "$project" --version "$version" --parent-body "$summary" --ship-body "$delivery"
multica issue metadata set "$parent" --key kit_release --value "$version" --type string
multica issue metadata set "$ship" --key kit_release_ship --value "$version" --type string
python3 scripts/release.py attach --project "$project" --version "$version" --parent "$parent" --issue "$issue"
~~~

## 组织交付

- **区分归属和依赖。** 默认本版承诺项均必需。分析席在启动发布前按 `references/engineering-waits.md`「单一恢复入口」把每个必需项登记为发布卡的原生前置并读回。已完成的前置也要核实交付证据。外部前置可独立存在。只有原计划明确不阻断的可选项、试跑或发布后补证，才在该子卡按上例写 `kit_release_optional` 为同一版本并读回，不放到发布前置或阶段屏障中。禁止父子互阻。冻结后改范围或新增必需项须重验。
- **只让发布卡接力。** 获准组织交付时按原生状态让发布卡进入分析一次，前置未齐时按工程等待规约释放写域、结束 Run。已登记的发布卡在获准启动后由分析席或最后一项的协调席核对唯一入口和全部前置，条件齐备时接续一次。不得依赖 Backlog 父卡被唤醒。未获准启动保持静默。禁止仅据依赖清空、取消、合入或子卡计数放行。
- **保留发布边界。** 代码验证、正式验收、公开发布授权、受保护审批和真实安装回验分别沿原项目执行。交付途中需要先合入时，先按原门禁核实合入结果，保留发布卡，不提前运行结卡命令。父卡和普通需求卡不得重复发版、重复派工或定时检查。

## 发布回填

仅在唯一发布子卡执行。验证席和协调席分别运行 `python3 scripts/release.py plan --project "$project" --version "$version"`，核实父卡、发布卡、必需项、可选项、全部外部前置及同一最终候选。范围摘要 scope 随必需项修订、依赖和发布卡说明变化。独立复验通过后验证席在发布卡静默根回执单列第一行。正式发布、既有审批与安装验收全部通过后协调席独立查验原始实物及回执，静默根回执单列第二行。两条各在自己的原生 Run 中按「回复与发布材料」发布并读回。候选用完整提交或制品 SHA-256，证据用可核实的 HTTPS 原件入口，review 指向验证席原帖 UUID。涉及合入时两条都须另带 head 字段，值为同一已验 PR 的完整源提交。字段示意如下。

~~~text
Kit release v1 {"result":"accepted","version":"版本","scope":"本版范围摘要","candidate":"候选摘要","evidence":"独立验收链接"}
Kit release v1 {"result":"released","version":"版本","scope":"同版范围摘要","candidate":"同一候选摘要","evidence":"发布及安装回验链接","review":"独立验收评论 UUID"}
~~~

- **由同一协调席完成。** 先在 Delivery 核实原始交付、授权、候选、所有必需证据和唯一在途执行。需要核实合入结卡时按 `references/engineering-delivery.md`「核实合入」运行，已集成下列检查和回填。无需 PR 的发布按下方顺序，先 preflight，成功后按原门禁将发布卡静默转 Done，随即在同一 Run 中 finish。不得为补回填重跑发布。
- **确认回填。** 脚本用原正文修订号一次静默追加版本、候选、发布子卡和两份证据并置父卡 Done，读回全文、状态及在途执行。已有相同结果只核对。原生写入不支持跨工单事务，须在独占交付时执行。写入中断先查两卡，已结发布卡缺回填时由原协调席沿原授权在发布卡恢复。涉及 PR 必须重走 delivery.py close，核实同一 head 和远端合入。仅无 PR 的交付可单独恢复 finish。证据失效、内容冲突或存在并发先保留现场，回报缺项和恢复入口，禁止盲重试。

~~~sh
python3 scripts/release.py preflight --project "$project" --version "$version" --issue "$ship"
python3 scripts/release.py finish --project "$project" --version "$version" --issue "$ship"
~~~
