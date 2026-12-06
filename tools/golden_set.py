"""Golden set: frozen stories, replayed with no API call, checked against expected properties (v13.37, 6 Dec 2026).

    # 1. once, record a run (every model, judge and search answer is stored under data/replay/):
    EVENT_INTELLIGENCE_RECORD=1 python try_variants.py RUN-4367E5FE6BE84506BBC92CBB --slots 2 --max-calls 120
    # 2. freeze it with what must stay true:
    python tools/golden_set.py add tx-ca RUN-4367E5FE6BE84506BBC92CBB --slots 2 \\
        --expect min_candidates=4 --expect min_filing_items=1 --expect max_degraded=0 --expect no_problem=number_off_story
    # 3. after any code change (free, deterministic):
    python tools/golden_set.py check

Research report of 6 Dec, section 1c: a CI gate on a frozen golden set of about 30 stories with stored inputs and
expected properties ("must extract requested order X", "must not release", "fact-table gap = 3.2x"), run on replayed
inputs so it costs nothing; a weekly live canary of a few stories catches drift the replay cannot. `check` re-runs
each set through try_variants.py with EVENT_INTELLIGENCE_REPLAY=1: a prompt that changed is not in the store and
fails loudly (that is the point - a changed prompt needs a fresh recording). Exit code 1 when any expectation fails,
so it can gate a commit (tests/test_golden_sets.py runs it when EVENT_INTELLIGENCE_GOLDEN=1).

Expectations: min_candidates, min_kept, max_degraded, min_filing_items, min_mean_rubric, thesis_contains=<words>,
no_problem=<problem code>.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
SETS = ROOT / "data" / "golden" / "sets.json"


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def load() -> list[dict]:
    return json.loads(SETS.read_text(encoding="utf-8")) if SETS.exists() else []


def evaluate(summary: Mapping[str, Any], expect: Mapping[str, str]) -> list[str]:
    """The expectations that FAIL on a try_variants --summary-json output."""
    combos = [c for c in summary.get("combinations") or [] if isinstance(c, Mapping)]
    card = summary.get("scorecard") or {}
    kept = [k for c in combos for k in c.get("kept") or []]
    drafts = [d for c in combos for d in c.get("variant_dropped") or []]
    winners_text = " ".join(_clean(k.get("insight")) for k in kept).casefold()
    problems = {p for d in drafts for p in d.get("problems") or []}
    fails = []
    for name, want in expect.items():
        if name == "min_candidates" and int(card.get("candidates") or 0) < int(want):
            fails.append(f"{name}: {card.get('candidates')} < {want}")
        elif name == "min_kept" and len(kept) < int(want):
            fails.append(f"{name}: {len(kept)} < {want}")
        elif name == "max_degraded" and sum(1 for c in combos if c.get("degraded")) > int(want):
            fails.append(f"{name}: {sum(1 for c in combos if c.get('degraded'))} > {want}")
        elif name == "min_filing_items" and sum(len(c.get("filing_items") or []) for c in combos) < int(want):
            fails.append(f"{name}: fewer than {want} filing items")
        elif name == "min_mean_rubric" and float(card.get("mean_rubric_score") or 0) < float(want):
            fails.append(f"{name}: {card.get('mean_rubric_score')} < {want}")
        elif name == "thesis_contains" and _clean(want).casefold() not in winners_text:
            fails.append(f"{name}: no kept insight contains '{want}'")
        elif name == "no_problem" and want in problems:
            fails.append(f"{name}: a draft has '{want}'")
    return fails


def check(sets: list[dict], run=subprocess.run) -> int:
    failed = 0
    for g in sets:
        out = ROOT / "data" / "golden" / f"{g['name']}.summary.json"
        env = dict(os.environ, EVENT_INTELLIGENCE_REPLAY="1")
        env.pop("EVENT_INTELLIGENCE_RECORD", None)
        result = run([sys.executable, str(ROOT / "try_variants.py"), g["run_id"], "--slots", str(g.get("slots", 2)),
                      "--max-calls", "500", "--version", "golden-" + g["name"], "--summary-json", str(out)],
                     env=env, capture_output=True, text=True)
        if not out.exists():
            print(f"FAIL {g['name']}: replay did not finish ({(result.stderr or '')[-300:]})")
            failed += 1
            continue
        fails = evaluate(json.loads(out.read_text(encoding="utf-8")), g.get("expect") or {})
        print(("FAIL " if fails else "ok   ") + g["name"] + ("" if not fails else ": " + "; ".join(fails)))
        failed += bool(fails)
    print(f"{len(sets) - failed} of {len(sets)} golden sets pass.")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("name")
    a.add_argument("run_id")
    a.add_argument("--slots", type=int, default=2)
    a.add_argument("--expect", action="append", default=[], help="name=value")
    sub.add_parser("check")
    sub.add_parser("list")
    args = parser.parse_args()
    sets = load()
    if args.cmd == "add":
        expect = dict(e.split("=", 1) for e in args.expect if "=" in e)
        sets = [g for g in sets if g["name"] != args.name] + [{"name": args.name, "run_id": args.run_id,
                                                                 "slots": args.slots, "expect": expect}]
        SETS.parent.mkdir(parents=True, exist_ok=True)
        SETS.write_text(json.dumps(sets, indent=2), encoding="utf-8")
        print(f"{len(sets)} golden set(s). Record the run first (EVENT_INTELLIGENCE_RECORD=1) so it can be replayed.")
        return 0
    if args.cmd == "list":
        for g in sets:
            print(g["name"], g["run_id"], g.get("expect"))
        return 0
    return check(sets)


if __name__ == "__main__":
    sys.exit(main())
