## 一个必需作业，五组并行，组内依次检查

分支保护和 Multica 都看 `Kit verification` 的结果。一个自托管 Runner 一次只接一个作业，[原来的 14 个矩阵作业](https://github.com/iampkuhz/feipi-agent-kit/actions/runs/51540772228)只能排队。现在用 [GitHub Actions 并行步骤](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idstepsparallel)在同一个作业内并行执行。

> **单项失败后，组内继续收集后续结果，合入仍被阻止。** 空计划、重复执行、计划内缺项或取消也会阻止合入。

### 哪些检查一起跑

1. **候选只归档一次。** Runner 按试合并差异生成检查计划。
2. **一个 macOS 组和四个 Linux 组同时启动。** 每组只运行计划选中的检查，按工作流清单顺序执行。各组分摊 Multica 的四个分片，其他检查按职责和实测耗时搭配。
3. **摘要逐项列出结果和耗时。** 每项都能查到通过、失败或缺失状态。

### 隔离和资源上限

- **每项检查单独解包到新的隔离环境。** 计划、归档和单项结果存放在由 Runner 为该作业清理的临时目录中，候选进程不能访问该目录。
- **每个 Linux 容器最多使用 768 MiB。** 四个 Linux 组合计不超过 3 GiB。
