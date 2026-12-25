"""Install the commit check (v13.48): before every commit, the owner's requirements are checked.

    python tools/install_hooks.py        # once; re-run after cloning

Writes .git/hooks/pre-commit. It runs tools/requirements_check.py with the project's Python (venv first). If a
requirement fails, its test is missing, or a locked test changed, the commit is refused - for every session,
assistant or person. It cannot be talked around: it is a program, not an instruction (Anthropic's Claude Code
guidance: rules that must always hold belong in hooks, not in instructions).
"""
from __future__ import annotations

import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = """#!/bin/sh
# v13.48 commit check - installed by tools/install_hooks.py
cd "$(git rev-parse --show-toplevel)" || exit 1
for py in venv/Scripts/python.exe venv/bin/python python3 python; do
  if "$py" -c "import pytest" >/dev/null 2>&1; then
    "$py" tools/requirements_check.py
    exit $?
  fi
done
echo "COMMIT REFUSED: no Python with pytest found to check the owner's requirements."
echo "Commit from a terminal where the project's venv is available."
exit 1
"""


def main() -> int:
    hooks = ROOT / ".git" / "hooks"
    if not hooks.is_dir():
        print("Not a git checkout (.git/hooks missing). Nothing installed.")
        return 1
    target = hooks / "pre-commit"
    target.write_text(HOOK, encoding="utf-8", newline="\n")
    target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(f"Installed {target}. Every commit now runs: python tools/requirements_check.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
