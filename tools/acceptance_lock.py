"""The acceptance tests are the owner's: only she changes them (v13.48, REQUIREMENTS.md).

    python tools/acceptance_lock.py --check     # run by the commit check: fails if a locked file changed
    python tools/acceptance_lock.py --update    # THE OWNER ONLY, after reading the test change and agreeing to it

Why: published studies of coding assistants (ImpossibleBench, arXiv 2510.20270; METR, June 2025) found they most
often "pass" by editing the tests, and that telling them not to barely helps. So the tests that pin the owner's
requirements are fingerprinted here, and an assistant's change to them blocks the commit until the owner accepts it.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCKED = [ROOT / "tests" / "acceptance", ROOT / "REQUIREMENTS.md"]
LOCK = ROOT / "tests" / "acceptance" / "LOCK.sha256"


def files() -> list[Path]:
    out = []
    for target in LOCKED:
        if target.is_file():
            out.append(target)
        elif target.is_dir():
            out += [p for p in sorted(target.rglob("*")) if p.is_file() and p != LOCK and "__pycache__" not in p.parts
                    and p.suffix in {".py", ".json", ".md", ".csv", ".txt"}]
    return out


def fingerprints() -> dict[str, str]:
    # line endings normalised, so a Windows checkout and the bridge shell give the same fingerprint
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for p in files()}


def read_lock() -> dict[str, str]:
    if not LOCK.exists():
        return {}
    out = {}
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            digest, name = line.split(None, 1)
            out[name.strip()] = digest
    return out


def check() -> list[str]:
    now, locked = fingerprints(), read_lock()
    problems = [f"changed: {n}" for n in now if n in locked and locked[n] != now[n]]
    problems += [f"added: {n}" for n in now if n not in locked]
    problems += [f"removed: {n}" for n in locked if n not in now]
    return problems


def main(argv: list[str]) -> int:
    if "--update" in argv:
        now = fingerprints()
        LOCK.write_text("# Fingerprints of the owner's acceptance tests. Updated ONLY by the owner:\n"
                        "#   python tools/acceptance_lock.py --update\n"
                        + "".join(f"{d}  {n}\n" for n, d in sorted(now.items())), encoding="utf-8")
        print(f"Locked {len(now)} files.")
        return 0
    problems = check()
    if problems:
        print("ACCEPTANCE TESTS OR REQUIREMENTS CHANGED WITHOUT THE OWNER'S OK:")
        for p in problems:
            print("  " + p)
        print("Owner: read the change (git diff tests/acceptance REQUIREMENTS.md). If you agree, run\n"
              "  python tools/acceptance_lock.py --update")
        return 1
    print(f"Acceptance lock OK ({len(read_lock())} files).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
