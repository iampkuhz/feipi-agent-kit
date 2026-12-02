"""Test the Kit's icon catalog maintenance tools."""

from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/repo"))
from discover_cursor_icons import NAME_MARKERS, discover
from render_skill_icon import draw
from skill_icon_catalog import cursor_names, search_cursor


class IconToolTests(unittest.TestCase):
    def test_discovery_tracks_actual_badge_consumers_in_both_layouts(self):
        names = sorted(NAME_MARKERS | {f"fixture-{index}" for index in range(35)} | {"latency-watch"})
        packed = " ".join("0" + name for name in names)
        glyphs = f'"cursor-icons.ts";data="{packed}",list=decode(data);'
        legacy = glyphs + 'badge=list;function accepts(e){return badge.includes(e)}'
        self.assertEqual(discover(legacy.encode()), names)
        host = ('import{CURSOR_ICON_NAMES$x as glyphs}from"./workbench.anysphere-ui.js";'
                'badges=new Set(glyphs);function accepts(e){return badges.has(e)}').encode()
        exported = (glyphs + 'export{list as CURSOR_ICON_NAMES$x}').encode()
        self.assertEqual(discover(host, exported), names)
        additions = set(names) - set(cursor_names())
        self.assertEqual(search_cursor(sorted(additions), ["latency watch"])[0]["id"], "latency-watch")
        with self.assertRaisesRegex(ValueError, "无法确认"):
            discover(host.replace(b"badges.has(e)", b"true"), exported)

    def test_style_uses_the_common_canvas_and_white_primary_stroke(self):
        svg = ET.fromstring(draw("M7 8h18v16H7Z", "M9 16h14", "blue"))
        self.assertEqual(svg.get("viewBox"), "0 0 32 32")
        self.assertEqual(svg[0].get("rx"), "8")
        self.assertEqual(svg[1].get("stroke-width"), "2.15")
        self.assertEqual(svg[1][0].get("stroke"), "#fff")
        self.assertEqual(len(svg[1]), 2)


if __name__ == "__main__":
    unittest.main()
