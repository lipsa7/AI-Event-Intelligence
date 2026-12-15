"""Three inputs the experts used and the app did not have (v13.34, 6 Dec 2026).

Expert comparison of 6 Dec (which mechanism gives an expert insight its quality, not how to copy it):
* PARALLEL CASES - IAPP, Haynes Boone, Tech Policy Press and FourWeekMBA reached their points by putting the
  parallel suits side by side: nine state courts, separate filings "to try these cases before local state
  juries", up to $40,000 a violation in Iowa against $10,000 in Texas, rulings that could diverge.
* STATUTE TEXT - the commentary on Florida's motion read the statute's own injunction and remedy sections ("clear
  legal right"; "reorganize the enterprise"), not only the filing.
* ACTOR CONTEXT - Cloud Security Alliance and others weighed who is acting and why: an attorney general's
  election and its funders, the party make-up of a coalition, ties to the sued company's competitors.

Each is one Google-grounded question per story (the statute question once per cited statute, at most
MAX_STATUTES). Only lines Google's grounding ties to a source are kept (as in services/story_timeline.py).
The parallel-case table and its differences (penalty range, courts, jury demands) are computed by code from
those lines. Everything is context found by web search - labelled so, never a court finding.
Off with EVENT_INTELLIGENCE_LEGAL_CONTEXT=0.
"""
from __future__ import annotations

import hashlib
import os
import re
from typing import Any, Callable, Mapping, Sequence

from services.story_timeline import _sources_for

VERSION = "legal-context-v1"
MAX_PARALLEL = 10
MAX_STATUTES = 2
MAX_ACTOR_LINES = 6
_STATUTE = re.compile(
    r"((?:Fla\.|Tex\.|Cal\.|Iowa|Kan\.|Mont\.|Neb\.|Ariz\.|Ark\.|Idaho|W\. ?Va\.|N\.Y\.|Ill\.|Mass\.)[^;:()]{0,40}?"
    r"(?:Code|Stat\.?|Statutes|Act)[^;:()]{0,30}?(?:§+|s\.|ss\.|sec(?:tion)?\.?)\s*[0-9][0-9A-Za-z.\-]*)", re.I)
# v13.43 (14 Dec stage test): California filings cite their codes without a state prefix ("Business and Professions
# Code section 17200", "Bus. & Prof. Code, § 17200", "Civil Code section 3479"), so the California complaint gave no
# statute and the two picked came from another story. These two code names are California's (Louisiana's Civil
# Code is cited by article, not section), so they are read and given the "Cal." prefix for the search.
_CA_STATUTE = re.compile(
    r"\b(Business (?:and|&) Professions Code|Bus\. ?& ?Prof\. ?Code|Civil Code|Civ\. ?Code),?\s*"
    r"(?:sections?|§§?)\s*([0-9]{3,6}(?:\.[0-9]+)?)", re.I)
_MONEY = re.compile(r"\$\s?([0-9][0-9,]*(?:\.[0-9]+)?)\s*(thousand|million|billion|k)?", re.I)


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_LEGAL_CONTEXT", "1").strip() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _story(labels: Sequence[str]) -> str:
    return " | ".join(_clean(l)[:160] for l in list(labels)[:2])


def _grounded_lines(answer: Mapping[str, Any], prefix: str) -> list[tuple[list[str], list[dict[str, str]]]]:
    # v13.46: rows matched to Google's grounding by position, with a second no-search pass when none match
    # (services/grounded_rows.py) - on 14 Dec every row was dropped by the text-only match
    from services import grounded_rows
    out = []
    for line, sources in grounded_rows.backed_lines(answer, prefix):
        line = line.strip().lstrip("-* ").strip()
        cells = [_clean(c) for c in line.split("|")[1:]]
        if cells and sources:
            out.append((cells, sources))
    return out


def _record(kind: str, text: str, source: Mapping[str, str], gap: str, extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
    key = hashlib.sha1((kind + text).encode("utf-8")).hexdigest()[:16].upper()
    return dict({"evidence_id": f"EVID-{kind}-{key}", "source_id": kind, "event_id": "", "text": text,
                 "source_excerpt": text, "claim": text, "source_url": source.get("url", ""),
                 "source_title": source.get("title", ""), "gap_type": gap, "analytical_context_only": True,
                 "direct_event_evidence": False, "admission_status": "admitted", "claim_status": "reported_claim",
                 "structured_payload": {"analytical_context_only": True, "retrieved_by": VERSION,
                                        "prohibited_uses": ["observed_event_count", "court_finding"]}},
                **(extra or {}))


# ---------------------------------------------------------------- parallel cases
def parallel_prompt(labels: Sequence[str]) -> str:
    return ("Using web search, list the PARALLEL legal actions on the same issue as this story - the same kind of "
            "suit or demand against the same company or industry by other states or parties, plus this story's own "
            "case. Story: " + _story(labels) + "\nOne line per case, at most " + str(MAX_PARALLEL) + ", exactly:\n"
            "CASE | who filed | court and county | main law relied on | penalty per violation sought (or 'not "
            "stated') | jury trial demanded: yes, no or not stated | main remedies requested | YYYY-MM-DD filed | "
            "latest reported status\nOnly cases found in search results. No commentary.")


def _money(text: str) -> float | None:
    match = _MONEY.search(text or "")
    if not match:
        return None
    value = float(match.group(1).replace(",", ""))
    scale = {"thousand": 1e3, "k": 1e3, "million": 1e6, "billion": 1e9}.get((match.group(2) or "").casefold(), 1)
    return value * scale


def parse_parallel(answer: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows, seen = [], set()
    for cells, sources in _grounded_lines(answer, "CASE"):
        if len(cells) < 4:
            continue
        cells = (cells + [""] * 8)[:8]
        row = {"who": cells[0][:120], "court": cells[1][:120], "law": cells[2][:160], "penalty": cells[3][:80],
               "jury": cells[4].casefold()[:10], "remedies": cells[5][:240], "filed": cells[6][:10],
               "status": cells[7][:120], "sources": sources[:2]}
        key = (row["who"] + row["court"]).casefold()
        if row["who"] and key not in seen:
            seen.add(key)
            rows.append(row)
    return rows[:MAX_PARALLEL]


def differences(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """What the side-by-side shows, computed by code."""
    out = []
    courts = {r["court"].casefold() for r in rows if r.get("court")}
    if len(rows) >= 2:
        out.append(f"{len(rows)} parallel actions in {len(courts)} different courts: separate rulings can diverge, "
                   "and the first ruling becomes the one the others are argued against.")
    money = [(r["who"], _money(r.get("penalty", ""))) for r in rows]
    money = [(w, m) for w, m in money if m]
    if len(money) >= 2:
        low, high = min(money, key=lambda x: x[1]), max(money, key=lambda x: x[1])
        if high[1] > low[1]:
            out.append(f"Penalty per violation ranges from ${low[1]:,.0f} ({low[0]}) to ${high[1]:,.0f} ({high[0]}), "
                       f"{high[1] / low[1]:.1f} times as much.")
    juries = [r["who"] for r in rows if r.get("jury", "").startswith("yes")]
    if juries:
        out.append(f"Jury trial demanded in {len(juries)} of {len(rows)}: {', '.join(juries[:6])}.")
    laws = {r["law"].casefold()[:40] for r in rows if r.get("law")}
    if len(laws) >= 2:
        out.append(f"{len(laws)} different laws relied on across the actions.")
    return out


def parallel_records(rows: Sequence[Mapping[str, Any]], diffs: Sequence[str]) -> list[dict[str, Any]]:
    recs = []
    for r in rows:
        text = (f"Parallel action (found by web search, not a court record): {r['who']} in {r['court'] or 'court not stated'}"
                f", under {r['law'] or 'law not stated'}; penalty sought: {r['penalty'] or 'not stated'}; jury: "
                f"{r['jury'] or 'not stated'}; remedies: {r['remedies'] or 'not stated'}; filed {r['filed'] or '?'}; "
                f"latest status: {r['status'] or 'unknown'}.")
        recs.append(_record("PARALLEL", text, (r.get("sources") or [{}])[0], "precedent", {"parallel_case": dict(r)}))
    if diffs:
        src = ((rows[0].get("sources") or [{}])[0]) if rows else {}
        recs.append(_record("PARALLEL", "Comparison of the parallel actions (computed by code from the lines above): "
                            + " ".join(diffs), src, "numbers"))
    return recs


def parallel_block(recs: Sequence[Mapping[str, Any]]) -> str:
    if len([r for r in recs if "parallel_case" in r]) < 2:
        return ""
    lines = [f"- [{r['evidence_id']}] {r['text']}" for r in recs]
    return ("PARALLEL CASES - the same kind of action in other courts, side by side (cite the PARALLEL ids):\n"
            + "\n".join(lines) + "\nSay what the differences imply: which court is likely to rule first, where the "
                                 "state's chances or the stakes are highest, and how one ruling would be used in the others.")


# ---------------------------------------------------------------- statute text
def statutes_cited(texts: Sequence[str]) -> list[str]:
    out = []
    for text in texts:
        found = [(m.start(), _clean(m.group(1)).rstrip(".")) for m in _STATUTE.finditer(text or "")]
        for m in _CA_STATUTE.finditer(text or ""):
            if any(abs(m.start() - at) < 12 for at, _ in found):
                continue   # already read with its "Cal." prefix
            name = "Bus. & Prof. Code" if m.group(1).casefold().startswith("bus") else "Civ. Code"
            found.append((m.start(), f"Cal. {name} \u00a7 {m.group(2)}"))
        for _, cite in sorted(found):
            if cite.casefold() not in {c.casefold() for c in out}:
                out.append(cite)
    return out[:MAX_STATUTES]


def statute_prompt(cite: str, as_of: str = "") -> str:
    when = f" as in force on {as_of}" if as_of else ""
    return ("Using web search of the official statute text, quote what " + cite + when + " says about (1) when a "
            "court may grant an injunction to the attorney general or state, (2) what the state must show, and (3) the "
            "remedies and penalties the court may order. One line per point, exactly:\nRULE | " + cite + " | the "
            "provision's number | what it says, quoting its words | YYYY-MM-DD the current wording took effect, or "
            "'unknown'\nOnly what the statute text in search results says.")


def statute_records(cite: str, answer: Mapping[str, Any], as_of: str = "") -> list[dict[str, Any]]:
    """v13.37 (research report of 6 Dec, section 2c: TIDE - retrieval "trades hallucination for misgrounding", the
    wrong version of a document): a line whose wording took effect after the story's date is dropped."""
    recs = []
    for cells, sources in _grounded_lines(answer, "RULE"):
        if len(cells) < 3 or not cells[2]:
            continue
        effective = re.search(r"\d{4}-\d{2}-\d{2}", cells[3]) if len(cells) > 3 else None
        if as_of and effective and effective.group(0) > as_of[:10]:
            continue
        text = (f"Statute text ({cells[0] or cite} {cells[1]}; found by web search - check the official text"
                + (f"; wording in force since {effective.group(0)}" if effective else "") + f"): {cells[2]}")
        recs.append(_record("STATUTE", text[:700], sources[0], "rules"))
    return recs[:4]


# ---------------------------------------------------------------- actor context
def actor_prompt(labels: Sequence[str], names: Sequence[str]) -> str:
    who = ", ".join(_clean(n) for n in list(names)[:4] if _clean(n))
    return ("Using web search, give the context on WHO is acting in this story and why: elections the officials "
            "involved are running in, who funds those campaigns, the party make-up of any coalition of states, and any "
            "business or funding ties to competitors of the company targeted. Story: " + _story(labels)
            + (f" (names in the story: {who})" if who else "") + "\nOne line per fact, at most " + str(MAX_ACTOR_LINES)
            + ", exactly:\nCONTEXT | person or office | the fact | YYYY-MM-DD or year\nOnly facts found in search "
              "results, stated neutrally. No commentary.")


def actor_records(answer: Mapping[str, Any]) -> list[dict[str, Any]]:
    recs = []
    for cells, sources in _grounded_lines(answer, "CONTEXT"):
        if len(cells) < 2 or not cells[1]:
            continue
        when = f" ({cells[2]})" if len(cells) > 2 and cells[2] else ""
        recs.append(_record("ACTOR", f"Actor context (found by web search): {cells[0]} - {cells[1]}{when}.",
                            sources[0], "actor_context"))
    return recs[:MAX_ACTOR_LINES]


def actor_block(recs: Sequence[Mapping[str, Any]]) -> str:
    if not recs:
        return ""
    return ("WHO IS ACTING AND WHY - context found by web search (cite the ACTOR ids; state it neutrally):\n"
            + "\n".join(f"- [{r['evidence_id']}] {r['text']}" for r in recs)
            + "\nUse it only where an actor's incentives change the likely next move or its timing.")


def rules_block(recs: Sequence[Mapping[str, Any]]) -> str:
    if not recs:
        return ""
    return ("WHAT THE STATUTES SAY - the injunction and remedy provisions the filings rely on (cite the STATUTE ids):\n"
            + "\n".join(f"- [{r['evidence_id']}] {r['text']}" for r in recs))


# ---------------------------------------------------------------- all three
class _Skip(Exception):
    pass


def build(labels: Sequence[str], names: Sequence[str], filing_texts: Sequence[str], story_text: str,
          answer: Callable[[str], Mapping[str, Any]] | None, legal: bool = True, as_of: str = "") -> dict[str, Any]:
    """{"parallel","statutes","actors","blocks":{...},"receipt"} - never raises. v13.35 review: the parallel-case
    and statute searches run only for a legal story (two grounded calls saved on a deal or market story); the
    actor context runs for every story."""
    receipt: dict[str, Any] = {"version": VERSION}
    out: dict[str, Any] = {"parallel": [], "statutes": [], "actors": [], "blocks": {}, "receipt": receipt}
    if answer is None:
        receipt["skipped"] = "no grounded search"
        return out
    if not legal:
        receipt["parallel"] = receipt["statutes"] = "skipped: not a legal story"
    try:
        if not legal:
            raise _Skip()
        rows = parse_parallel(answer(parallel_prompt(labels)))
        from services import grounded_rows as _gr
        receipt["parallel_answer"] = dict(_gr.LAST.get("CASE") or {})   # v13.46: why 0 rows, when it is
        diffs = differences(rows)
        out["parallel"] = parallel_records(rows, diffs)
        out["parallel_rows"] = rows
        receipt["parallel_cases"] = len(rows)
        receipt["differences"] = diffs
    except _Skip:
        pass
    except Exception as error:
        receipt["parallel"] = "failed:" + type(error).__name__
    cites = statutes_cited(list(filing_texts) + [story_text]) if legal else []
    receipt["statutes_cited"] = cites
    for cite in cites:
        try:
            out["statutes"] += statute_records(cite, answer(statute_prompt(cite, as_of)), as_of)
        except Exception as error:
            receipt.setdefault("statute_failed", []).append(cite + ":" + type(error).__name__)
    receipt["statute_lines"] = len(out["statutes"])
    try:
        out["actors"] = actor_records(answer(actor_prompt(labels, names)))
        from services import grounded_rows as _gr
        receipt["actor_answer"] = dict(_gr.LAST.get("CONTEXT") or {})   # v13.46
        receipt["actor_lines"] = len(out["actors"])
    except Exception as error:
        receipt["actors"] = "failed:" + type(error).__name__
    out["blocks"] = {"parallel_block": parallel_block(out["parallel"]), "statute_block": rules_block(out["statutes"]),
                     "actor_block": actor_block(out["actors"])}
    return out


# ---------------------------------------------------------------- v13.36: only what the opened page supports
def verified(ctx: Mapping[str, Any], verify: Callable[[Sequence[Mapping[str, Any]]], tuple[list, dict]]) -> dict[str, Any]:
    """The context with every grounded line checked against its fetched page (services/source_verify.py): the
    parallel table and its differences are recomputed from the rows that survive, and the blocks rebuilt."""
    out = dict(ctx)
    receipt = dict(ctx.get("receipt") or {})
    cases = [r for r in ctx.get("parallel") or [] if "parallel_case" in r]
    kept_cases, r1 = verify(cases)
    rows = [dict(r["parallel_case"]) for r in kept_cases]
    diffs = differences(rows)
    out["parallel"] = parallel_records(rows, diffs)
    out["parallel_rows"] = rows
    out["statutes"], r2 = verify(ctx.get("statutes") or [])
    out["actors"], r3 = verify(ctx.get("actors") or [])
    receipt["verified"] = {"parallel": r1, "statutes": r2, "actors": r3}
    receipt["differences"] = diffs
    out["receipt"] = receipt
    out["blocks"] = {"parallel_block": parallel_block(out["parallel"]), "statute_block": rules_block(out["statutes"]),
                     "actor_block": actor_block(out["actors"])}
    # v13.37.3: lines whose page could not be opened stay visible to the writer as unverified context
    from services import source_verify
    unopened = [x for r in (r1, r2, r3) for x in (r.get("context_only") or [])]
    if unopened:
        out["blocks"]["unverified_block"] = source_verify.context_block(unopened, "LEGAL CONTEXT NOT CHECKED")
    for r in (r1, r2, r3):
        r.pop("context_only", None)
    return out


# ---------------------------------------------------------------- v13.39: prior cases for the other story types
# Research report of 7 Dec ("which existing stages apply as they are"): parallel cases need a version per type -
# prior rules and delays; prior deals of the same structure; prior controls and counter-controls; prior launches
# and price moves; prior financings. Same grounded-line format, checked against the opened page like the rest.
PRECEDENT_ASK = {
    "regulation": "earlier rules, delays or rescissions of the same kind (same regulator or same kind of duty)",
    "merger": "earlier deals with the same structure (licence-plus-hire, minority stake, settlement under review) and "
              "how the agencies or courts treated them",
    "export": "earlier export controls, suspensions or counter-controls of the same kind and what followed",
    "launch": "earlier launches or price moves of the same kind by this company or its rivals and what followed",
    "earnings": "earlier financings, lease or vehicle structures, or disclosures of the same kind and what followed",
}
MAX_PRECEDENTS = 6


def precedent_prompt(story_type: str, labels: Sequence[str]) -> str:
    return ("Using web search, list " + PRECEDENT_ASK[story_type] + ". Story: " + _story(labels)
            + "\nOne line per case, at most " + str(MAX_PRECEDENTS) + ", exactly:\n"
            "PRIOR | what happened | who acted | YYYY-MM-DD | what came of it | days until that outcome (or 'not "
            "stated')\nOnly cases found in search results, not this story itself. No commentary.")


def precedent_records(answer: Mapping[str, Any]) -> list[dict[str, Any]]:
    recs = []
    for cells, sources in _grounded_lines(answer, "PRIOR"):
        if len(cells) < 4 or not cells[0]:
            continue
        cells = (cells + [""] * 5)[:5]
        text = (f"Prior case (found by web search): {cells[0]} - {cells[1]}, {cells[2]}; outcome: "
                f"{cells[3] or 'not stated'}; time to outcome: {cells[4] or 'not stated'}.")
        recs.append(_record("PRECEDENT", text, sources[0], "precedent",
                            {"precedent": {"what": cells[0], "who": cells[1], "date": cells[2], "outcome": cells[3],
                                           "days": cells[4]}}))
    return recs[:MAX_PRECEDENTS]


def precedent_block(recs: Sequence[Mapping[str, Any]]) -> str:
    if not recs:
        return ""
    return ("PRIOR CASES OF THE SAME KIND (found by web search, checked against their pages; cite the PRECEDENT id; "
            "use them as base rates, say where each differs):\n" + "\n".join(f"- [{r['evidence_id']}] {r['text']}" for r in recs))


def precedents(story_type: str, labels: Sequence[str], answer: Callable[[str], Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    if answer is None or story_type not in PRECEDENT_ASK:
        return []
    return precedent_records(answer(precedent_prompt(story_type, labels)))
