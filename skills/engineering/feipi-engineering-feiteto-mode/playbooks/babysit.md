### Babysit

当前执行者每次跟进一条已开的 PR，到需要 owner 或操作者决定时交回。

1. **声明模式并首查。** 首条可见回复声明 `check`、`threads-only` 或 `drive`。从 Feiteto Skill 根读 `references/pr-state.md`「绑定仓库与 forge」「首查、等待与阻断」。先取一次快照，GitHub watcher 首查传 `--status-only`。按其中的冲突与陈旧 base 停点报告。报告指出 owner 在 rebase 时需要核对 trunk 新增的、调用本次删移代码的位置。`check` 只读并在本次状态报告后结束。
2. **处理评审线程。** 人工反馈对照当前 head 核实，需评审者决定的事项交回。处理 Bugbot 或其他自动评审意见时，从同一 Skill 根完整读 `references/bugbot-triage.md`，按其规则逐条裁决。涉及计费、数据、认证或安全的意见，按该参考的升级规则先升级仍成立或有疑义的发现。指定文件不可读时，报告该路径并暂停这些意见的裁决。
   - 修代码、推送、回复和解决线程分别核对授权。收到操作者 hold 即停写。`threads-only` 只处理线程，需改代码时交回修复需求。回复已修问题前，先推送并核实修复 commit SHA，回复引用该 SHA。
   - 回复前核对绑定的仓库、PR 与评论或线程 ID。GitHub 用 `gh api --method POST "repos/<owner>/<repo>/pulls/<pr>/comments/<comment-id>/replies" --input <payload.json>`。Origin 用 `origin pr thread reply <thread-id> <pr> --body-file <reply-file>`。禁止用评论正文拼装 shell 命令。
3. **跟进 CI。** `threads-only` 交线程结果后结束。`drive` 在线程阶段之后按 PR 状态的「首查、等待与阻断」继续，获准后才重新运行检查或提交修复。head 或 base 变更后先按该节重新核对。
4. **确认可合入并交回。** 按已读的「首查、等待与阻断」核对当前 head/base 的必需检查、评审与实际批准。watcher 返回 READY 时仍须完成核对。必需批准未到位时等待。条件满足后交 PR、当前 head/base 和证据，记为 merge-ready。Babysit 止于移交，禁止合入或开启 auto merge。
