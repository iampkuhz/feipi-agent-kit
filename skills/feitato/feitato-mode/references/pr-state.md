# PR 状态

准备开 PR、跟进已开 PR 或判断能否合入时，先固定仓库和 forge。各路线按下列状态交接，写入仍按派工授权、项目门禁和路线停点执行。

## 绑定仓库与 forge

- 开 PR 前核对项目、远端仓库、head SHA、所选 base 和最终目标分支。查已开 PR 时加上 PR 编号，并核对平台回读的 head/base。本轮各次操作沿用同一 forge 和仓库。
- 用本轮已绑定的 PR 工具。未绑定时默认用 GitHub 的 `gh`。Origin CLI 可用且能解析该仓库时改用 `origin pr`，本轮 PR 操作均走 Origin。Origin 探测失败而仓库确在 GitHub 时用 `gh`，记明原因。平台或目标仍不明时停在已核实的状态。无需 Graphite。
- 仅本地授权时交 PR 正文。获准开 PR 时默认设为 ready，操作者或项目指定状态优先。指定实际 head 和 base。只有创建权限时先确认 head 已发布。开 ready 用本轮 PR 工具传 `draft: false`。未绑定时用不带 `--draft` 的 `gh pr create`，或用 `origin pr create --status open`。只有依赖另一条 PR 的 follow-up 才以该分支为 base。回读状态和链接后交付。另有明确跟进请求时，交付后从同版 Feiteto Skill 根读 `playbooks/babysit.md` 再开始跟进。

## 首查、等待与阻断

- Babysit 在首行声明模式再查询。`check` 只查一次并报告，`threads-only` 的处理范围限评审线程，`drive` 跟到 merge-ready。GitHub 从 Feiteto Skill 根运行 `scripts/watch-pr/watch-pr`，`check` 传 `--status-only`。Origin 首查用 `origin pr view <pr> --checks`，需要等 CI 时用 `origin pr checks <pr> --watch`，唤醒后回读 PR。
- 先看冲突及陈旧 base，再看评审线程和 CI。GitHub 报 `BEHIND` 时，watcher 返回 `BLOCKER/stale-base`。Babysit 遇冲突或陈旧 base 即报 owner、待 rebase 分支及需要核对的 trunk 调用者变化，停止推进。rebase、改 base 和强推归获授权的 owner。flaky 检查只重跑一次，提交修复限本次差异引入的问题。
- GitHub watcher 的 `STATUS` 首查只报告快照。等待时沿用同一仓库、PR 及运行中的 watcher。`WAITING` 继续等待，`READY` 后回读当前 head/base、CI、线程及批准。当前 head 的 CI 未完成、证据缺失或与快速检查结果不一致时，保留等待或重查。换 head/base 后丢弃旧结论。等待进程结束后的跨轮续跑使用已验证的宿主唤醒能力。缺该能力时交同仓、PR、head/base 与下一次只读首查的恢复点。
- 把未解决线程、已核实的延期项、所需审批及必需检查绑定到同一 head/base。平台明确待审、要求变更或阻断时，先报告对应门禁。Watcher 回传检查状态及线程位置，原始检查从同仓 PR 的 Checks 页查看。`READY` 与 `COMPLETE` 的 JSON 按 PR 附 `refs`，记录当次读到的 head、base 提交及 base 分支，供后续回读对照。待审、待批、排队、运行中和缺少结果分别按原状态报告。快照缺关键字段时暂停依赖该字段的动作。head 或 base 变更后重新核对相关状态，依赖项复核后按新状态判定。
- Worker 按派工约定和项目强制门禁做。派工未给验收标准时保持 base 已有行为并运行本次变更的测试。阻断给出当前 head 的失败运行、用户会遇的问题或该差异导致的发布文档错误。base 已有问题单记，变更新复制或触达时重新判断。owner 或操作者审批未到时等待。Babysit 按本路线的检查、评审和审批交接，止于 merge-ready。为后续合入另设的独立验证由对应路线取得。

## 验证证据与换 head

- 每个 PR 由一名未参与实现的 verifier 从自身 checkout 或 forge 读取同一候选。用 PR 或仓库引用及完整 commit ID 定位 head，按验收条件选择需实际执行的用户路径。需要对照行为时才复跑 base。UI 调用 `$feitato-control-ui`，CLI 调用 `$feitato-control-cli`，路线明确指定其他驱动时沿该路线。精确入口和已指定驱动都缺失时，报告缺项并暂停依赖现场验证的 verdict。给 `PASS`、`PASS+NOTES` 或 `FAIL`，绑定 PR 实际 head commit ID、影响核验的 base 以及实际证据，获准后记到对应 PR。绿 CI、作者自测、机器人批准分别记录。每个新 head 要自己的绿 CI。
- 需要复用 verdict 时，分别取此前实际验证的和当前 PR 的 base 到 head 补丁，用 `git patch-id` 比较。补丁相同只证明差异等价。另核新 base、依赖、验证入口及验收范围，确认未影响该证据才可沿用。当前 head 的 CI 仍须重验。下层 PR 换 head 后，先 restack 上层再逐条核对应补丁和当前 CI。
- 差异仅在测试、文档或 lint 配置时，可复用两边已证明构建产物相同的 lane。噪声须能用旧 SHA 重复构建或内嵌 commit SHA 解释，列对应文件。变化本身重新跑检查并复核。dev server 等无可比产物的 lane、产物变化或其他受漂移影响的行为重验。
- 按 Full 核验规则处理 rebase、解冲突、小修或纯措辞变化后的新 head 时，在确定 verifier 范围前从 Feiteto Skill 根读 `references/pr-state-full.md`。文件不可读时报告该路径，暂停核验分派和依赖该核验结论的放行。

## 放行与落地回读

- 合入或开启 auto 前，重读该 PR 的当前 head、base、独立 verdict、CI、评审与批准，核对目标和本次操作授权。直接合入须确认实际目标及代码已验证、当前 CI 绿和必需平台门禁通过。开启 auto 须 verdict 覆盖当前 head，并满足项目和平台对启用 auto 的要求。由平台等待实际合入所需的门禁。操作者保留和队列外 PR 交到 merge-ready，计划请求止于计划。Stack 在当前 head 已验证且 CI 绿时交由操作者负责合入。持久唤醒每次带 Stack 停点。移交后收到操作者指示才可再推送。
- 放宽门禁须有独立 verifier 证明和协调者本次会签，只有授权覆盖批准时才能以会签作批准。禁用或 soft-fail 的检查撤掉。forge 强制审批以平台的实际记录为准，缺失时等待。操作者 hold 立即传到每个 owner，所有 owner 停止写入，报告现场并等待解除。
- Shipping 要让 PR 脱离下层、要改基或发布栈中下一条 PR，或要持续跟进栈落地时，操作前从 Feiteto Skill 根读 `references/pr-state-shipping.md`。文件不可读时报告该路径，暂停对应动作。
- Origin merge 会连带下层，GitHub 的 squash merge 按当前 base 落地，动手前核准目标。回读 `state`、`mergedAt`、`base`，区分排队、auto 等待、合入父分支和合入目标 trunk。读到 merged、有合入时间且 base 匹配预期 trunk 才记为 landed。
