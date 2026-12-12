# 在 Multica 项目启用固定版 Feitato Mode

供单独批准启用 Mode 的项目维护者使用。默认工程 Workflow 的四席使用各自的 Skill 清单。

## 项目绑定

维护者在 Multica 项目说明中登记唯一一行版本绑定。Kit 来源为其官方 Git 远端 `https://github.com/iampkuhz/feipi-agent-kit.git`。

```text
feitato-mode-bootstrap: {"kit_commit":"<kit-commit>","mode_tree":"<mode-tree>"}
```

两个值均为完整 Git 对象 ID。`kit_commit` 指向含准备命令的 Kit 提交，`mode_tree` 用 `git rev-parse "<kit-commit>:skills/feitato/feitato-mode"` 取得。项目的运行环境须能访问从官方远端取得且检出到该提交的 Kit。维护者在项目说明提供该检出的路径 `$kit`，并安排在首次读取 Mode 之前执行。

执行机尚无固定版 Kit 时，维护者选一个新目录作为 `$kit`，按绑定里的完整提交准备一次。

1. 用 `git init "$kit"` 初始化，在该检出用 `git remote add origin https://github.com/iampkuhz/feipi-agent-kit.git` 登记固定来源。
2. 在该检出执行 `git fetch --depth=1 origin "$kit_commit"`，再用 `git checkout --detach "$kit_commit"` 固定版本。准备命令会复核 origin、实际 HEAD 和 Mode tree。

Managed Git 项目用本轮注入的资源和原生 `multica repo checkout` 定位工单检出。`--launch` 指向注入 `.multica/project/resources.json` 的启动目录，`--checkout` 指向该启动目录下返回的实际 Git 根，其 origin 须匹配项目登记的 GitHub 资源。

隔离的 `local_directory/in_place` 项目从实际 Git 根执行，并用该绝对路径作为两项参数。项目须登记唯一的 `in_place` 资源，并在绑定行增加 `"in_place":{"resource_id":"<资源 UUID>","origin":"<无凭据 origin 原值>","head":"<完整 Git HEAD>"}`。项目 HEAD 更新后，维护者先更新绑定再启动后续工单。

## 启动与验收

在本轮启动目录调用 `"$kit/workbench" multica feitato prepare --launch "$launch" --checkout "$checkout"`。命令负责核对版本、Multica 资源与 Git 归属，并装配 Mode。成功后读取回执里的 `skill` 文件及同版适用 Playbook。失败时回报实际阻断。

新检出预期返回 `installed`，同一检出重复执行预期返回 `unchanged`。记录真实 Run、项目 Git HEAD、两个版本标识及所加载的 Playbook，并核对项目 Git 跟踪文件与 Codex 配置。
