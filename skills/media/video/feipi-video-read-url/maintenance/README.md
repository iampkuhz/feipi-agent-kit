# 维护入口

- `SKILL.md` 负责视频与本地音频任务入口及转写策略；`references/omlx-asr.md` 维护 LiteLLM 转写端点、默认地址、认证与 oMLX 上游模型约定。
- `scripts/lib/transcription_audio.py` 负责集成取证的转写中间音频。验证抽帧前已清理、失败与中断兜底、原件和独立音频下载保护。
- `scripts/lib/omlx_transcribe.py` 是站点与本地媒体共用的 HTTP 转写客户端。
- `agents/openai.yaml` 保存分发版本与触发提示。端口或转写行为变化时同步检查入口、参考文档、客户端和工作台 oMLX 服务配置。
- `references/youtube-authorization.md` 维护 CLI 登录诊断、宿主授权交互和续跑契约。验证要覆盖已有画面证据的复用、错误来源拒绝和临时 Cookie 清理。双语阅读 Skill 按同一契约恢复。

`scripts/opencli_media.py` 负责只读查询和显式下载，`scripts/lib/opencli_bridge.py` 维护两个 Skill 共用的能力与登录诊断。运行 `python3 tests/test_opencli.py` 和笔记 Skill 的 `bash tests/run.sh`。

B 站集成取证用 `python3 tests/test_content_extraction.py` 检查独立音轨选择、按需画面换流、访问拒绝和限流停止。实测要分别核对视频标识和分集、字幕或转写时间范围、关键帧以及中间音频清理。禁止用合流视频补音轨。
