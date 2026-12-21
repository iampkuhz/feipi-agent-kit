# Multica 工程交付

供工程 Workflow 中已获授权的 Agent 使用。先按 `operations.md` 核对本轮工单、身份和权限，沿项目规约完成独立验收或合入门禁。用本次加载的 Skill 根定位 `scripts/delivery.py`。

## 锁定交付目标

此步骤由工程 Workflow 选定，包含写入仓库、目标分支和关闭单卡 PR 自动结卡。分析席核对实际项目仓库的无凭据 Git origin。正文指定目标分支时使用指定值，否则采用项目约定的主干，项目未约定时核对 GitHub 默认分支。核实目标确实存在。正文与字段冲突时先澄清。先关闭自动结卡，再写两个字段。每步成功后才继续，最终读回属性和结卡开关。部分写入时保留本次输入，按实际读回补完缺项。

```bash
multica issue update "$issue" --pr-auto-complete off --no-start --output json &&
multica issue property set "$issue" --name "工程交付仓库" --value "$repo" --output json &&
multica issue property set "$issue" --name "工程交付分支" --value "$base" --output json
```

成功后用 `multica issue property list "$issue" --output json` 核对两个字段，并用 `multica issue pull-requests "$issue" --output json` 核对 `auto_complete.issue_disabled`。

工程项目选定先登记或启动分析后，分别用项目的 `backlog` 或 `todo`。实际建卡和读回按 Skill 根的 `references/operations.md`「创建工单」。

## 核对本轮验收

验证席按交接模板单列实测对象。协调席从交付入口独立取得相同口径的标识，按原帖 ID 只读核对来源。主干用 `仓库@完整提交`，PR 用 `仓库#编号@base提交+head提交+试合并树`，制品用实际摘要，资料用入口及修订。

```bash
python3 "$SKILL_DIR/scripts/delivery.py" evidence --issue "$issue" --comment "$comment" --candidate "$candidate"
```

需要附件时在上述命令加 `--output-dir "$new_dir"`，传本次任务中尚未创建的目录，按返回路径读原件。本地指纹只标识下载内容。逐项读原件核独立资格、必验行为、失败和遗漏，按当前停点核门禁。历史格式、续接或修订导致无法自动关联时按原定位回查。缺证先补取，仍有缺口按 Workflow 交回验证。来源匹配不代表验收通过或获准写入。

## 记录验收

独立验证 Agent 按项目规约作出验收结论。只有项目已明确授权「记录验收并推进Delivery」时，才把工单、实测 PR 编号和完整 head 交给脚本。脚本核对目标信息，写入并读回结构化回执，然后换列。仅发布这次验证意见时按 `references/operations.md`「回复与发布材料」。

```bash
python3 "$SKILL_DIR/scripts/delivery.py" review --issue "$issue" --pr "$pr" --head "$reviewed_head"
```

## 核实合入

已标记的版本发布卡必须先按本包根 `references/engineering-release.md`「发布回填」核实同版独立验收与实际发布结果。脚本在结卡前预检，结卡后静默回填父卡。普通交付不联动父卡。

协调席按项目规约推进 PR，并明确选择「核实合入并结卡」后调用同一包内脚本。脚本读取工单里的独立回执，核对实际合入和目标分支上的可达性，满足条件才写 Done。候选变更时按 Workflow 退回重验。

```bash
python3 "$SKILL_DIR/scripts/delivery.py" close --issue "$issue"
```

## 等待后续合入

协调席按本包根 `references/engineering-waits.md`「核对等待条件」确认唯一直接关联。等合入用 `--expect-pr merged`，等检查用 `--expect-pr checks`。把工单、实际条件、接手 Agent、等待窗口和真实回复目标交给 `references/operations.md`「单卡唤醒与续接」。续接指令写明收到事件后按「核实合入」再核对并执行获授权的结卡。活动规则无法精确匹配该 PR 时，回报缺项和恢复条件。
