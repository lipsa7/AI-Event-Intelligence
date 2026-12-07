"""Coded precedent table: past cases with filed date, resolved date and outcome (v13.42, 7 Dec 2026).

Research report of 7 Dec ("Data Sources ..."), Topic 1: replace the hand-curated case library with a coded table -
structure, filed date, resolved date, outcome, source - filled from NAAG, CourtListener dockets, HSR/EC/CMA records
and the Federal Register, and print every base rate as "n of N, median duration, range, source"; under 5 cases is
not a base rate. Stanford's securities class action clearinghouse has paused updates and is not used.

Rows come from two places, merged:
* the approved case library (data/case_library.jsonl): legal theory and mechanism tags, outcome, outcome date,
  time to outcome - already coded for 19 cases;
* config/precedent_cases.csv: further rows in the table's own columns (case_id, story_type, structure, actor,
  forum, filed_date, resolved_date, outcome, outcome_class, source_url, docket_url, notes), added by hand or with
  tools/precedent_table.py (which fills filed and terminated dates from CourtListener dockets).
A story is matched to rows by its type and the words of each row's structure (tags, theory). The output is one
record per matching structure: how many of N ended each way, and the median days to outcome with range.
"""
from __future__ import annotations

import csv
import re
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "config" / "precedent_cases.csv"
COLUMNS = ("case_id", "story_type", "structure", "actor", "forum", "filed_date", "resolved_date", "outcome",
           "outcome_class", "source_url", "docket_url", "notes")
OUTCOME_CLASSES = ("dismissed", "defendant prevailed", "settled", "plaintiff prevailed", "mixed", "pending", "withdrawn",
                   "cleared", "cleared with remedies", "blocked", "abandoned", "vacated", "upheld")
_WORD = re.compile(r"[a-z][a-z\-]{3,}")
_STOP = {"with", "from", "that", "this", "against", "under", "over", "their", "state", "states", "case", "claims"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def outcome_class(text: str) -> str:
    low = _clean(text).casefold()
    if not low:
        return "pending"
    # v13.42: a coded label before the colon ("plaintiff prevailed: ...", "mixed: ...") is the class; keywords in
    # the detail ("Meta appeal dismissed") must not override it
    label = low.split(":", 1)[0].strip() if ":" in low else ""
    if label in OUTCOME_CLASSES:
        return label
    for key, words in (("settled", ("settle", "consent decree", "consent judgment", "assurance of")),
                       ("dismissed", ("dismiss",)),
                       ("defendant prevailed", ("defendant prevailed", "reversed", "for the defendant", "claims barred")),
                       ("plaintiff prevailed", ("plaintiff prevailed", "judgment for the state", "verdict for", "affirmed for")),
                       ("blocked", ("blocked", "prohibited", "enjoined the merger")),
                       ("cleared with remedies", ("remed", "divest")), ("cleared", ("cleared", "approved")),
                       ("vacated", ("vacat",)), ("upheld", ("upheld",)), ("withdrawn", ("withdr", "abandon"))):
        if any(w in low for w in words):
            return key
    return "other"


def _days(filed: str, resolved: str) -> int | None:
    try:
        return (datetime.fromisoformat(resolved[:10]) - datetime.fromisoformat(filed[:10])).days
    except ValueError:
        return None


SKIPPED: dict[str, int] = {}


def rows(include_library: bool = True) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    SKIPPED.clear()
    if include_library:
        # v13.42.7 (bug check of 7 Dec): one malformed case used to abort the loop and silently drop EVERY library
        # case from the precedent table; now only that case is skipped, and the count is kept for the receipt
        try:
            from services import case_library
            library = case_library.load()
        except Exception:
            library = []
            SKIPPED["library_unreadable"] = SKIPPED.get("library_unreadable", 0) + 1
        for case in library:
            try:
                tags = " ".join(case.get("mechanism_tags") or [])
                days = case.get("time_to_outcome_days")
                out.append({"case_id": _clean(case.get("case_id")), "story_type": _clean(case.get("story_type")) or "lawsuit",
                            "structure": " ".join([tags, _clean(case.get("legal_theory")), _clean(case.get("defendant_sector"))]),
                            "actor": _clean(case.get("plaintiff_type")), "forum": _clean(case.get("jurisdiction")),
                            "filed_date": _clean(case.get("time_measured_from"))[-10:], "resolved_date": _clean(case.get("outcome_date")),
                            "outcome": _clean(case.get("outcome")), "outcome_class": outcome_class(case.get("outcome")),
                            "source_url": _clean(case.get("outcome_source") or case.get("source_url")),
                            "days": int(days) if str(days or "").isdigit() else None, "name": _clean(case.get("name"))})
            except Exception:
                SKIPPED["malformed_case"] = SKIPPED.get("malformed_case", 0) + 1
    if CSV_PATH.exists():
        with CSV_PATH.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                row = {k: _clean(row.get(k)) for k in COLUMNS}
                if not row["case_id"]:
                    continue
                row["outcome_class"] = row["outcome_class"] or outcome_class(row["outcome"])
                row["days"] = _days(row["filed_date"], row["resolved_date"]) if row["resolved_date"] else None
                row["name"] = row["notes"][:80] or row["case_id"]
                out.append(row)
    return out


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(_clean(text).casefold().replace("-", " ")) if w not in _STOP} | {
        t for t in _clean(text).casefold().split() if "-" in t}


def matching(story_type: str, text: str, table: Sequence[Mapping[str, Any]], min_overlap: int = 2) -> list[Mapping[str, Any]]:
    story = _words(text)
    return [r for r in table if (r.get("story_type") or "lawsuit") == story_type
            and len(_words(r.get("structure", "")) & story) >= min_overlap]


def summary_text(matched: Sequence[Mapping[str, Any]], as_of: str = "") -> str:
    # blind runs (v13.42.3 fix): an outcome counts only if its date is known and on or before as-of; a case filed
    # after as-of did not exist yet. Before, an outcome with no date was counted in every back-test.
    resolved = [r for r in matched if r.get("outcome_class") not in {"pending", "", "other"}
                and (not as_of or (r.get("resolved_date") and r["resolved_date"][:10] <= as_of[:10]
                                   and not (r.get("filed_date") and r["filed_date"][:10] > as_of[:10])))]
    from services.story_base_rates import MIN_N, summary
    n_total = len(resolved)
    counts = Counter(r["outcome_class"] for r in resolved)
    ways = "; ".join(f"{c} of {n_total} {k}" for k, c in counts.most_common())
    days = [r["days"] for r in resolved if isinstance(r.get("days"), int) and r["days"] >= 0]
    head = (f"Coded precedents of the same structure: {ways or 'none resolved'}"
            + ("" if n_total >= MIN_N else f" - too few cases for a base rate (N = {n_total}; at least {MIN_N} needed)"))
    names = ", ".join(r.get("name", r["case_id"])[:60] for r in resolved[:4])
    return f"{head}. Time to outcome: {summary(days)}. Cases: {names}."


def records(story_type: str, text: str, view: Mapping[str, Any] | None = None, as_of: str = "") -> list[dict[str, Any]]:
    matched = matching(story_type, text, rows())
    if not matched:
        return []
    from services.story_base_rates import record
    if as_of:
        matched = [r for r in matched if not (r.get("filed_date") and r["filed_date"][:10] > as_of[:10])]
        if not matched:
            return []
    sources = [r.get("source_url") for r in matched if r.get("source_url")]
    return [record("CASES", summary_text(matched, as_of), {"url": sources[0] if sources else "",
                                                          "title": "coded precedent table"},
                   {"precedent_cases": [r["case_id"] for r in matched]})]
