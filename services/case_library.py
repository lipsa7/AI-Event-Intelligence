"""A curated library of past cases, tagged by mechanism and outcome (v13.31).

Both research reports of 22 Nov: the past-case search failed on retrieval (free news providers failing,
NewsAPI out of coverage, pages unfetchable - 3 cases in 18 searches), so "stop relying on live search":
build 40-300 structured cases once, tagged by mechanism, legal theory and outcome, and retrieve them by
structure, not by keywords. Fields follow the reports' schema: case_id, name, jurisdiction, year,
plaintiff_type, defendant_sector, legal_theory, mechanism_tags, key_holding, outcome, outcome_date,
time_to_outcome_days, disanalogy_notes, source_url, approved.

Only entries the owner has approved ("approved": true) are used - drafts made by tools/build_case_library.py
are proposals. Green & Armstrong (2007): structured analogies beat unaided experts (46% vs 32%), and 60%
with two or more analogies; the forecast is taken mechanically from the most similar case's outcome.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

VERSION = "case-library-v1"
PATH_ENV = "EVENT_INTELLIGENCE_CASE_LIBRARY"
DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "case_library.jsonl"
_WORD = re.compile(r"[a-z0-9]+")


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


# v13.44 (insight report of 14 Dec, mechanism 5): remedy precedents - when has a regulator or court imposed an outside
# assessor or gated a release on one - shipped with the code (data/ is not in git) and read with the library.
REMEDY_SEED = Path(__file__).resolve().parent.parent / "config" / "remedy_precedents.jsonl"


def load(path: Path | None = None, approved_only: bool = True) -> list[dict[str, Any]]:
    target = Path(os.getenv(PATH_ENV) or path or DEFAULT_PATH)
    lines = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
    if not os.getenv(PATH_ENV) and path is None and REMEDY_SEED.exists():
        lines += REMEDY_SEED.read_text(encoding="utf-8").splitlines()
    out = []
    seen: set[str] = set()
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("case_id") and (row.get("approved") or not approved_only) \
                and row["case_id"] not in seen:
            seen.add(row["case_id"])
            out.append(row)
    return out


def _bag(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.casefold()) if len(w) > 3}


def describe(case: Mapping[str, Any]) -> str:
    return " ".join(_clean(case.get(k)) for k in ("legal_theory", "remedy_type", "plaintiff_type", "defendant_sector",
                                                  "key_holding")) \
        + " " + " ".join(case.get("mechanism_tags") or [])


def retrieve(story_text: str, cases: Sequence[Mapping[str, Any]] | None = None, k: int = 3,
             embed: Any = None, story_type: str = "") -> list[dict[str, Any]]:
    """The k cases whose mechanism description is closest to the story (embeddings when available, else words).
    v13.39 (research report of 7 Dec: "case library - version per type"): a case may carry "story_type"
    (lawsuit, regulation, merger, export, launch, earnings); one without it counts as a lawsuit. With a story_type
    given, only cases of that type are compared."""
    cases = list(cases if cases is not None else load())
    if story_type and story_type != "other":
        typed = [c for c in cases if (_clean(c.get("story_type")) or "lawsuit") == story_type]
        cases = typed or cases   # v13.39.2: no case of this type yet - compare with all rather than none
    # v13.31.3: a case with neither a legal theory nor mechanism tags has an empty description, and an empty
    # description still gets a similarity score - so on 23 Nov untagged drafts ranked among the "past cases".
    cases = [c for c in cases if _clean(c.get("legal_theory")) or (c.get("mechanism_tags") or [])]
    if not cases or not _clean(story_text):
        return []
    if embed is not None:
        try:
            scores = embed(story_text, [describe(c) for c in cases])
        except Exception:
            scores = None
    else:
        scores = None
    if scores is None:
        story = _bag(story_text)
        scores = [len(story & _bag(describe(c))) / max(1, len(_bag(describe(c)))) for c in cases]
    ranked = sorted(zip(scores, cases), key=lambda pair: -float(pair[0]))
    # v13.31.3: embedding scores are never zero, so the top 3 came back however unrelated (Gonzalez v. Google
    # for a state AG suit). A floor keeps only cases that are actually close; uncalibrated, set by
    # EVENT_INTELLIGENCE_CASE_MIN_SIMILARITY until approved cases with outcomes allow measuring it.
    try:
        floor = float(os.getenv("EVENT_INTELLIGENCE_CASE_MIN_SIMILARITY", "") or (0.55 if embed is not None else 0.0))
    except ValueError:
        floor = 0.55 if embed is not None else 0.0
    out = [dict(case, similarity=round(float(score), 3)) for score, case in ranked[:k]
           if float(score) > 0 and float(score) >= floor]
    # v13.51.1 (bug found on the owner's 21-case library, 25 Dec): for the Texas evaluator story the one precedent
    # for the SAME remedy - the FTC's 2023 proposal to gate Meta's launches on an assessor - ranked 6th by words and
    # never reached the writer; three general compliance-monitor cases filled the top 3. A case tagged with the
    # remedy the story itself asks for (remedy-<key>, services/remedy_tracker.REMEDY_WORDS) is always kept, in place
    # of the weakest other case, whatever its similarity.
    try:
        from services import remedy_tracker
        key = remedy_tracker.remedy_key_of(story_text)
    except Exception:
        key = ""
    tag = "remedy-" + key.replace("_", "-") if key else ""
    if tag:
        same = [dict(case, similarity=round(float(score), 3), same_remedy=True) for score, case in ranked
                if tag in (case.get("mechanism_tags") or [])][:2]
        kept_ids = {c["case_id"] for c in out}
        for case in same:
            if case["case_id"] in kept_ids:
                continue
            others = [c for c in out if not c.get("same_remedy")]
            if len(out) >= k and others:
                out.remove(others[-1])
            out.append(case)
    return out


def base_rate(cases: Sequence[Mapping[str, Any]], outcome_word: str) -> dict[str, Any]:
    """Share of retrieved cases whose outcome contains outcome_word, and their median time to outcome."""
    rows = [c for c in cases if _clean(c.get("outcome"))]
    if not rows:
        return {"cases": 0}
    hits = [c for c in rows if outcome_word.casefold() in _clean(c.get("outcome")).casefold()]
    days = sorted(int(c["time_to_outcome_days"]) for c in rows if str(c.get("time_to_outcome_days") or "").isdigit())
    return {"cases": len(rows), "share": round(len(hits) / len(rows), 2),
            "median_days": days[len(days) // 2] if days else None}


# ---------------------------------------------------------------- v13.32: mechanical outside view
# Research report of 23 Nov (item 1, "a mechanical base rate from your own library"): Kahneman & Tversky's
# reference-class forecasting - identify the class, build its outcome distribution, place the case in it and
# regress the judgment toward the class average - and Green & Armstrong (2007): a mechanical rule over rated
# analogies (similarity-weighted, 46%) beat the modal-outcome rule (40%) and unaided experts (32%). Computed
# by code from recorded outcomes and durations; no model involved.
def _days(case: Mapping[str, Any]) -> int | None:
    raw = str(case.get("time_to_outcome_days") or "").strip()
    return int(raw) if raw.isdigit() else None


def outcome_class(case: Mapping[str, Any]) -> str:
    """plaintiff / defendant / mixed / other, from the outcome's leading words."""
    text = _clean(case.get("outcome")).casefold()
    for name in ("plaintiff", "defendant", "mixed"):
        if text.startswith(name):
            return name
    return "other" if text else ""


def time_base_rate(cases: Sequence[Mapping[str, Any]], horizon_days: int = 365) -> dict[str, Any]:
    """Share of cases whose recorded outcome came within horizon_days of the dated earlier step."""
    days = sorted(d for d in (_days(c) for c in cases) if d is not None)
    if not days:
        return {"cases": 0, "horizon_days": horizon_days}
    within = sum(1 for d in days if d <= horizon_days)
    middle = len(days) // 2
    median = days[middle] if len(days) % 2 else (days[middle - 1] + days[middle]) // 2
    return {"cases": len(days), "horizon_days": horizon_days, "within": within,
            "share": round(within / len(days), 2), "median_days": median}


def outcome_mix(cases: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Similarity-weighted share of each outcome class among retrieved cases (Green & Armstrong's weighted
    rule); unweighted when no similarity is recorded."""
    rows = [(float(c.get("similarity") or 1.0), outcome_class(c)) for c in cases if outcome_class(c)]
    total = sum(w for w, _ in rows)
    if not rows or total <= 0:
        return {"cases": 0}
    mix: dict[str, float] = {}
    for weight, name in rows:
        mix[name] = mix.get(name, 0.0) + weight
    return {"cases": len(rows), "shares": {k: round(v / total, 2) for k, v in sorted(mix.items(), key=lambda kv: -kv[1])}}


def outside_view(retrieved: Sequence[Mapping[str, Any]], library: Sequence[Mapping[str, Any]] | None = None,
                 horizon_days: int = 365) -> dict[str, Any]:
    """The library's outside view for one story: time to a recorded outcome over the whole library and over
    the retrieved cases, and the retrieved cases' similarity-weighted outcome mix. "text" is one prompt line."""
    library = list(library if library is not None else load())
    whole = time_base_rate(library, horizon_days)
    near = time_base_rate(retrieved, horizon_days)
    mix = outcome_mix(retrieved)
    parts = []
    if whole.get("cases"):
        parts.append(f"in the case library {whole['within']} of {whole['cases']} cases reached a recorded outcome "
                     f"within {horizon_days} days of the dated earlier step (median {whole['median_days']} days)")
    if near.get("cases"):
        parts.append(f"among the {near['cases']} most similar, {near['within']} did (median {near['median_days']} days)")
    if mix.get("cases"):
        parts.append("similarity-weighted outcomes of the most similar: "
                     + ", ".join(f"{k} {round(v * 100)}%" for k, v in mix["shares"].items()))
    return {"library": whole, "retrieved": near, "outcome_mix": mix, "text": "; ".join(parts)}
