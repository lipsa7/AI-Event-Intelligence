"""Quality scorecard: is insight quality improving from run to run? (v13.31)

The owner: "add metrics so as to see how insight quality is improving". Both research reports of 22 Nov:
measure every change on a fixed basis before trusting it (Husain; Yan; Shankar et al., "Who Validates the
Validators?"), and score the code-checkable items of an "at par" rubric derived from the publications that
sell original analysis (items marked + in the analyst report), leaving "at par" itself to blind human
comparison (tools/blind_pairs.py) because LLM judges do not judge novelty reliably (Si et al.: best judge
53.3% against 56.1% between expert reviewers).

Per candidate (each item 1 = met, 0 = not met, None = not checked):
  grounded_quotes   every mechanism step quotes words found in its cited record          (link_check)
  linked            consecutive steps share an entity, instrument or citation            (anti-stitching)
  mechanism         at least two cited mechanism steps                                     (Levine, Lawfare)
  quantified        a figure computed by code or taken from a cited record                (Lex)
  alternatives      a rival hypothesis and a load-bearing assumption                       (ICD 203)
  forecast          a dated forecast that is uncertain and diagnostic, not routine         (ICD 203, P2)
  concise           thesis <= 25 words and the insight <= 300 words                        (Huang et al. 2014)
  not_restated      not close in meaning to the consensus, published analysis or earlier insights
  uncontradicted    no claim contradicted by the story's records
  precedent         (only when >= 2 library cases were found) a two-sided analogy table and an "Unlike X"
                    contrast (v13.32; Green & Armstrong 2007)
v13.32 also maps the legal chain to `mechanism`, the forecast probability to `forecast` (ICD 203: calibrated
uncertainty) and the relation to an earlier thesis to `not_restated` (ICD 203: change vs prior judgment).
Per run: candidates, mean rubric score, share meeting every item, original insights released, drafts,
the most common failing items, computed facts and consensus sources per story, past cases found.
History is read from saved reports (nothing is written during a run).
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

VERSION = "quality-scorecard-v1"
ITEMS = ("grounded_quotes", "linked", "mechanism", "quantified", "alternatives", "forecast", "concise",
         "not_restated", "uncontradicted", "precedent")
OPTIONAL_ITEMS = {"precedent"}   # scored only where they apply; absent otherwise (not None)
THESIS_WORDS = 25
INSIGHT_WORDS = 300
# problem codes -> the rubric item they fail
CODE_ITEM = (
    ("link_unquoted", "grounded_quotes"), ("link_quote_not_in_source", "grounded_quotes"),
    ("link_not_connected", "linked"), ("overlooked_fact_off_story", "linked"), ("number_off_story", "linked"),
    ("mechanism_chain_too_short", "mechanism"), ("overlooked_fact_not_in_chain", "mechanism"),
    ("actor_not_in_chain", "mechanism"), ("no_number", "quantified"), ("number_not_in_chain", "quantified"),
    ("number_decorative", "quantified"), ("no_rival_hypothesis", "alternatives"),
    ("no_load_bearing_assumption", "alternatives"), ("forecast_not_uncertain", "forecast"),
    ("forecast_not_diagnostic", "forecast"), ("routine_call", "forecast"), ("no_dated_call", "forecast"),
    ("call_horizon", "forecast"), ("forecast_scheduled_event", "forecast"), ("thesis_", "concise"),
    ("case_not_in_library", "grounded_quotes"), ("no_disanalogy", "alternatives"), ("near_copy_of_existing", "not_restated"), ("model_predictable", "not_restated"),
    ("no_primary_authority", "grounded_quotes"), ("analysis_as_fact", "grounded_quotes"),
    ("date_not_in_primary", "grounded_quotes"), ("section_not_in_primary", "grounded_quotes"),
    ("eccn_not_in_rule", "grounded_quotes"), ("number_not_in_", "quantified"), ("percent_not_in_filing", "quantified"),
    ("entity_not_on_list", "grounded_quotes"), ("price_not_in_snapshot", "quantified"),
    ("benchmark_not_in_primary", "quantified"), ("snapshot_missing", "grounded_quotes"),
    ("note_heading_missing", "grounded_quotes"), ("arithmetic_wrong", "quantified"),
    ("cites_unknown_record", "grounded_quotes"), ("deadline_beyond_horizon", "forecast"),
    ("too_close_to_existing", "not_restated"), ("restates_consensus", "not_restated"),
    ("consensus_not_quoted", "not_restated"), ("contradicted_by_source", "uncontradicted"),
    ("analogy_table_incomplete", "precedent"), ("no_contrast", "precedent"),
    ("legal_chain_incomplete", "mechanism"), ("legal_quote_not_in_source", "grounded_quotes"),
    ("no_forecast_probability", "forecast"), ("no_prior_relation", "not_restated"),
)


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def item_of(code: str) -> str | None:
    code = _clean(code)
    for prefix, item in CODE_ITEM:
        if code.startswith(prefix):
            return item
    return None


def score_problems(problems: Iterable[str], checked: Mapping[str, bool] | None = None,
                   text: str = "") -> dict[str, Any]:
    """Rubric for one candidate from its problem codes. `checked` marks items that were actually tested;
    an item not tested is None, not a pass."""
    failed = {item_of(p) for p in problems or []} - {None}
    if "no_variant_perception" in set(problems or []):
        failed |= {"grounded_quotes", "linked", "mechanism", "alternatives"}
    checked = dict(checked or {})
    row: dict[str, Any] = {}
    for item in ITEMS:
        if item in OPTIONAL_ITEMS and item not in failed and not checked.get(item):
            continue
        if item in failed:
            row[item] = 0
        elif checked.get(item, item not in {"forecast", "not_restated", "uncontradicted"}):
            row[item] = 1
        else:
            row[item] = None
    words = len(_clean(text).split())
    if text and words > INSIGHT_WORDS:
        row["concise"] = 0
    scored = [v for v in row.values() if v is not None]
    row["score"] = round(sum(scored) / len(scored), 3) if scored else None
    row["all_met"] = bool(scored) and all(scored) and None not in row.values()
    return row


def score_candidate(meta: Mapping[str, Any], problems: Sequence[str], text: str) -> dict[str, Any]:
    novelty = _m(meta.get("semantic_novelty"))
    diag = _m(meta.get("variant_diagnosticity"))
    contradiction = _m(meta.get("contradiction_check"))
    checked = {"forecast": bool(diag.get("checked")), "not_restated": bool(novelty.get("checked")),
               "uncontradicted": bool(contradiction.get("checked")),
               "precedent": bool(_m(meta.get("analyst_applicable")).get("precedent"))}
    return score_problems(problems, checked, text)


def run_scorecard(gate_log: Mapping[str, Any], report: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Aggregate over every candidate the run's story slots produced (kept and drafts)."""
    combos = [_m(c) for c in _m(_m(gate_log).get("exploration")).get("combinations") or []]
    rows = []
    for combo in combos:
        for item in combo.get("kept") or []:
            if _m(item).get("rubric"):
                rows.append(_m(item)["rubric"])
        for item in combo.get("variant_dropped") or []:
            if _m(item).get("rubric"):
                rows.append(_m(item)["rubric"])
    report = _m(report)
    degraded_rows = [(" | ".join(c.get("developments") or [])[:80], degraded(c)) for c in combos]
    degraded_rows = [(s, r) for s, r in degraded_rows if r]
    released = [i for i in report.get("hidden_insights") or [] if isinstance(i, Mapping)]
    from services import proof_line
    originals = proof_line.split(released)[0] if released else []
    failing = Counter(item for r in rows for item in ITEMS if r.get(item) == 0)
    scores = [r["score"] for r in rows if isinstance(r.get("score"), (int, float))]
    return {
        "version": VERSION,
        "candidates": len(rows),
        "mean_rubric_score": round(sum(scores) / len(scores), 3) if scores else None,
        "share_meeting_every_item": round(sum(1 for r in rows if r.get("all_met")) / len(rows), 3) if rows else None,
        "item_pass_rates": {item: (round(sum(1 for r in rows if r.get(item) == 1) / n, 2) if
                                   (n := sum(1 for r in rows if r.get(item) is not None)) else None) for item in ITEMS},
        # v13.46 (research of 13 Dec, Kasparro item 3): a 95% range for each pass rate (Wilson interval,
        # services/eval_stats.py) - with 8-12 candidates a run the range is wide, so a change between runs that
        # stays inside it can be noise
        "item_pass_ranges": {item: ([round(v, 2) for v in eval_stats_wilson(
                                        sum(1 for r in rows if r.get(item) == 1), n)], n) if
                                    (n := sum(1 for r in rows if r.get(item) is not None)) else None for item in ITEMS},
        "every_item_range": ([round(v, 2) for v in eval_stats_wilson(sum(1 for r in rows if r.get("all_met")), len(rows))]
                             if rows else None),
        "most_failed_items": dict(failing.most_common(4)),
        "original_insights_released": len(originals),
        # every candidate that reached the claim-support check (main pass and story slots), and how many passed
        "claim_check": f"{sum(1 for a in _m(gate_log).get('attempts') or [] if _m(a).get('passed'))}/"
                       f"{len(_m(gate_log).get('attempts') or [])}",
        "stories": len(combos),
        "computed_facts_per_story": round(sum(int(c.get("computed_facts") or 0) for c in combos) / len(combos), 1) if combos else None,
        "consensus_sources_per_story": round(sum(int(c.get("consensus_sources") or 0) for c in combos) / len(combos), 1) if combos else None,
        "past_cases_per_story": round(sum(int(c.get("past_cases") or 0) for c in combos) / len(combos), 1) if combos else None,
        "degraded_stories": [{"story": s, "reasons": r} for s, r in degraded_rows],
        "by_story_type": by_story_type(combos),   # v13.39
    }


def degraded(entry: Mapping[str, Any]) -> list[str]:
    """v13.36 (research report of 6 Dec: MAST, Cemri et al. NeurIPS 2025 - specification and hand-off problems
    caused about 79% of failures in multi-stage LLM systems; failures that "kept all detectors green"): a story
    whose inputs silently came back empty is flagged, so a weak result is not read as a weak idea."""
    entry = _m(entry)
    reasons = []
    if "records" in entry and not int(entry.get("records") or 0):
        reasons.append("no records for the story")
    if "consensus_claims" in entry and not int(entry.get("consensus_claims") or 0):
        reasons.append("no consensus claims (nothing to measure novelty against)")
    filings = _m(entry.get("filings"))
    if filings and not entry.get("filing_items") and (filings.get("documents_tried") or filings.get("candidates")):
        reasons.append("filings found but none read")
    legal = _m(entry.get("legal_context"))
    for kind, check in _m(legal.get("verified")).items():
        check = _m(check)
        if int(check.get("checked") or 0) and not int(check.get("supported") or 0):
            reasons.append(f"no {kind} line survived the page check")
    if "predictions" in entry and not entry.get("predictions"):
        reasons.append("predictability check had no model answers")
    primary = _m(entry.get("primary_sources"))   # v13.39
    if primary and int(primary.get("documents_found") or 0) and not entry.get("primary_items"):
        reasons.append("primary documents found but none read")
    return reasons


def by_story_type(combos: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """v13.39 (research report of 7 Dec: research the types where the app scores low): per story type, how many
    stories, candidates and kept insights, the mean rubric, and primary items read."""
    out: dict[str, dict[str, Any]] = {}
    for combo in combos:
        kind = _clean(combo.get("story_type")) or "unknown"
        row = out.setdefault(kind, {"stories": 0, "candidates": 0, "kept": 0, "scores": [], "primary_items": 0,
                                    "degraded": 0})
        row["stories"] += 1
        row["kept"] += len(combo.get("kept") or [])
        row["primary_items"] += len(combo.get("primary_items") or []) + len(combo.get("filing_items") or [])
        row["degraded"] += 1 if degraded(combo) else 0
        for item in list(combo.get("kept") or []) + list(combo.get("variant_dropped") or []):
            rubric = _m(_m(item).get("rubric"))
            if rubric:
                row["candidates"] += 1
                if isinstance(rubric.get("score"), (int, float)):
                    row["scores"].append(rubric["score"])
    for row in out.values():
        scores = row.pop("scores")
        row["mean_rubric"] = round(sum(scores) / len(scores), 3) if scores else None
    return out


def eval_stats_wilson(successes: int, n: int) -> tuple[float, float]:
    from services import eval_stats
    return eval_stats.wilson(successes, n)


def lines(card: Mapping[str, Any]) -> list[str]:
    if not card or not card.get("candidates"):
        return ["Quality scorecard: no scored candidates in this run."]
    ranges = _m(card.get("item_pass_ranges"))

    def with_range(k: str, v: float) -> str:   # v13.46: the 95% range beside each rate
        r = ranges.get(k)
        return f"{k} {v:.0%}" + (f" ({r[0][0]:.0%}-{r[0][1]:.0%}, n={r[1]})" if r else "")
    rates = ", ".join(with_range(k, v) for k, v in _m(card.get("item_pass_rates")).items() if v is not None)
    return [f"Quality: {card['candidates']} candidates, mean rubric {card['mean_rubric_score']}, "
            f"{card['share_meeting_every_item']:.0%} meet every item"
            + (f" (95% range {card['every_item_range'][0]:.0%}-{card['every_item_range'][1]:.0%})"
               if card.get("every_item_range") else "")
            + f", {card['original_insights_released']} original "
            f"insight(s) released, claim check passed {card.get('claim_check', 'n/a')}",
            f"Quality items passed: {rates}",
            f"Quality inputs per story: {card.get('computed_facts_per_story')} computed facts, "
            f"{card.get('consensus_sources_per_story')} consensus sources, {card.get('past_cases_per_story')} past cases; "
            f"most failed: " + (", ".join(f"{k} {v}" for k, v in _m(card.get("most_failed_items")).items()) or "none")
            ] + corrected_lines(card) + ([
            f"Degraded stories ({len(card['degraded_stories'])} of {card['stories']}): "
            + "; ".join(f"{d['story']} - {', '.join(d['reasons'])}" for d in card["degraded_stories"])]
            if card.get("degraded_stories") else []) + ([
            "By story type: " + "; ".join(f"{k} - {v['stories']} stories, {v['candidates']} candidates, {v['kept']} kept, "
                                          f"mean rubric {v['mean_rubric']}, {v['primary_items']} primary items, "
                                          f"{v['degraded']} degraded" for k, v in _m(card.get("by_story_type")).items())]
            if card.get("by_story_type") else [])


def corrected_lines(card: Mapping[str, Any], accuracy_path: Path | None = None) -> list[str]:
    """v13.35: pass rates corrected for each check's measured error (tools/judge_check.py; Rogan & Gladen), for
    checks with enough human labels on both sides. Nothing is printed before those labels exist."""
    from services import eval_stats
    path = accuracy_path or Path(__file__).resolve().parents[1] / "data" / "judge_accuracy.json"
    try:
        accuracy = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        return []
    parts = []
    for item, observed in _m(card.get("item_pass_rates")).items():
        rates = _m(accuracy.get(item))
        if observed is None or not rates or not eval_stats.usable(rates):
            continue
        fixed = eval_stats.corrected_rate(float(observed), float(rates["tpr"]), float(rates["tnr"]))
        parts.append(f"{item} {observed:.0%} -> {fixed:.0%}" if fixed is not None else f"{item} (check no better than chance)")
    return ["Corrected for each check's measured error (human labels): " + ", ".join(parts)] if parts else []


def history(db_path: Path | None = None, last: int = 20) -> list[dict[str, Any]]:
    """Scorecards of the last saved reports, oldest first (read-only)."""
    path = db_path or Path(__file__).resolve().parent.parent / "data" / "reports.sqlite3"
    if not path.exists():
        return []
    uri = path.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        rows = db.execute("SELECT r.report_id, r.created_at, v.payload_json FROM reports r JOIN report_revisions v "
                          "ON v.report_revision_id = r.current_revision_id ORDER BY r.created_at DESC LIMIT ?",
                          (last,)).fetchall()
    out = []
    for report_id, created, payload in reversed(rows):
        try:
            sections = json.loads(payload).get("sections") or {}
        except (TypeError, ValueError):
            continue
        meta = _m(sections.get("analysis_metadata"))
        card = _m(_m(meta.get("run_metrics")).get("quality_scorecard"))
        if not card:   # reports from before v13.31: score what they recorded
            card = run_scorecard(_m(meta.get("claim_support_gate")), sections)
        out.append({"report_id": report_id, "created_at": created, **card})
    return out


def trend_lines(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    out = []
    previous = None
    for row in rows:
        mean = row.get("mean_rubric_score")
        delta = ("" if previous is None or mean is None or previous.get("mean_rubric_score") is None
                 else f" ({mean - previous['mean_rubric_score']:+.3f})")
        out.append(f"{str(row.get('created_at'))[:16]}  {row.get('report_id')}: {row.get('candidates', 0)} candidates, "
                   f"rubric {mean}{delta}, every item {row.get('share_meeting_every_item')}, "
                   f"claim check passed {row.get('claim_check', 'n/a')}, released {row.get('original_insights_released', 0)}")
        previous = row
    return out
