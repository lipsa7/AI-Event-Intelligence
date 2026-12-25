"""Blind pairwise rating of the app's own drafts (v13.49, REQUIREMENTS.md R14).

    python tools/rate_pairs.py make [--n 10]   -> data/pair_sheet.csv: pairs of drafts on the SAME story, shown as A/B
                                                  in random order, no scores or labels. Fill "choice" with A, B or tie
                                                  and a short "reason".
    python tools/rate_pairs.py score            -> reads the sheet, adds the choices to data/pair_ratings.csv, prints
                                                  the anchor check, clears the sheet. Then:
    python tools/calibrate_checklist.py         -> refits the checklist judge on your pairs and ratings.

Why pairs (research report of 24 Dec): one rater's 0-10 scores carry about +-2 points of noise (expert agreement on
novelty: Krippendorff alpha 0.236, arXiv 2601.08901) and compress into narrow bands; blind pairwise choices matched
expert rankings at Kendall tau 0.90 (HypoArena, arXiv 2607.15766) and narrow the gap between LLM and human judging
(PairS, arXiv 2403.16950).
- Which pairs: where the calibrated judge is least sure which is better (PairS's uncertainty-guided comparisons);
  before a calibration exists, a random spread over stories.
- Anchors: about 1 pair in 5 repeats a pair you already judged. If your choice flips, criteria have drifted
  ("Scientific judgment drifts over time in AI ideation", arXiv 2511.04964) and the calibration should be refitted
  before claiming an improvement.
- Sample size: a change is worth claiming only with enough pairs (one-sided test at 80% power: about 85 pairs to
  detect a 65% win rate, about 47 for 70%), so test one or two changes at a time.
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DATA = ROOT / "data"
SHEET = DATA / "pair_sheet.csv"
KEY = DATA / "pair_key.json"
RATINGS = DATA / "pair_ratings.csv"
FIELDS = ["when", "story", "a", "b", "winner", "reason", "anchor"]
ANCHOR_EVERY = 5


def _clean(text) -> str:
    return " ".join(str(text or "").split())


def _id(text: str) -> str:
    return hashlib.sha1(_clean(text).casefold().encode("utf-8")).hexdigest()[:12]


def drafts() -> dict[str, list[dict]]:
    """Drafts by story, from data/drafts/drafts.jsonl and the saved idea lists; earlier-run items included."""
    by: dict[str, dict[str, dict]] = {}
    path = DATA / "drafts" / "drafts.jsonl"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            story = " | ".join(_clean(s) for s in row.get("story") or [])[:200]
            text = _clean(row.get("insight"))
            if story and len(text) > 60:
                by.setdefault(story, {})[_id(text)] = {"text": text, "metadata": row.get("metadata") or {}}
    for path in sorted((DATA / "idea_lists").glob("*.json")) if (DATA / "idea_lists").exists() else []:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for idea in data.get("ideas") or []:
            story, text = _clean(idea.get("story"))[:200], _clean(idea.get("insight"))
            if story and len(text) > 60:
                by.setdefault(story, {}).setdefault(_id(text), {"text": text, "metadata": {}})
    return {s: list(v.values()) for s, v in by.items() if len(v) >= 2}


def rated() -> list[dict]:
    if not RATINGS.exists():
        return []
    with RATINGS.open(encoding="utf-8", newline="") as handle:
        return [dict(r) for r in csv.DictReader(handle)]


def _uncertainty(a: dict, b: dict) -> float:
    """Smaller = the calibrated judge is less sure which is better (rate those first)."""
    from services import checklist_calibration, checklist_judge
    model = checklist_calibration.load()
    xa = checklist_judge.features(a["metadata"].get("checklist"))
    xb = checklist_judge.features(b["metadata"].get("checklist"))
    if not model or xa is None or xb is None:
        return random.random()
    return abs(checklist_calibration.probability(model, xa) - checklist_calibration.probability(model, xb))


def make(n: int = 10, seed: int | None = None) -> int:
    rng = random.Random(seed)
    random.seed(seed)
    done = {frozenset((_id(r["a"]), _id(r["b"]))) for r in rated()}
    pool = []
    for story, items in drafts().items():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                if frozenset((_id(items[i]["text"]), _id(items[j]["text"]))) not in done:
                    pool.append((_uncertainty(items[i], items[j]), story, items[i]["text"], items[j]["text"]))
    pool.sort(key=lambda p: p[0])
    chosen = [(s, a, b, False) for _, s, a, b in pool[:n]]
    earlier = [r for r in rated() if r.get("winner") in {"a", "b"}]
    for k in range(min(len(earlier), max(0, len(chosen) // ANCHOR_EVERY) or (1 if earlier and chosen else 0))):
        r = rng.choice(earlier)
        chosen.append((r["story"], r["a"], r["b"], True))
    rng.shuffle(chosen)
    if not chosen:
        print("No unrated pairs: run the app first (every draft is saved to data/drafts/drafts.jsonl).")
        return 1
    key, rows = {}, []
    for n_, (story, a, b, anchor) in enumerate(chosen, start=1):
        swap = rng.random() < 0.5
        left, right = (b, a) if swap else (a, b)
        pid = f"P{n_:03d}"
        key[pid] = {"story": story, "a": a, "b": b, "swapped": swap, "anchor": anchor}
        rows.append({"pair": pid, "story": story, "A": left, "B": right, "choice": "", "reason": ""})
    DATA.mkdir(parents=True, exist_ok=True)
    with SHEET.open("w", encoding="utf-8", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=["pair", "story", "A", "B", "choice", "reason"])
        w.writeheader()
        w.writerows(rows)
    KEY.write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(rows)} pairs in {SHEET} ({sum(1 for v in key.values() if v['anchor'])} repeat earlier choices). "
          "Fill 'choice' with A, B or tie, then: python tools/rate_pairs.py score")
    return 0


def score() -> int:
    if not SHEET.exists() or not KEY.exists():
        print("No sheet: run python tools/rate_pairs.py make")
        return 1
    key = json.loads(KEY.read_text(encoding="utf-8"))
    with SHEET.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    before = {frozenset((_id(r["a"]), _id(r["b"]))): r for r in rated()}
    new, flips, anchors = [], 0, 0
    for row in rows:
        choice = _clean(row.get("choice")).casefold()
        k = key.get(row.get("pair"))
        if not k or choice not in {"a", "b", "tie"}:
            continue
        winner = "tie" if choice == "tie" else (("b" if choice == "a" else "a") if k["swapped"] else choice)
        record = {"when": datetime.now(timezone.utc).isoformat(timespec="seconds"), "story": k["story"], "a": k["a"],
                  "b": k["b"], "winner": winner, "reason": _clean(row.get("reason")), "anchor": "1" if k["anchor"] else ""}
        if k["anchor"]:
            anchors += 1
            old = before.get(frozenset((_id(k["a"]), _id(k["b"]))))
            if old and old.get("winner") != winner:
                flips += 1
        new.append(record)
    exists = RATINGS.exists()
    with RATINGS.open("a", encoding="utf-8", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=FIELDS)
        if not exists:
            w.writeheader()
        w.writerows(new)
    SHEET.unlink()
    KEY.unlink()
    total = len(rated())
    print(f"Saved {len(new)} choices ({total} pairs in total) to {RATINGS}.")
    if anchors:
        print(f"Anchor check: {flips} of {anchors} repeated pairs flipped"
              + (" - your criteria may have shifted; refit before claiming an improvement." if flips else "."))
    print("Next: python tools/calibrate_checklist.py")
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["make"]:
        n = int(argv[argv.index("--n") + 1]) if "--n" in argv else 10
        return make(n)
    if argv[:1] == ["score"]:
        return score()
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
