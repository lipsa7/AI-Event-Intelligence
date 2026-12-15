"""Is the app's choice of best idea stable, or luck? Compare two runs of the same stories (v13.46, 14 Dec 2026).

    python tools/stability.py                       # the two newest saved idea lists in data/idea_lists/
    python tools/stability.py RUN-A.json RUN-B.json --top 5

Research of 13 Dec (Kasparro brief; St. Gallen study: AI answers change run to run): if the same stories, run twice,
give completely different top ideas, the ranking is mostly noise. This tool compares two saved ranked lists
(services/idea_list.py writes one per run):
* the top-k overlap - Jaccard similarity: ideas in both tops / ideas in either top (1.0 = same ideas, 0 = none
  shared). Two ideas count as the same when their wording overlaps enough (shared content words / the shorter
  idea's content words >= 0.5), since a rerun never repeats the exact words;
* the same for each story's best idea;
* a verdict: 0.5 or more is reasonably stable; below that, treat a single run's ranking as rough.
No model calls.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LISTS = ROOT / "data" / "idea_lists"
STOP = set("that this with from have were been their they will would about which after more than into when what also "
           "over some there other these those such only just because while could should being under most".split())


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{4,}", str(text or "").casefold()) if w not in STOP}


def same_idea(a: str, b: str, threshold: float = 0.5) -> bool:
    wa, wb = words(a), words(b)
    if not wa or not wb:
        return False
    return len(wa & wb) / min(len(wa), len(wb)) >= threshold


def jaccard(top_a: list[str], top_b: list[str]) -> float | None:
    """Ideas matched one-to-one by wording; shared / (|A| + |B| - shared)."""
    if not top_a and not top_b:
        return None
    used, shared = set(), 0
    for a in top_a:
        for n, b in enumerate(top_b):
            if n not in used and same_idea(a, b):
                used.add(n)
                shared += 1
                break
    return round(shared / (len(top_a) + len(top_b) - shared), 3)


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def compare(a: dict, b: dict, top: int = 5) -> dict:
    ia = [i for i in a.get("ideas") or [] if i.get("status") != "earlier_best"]
    ib = [i for i in b.get("ideas") or [] if i.get("status") != "earlier_best"]
    overall = jaccard([i["insight"] for i in ia[:top]], [i["insight"] for i in ib[:top]])
    stories = []
    for story in dict.fromkeys(i.get("story") for i in ia if i.get("story")):
        best_a = next((i["insight"] for i in ia if i.get("story") == story), "")
        cands_b = [i for i in ib if i.get("story") and same_idea(i["story"], story, 0.6)]
        best_b = cands_b[0]["insight"] if cands_b else ""
        if best_b:
            stories.append({"story": story[:90], "same_best_idea": same_idea(best_a, best_b)})
    verdict = ("not comparable - no ideas" if overall is None else
               "reasonably stable" if overall >= 0.5 else
               "unstable - a single run's ranking is mostly chance; compare several runs before judging a change")
    return {"top": top, "top_overlap_jaccard": overall, "stories_compared": len(stories),
            "stories_same_best_idea": sum(1 for s in stories if s["same_best_idea"]), "stories": stories,
            "verdict": verdict}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*")
    parser.add_argument("--top", type=int, default=5)
    args = parser.parse_args()
    if len(args.files) >= 2:
        paths = [Path(f) for f in args.files[:2]]
    else:
        saved = sorted((p for p in LISTS.glob("*.json") if p.name != "latest.json"), key=lambda p: p.stat().st_mtime)
        if len(saved) < 2:
            print("Need two saved idea lists: run the same stories twice (each run saves data/idea_lists/<run>.json).")
            return 1
        paths = saved[-2:]
    result = compare(load(paths[0]), load(paths[1]), args.top)
    print(f"Comparing {paths[0].name} and {paths[1].name}")
    print(f"Top-{result['top']} overlap (Jaccard): {result['top_overlap_jaccard']} - {result['verdict']}")
    print(f"Stories with the same best idea in both runs: {result['stories_same_best_idea']} of {result['stories_compared']}")
    for s in result["stories"]:
        print(f"  {'same' if s['same_best_idea'] else 'DIFFERENT'}: {s['story']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
