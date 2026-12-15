"""Same-remedy case tracker: who else asked a court for this remedy, and who rules first (v13.44, 14 Dec 2026).

Why (insight report of 14 Dec, mechanism 2; owner's review of the 14 Dec stage test): the Texas idea came out as the
textbook "a pre-release evaluator is a prior restraint" because the writer never saw that Florida asked a court for
the same remedy on 28 Sep 2026, a month before Texas filed. Which court rules first on a remedy, and how the others
use that ruling, is the specific, checkable call an expert would make - and it gives the forecast a real question.

Rows come from config/remedy_clusters.json (each checked against its source, with the date checked). During a run
the latest step of up to MAX_STATUS_LOOKUPS same-remedy cases is looked up again with Google-grounded search; only
lines Google ties to a source are kept (as in services/legal_context.py), labelled as reported, not as docket facts.
"""
from __future__ import annotations

import hashlib
import re
import json
import os
from datetime import date
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

VERSION = "remedy-tracker-v1"
SEED = Path(__file__).resolve().parent.parent / "config" / "remedy_clusters.json"
MAX_STATUS_LOOKUPS = 2          # grounded calls a story (counted in ResearchOrchestratorService.grounded_per_story)
STALE_DAYS = 7                  # a row checked longer ago than this is looked up again


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_REMEDY_TRACKER", "1").strip().casefold() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def load(path: Path | None = None) -> list[dict[str, Any]]:
    try:
        data = json.loads(Path(path or SEED).read_text(encoding="utf-8"))
        return [c for c in data.get("clusters") or [] if isinstance(c, dict)]
    except Exception:
        return []


REMEDY_WORDS = {
    "pre_release_approval": ("evaluator", "pre-release", "before release", "approve its release", "approval",
                             "guardrails and approval", "third-party", "vetted before release", "safety review"),
    "consumer_protection_injunction": ("deceptive", "consumer protection", "civil penalt", "restitution"),
    "public_nuisance_abatement": ("public nuisance", "abate", "unfair competition"),
}


def match(story_text: str, clusters: Sequence[Mapping[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Rows of every cluster whose defendant the story names; each row marked same_remedy when the story asks for
    the same kind of order (words of the row's remedy_key appear in the story)."""
    text = _clean(story_text).casefold()
    out: list[dict[str, Any]] = []
    for cluster in clusters if clusters is not None else load():
        if not any(w in text for w in cluster.get("defendant_words") or []):
            continue
        for row in cluster.get("rows") or []:
            words = REMEDY_WORDS.get(_clean(row.get("remedy_key")), ())
            out.append(dict(row, defendant=cluster.get("defendant"), cluster_id=cluster.get("cluster_id"),
                            same_remedy=any(w in text for w in words)))
    return out


def remedy_key_of(text: str) -> str:
    text = _clean(text).casefold()
    for key, words in REMEDY_WORDS.items():
        if any(w in text for w in words):
            return key
    return ""


def from_parallel(parallel_rows: Sequence[Mapping[str, Any]], story_text: str, as_of: str = "",
                  defendant: str = "") -> list[dict[str, Any]]:
    """v13.46 (owner: "partly built" - the tracker knew only hand-typed cases): related cases FOUND in this run by
    the parallel-case search (services/legal_context.py, each row tied to its sources by Google's grounding and
    page-checked), in the tracker's own row form. Works for any defendant, with no seed file."""
    text = _clean(story_text).casefold()
    out = []
    for row in parallel_rows or []:
        filer, court = _clean(row.get("who")), _clean(row.get("court"))
        if not filer:
            continue
        remedy = _clean(row.get("remedies")) or _clean(row.get("law"))
        key = remedy_key_of(remedy)
        sources = [s for s in row.get("sources") or [] if isinstance(s, Mapping) and _clean(s.get("url"))]
        out.append({"filer": filer, "court": court, "filed": _clean(row.get("filed"))[:10], "remedy_key": key,
                    "remedy": remedy, "stage": _clean(row.get("status")) or "not reported",
                    "stage_as_of": as_of, "source_url": _clean(sources[0].get("url")) if sources else "",
                    "defendant": defendant or "the same defendant", "cluster_id": "found-this-run",
                    "same_remedy": bool(key) and any(w in text for w in REMEDY_WORDS.get(key, ())),
                    "found_by": "parallel-case search"})
    return out


def merge(seeded: Sequence[Mapping[str, Any]], found: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Seeded rows plus found rows, one per filer and court (a seeded row wins: it was checked by hand)."""
    def key(r: Mapping[str, Any]) -> str:
        words = [w for w in re.findall(r"[a-z]{4,}", _clean(r.get("filer")).casefold()) if w not in
                 {"attorney", "general", "state", "office", "people"}]
        return (words[0] if words else _clean(r.get("filer")).casefold())
    out, seen = [], set()
    for r in list(seeded) + list(found):
        k = key(r)
        if k in seen:
            continue
        seen.add(k)
        out.append(dict(r))
    return out


def _record(text: str, url: str, key: str) -> dict[str, Any]:
    ident = hashlib.sha1((key + text).encode("utf-8")).hexdigest()[:16].upper()
    return {"evidence_id": f"EVID-CASES-{ident}", "source_id": "remedy_tracker", "event_id": "", "text": text,
            "source_excerpt": text, "claim": text, "source_url": url, "source_title": "same-remedy case tracker",
            "gap_type": "related_cases", "analytical_context_only": True, "direct_event_evidence": False,
            "admission_status": "admitted", "claim_status": "reported_claim"}


def records(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for row in rows:
        text = (f"RELATED CASE ({'same remedy' if row.get('same_remedy') else 'same defendant'}): "
                f"{_clean(row.get('filer'))} v. {_clean(row.get('defendant'))}, {_clean(row.get('court'))}, filed "
                f"{_clean(row.get('filed'))}. Remedy sought: {_clean(row.get('remedy'))}. Stage as of "
                f"{_clean(row.get('stage_as_of'))}: {_clean(row.get('stage'))}.")
        out.append(_record(text, _clean(row.get("source_url")), "row"))
    return out


def status_prompt(row: Mapping[str, Any], as_of: str) -> str:
    return (f"As of {as_of or 'today'}, what is the latest reported court step in the case brought by "
            f"{_clean(row.get('filer'))} against {_clean(row.get('defendant'))} in {_clean(row.get('court'))} "
            f"(filed {_clean(row.get('filed'))}), about this requested remedy: {_clean(row.get('remedy'))[:200]}? "
            "Include any motion, hearing date, ruling, removal or remand, with its date. Answer ONLY with lines in "
            "this form, one per step, and nothing else:\nSTEP | date (YYYY-MM-DD) | what happened | court\n"
            "If nothing is reported after the filing, answer: STEP | none | no later step reported |")


def status_lookups(rows: Sequence[Mapping[str, Any]], answer: Callable[[str], Mapping[str, Any]] | None,
                   as_of: str = "") -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Up to MAX_STATUS_LOOKUPS stale same-remedy rows looked up again; only source-tied lines kept."""
    receipt: dict[str, Any] = {"looked_up": 0, "lines": 0, "failed": 0}
    if answer is None:
        receipt["skipped"] = "no grounded search"
        return [], receipt
    from services import legal_context
    today = as_of or date.today().isoformat()
    stale = [r for r in rows if r.get("same_remedy")
             and (not _clean(r.get("stage_as_of")) or _days_between(_clean(r.get("stage_as_of")), today) > STALE_DAYS)]
    out = []
    for row in stale[:MAX_STATUS_LOOKUPS]:
        receipt["looked_up"] += 1
        try:
            lines = legal_context._grounded_lines(answer(status_prompt(row, today)), "STEP")
        except Exception:
            receipt["failed"] += 1
            continue
        for cells, sources in lines:
            if len(cells) < 3 or cells[0].casefold() == "none":
                continue
            text = (f"LATEST REPORTED STEP in {_clean(row.get('filer'))} v. {_clean(row.get('defendant'))}: "
                    f"{cells[0]} - {cells[1]}" + (f" ({cells[2]})" if len(cells) > 2 and cells[2] else "")
                    + " (reported; check the docket)")
            out.append(_record(text, sources[0].get("url", ""), "status"))
            receipt["lines"] += 1
    return out, receipt


def _days_between(a: str, b: str) -> int:
    try:
        return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days
    except ValueError:
        return 10 ** 6


def block(rows: Sequence[Mapping[str, Any]]) -> str:
    same = [r for r in rows if r.get("same_remedy")]
    if len(same) < 2:
        return ""
    lines = [f"- {_clean(r.get('filer'))} ({_clean(r.get('court'))}), filed {_clean(r.get('filed'))}: "
             f"{_clean(r.get('remedy'))[:220]}. Stage as of {_clean(r.get('stage_as_of'))}: {_clean(r.get('stage'))}"
             for r in sorted(same, key=lambda r: _clean(r.get("filed")))]
    return "SAME REMEDY ASKED ELSEWHERE (earliest first):\n" + "\n".join(lines)


FIRST_RULING = (
    "MOVE: first_ruling. SEVERAL COURTS HAVE BEEN ASKED FOR THE SAME REMEDY (listed under SAME REMEDY ASKED "
    "ELSEWHERE). Work out which court is likely to rule on it first, from the stage each case has reached (a motion "
    "already filed and pending beats a petition with no motion), and how a ruling there would be used in the others "
    "(as persuasive authority, as a template for the order, or as a reason for the others to wait or settle). The "
    "thesis names the court that rules first and the consequence for the other cases. Cite the RELATED CASE records "
    "(EVID-CASES-...) in the mechanism chain. The forecast asks whether that court rules on the remedy by a date in "
    "the allowed window.")
