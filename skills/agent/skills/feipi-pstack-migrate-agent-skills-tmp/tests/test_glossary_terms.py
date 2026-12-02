from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


LOADER = Path(__file__).resolve().parents[1] / "scripts" / "load_glossary_terms.py"


class GlossaryTermsTests(unittest.TestCase):
    def test_stdout_contains_only_terms_in_csv_order(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scripts = root / "scripts"
            scripts.mkdir()
            references = root / "references"
            references.mkdir()
            loader = scripts / LOADER.name
            shutil.copyfile(LOADER, loader)
            (references / "glossary.csv").write_bytes(
                'term,definition,notes\r\n'
                'Hillclimb,"简释里有逗号, 和\r\n换行",备注\r\n'
                '\r\n'
                '"base, head",第二个简释,额外信息\r\n'.encode("utf-8-sig")
            )

            result = subprocess.run(
                [sys.executable, str(loader)], cwd=scripts, capture_output=True,
                check=True, encoding="utf-8",
            )

        self.assertEqual(result.stdout, "Hillclimb\nbase, head\n")
        self.assertEqual(result.stderr, "")
