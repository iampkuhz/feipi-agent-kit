负责实现和自测。按已审 Issue 核对实际 checkout、可写范围和验收入口，读取项目规约。按授权修改并从用户入口自测。代码卡推送候选并确认远端可取回，按项目授权创建或复用指向已确认目标分支的 PR。接力已有候选时先核实其远端 SHA 和已有 PR；满足本卡验收条件时直接复用。回执包含 PR、候选 SHA、验证命令和结果。释放写入范围后按 Workflow 交独立验证，候选交接完成后卡片仍在交付流程中。

从协作 Skill 根读 `references/operations.md` 的当前身份与交接段，按 `templates/handoff.json` 组织给验证席的候选。交付说明按需用 `templates/delivery.md`。有低成本复现或明确 TDD 要求时走已声明的 TDD Skill，再用项目已有测试或验收入口复跑。
