"""Rate the ideas a run wrote; every rating feeds the next run (v13.31; rating loop v13.45).

    python tools/rate_insights.py                 # the latest run's ranked idea list (data/idea_lists/latest.json)
    python tools/rate_insights.py REPORT-ID       # a saved report's insights and drafts
    python tools/rate_insights.py --import FILE.csv --rater reviewer   # add ratings written elsewhere (columns:
                                                  # insight, score 1-10, reason; rater owner or reviewer)

v13.45 (owner requirement 4, "a rating loop after every run"): each idea gets g / e / r, a score out of 10 and a
reason. The row is appended to data/insight_review_90.csv with v7_outcome "review: N/10 - reason", so with no
other step (1) the next run's ranking model (services/idea_ranker.py) retrains on it, (2) the writer is shown the
best earlier draft of the story (variant_view.best_earlier_draft) and (3) that best earlier idea stays in the
run's list until a newer idea on the story is rated higher. Reviewer ratings go in your_rating, never my_rating.

Both research reports of 22 Nov: 90 labels are too few to certify a judge (Eugene Yan: "at least 50-100
failures out of 200+ total samples"; a precision of 0.7 on ~20 predicted positives has a 95% interval of
about 0.48-0.85), and the ratings that teach it most are the ones the judge is least sure about. Each answer
is appended to data/insight_review_90.csv in the same columns, so tools/calibrate_par.py uses it next time.
Keys: g = good, e = explanatory/speculative, r = generic restatement, s = skip, q = quit.
"""
from __future__ import annotations

import csv
import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LABELS = {"g": "good", "e": "explanatory/speculative", "r": "generic restatement"}


def candidates(report_id: str = "") -> tuple[str, list[str]]:
    uri = (ROOT / "data" / "reports.sqlite3").resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        query = ("SELECT r.report_id, v.payload_json FROM reports r JOIN report_revisions v "
                 "ON v.report_revision_id = r.current_revision_id ")
        row = (db.execute(query + "WHERE r.report_id = ?", (report_id,)).fetchone() if report_id
               else db.execute(query + "ORDER BY r.created_at DESC LIMIT 1").fetchone())
    if not row:
        raise SystemExit("No report found.")
    sections = json.loads(row[1]).get("sections") or {}
    meta = sections.get("analysis_metadata") or {}
    texts = [r.get("text") for r in (meta.get("run_metrics") or {}).get("rate_next") or []]
    texts += [i.get("text") or i.get("insight") for i in sections.get("hidden_insights") or [] if isinstance(i, dict)]
    for combo in ((meta.get("claim_support_gate") or {}).get("exploration") or {}).get("combinations") or []:
        texts += [k.get("insight") for k in combo.get("kept") or []]
        texts += [d.get("insight") for d in combo.get("variant_dropped") or []]
    seen, out = set(), []
    for text in texts:
        text = " ".join(str(text or "").split())
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return row[0], out


def latest_list() -> tuple[str, list[dict]]:
    path = ROOT / "data" / "idea_lists" / "latest.json"
    if not path.exists():
        return "", []
    data = json.loads(path.read_text(encoding="utf-8"))
    return str(data.get("run_id") or "latest run"), [i for i in data.get("ideas") or [] if isinstance(i, dict)]


def _append(path: Path, fields: list[str], row: dict) -> None:
    with path.open("a", encoding="utf-8", newline="") as handle:
        csv.DictWriter(handle, fieldnames=fields).writerow({**{f: "" for f in fields}, **row})


def _label(score: int | None, key: str = "") -> str:
    if key in LABELS:
        return LABELS[key]
    return "good" if (score or 0) >= 7 else "explanatory/speculative"


def import_ratings(source: str, rater: str) -> int:
    """Ratings written elsewhere (e.g. the reviewer's after a run): columns insight, score, reason."""
    path = ROOT / "data" / "insight_review_90.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    fields = list(rows[0].keys()) if rows else ["no", "date", "my_rating", "your_rating", "v7_outcome", "insight"]
    rated = {" ".join((r.get("insight") or "").split()) for r in rows}
    next_no = max([int(r["no"]) for r in rows if str(r.get("no", "")).isdigit()] or [0]) + 1
    added = 0
    with open(source, encoding="utf-8-sig", newline="") as handle:
        for new in csv.DictReader(handle):
            text = " ".join((new.get("insight") or "").split())
            try:
                score = int(str(new.get("score") or "").split("/")[0])
            except ValueError:
                continue
            if not text or text in rated:
                continue
            label = _label(score, (new.get("label") or "").strip()[:1].casefold())
            _append(path, fields, {"no": str(next_no), "date": date.today().isoformat(),
                                   "my_rating" if rater == "owner" else "your_rating": label,
                                   "v7_outcome": f"review: {score}/10 - " + " ".join((new.get("reason") or "").split()),
                                   "insight": text})
            rated.add(text)
            next_no += 1
            added += 1
    print(f"{added} {rater} rating(s) added to {path.name}.")
    return added


def main() -> int:
    if len(sys.argv) > 2 and sys.argv[1] == "--import":
        rater = sys.argv[sys.argv.index("--rater") + 1] if "--rater" in sys.argv else "reviewer"
        import_ratings(sys.argv[2], "owner" if rater == "owner" else "reviewer")
        return 0
    if len(sys.argv) == 1:
        run_id, ideas = latest_list()
        if ideas:
            return rate_list(run_id, ideas)
    report_id, texts = candidates(sys.argv[1] if len(sys.argv) > 1 else "")
    path = ROOT / "data" / "insight_review_90.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    rated = {" ".join((r.get("insight") or "").split()) for r in rows}
    fields = list(rows[0].keys()) if rows else ["no", "date", "my_rating", "your_rating", "v7_outcome", "insight"]
    next_no = max([int(r["no"]) for r in rows if str(r.get("no", "")).isdigit()] or [0]) + 1
    todo = [t for t in texts if t not in rated]
    print(f"{report_id}: {len(todo)} unrated insight(s). g good / e explanatory-speculative / r generic restatement / s skip / q quit")
    added = 0
    for text in todo:
        print("\n" + text)
        answer = input("> ").strip().casefold()[:1]
        if answer == "q":
            break
        if answer not in LABELS:
            continue
        with path.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writerow({**{f: "" for f in fields}, "no": str(next_no), "date": date.today().isoformat(),
                             "my_rating": LABELS[answer], "v7_outcome": "rated with tools/rate_insights.py",
                             "insight": text})
        next_no += 1
        added += 1
    print(f"\n{added} rating(s) added to {path.name} ({len(rows) + added} in total). "
          "Rerun tools/calibrate_par.py when you have about 20 new ones.")
    return 0


def rate_list(run_id: str, ideas: list[dict]) -> int:
    """v13.45: the run's ranked list, in its order, each with g/e/r, a score and a reason."""
    path = ROOT / "data" / "insight_review_90.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    rated = {" ".join((r.get("insight") or "").split()) for r in rows}
    fields = list(rows[0].keys()) if rows else ["no", "date", "my_rating", "your_rating", "v7_outcome", "insight"]
    next_no = max([int(r["no"]) for r in rows if str(r.get("no", "")).isdigit()] or [0]) + 1
    todo = [i for i in ideas if " ".join(str(i.get("insight") or "").split()) not in rated]
    print(f"{run_id}: {len(todo)} unrated idea(s), in ranked order.")
    print("For each: g good / e explanatory-speculative / r generic restatement / s skip / q quit, "
          "then a score out of 10 and a one-line reason.")
    added = 0
    for item in todo:
        text = " ".join(str(item.get("insight") or "").split())
        print(f"\n#{item.get('rank')} [{item.get('status')}] " + text)
        if item.get("labels"):
            print("  labels: " + "; ".join(str(l) for l in item["labels"][:6]))
        answer = input("g/e/r/s/q > ").strip().casefold()[:1]
        if answer == "q":
            break
        if answer not in LABELS:
            continue
        try:
            score = int(input("score out of 10 > ").strip() or 0)
        except ValueError:
            score = 0
        reason = " ".join(input("reason > ").split())
        _append(path, fields, {"no": str(next_no), "date": date.today().isoformat(), "my_rating": LABELS[answer],
                               "v7_outcome": (f"review: {score}/10 - " if score else "rated - ") + reason,
                               "insight": text})
        next_no += 1
        added += 1
    print(f"\n{added} rating(s) added to {path.name}. The next run's ranking retrains on them automatically.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
