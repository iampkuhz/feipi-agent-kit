#!/usr/bin/env python3
"""筛查一个 Markdown 文件中的重复句，输出定位和相似度供语义复核。"""

import argparse
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import re
import sys
import unicodedata


FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
LIST = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?")
TABLE_RULE = re.compile(r"[|:\s-]+$")
INLINE = re.compile(r"(`+)(.+?)\1|(?<!\!)\[([^\]]+)\]\([^)]*\)")
END = re.compile(r"[。！？!?；;]+|\.+(?=\s|$)")
ABBREVIATION = re.compile(r"(?:\b(?:e\.g|i\.e|etc|vs|Mr|Ms|Dr)|\b[A-Z])\.$", re.I)
HAN = r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]"
UNIT = re.compile(rf"{HAN}|(?:(?!{HAN})[^\W_])+")
RULE_CUES = {
    "read_only_boundary": (
        re.compile(r"只读|(?:仅|只|限于|只到).{0,12}(?:复盘|审计|分析|评估|调查|讨论|规划)|"
                   r"无(?:写入|写回|修改|执行)权|\bread[- ]only\b|\b(?:audit|review|analysis|plan)[- ]only\b"),
        re.compile(r"停在|停于|止于|停下|暂停|不得|禁止|不(?:写|改|创建|推送|实施|执行)|"
                   r"(?:只|仅)?(?:交|回交|报告|给出|提供).{0,14}(?:提案|改法|建议|审计|计划)|"
                   r"\b(?:stop|no writes?|do not (?:write|edit|implement)|propos(?:e|al))\b"),
    ),
    "authorized_action": (
        re.compile(r"(?:已|须|需|先|仍|重新|再次|明确).{0,13}(?:授权|放行)|"
                   r"(?:经|获).{0,12}(?:授权|放行)|\b(?:after|once|only (?:if|when|with))\b.{0,40}"
                   r"\b(?:authoriz\w*|approv\w*|permission|consent)\b"),
        re.compile(r"创建|新建|写回|写入|改动|发布|推送|合入|治理|草案|"
                   r"\b(?:creat\w*|writ\w*|edit\w*|submit\w*|push\w*|merge\w*|governance)\b"),
    ),
}


@dataclass(frozen=True)
class Sentence:
    first_line: int
    last_line: int
    text: str
    kind: str


def prose_blocks(text):
    """Group physical lines that form one logical block, preserving line locations."""
    block = []
    fence = ""
    comment = False
    lines = text.splitlines()
    frontmatter = (len(lines) > 2 and lines[0].strip() == "---"
                   and re.match(r"^\w[\w-]*\s*:", lines[1])
                   and any(line.strip() in ("---", "...") for line in lines[2:]))
    description = False
    kind = "prose"
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if number == 1 and frontmatter:
            continue
        if frontmatter:
            if line in ("---", "..."):
                frontmatter = False
            elif re.match(r"description\s*:", raw):
                description = True
                value = raw.split(":", 1)[1].strip()
                if value and not re.fullmatch(r"[>|][+\-\d]*", value):
                    block.append((number, value.strip("\"'")))
                continue
            elif description and raw[:1].isspace():
                block.append((number, line))
                continue
            if block:
                yield "description", block
                block = []
            description = False
            continue

        quoted = line.startswith(">")
        line = re.sub(r"^(?:>\s*)+", "", line) if quoted else line
        next_kind = "quote" if quoted else "prose"
        marker = FENCE.match(line)
        if fence or marker:
            if block:
                yield kind, block
                block = []
            if fence:
                if marker and marker[1].startswith(fence) and not line[marker.end():].strip():
                    fence = ""
            else:
                fence = marker[1]
            continue

        if comment:
            if "-->" not in line:
                continue
            line = line.split("-->", 1)[1].strip()
            comment = False
        while "<!--" in line:
            before, after = line.split("<!--", 1)
            if "-->" not in after:
                line = before.rstrip()
                comment = True
                break
            line = before + after.split("-->", 1)[1]

        list_item = LIST.match(line)
        heading = re.match(r"^#{1,6}\s+", line)
        table = line.startswith("|")
        rule = re.fullmatch(r"(?:[-*_]\s*){3,}", line)
        if block and (not line or list_item or heading or table or rule or kind != next_kind):
            yield kind, block
            block = []
        kind = next_kind
        if not line or rule or heading:
            continue
        if table:
            if not TABLE_RULE.fullmatch(line):
                separators = [match.start() for match in re.finditer(r"(?<!\\)\|", mask_inline(line))]
                for left, right in zip(separators, [*separators[1:], len(line)]):
                    cell = line[left + 1:right]
                    if cell.strip():
                        yield "table", [(number, cell.strip())]
        else:
            block.append((number, line[list_item.end():] if list_item else line))
    if block:
        yield "description" if frontmatter else kind, block


def mask_inline(text):
    return INLINE.sub(lambda match: " " * len(match[0]), text)


def read_sentences(text):
    for kind, lines in prose_blocks(text):
        body = " ".join(line for _, line in lines)
        offsets = []
        start = 0
        for number, line in lines:
            offsets.append((start, start + len(line), number))
            start += len(line) + 1

        # Hide syntax that can contain a sentence terminator, keeping byte-independent offsets.
        masked = mask_inline(body)
        ends = []
        for match in END.finditer(masked):
            if match[0] == "." and ABBREVIATION.search(masked[:match.end()]):
                continue
            trailing = re.match(r"[」』’”）\])】]*", body[match.end():])[0]
            end = match.end() + len(trailing)
            if body[end:end + 2] in ("**", "__"):
                end += 2
            ends.append(end)
        start = 0
        for end in [*ends, len(body)]:
            fragment = body[start:end]
            if fragment.strip():
                first = start + len(fragment) - len(fragment.lstrip())
                last = start + len(fragment.rstrip()) - 1
                locations = [number for left, right, number in offsets if left <= last and first < right]
                yield Sentence(locations[0], locations[-1], fragment.strip(), kind)
            start = end


def comparable(text):
    visible = INLINE.sub(lambda match: match[2] or match[3], text)
    # Alternate matching modes share the same lexical units, including identifiers and CJK characters.
    return tuple(UNIT.findall(unicodedata.normalize("NFKC", visible).casefold()))


def similarity(left, right, left_words, right_words, left_pairs, right_pairs):
    if left == right:
        return "exact", 100
    shorter = min(len(left), len(right))
    if shorter < 7:
        return None
    shared = sum((left_words & right_words).values())
    if shared < 6 or 100 * shared < 56 * shorter:
        return None
    pair_score = 100 * sum((left_pairs & right_pairs).values()) // (shorter - 1)
    ordered = SequenceMatcher(None, left, right, autojunk=False)
    longest = ordered.find_longest_match(0, len(left), 0, len(right)).size
    if longest == shorter:
        return "contained", 100
    order_score = 100 * sum(match.size for match in ordered.get_matching_blocks()) // shorter
    overlap = 100 * shared // shorter
    if order_score >= 65 or pair_score >= 46 or (overlap >= 76 and longest >= 3):
        return "similar", max(order_score, pair_score, overlap)
    return None


def group_rule_cues(sentences):
    groups = {name: [] for name in RULE_CUES}
    for sentence in sentences:
        text = unicodedata.normalize("NFKC", sentence["text"]).casefold()
        for name, (condition, action) in RULE_CUES.items():
            if condition.search(text) and action.search(text):
                groups[name].append(sentence)
    return [{"cue": name, "sentences": matches} for name, matches in groups.items() if len(matches) >= 2]


def report(raw):
    entries = []
    for sentence in read_sentences(raw.decode("utf-8-sig")):
        units = comparable(sentence.text)
        label = re.fullmatch(r"\*\*[^*]+\*\*|__[^_]+__", sentence.text) and len(units) < 7
        if len(units) >= 3 and not label:
            item = {"id": len(entries) + 1, **vars(sentence)}
            entries.append((item, units, Counter(units), Counter(zip(units, units[1:]))))

    pairs = []
    for (a, au, aw, ap), (b, bu, bw, bp) in combinations(entries, 2):
        result = similarity(au, bu, aw, bw, ap, bp)
        if result:
            relation, score = result
            pairs.append({"relation": relation, "score": score, "left": a, "right": b})
    pairs.sort(key=lambda pair: (-pair["score"], pair["left"]["id"], pair["right"]["id"]))
    return {"check": "sentence-repeats", "input_sha256": sha256(raw).hexdigest(),
            "scanner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
            "sentence_count": len(entries), "pairs": pairs,
            "rule_groups": group_rule_cues(item for item, _, _, _ in entries)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="一个 UTF-8 Markdown 文件")
    args = parser.parse_args()
    try:
        print(json.dumps(report(args.file.read_bytes()), ensure_ascii=False, indent=2))
    except (OSError, UnicodeError) as error:
        parser.exit(1, f"[FAIL] {error}\n")


if __name__ == "__main__":
    main()
