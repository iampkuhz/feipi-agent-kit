#!/usr/bin/env python3
"""Render the Pstack migration progress view from the current Kit worktree."""

import csv
from html import escape
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile

from review_window import read_window, report


MAINTENANCE = Path("docs", "maintenance", "pstack")
OUTPUT = Path("tmp/pstack-progress/migration-progress.html")
GROUP_NAMES = {
    "feiteto-runtime": "Feiteto 包内代码与测试",
    "principles-benchmark": "原则与 Benchmark",
    "statechart": "Statechart",
    "engineering-skills": "独立工程与写作 Skill",
    "plugin-docs": "文档与插件元数据",
}


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True)


def inventory_stats(path):
    groups = {}
    seen = set()
    with path.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            upstream = row["upstream_path"]
            if not upstream or upstream in seen:
                raise ValueError(f"逐路径台账缺路径或路径重复：{upstream}")
            seen.add(upstream)
            counts = groups.setdefault(row["group"], [0, 0, 0, 0])
            counts[0] += 1
            if row["disposition"] in {"exclude", "有据不入库"}:
                counts[2] += 1
            elif row["published_path"]:
                counts[1] += 1
            else:
                counts[3] += 1
    if not groups:
        raise ValueError("逐路径台账没有进度数据")
    return groups


def next_actions(path):
    _, section, content = path.read_text(encoding="utf-8").partition("\n## 现状判断与下一步\n")
    actions = [line[2:].replace("`", "") for line in content.split("\n## ", 1)[0].splitlines()
               if line.startswith("- ")]
    if not section or not actions:
        raise ValueError("看板维护页缺现状判断与下一步")
    return actions


def render(root):
    sources = root / MAINTENANCE
    groups = inventory_stats(sources / "pstack-path-inventory.tsv")
    _, window = read_window((sources / "file-review-register.md").read_text(encoding="utf-8"))
    review = report(window)
    actions = next_actions(sources / "progress-view.md")
    head = git(root, "rev-parse", "HEAD").strip()
    staged = git(root, "diff", "--cached", "--name-only", "-z", "--",
                 "skills/feitato", str(MAINTENANCE)).rstrip("\0").split("\0")
    staged = [path for path in staged if path]
    head_paths = set(git(root, "ls-tree", "-r", "--name-only", "-z", head, "--",
                         "skills/feitato").split("\0"))

    rows = "".join(
        f"<tr><th scope=\"row\">{escape(GROUP_NAMES.get(group, group))}</th>"
        + "".join(f"<td>{count}</td>" for count in counts) + "</tr>"
        for group, counts in groups.items()
    )
    totals = [sum(column) for column in zip(*groups.values())]
    entries = []
    for name in ("feitato-control-ui", "feitato-control-cli", "feitato-build-bot-ui"):
        path = f"skills/feitato/{name}/SKILL.md"
        labels = []
        if path in head_paths:
            labels.append("HEAD 已入库")
        if path in staged:
            labels.append("有暂存变更")
        if not (root / path).is_file():
            labels.append("工作区已移除" if path in head_paths else "工作区无此入口")
        if not labels:
            labels.append("工作区存在，待入库")
        entries.append(f"<li><code>{name}</code> <span>{' · '.join(labels)}</span></li>")
    action_items = "".join(f"<li>{escape(action)}</li>" for action in actions)
    staged_items = "".join(f"<li><code>{escape(path)}</code></li>" for path in staged)
    paused = "批次暂停" if review["paused"] else "窗口未暂停"
    return f"""<!doctype html>
<html lang="zh-Hans">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pstack 迁移进度与下一步</title>
<style>
  :root {{ color-scheme: light dark; font: 16px/1.55 system-ui, sans-serif; }}
  body {{ margin: 0; background: Canvas; color: CanvasText; }}
  main {{ max-width: 58rem; margin: auto; padding: clamp(1rem, 4vw, 2.5rem); }}
  h1 {{ font-size: clamp(1.65rem, 5vw, 2.45rem); margin: .5rem 0; }}
  h2 {{ font-size: 1.15rem; margin: 0 0 .65rem; }}
  section {{ margin-top: 1rem; border: 1px solid GrayText; border-radius: 12px; padding: 1rem; }}
  table {{ border-collapse: collapse; width: 100%; font-size: .92rem; }}
  th, td {{ padding: .4rem .25rem; text-align: right; border-bottom: 1px solid GrayText; }}
  th:first-child {{ text-align: left; }}
  ul, ol {{ padding-left: 1.25rem; margin: .35rem 0; }}
  li + li {{ margin-top: .35rem; }}
  code {{ overflow-wrap: anywhere; }}
  footer {{ margin-top: 1rem; font-size: .88rem; }}
</style>
<main>
  <a href="http://127.0.0.1:8896/">返回思维导图</a>
  <h1>Pstack 迁移进度与下一步</h1>
  <p>Kit HEAD <code>{escape(head[:12])}</code> · Feitato 与 Pstack 暂存 <strong>{len(staged)}</strong> 个路径</p>
  <section>
    <h2>现状判断与下一步</h2>
    <ol>{action_items}</ol>
  </section>
  <section>
    <h2>五组上游路径处置</h2>
    <p>已定位表示台账已有承接路径。各项的发布状态以 Git 为准。</p>
    <table>
      <thead><tr><th>组别</th><th>总计</th><th>已定位</th><th>排除</th><th>待定位</th></tr></thead>
      <tbody>{rows}</tbody>
      <tfoot><tr><th scope="row">合计</th>{''.join(f'<td>{n}</td>' for n in totals)}</tr></tfoot>
    </table>
  </section>
  <section>
    <h2>关键入口与审阅窗口</h2>
    <ul>{''.join(entries)}</ul>
    <p>单文件批次 <code>{escape(review["batch"])}</code> · {paused} · 占用
      {review["occupied"]}/{review["limit"]} · 待审 {len(review["review_ready"])} · 受阻 {len(review["blocked"])}</p>
    <details><summary>本工作区暂存路径（{len(staged)}）</summary>
      <ul>{staged_items}</ul>
    </details>
  </section>
  <footer>基于 Kit 的逐路径台账、文件审阅台账和现状判断。人工审阅以正式 Git diff 为准。</footer>
</main>
"""


def main():
    root = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
    rendered = render(root)
    output = root / OUTPUT
    output.parent.mkdir(parents=True, exist_ok=True)
    if not output.is_file() or output.read_text(encoding="utf-8") != rendered:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as file:
            staging = Path(file.name)
            try:
                file.write(rendered)
                file.close()
                staging.replace(output)
            finally:
                staging.unlink(missing_ok=True)
    print(output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"无法刷新 Pstack 看板：{error}")
