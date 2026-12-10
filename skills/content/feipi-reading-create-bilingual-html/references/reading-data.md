# 阅读页数据

使用 UTF-8 JSON。日常工作只改内容数据。渲染器管理字号、列宽、手机布局、打印和离线图片。页面从字段结构生成，字段值不得含用于排版的 HTML。所有带 `?` 的字段可省略，其他字段必须提供。

## 页面

```json
{
  "title": {"en": "The engine and the motor", "zh": "蒸汽机与电动机"},
  "source": {"kind": "article", "url": "https://example.com/article", "scope": "full"},
  "blocks": [
    {"type": "heading", "level": 2, "en": "Before the motor", "zh": "引入电动机之前"},
    {"type": "paragraph", "en": "One engine drove several machines.", "zh": "一台蒸汽机带动多台机器。"}
  ]
}
```

- `title` 是英文标题和中文标题，值为非空字符串。
- `source` 可填 `url?`、`label?`（作者、媒体或可辨识的本地文件名）及 `note?`。链接仅用绝对 HTTP(S) 地址。至少有 `url` 或 `label`。
- `source.kind` 为 `article` 或 `video`（含音频、外置字幕）。`scope` 为 `full`（已核对可读正文或整份可靠字幕）、`excerpt`（用户选段）或 `partial`（实际来源有缺口）。后两者必须在 `note` 说明范围或缺口。视频必须填 `text_origin`（实际文字来源），使用 ASR 时在 `note` 说明精度与局限。图像缺口也在 `note` 中说明。
- `blocks` 按原文或视频顺序排列。至少有一个包含原文和译文的实质文字块。分批翻译时最后合成一个文档，核对开头、中间和结尾。

## 内容块

| `type` | 其余字段 |
| --- | --- |
| `heading` | `level` 为 2–6，`en` 和 `zh` 是标题文本。二级标题多于一个时自动生成章节导航。 |
| `paragraph`、`quote` | `en`、`zh`，可用行内内容。脚注译文可作为就近段落。 |
| `list` | `ordered?`（布尔值，默认 false），`items` 为原译对列表，每项有 `en`、`zh`，可用行内内容。源文的多级列表按语义拆成相邻列表。 |
| `table` | `headers` 为原译对列表，`rows` 为行列表，每行与表头列数一致。单元格都是含 `en`、`zh` 的对象，可用行内内容。 |
| `code` | `text` 为原样代码或公式，也可存需原样展示的多行文本。`explanation?` 是有 `en`、`zh` 的可选原译说明。 |
| `transcript` | `en`、`zh`，可用行内内容。 `start_ms`、`end_ms?` 为原始起止毫秒数。可用 `url?` 提供已核实的时间跳转。 |
| `figure` | `original`、`translated?` 是相对 JSON 目录的图片路径。`alt` 为原译对（纯字符串），`caption?` 为原译图注，可用行内内容。`labels?` 是图内文字原译对列表，可用行内内容。`note?` 为中文缺口或译图失败说明。视频帧用 `at_ms?`，可用 `url?` 提供已核实的时间跳转。 |

行内内容可以是非空字符串，也可以是包含普通字符串和标记对象的数组。例如 `["Read ", {"kind":"link","text":"the manual","url":"https://example.com/manual"}, " and run ", {"kind":"code","text":"make"}]`。标记对象可用 `link`、`code`、`strong`、`em`。链接只用于点击回查。

图片使用有效的 PNG、JPEG、WebP 或 GIF 文件，会内嵌到 HTML。省略译图时两列显示同一原图，中文列展示译注（如有）。使用译图时两侧同时保留原件和译图，标签也可以补充列出。图片路径保持在 JSON 所在目录内。视频段落和帧按起点时间排序。优先把帧放在与它相邻的字幕段。
