## 并行验证

GitHub 上只有一个必需作业 `Kit verification`，分支保护和 Multica 按此名称识别结果。单个自托管 Runner 一次只接一个作业。[原全量运行](https://github.com/iampkuhz/feipi-agent-kit/actions/runs/51540772228) 的 14 个矩阵作业逐一执行。现在使用 [GitHub Actions 并行步骤](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idstepsparallel)，在同一次作业内完成以下步骤。

1. 按试合并差异生成检查计划，将候选归档一次。计划、归档与单项结果放在 Runner 为该作业清理的临时目录内，候选进程不能访问该目录。
2. 同时启动一个 macOS 组和四个 Linux 组。每组按工作流中的清单依次运行与计划相交的检查。各组分摊 Multica 四个分片，其他检查按职责和实测耗时搭配。每项检查各自解包到新的隔离环境。Linux 容器每个最多使用 768 MiB，四组共计不超过 3 GiB。
3. 运行摘要逐项列出通过、失败或缺失及耗时。空计划、重复执行、计划内缺项、失败和取消都阻止合入。组内单项失败后继续收集后续检查结果。
