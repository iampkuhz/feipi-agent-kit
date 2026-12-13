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
- 视频的 `time_precision?` 可填 `cue`、`audio_chunk` 或 `untimed`，分别用于字幕时标、音频块转写和无时标的外置稿件。只有块级时标的转写填 `audio_chunk`，页面会显示精度。
- `blocks` 按原文或视频顺序排列。至少有一个包含原文和译文的实质文字块。分批翻译时最后合成一个文档，核对开头、中间和结尾。
- `source_snapshot?` 用相对路径指向任务目录内独立提取的源段 JSON。`sections?`、`guide?`、`background?` 用于阅读导航和就近说明，见下文。

## 内容块

| `type` | 其余字段 |
| --- | --- |
| `heading` | `level` 为 2–6，`en` 和 `zh` 是标题文本。文章未给显式目录时，使用原文最高层的标题生成章节导航。 |
| `paragraph`、`quote` | `en`、`zh`，可用行内内容。脚注译文可作为就近段落。 |
| `list` | `ordered?`（布尔值，默认 false），`items` 为原译对列表，每项有 `en`、`zh`，可用行内内容。源文的多级列表按语义拆成相邻列表。 |
| `table` | `headers` 为原译对列表，`rows` 为行列表，每行与表头列数一致。单元格都是含 `en`、`zh` 的对象，可用行内内容。 |
| `code` | `text` 为原样代码或公式，也可存需原样展示的多行文本。`explanation?` 是有 `en`、`zh` 的可选原译说明。 |
| `transcript` | `en`、`zh`，可用行内内容。 `start_ms`、`end_ms?` 为原始起止毫秒数。可用 `url?` 提供已核实的时间跳转。 |
| `figure` | `original` 是相对 JSON 目录的原图路径。`alt` 为原译对（纯字符串），`caption?` 为来源图注的原译对。`explanation?` 为中文图解，`labels?` 为精选图内标签的原译对列表。图注、图解和标签可用行内内容。`note?` 为中文缺口说明。`translated?` 接受任务目录下经核验的独立译图。视频帧用 `at_ms?`，可用 `url?` 提供已核实的时间跳转。 |

行内内容可以是非空字符串，也可以是包含普通字符串和标记对象的数组。例如 `["Read ", {"kind":"link","text":"the manual","url":"https://example.com/manual"}, " and run ", {"kind":"code","text":"make"}]`。标记对象可用 `link`、`code`、`strong`、`em`。链接只用于点击回查。

## 源段快照和覆盖

1. 翻译前从可读原件建立 `source.json`。顶层是有序数组，每项如 `{"id":"p1","text":"One engine drove several machines."}`。保留正文、标题、图注、列表、表格、代码等原有单元的原文。长段必须拆开时先在这里拆。列表按项、表格按表头和各行从左向右用空格连接，代码保留原始空白。字幕项再加实际 `start_ms` 和已有的 `end_ms`。
2. 在 `reading.json` 写 `"source_snapshot":"source.json"`，在每个含原文的块写 `source_ids`（如 `["p1"]`）。合并连续字幕或相邻原句时按源顺序列出所有 ID。无源图注的图片和单独选取的视频帧可以省略。ID 用英文字母、数字、`-`、`_`，以字母或数字开头，在各自列表中唯一。
3. 渲染核对源段是否遗漏、重复、失序，原文与时标是否一致。文本比对统一空白，代码逐字比对。覆盖有缺口时，原报 `full` 的页面会显示「部分内容」并列出问题。`partial` 和 `excerpt` 保留已声明的范围。旧数据可直接渲染，原报 `full` 且没有源段快照时显示「完整性待核对」。
4. 快照需要与实际取得的原件独立核对。渲染器的覆盖数字说明已取得的源段对齐情况。校对译文、图像、链接目标和来源本身是否截断，由制作者逐项核对。

## 目录、导读与背景

给要跳转的块填写稳定的 `id`，例如 `"id":"orbit"`。`target` 引用该 `id`。目录按原文顺序编写，无标题长文、无章节视频用中文主题名称。视频主题指向该主题首个字幕块，显示其实际起点。旧字幕数据可直接按时标跳转。`url` 仅传已核实可按时间播放的来源链接，页面将其标为「原视频播放」。

源段快照检出漏段时，页面保留可读正文和覆盖回执，省略指向不存在块的目录条目、导读链接和背景说明。目录无可用条目时，用剩余的原标题或字幕时标生成入口。

```json
{
  "sections": [{"target":"orbit","label":"轨道为何倾斜"}],
  "guide": {"summary":"轨道倾角会改变影子落点。", "points":[{"target":"orbit","label":"倾角与落点"}]},
  "background": [{
    "target":"orbit", "term":"黄道面", "kind":"fact", "note":"地球绕太阳运行的轨道所在的平面。",
    "sources":[{"label":"NASA Science", "url":"https://science.nasa.gov/eclipses/geometry/",
                "relation":"给出月球轨道与黄道面的几何关系。"}]
  }]
}
```

- `guide.summary` 和 `background.note` 支持行内内容。`guide.points` 可省略。目录、导读和术语索引的链接指向原译块，背景说明在对应块后默认折叠，展开后可返回原段。
- `background.kind` 为 `author`（作者原话）、`fact`（补充事实）、`view`（第三方观点）或 `unverified`（待核实）。前三种提供至少一个 `sources` 条目，每项写 `label`、`url` 和该来源与原段的 `relation`。无可靠来源时可省略说明，或用 `unverified` 并说明待核实的点。关闭背景时省略 `background`。补查一处只改相应条目并复用原稿及素材。

## 分段与配图

- 文章保留自然段。长段可在完整句结束、论点或例子转折处拆成相邻原译对。常见对照块以 2–4 句或 40–85 个英文词为起点。中文按原意翻译。链接、列表、引语、代码和公式的结构随原文保留。
- 视频按完整意思合并连续字幕，常见一组约 15–35 秒。中途换题可以拆组，只用可靠的源时标；只有转写块时标时保留其精度。字幕段和帧按实际起点排序。没有图注或译注的帧紧跟对应字幕，且帧时码落在该段起止之间时，宽屏会把帧放在正文旁，窄屏放在该段下方。
- 配图默认只写 `original`。保留已有来源图注。`explanation` 可用一两句指出阅读路径、关键关系或图中独有的信息。通常选 0–3 个看图必须定位的标签，保留对应英文。正文、字幕或图注已说明的内容可省去补充。没有补充信息时省略图解和标签。
- 图片使用有效的 PNG、JPEG、WebP 或 GIF 文件，路径保持在 JSON 所在目录内。原图内嵌在单文件中，宽屏图文左右排，窄屏上下排。图片按原比例预览，可在页内放大并下载原图。大图超出图框时可在框内滚动。提供 `translated` 时同时呈现原图和译图。
