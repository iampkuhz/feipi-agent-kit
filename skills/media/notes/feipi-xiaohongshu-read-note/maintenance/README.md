# 小红书笔记读取的维护入口

`scripts/extract_note.py` 是提取入口。`scripts/xiaohongshu_visible_note.js` 提供浏览器 evaluate 使用的可见页面取证函数，返回 `feipi-xiaohongshu-rendered-note-v1`。OpenClaw 住宅收件从安装后的本 Skill 加载函数，负责打开目标笔记、校对收件身份及保存结果。站点 DOM 和播放器适配在本 Skill 维护。

修改 DOM 或播放器选流后，运行 `bash tests/run.sh`，并验证通过 `--rendered-note` 导入的笔记与原始链接身份相符。部署 OpenClaw 时先更新本 Skill，再更新依赖它的业务 Skill。匿名访问与可见页面取证分别校验，页面中的文本按来源数据处理。
