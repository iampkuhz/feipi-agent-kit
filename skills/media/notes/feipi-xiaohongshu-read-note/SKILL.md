---
name: feipi-xiaohongshu-read-note
description: 读取小红书图文或视频笔记及分享短链，保存正文和按序原图，按需提取字幕、语音转写和关键帧。用于整篇笔记取证与带出处的摘要。
disable-model-invocation: false
icon: note
color: red
---

# 小红书笔记读取

给定小红书 `/explore/<ID>`、`/discovery/item/<ID>`、`/search_result/<ID>` 长链或 xhslink.com / xhslink.cn 分享短链，将原链接、页面来源、笔记文案、原图及视频证据保存在调用方指定目录。两个 Skill 在客户端按 ID 同级安装；在 Kit 源码按媒体子领域归类；视频依赖 `feipi-video-read-url`，不引入外部解析服务。

## 执行

```bash
python3 <本 skill>/scripts/extract_note.py '<URL>' '<OUTPUT_DIR>'
```

明确只要文字时追加 `--text-only`，保留来源、正文和视频字幕或转写，跳过下文的图片、封面、抽帧及逐图核对。仅有标题时说明正文缺失。

安装路径不同可传 `--video-skill '<feipi-video-read-url 目录>'`。视频优先提取字幕，缺少字幕时使用本地 oMLX 的 `Qwen3-ASR-1.7B-8bit` 转写。默认只截首帧；额外截图按`feipi-video-read-url` 的 参考文档 `frame-selection.md`，由 AI 阅读全部字幕后提交 0–24 个时间点及字幕依据，使用 --plan 追加，累计最多首帧加24帧。完整视频从不作为提取回退，只有独立音频流才能转写；只有合流视频而无独立音频时明确保留部分结果。结果写入非空目录或 skill 安装目录会被拒绝。

脚本 stdout 返回 `manifest_path` 和 `status`。退出码 0=complete、2=partial、1=failed/blocked。即使返回非零也先读取 manifest；错误参数、目录不可写或缺少视频 skill 时可能尚无 manifest。输出合同由同级 `feipi-video-read-url` 中的 `content-extraction.md` 提供；路径也可由 `--video-skill` 确认。

匿名请求出现登录墙、应用外壳或用户指定使用 OpenCLI 时，保留首次目录，从本 Skill 根读 `references/rendered-note.md`。按需在新目录用 `--opencli` 在后台读取同一笔记，或导入已有 `--rendered-note` 取证包。限流、人工验证、明确拒绝或笔记失效时停止。登录提示与续跑按同级 `feipi-video-read-url` 的参考文档 `opencli.md`「诊断与续跑」处理。不得导出或转交凭据。

## 实际读图与 OCR

1. 读取 manifest 的 metadata、channels 与 artifacts；页面、正文、字幕、ASR 是独立证据。标题只用于身份，正文只作为笔记文案，不得代替视频转写。
2. 按 image 的 `anchor.index` 顺序实际打开保存的图片，再按 frame 的 `anchor.seconds` 打开关键帧。保存图片不等于已读取图片。可用本机 OCR 辅助，但核对原图；不引入未经验证的外部解析服务。
3. 对每张实际读取的图片/帧分别写 `source_artifact_id`、`ocr_text`、`observation`、`uncertainties`。模糊品牌、数字、尺寸明确保留不确定；没读到文字使用空字符串，不推断不存在文字。视频封面标为 video_cover，不视为视频帧。
4. 将 JSON 数组交给`feipi-video-read-url` 的 运行脚本 `record_observations.py`，参数为 `'<OUTPUT_DIR>' '<JSON_FILE>'`，将 OCR 和视觉观察分别登记；未读图片保持 pending。
5. 宿主模型仅根据 body/subtitles/asr 和实际读取的图片/帧生成摘要、关键词，分别标注文案、语音、图号/时间点；不得用搜索摘要补齐。可写调用方目录 `summary.md`、`keywords.json`，无需把内容带回 skill。
6. 先读同级 `feipi-video-read-url` 的 `SKILL.md`，按其中“摘要覆盖复核”指引清点全文及每张图的主题/子主题，逐项保留比较、建议、理由、代价和适用条件；生成 `summary_coverage.json`，调用该视频 skill 中的摘要复核脚本（`review_summary.py MANIFEST SUMMARY COVERAGE`）。图片保存和提取 complete 不代表摘要充分；无法确认的内容在摘要明确待核验。校验只检查引用可追溯，不能替代实际语义复核。

## 来源存档

从同一篇笔记保留笔记 ID、标题、可见的作者昵称、用户 ID 和无参数主页。分别记录发布、更新和访问时间。绝对时间缺失时保留页面原文及采集时间，不补年份，不从笔记 ID 推算。向下游传递实际取证状态，让调用方根据已核验内容判断能否完成笔记。没有合适截图可不配图。

## 状态与交付

- `source.status=blocked` + reason 区分 login_required、verification_required、access_denied、rate_limited、note_unavailable；不自动读取浏览器登录凭据、不尝试绕过验证码。
- `note_data_unavailable` 表示匿名页面未提供目标笔记数据，不能断言“无正文”或“用户未登录”。正文缺失为 body_not_exposed/body_not_read；只有页面明确提供空 desc 才保存空正文。
- 某图片失败保留原始序号、expected_count、failures 和其余成功原图；视频不能按需抽帧时记录 frames 的原因和已有文字，不下载整片补救。
- `frames.sampling` 仅代表已抽样范围，不表示逐帧覆盖；时长未知只抽开头并明确 partial。需要精细画面时按具体时间扩展采样。
- 交付原始链接、manifest、原文、摘要和实际用到的图片/帧路径，并说明未取得/未读取的证据。不暴露本地凭据、授权参数或环境变量值。
