import json
import os
import struct
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_migration import load_manifest, validate
from check_standalone_review import LocalReferences


class StandaloneReviewTests(unittest.TestCase):
    def test_finds_local_targets_but_ignores_quoted_source_and_web_links(self):
        parser = LocalReferences()
        file_uri = Path(__file__).resolve().with_name("candidate.md").as_uri()
        parser.feed(
            '<a href="../candidate.md">候选实物</a><a href="#candidate">候选全文</a>'
            f'<a href="{file_uri}">绝对文件</a>'
            '<img src="evidence.png" alt="证据">'
            '<pre>[候选实物](../candidate.md)</pre>'
            '<a href="https://example.com/evidence">证据</a>'
        )
        self.assertEqual(parser.targets, [
            "../candidate.md", "#candidate", file_uri, "evidence.png"
        ])


class MigrationReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.root = root
        self.upstream = root / "upstream"
        self.upstream.mkdir()
        (self.upstream / "playbook.md").write_text("call a driver\n", encoding="utf-8")
        self.install = root / "install"
        self.caller = "feipi-code-repair-bug"
        self.target = "feipi-code-verify-behavior"
        self.skills = []
        for name in (self.caller, self.target):
            source = Path("skills/engineering") / name
            self.skills.append({"name": name, "path": str(source)})
            for destination in (root / source, self.install / name):
                destination.mkdir(parents=True)
                (destination / "SKILL.md").write_text(
                    f"---\nname: {name}\ndescription: Same words near both titles\n---\n# Skill\n",
                    encoding="utf-8",
                )
        self.dep = {
            "id": "driver", "caller": self.caller, "source": "playbook.md#L1",
            "kind": "skill", "behavior": "Run original path", "disposition": "adapt",
            "target": self.target, "missing": "Report live verification blocked",
            "verification": "Exercise the fixture in isolated install",
        }
        self.manifest = {"schema_version": 1, "upstream_revision": "a" * 40,
                         "skills": self.skills, "dependencies": [self.dep]}

    def inspect(self):
        return validate(self.manifest, self.root, self.install, self.upstream)

    def test_exact_bindings_with_similar_description(self):
        other = self.install / "feipi-code-verify-alternative"
        other.mkdir()
        (other / "SKILL.md").write_bytes((self.install / self.target / "SKILL.md").read_bytes())
        self.assertIn("driver", self.inspect())
        (self.install / self.target / "SKILL.md").unlink()
        with self.assertRaisesRegex(ValueError, "安装入口"):
            self.inspect()

    def test_preserves_upstream_frontmatter_values_on_real_migration_path(self):
        original = self.upstream / "SKILL.md"
        source = self.root / self.skills[0]["path"] / "SKILL.md"
        installed = self.install / self.caller / "SKILL.md"
        metadata = (
            'disable-model-invocation: true\nicon: crown\ncolor: yellow\nmetadata:\n  size: 2\n'
            'hint: |-\n  before\n\n  # literal text\n  after\n'
        )
        original.write_text(f"---\nname: upstream\ndescription: Original\n{metadata}---\n")
        candidate = source.read_text().replace("\n---\n", "\n" + metadata + "---\n", 1)
        source.write_text(candidate)
        installed.write_text(candidate)
        self.skills[0]["frontmatter"] = {"source": "SKILL.md", "adapted": ["name", "description"]}
        self.assertIn("driver", self.inspect())
        for old, new in (
            ("disable-model-invocation: true", 'disable-model-invocation: "true"'),
            ("icon: crown\n", ""),
            ("color: yellow", "color: green"),
            ("size: 2", 'size: "2"'),
            ("  before\n\n", "  before\n"),
            ("  # literal text\n", ""),
        ):
            with self.subTest(old=old, new=new):
                changed = candidate.replace(old, new)
                source.write_text(changed)
                installed.write_text(changed)
                with self.assertRaisesRegex(ValueError, "未原样保留上游 Frontmatter"):
                    self.inspect()
        source.write_text(candidate)
        installed.write_text(candidate.replace("icon: crown\n", ""))
        with self.assertRaisesRegex(ValueError, "安装包 Frontmatter"):
            self.inspect()

    def test_cycle_and_unknown_project_reference(self):
        self.manifest["dependencies"].append(
            dict(self.dep, id="back", caller=self.target, target=self.caller))
        with self.assertRaisesRegex(ValueError, "调用有循环"):
            self.inspect()
        self.manifest["dependencies"].pop()
        self.dep.update(kind="project", target="missing")
        with self.assertRaisesRegex(ValueError, "未知项目入口"):
            self.inspect()
        self.dep.update(target="verification")
        self.assertIn("driver", self.inspect())

    def test_blocked_driver_stays_visible(self):
        self.dep.update(kind="host", disposition="blocked", target="live browser")
        self.assertEqual(self.inspect()["driver"]["disposition"], "blocked")

    def test_reserved_skill_requires_matching_inline_markers_at_both_call_sites(self):
        caller = self.root / self.skills[0]["path"]
        entry = caller / "SKILL.md"
        playbook = caller / "opening.md"
        baseline = entry.read_text(encoding="utf-8")
        location = f"SKILL.md#L{len(baseline.splitlines()) + 1}"
        reserved = "feipi-engineering-clean-code-diff"
        mark = chr(96)
        dollar = "$"
        marker = f"{mark}{dollar}{reserved}{mark}"
        entry.write_text(baseline + f"{marker} 待接通\n", encoding="utf-8")
        playbook.write_text(f"{marker} 待接通\n", encoding="utf-8")

        def inspect_source():
            return validate(self.manifest, self.root, upstream_root=self.upstream)

        self.dep.update(disposition="blocked", references=[location, "opening.md#L1"])
        for invalid_target in ("", "cursor-team-kit/skills/deslop/SKILL.md"):
            self.dep["target"] = invalid_target
            with self.assertRaisesRegex(ValueError, "缺少 target|预留或实际 Feipi Skill ID"):
                inspect_source()
        self.dep["target"] = reserved
        self.assertEqual(inspect_source()["driver"]["disposition"], "blocked")

        for broken, issue in (
            (f"{mark}{reserved}{mark} 待接通", "行内|反引号"),
            (f"{dollar}{reserved} 待接通", "行内|反引号"),
            (f"{mark}{dollar}feipi-engineering-clean-other-diff{mark} 待接通", "行内|反引号"),
            (marker, "状态不符"),
        ):
            with self.subTest(broken=broken):
                playbook.write_text(broken + "\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, issue):
                    inspect_source()

        fence = mark * 3
        for sample in (f"<!-- {marker} 待接通 -->", f"{fence}md {marker} 待接通"):
            playbook.write_text(sample + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                inspect_source()
        playbook.write_text(marker + "（上游 Skill，待接通）\n", encoding="utf-8")
        self.assertEqual(inspect_source()["driver"]["disposition"], "blocked")
        playbook.write_text(f"{fence}text\n{marker} 待接通\n{fence}\n", encoding="utf-8")
        self.dep["references"] = [location, "opening.md#L2"]
        with self.assertRaisesRegex(ValueError, "应定位实际正文引用"):
            inspect_source()
        del self.dep["references"]
        self.assertEqual(inspect_source()["driver"]["disposition"], "blocked")

        actual_marker = f"{mark}{dollar}{self.target}{mark}"
        self.dep.update(disposition="reuse", target=self.target, references=[location, "opening.md#L1"])
        playbook.write_text(actual_marker + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "行内|反引号"):
            inspect_source()
        entry.write_text(baseline + actual_marker + " 待接通\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "状态不符"):
            inspect_source()
        entry.write_text(baseline + actual_marker + "\n", encoding="utf-8")
        installed_caller = self.install / self.caller
        (installed_caller / entry.name).write_bytes(entry.read_bytes())
        installed_playbook = installed_caller / playbook.name
        installed_playbook.write_bytes(playbook.read_bytes())
        self.assertEqual(self.inspect()["driver"]["target"], self.target)
        installed_playbook.write_text(f"{marker} 待接通\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "行内|反引号"):
            self.inspect()

    def test_reads_one_marked_manifest_from_markdown_checklist(self):
        checklist = self.root / "followups.md"
        fence = chr(96) * 3
        record = f"{fence}json migration-manifest\n{json.dumps(self.manifest)}\n{fence}\n"
        checklist.write_text(f"# 待接通\n\n{fence}json\n{{}}\n{fence}\n\n{record}", encoding="utf-8")
        self.assertEqual(load_manifest(checklist), self.manifest)
        checklist.write_text(record + "\n" + record, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "需要一个"):
            load_manifest(checklist)

    def test_rejects_paths_in_source_even_before_install(self):
        caller = self.root / self.skills[0]["path"]
        config = caller / "runtime.yml"
        for location, issue in (
            ("~/.cursor/projects/project", "依赖 IDE"),
            ("./.cursor/rules/models.mdc", "依赖 IDE"),
            ("$PROJECT/.vscode/tasks.json", "依赖 IDE"),
            (r"$PROJECT\.idea\workspace.xml", "依赖 IDE"),
            ("$HOME/Downloads/plugins/control-ui", "个人上游目录"),
            ("project.code-workspace", "依赖 IDE"),
            ("/" + "Users/alice/work/repo", "固定机器"),
            ("D:" + r"\scratch\repo", "Windows 盘符"),
            ("D:" + r"\\scratch\\repo", "Windows 盘符"),
            ("file:" + "//localhost/data/notes", "本机 URI"),
            (r"\\share\workspace\notes", "固定网络共享"),
        ):
            with self.subTest(location=location):
                config.write_text(f'root: "{location}"\n', encoding="utf-8")
                with self.assertRaisesRegex(ValueError, issue):
                    validate(self.manifest, self.root, upstream_root=self.upstream)

    def test_rejects_installed_path_and_manifest_host_target(self):
        caller = self.install / self.caller
        extensionless = caller / "use-driver"
        extensionless.write_text("Open ~/.codex/sessions/ first.", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "use-driver:1"):
            self.inspect()
        extensionless.unlink()
        self.dep.update(kind="sibling", target="Downloads/plugins/control-ui")
        with self.assertRaisesRegex(ValueError, "driver 的目标入口"):
            self.inspect()

    def test_allows_anchored_paths_and_upstream_only_evidence(self):
        for caller in (self.root / self.skills[0]["path"], self.install / self.caller):
            (caller / "references").mkdir()
            (caller / "references/driver.md").write_text(
                'Read the project binding for docs/verify.md.\n'
                'Read "${PROJECT_ROOT}/opt/drivers/start".\n'
                'See https://example.org/.vscode/task for upstream context.\n',
                encoding="utf-8",
            )
        source_maintenance = self.root / self.skills[0]["path"] / "maintenance"
        source_maintenance.mkdir()
        (source_maintenance / "audit.md").write_text("Original: ~/.cursor/projects", encoding="utf-8")
        (self.upstream / "playbook.md").write_text("Original: ~/.cursor/projects", encoding="utf-8")
        (self.install / self.caller / ".feipi-agent-kit-source").write_text(
            "/" + "Users/author/kit/skills", encoding="utf-8",
        )
        self.dep.update(kind="bundled", target="references/driver.md")
        self.assertIn("driver", self.inspect())

    def test_rejects_missing_bundled_resource(self):
        self.dep.update(kind="bundled", target="references/driver.md")
        with self.assertRaisesRegex(ValueError, "不存在"):
            self.inspect()

    def test_rejects_symlink_to_machine_local_resource(self):
        path = self.root / "external-driver"
        path.mkdir()
        caller = self.root / self.skills[0]["path"]
        link = caller / "driver"
        link.symlink_to(path, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "超出 Skill 根目录"):
            validate(self.manifest, self.root, upstream_root=self.upstream)
        link.unlink()
        link.symlink_to(caller / "SKILL.md")
        with self.assertRaisesRegex(ValueError, "绝对符号链接"):
            validate(self.manifest, self.root, upstream_root=self.upstream)

    def test_source_library_icon_matches_installation_as_a_real_file(self):
        (self.root / "skills/registry.yaml").touch()
        (self.root / "workbench").touch()
        library = self.root / "assets/skill-icons"
        library.mkdir(parents=True)
        png = library / "icon.png"
        png.write_bytes(bytes.fromhex("89504e470d0a1a0a0000000d49484452") + struct.pack(">II", 256, 256))
        caller = self.root / self.skills[0]["path"]
        (caller / "agents").mkdir()
        (caller / "agents/openai.yaml").write_text(
            "interface:\n  icon_small: ./assets/icon.png\n  icon_large: ./assets/icon.png\n",
            encoding="utf-8",
        )
        link = caller / "assets/icon.png"
        link.parent.mkdir()
        link.symlink_to(os.path.relpath(png, link.parent))
        installed = self.install / self.caller / "assets/icon.png"
        installed.parent.mkdir()
        installed.write_bytes(png.read_bytes())
        self.assertIn("driver", self.inspect())
        undeclared = link.with_name("stray.png")
        undeclared.symlink_to(os.readlink(link))
        with self.assertRaisesRegex(ValueError, "未登记的图库链接"):
            self.inspect()


if __name__ == "__main__":
    unittest.main()
