# Shipping 栈落地补充

- 另行推进上层 PR 前，确认它既不包含也不依赖下层未合代码。获授权后才移到 trunk，并在新 base 上取得新 verdict。
- 父 PR 真正落到本轮目标后，只允许获授权的 owner 将下一条 PR 改到预期 trunk，把补丁重放到 merge 结果。以已核对的远端 SHA 作 lease，用 `--force-with-lease` 发布自己的分支，再核 verdict 和新 head CI。
- GitHub 用 `scripts/watch-pr/watch-pr`，传 `--queued-stack`，以 `--stack-prs` 传本轮由底到顶的固定 PR 清单。持续唤醒和重启沿用同一清单。到顶点 `COMPLETE` 后回读各 PR 的实际落地结果。
- Origin 每次 `origin pr checks <pr> --watch` 返回后用 `origin pr view <pr> --checks` 回读。到本轮顶点实际 merged 到目标时停止。
