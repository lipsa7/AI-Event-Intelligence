"""Break-it check (v13.48): prove each requirement's test would catch its code being removed.

    python tools/break_it.py

For every entry in tests/acceptance/mutations.json, a temporary copy of the project's code gets that one change
(the code that meets the requirement removed or flipped) and the requirement's test is run there. It must FAIL.
If it passes, the test does not protect the requirement and the check fails. Your folder is never changed.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {"venv", ".venv", "data", ".git", "output", "reports", "docs", "research_notes", "frontend", "pages",
        "__pycache__", ".pytest_cache", "node_modules"}


def _copy(dst: Path) -> None:
    """The project's code into dst (no venv, data, docs or zips)."""
    dst.mkdir(parents=True, exist_ok=True)
    for src in ROOT.iterdir():
        if src.name in SKIP or src.suffix in {".zip", ".pdf"}:
            continue
        if src.is_dir():
            shutil.copytree(src, dst / src.name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        elif src.is_file():
            shutil.copy2(src, dst / src.name)


def _pytest(cwd: Path, test: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-rf", "-p", "no:cacheprovider", test],
                          cwd=cwd, capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))


def main() -> int:
    spec = json.loads((ROOT / "tests" / "acceptance" / "mutations.json").read_text(encoding="utf-8"))
    results, ok = [], True
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "base"
        _copy(base)
        # v13.48 bug check: the unchanged copy must PASS each test first - otherwise a copy that cannot even import
        # would make every removal look "caught"
        for test in sorted({m["test"] for m in spec["mutations"]}):
            run = _pytest(base, test)
            if run.returncode != 0:
                print(f"BASELINE FAILS for {test} on the unchanged copy - fix that first:\n{run.stdout[-1500:]}")
                return 1
        for m in spec["mutations"]:
            work = Path(tmp) / "work"
            if work.exists():
                shutil.rmtree(work)
            shutil.copytree(base, work)
            target = work / m["file"]
            text = target.read_text(encoding="utf-8")
            if text.count(m["find"]) != 1:
                results.append((m["id"], m["what"], "CODE NOT FOUND - the mutation no longer matches; update it"))
                ok = False
                continue
            target.write_text(text.replace(m["find"], m["replace"]), encoding="utf-8")
            run = _pytest(work, m["test"])
            caught = run.returncode == 1 and "FAILED " in run.stdout   # a real test failure, not an import error
            ok &= caught
            results.append((m["id"], m["what"], "caught (test failed)" if caught else
                            "NOT CAUGHT - " + ("the test passed" if run.returncode == 0 else "error, not a test failure")))
    print("BREAK-IT CHECK (each requirement's code removed in a temporary copy; its test must fail)")
    for rid, what, verdict in results:
        print(f"  {rid:4} {what:58} {verdict}")
    print("ALL CAUGHT" if ok else "SOME NOT CAUGHT - those tests do not protect their requirement")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
