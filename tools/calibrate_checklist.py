"""Fit the checklist judge to your ratings and pairwise choices (v13.49, REQUIREMENTS.md R13).

    python tools/calibrate_checklist.py            # asks the free outside judge (Groq) about texts not yet checked
    python tools/calibrate_checklist.py --offline  # only texts already checked (no calls at all)

1. Every rated idea (data/insight_review_90.csv) and every text in your pairwise choices (data/pair_ratings.csv) gets
   the checklist answers (services/checklist_judge.py) - cached in data/checklist_cache.jsonl, so each text is asked
   once. These calls go to the outside judge on Groq's free tier (no Gemini, no cost); they are paced to its limits.
2. A logistic layer maps the answers to your labels (services/checklist_calibration.py), checked on 40% held out.
3. Saved to data/checklist_calibration.json. It ranks ideas only if it beats guessing on the held-out labels; the
   printout says whether it does and why.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CACHE = ROOT / "data" / "checklist_cache.jsonl"


def _clean(text) -> str:
    return " ".join(str(text or "").split())


def _key(text: str) -> str:
    from services import checklist_judge
    return hashlib.sha1((checklist_judge.VERSION + "|" + _clean(text).casefold()).encode("utf-8")).hexdigest()


def load_cache() -> dict[str, dict]:
    out = {}
    if CACHE.exists():
        for line in CACHE.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                out[row["key"]] = row["result"]
            except (ValueError, KeyError):
                continue
    return out


def checked(text: str, cache: dict, ask, legal: bool = True) -> dict | None:
    from services import checklist_judge
    k = _key(text)
    if k in cache:
        return cache[k]
    if ask is None:
        return None
    result = checklist_judge.judge(text, [], legal, ask)
    if result.get("checked"):
        cache[k] = result
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        with CACHE.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"key": k, "result": result}, ensure_ascii=False) + "\n")
    return result if result.get("checked") else None


def legal_text(text: str) -> bool:
    from services import variant_view
    return variant_view.is_legal_story({"labels": [text]})


def main(argv: list[str]) -> int:
    from services import checklist_calibration, checklist_judge, par_check, quality_rank
    ask = None
    if "--offline" not in argv:
        from services import outside_judge
        if outside_judge.available():
            ask = outside_judge.ask
        else:
            print("Outside judge not available - using only cached answers (set GROQ_API_KEY, or run Ollama).")
    cache = load_cache()
    floor = quality_rank.show_floor()
    points, pairs, missing = [], [], 0
    for row in par_check.load_labels(include_reviewer=True):
        rating = quality_rank.rating_of(row)
        if rating is None:
            continue
        x = checklist_judge.features(checked(row["insight"], cache, ask, legal_text(row["insight"])))
        if x is None:
            missing += 1
            continue
        points.append((x, 1 if rating >= floor else 0))
    ratings_path = ROOT / "data" / "pair_ratings.csv"
    if ratings_path.exists():
        with ratings_path.open(encoding="utf-8", newline="") as handle:
            for r in csv.DictReader(handle):
                if r.get("winner") not in {"a", "b"}:
                    continue
                xa = checklist_judge.features(checked(r["a"], cache, ask, legal_text(r["a"] + " " + r.get("story", ""))))
                xb = checklist_judge.features(checked(r["b"], cache, ask, legal_text(r["b"] + " " + r.get("story", ""))))
                if xa is None or xb is None:
                    missing += 1
                    continue
                pairs.append((xa, xb) if r["winner"] == "a" else (xb, xa))
    if not points and not pairs:
        print("Nothing to fit: no checked texts.")
        return 1
    model = checklist_calibration.build(points, pairs)
    target = checklist_calibration.save(model)
    ev = model["evaluation"]
    print(f"CHECKLIST CALIBRATION - {len(points)} rated ideas, {len(pairs)} pairwise choices"
          + (f", {missing} texts not checked" if missing else ""))
    if "rated_accuracy" in ev:
        print(f"  held-out rated ideas ({ev['test_rated']}): accuracy {ev['rated_accuracy']} vs {ev['rated_majority']} "
              f"for always guessing, kappa {ev['rated_kappa']}, 95% lower bound {ev['rated_wilson_low']}")
    if "pair_accuracy" in ev:
        print(f"  held-out pairs ({ev['test_pairs']}): picks your choice {ev['pair_accuracy']} of the time, "
              f"95% lower bound {ev['pair_wilson_low']}")
    print(f"  USED TO RANK: {'YES' if model['trusted'] else 'NO'} - {ev['why']}")
    weights = dict(zip([c[0] for c in checklist_judge.CHECKS], model["weights"]))
    print("  weight per check (+ = goes with ideas you rate higher): "
          + ", ".join(f"{k} {v:+.2f}" for k, v in sorted(weights.items(), key=lambda kv: -abs(kv[1]))))
    print(f"  saved {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
