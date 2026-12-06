"""Turn the expert points the app missed into reusable reasoning moves (v13.35, 6 Dec 2026).

    python tools/learn_moves.py tx-openai --version v13.35     # after: nugget_score.py score tx-openai --version v13.35
    python tools/learn_moves.py --list                         # approved moves
    python tools/learn_moves.py --retire M3                    # stop using one

For each VITAL expert point the app missed (support below full in data/nugget_scores.csv) on a DEVELOPMENT topic,
you say why it was missed (the five causes of tools/error_analysis.py):
* 1 missing information -> written to data/missing_inputs.csv (fixed by a new input, not a move);
* 2 missing reasoning step -> one Gemini call proposes a move: TRIGGER (words in any story that call for it),
  MOVE (the step, in general terms), EXAMPLE (the pattern with names removed), STORY TYPE (legal, deal, policy);
* 3-5 -> recorded only.
The leak guard (services/move_library.py) rejects a move containing any name, number, date or quoted phrase of
its tuning topic - "list each requested order and what it leaves out", never "Florida's order only covers
ChatGPT" - and the model gets one retry told what leaked. You approve, edit or reject each move. Held-out topics
are refused: moves learned there would turn the held-out score into a measure of memory.

Research report of 6 Dec: AnalysisBank - moves stored as trigger -> move -> example and run one per call raised
novel, data-grounded insight 1.7-3.7x; whole-workflow memory did not. Prompt optimisation (DSPy and similar) is
not used before 50-100 labelled items: it would memorise the tuning topics.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any, Callable, Mapping

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MISSES = ROOT / "data" / "nugget_misses.csv"
MISSING_INPUTS = ROOT / "data" / "missing_inputs.csv"
MISS_FIELDS = ["date", "topic_id", "version", "nugget_id", "cause", "note", "move_id"]


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _append(path: Path, fields: list[str], row: Mapping[str, Any]) -> None:
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        if new:
            writer.writeheader()
        writer.writerow({k: row.get(k, "") for k in fields})


def propose_prompt(point: str, app_text: str, problems: list[str] | None = None) -> str:
    return ("An expert analyst made the POINT below about a news story; an analysis app, given the same documents, "
            "did not. Write ONE reusable reasoning MOVE that would lead an analyst to points LIKE this on OTHER "
            "stories - a general step, not this story's conclusion.\n"
            "- trigger: 3-8 short words or phrases that appear in stories where the move applies (comma-separated);\n"
            "- move: the step as an instruction, 1-3 sentences, in general terms;\n"
            "- example: the pattern of this case with EVERY name, place, product, number and date replaced by a role "
            "(\"a state\", \"the company\", \"a rival\");\n- story_type: legal, deal, policy or any.\n"
            "No names, numbers, dates or quotations from this story anywhere.\n"
            + (("Your previous answer leaked the story: " + "; ".join(problems) + ". Remove those.\n") if problems else "")
            + "\nPOINT: " + _clean(point) + "\n\nWHAT THE APP WROTE (for contrast):\n" + str(app_text or "")[:3000]
            + '\n\nReturn JSON {"name":"short_snake_case","trigger":"","move":"","example":"","story_type":""}.')


def propose(point: str, app_text: str, terms: set[str], ask: Callable[[str], Any]) -> tuple[dict, list[str]]:
    """A move and its remaining leak problems (empty = clean), with one retry."""
    from services import move_library
    problems: list[str] = []
    move: dict = {}
    for _ in range(2):
        answer = ask(propose_prompt(point, app_text, problems or None))
        move = json.loads(answer) if isinstance(answer, str) else dict(answer)
        problems = move_library.leak_problems(move, terms)
        if not problems:
            break
    return move, problems


def learn(topic_id: str, version: str) -> int:
    from services import move_library, nugget_eval, project_env
    from tools.error_analysis import CAUSES
    topic = nugget_eval.load_topic(topic_id)
    if topic.get("split") != "dev":
        print(f"{topic_id} is a {topic.get('split')} topic: moves are learned only from development topics.")
        return 1
    from tools.nugget_score import STAGE, _read_scores
    scores = [r for r in _read_scores() if r["topic_id"] == topic_id and r["version"] == version
              and r["vital"] in {"1", "True"} and float(r["support"]) < 1.0]
    if not scores:
        print("No missed vital points for this topic and version (score it first with tools/nugget_score.py).")
        return 1
    nuggets = {n["nugget_id"]: n for n in nugget_eval.approved_nuggets(topic)}
    rows = [json.loads(l) for l in STAGE.read_text(encoding="utf-8").splitlines() if l.strip()] if STAGE.exists() else []
    app_text = nugget_eval.app_text_from_stage(rows, topic_id, version)
    terms = move_library.topic_terms([topic.get("story", "")] + [n["text"] for n in nuggets.values()]
                                     + [_clean(p.get("title")) for p in topic.get("expert_pieces") or []]
                                     + [app_text])
    project_env.load()
    from services.gemini_llm_service import GeminiLLMService
    llm = GeminiLLMService(default_json=True)
    ask = lambda p: llm.ask(p, system_prompt="Return one JSON object only.", temperature=0.3)
    existing = move_library.load(approved_only=False)
    count = len(existing)
    for row in scores:
        point = nuggets.get(row["nugget_id"], {}).get("text")
        if not point:
            continue
        print(f"\nMISSED ({row['support']}): {point}")
        for key, cause in CAUSES.items():
            print(f"  {key}. {cause}")
        while (cause := input("Why did the app miss it? [1-5] ").strip()) not in CAUSES:
            pass
        note = input("One line on what was missing (optional): ").strip()
        miss = {"date": date.today().isoformat(), "topic_id": topic_id, "version": version,
                "nugget_id": row["nugget_id"], "cause": CAUSES[cause], "note": note}
        if cause == "1":
            _append(MISSING_INPUTS, ["date", "topic_id", "nugget_id", "point", "note"],
                    {"date": miss["date"], "topic_id": topic_id, "nugget_id": row["nugget_id"], "point": point, "note": note})
        if cause == "2":
            move, problems = propose(point, app_text, terms, ask)
            print(f"\nPROPOSED MOVE ({move.get('story_type')}):\n  trigger: {move.get('trigger')}\n  move: {move.get('move')}"
                  f"\n  example: {move.get('example')}")
            if problems:
                print(f"  LEAK CHECK FAILED: {problems} - not saved.")
            else:
                choice = input("approve? y / e edit the move sentence / n: ").strip().casefold()
                if choice in {"y", "e"}:
                    if choice == "e":
                        move["move"] = input("move: ").strip() or move["move"]
                        problems = move_library.leak_problems(move, terms)
                    if problems:
                        print(f"  LEAK CHECK FAILED after edit: {problems} - not saved.")
                    else:
                        count += 1
                        move_id = f"M{count}"
                        move_library.append({"move_id": move_id, "name": _clean(move.get("name"))[:60],
                                             "trigger": _clean(move.get("trigger")), "move": _clean(move.get("move")),
                                             "example": _clean(move.get("example")),
                                             "story_type": _clean(move.get("story_type")),
                                             "learned_from_topic": topic_id, "learned_from_cause": "missing reasoning step",
                                             "approved": True, "date": date.today().isoformat()})
                        miss["move_id"] = move_id
                        print(f"  saved as {move_id}")
        _append(MISSES, MISS_FIELDS, miss)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("topic", nargs="?")
    parser.add_argument("--version", default="")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--retire", default="")
    args = parser.parse_args()
    from services import move_library
    if args.list:
        for m in move_library.load():
            print(f"{m['move_id']} [{m.get('story_type')}] from {m.get('learned_from_topic')}: {m['move']}\n"
                  f"    trigger: {m.get('trigger')}")
        return 0
    if args.retire:
        path = move_library.path()
        rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.exists() else []
        for r in rows:
            if r.get("move_id") == args.retire:
                r["retired"] = True
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"{args.retire} retired.")
        return 0
    if not args.topic or not args.version:
        parser.error("give a topic and --version")
    return learn(args.topic, args.version)


if __name__ == "__main__":
    sys.exit(main())
