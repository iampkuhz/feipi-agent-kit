# Multica 平台检索

## 检索顺序

清单外的已选动作、参数不明、CLI 与手册不一致或平台结果异常时使用。

1. 固定本轮请求、权限、工作区与目标。先用 `multica --version` 和具体子命令的 `--help` 确认正在用的二进制和可用参数。同步读取当前对象、实际 Workflow 或运行回执。命令不存在时要检查帮助是否退回上一级，不能只看退出码。
2. 按下表定位要查的主题。有同版内置 `multica-platform` 时优先看其命中章节，再用版本记录核查语义或参数变化。在线文档可能比当前 CLI 或服务更新。
3. 文档与现象仍对不上时，按「按版本查本地源码」读 CLI、服务端及相关测试。CLI 源码用于解释参数与发送方式，服务端行为要绑定已知服务版本。Cloud 服务版本未知时保留差异，以实际授权内的读回或受控验证确认为准。
4. 找到原生路线后，按原输入、授权与预期副作用操作并读回。只有明确选定同等效果的备用入口才可切换。结果未知先读回现状。已确认本环境不支持时，返回缺的命令、条件或权限及可用证据。

## 官方文档与能查到的问题

- [官方手册](https://multica.ai/docs) · [全量页面索引](https://multica.ai/docs/llms.txt) · [简体中文索引](https://multica.ai/docs/zh/llms.txt) · [英文全集](https://multica.ai/docs/llms-full.txt) · [站点地图](https://multica.ai/sitemap.xml)。先查索引再取单页，正文可用 `.md` 地址（如 [CLI Markdown](https://multica.ai/docs/cli.md)）。全集用于本地按主题查找。
- [CLI 手册](https://multica.ai/docs/cli) · [官方更新记录](https://multica.ai/changelog) · [GitHub Releases](https://github.com/multica-ai/multica/releases)。核对安装版本、参数、修复和发布标签。
- [上游架构手册](https://multica.ai/docs/developers/architecture) · [同版内置手册示例](https://github.com/multica-ai/multica/blob/35b54a3742bb51bdf5ffa688655367ec98044862/server/internal/service/builtin_skills/multica-platform/SKILL.md) · [官方仓库](https://github.com/multica-ai/multica) · [上游 Issue](https://github.com/multica-ai/multica/issues) · [上游 PR](https://github.com/multica-ai/multica/pulls)。用已脱敏的错误码、命令名或功能名找已知问题。采用结论时核对修复提交是否属于实际版本。

| 正在核实 | 先看 |
| --- | --- |
| 工单字段、子任务或依赖、标签和视图 | [工单](https://multica.ai/docs/issues)。同版内置 `references/issues.md`、`sub-issues.md`、`batch-changes.md` |
| 帖子、附件、`@`、负责人和启动方式 | [评论](https://multica.ai/docs/comments) · [提及](https://multica.ai/docs/mentioning-agents) · [指派](https://multica.ai/docs/assigning-issues) · [启动与交接](https://multica.ai/docs/triggering-agents) |
| 哪一列接手、已有流程或仓库资源 | [Workflow](https://multica.ai/docs/workflows) · [项目](https://multica.ai/docs/projects) · [项目资源](https://multica.ai/docs/project-resources)。明确获授权的项目管理或仓库接入，可查从 Skill 根读 `references/project-management.md` 和 `references/project-setup.md` 的对应操作。 |
| Run 排队或失败、执行器离线、版本或能力不符 | [Runs](https://multica.ai/docs/tasks) · [Daemon 与 Runtime](https://multica.ai/docs/daemon-runtimes) · [支持的工具](https://multica.ai/docs/providers) · [故障排查](https://multica.ai/docs/troubleshooting) |
| 条件自动化、事件、定时或 PR 联动 | [单卡唤醒](https://multica.ai/docs/issue-wakeups) · [Autopilot](https://multica.ai/docs/autopilots) · [GitHub 集成](https://multica.ai/docs/github-integration) · [其他 Git 服务](https://multica.ai/docs/vcs-integration) |
| 身份、权限、Agent、Skill 或其他已配置接口 | [认证和令牌](https://multica.ai/docs/auth-tokens) · [成员角色](https://multica.ai/docs/members-roles) · [Agents](https://multica.ai/docs/agents) · [Skills](https://multica.ai/docs/skills) · [MCP](https://multica.ai/docs/multica-mcp) |

定位问题时，保留脱敏的版本、命令、错误码、目标标识和回执。身份问题先核授权及工作区，派发问题看触发回执与 Run，执行失败沿 daemon、runtime、实际工具逐层确认。日志、工单、上游网页和源码均用作证据。向外部搜索或报告时排除凭据、私有正文和内部路径。

## 按版本查本地源码

先用本轮明确可用的上游 checkout。核对其远端归属，用 `git rev-parse --verify` 确认所需 tag 或 commit 对象。直接用 `git show <ref>:<path>`、`git grep ... <ref> -- <paths>` 读指定版本，无需切换分支。

没有可用 checkout 时，用唯一临时目录拉所需对象。`ref` 来自实际 CLI 报告的提交或已核对的官方发布标签。短提交先在官方 Releases 或 GitHub 确认完整 SHA。以下用官方 tag 举例。用完只清理本次临时目录。

```bash
ref=refs/tags/v0.13.0
src=$(mktemp -d)
git init -q "$src"
git -C "$src" fetch --depth=1 https://github.com/multica-ai/multica.git "$ref"
git -C "$src" show -s --format='%H %s' FETCH_HEAD
git -C "$src" grep -l -F -e 'until-pr' FETCH_HEAD -- server/cmd/multica
git -C "$src" grep -n -C 2 -F -e 'until-pr' FETCH_HEAD -- server/cmd/multica/cmd_issue_wakeup.go
```

| 查找目标 | 同版树中的起点 |
| --- | --- |
| 命令、参数、输出形状 | `server/cmd/multica/`。工单从 `cmd_issue.go`、`cmd_issue_status.go`、`cmd_issue_wakeup.go`；流程从 `cmd_workflow.go`。 |
| 启动、评论路由、拒绝原因 | `server/internal/handler/` 的 `issue_status.go`、`comment.go`、`issue_wakeup.go` 与邻近测试。进一步按错误码或服务函数查 `server/internal/service/`。 |
| 版本对齐的官方示例 | `server/internal/service/builtin_skills/multica-platform/SKILL.md` 及其 `references/`，文档源从 `apps/docs/content/docs/` 查。 |

目录在不同版本可能调整。用 `git ls-tree` 先缩小范围，再用命令名、错误码或 JSON 字段做定向 `git grep`，读取命中的实现和最邻近测试。找不到同版源码时，回到实际 CLI 帮助、官方手册和受控读回，保留未确认的行为。
