# 候选审阅与确认

需要用户审阅时，给出当前实际候选、会改变使用或批准的差异、必要消费者与证据，以及需要用户决定的事项。交审前按接收者视角试读，确认仅凭实际交付材料即可理解对象、改动、影响和待决定项。从实际交付入口试开审阅所需的候选与证据，无法实点时标明已核范围，并将必要结论放在可读正文。候选须和正式安装隔离，文件确认、整份候选批准与发布按各自授权执行。

## 批准与版本绑定

批准绑定实际候选与审阅依据。相关文件变化后核对已确认的范围及受影响事项。未收到实际批准时保留待审状态。

需要用网页快照或验证批准指纹时，从本 Skill 根运行 `scripts/review_skill.py`。输入按 `templates/review-context.template.json` 填写。涉及共享文件时登记 `shared_diff` 及 `shared_files` 的工作区相对路径到 SHA-256 的映射，生成与检查均传同一个 `--workspace`。

```sh
uv run scripts/review_skill.py "$candidate" --baseline "$baseline" --context "$context" --out "$review_dir"
python3 scripts/review_skill.py "$candidate" --context "$context" --check-approval "$approval_file"
```

新建时省略 `--baseline`。经真实确认后，记录 `skill`、`status`（`approved`）、`fingerprint` 和实际确认出处 `evidence`。工具只核实物和字段匹配，确认的真实性由实际出处证明。快照和批准记录留在本轮工作目录。
