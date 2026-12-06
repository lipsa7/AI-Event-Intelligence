"""Score the app against expert points, pooled over held-out topics (v13.35, 6 Dec 2026).

Set up a topic (once):
    python tools/nugget_score.py new tx-openai --split dev --as-of 2026-10-24 --run RUN-4367E5FE6BE84506BBC92CBB \\
        --story "Texas sues OpenAI over minors and asks for a court-appointed evaluator"
    python tools/nugget_score.py piece tx-openai --url https://... --title "..." --text-file pieces/csa.txt
    python tools/nugget_score.py draft tx-openai      # 1 Gemini call per piece lists its points; you approve each

Run the app blind on it, then score (the outside judge checks each point; it must quote the app's words):
    python try_variants.py RUN-... --topic tx-openai --slots 1 --max-calls 60
    python tools/nugget_score.py score tx-openai --version v13.35
    python tools/nugget_score.py report --versions v13.34 v13.35

Paste each expert piece's text into a file yourself (--text-file): the tool never downloads expert pages, and a
blind run blocks their sites (services/blind_mode.py reads every topic's piece links). Research report of 6 Dec:
about 6 development topics (moves may be learned from them) and 10-12 held-out topics (only scored); vital-point
recall pooled over held-out topics with an interval; per topic only the direction, in a sign test. The pooled
result is flagged until 6 held-out topics have been scored for both versions compared.
Scores go to data/nugget_scores.csv.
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
SCORES = ROOT / "data" / "nugget_scores.csv"
STAGE = ROOT / "data" / "stage_candidates.jsonl"
FIELDS = ["date", "topic_id", "split", "version", "nugget_id", "vital", "support", "quote", "judge"]


def _read_scores() -> list[dict[str, str]]:
    if not SCORES.exists():
        return []
    with SCORES.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_scores(rows: list[dict]) -> None:
    SCORES.parent.mkdir(parents=True, exist_ok=True)
    with SCORES.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in FIELDS})


def cmd_new(args) -> int:
    from services import nugget_eval
    path = nugget_eval.TOPICS / f"{args.topic}.json"
    if path.exists():
        print(f"{path.relative_to(ROOT)} exists.")
        return 1
    nugget_eval.save_topic({"topic_id": args.topic, "split": args.split, "as_of": args.as_of, "story": args.story,
                            "run_id": args.run, "expert_pieces": [], "nuggets": []})
    print(f"Created {path.relative_to(ROOT)} ({args.split}).")
    return 0


def cmd_piece(args) -> int:
    from services import nugget_eval
    topic = nugget_eval.load_topic(args.topic)
    topic["expert_pieces"].append({"url": args.url, "title": args.title, "publisher": args.publisher,
                                   "date": args.date, "text_file": args.text_file})
    nugget_eval.save_topic(topic)
    print(f"{len(topic['expert_pieces'])} expert piece(s) on {args.topic}; their sites are blocked in blind runs.")
    return 0


def cmd_draft(args) -> int:
    from services import nugget_eval, project_env
    from services.gemini_llm_service import GeminiLLMService
    project_env.load()
    topic = nugget_eval.load_topic(args.topic)
    llm = GeminiLLMService(default_json=True)
    count = len(topic["nuggets"])
    for piece in topic["expert_pieces"]:
        if piece.get("drafted") or not piece.get("text_file"):
            continue
        text = (ROOT / piece["text_file"]).read_text(encoding="utf-8") if not Path(piece["text_file"]).is_absolute() \
            else Path(piece["text_file"]).read_text(encoding="utf-8")
        answer = llm.ask(nugget_eval.draft_prompt(text, topic["story"]), system_prompt="Return one JSON object only.",
                         temperature=0.1)
        data = json.loads(answer) if isinstance(answer, str) else answer
        print(f"\n=== {piece.get('title') or piece.get('url')}")
        for n in data.get("nuggets") or []:
            print(f"\n{'[VITAL] ' if n.get('vital') else ''}{n.get('text')}")
            choice = input("keep? y / n / v toggle vital / e edit: ").strip().casefold()
            if choice == "n":
                continue
            vital = bool(n.get("vital")) != (choice == "v")
            text_n = input("your wording: ").strip() if choice == "e" else n.get("text")
            count += 1
            topic["nuggets"].append({"nugget_id": f"N{count}", "text": text_n, "vital": vital,
                                     "from": piece.get("url"), "approved": True})
        piece["drafted"] = True
        nugget_eval.save_topic(topic)
    print(f"\n{len(nugget_eval.approved_nuggets(topic))} approved points on {args.topic}, "
          f"{sum(1 for n in nugget_eval.approved_nuggets(topic) if n.get('vital'))} vital.")
    return 0


def cmd_score(args) -> int:
    from services import nugget_eval, outside_judge, project_env
    project_env.load()
    topic = nugget_eval.load_topic(args.topic)
    nuggets = nugget_eval.approved_nuggets(topic)
    if args.file:
        app_text = Path(args.file).read_text(encoding="utf-8")
    else:
        rows = [json.loads(l) for l in STAGE.read_text(encoding="utf-8").splitlines() if l.strip()] if STAGE.exists() else []
        app_text = nugget_eval.app_text_from_stage(rows, args.topic, args.version)
    if not app_text.strip() or not nuggets:
        print("Nothing to score: no app text for this topic and version, or no approved points.")
        return 1
    if not args.manual and not outside_judge.available_simple():
        print("No outside judge (GROQ_API_KEY): use --manual to mark each point yourself.")
        return 1
    kept = [r for r in _read_scores() if not (r["topic_id"] == args.topic and r["version"] == args.version)]
    new = []
    for n in nuggets:
        if args.manual:
            print(f"\nPOINT: {n['text']}")
            level = {"f": 1.0, "p": 0.5}.get(input("in the app's text? f full / p partial / n none: ").strip().casefold(), 0.0)
            quote, judge = "", "owner"
        else:
            level, quote = nugget_eval.parse_support(outside_judge.ask_simple(nugget_eval.support_prompt(n["text"], app_text)),
                                                     app_text)
            judge = "outside:" + outside_judge.model_simple()
        new.append({"date": date.today().isoformat(), "topic_id": args.topic, "split": topic.get("split", "dev"),
                    "version": args.version, "nugget_id": n["nugget_id"], "vital": int(bool(n.get("vital"))),
                    "support": level, "quote": quote, "judge": judge})
        print(f"  {n['nugget_id']} {'VITAL ' if n.get('vital') else ''}{level}: {n['text'][:90]}")
    _write_scores(kept + new)
    vital = [r["support"] for r in new if r["vital"]]
    if vital:
        share = sum(vital) / len(vital)
        print(f"\nVital points covered on {args.topic}: {share:.0%} (one topic is noisy; read the pooled report).")
    return 0


def cmd_report(args) -> int:
    from services import nugget_eval
    result = nugget_eval.report(_read_scores(), nugget_eval.all_topics(), args.versions)
    for version, entry in result["versions"].items():
        for split in ("heldout", "dev"):
            e = entry.get(split) or {}
            if not e.get("topics"):
                continue
            print(f"{version} {split}: {e['topics']} topics, {e['vital_nuggets']} vital points, pooled recall "
                  f"{e['pooled_vital_recall']} (95% {e['interval_95'] or 'needs 2+ topics'}), "
                  f"{e['topics_at_80_percent']} topic(s) at 80% or more")
    comp = result.get("comparison")
    if comp:
        print(f"\n{comp['from']} -> {comp['to']} on {comp['heldout_topics_both']} held-out topics: better on "
              f"{comp['better']}, worse on {comp['worse']}, same on {comp['same']}; sign test p = {comp['sign_test_p']}")
        if not comp["active"]:
            print(f"Fewer than {nugget_eval.ACTIVE_HELDOUT} held-out topics scored for both: not yet evidence either way.")
    print("\nAn 8-9 card also needs: at least one new point the experts missed, checked against the filing, and "
          "your 3-card review; forecasts are scored separately (tools/forecast_scorecard.py).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new"); p.add_argument("topic"); p.add_argument("--split", choices=("dev", "heldout"), required=True)
    p.add_argument("--as-of", required=True); p.add_argument("--story", required=True); p.add_argument("--run", default="")
    p = sub.add_parser("piece"); p.add_argument("topic"); p.add_argument("--url", required=True)
    p.add_argument("--title", default=""); p.add_argument("--publisher", default=""); p.add_argument("--date", default="")
    p.add_argument("--text-file", default="")
    p = sub.add_parser("draft"); p.add_argument("topic")
    p = sub.add_parser("score"); p.add_argument("topic"); p.add_argument("--version", required=True)
    p.add_argument("--file", default=""); p.add_argument("--manual", action="store_true")
    p = sub.add_parser("report"); p.add_argument("--versions", nargs="+", required=True)
    args = parser.parse_args()
    return {"new": cmd_new, "piece": cmd_piece, "draft": cmd_draft, "score": cmd_score, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
