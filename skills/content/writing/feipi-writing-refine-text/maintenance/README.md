# 写作与校订的维护

**按反馈修错，有证据才改运行规则。** 先找出读者答错的具体问题。记录原句、误读后果、已有规则和容易被误伤的相邻任务。一次性喜好只改当前稿。事实、授权或承诺失真立即处理，别等例行复查。

## 选改动位置

以下是稳定后的试行节奏，按实际使用量调整。没有新证据，任何一层都可以不改。

| 位置 | 复查时机与改动依据 |
| --- | --- |
| [用例](../evals/cases.json) 与 [判据](../evals/rubric.md) | 随反馈收集，按月合并同类问题。优先保留能区分两种判断的脱敏材料和相邻反例。正确稿仅因措辞不同被误判时，先纠正判据再重评两版。 |
| `references/scenes/` 与校订、历史、交接专项 | 每月只看有反馈的场景，预计整个场景目录每月 0～2 批修改。局部误读回到对应场景。专项随对应问题复查。 |
| `references/criteria.md` 与 `references/acceptance.md` | 每季复查，通常 0～1 批。跨场景问题才上移。前者处理写前判断，后者检查成稿。 |
| [入口](../SKILL.md) 与发现文案 | 每季看实际读序。半年不动或只改一次都正常。触发、选路、输入、默认交付或停点变化才改入口。版本号与变更记录另按治理规约同步。 |

## 从失败回到用例

- **扫读漏掉异常后果。** 跑 `kit-ci-parallel-reading`，分别核对标题与首句、全文和原文。再跑 `reading-unknown-relationships` 防止为了画图补造箭头，跑 `reading-brief-no-overdesign` 防止短消息套版式。
- **提纲或交接有变化。** 对照 `weekly-discussion-outline` 和 `report-from-discussion`，复查直接交稿、只审阅和二次编辑交接。先诊断仍是通用动作，完整交接细则按需读取。
- **校订有变化。** 原 `feitato-remove-ai-patterns` 已合入 [校订规则](../references/line-editing/guide.md)。保留编号便于追溯。停用按篇限制弱化词数量、机械替换术语和引语的做法。用 `remove-ai-patterns-bounded` 核原编号，`line-editing-preserve-qualifiers` 核两个独立条件。校订目录也随 `feitato-review-technical-docs` 实拷，需同步版本和安装测试。

从本包根运行 `bash tests/run.sh`，再按 [行为评估](../evals/rubric.md) 独立比较旧版与候选。保留能说明改动收益和退化的输出证据。运行材料不带入日常写作，未解决的关键退化不采纳。
