# 定义需求范围

消费方是直接起草需求的用户和 Multica 需求管理入口。调用 ID 依照领域、动作、对象命名。输入为原话、原约定和可访问证据。交回草稿或差异，格式由调用者决定，不依赖外部系统。

[Anthropic 的 write-spec](https://github.com/anthropics/knowledge-work-plugins/blob/main/product-management/skills/write-spec/SKILL.md) 在起草前补读材料。这里保留必要调查，允许一句话需求，不强制完整规格书。验收重点是更正和猜想不会悄悄变成已决定的工作。

运行 `bash tests/run.sh` 检查可独立分发和用例结构。按 `evals/cases.json` 在独立目录只给执行者入口和原始请求，由复核者对照判据审阅输出。另从需求管理入口核对补卡差异。

## 发布前核对

这个包的 v1 曾在发布后同日补入决定规则，线上同版无法升级。按 [SemVer 第 3 条](https://semver.org/#spec-item-3) 保持已发布内容不变。Kit 仍用整数版本。以合入主干作为可能已发布的边界，分支内未交付的修改可以合并升版。主干上的包即使当天再次修改，分发内容变了也必须升版。仅改维护材料和用例不触发这项检查。

提交前在 Kit 根运行 `bash skills/collaboration/feipi-requirements-define-scope/tests/run.sh "$(git rev-parse origin/main)"`，按当前打包器比较两端全部路径与正文。Kit verification 沿 Multica 测试入口复验合成历史，本机可运行 `python3 -m unittest discover -s components/multica/tests -p test_scope_publication.py`。同版新增空附件应失败，单改维护说明应通过。受管升级在选包前还要从完整主干还原两个版本各自首次交付的包，分别核实线上来源与本地目标。仅 v1 升 v2 时兼容主干 #90（3133c788）补入决定规则后的完整 v1 包。其他同版改写仍阻断。

按 [Agent Skills 评估指南](https://agentskills.io/skill-creation/evaluating-skills) 将新旧实包隔离，逐案开新会话。复核者只看原始输入、判据和匿名结果，检查用户原话、交接意见和建议的归属。模拟方案可先展示，明确要求本人确认时只暂停相应步骤。修改意见不能解除确认条件或授权取用真实资料。结构检查不能证明这些判断正确。
