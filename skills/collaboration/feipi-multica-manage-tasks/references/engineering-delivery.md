# Multica 工程交付

供工程 Workflow 中已获授权的 Agent 使用。先按 `operations.md` 核对本轮工单、身份和权限，沿项目规约完成独立验收或合入门禁。用本次加载的 Skill 根定位 `scripts/delivery.py`。

## 锁定交付目标

分析席核对实际项目仓库的无凭据 Git origin。正文指定目标分支时使用指定值，否则采用项目约定的主干，项目未约定时核对 GitHub 默认分支。核实目标确实存在。正文与字段冲突时先澄清。使用原生 CLI 一次写入并读回两个字段和结卡开关。

```bash
multica issue update "$issue" --property "工程交付仓库=$repo" --property "工程交付分支=$base" --pr-auto-complete off --no-start
```

普通工单通过原生 `multica issue create` 提交。需先登记时使用 `--status backlog`，立即交分析席时使用 `--status todo`。

## 记录验收

独立复验通过后把实际验过的 PR 编号和完整 head 交给脚本。脚本核对当前验证席、项目 Workflow、目标分支和 GitHub 的实际 head，读回结构化回执后换列。

```bash
python3 "$SKILL_DIR/scripts/delivery.py" review --issue "$issue" --pr "$pr" --head "$reviewed_head"
```

## 核实合入

协调席按项目规约推进 PR 后调用同一包内脚本。脚本读取工单里的独立回执，核对实际合入和目标分支上的可达性，满足条件才写 Done。候选变更时按 Workflow 退回重验。

```bash
python3 "$SKILL_DIR/scripts/delivery.py" close --issue "$issue"
```

## 等待后续合入

目标 PR 仍开放且本轮无法继续时，保留待合入。先用 `multica issue pull-requests` 核对本卡只关联这一条工程交付 PR，再按 `references/operations.md`「单卡唤醒与续接」核对已有规则、等待窗口和回复线程。没有匹配规则时，在 `./resume.md` 写明收到事件后依「核实合入」再次运行脚本，再用 `multica issue wakeup create "$issue" --until-pr merged --instruction-file ./resume.md` 登记。没有可确认的关联或唤醒失败时，在回执说明缺项及恢复条件。
