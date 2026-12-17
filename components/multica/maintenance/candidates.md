# 运维候选并行预检

在运维项目独立检出的 Kit 根运行。适用于同一仓库已经授权核对的一到两个候选。每个候选由当前 Run 的一个本地任务检查。**原生运维席仍为 1，发布、合入、派发均不在候选入口内。**

```sh
tool=components/multica/maintenance/candidates.py
python3 -I "$tool"
python3 -I "$tool" --window
python3 -I "$tool" "$request"
```

- **无参数只预览。** [项目角色声明](../runtime/config/project-roles/roles.json) 的 `max_concurrent_tasks` 只接受 1，`candidate_checks` 允许 1 或 2，缺项各自回到 1。身份预检、项目核查与候选入口共用校验。只调平台为 2 会在前两处报差异，只改声明也会拒绝。不改共享维护员、固定副本或设备。
- **窗口只报告当前快照。** `--window` 使用注入 CLI 查询原席身份和最近 200 个 Run。排队、已派发、等目录、运行、待处理和重试均占用窗口，包括本轮。未见在途但满页或有未知状态时返回 `unknown`。只查到已结束的完整清单才可据此观察空闲。任何结果都不自动启动、改派或写配置。按[平台 Run 状态](https://multica.ai/docs/tasks)核对实际开始时间、结束时间和评论。排队已受理，完成一次 Run 后还要核对回传和正式交付证据。
- **候选只验证本次 Git 快照。** 先按原卡、PR、Run 回执及权限核对来源，在受管检出取回提交。清单是当前用户私有的 JSON 文件，放在本轮独立临时目录。示例中的值须替换，分支写原仓库相对 `refs/heads/` 的名字。来源标签方便追溯，工具不据此认定授权、验证席身份或实际 Run 状态。

```json
{
  "base": "<main 完整 SHA>",
  "candidates": [
    {"issue":"sample-a", "run":"run-a", "branch":"candidate/a", "head":"<完整 SHA>"},
    {"issue":"sample-b", "run":"run-b", "branch":"candidate/b", "head":"<完整 SHA>"}
  ]
}
```

**按各自版本验收。** 入口在检查前后两次对照远端 main 和所有候选分支。主干或候选变动、缺对象、重复卡号、重复 Run、重复 head、同分支、合并冲突或空差异均不通过。每个裸库只借用已取回的对象，写入各自的临时对象库，不检出或运行候选代码。结束后清理该库，回执保留目录短名、UTC 时间、base、head 和试合并树。临时树用同一对提交重算。

**在同一主干上比较。** 用 [git diff --no-renames](https://git-scm.com/docs/git-diff#Documentation/git-diff.txt---no-renames) 逐一计算 `base → tree` 的差异。若主干已将旧文件改名，旧分支的修改会按试合并后的新路径计数。候选本身改名时保留删除和新增两端。`overlap_paths` 非零先等共享改动稳定。即使为零，发布前仍要按 Skill ID 核对主干的最终打包清单和内容摘要。同版号可能包含不同文件，不可用单支整包覆盖共享内容。

## 写入与恢复边界

- **同一发布账本只容纳一项未决写入。** `./workbench multica maintenance deliver` 保留原身份、版本、权限、独立审查、CI 和重读检查。在原有 SQLite 写事务内检查其他未决意图并登记本次意图。平台调用期间或进程退出后，另一候选均不得写入。同一请求重试只核实原结果。响应不明时保留账本，核对平台实物并用原请求查回。无法确认结果时停止，禁止清空记录、轮换账本或另发请求。
- **仅撤销本次可证明未发出的请求。** 原生写入口最后核对参数、主干或授权时拒绝，且尚未调用写 CLI，才在[同一事务](https://www.sqlite.org/lang_transaction.html)中把对应未决意图转存到 `unsent`。记录操作、预览及请求指纹、动作、异常类型和 UTC 时间。原授权和复核材料的相同请求不可重放。其他候选或经重新核实的新请求仍须通过完整预检。审计失败、进程退出、历史未决、写 CLI 超时或查不到实物，均不能据此解除互斥。
- **Git 仍按[仓库交付流程](../../../docs/workbench.md#合入与收尾)逐个合入。** 合并前复核当前 base、head、试合并树、独立验收和 CI，主干变化即重算重审。已验 head 限定 Merge commit。回读主干和祖先关系后再处理下一个。常规同分支推送出现竞争就停，不强推。
- **保留线上上限。** [GitHub 合并接口](https://docs.github.com/en/rest/pulls/pulls#merge-a-pull-request)可约束 head，不能据此锁住 base。合成裸库的旧值比较只保护该引用。不同设备的私有账本、管理员 release / routes 的本机锁、其他 Git 和发布入口不共享全局互斥。不能依靠空闲快照、任务上限或口头约定排除外部写入。多席上线仍缺所有写入方共同遵守的原子准入与故障恢复机制。

## 依据与复验

[OpenAI Symphony §8.2–8.3](https://github.com/openai/symphony/blob/main/SPEC.md#83-concurrency-control) 分别限制总量和阶段，并排除已接手任务。这里仅在单次调用内并行检查，沿用原生调度，不引入轮询。[OpenAI 的隔离验证实践](https://openai.com/index/harness-engineering/) 为每个改动隔离应用和观测环境。这里只需使用 [Git merge-tree](https://git-scm.com/docs/git-merge-tree) 和差异检查，裸库隔离范围限于 Git，不提供任意代码执行沙箱。

[LangGraph 的中断恢复说明](https://docs.langchain.com/oss/python/langgraph/interrupts#side-effects-called-before-interrupt-must-be-idempotent) 指出写入后中断可能在恢复时重复副作用。本工具只掌握本机调用边界，已经尝试发送就沿用原请求查回，不假定平台支持幂等重试。

基线 `69b99bd`，CLI 与 daemon 0.15.0，Python 3.11.18，Git 2.56.1。Cloud 服务端版本未据 CLI 推定。在仓库根运行 `bash skills/collaboration/feipi-multica-operations/tests/run.sh`。重点核对两个合成卡在试合并处会合、同一引用只有一个有效更新、异设备身份拒绝、主干改名、写前拒绝和写后失联。发布竞争用可控写入替身复现，合成 Run 标识不计为 Cloud 并发证据。

**回退先停用新入口。** 发现错误放行、写入漂移或账本未决即停批，保留当前回执。核实无在途、无残留请求、无其他变更冲突后才按仓规回退本次代码，或将本地检查数恢复到 1。复验原角色、权限、技能、工作流和两个校验入口。真实发布仍须另核权、核对全部引用及触发源、空闲窗口与同版独立复核。
