"""The north-star metric: insights the owner scores 8+ that nobody published within 14 days (v13.37, 6 Dec 2026).

    python tools/north_star.py rate          # score the latest 3 unscored winners 0-10 (your 3-card review)
    python tools/north_star.py rate --n 5
    python tools/north_star.py report

Research report of 6 Dec, section 5d: one number that merges quality and originality and penalises the
"6 of 8 already published" failure - the share of the app's insights that the owner rates 8 or more AND that
published analysis has NOT stated within 14 days (tools/preemption_check.py). Both thresholds are the report's
suggestion for this app, not figures from a study. The owner's scores also label each insight on the dashboard as
"Reviewed by the owner" (services/receipts.py). Scores: data/owner_scores.csv. Six things are scored, as in the
expert comparison: correct, new, tied to the filing, aware of the legal process, checkable, useful to a named reader.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
STAGE = ROOT / "data" / "stage_candidates.jsonl"
SCORES = ROOT / "data" / "owner_scores.csv"
PREEMPTION = ROOT / "data" / "preemption.csv"
FIELDS = ["date", "run_id", "version", "thesis", "score", "note"]
STAR_SCORE = 8
STAR_DAYS = 14


def _clean(value) -> str:
    return " ".join(str(value or "").split())


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def thesis(candidate: dict) -> str:
    return _clean(candidate.get("insight") or candidate.get("text")).split(". ")[0][:300]


def unscored(rows: list[dict], scored: set[str], n: int) -> list[dict]:
    out = []
    for row in reversed(rows):
        t = thesis(row.get("candidate") or {})
        if t and t[:200].casefold() not in scored and t[:200].casefold() not in {thesis(o["candidate"])[:200].casefold() for o in out}:
            out.append(row)
        if len(out) >= n:
            break
    return out


def report(scores: list[dict], preemption: list[dict]) -> dict:
    published = {_clean(r["thesis"])[:200].casefold(): r["published"] == "1"
                 for r in preemption if int(r.get("days") or 0) <= STAR_DAYS}
    rated = [r for r in scores if _clean(r.get("score"))]
    high = [r for r in rated if float(r["score"]) >= STAR_SCORE]
    star = [r for r in high if published.get(_clean(r["thesis"])[:200].casefold()) is False]
    pending = [r for r in high if _clean(r["thesis"])[:200].casefold() not in published]
    return {"rated": len(rated), "mean_score": round(sum(float(r["score"]) for r in rated) / len(rated), 1) if rated else None,
            "rated_8_plus": len(high), "north_star": len(star), "awaiting_14_day_check": len(pending),
            "north_star_share": round(len(star) / len(rated), 3) if rated else None}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("cmd", choices=("rate", "report"))
    parser.add_argument("--n", type=int, default=3)
    args = parser.parse_args()
    if args.cmd == "report":
        r = report(_read(SCORES), _read(PREEMPTION))
        print(f"Rated {r['rated']} (mean {r['mean_score']}); {r['rated_8_plus']} scored {STAR_SCORE}+; "
              f"north star (8+ and not published within {STAR_DAYS} days): {r['north_star']} "
              f"({r['north_star_share']}); {r['awaiting_14_day_check']} still waiting for the 14-day check.")
        return 0
    rows = [json.loads(l) for l in STAGE.read_text(encoding="utf-8").splitlines() if l.strip()] if STAGE.exists() else []
    scored = {_clean(r["thesis"])[:200].casefold() for r in _read(SCORES)}
    todo = unscored(rows, scored, args.n)
    if not todo:
        print("Nothing to score: no unscored winners in data/stage_candidates.jsonl.")
        return 0
    new = not SCORES.exists()
    with SCORES.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if new:
            writer.writeheader()
        for row in todo:
            cand = row.get("candidate") or {}
            print("\n" + "=" * 80 + "\n" + _clean(cand.get("insight") or cand.get("text")))
            if cand.get("analysis"):
                print("\nFULL ANALYSIS: " + _clean(cand["analysis"]))
            if cand.get("forecast_card_text"):
                print("\n" + str(cand["forecast_card_text"]))
            while True:
                answer = input("\nScore 0-10 (correct, new, tied to the filing, legal process, checkable, useful), "
                               "or s to skip: ").strip()
                if answer.casefold() == "s" or (answer.isdigit() and 0 <= int(answer) <= 10):
                    break
            if answer.casefold() == "s":
                continue
            note = input("The first thing that would raise it (one line, optional): ").strip()
            writer.writerow({"date": date.today().isoformat(), "run_id": row.get("run_id", ""),
                             "version": row.get("version", ""), "thesis": thesis(cand), "score": answer, "note": note})
    return 0


if __name__ == "__main__":
    sys.exit(main())
