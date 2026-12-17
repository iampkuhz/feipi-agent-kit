# 由项目原席核查封存

先核原 Run 是否已成功。已有精确原生事件或项目回调时优先复用。CLI 0.15.0 不能用 PR 条件指定 Actions Run。确实缺实包、无其他可用入口且本席有恢复权限时，按本包根 `references/engineering-waits.md`「外部等待的原卡记录」静默交接，从本包根登记一次。用项目约定的有时区整秒核查时间和更晚的截止时间，缺期限或没有读取权限先记录诊断。登记后交还写域，结束 Run。

~~~sh
source_id="actions:$repo/$workflow_id/$run_id/$head/$name"
python3 scripts/wait.py block "$issue" --source "$source_id" --reason "$missing" --at "$check_at" --until "$deadline"
~~~

原席按 `kit_external_wait.<登记 ID>` 的来源核对同仓分支、工作流编号、完整 head、制品名和期限。只读取已授权的 GitHub 目标。以下命令中的 attempt 和制品 ID 取自当前 Run 和实际制品，原始 ZIP 保存到本轮新建的独立目录。

~~~sh
gh api "repos/$repo/actions/runs/$run_id"
gh api "repos/$repo/actions/runs/$run_id/artifacts"
gh api "repos/$repo/actions/artifacts/$artifact_id/zip" > "$zip"
python3 scripts/wait.py resume "$issue" --evidence "$source_id" --attempt "$attempt" --artifact-id "$artifact_id" --archive "$zip" --verified
~~~

先按项目规约核对触发参数、授权、作业和包内实物，再用最后一条命令。前两次无包、第 3 次成功时只认原 Run 的 attempt 3。脚本核一次 `time.due`、实际成功作业时间、制品归属、有效期、原始 ZIP 摘要和当前分支。只支持 GitHub.com 同仓分支、可查 SHA-256、目标作业在首百项且能证明创建窗口的制品。结果在 `archive` 给出本次凭证，随交接保留，原卡消费记录绑定其指纹。只恢复原阶段，独立验证及交付门禁照旧。

未完成、无包、换版、超时、无法核实或触发错误时，保留原卡和已见证据。原席记录最新 attempt、缺项、责任方与下一次可核实的事件。缺少 GitHub 权限交项目维护者修复，缺执行容量或产物交项目构建负责人，派发或重跑另核授权。禁止续订无变化的规则。一次核查结束仍缺凭证时，沿本包根 `references/engineering-waits.md`「失效与接管分开」逐项核实新证据再接管，不用普通回复冒充定时事件。
