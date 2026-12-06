"""Was the app's idea published by someone else afterwards? The pre-emption rate (v13.36, 6 Dec 2026).

    python tools/preemption_check.py                # candidates saved 14+ days ago, not yet checked at 14 days
    python tools/preemption_check.py --days 30      # the 30-day check
    python tools/preemption_check.py --summary

Research report of 6 Dec: "6 of 8 ideas were already published" is the app's main failure, so the share of ideas
that published analysis states within 14 and 30 days should be tracked as a primary metric, run after run. For each
saved winner (data/stage_candidates.jsonl) older than --days, one Google-grounded search (free up to the grounding
quota) looks for analysis saying the same thing; each result's snippet is compared by meaning with the idea's
thesis (the novelty embeddings, 0.80 = the duplicate line of Si et al.). Results go to data/preemption.csv.
Blind-run candidates are included: a later publication of the same point is evidence the app reached it first.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
STAGE = ROOT / "data" / "stage_candidates.jsonl"
OUT = ROOT / "data" / "preemption.csv"
FIELDS = ["checked_on", "days", "saved_on", "run_id", "thesis", "published", "similarity", "url", "title"]


def _clean(value) -> str:
    return " ".join(str(value or "").split())


def thesis(candidate: dict) -> str:
    text = _clean(candidate.get("insight") or candidate.get("text"))
    return text.split(". ")[0][:300]


def due(rows: list[dict], days: int, done: set[tuple[str, int]], today: date) -> list[dict]:
    out = []
    for row in rows:
        try:
            saved = datetime.fromisoformat(str(row.get("when"))[:19]).date()
        except ValueError:
            continue
        t = thesis(row.get("candidate") or {})
        if t and (today - saved).days >= days and (t[:200], days) not in done:
            out.append({"saved_on": saved.isoformat(), "run_id": row.get("run_id", ""), "thesis": t})
    return out


def _read() -> list[dict]:
    if not OUT.exists():
        return []
    with OUT.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def summary(rows: list[dict]) -> list[str]:
    lines = []
    for days in sorted({int(r["days"]) for r in rows}):
        group = [r for r in rows if int(r["days"]) == days]
        hit = sum(1 for r in group if r["published"] == "1")
        lines.append(f"Within {days} days: {hit} of {len(group)} ideas published elsewhere ({round(100 * hit / len(group))}%).")
    return lines or ["No checks yet."]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    if args.summary:
        print("\n".join(summary(_read())))
        return 0
    from services import project_env, semantic_novelty
    project_env.load()
    from services.gemini_llm_service import GeminiLLMService
    from services.grounded_search import GeminiGroundedSearch
    rows = [json.loads(l) for l in STAGE.read_text(encoding="utf-8").splitlines() if l.strip()] if STAGE.exists() else []
    done = {(_clean(r["thesis"])[:200], int(r["days"])) for r in _read()}
    todo = due(rows, args.days, done, date.today())
    if not todo:
        print(f"No saved idea is {args.days}+ days old and unchecked.")
        return 0
    search = GeminiGroundedSearch(GeminiLLMService())
    new = not OUT.exists()
    with OUT.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if new:
            writer.writeheader()
        for item in todo:
            found = search.search("analysis: " + item["thesis"], max_results=6).get("results") or []
            refs = [{"kind": "published", "text": _clean(r.get("snippet") or r.get("title")), "url": r.get("url"),
                     "title": r.get("title")} for r in found if _clean(r.get("snippet") or r.get("title"))]
            result = semantic_novelty.check(item["thesis"], refs) if refs else {"checked": False}
            top = (result.get("nearest") or [{}])[0]
            match = next((r for r in refs if r["text"][:300] == top.get("text")), {})
            published = bool(result.get("checked") and result.get("too_close"))
            writer.writerow({"checked_on": date.today().isoformat(), "days": args.days, "saved_on": item["saved_on"],
                             "run_id": item["run_id"], "thesis": item["thesis"], "published": int(published),
                             "similarity": result.get("max", ""), "url": match.get("url", ""), "title": match.get("title", "")})
            print(f"{'PUBLISHED' if published else 'not found'} ({result.get('max', '-')}): {item['thesis'][:110]}")
    print("\n".join(summary(_read())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
