# Pstack 临时迁移 Skill 维护

本包是注册表发布源。`SKILL.md` 定义总控和单文件会话的入口，`references/` 维护执行规程。现行审阅台账、收尾待办与上游记录由实际项目提供，位置见 `references/intake.md`。

包内 `references/glossary.csv` 存放译写术语。`scripts/` 提供术语加载、扫描、交接检查及历史队列核查，`tests/` 提供源码回归。

看板的当前判断、数据来源和网页入口见 Kit 根的 `docs/maintenance/pstack/progress-view.md`。总控按 `references/intake.md`「刷新可视化进度」执行。

改动后从治理 Skill 根执行 `bash scripts/validate.sh "$target_skill" --require-maintenance`，并运行本包 `tests/run.sh`。从 Kit 根运行 `./workbench install skills --agent codex --skill feipi-pstack-migrate-agent-skills-tmp` 单项安装到项目，再按 `references/verification.md`「复验项目入口」核对实际加载版本。

项目收口并转交未结事项后退出本 Skill。历史批准和在途证据由项目版本记录接续。

迁移规则的冻结清单由 `../scripts/check_review_handoff.py` 管理。新增项目模板或脚本时核对实际消费关系；共享计量与路径检查从本轮 Kit 的 Governance 源码定位。
