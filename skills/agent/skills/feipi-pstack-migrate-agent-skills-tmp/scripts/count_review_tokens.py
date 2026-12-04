# /// script
# requires-python = ">=3.10,<3.15"
# dependencies = ["tiktoken==0.12.0"]
# ///
"""Count tokens in the frozen source spans used by a bilingual review."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from kit_governance import load_governance_scripts

load_governance_scripts()

from count_tokens import load_tokenizer, token_delta, tokenizer_metadata


def compare(english, chinese):
    return {
        "english": english,
        "chinese": chinese,
        **token_delta(english, chinese),
    }


def count_review(english, chinese, groups, tokenizer):
    texts = {"english": english, "chinese": chinese}
    lines = {side: text.splitlines(keepends=True) for side, text in texts.items()}
    intervals = {side: [] for side in texts}
    counts = []
    titles = set()
    for group in groups:
        name = group["title"]
        if not isinstance(name, str) or not name.strip() or name in titles:
            raise ValueError("计量组标题须非空且唯一")
        titles.add(name)
        spans = {side: group[side] for side in texts}
        if all(span is None for span in spans.values()):
            raise ValueError(f"{name} 没有可比较的英文或中文")
        group_tokens = {}
        for side, span in spans.items():
            if span is None:
                group_tokens[side] = 0
                continue
            start, end = span
            if type(start) is not int or type(end) is not int or not (
                1 <= start <= end <= len(lines[side])
            ):
                raise ValueError(f"{name} 的 {side} 行号有重叠、遗漏或越界：{span}")
            chunk = "".join(lines[side][start - 1:end])
            group_tokens[side] = len(tokenizer.encode_ordinary(chunk))
            intervals[side].append((start, end))
        counts.append({
            "title": name,
            "english_lines": spans["english"],
            "chinese_lines": spans["chinese"],
            **compare(**group_tokens),
        })
    for side, spans in intervals.items():
        next_line = 1
        for start, end in sorted(spans):
            if start != next_line:
                raise ValueError(f"{side} 行号有重叠或遗漏，从第 {next_line} 行起")
            next_line = end + 1
        if next_line != len(lines[side]) + 1:
            raise ValueError(f"{side} 未完整覆盖全文，从第 {next_line} 行起尚未计入")
    return {
        **tokenizer_metadata(tokenizer),
        "input_sha256": {
            "original": sha256(english.encode("utf-8")).hexdigest(),
            "candidate": sha256(chinese.encode("utf-8")).hexdigest(),
        },
        "total": compare(*(len(tokenizer.encode_ordinary(text)) for text in texts.values())),
        "groups": counts,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("english", type=Path, help="固定英文 Markdown 源文件")
    parser.add_argument("chinese", type=Path, help="对应中文候选 Markdown 源文件")
    parser.add_argument("plan", type=Path, help="含 english/chinese 行号范围的分组 JSON")
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        tokenizer = load_tokenizer()
        result = count_review(
            args.english.read_bytes().decode("utf-8"),
            args.chinese.read_bytes().decode("utf-8"),
            plan["groups"],
            tokenizer,
        )
        if "shorter" in plan:
            path = (args.plan.parent / plan["shorter"]).resolve(strict=True)
            data = path.read_bytes()
            result["shorter"] = {
                "path": str(path), "sha256": sha256(data).hexdigest(),
                "tokens": len(tokenizer.encode_ordinary(data.decode("utf-8"))),
            }
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
