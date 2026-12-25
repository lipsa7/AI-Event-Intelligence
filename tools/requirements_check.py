"""Are the owner's requirements met? (v13.48) - run before every commit (the commit check runs it).

    python tools/requirements_check.py

1. Every requirement in REQUIREMENTS.md verified by a test names a test file that exists.
2. The acceptance tests and REQUIREMENTS.md are unchanged since the owner locked them (tools/acceptance_lock.py).
3. All acceptance tests pass - on replayed real run data, network blocked, no API calls.
Prints one line per requirement. Exit code 0 only when all three hold.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def requirements() -> list[dict[str, str]]:
    rows = []
    for line in (ROOT / "REQUIREMENTS.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and re.fullmatch(r"R\d+(-old)?", cells[0]):
            rows.append({"id": cells[0], "verified_by": cells[-1]})
    return rows


def main() -> int:
    ok = True
    reqs = requirements()
    tests: dict[str, list[str]] = {}
    print("REQUIREMENTS CHECK")
    for r in reqs:
        v = r["verified_by"]
        if r["id"].endswith("-old"):
            continue
        if v.startswith("test:"):
            path = v.split(":", 1)[1].strip()
            if not (ROOT / path).is_file():
                print(f"  {r['id']:4} MISSING TEST FILE {path}")
                ok = False
            tests.setdefault(path, []).append(r["id"])
        elif v.startswith(("inspection:", "metric:")):
            print(f"  {r['id']:4} not automatic - {v}")
        else:
            print(f"  {r['id']:4} NO VERIFICATION NAMED")
            ok = False
    from tools import acceptance_lock
    changed = acceptance_lock.check()
    if changed:
        ok = False
        print("  LOCK: acceptance tests or REQUIREMENTS.md changed without the owner's OK:")
        for c in changed:
            print("    " + c)
    else:
        print("  LOCK: unchanged since the owner's last OK")
    env = dict(os.environ, EVENT_INTELLIGENCE_NO_NETWORK="1", PYTHONDONTWRITEBYTECODE="1")
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "tools.no_network",
                          "-rfE", *tests], cwd=ROOT, capture_output=True, text=True, env=env)
    failed = set(re.findall(r"(?:FAILED|ERROR) (tests/acceptance/[^:\s]+)", run.stdout))
    for path, ids in tests.items():
        state = "FAIL" if path in failed or (run.returncode not in (0, 1) and not failed) else "pass"
        print(f"  {'/'.join(ids):8} {state}  {path}")
    tail = [l for l in run.stdout.splitlines() if l.strip()][-1:] or [run.stderr.strip()[-300:]]
    print("  pytest: " + tail[0])
    if run.returncode != 0:
        ok = False
        print(run.stdout[-3000:])
    print("ALL REQUIREMENTS MET (offline checks)" if ok else "NOT MET - do not commit or call this done")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
