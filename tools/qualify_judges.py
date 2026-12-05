"""Which outside judge to trust for legal checks: a short CaseHOLD test (v13.32).

    python tools/qualify_judges.py               # 30 CaseHOLD questions to each Groq judge (about 90 calls)
    python tools/qualify_judges.py --n 50
    python tools/qualify_judges.py --file my_items.jsonl   # {"context": "...", "endings": [5 holdings], "label": 0-4}

Research report of 23 Nov 2026, item 8: before trusting the judges' answers on the legal-mechanism checks,
run a 30-50 item subset of CaseHOLD (Zheng et al. 2021: over 53,000 multiple-choice questions - pick the
holding a citing passage refers to) or LegalBench (Guha et al. 2023, 162 tasks) through gpt-oss-120b,
gpt-oss-20b and Qwen, and see which is right most often. Each question has one correct answer, so this
measures the judges on a checkable task, not on open-ended quality. Speculative in the report: how well
CaseHOLD accuracy predicts accuracy on this pipeline's own checks has not been measured.
Items come from the LexGLUE copy of CaseHOLD through the Hugging Face datasets server (no extra package);
the result is printed and appended to data/judge_qualification.csv. Nothing else is written.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
URL = ("https://datasets-server.huggingface.co/rows?dataset=coastalcph%2Flex_glue&config=case_hold"
       "&split=test&offset={offset}&length={n}")


def fetch(n: int, offset: int) -> list[dict]:
    import requests
    response = requests.get(URL.format(offset=offset, n=n), timeout=60)
    response.raise_for_status()
    rows = [r.get("row") or {} for r in response.json().get("rows") or []]
    return [r for r in rows if r.get("context") and len(r.get("endings") or []) >= 2]


def load_file(path: str) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def prompt(item: dict) -> str:
    options = "\n".join(f"{n}. {text}" for n, text in enumerate(item["endings"]))
    return ("A court opinion cites a case where <HOLDING> appears. Which holding is the one cited?\n\nPASSAGE: "
            + str(item["context"])[:2500] + "\n\nHOLDINGS:\n" + options
            + '\n\nReturn JSON {"answer": <number of the holding>}.')


def answer_of(text: str) -> int | None:
    match = re.search(r'"answer"\s*:\s*"?(\d)', str(text or "")) or re.search(r"\b(\d)\b", str(text or ""))
    return int(match.group(1)) if match else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--n", type=int, default=30)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--file", default="")
    args = parser.parse_args()
    from services import outside_judge
    try:
        items = load_file(args.file) if args.file else fetch(args.n, args.offset)
    except Exception as error:
        print(f"Could not load CaseHOLD items ({type(error).__name__}: {error}). Use --file with your own items.")
        return 1
    items = items[: args.n]
    if not items:
        print("No items.")
        return 1
    judges = []
    if outside_judge.available():
        judges.append((outside_judge.model(), outside_judge.ask))
    if outside_judge.available_simple() and outside_judge.model_simple() not in {j[0] for j in judges}:
        judges.append((outside_judge.model_simple(), outside_judge.ask_simple))
    if outside_judge.provider() == "groq":
        judges.append(("other developer (Qwen)", outside_judge.ask_other_developer))
    if not judges:
        print("No outside judge: set GROQ_API_KEY in .env.")
        return 1
    rows = []
    for name, ask in judges:
        right = answered = 0
        for item in items:
            try:
                got = answer_of(ask(prompt(item)))
            except Exception as error:
                print(f"  {name}: stopped ({type(error).__name__}) after {answered} answers")
                break
            answered += got is not None
            right += got is not None and got == int(item["label"])
            time.sleep(2.1)   # Groq free plan: 30 requests a minute per model
        accuracy = round(right / len(items), 3) if items else None
        print(f"{name}: {right} of {len(items)} right ({accuracy:.0%}); {answered} answered. Chance is 20%.")
        rows.append({"when": datetime.now().strftime("%Y-%m-%d %H:%M"), "judge": name, "items": len(items),
                     "right": right, "accuracy": accuracy})
    path = ROOT / "data" / "judge_qualification.csv"
    new = not path.exists()
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["when", "judge", "items", "right", "accuracy"])
        if new:
            writer.writeheader()
        writer.writerows(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
