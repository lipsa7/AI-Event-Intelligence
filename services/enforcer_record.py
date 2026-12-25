"""The enforcer's track record: how this plaintiff's past cases of the same kind ended (v13.50, 25 Dec 2026).

Why (owner, 25 Dec: take the best insight from 6 to 7): the 23 Nov 6/10 said the Texas evaluator demand would
bottleneck OpenAI's releases - a claim the coverage had already made. What it lacked was the base rate an expert
starts from: how THIS enforcer's past cases against large companies ended. Paxton's recent big-tech cases ended in
billion-dollar payments plus product-design limits (Meta teen settlement: default time limits for teens; Google:
$1.375 billion), not launch gates. With that, the evaluator demand reads as a bargaining chip and the forecast
becomes a contested outcome, not a filing.
Research basis: legal outcomes barely beat base rates from static features (Katz, Bommarito & Blackman 2017), so an
expert-grade forecast states the base rate and argues the deviation; PRISM (ACL 2026): telling the model what to
analyse beats more reasoning.

One Google-grounded call per legal story (counted in ResearchOrchestratorService.grounded_per_story). Only rows
Google ties to a source are kept (services/legal_context._grounded_lines), labelled as reported, with their links.
"""
from __future__ import annotations

import hashlib
import os
import re
from datetime import date
from statistics import median
from typing import Any, Callable, Mapping, Sequence

VERSION = "enforcer-record-v1"
MAX_LOOKUPS = 1          # grounded calls a story
MAX_ROWS = 8
STALE_DAYS = 7           # v13.51: a saved record younger than this is reused, not looked up again
CACHE_ENV = "EVENT_INTELLIGENCE_ENFORCER_CACHE"


def cache_path():
    from pathlib import Path
    return Path(os.getenv(CACHE_ENV) or Path(__file__).resolve().parents[1] / "data" / "enforcer_records.json")


def _load_cache() -> dict[str, Any]:
    import json
    try:
        data = json.loads(cache_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_cache(who: str, rows: Sequence[Mapping[str, Any]], looked_up: str) -> None:
    """v13.51 (REQUIREMENTS.md R24): found cases are kept, keyed by enforcer, so later runs reuse them and a new
    lookup adds to them instead of starting from nothing."""
    import json
    data = _load_cache()
    old = [r for r in (data.get(who) or {}).get("rows") or [] if isinstance(r, Mapping)]
    def key(r):
        return (_clean(r.get("defendant")).casefold(), _clean(r.get("filed"))[:7], _clean(r.get("law")).casefold()[:30])
    merged = {key(r): dict(r) for r in old}
    merged.update({key(r): dict(r) for r in rows})     # the newer report of a case wins
    data[who] = {"looked_up": looked_up, "rows": list(merged.values())[:40]}
    try:
        cache_path().parent.mkdir(parents=True, exist_ok=True)
        cache_path().write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def newest_first(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """v13.51.2 (bug found by the review session): the writer gets the most recent cases, not the first found -
    ordered by outcome date (pending ones by filing date), newest first."""
    def when(r):
        out = _clean(r.get("outcome_date"))
        return out[:10] if re.match(r"\d{4}-\d{2}-\d{2}", out) else _clean(r.get("filed"))[:10]
    return sorted((dict(r) for r in rows), key=when, reverse=True)


def _as_of_cut(rows: Sequence[Mapping[str, Any]], cutoff: str) -> list[dict[str, Any]]:
    """Saved rows seen from a blind run's date: later cases dropped, later outcomes hidden."""
    out = []
    for r in rows:
        r = dict(r)
        if cutoff and r.get("filed") and r["filed"][:10] > cutoff:
            continue
        if cutoff and r.get("outcome_date") and r["outcome_date"][:10] > cutoff and r["outcome_date"] != "pending":
            r.update(outcome="pending", money="", terms="", outcome_date="pending", days=None)
        out.append(r)
    return out

_US_STATES = ("Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|"
              "Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|"
              "Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|"
              "North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|"
              "South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming")
_AG_NAMED = re.compile(r"\b(?:(" + _US_STATES + r")\s+)?Attorney General\s+([A-Z][a-z]+(?:\s+[A-Z]\.)?\s+[A-Z][a-z]+)")
_AG_STATE = re.compile(r"\b(" + _US_STATES + r")(?:'s)?\s+(?:attorney general|Attorney General|AG)\b")
# v13.51.4 (review session): a state counts only when it is the one suing - "Texas sues", "the State of Texas filed",
# "State of California v. OpenAI" - not "under the laws of the State of California"; bare "Washington" is the US
# government in most news ("Washington accused Beijing"), so it counts only as "State of Washington"/"Washington State"
# v13.51.5 (review session + own pass): "files" is too often documents ("Texas files show"); "accused of" / "sued by"
# / "accused by" make the state the defendant ("Florida accused of rushing the law", "Texas sued by Meta")
# v13.52.2 (own bug check): "files"/"petitions" count only before what is filed ("Texas files suit", "Texas
# petitions the court") - "Texas petitions show support" is a noun; "Texas files suit against Meta" found nobody
# v13.52.3 (review session): a brief in someone else's case is not the state's own case ("Texas filed an amicus brief")
_SIDE_BRIEF = r"(?!\s+(?:an?\s+|its\s+)?(?:amicus|friend-of-the-court|friend\s+of\s+the\s+court|brief)\b)"
_PARTY_VERBS = (r"(?:sues|sued(?!\s+(?:by|over\s+its)\b)|filed(?!\s+by\b)" + _SIDE_BRIEF + r"|is suing|has sued|"
                r"brings|brought|files" + _SIDE_BRIEF + r"(?=\s+(?:suit|a|an|its|lawsuit|complaint|petition|charges)\b)|"
                r"petitions(?=\s+(?:the|a|an)\b)|petitioned|accuses|accused(?!\s+(?:of|by)\b))")
_STATE_PARTY = re.compile(r"\b(?:the\s+)?State\s+of\s+(" + _US_STATES + r")\s+(?:" + _PARTY_VERBS + r"|v\.?(?=\s)|vs\.?(?=\s))"
                          r"|\b(?!Washington\b)(" + _US_STATES + r")\s+" + _PARTY_VERBS + r"\b"
                          r"|\bWashington\s+State\s+" + _PARTY_VERBS + r"\b")
_AGENCIES = (("Federal Trade Commission", ("federal trade commission", " ftc ")),
             ("Securities and Exchange Commission", ("securities and exchange commission", " sec ")),
             ("Department of Justice", ("department of justice", " doj ")),
             ("European Commission", ("european commission",)),
             ("Consumer Financial Protection Bureau", ("consumer financial protection bureau", " cfpb ")))


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_ENFORCER_RECORD", "1").strip().casefold() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def enforcer(text: str) -> str:
    """The plaintiff or enforcer the story names: "Texas Attorney General Ken Paxton", "California Attorney
    General", "Federal Trade Commission"; "" when none is found."""
    raw = _clean(text)
    named = _AG_NAMED.search(raw)
    if named:
        state = named.group(1) or (_AG_STATE.search(raw).group(1) if _AG_STATE.search(raw) else "")
        return _clean(f"{state} Attorney General {named.group(2)}")
    state = _AG_STATE.search(raw)
    if state:
        return f"{state.group(1)} Attorney General"
    # v13.51.2 (bug found by the review session): "Texas sues OpenAI", "The State of Texas filed a petition" - a
    # state named as the suing party is its attorney general's case
    party = _STATE_PARTY.search(raw)
    if party:
        return f"{party.group(1) or party.group(2) or 'Washington'} Attorney General"
    folded = f" {raw.casefold()} "
    for name, words in _AGENCIES:
        if any(w in folded for w in words):
            return name
    return ""


def prompt(who: str, as_of: str) -> str:
    return (f"Using web search, list the most recent lawsuits or enforcement actions brought by {who} against large "
            f"technology companies, up to {MAX_ROWS}, as of {as_of or 'today'}, including ones still pending. One line "
            "per case, exactly:\nRESULT | defendant | claim or law relied on | YYYY-MM-DD filed | outcome: settled, "
            "judgment, dismissed or pending | money paid or ordered (or 'none') | non-money terms: product or design "
            "changes, monitors, approvals before launch (or 'none') | YYYY-MM-DD of the outcome (or 'pending')\n"
            "Only cases you can tie to a source. No other text.")


def _days(a: str, b: str) -> int | None:
    try:
        return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days
    except ValueError:
        return None


def parse(lines: Sequence[tuple[Sequence[str], Sequence[Mapping[str, str]]]], cutoff: str = "") -> list[dict[str, Any]]:
    rows = []
    for cells, sources in lines:
        cells = list(cells) + [""] * 8
        defendant, law, filed, outcome, money, terms, when = (_clean(c) for c in cells[:7])
        if not defendant or defendant.casefold() == "none":
            continue
        if cutoff and filed[:10] and filed[:10] > cutoff:      # a blind run never sees a later case
            continue
        if cutoff and when[:10] and when[:10] > cutoff:
            outcome, money, terms, when = "pending", "", "", "pending"
        rows.append({"defendant": defendant, "law": law, "filed": filed[:10], "outcome": outcome.casefold(),
                     "money": money, "terms": terms, "outcome_date": when[:10],
                     "days": _days(filed, when) if re.match(r"\d{4}-\d{2}-\d{2}", when) else None,
                     "source_url": _clean(_as_map(sources[0]).get("url")) if sources else "",
                     "source_title": _clean(_as_map(sources[0]).get("title")) if sources else ""})
    return rows   # v13.51.2: capped after newest_first, not here (the first 8 found were kept)


def _as_map(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Counted by code, never by the model: how many settled, median days to an outcome, how many carried
    product or design terms, how many put an approval before launch."""
    done = [r for r in rows if r.get("outcome") and "pending" not in r["outcome"]]
    settled = [r for r in rows if "settle" in (r.get("outcome") or "")]
    # v13.53 (run of 25 Dec: Bonta "median 0 days"): a case filed and settled the same day was filed together with
    # its settlement - no litigation happened - so it is counted apart and kept out of the time to an outcome
    same_day = [r for r in done if r.get("days") == 0]
    days = [r["days"] for r in done if isinstance(r.get("days"), int) and r["days"] > 0]
    def has(r, words):
        # v13.51.2 (bug found by the review session): whole words only - "age" matched "payment management" and
        # "usage data", so cases with no product terms were counted as product limits
        t = (r.get("terms") or "").casefold()
        return t not in {"", "none", "not reported"} and any(
            re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", t) for w in words)
    return {"cases": len(rows), "resolved": len(done), "settled": len(settled), "filed_with_settlement": len(same_day),
            "pending": len(rows) - len(done), "median_days_to_outcome": int(median(days)) if days else None,
            "with_product_terms": sum(1 for r in done if has(r, (
                "limit", "limits", "limited", "change", "changes", "design", "default", "defaults", "block",
                "blocked", "blocks", "verify", "verification", "age verification", "age assurance", "age gate",
                "feature", "features", "delete", "deletion", "stop", "ban", "banned", "restrict", "restriction",
                "restrictions", "time limit", "parental"))),
            "with_launch_approval": sum(1 for r in done if has(r, ("approval before", "pre-release", "pre-launch",
                                                                    "before launch", "before release",
                                                                    "before releasing", "evaluator")))}


def block(who: str, rows: Sequence[Mapping[str, Any]]) -> str:
    if not rows:
        return ""
    s = summary(rows)
    head = (f"ENFORCER'S TRACK RECORD - how {who}'s recent cases against large companies ended (reported; the base "
            f"rate for this case - start from it and argue any deviation). UNCHECKED: these rows were read from "
            f"search results, not from the court records - attribute every figure (\"reported\"), never state one as "
            f"fact, and leave out any figure that looks implausible:")
    lines = [f"- {r['defendant']} ({r['law'][:80]}), filed {r['filed'] or '?'}: {r['outcome'] or '?'}"
             + (f" on {r['outcome_date']}" if r.get("outcome_date") and r["outcome_date"] != "pending" else "")
             + (" (filed together with its settlement - no litigation)" if r.get("days") == 0
                else f", after {r['days']} days" if isinstance(r.get("days"), int) else "")
             + (f"; money: {r['money'][:80]}" if r.get("money") and r["money"].casefold() != "none" else "")
             + (f"; terms: {r['terms'][:160]}" if r.get("terms") and r["terms"].casefold() != "none" else "")
             for r in rows]
    # v13.50 review: the case library will not state a base rate from fewer than 5 cases (case_library MIN_N); here a
    # smaller sample is still shown - it is this plaintiff's own record - but labelled as weak
    small = (f"SMALL SAMPLE ({s['resolved']} resolved) - a weak base rate, say so if you use it. "
             if s["resolved"] < 5 else "")
    counted = (small + f"COUNTED BY CODE: {s['settled']} of {s['resolved']} resolved cases settled; {s['pending']} pending"
               + (f"; {s['filed_with_settlement']} filed together with a settlement (no litigation)"
                  if s["filed_with_settlement"] else "")
               + (f"; median {s['median_days_to_outcome']} days from filing to outcome in litigated cases"
                  if s["median_days_to_outcome"] else "")
               + f"; {s['with_product_terms']} resolved with product or design terms; "
               f"{s['with_launch_approval']} with an approval before launch.")
    return "\n".join([head] + lines + [counted])


def records(who: str, rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        text = (f"ENFORCER RECORD: {who} v. {r['defendant']} ({r['law']}), filed {r['filed']}: {r['outcome']}"
                + (f" on {r['outcome_date']}" if r.get("outcome_date") else "")
                + (f"; money: {r['money']}" if r.get("money") else "") + (f"; terms: {r['terms']}" if r.get("terms") else "")
                + " (reported)")
        ident = hashlib.sha1(text.encode("utf-8")).hexdigest()[:16].upper()
        out.append({"evidence_id": f"EVID-ENFORCER-{ident}", "source_id": "enforcer_record", "event_id": "",
                    "text": text, "source_excerpt": text, "claim": text, "source_url": r.get("source_url", ""),
                    "source_title": r.get("source_title", ""), "gap_type": "base_rate",
                    "analytical_context_only": True, "direct_event_evidence": False, "admission_status": "admitted",
                    "claim_status": "reported_claim"})
    return out


def lookup(text: str, answer: Callable[[str], Mapping[str, Any]] | None, as_of: str = "",
           cutoff: str = "") -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """(enforcer, rows, receipt). Never raises."""
    who = enforcer(text)
    receipt: dict[str, Any] = {"version": VERSION, "enforcer": who, "looked_up": 0, "rows": 0}
    if not who:
        receipt["skipped"] = "no enforcer named"
        return "", [], receipt
    if answer is None:
        receipt["skipped"] = "no grounded search"
        return who, [], receipt
    saved = (_load_cache().get(who) or {})
    today = (as_of or date.today().isoformat())[:10]
    age = _days(_clean(saved.get("looked_up")), today) if saved.get("looked_up") else None
    if saved.get("rows") and age is not None and 0 <= age <= STALE_DAYS:   # v13.51: reuse, no search
        rows = newest_first(_as_of_cut(saved["rows"], cutoff))[:MAX_ROWS]
        receipt.update(rows=len(rows), reused_from=saved.get("looked_up"), **summary(rows))
        return who, rows, receipt
    from services import legal_context
    receipt["looked_up"] = 1
    try:
        reply = answer(prompt(who, as_of))
        receipt["searched"] = bool((reply or {}).get("links"))   # v13.52: visible when the search never ran
        found = parse(legal_context._grounded_lines(reply, "RESULT"))
    except Exception as error:
        receipt["failed"] = type(error).__name__
        found = []
    if found and not cutoff:   # a blind run never writes what it may not see into the shared record
        _save_cache(who, found, today)
    merged = {(_clean(r.get("defendant")).casefold(), _clean(r.get("filed"))[:7]): r
              for r in list(saved.get("rows") or []) + found}
    rows = newest_first(_as_of_cut(list(merged.values()), cutoff))[:MAX_ROWS]
    receipt["rows"] = len(rows)
    receipt.update(summary(rows))
    return who, rows, receipt
