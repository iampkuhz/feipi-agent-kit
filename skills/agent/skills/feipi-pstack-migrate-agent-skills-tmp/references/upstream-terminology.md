# 上游术语与对象索引

用于迁移 Feiteto 或同一插件库中的其他 Skill。先从完整插件树找术语候选，再沿当前文件的原句和调用关系确认它是否指向一个资源。行号和路径以对应 Git 版本为准。

迁移用词和简释查 [CSV 术语表](glossary.csv)。项目提供跨 Skill 术语表时查仓库根 `rules/global/terminology.md`。本页记录固定上游的对象定位和调用核查方法。

## 1 确定性速查

从本地 `Downloads/plugins` 的完整 Git 树查找，含顶层插件、`third_party/` 及 `harness/` 的 Claude Code 镜像。当前固定源 `41e400932eca14f289e7db717a70455256b6d388` 索引 2,202 个 Git blob、6,343 条候选记录。检索时的检出 HEAD 为 `b7b93c36be9bcc36a74db438e0fd385d660bc559`，另索引其 2,208 个 blob、6,360 条记录。检出 HEAD 供补查，原义按当前文件的固定源裁定。本轮还在当前工作树全文查找 Bug fix 的疑似词，覆盖未忽略的未跟踪文件。忽略项为本机编辑器资料，二进制资源只纳入文件名索引。

从当前 Skill 根定位扫描脚本。命令输出的完整索引或命中清单存入本轮证据目录，记录版本。匹配大小写、空格、横杠与下划线。相同词形可返回不同插件、不同实体和宿主版本。

```sh
term_scan="$skill_root/scripts/scan_upstream_terms.py"
upstream_rev=41e400932eca14f289e7db717a70455256b6d388
python3 "$term_scan" "$upstream_checkout" "$upstream_rev"
python3 "$term_scan" "$upstream_checkout" "$upstream_rev" "$frozen_original"
git -C "$upstream_checkout" grep -IinE -e "$term_pattern" "$upstream_rev" --
```

`upstream_checkout` 指项目指定的插件检出，`frozen_original` 指本地固定原件，`term_pattern` 写待核词形及相邻线索。索引里的 `line: 0` 表示文件或清单级命中。脚本会输出行内代码、加粗、链接标签与目标为初筛线索。裸词和可能的隐式调用还要按下节补查。

### 已核常见词形

以下路径相对于插件库根目录。「总入口」指 `pstack/skills/poteto-mode/SKILL.md`。表中触发和入口描述固定上游。Kit 是否已具备承接条件，以实际入口和本批 To-Do 为准。单词碰巧相同仍查原句与消费者。

| 搜索写法 | 已核对象及位置 | 什么情况触发，怎样定位或调用 |
| --- | --- | --- |
| `pstack`、`cursor-team-kit` | 插件。各自目录的 `.cursor-plugin/plugin.json`。 | 查插件身份或选择 Skill 来源时读清单，目标能力再沿其 `skills/` 目录定位。 |
| `architect`、`interrogate` | `pstack/skills/<原名>/SKILL.md` L2。 | 跨函数边界先读 `architect` 做设计。设计有争议时用 `interrogate` 分派质疑并收实证。Bug fix 先用运行证据确认故障机制。 |
| `swarm`、`arena` | `pstack/skills/<原名>/SKILL.md` L2。 | 多个范围做并行覆盖时进 `swarm`。同一任务做竞案时进 `arena`。已由 `interrogate` 管理的角色按其流程派工。 |
| `why`、`how` | `pstack/skills/<原名>/SKILL.md` L2。 | 查历史动机或回归原因读 `why`，查现在怎样运行或代码归属读 `how`。Bug fix L8 有 `why` 调用，L15 的 `how you verified` 是回执字段。 |
| `tdd` | `pstack/skills/tdd/SKILL.md` L2–L3。 | 用户显式要求 TDD、失败测试或回归测试时，或缺陷有明确且便宜的本地测试路径时，读对应先红后绿规约。Bug fix 的昂贵、重集成或不明确测试路径按原分支跳过。 |
| `/deslop`、`deslop` | `cursor-team-kit/skills/deslop/SKILL.md` L2、L8–L21。 | 总入口 L24 与 Autopilot-full L10 在提交前清理分支差异。斜杠是原调用写法。 |
| `slop-strip` | Autopilot-full L10 对分支清理步骤的描述。 | 候选写明清理本分支新增的无关改动与冗余代码，保持既有行为。实际插件 Skill 名称另按 `deslop` 查。 |
| `code-ready head`、`code-ready SHA` | Autopilot-full L10、L14 定义的本流程交接点。 | 清理与注释复核完成后 rebase、跑本次提交改动路径的检查，推送并报告可交独立验证的 SHA。独立组按报出的 SHA 验证，owner 此后自验。 |
| `control skill`、`control-ui`、`control-cli` | 两个独立 Skill 位于 `cursor-team-kit/skills/<原名>/SKILL.md` L2。 | 由总入口 L25 按实际操作面选分支，短释见 CSV。 |
| `unslop`、`technical-writing`、`no-comments` | `pstack/skills/<原名>/SKILL.md` L2。 | 总入口 L23–L24。所有文稿含答复用 `unslop`，文档、PR 描述、提交说明再用 `technical-writing`，送审前触发 `no-comments`。 |
| `benchmark-checklist`、`show-me-your-work` | `pstack/skills/<原名>/SKILL.md` L2。 | 要采信、报告或使用实测数字时查测量规约，长期或无人值守任务用决策日志。见总入口 L26、L29。 |
| `ketchup` | `pstack/skills/ketchup/SKILL.md` L2–L3。 | 用户需要补看自上次发言以来的进展时读该入口，交发生的变化以及等待用户决定的事项。 |
| `sequence-verifiable-units`、`sequence verifiable units`、`Sequence Work into Verifiable Units` | 全名为 `principle-sequence-verifiable-units`。`pstack/skills/principle-sequence-verifiable-units/SKILL.md` L2、总入口 L61。 | 多阶段工作和叠栈提交要逐步可验证时读原则。Bug fix L12 的先失败测试再交修复是其具体用法。 |
| `Bug fix`、`bug-fix`、`bug_fix` | `pstack/skills/poteto-mode/playbooks/bug-fix.md` 或角色键。 | 复现并修复缺陷时按总入口路由读同包 Playbook。配置段的 `bug-fix` 按总入口 L88 查实现角色模型。 |
| `Opening a PR`、`opening-a-pr`、`opening_a_pr` | `pstack/skills/poteto-mode/playbooks/opening-a-pr.md` L1，Authoring a skill L8 调用。也有 Claude Code 镜像和 Dylan overlay。 | 原路线走到 PR 交付时读调用方所在包的同版文件，再执行其中的授权和门禁。 |
| `Babysit`、`Shipping`、`Hillclimb`、`Investigation` | Poteto Mode 里的同名 Playbook。 | 按总入口和实际链接定位。Bug fix 的小写 `investigation` 指本路线内的调查工作。 |
| `Non-negotiables`、`Subagents` | 总入口 L13、L84 的章节。 | 原句提及章节时直接读取对应标题。它们分别约束日常动作和实际派工。 |
| `poteto-agent`、`bug-fix model`、`claude-opus-5-5-xhigh-fast` | Agent 定义在 `pstack/agents/poteto-agent.md`。模型见总入口 L86–L90、`pstack/skills/setup-pstack/SKILL.md` L60。 | 直接派工时查 Agent 及模型配置。角色值可覆盖默认。由其他 Skill 编排的角色依所属 Skill 选择。 |
| `/loop` | Cursor 内置唤醒命令。见 `pstack/skills/poteto-mode/playbooks/autonomous-run.md` L6 和 `pstack/docs/guide/07-overnight.md` L35。 | 长排查或无人值守时先定可验证退出条件。Cursor 接到指定事件或定时心跳后重新检查。 |

## 2 语义初筛与消歧

- **按动词和位置抓隐式引用。** `Run` 后的动作标题查本包路线和同版文件，`per … section` 及括号内的标题查总入口。Bug fix 的 `Opening a PR` 与 `Non-negotiables` 分别落在这两处，即便文件名和标题的写法不同。
- **遇到能力总称先查分支。** `control skill` 找不到同名声明时沿正文的 `Non-negotiables` 回查，得到按操作面区分的 `control-ui` 和 `control-cli`。正文提到的能力、真正入口和当前宿主替代各自留证。
- **短名先找全称和前缀。** 遇到 `principle skill` 或指向原则的短连字符名，查 `principle-*` 声明、总入口别名和真实消费者。相同标题保留各宿主路径。出现 `harness/pstack/claude-code` 或其他 overlay 后，先确认当前调用方再选择。
- **同名动作追到分派责任。** `Delegate investigation` 可能只是当前流程内的任务。`an interrogate fan-out` 先看该 Skill 自己如何分派，再判断是否还有额外调用。正文与入口的名称相同，仍须读原动词和直接消费者。
- **斜杠和模型型标识要查对象类型。** 斜杠可以是 Skill 的调用标记、宿主命令或路径开头。带厂商、版本及 `fast`、`xhigh` 的词先查模型配置和调用字段。配置里的默认值和用户覆盖各看原文，查到上游值只证明原文用法。
- **保留疑似项直到复核。** 一并筛普通字体的专名、既有工具名、标签和容易误读的概念。Bug fix 的 `matching surface`、`instrumentation`、`binary-search` 和 `stage the commits` 都值得解释。实际调用未证实时，先记原行、可能类型和下一查证动作，目标留空。复核以声明、同版消费者和意图定案，排除也记依据。
从 Skill 根读 `references/candidate.md`「术语与调用核查」。
