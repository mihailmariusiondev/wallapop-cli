#!/usr/bin/env python3
"""Check or regenerate the command help block in the README."""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def update_readme(check):
    help_text = subprocess.check_output(
        [sys.executable, str(ROOT / "wallapop"), "--help"], cwd=ROOT, text=True
    ).rstrip()
    start = "<!-- command-inventory:start -->"
    end = "<!-- command-inventory:end -->"
    readme = ROOT / "README.md"
    current = readme.read_text(encoding="utf-8")
    block = f"{start}\n```text\n{help_text}\n```\n{end}"
    updated, count = re.subn(re.escape(start) + r".*?" + re.escape(end),
                             lambda _: block, current, flags=re.S)
    if count != 1:
        raise SystemExit("README must contain one command inventory block")
    if updated != current:
        if check:
            raise SystemExit("README command inventory is stale. Run scripts/command-inventory.py --readme.")
        readme.write_text(updated, encoding="utf-8")


def main():
    os.environ.pop("CLI_NO_ACTIONS", None)
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--readme", action="store_true", help="regenerate the README help")
    mode.add_argument("--check", action="store_true", help="fail if the README help is stale")
    args = parser.parse_args()
    update_readme(args.check)


if __name__ == "__main__":
    main()
