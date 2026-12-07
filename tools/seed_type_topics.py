"""Seed the dev and held-out topics for the five new story types, and check the expert links (v13.39, 7 Dec 2026).

    python tools/seed_type_topics.py                 # writes data/topics/<topic_id>.json for each missing topic
    python tools/seed_type_topics.py --check-links   # opens every expert link and prints its status

Topics come from config/story_type_topics.json (research report of 7 Dec, A5-E5: 2 development and 6 held-out
topics per type). A held-out topic whose expert piece shaped a built-in v13.39 move is written with
"contaminated": true and is scored with the dev topics, not in the pooled held-out number (services/nugget_eval.py).
Expert points (nuggets) are added afterwards with tools/nugget_score.py, as for the lawsuit topics.
The research did not open its links ("verify each link resolves before seeding"): --check-links does that and
writes data/expert_links_checked.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def seed() -> int:
    from services import nugget_eval
    config = json.loads((ROOT / "config" / "story_type_topics.json").read_text(encoding="utf-8"))
    nugget_eval.TOPICS.mkdir(parents=True, exist_ok=True)
    made = 0
    for topic in config["topics"]:
        path = nugget_eval.TOPICS / f"{topic['topic_id']}.json"
        if path.exists():
            continue
        path.write_text(json.dumps({
            "topic_id": topic["topic_id"], "story_type": topic["story_type"], "split": topic["split"],
            "as_of": topic["as_of"], "story": topic["story"], "run_id": "",
            "resolution_record": topic["resolution_record"], "date_needs_verifying": topic["date_needs_verifying"],
            "contaminated": bool(topic["contaminated_by_moves"]), "contaminated_by": topic["contaminated_by_moves"],
            "expert_pieces": [], "nuggets": []}, indent=2), encoding="utf-8")
        made += 1
    clean = {}
    for topic in config["topics"]:
        if topic["split"] == "heldout" and not topic["contaminated_by_moves"]:
            clean[topic["story_type"]] = clean.get(topic["story_type"], 0) + 1
    print(f"Wrote {made} topic file(s) to {nugget_eval.TOPICS.relative_to(ROOT)}.")
    print("Clean held-out topics per type:", clean, "(6 are needed per type for an active pooled number)")
    return 0


def check_links() -> int:
    from services import document_fetch
    import requests
    ideas = json.loads((ROOT / "config" / "expert_ideas_2026-12-07.json").read_text(encoding="utf-8"))["ideas"]
    out = []
    for idea in ideas:
        try:
            response = requests.get(idea["url"], headers=document_fetch.headers(pdf=False), timeout=20, stream=True)
            status = response.status_code
            final = response.url
            response.close()
        except Exception as error:
            status, final = type(error).__name__, ""
        out.append({"n": idea["n"], "url": idea["url"], "status": status, "final_url": final})
        print(f"{idea['n']:>2} {status} {idea['url']}")
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data" / "expert_links_checked.json").write_text(json.dumps({"checked": date.today().isoformat(),
                                                                          "links": out}, indent=2), encoding="utf-8")
    ok = sum(1 for r in out if r["status"] == 200)
    print(f"{ok} of {len(out)} links answered 200 (403 usually means a bot screen, not a dead link).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-links", action="store_true")
    args = parser.parse_args()
    return check_links() if args.check_links else seed()


if __name__ == "__main__":
    raise SystemExit(main())
