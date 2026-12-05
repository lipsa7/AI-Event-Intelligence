"""Blind side-by-side test: your pipeline's insights against paragraphs from analyst publications (v13.31).

The only credible proof that insights are "at par" (both research reports of 22 Nov): blind pairwise
comparison by readers, not LLM judges - LLM judges agree with expert reviewers on novelty about as often as
chance (Si et al.: best judge 53.3% vs 56.1% between reviewers).

1) Fill data/blind_pairs_input.csv with columns:
     event, pipeline_text, pipeline_date, benchmark_text, benchmark_source, benchmark_date
   One row per event: your app's insight and a same-event paragraph from Money Stuff, FT Lex, Lawfare,
   BIG, Stratechery etc. The app's insight must be dated BEFORE the benchmark piece (so it could not have
   drawn on it); rows that are not are skipped.
2) python tools/blind_pairs.py make [--raters 3] [--no-normalize]
                                        -> one sheet per rater, data/blind_sheet_<rater>.csv, with A/B in a
                                           different random order for each rater (MT-Bench: judges favour a
                                           position, so every pair is seen in both orders across raters),
                                           formatting, bylines and publication names stripped, both texts rewritten
                                           into one neutral style by the outside model (Si et al.; kept only if code
                                           confirms every number and name survived) and cut to the same length, and
                                           data/blind_key.csv (do not open)
3) Each reader fills "choice" with A, B or tie (and "reason") in their own sheet - you and 1-2 others who read
   these publications. Readers are not LLMs: LLM judges are near chance on this kind of quality (JudgeBench;
   Si et al.: 43.3-53.3% agreement with expert reviewers against 56.1% between reviewers), so the Groq judges
   stay on the pipeline's yes/no checks only.
4) python tools/blind_pairs.py score    -> the app's win rate (ties count half) with a 95% Wilson interval, per
                                           rater and per publication, the parity verdict, and
                                           data/pairwise_labels.csv for `python tools/calibrate_par.py --labels
                                           data/pairwise_labels.csv` (calibration fitted on human pairwise
                                           outcomes rather than rubric totals - research report of 23 Nov).
Sample size (research report of 23 Nov, Wilson-interval arithmetic): at 50 judgments a 60% win rate gives
46-72% and cannot exclude parity; at 100 judgments it gives 50-69%. Plan about 100 judgments per claim,
spread across several raters (expert agreement on idea quality is only 56.1%, Si et al.). "At par" is
claimed only when the lower bound of the 95% interval is at least 40% (non-inferiority at a 40% margin).
"""
from __future__ import annotations

import csv
import math
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


TARGET_JUDGMENTS = 100      # research report of 23 Nov
PARITY_LOWER_BOUND = 0.40   # non-inferiority at a 40% margin
_OUTLETS = re.compile(r"\b(stratechery|money stuff|bloomberg|financial times|ft lex|lex column|lawfare|matt levine|"
                      r"ben thompson|reuters|the information|axios|the verge)\b", re.I)


def _plain(text: str) -> str:
    """Formatting, publication names and bylines removed, so readers judge substance, not voice."""
    text = re.sub(r"[*_#>`\[\]]", "", str(text or ""))
    text = re.sub(r"(?im)^\s*(by|written by)\s+[^\n]{0,60}$", "", text)
    text = _OUTLETS.sub("[outlet]", text)
    return " ".join(text.split())


def _cut(text: str, words: int) -> str:
    parts = text.split()
    return " ".join(parts[:words]) + (" ..." if len(parts) > words else "")


NORMALISE_PROMPT = (
    "Rewrite this paragraph in plain, neutral analytical prose of about {words} words. Keep every claim, number, "
    "date, name and the order of the argument; add nothing; drop jokes, first-person voice, rhetorical questions, "
    "headings and signature phrases. Return JSON {{\"text\": \"...\"}}.\n\nPARAGRAPH:\n{text}")


def _facts(text: str) -> tuple[set[str], set[str]]:
    numbers = set(re.findall(r"\d[\d,.]*", text))
    names = set(re.findall(r"\b[A-Z][a-zA-Z]{2,}\b", text))
    return numbers, names


def normalise(text: str, words: int, ask) -> tuple[str, bool]:
    """Si et al. (ICLR 2025) style normalisation: an LLM rewrites both texts in one neutral style so readers judge
    substance, not voice (it brought experts' AI-vs-human detection down to 50%). The rewrite is used only if code
    confirms it kept every number, at least 80% of the names, and a length within 70-130% of the target;
    otherwise the plain text stands. Rewriting is not judging - no verdict is asked of the model."""
    import json as _json
    try:
        reply = str(ask(NORMALISE_PROMPT.format(words=words, text=text)))
        match = re.search(r"\{.*\}", reply, re.S)
        new = " ".join(str((_json.loads(match.group(0)) if match else {}).get("text") or "").split())
    except Exception:
        return text, False
    old_numbers, old_names = _facts(text)
    new_numbers, new_names = _facts(new)
    n = len(new.split())
    if not new or not old_numbers <= new_numbers or (old_names and len(old_names & new_names) < 0.8 * len(old_names)) \
            or not 0.7 * words <= n <= 1.3 * words:
        return text, False
    return _cut(new, words), True


def make(seed: int = 22, raters: int = 1, normalize: bool = True) -> int:
    source = DATA / "blind_pairs_input.csv"
    if not source.exists():
        print(f"Create {source} first (see the instructions at the top of this file).")
        return 1
    with source.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    ask, normalised = None, 0
    if normalize:
        try:
            sys.path.insert(0, str(ROOT))
            from services import outside_judge
            ask = outside_judge.ask if outside_judge.available() else None
        except Exception:
            ask = None
        if ask is None:
            print("No outside model for style normalisation (set GROQ_API_KEY); using plain text.")
    rng = random.Random(seed)
    sheets: dict[str, list[dict]] = {f"r{n}": [] for n in range(1, max(1, raters) + 1)}
    sheet, key, skipped = sheets["r1"], [], 0
    for n, row in enumerate(rows, start=1):
        if (row.get("pipeline_date") or "") > (row.get("benchmark_date") or "9999"):
            skipped += 1
            continue
        app, other = _plain(row.get("pipeline_text")), _plain(row.get("benchmark_text"))
        if not app or not other:
            skipped += 1
            continue
        words = min(len(app.split()), len(other.split()), 250)
        app, other = _cut(app, words), _cut(other, words)
        if normalize and ask is not None:
            app, ok_a = normalise(app, words, ask)
            other, ok_b = normalise(other, words, ask)
            normalised += int(ok_a and ok_b)
        first = rng.random() < 0.5
        for r_index, (rater, rows_out) in enumerate(sheets.items()):
            app_is_a = first if r_index % 2 == 0 else not first   # position swapped between raters
            rows_out.append({"id": n, "event": row.get("event", ""), "A": app if app_is_a else other,
                             "B": other if app_is_a else app, "choice": "", "reason": ""})
            key.append({"id": n, "rater": rater, "app": "A" if app_is_a else "B",
                        "benchmark_source": row.get("benchmark_source", ""), "pipeline_text": app})
    outputs = [(("blind_sheet.csv" if raters <= 1 else f"blind_sheet_{rater}.csv"), rows_out)
               for rater, rows_out in sheets.items()] + [("blind_key.csv", key)]
    for name, rows_out in outputs:
        with (DATA / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows_out[0]) if rows_out else ["id"])
            writer.writeheader()
            writer.writerows(rows_out)
    print(f"{len(sheet)} pairs x {max(1, raters)} rater sheet(s) written to data/ ({skipped} skipped: app insight not "
          f"earlier, or empty). Target: about {TARGET_JUDGMENTS} judgments in total."
          + (f" Style-normalised pairs: {normalised} of {len(sheet)} (others kept as plain text)." if ask else ""))
    return 0


def wilson(wins: float, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = wins / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def score() -> int:
    key_path = DATA / "blind_key.csv"
    if not key_path.exists():
        print("Run `python tools/blind_pairs.py make` first.")
        return 1
    with key_path.open(encoding="utf-8", newline="") as handle:
        key = {((r.get("rater") or "r1"), r["id"]): r for r in csv.DictReader(handle)}
    sheets = sorted(DATA.glob("blind_sheet_r*.csv")) or [DATA / "blind_sheet.csv"]
    wins = ties = losses = 0
    by_source: dict[str, list[float]] = {}
    by_rater: dict[str, list[float]] = {}
    labels: list[dict] = []
    for path in sheets:
        if not path.exists():
            continue
        rater = path.stem.split("_")[-1] if path.stem.startswith("blind_sheet_r") else "r1"
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                choice = (row.get("choice") or "").strip().upper()
                entry = key.get((rater, row.get("id")))
                if choice not in {"A", "B", "TIE"} or entry is None:
                    continue
                value = 0.5 if choice == "TIE" else (1.0 if choice == entry["app"] else 0.0)
                wins += value == 1.0
                ties += value == 0.5
                losses += value == 0.0
                by_source.setdefault(entry.get("benchmark_source") or "?", []).append(value)
                by_rater.setdefault(rater, []).append(value)
                if value != 0.5 and entry.get("pipeline_text"):
                    labels.append({"insight": entry["pipeline_text"],
                                   "my_rating": "good" if value == 1.0 else "generic restatement",
                                   "source": "blind pair vs " + (entry.get("benchmark_source") or "?") + f" ({rater})"})
    n = wins + ties + losses
    if not n:
        print("No judged pairs yet (fill the 'choice' column with A, B or tie).")
        return 1
    rate = (wins + 0.5 * ties) / n
    low, high = wilson(wins + 0.5 * ties, n)
    print(f"App vs analysts: {wins} wins, {ties} ties, {losses} losses over {n} judgments - win rate {rate:.0%} "
          f"(95% interval {low:.0%}-{high:.0%}).")
    if n < TARGET_JUDGMENTS:
        print(f"Parity: not testable yet - {n} of about {TARGET_JUDGMENTS} judgments.")
    print("At par (lower bound >= 40%): " + ("yes" if low >= PARITY_LOWER_BOUND and n >= TARGET_JUDGMENTS
                                             else "not shown") + ("; better than the analysts (lower bound > 50%): yes"
                                                                  if low > 0.5 and n >= TARGET_JUDGMENTS else ""))
    for rater, values in sorted(by_rater.items()):
        print(f"  rater {rater}: {sum(values) / len(values):.0%} over {len(values)}")
    for source, values in sorted(by_source.items()):
        print(f"  vs {source}: {sum(values) / len(values):.0%} over {len(values)}")
    if labels:
        with (DATA / "pairwise_labels.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["insight", "my_rating", "source"])
            writer.writeheader()
            writer.writerows(labels)
        print(f"{len(labels)} decided judgments written to data/pairwise_labels.csv "
              "(python tools/calibrate_par.py --labels data/pairwise_labels.csv).")
    return 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    raters = 1
    if "--raters" in sys.argv:
        try:
            raters = max(1, int(sys.argv[sys.argv.index("--raters") + 1]))
        except (IndexError, ValueError):
            raters = 1
    raise SystemExit(make(raters=raters, normalize="--no-normalize" not in sys.argv) if command == "make"
                     else score() if command == "score"
                     else (print(__doc__) or 1))
