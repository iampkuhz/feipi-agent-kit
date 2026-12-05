# 维护入口

来源为 Cursor Team Kit 的 `cursor-team-kit/skills/control-cli/SKILL.md`，固定 Git 提交 `41e400932eca14f289e7db717a70455256b6d388`。MIT 许可和著作权见[仓库第三方声明](../../../../THIRD-PARTY-NOTICES)。

Feitato 在实际操作交互 CLI 或 TUI 时显式调用 `feitato-control-cli`。临时探针沿用项目已有驱动、`tmux` 或 PTY。本包只分发操作说明和入口元数据。

改动后复验真实交互终端、只有相似的非交互命令和无法访问目标的场景，至少核对首屏、输入后状态以及会话退出。涉及尺寸或信号时用实际终端复验。验退出时覆盖驱动返回成功、目标进程非零退出的对照。
