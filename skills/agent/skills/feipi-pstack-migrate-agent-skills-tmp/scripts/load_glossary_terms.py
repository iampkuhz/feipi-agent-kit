#!/usr/bin/env python3
"""逐行输出迁移术语表中的英文名称。"""

import csv
from pathlib import Path
import sys


GLOSSARY = Path(__file__).resolve().parents[1] / "references" / "glossary.csv"


def main():
    try:
        with GLOSSARY.open(encoding="utf-8-sig", newline="") as source:
            rows = csv.reader(source, strict=True)
            if next(rows, [])[:1] != ["term"]:
                raise ValueError("第一列的表头须为 term")
            terms = [row[0] for row in rows if row and row[0].strip()]
    except (OSError, ValueError, csv.Error) as error:
        print(f"读取术语表 {GLOSSARY} 失败。{error}", file=sys.stderr)
        return 1

    for term in terms:
        print(term)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
