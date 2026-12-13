"""Typed contracts at the stage boundaries (v13.37, 6 Dec 2026).

Research report of 6 Dec, sections 1a-1b:
* MAST (Cemri et al., NeurIPS 2025, 1,642 annotated traces): specification problems (41.77%) and inter-agent
  misalignment (36.94%) caused most multi-stage LLM failures, many silent ("kept all detectors green").
* The Structured Output Benchmark (arXiv 2604.25359): every one of 21 models produced valid JSON at least 84% of
  the time, none got more than 80.4% of VALUES right - a valid shape is not a correct answer.
So each boundary is checked for meaning, not just shape, with pydantic models plus semantic validators:
* CandidateContract - the insight cites only records that exist in its story; its forecast deadline is a date
  within the horizon; its probability, if given, is between 0 and 1.
* CardContract - a forecast card has a question, a deadline, a resolution source, and a probability within the
  card's 3-97% range (or none, with a reason).
* StoryContract - a story's inputs: a legal story whose filings were found but none read, or a story with no
  consensus claims, is DEGRADED; its candidates cannot be released ("story_inputs_degraded"), and a run with more
  than DEGRADED_RUN_SHARE of its stories degraded is flagged as not comparable (the 20% is the report's
  engineering heuristic, not a measured figure).
Problems are returned as codes; nothing raises. Off with EVENT_INTELLIGENCE_CONTRACTS=0.
"""
from __future__ import annotations

import os
import re
from datetime import date, datetime
from typing import Any, Mapping, Optional, Sequence

from pydantic import BaseModel, ValidationError

try:   # pydantic 2
    from pydantic import field_validator as _validator
except ImportError:   # pydantic 1
    from pydantic import validator as _v1

    def _validator(*fields):
        return lambda fn: _v1(*fields, allow_reuse=True)(fn.__func__ if isinstance(fn, classmethod) else fn)

DEGRADED_RUN_SHARE = 0.20
PUBLIC_RECORD = re.compile(r"(https?://|docket|court|filing|order|ruling|register|sec\b|edgar|agency|commission|"
                           r"attorney general|press release|statement|announc|official|legislat|bill|statute|"
                           r"polymarket|kalshi|metaculus|website|report|"
                          # v13.39: each story type's resolution record (research report of 7 Dec)
                          r"federal register|official journal|eur-lex|ecfr|10-k|10-q|8-k|s-1|xbrl|earnings|price page|"
                          r"pricing page|model card|system card|licen[cs]e|entity list|screening list|early termination|"
                          r"consent decree|tunney|customs|mofcom|bis\b|arxiv|hugging ?face|leaderboard|docket|regulations\.gov)", re.I)


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_CONTRACTS", "1").strip().casefold() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _date(value: Any) -> Optional[date]:
    match = re.search(r"\d{4}-\d{2}-\d{2}", _clean(value))
    if not match:
        return None
    try:
        return datetime.strptime(match.group(0), "%Y-%m-%d").date()
    except ValueError:
        return None


class CardContract(BaseModel):
    question: str
    deadline: str
    resolves_by: str
    probability: Optional[float] = None

    @_validator("question", "resolves_by")
    @classmethod
    def _not_empty(cls, v: str) -> str:
        if not _clean(v):
            raise ValueError("empty")
        return v

    @_validator("resolves_by")
    @classmethod
    def _public_record(cls, v: str) -> str:
        # v13.37.2 (report 1a: "each resolution source must be a URL already fetched" - cards carry text, so the
        # rule here is that it names a public record or gives a link)
        if not PUBLIC_RECORD.search(_clean(v)):
            raise ValueError("no public record named")
        return v

    @_validator("deadline")
    @classmethod
    def _is_date(cls, v: str) -> str:
        if _date(v) is None:
            raise ValueError("not a YYYY-MM-DD date")
        return v

    @_validator("probability")
    @classmethod
    def _range(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not 0.03 <= float(v) <= 0.97:
            raise ValueError("outside 3-97%")
        return v


def card_problems(card: Mapping[str, Any]) -> list[str]:
    if not on():
        return []
    try:
        CardContract(question=_clean(card.get("question")), deadline=_clean(card.get("deadline")),
                     resolves_by=_clean(card.get("resolves_by")), probability=card.get("probability"))
    except ValidationError as error:
        return ["card_" + str(e["loc"][0]) for e in error.errors()]
    return []


def candidate_problems(candidate: Mapping[str, Any], records: Sequence[Any], today: Optional[date] = None,
                       max_days: int = 180) -> list[str]:
    """Meaning checks the schema cannot make (report: 'semantic validators')."""
    if not on():
        return []
    known = {_clean(r.get("evidence_id")) for r in records or [] if isinstance(r, Mapping)}
    out: list[str] = []
    meta = candidate.get("metadata") if isinstance(candidate.get("metadata"), Mapping) else {}
    cited = [_clean(i) for i in candidate.get("supporting_evidence_ids") or [] if _clean(i)]
    vp = candidate.get("variant_perception") or meta.get("variant_perception") or {}
    for step in vp.get("mechanism_chain") or [] if isinstance(vp, Mapping) else []:
        if isinstance(step, Mapping):
            cited += [_clean(i) for i in step.get("evidence_ids") or [] if _clean(i)]
    if known and any(c not in known and c.startswith("EVID-") for c in cited):
        out.append("cites_unknown_record")
    contract = candidate.get("forecast_contract") or meta.get("forecast_contract") or {}
    due = _date(contract.get("deadline")) if isinstance(contract, Mapping) else None
    if today is None:   # v13.42.9: the as-of date in a blind run
        from services import blind_mode
        today = blind_mode.now().date()
    if due is not None and (due - today).days > max_days + 1:
        out.append("deadline_beyond_horizon")
    p = vp.get("forecast_probability") if isinstance(vp, Mapping) else None
    if p is not None:
        try:
            if not 0.0 <= float(p) <= 1.0:
                out.append("probability_out_of_range")
        except (TypeError, ValueError):
            out.append("probability_out_of_range")
    return out


def story_problems(view: Mapping[str, Any], legal: bool) -> list[str]:
    """The degraded-story rule: a legal story with filings found but none read, or no consensus claims."""
    if not on():
        return []
    reasons = []
    receipt = view.get("filings_receipt") if isinstance(view.get("filings_receipt"), Mapping) else {}
    if legal and receipt and int(receipt.get("candidates") or 0) and not view.get("filings"):
        reasons.append("filings found but none read")
    if "claims" in view and not view.get("claims"):
        reasons.append("no consensus claims")
    # v13.39: a regulation, merger, export, launch or earnings story whose primary documents were found but none read
    primary = view.get("primary_receipt") if isinstance(view.get("primary_receipt"), Mapping) else {}
    if primary and int(primary.get("documents_found") or 0) and not view.get("primary"):
        reasons.append("primary documents found but none read")
    return reasons


# v13.39.2: a source that could not be read is reported but does not withhold the whole run - only a broken stage
# (no consensus claims) does. Otherwise one unreachable site in a few stories hid every insight of the run.
FILE_REASONS = {"filings found but none read", "primary documents found but none read"}
# v13.42.6 (owner, 7 Dec: "only a broken stage still holds an idea back - what"): an empty consensus is a failed
# model call (the story always has its own coverage), and the rest of the pipeline already works without it - the
# writer gets the no-consensus rules, the quote check is skipped, and "already said" is still measured against the
# story's news and the published analysis (semantic_novelty.reference_texts). So it labels the idea instead of
# holding it, after one retry of the consensus call (research_orchestrator_service).
SOFT_REASONS = FILE_REASONS | {"no consensus claims"}


def withhold_degraded_run() -> bool:
    """v13.42.6: a run with many failed stages is flagged in the report; its insights - each of which passed every
    check - are withheld only when EVENT_INTELLIGENCE_DEGRADED_BLOCKS=1."""
    return os.getenv("EVENT_INTELLIGENCE_DEGRADED_BLOCKS", "0").strip().casefold() in {"1", "true", "yes"}


def run_degraded(stories: Sequence[Sequence[str]]) -> bool:
    stories = [[r for r in s if r not in FILE_REASONS] for s in stories]
    return bool(stories) and sum(1 for s in stories if s) / len(stories) > DEGRADED_RUN_SHARE
