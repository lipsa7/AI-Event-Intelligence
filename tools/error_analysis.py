"""Error analysis by a person: pass/fail, the FIRST thing wrong, grouped and counted (v13.33, 6 Dec 2026).

    python tools/error_analysis.py              # label 20 past insights (top, middle and bottom of the ranking)
    python tools/error_analysis.py --n 30       # more
    python tools/error_analysis.py --summary    # failure types counted, pass rate by ranking position
    python tools/error_analysis.py --pairs 10   # blind pairs (top vs bottom of the same story): does the ranking agree?

Research report of 6 Dec (Hamel Husain's evaluation method): before changing the pipeline again, have a person
mark 20-100 past outputs pass or fail with one sentence on the FIRST thing that went wrong, group the notes into
failure types and count them; pass/fail, not 1-10 scores. Insights are drawn from every saved report in
data/reports.sqlite3 (read-only) across the ranking - published or kept (top), held back with problems
(middle), ranked below a story's top two (bottom) - because labelling only the top hides whether the ranking
buries better ideas. Stop when the last 5 failures add no new type.

Only a person's answers are saved (data/error_analysis.csv, data/error_analysis_pairs.csv); no model labels
anything here. Keys: p pass, f fail, s skip, q quit.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
LABELS = ROOT / "data" / "error_analysis.csv"
PAIRS = ROOT / "data" / "error_analysis_pairs.csv"
FIELDS = ["date", "rater", "report_id", "position", "verdict", "cause", "failure_type", "first_failure", "insight"]
# v13.33.1 (research report of 6 Dec, "extend the miss-cause labels"): WHY it failed, so the most frequent cause
# is fixed first - a missing input is fixed by new sources, a missing move by a new reasoning step, a judge error
# by recalibrating that judge.
CAUSES = {"1": "missing information (the app never had the fact or document)",
          "2": "missing reasoning step (had the facts, did not draw the inference)",
          "3": "poorly carried out (right idea, wrong or vague execution)",
          "4": "judge error (the app's check was wrong; the idea was fine)",
          "5": "expert point wrong or not decision-relevant"}
PAIR_FIELDS = ["date", "rater", "report_id", "top", "bottom", "chosen", "agrees"]
POSITIONS = ("top", "middle", "bottom")
STARTER_TYPES = ("already said by experts or coverage", "vague: no date, number or named decision-maker",
                 "wrong fact or wrong legal process", "not about this story", "unclear or too long")


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _items(text: Any) -> str:
    return _clean(text)


def report_items(payload: Mapping[str, Any], report_id: str) -> list[dict[str, Any]]:
    """Insights of one saved report with their ranking position and story (combination) key."""
    sections = payload.get("sections") or {}
    meta = sections.get("analysis_metadata") or {}
    out: list[dict[str, Any]] = []
    for item in sections.get("hidden_insights") or []:
        if isinstance(item, Mapping):
            out.append({"report_id": report_id, "story": "released", "position": "top",
                        "insight": _items(item.get("text") or item.get("insight")),
                        "card": _clean(item.get("forecast_card_text"))})
    combos = ((meta.get("claim_support_gate") or {}).get("exploration") or {}).get("combinations") or []
    for n, combo in enumerate(combos):
        story = f"{report_id}#{n}"
        for k in combo.get("kept") or []:
            out.append({"report_id": report_id, "story": story, "position": "top", "insight": _items(k.get("insight")),
                        "card": ""})
        for d in combo.get("variant_dropped") or []:
            below = "ranked_below_slot_top" in (d.get("problems") or [])
            out.append({"report_id": report_id, "story": story, "position": "bottom" if below else "middle",
                        "insight": _items(d.get("insight")), "card": ""})
    return [i for i in out if len(i["insight"]) >= 40]


def load_all(db_path: Path | None = None) -> list[dict[str, Any]]:
    path = db_path or ROOT / "data" / "reports.sqlite3"
    uri = path.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        rows = db.execute("SELECT r.report_id, v.payload_json FROM reports r JOIN report_revisions v "
                          "ON v.report_revision_id = r.current_revision_id ORDER BY r.created_at DESC").fetchall()
    out, seen = [], set()
    for report_id, payload in rows:
        try:
            found = report_items(json.loads(payload), report_id)
        except Exception:
            continue
        for item in found:
            key = item["insight"].casefold()[:200]
            if key not in seen:
                seen.add(key)
                out.append(item)
    return out


def _read(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _append(path: Path, fields: list[str], row: Mapping[str, Any]) -> None:
    if path.exists():   # an older file without a newer column is rewritten once with the new header
        old = _read(path)
        if old and set(fields) - set(old[0].keys()):
            with path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                for r in old:
                    writer.writerow({k: r.get(k, "") for k in fields})
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        if new:
            writer.writeheader()
        writer.writerow({k: row.get(k, "") for k in fields})


def stratified(items: list[dict[str, Any]], n: int, done: set[str], seed: int = 7) -> list[dict[str, Any]]:
    """About a third each from the top, middle and bottom of the ranking (fewer if a group runs out)."""
    rng = random.Random(seed)
    groups = {p: [i for i in items if i["position"] == p and i["insight"].casefold()[:200] not in done] for p in POSITIONS}
    for group in groups.values():
        rng.shuffle(group)
    picked: list[dict[str, Any]] = []
    while len(picked) < n and any(groups.values()):
        for p in POSITIONS:
            if groups[p] and len(picked) < n:
                picked.append(groups[p].pop())
    return picked


def summary(rows: Iterable[Mapping[str, str]]) -> dict[str, Any]:
    rows = [r for r in rows if r.get("verdict") in {"pass", "fail"}]
    types = Counter(r.get("failure_type") or "(no type)" for r in rows if r["verdict"] == "fail")
    causes = Counter(r.get("cause") or "(no cause given)" for r in rows if r["verdict"] == "fail")
    by_position = defaultdict(lambda: [0, 0])
    for r in rows:
        by_position[r.get("position") or "?"][0] += r["verdict"] == "pass"
        by_position[r.get("position") or "?"][1] += 1
    examples = defaultdict(list)
    for r in rows:
        if r["verdict"] == "fail" and len(examples[r.get("failure_type")]) < 2:
            examples[r.get("failure_type")].append(r.get("first_failure"))
    fails = [r for r in rows if r["verdict"] == "fail"]
    last5 = fails[-5:]
    earlier = {r.get("failure_type") for r in fails[:-5]}
    return {"labelled": len(rows), "passed": sum(r["verdict"] == "pass" for r in rows),
            "failure_types": types.most_common(), "causes": causes.most_common(), "examples": dict(examples),
            "pass_rate_by_position": {p: f"{v[0]} of {v[1]}" for p, v in by_position.items()},
            "saturated": len(fails) >= 10 and all(r.get("failure_type") in earlier for r in last5)}


def chance_of_at_least(agree: int, n: int) -> float:
    """Probability of agreeing at least `agree` times in n pairs by coin flip."""
    return sum(math.comb(n, k) for k in range(agree, n + 1)) / 2 ** n


def pairs_from(items: list[dict[str, Any]], n: int, seed: int = 11) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    by_story = defaultdict(lambda: {"top": [], "bottom": []})
    for i in items:
        if i["story"] != "released" and i["position"] in {"top", "bottom"}:
            by_story[i["story"]][i["position"]].append(i)
        elif i["story"] != "released" and i["position"] == "middle":
            by_story[i["story"]]["bottom"].append(i)
    out = [(g["top"][0], g["bottom"][-1]) for g in by_story.values() if g["top"] and g["bottom"]]
    random.Random(seed).shuffle(out)
    return out[:n]


def _ask(prompt: str, allowed: set[str]) -> str:
    while True:
        answer = input(prompt).strip().casefold()
        if answer in allowed:
            return answer


def label(n: int, rater: str) -> None:
    items = load_all()
    done = {_clean(r.get("insight")).casefold()[:200] for r in _read(LABELS)}
    todo = stratified(items, n, done)
    types = list(dict.fromkeys([r.get("failure_type") for r in _read(LABELS) if r.get("failure_type")] + list(STARTER_TYPES)))
    print(f"{len(items)} past insights found; {len(todo)} to label now. p pass / f fail / s skip / q quit\n")
    for k, item in enumerate(todo, start=1):
        print(f"--- {k}/{len(todo)} ---\n{item['insight']}\n" + (f"\n{item['card']}\n" if item["card"] else ""))
        verdict = _ask("pass or fail? [p/f/s/q] ", {"p", "f", "s", "q"})
        if verdict == "q":
            break
        if verdict == "s":
            continue
        row = {"date": date.today().isoformat(), "rater": rater, "report_id": item["report_id"],
               "position": item["position"], "verdict": "pass" if verdict == "p" else "fail", "insight": item["insight"]}
        if verdict == "f":
            row["first_failure"] = input("The FIRST thing wrong, one sentence: ").strip()
            for i, t in enumerate(types, start=1):
                print(f"  {i}. {t}")
            choice = input("Failure type: its number, or type a new short name: ").strip()
            row["failure_type"] = types[int(choice) - 1] if choice.isdigit() and 0 < int(choice) <= len(types) else choice
            if row["failure_type"] and row["failure_type"] not in types:
                types.append(row["failure_type"])
            for key, cause in CAUSES.items():
                print(f"  {key}. {cause}")
            row["cause"] = CAUSES[_ask("Why did it fail? [1-5] ", set(CAUSES))]
        _append(LABELS, FIELDS, row)
    print_summary()


def print_summary() -> None:
    result = summary(_read(LABELS))
    print(f"\nLabelled {result['labelled']}, passed {result['passed']}.")
    print("Pass rate by ranking position:", result["pass_rate_by_position"])
    for name, count in result["failure_types"]:
        print(f"  {count:3d}  {name}  e.g. {' | '.join(e for e in result['examples'].get(name, []) if e)[:200]}")
    if result["causes"]:
        print("Why they failed (fix the most frequent first):")
        for name, count in result["causes"]:
            print(f"  {count:3d}  {name}")
    print("New failure types have stopped appearing - enough labels." if result["saturated"]
          else "Keep labelling until the last 5 failures add no new type.")


def run_pairs(n: int, rater: str) -> None:
    pairs = pairs_from(load_all(), n)
    if not pairs:
        print("No story with both a top and a lower-ranked insight in the saved reports.")
        return
    agree = 0
    rng = random.Random()
    for k, (top, bottom) in enumerate(pairs, start=1):
        first, second = (top, bottom) if rng.random() < 0.5 else (bottom, top)
        print(f"--- pair {k}/{len(pairs)} ---\nA: {first['insight']}\n\nB: {second['insight']}\n")
        chosen = _ask("Which is better? [a/b/q] ", {"a", "b", "q"})
        if chosen == "q":
            pairs = pairs[: k - 1]
            break
        picked = first if chosen == "a" else second
        agrees = picked is top
        agree += agrees
        _append(PAIRS, PAIR_FIELDS, {"date": date.today().isoformat(), "rater": rater, "report_id": top["report_id"],
                                     "top": top["insight"], "bottom": bottom["insight"], "chosen": picked["insight"],
                                     "agrees": int(agrees)})
    if pairs:
        print(f"\nYou agreed with the app's ranking on {agree} of {len(pairs)} pairs; by chance alone that is "
              f"{100 * chance_of_at_least(agree, len(pairs)):.0f}% likely.")
        print("Ranking usable as a shortlist." if len(pairs) >= 10 and agree >= 0.8 * len(pairs)
              else "Not enough agreement (or pairs) to trust the ranking yet.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--n", type=int, default=20)
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--pairs", type=int, default=0)
    args = parser.parse_args()
    if args.summary:
        print_summary()
        return 0
    rater = input("Your name (saved with each answer): ").strip() or "owner"
    if args.pairs:
        run_pairs(args.pairs, rater)
    else:
        label(args.n, rater)
    return 0


if __name__ == "__main__":
    sys.exit(main())
