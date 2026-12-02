from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from count_review_tokens import count_review
import count_tokens


class ByteTokenizer:
    name = "fixture"

    def encode_ordinary(self, text):
        return list(text.encode("utf-8"))


class ReviewTokenTests(unittest.TestCase):
    def test_group_order_may_differ_across_sides(self):
        groups = [
            {"title": "first", "english": [1, 1], "chinese": [2, 2]},
            {"title": "second", "english": [2, 2], "chinese": [1, 1]},
        ]
        with patch.object(count_tokens, "version", return_value="fixture-version"):
            result = count_review("A\nB\n", "乙\n甲\n", groups, ByteTokenizer())
        self.assertEqual(result["groups"][0]["chinese_lines"], [2, 2])
        groups[1]["chinese"] = [2, 2]
        with self.assertRaisesRegex(ValueError, "重叠或遗漏"):
            count_review("A\nB\n", "乙\n甲\n", groups, ByteTokenizer())

    def test_bilingual_review_keeps_group_result_and_encodes_the_whole_text(self):
        class BoundaryTokenizer(ByteTokenizer):
            def encode_ordinary(self, text):
                return [1] if text == "a\nb\n" else super().encode_ordinary(text)

        groups = [
            {"title": "first", "english": [1, 1], "chinese": [1, 1]},
            {"title": "removed", "english": [2, 2], "chinese": None},
        ]
        with patch.object(count_tokens, "version", return_value="fixture-version"):
            result = count_review("a\nb\n", "中\n", groups, BoundaryTokenizer())

        self.assertEqual(result["total"], {
            "english": 1, "chinese": 4, "difference": 3, "change_percent": 300.0,
        })
        self.assertEqual(result["groups"][1], {
            "title": "removed", "english_lines": [2, 2], "chinese_lines": None,
            "english": 2, "chinese": 0, "difference": -2, "change_percent": -100.0,
        })


if __name__ == "__main__":
    unittest.main()
