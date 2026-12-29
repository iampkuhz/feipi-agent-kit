"""按用例 ID 输出独立执行者可见的原始请求，不输出题名、参考稿或判据。"""
from pathlib import Path
import argparse
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent


def request(case):
    prompt = case["prompt"].encode("utf-8")
    if "scenario_file" in case:
        path = (ROOT / case["scenario_file"]).resolve()
        if "input_file" in case or not path.is_relative_to(ROOT / "scenarios") or path.suffix != ".md":
            raise ValueError("构造材料须单独放在 scenarios 目录中")
        return prompt + b"\n\n" + path.read_bytes()
    if "input_file" not in case:
        return prompt
    path = (ROOT / case["input_file"]).resolve()
    record = (ROOT / case["provenance_file"]).resolve()
    if not path.is_relative_to(ROOT) or not record.is_relative_to(ROOT):
        raise ValueError("输入快照或来源记录越出评估目录")
    source = path.read_bytes()
    info = json.loads(record.read_text(encoding="utf-8"))
    if hashlib.sha256(source).hexdigest() != info["input_sha256"]:
        raise ValueError("原文与登记快照不一致")
    return prompt + b"\n\n" + source


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_id", help="cases.json 中的用例 ID")
    args = parser.parse_args()
    cases = json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))["cases"]
    matched = [case for case in cases if case["id"] == args.case_id]
    if len(matched) != 1:
        parser.error("用例 ID 不存在或重复")
    try:
        material = request(matched[0])
    except (OSError, KeyError, ValueError) as exc:
        parser.error(f"无法准备执行材料：{exc}")
    sys.stdout.buffer.write(material)
