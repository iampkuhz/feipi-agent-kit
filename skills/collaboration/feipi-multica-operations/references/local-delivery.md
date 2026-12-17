# General 本地源码交付

## 接手与验收

1. 在项目维护副本根工作。将 `tool` 设为本包根下 `scripts/local_delivery.py` 的绝对路径。`issue` 为原卡标识，`base` 为约定的目标基线，`head` 为项目副本或其工作树已检出的候选完整提交号。按本次约定独立列出文件，包含新增、删除及改名前后路径。仅从提交反推清单会漏掉未跟踪模块。
2. 经下列入口预检。工具会核对固定目录、分支、来源、提交中的路径、开发残留和目标文件。目标有新提交时先在隔离副本整合，重验并更新基线。忽略文件、未跟踪文件或本地修改占用交付路径时保留现场。禁止强制重置、整目录同步、清理或隐藏用户改动。
3. 在 In Review 且原始授权、项目检查与适用审查均满足时执行交付。工具在独立临时目录只提取已提交的测试输入和本次源码，测试通过后重新查卡和目标，只允许快进，核对实际分支、提交、索引及每个路径的内容、执行位或删除结果。失败先查现状，同一版本重试复用已有回执。目标已交付但原卡修订变化时重新验收。
4. 按本包根 `references/general.md` 的验收规则核对完整要求。按 `templates/progress.md` 在原卡静默回写项目标识、目标分支、完整提交号、回执号（输出的 `receipt`）、文件范围、测试与落盘结果。只新增一条结果评论并读回。工具只接受该评论推进一次修订，其他变化须重新核实。复核其余门禁后执行 finish。缺少回执、目标漂移或缺少本轮结果时不能结卡。发布安装、运行、业务数据同步和远端推送各按另行约定执行。

```bash
files=(src/module.py checks/test_module.py)
python3 -I ../project-run "$issue" python3 -I "$tool" plan "$base" "$head" "${files[@]}"
python3 -I ../project-run "$issue" python3 -I "$tool" apply "$issue" "$base" "$head" "${files[@]}"
python3 -I ../project-run "$issue" python3 -I "$tool" verify "$issue"
# 完成原卡回写、读回和其余门禁后
python3 -I ../project-run "$issue" python3 -I "$tool" finish "$issue"
```

## 本机接入

管理员在任务外按授权配置与 `project-run` 同级、属主可读写的 `local-delivery.json`（权限 600）。禁止将私有绑定、回执和实际目录提交到仓库或工单。示意值须替换为已核实的本机配置。

```json
{
  "workspace": "工作区标识",
  "project": "项目标识",
  "source": "/path/to/project/repo",
  "target": "/path/to/local-checkout",
  "branch": "main",
  "paths": ["src", "checks", "README.md"],
  "inputs": ["src", "checks"],
  "check": ["python3", "-m", "unittest", "discover", "-s", "checks"]
}
```

两个目录为独立 Git 根，来源与项目入口一致。路径按文件或整个子目录授权。混合目录列具体文件，禁止用目录授权其中的私有内容。只交付普通文件，含中间提交在内均不得夹带本次清单外路径。测试输入默认沿用允许范围，可另列必要依赖与合成夹具。测试命令由项目提供，工作目录为候选的临时源码目录。只运行受信任的检查，临时目录没有系统级沙箱能力。

仅只读评估可在任务外用 `plan --policy "$file"` 指定临时绑定。历史已完成卡补交另需明确授权。管理员用当前官方 CLI 的绝对路径设置 `MULTICA_CLI_PATH`，在项目副本根执行 `python3 -I "$tool" recover "$issue" "$base" "$head" "${files[@]}"`，再用 `verify "$issue"` 回读。需要时两条命令均追加 `--profile "$profile"`。只接收当前项目无在途运行的 Done 卡，保留原卡状态，不触发派发。
