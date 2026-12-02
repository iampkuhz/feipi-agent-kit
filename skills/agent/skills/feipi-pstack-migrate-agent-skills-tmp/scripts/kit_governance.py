"""Locate shared governance tools for commands run from the Kit root."""
from pathlib import Path
import sys


def load_governance_scripts():
    root = Path.cwd()
    scripts = root / "skills/agent/skills/feipi-skill-govern/scripts"
    if not (root / "workbench").is_file() or not (scripts / "validate.sh").is_file():
        raise SystemExit("请从本轮 Feipi Agent Kit 项目根执行迁移检查。")
    sys.path.insert(0, str(scripts))
