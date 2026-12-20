# Skill installation manifests

每个 `*.json` 声明一个 skill 的 Git 来源和安装配置，`bash components/openclaw/scripts/bootstrap.sh` 将对应子目录同步到 `~/.openclaw/skills/<name>`。同一个仓库的清单统一引用该仓库的长期主干 `main` 或 `master`。

来源仓库可使用任意开发分支。获准写回源码时，先获取远端主干，将本次改动合入并验证，再推送主干并回读确认本地与远端一致。使用本地仓库作为安装来源时，先同步其本地主干。

最小格式：

```json
{
  "version": 1,
  "name": "example-skill",
  "homepage": "https://github.com/owner/repo/tree/main/path/to/example-skill",
  "source": {
    "type": "git-subdirectory",
    "repository": "https://github.com/owner/repo.git",
    "ref": "main",
    "path": "path/to/example-skill"
  }
}
```

Kit 共享 Skill 的图标按工作台规则校验后，以 PNG 实文件写入安装包并计入运行源码树哈希。安装包递归排除 `maintenance/`、`tests/`、`evals/`、`node_modules/` 与临时缓存；开发验证留在 Git 来源中，运行入口只安装指令、脚本和所需资源。声明的 npm 依赖在目标按锁安装。

可选配置：

- `enabled: false`：暂不参与默认安装；必须同时写明 `disabledReason`。
- `setup.requireReleaseCheck: true`：安装前执行 Kit 的 Skill 治理校验，检查来源仓库根目录的版本记录，回执保存版本、日期和记录。接入后须使用已提交 Git ref，不能与 `useLocalWorkingTree` 同时启用。
- `setup.npmInstall: true`：安装或更新后在 managed skill 目录执行 `npm ci --omit=dev --ignore-scripts`。
- `runtime.requiredEnv`：记录运行时需要的环境变量；bootstrap 只报告缺失，不读取或打印变量值。

一次同步全部 manifest：

```bash
bash components/openclaw/scripts/bootstrap.sh
```

只同步一个：

```bash
bash components/openclaw/scripts/bootstrap.sh --manifest skill-list/feipi-video-read-url.json
```

按本地仓库检查和安装其已声明的 Skill。从 Agent Kit 根目录运行：

```bash
bash components/openclaw/scripts/bootstrap.sh --local-repo "$HOME/Documents/life/child-growth-diary" --dry-run
bash components/openclaw/scripts/bootstrap.sh --local-repo "$HOME/Documents/life/child-growth-diary" --yes
```

`--local-repo` 检测 Git 工作树根目录，根据声明的本地路径或仓库已配置的同一远端 URL 选择 manifest。预检会读取清单指定的主干和 Skill 路径，并显示目标状态。安装走同一个 bootstrap 流程和 OpenClaw 原生安装命令。

删除 manifest 不会自动删除已安装 skill；卸载属于独立的显式操作，避免清单误删导致 live 状态被破坏。

已在仓库提交 `94fcd48` 删除的专利创新交底 skill 不再列入新机安装清单；旧清单残留会使
冷安装因不存在的子目录整体失败。此处移除失效声明，不卸载旧机器可能保留的副本。

`feipi-growth-record-diary`、`feipi-baby-care-query`、`child-care-summary` 和 `child-ledger-backfill` 从 `~/Documents/life/child-growth-diary` 的 `main` 提取已提交的源码，安装时可以保持当前检出的开发分支。四项均启用受管发布检查。先验证家庭私仓及其独立备份，程序与资料共同留版，只安装声明的 Skill 运行文件。后两项保留原 Workshop 调用名且不参与自动匹配，日报委托给 `feipi-baby-care-query`，补录要求明确的本次授权。首次迁移已存在的 Workshop 副本时，在受管安装成功后用 `openclaw skills workshop archive` 归档旧副本。

本地 Git 来源可显式设置 `setup.useLocalWorkingTree: true`，要求当前分支与 ref 一致，并记录运行源码树 SHA-256；安装不触发 Git 提交。未启用该选项的来源仍按 Git ref 克隆。

`feipi-video-read-url` 与 `feipi-xiaohongshu-read-note` 使用本机 `~/Documents/tools/llm/feipi-agent-kit` 的 `main` 工作树，安装器记录已提交基线及运行源码树哈希；迁移时先恢复该源码仓库。修改仅在来源维护，再按 manifest 安装，不直接修改受管 skill。

## 私有业务 Skill 的受管发布

新增私有业务 Skill 时开启发布检查。已登记的旧业务 Skill 在下次修改行为或分发时接入。Agent 负责通过正式入口复现、补必要的回归、运行技术和业务检查并更新版本记录。源码合入来源库的长期主干后，bootstrap 从该 Git ref 读取候选，运行治理校验并记录提交和版本。已有安装的运行内容发生变化时，须有新的版本记录，同日同版本的后续改动更新当日记录。位于源码库 `.agents/skills/` 的旧业务 Skill 若要替换已有运行内容，bootstrap 会要求先接入发布检查。已接入的 Skill 保留此检查。预检失败会保留原安装。`--dry-run` 执行同一检查。

`feipi-housing-capture-inbox` 使用私有 NAS 仓库的 `main`，本机装修库仍提供笔记目录。从本地仓库定向安装时，`--local-repo` 按其 `nas-backup` 远端匹配。新版在 OpenClaw 加载后核对来源记录，渠道实收按已有授权验证。

## 源码与安装归属

- 可跨项目复用的 Skill 在 Kit 的根目录 `skills/` 维护，并登记到 `skills/registry.yaml`。小红书页面识别、播放器与浏览器取证脚本归小红书读取 Skill。装修收件通过已安装依赖调用该脚本，其记录格式、摘要策略与私有 NAS 同步由装修库负责。
- 私有业务 Skill 由相应资料库维护，Kit 在此声明安装来源。OpenClaw 专用插件的启用、路由及受管模板由 `components/openclaw` 维护。
- 审计运行目录时同时查看 `openclaw skills list --json`。从 OpenClaw 插件包导出的官方 Skill 由插件版本管理。需要长期使用的 Workshop Skill 应先在对应领域仓库复核职责、权限和已有入口，再发布受管版本。
