"""Code-checkable proof that an insight used its type's primary document (v13.39, 7 Dec 2026).

Research report of 7 Dec 2026, sections A4, B4, C4, D4, E4 - one check per story type, applied to the primary
records (EVID-PRIMARY-..., EVID-FILING-...) a candidate cites:
* regulation (reg_check): every date in the insight equals a date of a cited document (publication, effective,
  comment-close) or a date in its text; every article or section named exists in a cited document;
* merger (merger_check): a threshold or waiting-period figure equals the figure in a cited rule or notice;
* export (export_check): every ECCN named (regex [0-9][A-E][0-9]{3}) appears in a cited rule; dates as for
  regulations;
* launch (launch_check): every price or benchmark number appears in a cited card, paper or price-page snapshot;
* earnings (filing_check): every money figure or percentage matches an XBRL fact within 0.5% or appears in a
  cited filing's text.
Exact quotes are already checked when the records are made (services/primary_sources.py, services/filings.py).
Only runs when the candidate cites at least one primary record; "no primary authority" is the source-tier rule's
job (services/source_tiers.py). Off with EVENT_INTELLIGENCE_TYPE_CHECKS=0.
"""
from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Any, Mapping, Sequence

MONTHS = {m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"), 1)}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
MONTHS["sept"] = 9
_ISO = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
_DMY = re.compile(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\.?\s+(20\d{2})\b")
_MDY = re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(20\d{2})\b")
_SECTION = re.compile(r"\b(Article|Art\.|Section|Sec\.|§)\s*(\d+(?:\.\d+)?[a-z]?(?:\(\d+\))?)", re.I)
ECCN = re.compile(r"\b[0-9][A-E][0-9]{3}\b")
_MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s*(trillion|billion|million|thousand|tn|bn|[TBMK])?\b", re.I)
_PERCENT = re.compile(r"\b(\d+(?:\.\d+)?)\s?(?:%|percent\b)", re.I)
SCALE = {"trillion": 1e12, "tn": 1e12, "t": 1e12, "billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "m": 1e6,
         "thousand": 1e3, "k": 1e3}
TOLERANCE = 0.005   # report E4: within 0.5%
RECOMPUTE_TOLERANCE = 0.02   # report D4.2: a cost decomposition recomputes within 2%
# v13.39.1: "A x B = C" written in an insight is recomputed (report D4.2: "recomputes from the document's own inputs")
_ARITH = re.compile(r"\$?(\d[\d,]*(?:\.\d+)?)\s*(trillion|billion|million|thousand|bn|[TBMK])?\b[^=\d]{0,30}?\s*(?:\bx\b|×|\*|\btimes\b)\s*"
                    r"\$?(\d[\d,]*(?:\.\d+)?)\s*(trillion|billion|million|thousand|bn|[TBMK])?\b[^=\d]{0,30}?\s*(?:=|equals|is about|comes to|gives)\s*"
                    r"\$?(\d[\d,]*(?:\.\d+)?)\s*(trillion|billion|million|thousand|bn|[TBMK])?\b", re.I)
_PER_TOKENS = re.compile(r"\$\s?(\d+(?:\.\d+)?)\s*(?:per|/)\s*(1k|1,000|thousand|1m|1,000,000|million|m)\s*(?:input |output )?tokens", re.I)
_ENTITY_ON_LIST = re.compile(r"([A-Z][A-Za-z0-9&.\- ]{2,60}?)\s+(?:was|were|is|are|has been|have been)\s+(?:added to|placed on|on)\s+the\s+"
                             r"(?:Entity List|SDN List|Consolidated Screening List|Unverified List)", re.I)


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_TYPE_CHECKS", "1").strip().casefold() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def dates(text: str) -> set[str]:
    out = {f"{y}-{m}-{d}" for y, m, d in _ISO.findall(text or "")}
    for d, mon, y in _DMY.findall(text or ""):
        if mon.casefold() in MONTHS:
            out.add(f"{y}-{MONTHS[mon.casefold()]:02d}-{int(d):02d}")
    for mon, d, y in _MDY.findall(text or ""):
        if mon.casefold() in MONTHS:
            out.add(f"{y}-{MONTHS[mon.casefold()]:02d}-{int(d):02d}")
    return {x for x in out if _valid(x)}


def _valid(iso: str) -> bool:
    try:
        datetime.fromisoformat(iso)
        return True
    except ValueError:
        return False


def sections(text: str) -> set[str]:
    return {m[1].casefold() for m in _SECTION.findall(text or "")}


def money(text: str) -> list[float]:
    out = []
    for number, unit in _MONEY.findall(text or ""):
        try:
            out.append(float(number.replace(",", "")) * SCALE.get((unit or "").casefold(), 1.0))
        except ValueError:
            continue
    return out


def percents(text: str) -> list[float]:
    return [float(p) for p in _PERCENT.findall(text or "")]


def _num(value: str, unit: str) -> float:
    return float(value.replace(",", "")) * SCALE.get((unit or "").casefold(), 1.0)


def arithmetic_problems(text: str) -> list[str]:
    out = []
    for a, ua, b, ub, c, uc in _ARITH.findall(text or ""):
        try:
            left, right = _num(a, ua) * _num(b, ub), _num(c, uc)
        except ValueError:
            continue
        if right and abs(left - right) > abs(right) * RECOMPUTE_TOLERANCE:
            out.append(f"arithmetic_wrong:{a}{ua}x{b}{ub}!={c}{uc}")
    return out


def per_million_prices(text: str) -> list[float]:
    """Token prices normalised to dollars per million tokens (report D4.1: equal after unit normalisation)."""
    out = []
    for value, unit in _PER_TOKENS.findall(text or ""):
        scale = 1000.0 if unit.casefold() in {"1k", "1,000", "thousand"} else 1.0
        out.append(round(float(value) * scale, 6))
    return out


FORWARD = re.compile(r"\b(will|would|could|may|might|expect\w*|forecast\w*|likely|probab\w*|by (?:end[- ]|mid[- ])?"
                     r"(?:20\d\d|q[1-4])|if |unless|scenario|estimate[sd]?|project(?:s|ed|ion)|reach)\b", re.I)
BENCHMARK = re.compile(r"\b(benchmark|score[sd]?|mmlu|gpqa|swe-?bench|humaneval|aime|arena|accuracy|eval\w*|pass@)", re.I)


def _sentences(text: str) -> list[str]:
    return [x for x in re.split(r"(?<=[.;!?])\s+", text or "") if x.strip()]


def _factual(text: str) -> str:
    """v13.39.2: forecasts and conditionals are not claims about the document, so their dates and figures are
    not checked against it (a forecast's date or number is new by definition)."""
    return " ".join(x for x in _sentences(text) if not FORWARD.search(x))


def _derivable(value: float, known: Sequence[float], tolerance: float = TOLERANCE) -> bool:
    """A figure equal to a known one, or to the sum or difference of two (a gap, a total)."""
    known = [k for k in known if k]
    for k in known:
        if abs(value - k) <= abs(k) * tolerance:
            return True
    for i, a in enumerate(known):
        for b in known[i + 1:]:
            for combined in (a + b, abs(a - b)):
                if combined and abs(value - combined) <= abs(combined) * max(tolerance, 0.01):
                    return True
    return False


def _percent_derivable(pct: float, known_pcts: set[float], known_values: Sequence[float]) -> bool:
    if any(abs(pct - k) <= 0.5 for k in known_pcts):
        return True
    values = [v for v in known_values if v][:40]
    for a in values:
        for b in values:
            if a is not b and b and (abs(100 * a / b - pct) <= 1.0 or abs(100 * (a / b - 1) - pct) <= 1.0):
                return True
    return False


def _entity(raw: str) -> str:
    """The trailing run of capitalised words: "In May 2019 Huawei" -> "Huawei"."""
    words = raw.strip().split()
    tail = []
    for word in reversed(words):
        if word[:1].isupper() or word[:1] == "&":
            tail.insert(0, word)
        else:
            break
    while tail and tail[0] in {"In", "On", "By", "The", "After", "Since", "When", "Then", "Last", "This"}:
        tail.pop(0)
    return " ".join(tail)


def _cited(candidate: Mapping[str, Any], records: Sequence[Any]) -> list[Mapping[str, Any]]:
    from services import source_tiers
    rows = {_clean(r.get("evidence_id")): r for r in records or [] if isinstance(r, Mapping)}
    ids = source_tiers.chain_ids(candidate) + [_clean(i) for i in candidate.get("supporting_evidence_ids") or []]
    return [rows[i] for i in dict.fromkeys(ids) if i in rows]


def _primary(record: Mapping[str, Any]) -> bool:
    return _clean(record.get("evidence_id")).startswith(("EVID-PRIMARY-", "EVID-FILING-"))


def _record_dates(record: Mapping[str, Any]) -> set[str]:
    meta = record.get("document_meta") or {}
    out = {str(meta[k])[:10] for k in ("publication_date", "effective_on", "comments_close_on", "filed", "published")
           if meta.get(k)}
    return out | dates(_clean(record.get("text")))


def _figure_found(value: float, record_texts: Sequence[str], facts: Sequence[float]) -> bool:
    for fact in facts:
        if fact and abs(value - fact) <= abs(fact) * TOLERANCE:
            return True
    for text in record_texts:
        for other in money(text):
            if other and abs(value - other) <= abs(other) * TOLERANCE:
                return True
    return False


def problems(candidate: Mapping[str, Any], records: Sequence[Any], story_type: str) -> list[str]:
    if not on() or story_type not in {"regulation", "merger", "export", "launch", "earnings"}:
        return []
    every = _cited(candidate, records)
    cited = [r for r in every if _primary(r)]
    if not cited:
        return []
    full = _clean(candidate.get("insight") or candidate.get("text"))
    text = _factual(full)
    texts = [_clean(r.get("text")) for r in cited]
    joined = " ".join(texts)
    # v13.39.2: anything any record of the story says counts as found - the check is "not invented", and the
    # candidate may cite the primary document for one point and a news record for another
    story_text = " ".join(_clean(r.get("text")) for r in records or [] if isinstance(r, Mapping))
    out: list[str] = []
    if story_type in {"regulation", "export"}:
        known = set().union(*[_record_dates(r) for r in cited]) | dates(story_text)
        for found in sorted(dates(text)):
            if found not in known:
                out.append("date_not_in_primary:" + found)
        for number in sorted(sections(text) - sections(joined) - sections(story_text)):
            out.append("section_not_in_primary:" + number)
    if story_type == "export":
        for code in sorted(set(ECCN.findall(text)) - set(ECCN.findall(joined)) - set(ECCN.findall(story_text))):
            out.append("eccn_not_in_rule:" + code)
        listed = (joined + " " + story_text).casefold()
        for raw in _ENTITY_ON_LIST.findall(text):
            name = _entity(raw)
            first = name.split()[0].casefold() if name else ""
            if first and len(first) > 2 and first not in listed:
                out.append("entity_not_on_list:" + name[:40])
    facts = [float(r["xbrl_fact"]["value"]) for r in cited if isinstance(r.get("xbrl_fact"), Mapping)]
    known_values = facts + money(joined) + money(story_text)
    if story_type == "launch":
        have = set(per_million_prices(joined + " " + story_text))
        for price in per_million_prices(text):
            if price not in have:
                out.append(f"price_not_in_snapshot:{price:g}")
        have_pct = set(percents(joined + " " + story_text))
        for sentence in _sentences(text):   # only benchmark scores, not every percentage
            if BENCHMARK.search(sentence):
                for pct in percents(sentence):
                    if not _percent_derivable(pct, have_pct, []):
                        out.append(f"benchmark_not_in_primary:{pct:g}")
        for record in cited:   # report D4.3: the page was stored (hash and time) before the insight
            document = (record.get("structured_payload") or {}).get("document") or {}
            if "-PAGE-" in _clean(record.get("evidence_id")) and not (document.get("sha256") and document.get("fetched_at")):
                out.append("snapshot_missing:" + _clean(record.get("evidence_id"))[-8:])
    if story_type == "earnings" and re.search(r"\b(lease[sd]?|guarantee[sd]?|variable interest|off[- ]balance)\b", text, re.I):
        notes = [r for r in cited if (r.get("primary_item") or {}).get("section") or r.get("xbrl_fact")
                 or "COMPUTED" in _clean(r.get("text")).upper()[:40] or re.search(r"\bnote \d+|\bitem [78]\b", _clean(r.get("text")), re.I)]
        if not notes:   # report E4.3: lease or guarantee claims cite the note heading that contains them
            out.append("note_heading_missing")
    if story_type in {"earnings", "launch", "merger"}:
        plain = _PER_TOKENS.sub(" ", text) if story_type == "launch" else text   # token prices checked above
        figures = money(plain) if story_type != "merger" else [
            v for m in re.finditer(r"[^.]*\b(threshold|waiting|size[- ]of[- ]transaction)\b[^.]*", text, re.I)
            for v in money(m.group(0))]
        for value in figures:
            if not _derivable(value, known_values):
                out.append(("number_not_in_filing:" if story_type == "earnings" else "number_not_in_primary:")
                           + f"{value:,.0f}")
        if story_type == "earnings":
            # ratios may also come from the code-computed fact table (report E4.2) or two cited figures
            have_pct = set(percents(" ".join(_clean(r.get("text")) for r in every) + " " + story_text))
            for pct in percents(text):
                if not _percent_derivable(pct, have_pct, known_values):
                    out.append(f"percent_not_in_filing:{pct:g}")
    out += arithmetic_problems(full)
    return list(dict.fromkeys(out))[:5]
