# 从本地仓库发现项目（可选）

平台已提供明确项目、Issue 或任务上下文时，直接使用原生 CLI 或查询辅助入口的 `--project-id`，无需 machine.json 和固定格式的仓库入口。以下机器映射只用于“当前仓库对应哪个项目”的自动发现；不能成为全部查询、写入或派发的前提。

## 配置只保留一个来源

机器连接、项目 UUID 和路径继续由 `~/.config/feipi-multica/machine.json` 维护；自定义位置沿用 `MULTICA_MACHINE_CONFIG`。不在仓库复制 token、完整机器配置或第二份服务地址。

`scripts/project.py context --directory 当前目录` 读取以下现有字段：

```json
{
  "schema": 1,
  "profile": "cloud",
  "workspace_id": "工作区UUID",
  "server_url": "https://api.multica.ai",
  "app_url": "https://multica.ai",
  "projects": {
    "project-key": {
      "id": "项目UUID",
      "root": "/实际开发仓库",
      "release": "/可选的独立发布仓库"
    }
  }
}
```

这只是字段示例，不能覆盖现有 machine.json，daemon、runtime、Agent 和其他项目字段须保留。尚无绑定时，使用官方 `multica project list/get` 与 `project resource list` 核对项目；用户只要求本次平台操作时使用明确的 ID 即可。只有要求永久自动发现时才按运维流程备份并补充 projects。没有唯一匹配时集中询问项目归属，不按同名或相同 Git origin 自动接管。新建项目须有相应意图，不能因查询失败就创建。

每次 context 校验当前 CLI 工作区与项目 UUID，返回项目 URL、实际目录用途和 enabled。项目 URL 来自现有 app_url、服务端 workspace slug 和项目 UUID，不猜 URL 中的工作区名称。终端使用所选 CLI profile 中的服务，机器映射不重定向连接。后台认证交给本轮官方 CLI。本机映射与任务工作区或服务冲突时停止，不回退个人 profile。

## 从目录查项目

从已加载的 Skill 根运行 `python3 "$SKILL_DIR/scripts/project.py" context --directory "$actual_directory"`，读回项目与工作区标识及目录角色。没有唯一匹配时返回缺项；平台已经给出明确项目时直接用平台标识。

## 定位与主动纳管分开

有机器映射就能定位项目、处理用户明确提出的 Multica 操作。只有仓库入口声明启用，才在实质执行工作中主动关联和回写；enabled=false 不应被解释为已启用自动流程。

在允许修改规则的目标仓库运行：

```bash
python3 "$SKILL_DIR/scripts/project.py" enable --directory /目标仓库
python3 "$SKILL_DIR/scripts/project.py" enable --directory /目标仓库 --apply
```

第一条预览变更，第二条备份后在 `AGENTS.md` 追加入口或替换原样保留的旧版生成块。自定义入口在其规则维护源单独核对调用 ID。两条命令都不创建项目、修改 Issue 或启动后台任务。已授权的接入可核对预览后直接完成，不额外索取同一授权。重复执行不重复追加；已有规则保留。项目要求规则另有维护源时，在该源接入，不能跳过项目治理要求。

入口包含可解析的 `Multica 项目键：` 行和加载本 Skill 的说明；具体工作流程只维护在 Skill 中。入口更新后在新聊天或原生新会话中检查实际加载情况，文件存在不等于宿主已经加载。

仓库有入口长度或规则真源约束时，不必追加通用长块。可保留下面的短入口，把客户端启用范围写入现有规则维护源；例如只启用 Codex 的主动协作，并明确讨论/查询不写入、项目正式验收继续有效。context 的 enabled 表示存在项目声明，实际动作还须遵守规则中的客户端范围，不能据此启用其他客户端。

```markdown
Multica 项目键：`project-key`
Codex 按仓库协作规则加载 `$feipi-multica-operations`。
```

开发目录、release 目录分别启用，主仓库启用不自动授权发布仓库。原生 Git worktree 通过 git-common-dir 找回项目，同时保留实际工作目录；项目键不会把 worktree 冒充原地目录。嵌套 Git 仓库必须独立确认归属。已选定的平台项目不因缺少这些本机入口而被拒绝。

## 常见失败

- 没有唯一目录绑定：检查 projects 和实际目录，歧义时指定 `--project 项目键`；该参数仍须通过目录核对。
- CLI 默认工作区漂移：报告预期与实际身份不一致，按运维入口修复；查询脚本不静默切换工作区。
- 项目键冲突：先核对仓库入口，禁止用另一个项目的 UUID 继续写入。
- 服务不可达或认证失败：报告连接层问题，保留本地工作；不能把失败当成“项目不存在”。
