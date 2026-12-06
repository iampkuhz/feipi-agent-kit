# 维护入口

上游为 cursor/plugins 的 pstack，固定提交 `41e400932eca14f289e7db717a70455256b6d388`，原 Skill 位于 `pstack/skills/statechart`，许可见[仓库根目录的第三方声明](../../../../THIRD-PARTY-NOTICES)。

macOS 和 Linux 共用 `scripts/statechart`。退出时由主命令或清理进程终止 POSIX 进程组并清理临时目录。上游测试移动至 `tests/upstream`，安装时排除该目录。信号测试在发信号前核实 `ps` 返回的进程编号。

默认执行 `bash tests/run.sh`。它只需 Node 22.18 至 22.x 或 23.6 及以上和本机 shell 工具（含 `ps` 与 `mkfifo`，精简 Debian 容器可用 procps 提供 `ps`），在唯一临时目录重建上游相对布局，使用五套固定本地夹具。默认不调用真实 TLC、不运行 npm、不访问网络。原生 TLC 专项用例明确跳过；原生运行和 Pele 另留复验证据。

需要跑完整上游套件时，在独立临时目录按 wrapper 的复制方式重建 `scripts`、`references`、`scripts/test`。在临时 `scripts` 内按 `package.json` 固定版本准备 `fast-check@4.5.3`，将已校验的 TLC 1.7.4 JAR 和 Java 11 以上分别设为 `TLA2TOOLS` 和 `JAVA`，再运行 `npm test`。渲染套件会用 npm 准备 `pele@1.9.0`、`mermaid@11.16.0` 和 `jsdom@26.1.0`，需先取得安装与联网授权，并把 `XDG_CACHE_HOME` 和 `npm_config_cache` 指到临时目录。可禁用 npm 生命周期脚本。保留测试输出并区分夹具回放、真实 TLC 验证和独立图形渲染。
