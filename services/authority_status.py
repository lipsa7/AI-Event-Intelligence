"""Is every law and ruling an idea relies on still standing? (v13.44, 14 Dec 2026)

Why (insight report of 14 Dec, mechanism 3): the Fifth Circuit's 24 Jul 2026 panel opinion in CCIA v. Paxton (Section
230 likely preempts the SCOPE Act's monitoring-and-filtering requirement) was vacated when the court granted
rehearing en banc on 28 Oct 2026 (5th Cir. R. 41.3; order: ca5.uscourts.gov, 24-50721). Neither the app nor the
hand-written "8/10" example caught it, and both used the vacated holding as settled law.

Two parts:
1. config/authority_status.json - authorities whose standing changed, each checked against its source. When a story's
   records or an idea mention one, a status record is added to the evidence, and an idea that relies on an
   unsettled authority without saying so gets the repairable problem "authority_status_not_stated".
2. The statutes a story cites are looked up (up to MAX_LOOKUPS grounded calls a story): in force, enjoined,
   preempted, vacated, rehearing granted, amended or repealed - only lines Google ties to a source are kept.
"""
from __future__ import annotations

import re

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

VERSION = "authority-status-v1"
SEED = Path(__file__).resolve().parent.parent / "config" / "authority_status.json"
MAX_LOOKUPS = 4                 # v13.46: 2 -> 4, statutes AND the rulings the story relies on; grounded calls a story (counted in ResearchOrchestratorService.grounded_per_story)
UNSETTLED_WORDS = ("enjoin", "vacat", "preempt", "rehearing", "stayed", "struck down", "repeal", "invalid",
                   "unconstitutional")


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_AUTHORITY_STATUS", "1").strip().casefold() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def load(path: Path | None = None) -> list[dict[str, Any]]:
    try:
        data = json.loads(Path(path or SEED).read_text(encoding="utf-8"))
        return [a for a in data.get("authorities") or [] if isinstance(a, dict)]
    except Exception:
        return []


def mentioned(text: str, authorities: Sequence[Mapping[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Seeded authorities the text mentions: every word of at least one match_any group appears."""
    folded = _clean(text).casefold()
    out = []
    for auth in authorities if authorities is not None else load():
        groups = auth.get("match_any") or []
        if any(group and all(w.casefold() in folded for w in group) for group in groups):
            out.append(dict(auth))
    return out


def _record(text: str, url: str) -> dict[str, Any]:
    ident = hashlib.sha1(text.encode("utf-8")).hexdigest()[:16].upper()
    return {"evidence_id": f"EVID-AUTHSTATUS-{ident}", "source_id": "authority_status", "event_id": "", "text": text,
            "source_excerpt": text, "claim": text, "source_url": url, "source_title": "authority status check",
            "gap_type": "authority_status", "analytical_context_only": True, "direct_event_evidence": False,
            "admission_status": "admitted", "claim_status": "reported_claim"}


def seed_records(auths: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [_record(f"AUTHORITY STATUS as of {_clean(a.get('as_of'))}: {_clean(a.get('authority'))} - "
                    f"{_clean(a.get('status'))}.", _clean(a.get("source_url"))) for a in auths]


def status_prompt(cite: str, as_of: str) -> str:
    return (f"As of {as_of or 'today'}, what is the legal status of {cite}? Say whether any court has enjoined, "
            "preempted, struck down or vacated it (or a ruling about it), whether rehearing or an appeal is pending, "
            "whether it was amended or repealed, and - for a court case - whether it was settled, dismissed, decided "
            "or appealed - each with its date and court. Answer ONLY with lines in this form and nothing else:\n"
            "STATUS | in force / enjoined / preempted / vacated / rehearing granted / amended / repealed / settled / "
            "dismissed / appealed / decided | date (YYYY-MM-DD) | court or legislature and what it did")


_PARTY = r"[A-Z][\w.&'\-]*(?:\s+(?:[A-Z][\w.&'\-]*|of|and|&|for))*"
_CASE_NAME = re.compile(r"\b(" + _PARTY + r" v\. " + _PARTY + r")")


def rulings_cited(texts: Sequence[str]) -> list[str]:
    """v13.46: court cases named in the story's own records and its procedure entries (e.g. "Garcia v. Character
    Technologies"), so a ruling the idea leans on is status-checked like a statute - settled, vacated, appealed."""
    out: list[str] = []
    for text in texts:
        for m in _CASE_NAME.finditer(_clean(text)):
            name = _clean(m.group(1)).strip(" .")
            name = re.sub(r"^(?:(?:In|The|See|Under|And|From|After|Since|As|When|While)\s+)+", "", name)
            if len(name.split()) >= 3 and name.casefold() not in {o.casefold() for o in out}:
                out.append(name)
    return out


def lookups(cites: Sequence[str], answer: Callable[[str], Mapping[str, Any]] | None,
            as_of: str = "") -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """(records, unsettled authorities found, receipt) for up to MAX_LOOKUPS cites."""
    receipt: dict[str, Any] = {"looked_up": 0, "lines": 0, "unsettled": 0, "failed": 0}
    if answer is None or not cites:
        return [], [], receipt
    from services import legal_context
    recs, unsettled = [], []
    for cite in list(dict.fromkeys(_clean(c) for c in cites if _clean(c)))[:MAX_LOOKUPS]:
        receipt["looked_up"] += 1
        try:
            lines = legal_context._grounded_lines(answer(status_prompt(cite, as_of)), "STATUS")
        except Exception:
            receipt["failed"] += 1
            continue
        for cells, sources in lines:
            if not cells:
                continue
            status = " - ".join(c for c in cells[:3] if c)
            recs.append(_record(f"AUTHORITY STATUS (reported; check the order): {cite}: {status}",
                                sources[0].get("url", "")))
            receipt["lines"] += 1
            if any(w in cells[0].casefold() for w in UNSETTLED_WORDS):
                receipt["unsettled"] += 1
                words = [w for w in cite.casefold().replace("§", " ").split() if len(w) > 2][:3]
                unsettled.append({"authority": cite, "status": status, "unsettled": True,
                                  "match_any": [words] if words else [], "settled_words": list(UNSETTLED_WORDS)})
    return recs, unsettled, receipt


def problems(candidate_text: str, auths: Sequence[Mapping[str, Any]]) -> list[str]:
    """An idea that leans on an unsettled authority without saying it is unsettled."""
    text = _clean(candidate_text).casefold()
    out = []
    for auth in auths:
        narrow = dict(auth, match_any=auth.get("problem_match_any") or auth.get("match_any"))
        if not auth.get("unsettled") or not mentioned(text, [narrow]):
            continue
        said = auth.get("settled_words") or UNSETTLED_WORDS
        if not any(w.casefold() in text for w in said):
            out.append("authority_status_not_stated:" + _clean(auth.get("authority"))[:80])
    return out


def block(auths: Sequence[Mapping[str, Any]]) -> str:
    if not auths:
        return ""
    return "STANDING OF THE LAW AND RULINGS INVOLVED (do not treat an unsettled one as settled):\n" + "\n".join(
        f"- {_clean(a.get('authority'))}: {_clean(a.get('status'))}" for a in auths)
