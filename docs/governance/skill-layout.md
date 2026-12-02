# Kit Skill 布局与分发

源码按 `skills/registry.yaml` 登记，仓库级布局验收用 `python3 scripts/harness/validate_skill_layout.py`。包内运行和源码开发资料边界以 Governance 的 `references/development-layout.md` 为准。

- 目标 Skill 的初始化和校验可以从已安装的治理包独立执行。以 `workbench` 安装时使用仓库发布源和实际宿主的元数据。
- Skill 不依赖开发机器上的绝对路径。安装、校验要兼容 macOS Bash 3.2/BSD 及 Linux Bash/GNU，脚本和测试均纳入检查。临时资源用系统 API 创建独占目录，只清理本轮资源。
- Kit 的环境变量模板维护在仓库根 `.env.example`。优先采用可用的默认值、参数和实际环境探测。
