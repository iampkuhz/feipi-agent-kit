# 归档已被替代的只读关联意图

`maintenance retire-switch` 仅由原机管理终端在独立复核、合入和主干回读后使用。任务进程须在加载管理端之前退出。四种模式都不写 Cloud，不改原卡，也不执行旧命令。管理端与任务端尚未共用原机账本、目录锁和设备检查时，拒绝执行。先验证两个入口中断后都能保留未知意图，才可使用。

## 可证的范围

[旧执行入口](https://github.com/iampkuhz/feipi-agent-kit/blob/3133c78893649b5b1884bd884ee492f6a0d8d7ff/components/multica/runtime/lib/maintenance_delivery.py#L91-L136) 仅在 publish 时调用写端。[同版预览](https://github.com/iampkuhz/feipi-agent-kit/blob/3133c78893649b5b1884bd884ee492f6a0d8d7ff/components/multica/runtime/lib/maintenance_release.py#L191-L205) 对首次 switch 只做零迁移检查。只认这版合并、第二父、声明摘要及操作键算法。后来的 switch 会实际发起关联，超时也可能得到 `await_platform_link`。状态名、空结果、等待时长及当前配置均不足以证明未发送。

- **先核实原操作。** 用 Multica CLI 0.15.0 核对原运维卡及正文指纹、完成的 Run、设备、原帖与附件。核对两个独立复核请求、当版 CI、授权、声明、项目顺序、预览、请求版本、原始返回和同库发布回执。发布后态须完整等于切换前态。原始请求和结果保存在原机，禁止复制到仓库或工单。
- **再确认不能重放。** 在原系统逐条核对同一成员的替代决定和收尾记录。原卡须已完成、原 Run 已结束、没有后续 Run、活动执行或启用的唤醒，旧流程均消失，目标只确认已接入独立 General。此核查不验收 General 的版本或其他配置。另查手工操作、后续切换与所有可写入口的副作用，确认无竞争、无人运行旧工具。评论语义、实际签署人和外部副作用由独立复核核实，工具校验对象和指纹。
- **限定原机原库。** 停止相关写入，按仓规做 SQLite 一致性备份，保存只读前态和摘要。不要轮换、新建、清理或手工修改账本。工具只识别原定义发布和首个观察意图这一对记录。多一笔操作、重复请求、设备或文件替换均停止，另行核查。若升级引入其他账本表，须先复核相容性。

## 输入和命令

从当前已验 Merge commit 的干净检出执行。请求文件仅属主可读写。使用原运维数据目录中未修改的私有归档目录，内含 `publish-request.json`、`publish-result.json`、`switch-request.json`、`switch-result.json`，以及与原帖附件同名同内容的 Markdown。沿用[发布记录](general.md#发布记录)的 Git 校验，主干前进须复验。下列值为占位符。

```json
{
  "main": "<恢复工具已验合并 SHA>",
  "candidate": "<该合并第二父 SHA>",
  "operator": "<原运维 Agent UUID>",
  "archive": "<原机私有归档目录绝对路径>",
  "publication": "<原发布回读评论 UUID>",
  "attachment": "<原发布回读附件 UUID>",
  "replacement": "<原卡替代决定评论 UUID>",
  "closure": "<原卡收尾评论 UUID>"
}
```

1. **预览不改账本。** `./workbench multica maintenance retire-switch plan "$request"` 在目录锁内只读核对。首次应为 `pending`。比对 `operation`、原 `preview`、附件 `report` 和证据摘要 `evidence`。将完整 `expected` 作为本次处置指纹保存到 `token`，不可用原工作流预览代替。原凭证或原机不符即停止。
2. **只提交同版差异。** 独立复核结论中核实原始依据、备份、排他条件、同版试合并树与原机处置范围。将对应的 `review` 对象加入请求，含 `expected`、`reviewer`、`evidence`、布尔值 `passed` 和 `side_effects_checked`。执行 `./workbench multica maintenance retire-switch apply "$request" --expected "$token"`。禁止自动从 plan 填写复核结论。
3. **查回并验证通行。** 用 `./workbench multica maintenance retire-switch verify "$request" --expected "$token"` 复查 `retired_unsent`、证据和原键。原样重复 apply 应零变化。verify 释放目录锁后只读进入实际管理端守卫。必须看到 `admin_check=passed`。再核实未涉及对象与原发布回执未变，保留摘要。禁止用真实发布验证。若响应丢失先 plan、verify，仍为 pending 时重新核对后才能沿用原请求。
4. **回退只恢复等待。** 出现归档偏差立即停批。没有新操作、并发、版本或凭据漂移且原授权覆盖时，执行 `./workbench multica maintenance retire-switch rollback "$request" --expected "$token"`，再 verify 确认 `restored_pending` 和管理端重新拦截。审计记录保留，重复回退零变化，旧 apply 不能重放。若平台或账本已前进，保留现场重新核查，不能用备份覆盖。

## 防重与反例

[LangGraph 的中断恢复](https://docs.langchain.com/oss/python/langgraph/interrupts#side-effects-called-before-interrupt-must-be-idempotent) 指出恢复时可能重跑中断前动作。这里沿用原键，只重查证据。原始三元组含空结果，和复核、证据指纹一起写入 `switch_retirements`。原键的结果写为 `retired_unsent:<处置指纹>`，与成功回执的 64 位十六进制摘要互斥。旧重试不能重新插入同键或补签成功。[SQLite 写事务](https://www.sqlite.org/lang_transaction.html) 中用 `BEGIN IMMEDIATE`、条件更新和回读保证两步一起提交或回滚。目录锁仅覆盖同机受管入口，无法拦截外部工具或提供云端事务。

运行 `python3 -m unittest discover -s components/multica/tests -p test_switch_retirement.py -v`。分别验证缺少互斥时关闭入口、具备互斥时两端争用、原件缺失、可写版本、设备偏差、进程退出、回执丢失、回退与新增未知意图。还须对已合入的实际互斥版本复跑，缺少前置时的拒绝测试不能替代两端合测。
