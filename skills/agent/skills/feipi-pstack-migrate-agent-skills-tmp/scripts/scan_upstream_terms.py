#!/usr/bin/env python3
"""Index fixed Git objects and report possible references in a local source file."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from typing import NamedTuple


class Entry(NamedTuple):
    label: str
    kind: str
    path: str
    line: int


WORD = re.compile(r"[^\W_]+")
ALIAS_SEPARATOR = re.compile(r"[\s_\-‐‑‒–—]+")
HEADLINE = re.compile(r" {0,3}#{1,6}[ \t]+(.+?)\s*#*\s*$")
FENCE = re.compile(r" {0,3}(\x60{3,}|~{3,})(.*)")
NAME = re.compile(r"""name:\s*['"]?([\w.-]+)['"]?\s*(?:#.*)?$""")
HOST_MARKER = re.compile(
    r"\x60(/[A-Za-z][\w-]*|(?:claude|gemini|gpt|codex|composer)-[\w.-]+)\x60"
)
MARKED = re.compile(r"\x60+([^\x60]+)\x60+|\*\*([^*]+)\*\*|\[([^\]]+)\]\(([^)]+)\)")
PATH_FORM = re.compile(r"(?<![\w.-])(?:[\w.-]+/)*[\w-][\w.-]*\.[a-zA-Z]\w*(?![\w.-])")
FILE_ROLES = {
    "agents": "agent",
    "commands": "command",
    "rules": "rule",
    "playbooks": "playbook",
    "references": "reference",
    "scripts": "script",
}


def git(repository, *args, input=None):
    return subprocess.run(
        ["git", "-C", str(repository), *args], input=input, check=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ).stdout


def tree(repository, revision):
    requests = []
    for record in git(repository, "ls-tree", "-rz", revision).split(b"\0"):
        if not record:
            continue
        attributes, path = record.split(b"\t", 1)
        mode, kind, object_id = attributes.split()
        if kind == b"blob":
            requests.append((path.decode("utf-8"), mode, object_id))
    response = git(
        repository, "cat-file", "--batch",
        input=b"".join(object_id + b"\n" for _, _, object_id in requests),
    )
    offset = 0
    for path, mode, object_id in requests:
        header_end = response.index(b"\n", offset)
        actual_id, kind, size = response[offset:header_end].split()
        if actual_id != object_id or kind != b"blob":
            raise ValueError(f"unexpected Git object for {path}")
        data_end = header_end + 1 + int(size)
        yield PurePosixPath(path), mode, response[header_end + 1:data_end]
        offset = data_end + 1


def document_entries(path, lines, role):
    path_text = path.as_posix()
    header_end = 0
    if lines and lines[0].strip() == "---":
        header_end = next((n for n, line in enumerate(lines[1:], 1)
                           if line.strip() in {"---", "..."}), 0)
    if role in {"skill-directory", "agent", "command", "rule"}:
        for number, line in enumerate(lines[1:header_end], 2):
            if match := NAME.fullmatch(line):
                name = match[1]
                kind = "skill-id" if role == "skill-directory" else f"{role}-name"
                yield Entry(name, kind, path_text, number)
                if kind == "skill-id" and name.startswith("principle-"):
                    yield Entry(name.removeprefix("principle-"), "skill-short", path_text, number)
                break
    fence = ""
    seen_markers = set()
    body_start = header_end + 1 if header_end else 0
    for number, line in enumerate(lines[body_start:], body_start + 1):
        if match := FENCE.fullmatch(line):
            marker, remainder = match.groups()
            if not fence:
                fence = marker
                continue
            if marker.startswith(fence) and not remainder.strip():
                fence = ""
                continue
        if fence:
            continue
        if match := HEADLINE.fullmatch(line):
            label = re.sub(r"[*\x60]+", "", match[1]).strip()
            if label:
                yield Entry(label, "heading", path_text, number)
        for match in HOST_MARKER.finditer(line):
            label = match[1]
            if label not in seen_markers:
                seen_markers.add(label)
                kind = "slash-mention" if label.startswith("/") else "model-mention"
                yield Entry(label, kind, path_text, number)


def collect(repository, revision):
    entries = set()
    blob_count = 0
    for path, mode, data in tree(repository, revision):
        blob_count += 1
        role = next((FILE_ROLES[part] for part in reversed(path.parts[:-1])
                     if part in FILE_ROLES), "file")
        label = path.stem
        if path.name == "SKILL.md":
            role, label = "skill-directory", path.parent.name
        if label:
            entries.add(Entry(label, role, path.as_posix(), 0))
        if mode == b"120000" or b"\0" in data:
            continue
        if path.suffix.lower() in {".md", ".mdc", ".mdx"}:
            entries.update(document_entries(path, data.decode("utf-8").splitlines(), role))
        if path.name == "plugin.json":
            try:
                manifest = json.loads(data)
            except (UnicodeError, json.JSONDecodeError):
                continue
            if isinstance(manifest, dict) and isinstance(manifest.get("name"), str):
                entries.add(Entry(manifest["name"], "plugin-name", path.as_posix(), 0))
    return blob_count, sorted(entries)


def alias_key(label):
    return tuple(part.casefold() for part in WORD.findall(label))


def scan(lines, entries):
    aliases = defaultdict(list)
    paths = defaultdict(list)
    for entry in entries:
        key = alias_key(entry.label)
        if len(key) > 1 or (key and len(key[0]) > 1):
            aliases[key].append(entry)
        if entry.line == 0:
            paths[PurePosixPath(entry.path).name.casefold()].append(entry)
    max_words = max(map(len, aliases), default=0)
    for number, line in enumerate(lines, 1):
        words = list(WORD.finditer(line))
        hits = []
        for start, first in enumerate(words):
            key = ()
            for end in range(start, min(len(words), start + max_words)):
                word = words[end]
                if end > start and not ALIAS_SEPARATOR.fullmatch(line[words[end - 1].end():word.start()]):
                    break
                key += (word[0].casefold(),)
                prefix = first.start()
                if prefix and line[prefix - 1] in "/$":
                    prefix -= 1
                spelling = line[prefix:word.end()]
                matched = [entry for entry in aliases.get(key, ())
                           if entry.kind != "slash-mention" or spelling.startswith("/")]
                if matched:
                    hits.append({"form": spelling, "column": prefix + 1,
                                 "targets": [entry._asdict() for entry in sorted(set(matched))]})
        for match in PATH_FORM.finditer(line):
            reference = match[0].removeprefix("./").casefold()
            while reference.startswith("../"):
                reference = reference[3:]
            possible = paths[PurePosixPath(reference).name]
            matched = [entry for entry in possible if entry.path.casefold() == reference
                       or entry.path.casefold().endswith("/" + reference)]
            if matched:
                hits.append({"form": match[0], "column": match.start() + 1,
                             "targets": [entry._asdict() for entry in sorted(matched)]})
        signals = [part for match in MARKED.finditer(line)
                   for part in match.groups() if part is not None]
        if hits or signals:
            yield {"line": number, "hits": sorted(hits, key=lambda hit: (hit["column"], hit["form"])),
                   "marked_candidates": signals}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path, help="local upstream Git checkout")
    parser.add_argument("revision", help="upstream ref or commit to freeze")
    parser.add_argument("document", nargs="?", type=Path, help="local source to scan; omit to index the tree")
    args = parser.parse_args()
    try:
        revision = git(args.repository, "rev-parse", "--verify", "--end-of-options",
                       args.revision + "^{commit}").decode().strip()
        blob_count, entries = collect(args.repository, revision)
        result = {"revision": revision, "blobs": blob_count, "entry_count": len(entries)}
        if args.document:
            source = args.document.read_bytes()
            result.update({
                "check": "upstream-terms",
                "input_sha256": sha256(source).hexdigest(),
                "scanner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
                "lines": list(scan(source.decode("utf-8").splitlines(), entries)),
            })
        else:
            result["entries"] = [entry._asdict() for entry in entries]
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except subprocess.CalledProcessError as error:
        parser.exit(1, error.stderr.decode("utf-8", errors="replace"))
    except (OSError, UnicodeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
