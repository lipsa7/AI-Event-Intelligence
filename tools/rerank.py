"""Pick the best of a stage test's ideas yourself, blind (v13.32).

    python tools/rerank.py                # the latest try_variants run in data/stage_candidates.jsonl
    python tools/rerank.py --run RUN-...  # a given run

Research report of 23 Nov 2026, item 4: in Si et al. (ICLR 2025) a human reranking of the AI's ideas lifted
their overall score to 5.34 against 4.68 for the AI ranking (p < 0.05), and only 17 of 49 human picks overlapped
with the LLM ranker's - LLM judges cannot rank this. So the shortlist is chosen by a person: the ideas are shown
in random order without their move, scores or checks; you rate each 1-5 for "would a paid analysis publication
run this?". Ratings go to data/human_rerank.csv (with run, story and insight), which tools/rate_insights.py
and the calibration can use. Nothing else is written.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "data" / "stage_candidates.jsonl"
OUT = ROOT / "data" / "human_rerank.csv"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", default="")
    args = parser.parse_args()
    if not CANDIDATES.exists():
        print("No data/stage_candidates.jsonl yet - run python try_variants.py first.")
        return 1
    rows = [json.loads(l) for l in CANDIDATES.read_text(encoding="utf-8").splitlines() if l.strip()]
    run = args.run or (rows[-1].get("run_id") if rows else "")
    when = max((r.get("when", "") for r in rows if r.get("run_id") == run), default="")
    batch = [r for r in rows if r.get("run_id") == run and r.get("when", "")[:13] == when[:13]]
    if not batch:
        print(f"No candidates for run {run}.")
        return 1
    random.shuffle(batch)
    new = not OUT.exists()
    with OUT.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["when", "run_id", "story", "insight", "rating"])
        if new:
            writer.writeheader()
        for n, row in enumerate(batch, start=1):
            cand = row.get("candidate") or {}
            text = cand.get("analysis") or cand.get("insight") or cand.get("text") or ""
            print(f"\n[{n}/{len(batch)}] STORY: {' | '.join(row.get('story') or [])[:160]}\n{text}")
            answer = input("Would a paid analysis publication run this? 1-5, s skip, q quit: ").strip().casefold()
            if answer == "q":
                break
            if answer in {"1", "2", "3", "4", "5"}:
                writer.writerow({"when": datetime.now().strftime("%Y-%m-%d %H:%M"), "run_id": run,
                                 "story": " | ".join(row.get("story") or [])[:200],
                                 "insight": " ".join(str(cand.get("insight") or "").split()), "rating": answer})
    print(f"Ratings saved to {OUT}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
