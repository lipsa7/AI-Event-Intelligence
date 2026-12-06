"""How often is each check wrong? A small human check of the app's judges (v13.35, 6 Dec 2026).

    python tools/judge_check.py              # label up to 100 (check, insight) pairs: about half the check passed
    python tools/judge_check.py --n 40       # fewer now; it resumes where you stopped
    python tools/judge_check.py --summary    # TPR / TNR per check, and the corrected pass rates

Research report of 6 Dec: "all checks pass" compounds judge error - ten checks that each wrongly fail a good idea
5% of the time pass a perfect idea only about 60% of the time - so before trusting a check's pass rate, measure it
on about 100 human labels, half where the check passed and half where it failed, and correct the rates with the
check's true-positive and true-negative rates (Rogan & Gladen 1978; services/eval_stats.py).

You see the insight and ONE plain question about it; you do not see what the check said (so you are not anchored).
Answers go to data/judge_labels.csv; the rates go to data/judge_accuracy.json, which the quality scorecard reads to
print corrected pass rates beside the raw ones. Only your answers are labels; no model labels anything here.
Keys: y meets it, n does not, s skip, q quit.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sqlite3
import sys
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LABELS = ROOT / "data" / "judge_labels.csv"
ACCURACY = ROOT / "data" / "judge_accuracy.json"
CANDIDATES = ROOT / "data" / "stage_candidates.jsonl"
FIELDS = ["date", "rater", "check", "check_passed", "human_passed", "insight"]
# the rubric items a reader can judge from the insight itself (quote checks need the sources, so are left out)
QUESTIONS = {
    "forecast": "Is the forecast dated and genuinely uncertain, and would it come out differently if the insight "
                "were wrong (not a routine step such as a motion to dismiss)?",
    "not_restated": "Is the main point something the news coverage and published analysis do NOT already say?",
    "quantified": "Does a number carry the argument (remove it and the conclusion no longer follows)?",
    "mechanism": "Does it explain HOW the outcome happens, in at least two connected steps (law, rule or "
                 "incentive -> consequence for a named party)?",
    "alternatives": "Does it name a real rival explanation and the assumption the whole argument rests on?",
    "linked": "Does each step follow from the one before (no unrelated facts glued together)?",
}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def items_from_reports(db_path: Path | None = None) -> list[dict[str, Any]]:
    path = db_path or ROOT / "data" / "reports.sqlite3"
    if not path.exists():
        return []
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute("SELECT v.payload_json FROM reports r JOIN report_revisions v "
                          "ON v.report_revision_id = r.current_revision_id").fetchall()
    out = []
    for (payload,) in rows:
        try:
            meta = _m(_m(json.loads(payload).get("sections")).get("analysis_metadata"))
        except ValueError:
            continue
        for combo in _m(_m(meta.get("claim_support_gate")).get("exploration")).get("combinations") or []:
            for item in list(_m(combo).get("kept") or []) + list(_m(combo).get("variant_dropped") or []):
                if _m(item).get("rubric") and _clean(item.get("insight")):
                    out.append({"insight": _clean(item.get("insight")), "rubric": dict(item["rubric"])})
    return out


def items_from_stage(path: Path = CANDIDATES) -> list[dict[str, Any]]:
    out = []
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            cand = _m(json.loads(line).get("candidate"))
        except ValueError:
            continue
        rubric = _m(_m(cand.get("metadata")).get("rubric"))
        text = _clean(cand.get("insight") or cand.get("text"))
        if rubric and text:
            full = text + ("\n\nFULL ANALYSIS: " + _clean(cand.get("analysis")) if cand.get("analysis") else "")
            out.append({"insight": full, "rubric": dict(rubric)})
    return out


def tasks(items: Iterable[Mapping[str, Any]], n: int, done: set[tuple[str, str]], seed: int = 5) -> list[dict[str, Any]]:
    """(check, insight) pairs, about half where the check passed and half where it failed, spread over checks."""
    passed, failed = [], []
    seen = set()
    for item in items:
        for check in QUESTIONS:
            value = item["rubric"].get(check)
            key = (check, item["insight"][:200].casefold())
            if value not in (0, 1) or key in done or key in seen:
                continue
            seen.add(key)
            (passed if value == 1 else failed).append({"check": check, "check_passed": int(value),
                                                       "insight": item["insight"]})
    rng = random.Random(seed)
    out = []
    for group in (passed, failed):
        rng.shuffle(group)
        by_check: dict[str, list] = {}
        for t in group:
            by_check.setdefault(t["check"], []).append(t)
        picked = []
        while len(picked) < n // 2 and any(by_check.values()):
            for check in list(by_check):
                if by_check[check] and len(picked) < n // 2:
                    picked.append(by_check[check].pop())
        out += picked
    rng.shuffle(out)
    return out


def _read() -> list[dict[str, str]]:
    if not LABELS.exists():
        return []
    with LABELS.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _append(row: Mapping[str, Any]) -> None:
    new = not LABELS.exists()
    LABELS.parent.mkdir(parents=True, exist_ok=True)
    with LABELS.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if new:
            writer.writeheader()
        writer.writerow({k: row.get(k, "") for k in FIELDS})


def accuracy(rows: Iterable[Mapping[str, str]]) -> dict[str, Any]:
    from services import eval_stats
    by_check: dict[str, list[tuple[bool, bool]]] = {}
    for r in rows:
        if r.get("human_passed") in {"0", "1"} and r.get("check_passed") in {"0", "1"}:
            by_check.setdefault(r["check"], []).append((r["check_passed"] == "1", r["human_passed"] == "1"))
    out = {check: eval_stats.judge_rates(pairs) for check, pairs in by_check.items()}
    everything = [p for pairs in by_check.values() for p in pairs]
    if everything:
        out["_all"] = eval_stats.judge_rates(everything)
    return out


def summary_lines(acc: Mapping[str, Mapping[str, Any]]) -> list[str]:
    from services import eval_stats
    lines = []
    total = _m(acc.get("_all"))
    lines.append(f"Labels: {total.get('labels', 0)} ({total.get('human_pass', 0)} you passed, "
                 f"{total.get('human_fail', 0)} you failed). Target: about 100, half and half.")
    chance = 1.0
    for check in QUESTIONS:
        rates = _m(acc.get(check))
        if not rates:
            continue
        ok = eval_stats.usable(rates)
        lines.append(f"  {check:13s} n={rates['labels']:3d}  TPR {rates.get('tpr')} {rates.get('tpr_95')}  "
                     f"TNR {rates.get('tnr')} {rates.get('tnr_95')}  agreement {rates.get('agreement')}"
                     + ("" if ok else "  (too few labels on one side to use)"))
        if ok and rates.get("tpr") is not None:
            chance *= float(rates["tpr"])
    if chance < 1.0:
        lines.append(f"A good insight would pass every usable check about {round(100 * chance)}% of the time "
                     "(product of their TPRs): requiring all of them rejects the rest of the good ones.")
    return lines


def label(n: int, rater: str) -> None:
    done = {(r["check"], _clean(r["insight"])[:200].casefold()) for r in _read()}
    todo = tasks(items_from_stage() + items_from_reports(), n, done)
    if not todo:
        print("Nothing to label: no saved candidates with a rubric (run try_variants.py first).")
        return
    print(f"{len(todo)} questions. y meets it / n does not / s skip / q quit\n")
    for k, t in enumerate(todo, start=1):
        print(f"--- {k}/{len(todo)} ---\n{t['insight']}\n\nQUESTION: {QUESTIONS[t['check']]}")
        while (answer := input("[y/n/s/q] ").strip().casefold()) not in {"y", "n", "s", "q"}:
            pass
        if answer == "q":
            break
        if answer == "s":
            continue
        _append({"date": date.today().isoformat(), "rater": rater, "check": t["check"],
                 "check_passed": t["check_passed"], "human_passed": int(answer == "y"), "insight": t["insight"]})
    print_summary()


def print_summary() -> None:
    acc = accuracy(_read())
    ACCURACY.parent.mkdir(parents=True, exist_ok=True)
    ACCURACY.write_text(json.dumps(acc, indent=2), encoding="utf-8")
    print("\n".join(summary_lines(acc)))
    print(f"Saved to {ACCURACY.relative_to(ROOT)}; the quality scorecard now prints corrected pass rates for "
          "usable checks.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--n", type=int, default=100)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    if args.summary:
        print_summary()
        return 0
    rater = input("Your name (saved with each answer): ").strip() or "owner"
    label(args.n, rater)
    return 0


if __name__ == "__main__":
    sys.exit(main())
