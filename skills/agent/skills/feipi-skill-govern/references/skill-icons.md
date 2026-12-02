# 查找与绑定 Skill 图标

## 查找与应用

1. 读目标 `SKILL.md` 的用途和主要交付，确定希望图标表达的概念。已有图案仍适合时可以沿用。
2. **选择或更换时浏览完整目录。** 从治理 Skill 根运行下面的 `list`。它返回本包快照里的全部 Cursor 图标名，以及 Kit 库中的全部 Codex 母版。Codex 记录带图形说明和 PNG 路径。Cursor 的名单用于枚举可用标识，有图形预览时再按实际图形判断。
3. **按用途和图形做取舍。** `search` 是可选快捷方式，命中靠词项匹配，排序和零命中仅说明关键词结果。浏览全表时可以从对象、动作、结果等不同角度挑候选，再比较代表性、相邻 Skill 的区分度和小尺寸辨识度。
4. 确定 ID 后用 `bind` 写入已选图标，再用 `validate.sh` 核对字段、资源和绑定。涉及分发时，在隔离安装中检查真实客户端的读取和显示。

```bash
python3 scripts/skill_icon_catalog.py list --skill "$target_skill"
python3 scripts/skill_icon_catalog.py search '家庭健康' 'health records' --skill "$target_skill"
python3 scripts/skill_icon_catalog.py bind "$target_skill" --cursor cross-medical --color green --codex health-maintain-family-records
bash scripts/validate.sh "$target_skill" --require-maintenance
```

从 Kit 根读 `assets/skill-icons/README.md` 查询客户端显示实测、Cursor 图标表刷新及新图稿制作。
