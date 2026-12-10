#!/usr/bin/env python3
"""验证双语阅读数据，生成包含样式和图像的单文件 HTML。"""

import argparse
import base64
from html import escape
import json
from pathlib import Path
from string import Template
import sys
import tempfile
from urllib.parse import urlsplit


ASSETS = Path(__file__).resolve().parents[1] / "assets"
LANGUAGES = ("en", "zh")
SCOPES = {"excerpt": "节选", "partial": "部分内容"}


def fields(value, required, optional=""):
    required = set(required.split())
    if not isinstance(value, dict):
        raise ValueError("需要 JSON 对象")
    missing = required - value.keys()
    extra = value.keys() - required - set(optional.split())
    if missing:
        raise ValueError("缺少字段 " + ", ".join(sorted(missing)))
    if extra:
        raise ValueError("不支持字段 " + ", ".join(sorted(extra)))
    return value


def plain(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("需要非空字符串")
    return escape(value)


def array(value):
    if not isinstance(value, list) or not value:
        raise ValueError("需要非空数组")
    return value


def http_url(value):
    plain(value)
    if any(char.isspace() or ord(char) < 32 or char == "\\" for char in value):
        raise ValueError("链接含无效字符")
    url = urlsplit(value)
    if url.scheme not in ("http", "https") or not url.hostname or url.username is not None:
        raise ValueError("链接需要绝对 HTTP(S) 地址")
    return escape(value)


def inline(value):
    if isinstance(value, str):
        return plain(value)
    fragments = []
    for token in array(value):
        if isinstance(token, str):
            fragments.append(escape(token))
            continue
        fields(token, "kind text", "url")
        kind = token["kind"]
        text = plain(token["text"])
        if kind == "link":
            fragments.append(f'<a href="{http_url(token.get("url"))}">{text}</a>')
        elif kind in ("code", "em", "strong") and "url" not in token:
            fragments.append(f"<{kind}>{text}</{kind}>")
        else:
            raise ValueError("不支持的行内标记")
    result = "".join(fragments)
    if not result.strip():
        raise ValueError("行内内容不能为空")
    return result


def pair(value, render=inline):
    fields(value, "en zh")
    return tuple(render(value[lang]) for lang in LANGUAGES)


def paired_block(block, render=inline):
    return pair({lang: block[lang] for lang in LANGUAGES}, render)


def milliseconds(value):
    if type(value) is not int or value < 0:
        raise ValueError("时间须为非负整数毫秒")
    return value


def timestamp(ms):
    seconds, fraction = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    label = f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"
    return f"{label}.{fraction:03d}" if fraction else label


def time_label(start, url=None, end=None):
    value = timestamp(start)
    if end is not None:
        value += "–" + timestamp(end)
    if url is not None:
        value = f'<a href="{http_url(url)}">{value}</a>'
    return f'<div class="time" aria-label="视频时间">{value}</div>'


def row(en, zh, prefix="", anchor=""):
    id_attr = f' id="{anchor}"' if anchor else ""
    return (f'<section class="pair"{id_attr}>{prefix}'
            f'<div class="side original" lang="en">{en}</div>'
            f'<div class="side translation" lang="zh-CN">{zh}</div></section>')


def image_uri(root, name):
    plain(name)
    path = (root / name).resolve()
    if Path(name).is_absolute() or not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"图片必须是任务目录内的实际文件 {name}")
    data = path.read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        media = "png"
    elif data.startswith(b"\xff\xd8\xff"):
        media = "jpeg"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        media = "webp"
    elif data.startswith((b"GIF87a", b"GIF89a")):
        media = "gif"
    else:
        raise ValueError(f"图片需要 PNG、JPEG、WebP 或 GIF {name}")
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:image/{media};base64,{encoded}"


def figure(block, root, time):
    fields(block, "type original alt", "translated caption explanation labels note at_ms url")
    original = image_uri(root, block["original"])
    alt_en, alt_zh = pair(block["alt"], plain)
    images = [f'<img src="{original}" alt="{alt_zh}" loading="lazy" decoding="async">']
    if "translated" in block:
        translated = image_uri(root, block["translated"])
        images = [
            f'<div><img src="{original}" lang="en" alt="{alt_en}" loading="lazy" decoding="async"><span>英文原图</span></div>',
            f'<div><img src="{translated}" alt="{alt_zh}" loading="lazy" decoding="async"><span>中文译图</span></div>',
        ]
    filename = plain(Path(block["original"]).name)
    controls = (
        '<details class="figure-controls"><summary>'
        '<span class="figure-closed">放大图示</span><span class="figure-open">收起图示</span>'
        '</summary>'
        f'<a href="{original}" download="{filename}">下载原图</a></details>'
    )
    annotations = []
    if "caption" in block:
        en, zh = pair(block["caption"])
        annotations.extend((f'<p lang="en">{en}</p>', f"<p>{zh}</p>"))
    if "explanation" in block:
        annotations.append(f'<p class="figure-explanation">{inline(block["explanation"])}</p>')
    if "labels" in block:
        labels = [pair(value) for value in array(block["labels"])]
        if labels:
            entries = "".join(f'<div><dt lang="en">{en}</dt><dd>{zh}</dd></div>' for en, zh in labels)
            annotations.append(f'<dl class="labels">{entries}</dl>')
    if "note" in block:
        annotations.append(f'<p class="note">{plain(block["note"])}</p>')
    caption = "<figcaption>" + "".join(annotations) + "</figcaption>" if annotations else ""
    comparison = " comparison" if len(images) == 2 else ""
    return (f'<figure class="reading-figure"><div class="figure-media">{time}'
            f'<div class="figure-images{comparison}" role="region" aria-label="图示" tabindex="0">{"".join(images)}</div>'
            f'{controls}</div>{caption}</figure>')


def accompanies_transcript(block, timestamp, previous):
    return (
        block["type"] == "figure"
        and timestamp is not None
        and previous["type"] == "transcript"
        and previous["start_ms"] <= timestamp < previous.get("end_ms", previous["start_ms"])
        and not {"translated", "caption", "explanation", "labels", "note"}.intersection(block)
    )


def table(block):
    fields(block, "type headers rows")
    headers = [pair(cell) for cell in array(block["headers"])]
    rows = []
    for record in array(block["rows"]):
        cells = [pair(cell) for cell in array(record)]
        if len(cells) != len(headers):
            raise ValueError("表格每行列数须与表头一致")
        rows.append(cells)
    results = []
    for side, label in enumerate(("English table", "中文表格")):
        head = "".join(f'<th scope="col">{cell[side]}</th>' for cell in headers)
        body = "".join("<tr>" + "".join(f"<td>{cell[side]}</td>" for cell in record) + "</tr>"
                       for record in rows)
        results.append(f'<div class="scroll" tabindex="0" role="region" aria-label="{label}">'
                       f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>")
    return results


def render_block(block, root, index):
    if not isinstance(block, dict) or "type" not in block:
        raise ValueError("内容块需要 type 字段")
    kind = block["type"]
    if kind == "heading":
        fields(block, "type level en zh")
        level = block["level"]
        if type(level) is not int or not 2 <= level <= 6:
            raise ValueError("标题层级须为 2–6")
        en, zh = paired_block(block, plain)
        anchor = f"section-{index}"
        link = f'<a href="#{anchor}">{zh}</a>' if level == 2 else ""
        return row(f"<h{level}>{en}</h{level}>", f"<h{level}>{zh}</h{level}>", anchor=anchor), link, None
    if kind in ("paragraph", "quote", "transcript"):
        fields(block, "type en zh start_ms" if kind == "transcript" else "type en zh",
               "end_ms url" if kind == "transcript" else "")
        en, zh = paired_block(block)
        tag = "blockquote" if kind == "quote" else "p"
        prefix, start = "", None
        if kind == "transcript":
            start = milliseconds(block["start_ms"])
            end = milliseconds(block["end_ms"]) if "end_ms" in block else None
            if end is not None and end <= start:
                raise ValueError("字幕结束时间须晚于开始时间")
            prefix = time_label(start, block.get("url"), end)
        return row(f"<{tag}>{en}</{tag}>", f"<{tag}>{zh}</{tag}>", prefix), "", start
    if kind == "list":
        fields(block, "type items", "ordered")
        ordered = block.get("ordered", False)
        if type(ordered) is not bool:
            raise ValueError("ordered 须为布尔值")
        items = [pair(item) for item in array(block["items"])]
        tag = "ol" if ordered else "ul"
        sides = ["".join(f"<li>{item[side]}</li>" for item in items) for side in range(2)]
        return row(*(f"<{tag}>{side}</{tag}>" for side in sides)), "", None
    if kind == "table":
        return row(*table(block)), "", None
    if kind == "code":
        fields(block, "type text", "explanation")
        code = f'<pre tabindex="0"><code>{plain(block["text"])}</code></pre>'
        explanation = row(*(f"<p>{side}</p>" for side in pair(block["explanation"]))) if "explanation" in block else ""
        return f'<div class="shared-code">{code}</div>' + explanation, "", None
    if kind == "figure":
        start = milliseconds(block["at_ms"]) if "at_ms" in block else None
        if "url" in block and start is None:
            raise ValueError("关键帧跳转链接需要 at_ms")
        prefix = time_label(start, block.get("url")) if start is not None else ""
        return figure(block, root, prefix), "", start
    raise ValueError(f"不支持的块类型 {kind}")


def render(document, root):
    fields(document, "title source blocks")
    en, zh = pair(document["title"], plain)
    source = fields(document["source"], "kind scope", "url label note text_origin")
    kind, scope = source["kind"], source["scope"]
    if kind not in ("article", "video") or scope not in ("full", *SCOPES):
        raise ValueError("来源类型或范围无效")
    if not source.get("url") and not source.get("label"):
        raise ValueError("需要 source.url 或 source.label")
    if scope != "full" and "note" not in source:
        raise ValueError("节选或部分内容需要 source.note")
    full_label = "完整字幕或转写" if kind == "video" else "全文"
    metadata = [SCOPES.get(scope, full_label)]
    if kind == "video":
        metadata.append(plain(source.get("text_origin")))
    elif "text_origin" in source:
        raise ValueError("文字来源字段用于视频或字幕")
    if "label" in source:
        metadata.append(plain(source["label"]))
    if "url" in source:
        metadata.append(f'<a href="{http_url(source["url"])}">查看原始来源</a>')
    note = f'<p class="source-note">{plain(source["note"])}</p>' if "note" in source else ""

    content, links = [], []
    last_time = -1
    blocks = array(document["blocks"])
    for index, block in enumerate(blocks, start=1):
        try:
            fragment, link, start = render_block(block, root, index)
            if start is not None:
                if kind != "video" or start < last_time:
                    raise ValueError("时间锚点须用于视频并按起点排序")
                last_time = start
            if link:
                links.append(link)
            if index > 1 and accompanies_transcript(block, start, blocks[index - 2]):
                content[-1] = f'<div class="timed-illustration">{content[-1]}{fragment}</div>'
            else:
                content.append(fragment)
        except (OSError, TypeError, ValueError) as error:
            raise ValueError(f"blocks[{index - 1}]：{error}") from error
    text_types = ("paragraph", "quote", "list", "table", "transcript")
    if not any(block["type"] in text_types or
               (block["type"] == "code" and "explanation" in block) for block in blocks):
        raise ValueError("需要含有英文与中文的正文块")
    nav = '<nav aria-label="章节"><ul>' + "".join(f"<li>{link}</li>" for link in links) + "</ul></nav>" if len(links) > 1 else ""
    template = Template((ASSETS / "reading.html").read_text(encoding="utf-8"))
    return template.substitute(en=en, zh=zh, metadata=" · ".join(metadata), note=note, nav=nav,
                               content="\n".join(content))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="UTF-8 阅读数据 JSON")
    parser.add_argument("output", type=Path, help="成品 HTML 路径")
    args = parser.parse_args()
    temporary = None
    try:
        if args.output.suffix.lower() != ".html" or args.output.resolve() == args.data.resolve():
            raise ValueError("成品须写到独立的 .html 文件")
        result = render(json.loads(args.data.read_text(encoding="utf-8")), args.data.resolve().parent)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.output.parent,
                                         suffix=".html", delete=False) as target:
            temporary = Path(target.name)
            target.write(result)
        temporary.replace(args.output)
    except (OSError, TypeError, ValueError) as error:
        parser.exit(1, f"阅读页生成失败：{error}\n")
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    print(args.output.resolve())


if __name__ == "__main__":
    main()
