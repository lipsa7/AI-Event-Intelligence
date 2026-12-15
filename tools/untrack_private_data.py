"""Stop publishing the app's local databases on GitHub, keeping them on your computer (v13.46, 14 Dec 2026).

    python tools/untrack_private_data.py          # then: git commit -m "stop tracking local databases" && git push

The repository is public. Research of 13 Dec found the run databases committed to it - saved reports, telemetry,
forecasts, evaluations and user feedback (data/*.sqlite3, data/*.db). They change after every run and some hold
personal material. This runs `git rm --cached` on each one: Git stops tracking it, the file STAYS on your disk,
and .gitignore (data/*.sqlite3, data/*.db) keeps it from being added again. The ratings file
(data/insight_review_90.csv) stays tracked: the tests and the ranking model read it.

Note: the files remain in the repository's history. If any of them ever held something secret, rotate that
secret; removing history needs a separate tool (git filter-repo).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = ("data/*.sqlite3", "data/**/*.sqlite3", "data/*.db", "data/**/*.db")


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files", *PATTERNS], cwd=ROOT, capture_output=True, text=True, check=True)
    return [line for line in out.stdout.splitlines() if line.strip()]


def main() -> int:
    files = tracked()
    if not files:
        print("No database files are tracked. Nothing to do.")
        return 0
    subprocess.run(["git", "rm", "--cached", "--quiet", "--", *files], cwd=ROOT, check=True)
    print("Stopped tracking (still on your disk):")
    for f in files:
        print("  " + f)
    print('\nNow run: git commit -m "stop tracking local databases" && git push')
    return 0


if __name__ == "__main__":
    sys.exit(main())
