#!/usr/bin/env python3
"""校验 pstack 的会话路由、分组分派和交审证据绑定。"""

import argparse
from datetime import datetime
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from posixpath import normpath
import re

from review_window import MARKER, read_window


PARTS = {"original", "interpretation", "candidate", "review"}
PAIR_HEADER = "## 单文件会话配对"
CALL_STATES = {"available", "reserved", "upstream-search"}
OCCURRENCE_KINDS = {"independent", "internal", "mention"}
SKILL_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
CODE_SPAN = re.compile(r"(?<![`\\])(`+)(?!`)(.*?)(?<!`)\1(?!`)")
UNCONNECTED = re.compile(r"[ \t]*(?:[（(，,][ \t]*(?:上游(?: Skill|检索)[，,][ \t]*)?)?(?:待|(?:尚)?未)接通")
SOURCE_NAME_DELIMITER = re.compile(r"(?<![\\`*_])(`+|\*{1,3}|_{1,3})$")
SOURCE_SKILL_PREFIX = re.compile(r"\bskill\s+(?:named\s+)?$", re.I)
SOURCE_SKILL_SUFFIX = re.compile(r"\s+(?:(principle)\s+)?skill\b", re.I)
SOURCE_SKILL_ACTION = re.compile(
    r"\b(?:apply|call|consult|invoke|load|per|read|run|use|using|via|with)\s+(?:(?:a|the)\s+)?$", re.I,
)
PACKAGE_DOCUMENT = r"(?:\.\.?/)*(?:(?:[\w.-]+/)+[\w.-]+\.(?:md|sql)|[\w.-]+\.sql|worker\.md|SKILL\.md)"
LOCAL_DOCUMENT = r"(?:\./)?[\w.-]+\.md"
DOCUMENT_PATH = rf"(?:{PACKAGE_DOCUMENT}|{LOCAL_DOCUMENT})"
DOCUMENT_LINK = re.compile(rf"\]\(({DOCUMENT_PATH})(?:#[^\s)]+)?\)")
EXPLICIT_DOCUMENT = re.compile(rf"(?<![\w/.-])({PACKAGE_DOCUMENT})(?![\w/-]|\.[\w.])")
REFERENCE_LIMIT = re.compile(
    r"\b(?:L\d+|lines?\s+\d+|steps?\s+\d+)\b|第\s*\d+(?:\s*[-–—至到]\s*\d+)?\s*[步章节]", re.I,
)
PROSE_BREAK = re.compile(r"[。！？；;]+|(?<=[.!?])\s+")
SKILL_NAME = re.compile(r"""name:\s*['\"]?([a-z0-9-]+)['\"]?\s*""")
KIT_ROOT = Path.cwd()
MIGRATION_SKILL = "skills/agent/skills/feipi-pstack-migrate-agent-skills-tmp"
RULE_FILES = (
    f"{MIGRATION_SKILL}/SKILL.md",
    f"{MIGRATION_SKILL}/agents/openai.yaml",
    f"{MIGRATION_SKILL}/references/intake.md",
    f"{MIGRATION_SKILL}/references/candidate.md",
    f"{MIGRATION_SKILL}/references/handoff.md",
    f"{MIGRATION_SKILL}/references/sentence-review.md",
    f"{MIGRATION_SKILL}/templates/migration-review-header.template.md",
    f"{MIGRATION_SKILL}/templates/migration-manifest.template.json",
    f"{MIGRATION_SKILL}/references/batch.md",
    f"{MIGRATION_SKILL}/references/glossary.csv",
    f"{MIGRATION_SKILL}/references/upstream-terminology.md",
    f"{MIGRATION_SKILL}/references/verification.md",
    f"{MIGRATION_SKILL}/scripts/load_glossary_terms.py",
    f"{MIGRATION_SKILL}/scripts/scan_upstream_terms.py",
    f"{MIGRATION_SKILL}/scripts/check_review_handoff.py",
    f"{MIGRATION_SKILL}/scripts/run_review_check.py",
    f"{MIGRATION_SKILL}/scripts/review_window.py",
    f"{MIGRATION_SKILL}/scripts/commit_approved.py",
    f"{MIGRATION_SKILL}/scripts/check_migration.py",
    f"{MIGRATION_SKILL}/scripts/kit_governance.py",
    f"{MIGRATION_SKILL}/scripts/check_standalone_review.py",
    f"{MIGRATION_SKILL}/scripts/count_review_tokens.py",
    f"{MIGRATION_SKILL}/scripts/scan_sentence_repeats.py",
    "skills/agent/skills/feipi-skill-govern/SKILL.md",
    "skills/agent/skills/feipi-skill-govern/agents/openai.yaml",
    "skills/agent/skills/feipi-skill-govern/references/entry-writing.md",
    "skills/agent/skills/feipi-skill-govern/references/migration-policy.md",
    "skills/agent/skills/feipi-skill-govern/references/workflow.md",
    "skills/agent/skills/feipi-skill-govern/scripts/check_delivery.py",
    "skills/agent/skills/feipi-skill-govern/scripts/check_portability.py",
    "skills/agent/skills/feipi-skill-govern/scripts/count_tokens.py",
    "skills/agent/skills/feipi-skill-govern/scripts/validate_host_metadata.py",
    "skills/agent/skills/feipi-skill-govern/scripts/skill_icon_catalog.py",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def current_rule_inputs():
    return {name: sha256((KIT_ROOT / name).read_bytes()).hexdigest() for name in RULE_FILES}


def check_rule_inputs(record):
    bound = record.get("rule_inputs")
    require(isinstance(bound, dict) and set(bound) == set(RULE_FILES),
            "缺少本轮实际加载的规约指纹；从 Kit 根运行 rule-inputs 核对")
    for name, current in current_rule_inputs().items():
        require(bound[name] == current, f"规约指纹已过期：{name}；重读并复验受影响条款后再绑定")


def check_route(register, file, host, thread):
    parts = register.read_text(encoding="utf-8").split(f"\n{PAIR_HEADER}\n")
    require(len(parts) == 2, "台账缺少唯一的单文件会话配对章节")
    table = parts[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| `([^`]+)` \| `([^`]+)` \| `([^`]+)` \|", table, re.M)
    require(len(rows) == sum(line.startswith("| `") for line in table.splitlines()),
            "台账存在不完整的会话配对")
    pairs = {}
    endpoints = set()
    for name, node, session in rows:
        require(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", session),
                f"需要实际会话 ID：{name}")
        require(name not in pairs and (node, session) not in endpoints,
                f"文件或会话有重复配对：{name}")
        pairs[name] = (node, session)
        endpoints.add((node, session))
    require(pairs.get(file) == (host, thread), f"{file} 必须由台账配对的单文件会话处理")


def checked_files(root, files, keys, label):
    require(isinstance(files, dict) and set(files) == keys, f"{label} 文件集合不完整")
    paths = {}
    fingerprints = {}
    for name, item in files.items():
        require(isinstance(item, dict) and nonempty(item.get("path")), f"{label} 缺少 {name} 路径")
        path = (root / item["path"]).resolve()
        digest = sha256(path.read_bytes()).hexdigest()
        require(item.get("sha256") == digest, f"{label} 指纹不符：{name}")
        paths[name] = path
        fingerprints[name] = digest
    require(len(set(paths.values())) == len(paths), f"{label} 多项共用同一实物路径")
    return paths, fingerprints


def verify_candidate(path, file):
    require(path.parts[-len(Path(file).parts):] == Path(file).parts,
            f"候选文件路径与派发文件不一致：{file}")


def planned_groups(plan):
    groups = plan.get("groups")
    require(isinstance(groups, list) and groups, "缺少语义组分派")
    owners = {}
    for group in groups:
        require(isinstance(group, dict) and nonempty(group.get("id")) and nonempty(group.get("owner")),
                "语义组缺少范围或执行者")
        require(group["id"] not in owners, f"语义组重复：{group['id']}")
        owners[group["id"]] = group["owner"]
    mode = plan.get("mode")
    require(mode in ("parallel", "serial"), "需要标明分组并行或串行")
    if mode == "parallel":
        require(len(set(owners.values())) > 1, "并行分组须有不同执行者")
    else:
        require(nonempty(plan.get("serial_reason")), "串行分组缺少实际原因")
    return owners


def timestamp(value):
    require(nonempty(value), "组缺少实际执行时间")
    time = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(time.utcoffset() is not None, "执行时间须包含时区")
    return time


def check_groups(root, runs, owners, mode):
    require(isinstance(runs, dict) and set(runs) == set(owners), "分组回执与派工范围不一致")
    windows = []
    for name, run in runs.items():
        require(isinstance(run, dict) and run.get("owner") == owners[name], f"分组执行者不符：{name}")
        verify_evidence(root, run)
        started = timestamp(run.get("started_at"))
        finished = timestamp(run.get("finished_at"))
        require(started <= finished, f"分组执行时间倒置：{name}")
        windows.append((owners[name], started, finished))
    if mode == "parallel":
        require(any(a != b and max(start_a, start_b) < min(end_a, end_b)
                    for (a, start_a, end_a), (b, start_b, end_b) in combinations(windows, 2)),
                "分组回执未显示不同执行者实际重叠")


def verify_evidence(root, receipt):
    require(nonempty(receipt.get("evidence")), "缺少结果证据路径")
    evidence = root / receipt["evidence"]
    require(evidence.is_file() and evidence.stat().st_size > 0, f"证据不可用：{receipt['evidence']}")


def check_sentence_review(root, receipt, artifacts):
    require(isinstance(receipt, dict), "缺少单文件句级查重与 Token 准出回执")
    require(receipt.get("status") == "passed", "句级复核与 Token 准出还未通过")
    verify_evidence(root, receipt)
    paths, _ = checked_files(root, receipt.get("reports"), PARTS - {"original"}, "句级查重报告")
    scanners = set()
    for name, path in paths.items():
        report = json.loads(path.read_text(encoding="utf-8"))
        require(isinstance(report, dict) and report.get("check") == "sentence-repeats"
                and isinstance(report.get("pairs"), list)
                and type(report.get("sentence_count")) is int and report["sentence_count"] >= 0,
                f"句级查重报告格式不符：{name}")
        require(report.get("input_sha256") == artifacts[name], f"句级查重报告未绑定终稿：{name}")
        scanner = report.get("scanner_sha256")
        require(isinstance(scanner, str) and re.fullmatch(r"[0-9a-f]{64}", scanner),
                f"句级查重报告缺少扫描器指纹：{name}")
        scanners.add(scanner)
    require(len(scanners) == 1, "句级查重报告须使用同一版扫描器")


def check_growth_case(root, record, label):
    require(isinstance(record, dict) and all(nonempty(record.get(key))
            for key in ("scenario", "alternative", "outcome")),
            f"{label}须说明具体场景、替代方案和实测差异")
    paths, _ = checked_files(root, {"evidence": record.get("evidence")}, {"evidence"}, label)
    require(paths["evidence"].stat().st_size > 0, f"{label}缺非空证据")


def growth_span(span, line_count, label):
    require(isinstance(span, list) and len(span) == 2 and all(type(n) is int for n in span)
            and 1 <= span[0] <= span[1] <= line_count, f"{label}缺有效实物行号")
    return set(range(span[0], span[1] + 1))


def check_growth(root, growth, paths, artifacts, independent):
    require(nonempty(independent) and isinstance(growth, dict) and growth.get("owner") == independent,
            "缺少独立试读者签收的篇幅与新增内容回执")
    files, _ = checked_files(root, {"counts": growth.get("counts")}, {"counts"}, "全文 Token 报告")
    counts = read_record(files["counts"])
    require(counts.get("encoding") == "o200k_base" and counts.get("tiktoken_version") == "0.12.0",
            "全文 Token 报告须使用固定分词器")
    require(counts.get("input_sha256") == {name: artifacts[name] for name in ("original", "candidate")},
            "全文 Token 报告未绑定固定原件和当前候选")
    total = counts.get("total")
    require(isinstance(total, dict), "全文 Token 报告缺全文计数")
    english, chinese = total.get("english"), total.get("chinese")
    require(all(type(value) is int and value > 0 for value in (english, chinese)),
            "全文 Token 报告缺有效全文计数")

    source_lines = len(paths["original"].read_text(encoding="utf-8").splitlines())
    lines = paths["candidate"].read_text(encoding="utf-8").splitlines()
    additions = growth.get("additions")
    require(isinstance(additions, list), "须由独立试读者列出实际新增项，无新增用空数组")
    covered = set()
    for addition in additions:
        check_growth_case(root, addition, "新增条款")
        covered.update(growth_span(addition.get("lines"), len(lines), "新增条款"))

    groups = counts.get("groups")
    require(isinstance(groups, list) and groups, "全文 Token 报告缺分组")
    titles = set()
    positive = set()
    coverage = {"english": set(), "chinese": set()}
    for group in groups:
        require(isinstance(group, dict) and nonempty(group.get("title"))
                and group["title"] not in titles,
                "全文 Token 报告的分组格式不符")
        title = group["title"]
        titles.add(title)
        for side, maximum in (("english", source_lines), ("chinese", len(lines))):
            span = group.get(f"{side}_lines")
            amount = group.get(side)
            require(type(amount) is int and amount >= 0 and (span is not None or amount == 0),
                    f"计量组 {title} 缺有效的 {side} 计数")
            if span is None:
                continue
            numbers = growth_span(span, maximum, f"计量组 {title}")
            require(not coverage[side] & numbers, f"计量组 {title} 实物行号重叠")
            coverage[side].update(numbers)
            if side == "chinese" and group.get("english_lines") is None:
                missing = sorted(number for number in numbers - covered if lines[number - 1].strip())
                if missing:
                    raise ValueError(f"新增组 {title} 缺必要性证据：L{missing[0]}")
        if group["chinese"] > group["english"]:
            positive.add(title)
    require(len(coverage["english"]) == source_lines and len(coverage["chinese"]) == len(lines),
            "全文 Token 报告未覆盖全部原件和候选行")

    growth_percent = 100 * (chinese - english)
    if growth_percent >= 25 * english:
        reasons = growth.get("positive_groups")
        require(isinstance(reasons, dict) and set(reasons) == positive
                and all(nonempty(reason) for reason in reasons.values()), "增长达到 25% 须说明全部净增长组的保留理由")
    if growth_percent >= 50 * english:
        shorter = counts.get("shorter")
        require(isinstance(shorter, dict) and type(shorter.get("tokens")) is int
                and 0 < shorter["tokens"] < chinese, "增长达到 50% 须绑定实测的更短候选")
        checked_files(root, {"shorter": shorter}, {"shorter"}, "更短候选")
        comparison = growth.get("comparison")
        check_growth_case(root, comparison, "更短候选对照")
        require(comparison.get("disadvantage") in ("lost-behavior", "more-required-reading"),
                "增长达到 50% 须指出更短候选丢失的行为或增加的必读成本")
        if growth_percent >= 100 * english:
            adjacent = comparison.get("adjacent")
            check_growth_case(root, adjacent, "增长达到 100% 的相邻场景")
            require(adjacent["scenario"] != comparison["scenario"], "相邻场景须覆盖另一种任务输入")


def source_occurrence(lines, line, column, literal):
    require(type(line) is int and 1 <= line <= len(lines)
            and type(column) is int and column > 0 and nonempty(literal)
            and lines[line - 1].startswith(literal, column - 1),
            "独立 Skill 审计的原件行列或词形不符")
    return line, column, literal


def scanned_calls(report, source):
    """Return possible independent Skill hits. Alias suffixes of the same target count once."""
    by_line = {}
    for row in report["lines"]:
        require(isinstance(row, dict) and isinstance(row.get("hits"), list), "上游术语扫描行格式不符")
        for hit in row["hits"]:
            require(isinstance(hit, dict) and isinstance(hit.get("targets"), list), "上游术语扫描命中格式不符")
            targets = {}
            for target in hit["targets"]:
                require(isinstance(target, dict), "上游术语扫描目标格式不符")
                kind = target.get("kind")
                if kind not in ("skill-id", "skill-short"):
                    continue
                label, path = target.get("label"), target.get("path")
                require(nonempty(label) and nonempty(path), "上游术语扫描缺少独立 Skill 声明")
                targets[path] = label if kind == "skill-id" else f"principle-{label}"
            if targets:
                key = source_occurrence(source, row.get("line"), hit.get("column"), hit.get("form"))
                by_line.setdefault(key[0], {}).setdefault(key, {}).update(targets)

    result = {}
    for hits in by_line.values():
        for (line, column, literal), targets in hits.items():
            end = column + len(literal)
            if any(set(targets.items()) <= set(other_targets.items())
                   and other_column <= column and end <= other_column + len(other_text)
                   and len(other_text) > len(literal)
                   for (_, other_column, other_text), other_targets in hits.items()):
                continue
            result[line, column, literal] = set(targets.values())
    return result


def markdown_body(lines):
    """Return physical lines outside the frontmatter and fenced examples."""
    metadata_end = 0
    if lines and lines[0].strip() == "---":
        metadata_end = next((i for i, line in enumerate(lines[1:], 2)
                             if line.strip() in {"---", "..."}), 0)
    fence = ""
    body = {}
    comment = False
    for index, line in enumerate(lines, 1):
        if index <= metadata_end:
            continue
        if (match := FENCE.fullmatch(line)) and not comment:
            marker, rest = match.groups()
            if not fence:
                fence = marker
                continue
            if marker.startswith(fence) and not rest.strip():
                fence = ""
                continue
        if fence:
            continue
        visible = ""
        while line:
            token = "-->" if comment else "<!--"
            before, delimiter, after = line.partition(token)
            visible += (" " * len(before) if comment else before) + " " * len(delimiter)
            if not delimiter:
                break
            comment = not comment
            line = after
        body[index] = visible
    return body


def explicit_source_skill(body, occurrence):
    line, column, literal = occurrence
    raw = body.get(line, "")
    start = column - 1
    if not raw.startswith(literal, start):
        return False
    if literal.startswith("$"):
        return True
    before = raw[:start]
    after = raw[start + len(literal):]
    if (marker := SOURCE_NAME_DELIMITER.search(before)) and after.startswith(marker[0]):
        before = before[:marker.start()]
        after = after[len(marker[0]):]
        if (prefix := SOURCE_SKILL_PREFIX.search(before)) and SOURCE_SKILL_ACTION.search(before[:prefix.start()]):
            return True
    # The role word can follow the name across a Markdown soft line break.
    suffix = SOURCE_SKILL_SUFFIX.match(after + "\n" + body.get(line + 1, ""))
    return bool(suffix and (suffix[1] or SOURCE_SKILL_ACTION.search(before)))


def check_call_marker(reference, body, upstream_names):
    require(isinstance(reference, dict), "跨 Skill 调用点格式不符")
    line, identity, state = (reference.get(key) for key in ("line", "id", "state"))
    require(type(line) is int and line in body and isinstance(identity, str) and SKILL_ID.fullmatch(identity),
            "跨 Skill 调用点缺少正文行号或确定的 ID")
    require(isinstance(state, str) and state in CALL_STATES, f"跨 Skill 调用状态不符：{identity}")
    if state == "reserved":
        require(identity.startswith("feipi-"), f"预留目标须使用 Feipi ID：{identity}")
    if state == "upstream-search" and upstream_names:
        require(identity in upstream_names, f"上游检索词须使用对应独立 Skill 的准确名称：{identity}")
    markers = [span for span in CODE_SPAN.finditer(body[line]) if span[1] == "`" and span[2] == "$" + identity]
    require(markers, f"候选 L{line} 缺少单反引号的 `${identity}` 调用标记")
    require(not any(UNCONNECTED.match(body[line], marker.end()) for marker in markers),
            f"候选 L{line} 的 `${identity}` 含接通状态，接通状态应记入审阅证据")
    return line, identity


def check_skill_calls(root, receipt, paths, artifacts, upstream, *, authors=()):
    require(isinstance(receipt, dict) and type(receipt.get("version")) is int and receipt["version"] == 1,
            "缺少 v1 跨 Skill 引用审计")
    require(receipt.get("status") == "passed", "跨 Skill 引用人工复核尚未通过")
    require(nonempty(receipt.get("owner")), "跨 Skill 引用审计缺少复核人")
    require(receipt["owner"].strip() not in authors, "跨 Skill 引用须由作者、写回人之外的独立核验者复核")
    inputs = {name: artifacts[name] for name in ("original", "candidate")}
    require(receipt.get("inputs") == inputs, "跨 Skill 引用审计未绑定实际原件和候选")
    verify_evidence(root, receipt)
    scan_paths, _ = checked_files(root, {"scan": receipt.get("scan")}, {"scan"}, "跨 Skill 原件扫描")
    report = json.loads(scan_paths["scan"].read_text(encoding="utf-8"))
    require(isinstance(report, dict) and report.get("check") == "upstream-terms"
            and isinstance(report.get("lines"), list)
            and type(report.get("blobs")) is int and report["blobs"] > 0
            and type(report.get("entry_count")) is int and report["entry_count"] > 0, "上游术语扫描报告格式不符")
    require(report.get("input_sha256") == inputs["original"], "上游术语扫描未绑定实际原件")
    scanner = Path(__file__).with_name("scan_upstream_terms.py")
    require(report.get("scanner_sha256") == sha256(scanner.read_bytes()).hexdigest(),
            "术语扫描器与交审使用的冻结版本不一致")
    revision = upstream.partition(":")[0] if isinstance(upstream, str) else ""
    require(re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", revision) and report.get("revision") == revision,
            "上游术语扫描未绑定本次固定 Git 提交")
    source = paths["original"].read_text(encoding="utf-8").splitlines()
    source_body = markdown_body(source)
    body = markdown_body(paths["candidate"].read_text(encoding="utf-8").splitlines())
    possible = scanned_calls(report, source)
    occurrences = receipt.get("occurrences")
    require(isinstance(occurrences, list), "跨 Skill 审计缺少分类明细")
    classified = set()
    for item in occurrences:
        require(isinstance(item, dict) and isinstance(item.get("kind"), str)
                and item["kind"] in OCCURRENCE_KINDS and nonempty(item.get("reason")),
                "跨 Skill 原件命中缺少对象分类或归属依据")
        key = source_occurrence(source, item.get("source_line"), item.get("source_column"), item.get("source_text"))
        require(key not in classified, f"跨 Skill 原件命中重复分类：L{key[0]}:{key[1]}")
        if key in possible and explicit_source_skill(source_body, key):
            require(item["kind"] == "independent",
                    f"原件 L{key[0]}:{key[1]} {key[2]} 明确指向独立 Skill，候选须在对应动作保留引用")
        classified.add(key)
        references = item.get("candidate", [])
        if item["kind"] == "independent":
            require(isinstance(references, list) and references,
                    f"独立 Skill 缺少候选执行处：L{key[0]} {key[2]}")
            locations = [check_call_marker(reference, body, possible.get(key, set())) for reference in references]
            require(len(locations) == len(set(locations)), f"重复声明跨 Skill 执行处：L{key[0]} {key[2]}")
        else:
            require(references == [], f"包内引用或普通提及不可登记成独立调用：L{key[0]} {key[2]}")
    if missing := sorted(set(possible) - classified):
        line, column, term = missing[0]
        raise ValueError(f"原件 {len(missing)} 处可能的独立 Skill 引用尚未分类，首处 L{line}:{column} {term}")


def execution_references(body, skill_calls, candidate):
    references = {}
    for number, line in body.items():
        code = CODE_SPAN.finditer(line)
        paths = {span[2].partition("#")[0] for span in code
                 if re.fullmatch(rf"{DOCUMENT_PATH}(?:#[^\s]+)?", span[2])}
        paths.update(DOCUMENT_LINK.findall(CODE_SPAN.sub(" ", line)))
        for path in paths:
            if re.fullmatch(PACKAGE_DOCUMENT, path) or (candidate.parent / path).is_file():
                references[number, path] = None
    for occurrence in skill_calls["occurrences"]:
        for reference in occurrence.get("candidate", []):
            key = reference["line"], "$" + reference["id"]
            require(references.get(key, reference["state"]) == reference["state"],
                    f"候选 L{key[0]} 的引用状态不一致：{key[1]}")
            references[key] = reference["state"]
    return references


def reference_origin(call, source, active_line, ref):
    number, text = call.get("source_line"), call.get("source_ref")
    if number is None and text is None:
        require(nonempty(call.get("added_basis")), f"{ref} 缺固定原件引用或获准新增依据")
        return None
    require(type(number) is int and nonempty(text) and text in source.get(number, ""),
            f"{ref} 的原件引用位置或原词不符")
    origin = source[number]
    source_ref = text.split("#", 1)[0]
    explicit_file = bool(re.fullmatch(DOCUMENT_PATH, source_ref))
    if explicit_file:
        original_parts = source_ref.lstrip("./")
        actual_parts = ref.lstrip("./")
        same_target = (original_parts == actual_parts
                       or ("/" not in actual_parts and Path(original_parts).name == actual_parts)
                       or ("/" not in original_parts and Path(actual_parts).name == original_parts))
        require(same_target or nonempty(call.get("mapping")),
                f"{source_ref} 的目标定位变更缺少迁移依据：{ref}")
        # A source with a named scope may use a heading or a numbered range.
        origin_tail = origin.split(text, 1)[1].lstrip("` ")
        section = "#" in text or origin_tail.startswith(("#", "的「", "中「")) or REFERENCE_LIMIT.search(origin)
        marker = re.search(rf"(?<![\w/.-]){re.escape(ref)}(?![\w/.-])", active_line)
        if marker and not section:
            before = re.split(r"[。！？；]", active_line[:marker.start()])[-1]
            after = active_line[marker.end():].lstrip("` ")
            after = re.split(r"[。！？；]", after, maxsplit=1)[0]
            require(not after.startswith(("#", "的「", "中「")) and not REFERENCE_LIMIT.search(before + " " + after),
                    f"{ref} 将固定原件的整份引用缩窄为片段")
    return number, source_ref


def prose_sentences(line):
    """Ignore exact locators and short labels when looking for copied prose."""
    text = re.sub(r"「[^」]*」", " ", CODE_SPAN.sub(" ", line))
    text = re.sub(r"^\s*(?:(?:\d+\.|[-*+])\s+)?(?:\*\*[^*]+\*\*\s*)?", "", text)
    sentences = ("".join(char.casefold() for char in part if char.isalnum())
                 for part in PROSE_BREAK.split(text))
    return {sentence for sentence in sentences if len(sentence) >= 16}


def checked_read_trace(root, trace, current_file, label):
    require(isinstance(trace, dict), f"{label} 缺实际读链")
    files, _ = checked_files(root, {"trace": trace.get("evidence")}, {"trace"}, label)
    require(files["trace"].stat().st_size > 0, f"{label} 的原始读链为空")
    reads = trace.get("reads")
    require(isinstance(reads, list) and reads and all(nonempty(item) for item in reads),
            f"{label} 缺按实读顺序记录的文件")
    reads = [normpath(item) for item in reads]
    require(reads[0] == current_file, f"{label} 须从已加载的当前文件开始")
    require(trace.get("kind") in ("observed", "fixture"), f"{label} 须标明真实执行或有界夹具")
    tokens, serial_reads = trace.get("tokens"), trace.get("serial_reads")
    require(type(tokens) is int and tokens > 0 and type(serial_reads) is int
            and 0 <= serial_reads <= len(reads), f"{label} 缺实际必读 Token 或串行读取次数")
    return reads


def check_shared_read(root, package, current_file, target, shared, review_line, label):
    require(isinstance(shared, dict), f"{label} 缺共享规则的实际用途和另一调用者")
    reason, number = shared.get("reason"), shared.get("line")
    require(nonempty(reason) and reason.strip() in review_line and type(number) is int and package is not None,
            f"{label} 缺审阅稿中的共享承接理由及调用位置")
    files, _ = checked_files(root, {"consumer": shared.get("consumer")}, {"consumer"}, label)
    consumer = files["consumer"]
    require(consumer.is_relative_to(package) and consumer.suffix == ".md"
            and consumer not in {package / current_file, package / target},
            f"{label} 须提供同一冻结包内的另一 Markdown 调用者")
    body = markdown_body(consumer.read_text(encoding="utf-8").splitlines())
    line = body.get(number, "")
    exact = {span[2].partition("#")[0] for span in CODE_SPAN.finditer(line)}
    exact.update(DOCUMENT_LINK.findall(CODE_SPAN.sub(" ", line)))
    require(target in exact, f"{label} 的另一调用者在所报位置没有引用同一实际目标")


def check_read_cost(root, read_cost, review_body, current_file, caller_line, target, label, *, package=None):
    require(isinstance(read_cost, dict), f"{label} 缺拆分理由和实际读链")
    number, reason = read_cost.get("review_line"), read_cost.get("reason")
    visible = review_body.get(number, "").lstrip() if type(number) is int else ""
    require(nonempty(reason) and not visible.startswith(">") and reason.strip() in visible,
            f"{label} 缺本版审阅稿中的拆分理由")
    scenario = read_cost.get("scenario")
    require(nonempty(scenario), f"{label} 缺改前、改后的共同任务")
    sample = read_cost.get("sample")
    require(isinstance(sample, dict) and nonempty(sample.get("basis")), f"{label} 缺当前文件的代表任务口径")
    tasks = sample.get("tasks")
    require(isinstance(tasks, dict) and len(tasks) >= 2
            and all(nonempty(task) and type(uses) is bool for task, uses in tasks.items())
            and tasks.get(scenario) is True, f"{label} 缺代表任务及规则命中记录")
    majority = sum(tasks.values()) * 2 >= len(tasks)
    checked_read_trace(root, read_cost.get("before"), current_file, f"{label} 改前")
    after = checked_read_trace(root, read_cost.get("after"), current_file, f"{label} 改后")
    require(read_cost["before"]["kind"] == read_cost["after"]["kind"],
            f"{label} 的改前、改后须按同一实跑或夹具口径比较")
    if target is None:
        require(majority, f"{label} 低于一半的任务需要，细则应进入有明确触发的分支")
        return
    shared = read_cost.get("shared")
    require(not majority or shared is not None, f"{label} 至少一半的任务需要，规则或常用索引应留在当前文件")
    require(target in after, f"{label} 改后读链未到达本条目标")
    if shared is not None:
        check_shared_read(root, package, current_file, target, shared, visible, label)
        if all(tasks.values()):
            require("inactive" not in read_cost, f"{label} 样本全命中时不得填跳过场景")
            return
    trigger = read_cost.get("trigger")
    require(nonempty(trigger) and trigger.strip() in caller_line and target not in trigger,
            f"{label} 缺当前文件中的分支触发条件")
    inactive = read_cost.get("inactive")
    require(isinstance(inactive, dict) and nonempty(inactive.get("scenario"))
            and tasks.get(inactive["scenario"]) is False, f"{label} 缺本条引用的独立跳过场景")
    avoided = checked_read_trace(root, inactive, current_file, f"{label} 未命中")
    require(target not in avoided, f"{label} 未命中场景仍读取本条目标")


def check_reference_review(root, record, paths, artifacts, authors):
    candidate_path = paths["candidate"]
    body = markdown_body(candidate_path.read_text(encoding="utf-8").splitlines())
    source_body = markdown_body(paths["original"].read_text(encoding="utf-8").splitlines())
    source_files = {(number, ref) for number, line in source_body.items()
                    for ref in EXPLICIT_DOCUMENT.findall(line)}
    expected = execution_references(body, record["skill_calls"], candidate_path)
    receipt = record.get("reference_review")
    require(isinstance(receipt, dict) and receipt.get("status") == "passed", "缺少通过的执行引用删项复核")
    require(nonempty(receipt.get("owner")) and receipt["owner"].strip() not in authors,
            "执行引用删项须由独立核验者复核")
    required_inputs = {name: artifacts[name] for name in ("original", "candidate")}
    require(receipt.get("inputs") == required_inputs, "执行引用删项复核未绑定实际原件和候选")
    verify_evidence(root, receipt)
    require(receipt.get("remaining_restatements") == [], "候选仍有目标流程复述，须回改后再交审")
    calls = receipt.get("calls")
    require(isinstance(calls, list), "缺少逐处执行引用复核")
    mentions = receipt.get("mentions")
    require(isinstance(mentions, list), "缺少原件引用的普通提及排除记录")
    source_mentions = set()
    for mention in mentions:
        require(isinstance(mention, dict) and type(mention.get("source_line")) is int
                and nonempty(mention.get("source_ref")) and nonempty(mention.get("reason")),
                "普通提及须记录原件行、原词及排除理由")
        origin = mention["source_line"], mention["source_ref"]
        require(origin in source_files and origin not in source_mentions, "普通提及的原件位置无效或重复")
        source_mentions.add(origin)
    source_seen = set(source_mentions)
    caller = {sentence: number for number, line in body.items() for sentence in prose_sentences(line)}
    review_body = markdown_body(paths["review"].read_text(encoding="utf-8").splitlines())
    skill_root = candidate_path.parents[len(Path(record["file"]).parts) - 1]
    read_cost_failures = []
    seen = set()
    for call in calls:
        require(isinstance(call, dict) and type(call.get("line")) is int and nonempty(call.get("ref")),
                "执行引用复核须定位候选实物行及引用")
        number, ref = call["line"], call["ref"]
        key = number, ref
        external = call.get("kind") == "external"
        if external:
            line = body.get(number, "")
            require(key not in expected
                    and (any(span[2] == ref for span in CODE_SPAN.finditer(line)) or f"]({ref})" in line),
                    f"候选 L{number} 的外部工具或组件缺少准确标记：{ref}")
        require((key in expected or external) and key not in seen, f"执行引用复核位置无效或重复：候选 L{number} {ref}")
        seen.add(key)
        if origin := reference_origin(call, source_body, body[number], ref):
            require(origin not in source_mentions, f"原件 L{origin[0]} 的 {origin[1]} 同时报告为普通提及和调用")
            source_seen.add(origin)
        require(all(nonempty(call.get(field)) for field in ("caller_rule", "active", "inactive")),
                f"候选 L{number} {ref} 缺本地规则或命中/未命中的删项结果")
        status = expected.get(key)
        package_target = None
        if status is None and not external:
            relative = ref.startswith(("./", "../")) or not re.fullmatch(PACKAGE_DOCUMENT, ref)
            project = call.get("project_root")
            boundary = skill_root
            if project is not None:
                require(nonempty(project), f"{ref} 缺实际项目根")
                boundary = (root / project).resolve()
                require(boundary.is_dir(), f"{ref} 的实际项目根不可读")
            base = candidate_path.parent if relative and project is None else boundary
            package_target = (base / ref).resolve()
            require(package_target.is_relative_to(boundary), f"候选 L{number} {ref} 超出声明的解析根")
        readable = (status == "available" or (external and call.get("target") is not None)
                    or (package_target is not None and package_target.is_file()))
        if not readable:
            require(call.get("target") is None and not call.get("lines") and nonempty(call.get("missing")),
                    f"候选 L{number} {ref} 的缺入口停点缺证或被误报为已读")
            continue
        targets, _ = checked_files(root, {"target": call.get("target")}, {"target"}, "执行引用目标")
        path = targets["target"]
        if package_target is not None:
            require(path == package_target, f"候选 L{number} {ref} 未绑定按实际路径解析的目标")
        source = path.read_text(encoding="utf-8").splitlines()
        if package_target is None and not external:
            end = next((i for i, line in enumerate(source[1:], 1) if line.strip() in {"---", "..."}), 0)
            names = [match[1] for line in source[1:end] if (match := SKILL_NAME.fullmatch(line))]
            require(path.name == "SKILL.md" and source and source[0].strip() == "---" and names == [ref[1:]],
                    f"候选 L{number} {ref} 的实际 Skill 入口身份不符")
        spans = call.get("lines")
        require(isinstance(spans, list) and spans, f"候选 L{number} {ref} 缺决定前实际读到的目标行段")
        target_body = markdown_body(source)
        for span in spans:
            require(isinstance(span, list) and len(span) == 2 and all(type(x) is int for x in span)
                    and 1 <= span[0] <= span[1] <= len(source), f"{ref} 的目标行段无效")
            for index in range(span[0], span[1] + 1):
                duplicated = prose_sentences(target_body.get(index, "")) & caller.keys()
                if duplicated:
                    duplicate_line = min(caller[sentence] for sentence in duplicated)
                    raise ValueError(f"候选 L{duplicate_line} 复述执行引用目标 {ref} L{index}")
        if package_target is not None and path != candidate_path and path.suffix == ".md":
            new_read = (origin is None or not re.fullmatch(DOCUMENT_PATH, origin[1]) or call.get("mapping"))
            if new_read or "read_cost" in call:
                try:
                    check_read_cost(root, call.get("read_cost"), review_body, record["file"], body[number],
                                    path.relative_to(boundary).as_posix(),
                                    f"候选 L{number} {ref}", package=boundary if boundary == skill_root else None)
                except (OSError, ValueError) as error:
                    read_cost_failures.append(str(error))
    if missing := sorted(expected.keys() - seen):
        number, ref = missing[0]
        raise ValueError(f"候选 L{number} {ref} 缺执行引用删项复核")
    if missing := sorted(source_files - source_seen):
        number, ref = missing[0]
        raise ValueError(f"原件 L{number} {ref} 缺候选引用或普通提及依据")
    require(not read_cost_failures, "\n".join(read_cost_failures))
    inline = record["reference_review"].get("inline_read_cost", [])
    require(isinstance(inline, list), "当前文件的阅读成本说明须为数组")
    for cost in inline:
        number = cost.get("line") if isinstance(cost, dict) else None
        require(type(number) is int and number in body, "当前文件的阅读成本未绑定实际条文")
        check_read_cost(root, cost, review_body, record["file"], body[number], None, f"候选 L{number}")


def review_inputs(root, record, file):
    paths, artifacts = checked_files(root, record.get("artifacts"), PARTS, "交审四件")
    verify_candidate(paths["candidate"], file)
    consumers = record.get("consumers")
    require(isinstance(consumers, dict), "须声明行为验收所用直接消费者")
    _, consumer_hashes = checked_files(root, consumers, set(consumers), "直接消费者")
    require("candidate" not in consumer_hashes, "candidate 是保留的行为验收输入")
    return paths, artifacts, consumer_hashes


def review_check_inputs(artifacts, consumers):
    return {
        "readthrough": artifacts,
        "entry": {"candidate": artifacts["candidate"], **consumers},
        "delivery": artifacts,
    }


def check_final(root, record, owners, file, original_digest):
    paths, artifacts, consumers = review_inputs(root, record, file)
    require(artifacts["original"] == original_digest, "交审原件与首稿冻结的原件指纹不一致")
    check_groups(root, record.get("group_runs"), owners, record["plan"]["mode"])
    checks = record.get("checks")
    require(isinstance(checks, dict) and set(checks) == {"readthrough", "entry", "delivery"},
            "缺少终稿试读、入口或交付检查回执")
    required = review_check_inputs(artifacts, consumers)
    for name, check in checks.items():
        require(isinstance(check, dict) and nonempty(check.get("owner")), f"{name} 缺少核验人")
        status = check.get("status")
        if name == "entry" and status == "bounded":
            require(nonempty(check.get("limit")), "入口验收缺少已核范围与待验证边界")
        else:
            require(status == "passed", f"{name} 还未通过")
        verify_evidence(root, check)
        require(check.get("inputs") == required[name], f"{name} 证据未绑定当前版本")
    require(checks["readthrough"]["owner"] not in {record["plan"]["author"], record["plan"]["writer"]},
            "终稿试读须由独立核验者执行")
    check_sentence_review(root, record.get("sentence_review"), artifacts)
    check_growth(root, record.get("sentence_review", {}).get("growth"),
                 paths, artifacts, checks["readthrough"]["owner"])
    check_execution_references(root, record, paths, artifacts)


def check_execution_references(root, record, paths, artifacts):
    authors = {record["plan"][role].strip() for role in ("author", "writer")}
    check_skill_calls(root, record.get("skill_calls"), paths, artifacts, record.get("upstream"), authors=authors)
    check_reference_review(root, record, paths, artifacts, authors)


def read_record(packet):
    record = json.loads(packet.read_text(encoding="utf-8"))
    require(isinstance(record, dict), "交接记录必须是 JSON 对象")
    return record


def changed_inputs(previous, current):
    return sorted(name for name in previous.keys() | current.keys() if previous.get(name) != current.get(name))


def review_impact(previous_packet, current_packet):
    previous = read_record(previous_packet)
    current = read_record(current_packet)
    file = current.get("file")
    require(nonempty(file) and file == previous.get("file"), "须比较同一待审文件的两次冻结")
    _, old_artifacts, old_consumers = review_inputs(previous_packet.parent, previous, file)
    _, new_artifacts, new_consumers = review_inputs(current_packet.parent, current, file)
    old_rules = previous.get("rule_inputs")
    new_rules = current.get("rule_inputs")
    for rules in (old_rules, new_rules):
        require(isinstance(rules, dict) and rules and all(
            isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)
            for digest in rules.values()
        ), "两次冻结均须提供实际规约指纹")

    artifacts = changed_inputs(old_artifacts, new_artifacts)
    consumers = changed_inputs(old_consumers, new_consumers)
    old_bindings = review_check_inputs(old_artifacts, old_consumers)
    new_bindings = review_check_inputs(new_artifacts, new_consumers)
    same_checks = {name: inputs == new_bindings[name] for name, inputs in old_bindings.items()}
    return {
        "file": file,
        "changed_artifacts": artifacts,
        "changed_consumers": consumers,
        "changed_rules": changed_inputs(old_rules, new_rules),
        "changed_upstream": previous.get("upstream") != current.get("upstream"),
        "changed_pairing": (previous.get("host"), previous.get("thread")) != (
            current.get("host"), current.get("thread")
        ),
        "rebind_checks": [name for name, unchanged in same_checks.items() if not unchanged],
        "unchanged_check_inputs": [name for name, unchanged in same_checks.items() if unchanged],
    }


def review_context(register, packet):
    record = read_record(packet)
    file, host, thread = (record.get(key) for key in ("file", "host", "thread"))
    require(all(nonempty(value) for value in (file, host, thread)), "交接记录缺少文件或会话配对")
    check_route(register, file, host, thread)
    paths, artifacts, consumers = review_inputs(packet.parent, record, file)
    rules = record.get("rule_inputs")
    require(isinstance(rules, dict) and rules, "缺少冻结规约指纹")
    checks = record.get("checks", {})
    require(isinstance(checks, dict), "三审回执须为对象")

    checkpoint = {}
    for name, inputs in review_check_inputs(artifacts, consumers).items():
        check = checks.get(name)
        if check is None:
            checkpoint[name] = {"status": "pending"}
            continue
        require(isinstance(check, dict) and nonempty(check.get("status")), f"{name} 缺回执状态")
        evidence = check.get("evidence")
        path = (packet.parent / evidence).resolve() if nonempty(evidence) else None
        summary = {
            "status": check["status"],
            "inputs_match": check.get("inputs") == inputs,
            "evidence_available": bool(path and path.is_file() and path.stat().st_size > 0),
        }
        if nonempty(check.get("owner")):
            summary["owner"] = check["owner"]
        if path:
            summary["evidence"] = str(path)
        if name == "entry" and check["status"] == "bounded" and nonempty(check.get("limit")):
            summary["limit"] = check["limit"]
        checkpoint[name] = summary

    sentence_review = record.get("sentence_review", {})
    growth_record = sentence_review.get("growth") if isinstance(sentence_review, dict) else None
    independent = checkpoint["readthrough"].get("owner")
    try:
        check_growth(packet.parent, growth_record, paths, artifacts, independent)
    except (ValueError, OSError) as error:
        growth = {"status": "pending", "reason": str(error)}
    else:
        growth = {"status": "passed"}

    return {
        "file": file,
        "handoff": str(packet.resolve()),
        "candidate_sha256": artifacts["candidate"],
        "artifacts": {
            name: {"path": str(path), "sha256": artifacts[name]} for name, path in paths.items()
        },
        "changed_rules": changed_inputs(rules, current_rule_inputs()),
        "checks": checkpoint,
        "growth": growth,
    }


def check_record(register, packet, mode):
    record = read_record(packet)
    file, host, thread = (record.get(key) for key in ("file", "host", "thread"))
    if mode == "skill-calls":
        require(nonempty(file), "跨 Skill 引用检查缺少对应文件")
        files = record.get("artifacts")
        require(isinstance(files, dict), "跨 Skill 引用检查缺少原件和候选")
        paths, artifacts = checked_files(packet.parent, {key: files.get(key) for key in ("original", "candidate")},
                                         {"original", "candidate"}, "跨 Skill 原件与候选")
        verify_candidate(paths["candidate"], file)
        plan = record.get("plan")
        authors = {plan[role].strip() for role in ("author", "writer")
                   if isinstance(plan, dict) and nonempty(plan.get(role))}
        check_skill_calls(packet.parent, record.get("skill_calls"), paths, artifacts,
                          record.get("upstream"), authors=authors)
        return
    require(all(nonempty(value) for value in (file, host, thread)), "交接记录缺少文件或会话配对")
    check_route(register, file, host, thread)
    check_rule_inputs(record)
    if mode == "dispatch":
        ledger = register.read_text(encoding="utf-8")
        if MARKER.search(ledger):
            _, window = read_window(ledger)
            require(file in window["files"], f"审阅窗口未预约：{file}")
        return
    plan = record.get("plan")
    require(isinstance(plan, dict) and all(nonempty(plan.get(role))
            for role in ("author", "writer", "shared_checker")),
            "缺少作者、合成写回人或共用检查负责人")
    owners = planned_groups(plan)
    paths, fingerprints = checked_files(packet.parent, plan.get("first_draft"), PARTS - {"review"}, "首稿冻结")
    verify_candidate(paths["candidate"], file)
    if mode == "review":
        check_final(packet.parent, record, owners, file, fingerprints["original"])
    elif mode == "references":
        final_paths, final_artifacts, _ = review_inputs(packet.parent, record, file)
        require(final_artifacts["original"] == fingerprints["original"], "交审原件与首稿冻结的原件指纹不一致")
        check_execution_references(packet.parent, record, final_paths, final_artifacts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    stages = parser.add_subparsers(dest="stage", required=True)
    for stage in ("dispatch", "plan", "references", "review"):
        command = stages.add_parser(stage)
        command.add_argument("register", type=Path)
        command.add_argument("packet", type=Path)
    stages.add_parser("skill-calls").add_argument("packet", type=Path)
    stages.add_parser("rule-inputs")
    impact = stages.add_parser("review-impact", help="比较两次冻结的实物和规则输入")
    impact.add_argument("previous", type=Path)
    impact.add_argument("packet", type=Path)
    context = stages.add_parser("review-context", help="读取单文件冻结版的三审接续要点")
    context.add_argument("register", type=Path)
    context.add_argument("packet", type=Path)
    args = parser.parse_args()
    try:
        if args.stage == "rule-inputs":
            print(json.dumps(current_rule_inputs(), ensure_ascii=False, indent=2))
            return
        if args.stage == "review-impact":
            print(json.dumps(review_impact(args.previous, args.packet), ensure_ascii=False, indent=2))
            return
        if args.stage == "review-context":
            print(json.dumps(review_context(args.register, args.packet), ensure_ascii=False, indent=2))
            return
        check_record(getattr(args, "register", None), args.packet, args.stage)
    except (ValueError, OSError) as error:
        parser.exit(1, f"[FAIL] {error}\n")
    print(f"[PASS] pstack {args.stage} 检查")


if __name__ == "__main__":
    main()
