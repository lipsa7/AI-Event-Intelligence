"""R7 - no keys in code; run databases not on the public repo (REQUIREMENTS.md R7). Locked."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KEY = re.compile(r"AIza[0-9A-Za-z_\-]{30,}|gsk_[0-9A-Za-z]{30,}|sk-[A-Za-z0-9]{32,}|ghp_[0-9A-Za-z]{30,}")


def tracked(*patterns):
    try:
        out = subprocess.run(["git", "ls-files", *patterns], cwd=ROOT, capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return [l for l in out.stdout.splitlines() if l.strip()]


def test_no_api_key_in_tracked_code():
    files = tracked("*.py", "*.md", "*.json", "*.toml", "*.txt", "*.cfg", "*.ini", "*.yaml", "*.yml")
    if files is None:   # not a git checkout (zip review copy): scan the code folders
        files = [str(p.relative_to(ROOT)) for d in ("services", "agents", "tools", "config") for p in (ROOT / d).rglob("*.py")]
    hits = []
    for f in files:
        p = ROOT / f
        if p.is_file() and p.stat().st_size < 2_000_000 and ".env" not in p.name:
            if KEY.search(p.read_text(encoding="utf-8", errors="ignore")):
                hits.append(f)
    assert not hits, f"API key pattern found in: {hits}"


def test_env_file_is_ignored_and_not_tracked():
    files = tracked(".env")
    assert not files, ".env is tracked by git"


def test_run_databases_are_not_tracked():
    files = tracked("data/*.sqlite3", "data/**/*.sqlite3", "data/*.db", "data/**/*.db")
    assert not files, ("run databases are on the public repo - run: python tools/untrack_private_data.py, then commit: "
                       + ", ".join(files[:5]))
