"""Base rates and durations for every story type (v13.42, 7 Dec 2026).

Source: research report "Data Sources to Bring AI Event Intelligence to Expert Quality: Precedent Datasets,
Early-Access Feeds, and Two Data Gaps" (7 Dec 2026). Its first recommendation: computed durations and survival
odds - "proposal-to-final took a median of X months; OIRA review took Y days", plus how often agencies win in
court - which expert commentary rarely quantifies. And: every base rate printed as "n of N, median, range,
source"; fewer than 5 cases is not a base rate; a regime change gets a warning.
(services/base_rates.py, v13.29, is a different list: procedural base rates for the forecast judges.)

Records (EVID-BASERATE-..., context for the writer and the gap probes; never a primary document):
1. Published base rates, each with its source, period, N and the date it became public (so blind runs at an
   earlier as-of date do not see it): HSR annual reports, EC and CMA merger statistics, NYU Policy Integrity's
   major-rule litigation record, LBNL "Queued Up", Jay Ritter's IPO tables, NAAG - figures as the report gives them.
2. Computed by code from the Federal Register API (keyless): for the agency of the story's rule, days from the
   proposed rule to the final rule with the same RIN (median, range, N), final rules of the ten years before as-of.
3. OIRA (reginfo.gov XML, public domain): whether the story's rule is under OIRA review now and since when, and how
   long recently completed reviews took. v13.42.1: the Unified Agenda timetable for the RIN, how often its projected
   date slipped across editions, and first listing to proposed rule.
4. Past cases with outcomes (services/precedent_table.py), Entity List history (services/entity_list_history.py),
   capacity checks (services/capacity_check.py), price and release cadence (services/price_history.py).
No Gemini calls. Network answers are cached (Federal Register 7 days, others 1 day). Off with
EVENT_INTELLIGENCE_BASE_RATES=0.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import statistics
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import quote, quote_plus

VERSION = "story-base-rates-v2"   # v13.42.1: Unified Agenda timetable and slip per RIN
MIN_N = 5   # report: "block any forecast where N < 5" - here a base rate under 5 cases is not given as one
OIRA_UNDER_REVIEW = "https://www.reginfo.gov/public/do/XMLViewFileAction?f=EO_RULES_UNDER_REVIEW.xml"
OIRA_COMPLETED_30 = "https://www.reginfo.gov/public/do/XMLViewFileAction?f=EO_RULE_COMPLETED_30_DAYS.xml"
OIRA_ALL_YEARS = "https://www.reginfo.gov/public/do/XMLViewFileAction?f=PREVIOUS_YEAR_EO_RULE_COMPLETED.zip"
FR_API = "https://www.federalregister.gov/api/v1/documents.json"
# v13.42.1: one rule's page in the Unified Agenda; pubId=YYYYMM picks an earlier agenda (04 spring, 10 fall)
AGENDA_RULE = "https://www.reginfo.gov/public/do/eAgendaViewRule?RIN={rin}"
AGENDA_RULE_AT = "https://www.reginfo.gov/public/do/eAgendaViewRule?pubId={pub}&RIN={rin}"

# Published base rates (report, Key Findings and Topic 1). public = first date the figure was public (blind runs).
PUBLISHED: tuple[dict[str, Any], ...] = (
    {"id": "HSR-FY2024-SECOND-REQUEST", "types": ("merger",), "keys": ("hsr", "second request", "merger", "acqui"),
     "text": "US merger review, FY2024 HSR report: 59 Second Requests among 2,031 reported transactions (3.0%), "
             "and 32 enforcement actions.", "n": 59, "of": 2031, "period": "FY2024 (Oct 2023 - Sep 2024)",
     "source": "FTC/DOJ Hart-Scott-Rodino Annual Report FY2024", "public": "2025-06-30",
     "regime": "The second Trump administration's enforcement posture differs from FY2024's."},
    {"id": "HSR-FY2024-EARLY-TERMINATION", "types": ("merger",), "keys": ("early termination", "hsr", "waiting period"),
     "text": "Early termination was granted in 3 of 858 requests in FY2024; FY2011-FY2020 about 79% of requests "
             "were granted each year (A&O Shearman on the HSR reports).", "n": 3, "of": 858, "period": "FY2024",
     "source": "FTC/DOJ HSR Annual Report FY2024; A&O Shearman analysis", "public": "2025-06-30",
     "regime": "Early termination was suspended from 2021 to February 2025, so FY2021-FY2024 rates do not describe today."},
    {"id": "HSR-FY2025-SECOND-REQUEST", "types": ("merger",), "keys": ("hsr", "second request", "merger"),
     "text": "FY2025 HSR report: 41 Second Requests, 32 of them on deals of $500 million or more.", "n": 41, "of": None,
     "period": "FY2025", "source": "FTC/DOJ HSR Annual Report FY2025", "public": "2026-06-30", "regime": ""},
    {"id": "EC-PHASE2", "types": ("merger",), "keys": ("european commission", "eu merger", "phase 2", "brussels", "dg comp"),
     "text": "EU merger control since 1990: 311 Phase 2 investigations opened among about 10,200 notifications "
             "(about 3%), and 33 prohibitions.", "n": 311, "of": 10200, "period": "1990 - Oct 2026",
     "source": "European Commission DG COMP merger statistics", "public": "2026-10-31", "regime": ""},
    {"id": "CMA-2025", "types": ("merger",), "keys": ("cma", "competition and markets authority", "uk merger"),
     "text": "UK CMA, 2025: 881 mergers considered, 39 Phase 1 investigations, 4 Phase 2, 1 blocked.", "n": 4, "of": 881,
     "period": "2025", "source": "CMA merger investigation outcomes (Open Government Licence)", "public": "2026-01-31",
     "regime": ""},
    {"id": "POLICY-INTEGRITY-MAJOR-RULES", "types": ("regulation", "export"),
     "keys": ("rule", "regulation", "lawsuit", "challenge", "court", "vacat"),
     "text": "Court challenges to major federal rules (2,321 major rules tracked since 1996): agencies win outright "
             "46% of the time on average; 32% for Biden-administration rules; 23% overall in the first Trump term, "
             "and 16% for its deregulatory actions.", "n": 13, "of": 79, "period": "1996 - 2026",
     "source": "NYU Institute for Policy Integrity, Tracking Major Rules", "public": "2026-06-30",
     "regime": "Win rates differ sharply by administration and by whether the rule deregulates."},
    {"id": "LBNL-QUEUE-WITHDRAWN", "types": ("earnings", "launch", "export"),
     "keys": ("data center", "data centre", "power", "grid", "gigawatt", " gw", "megawatt", "interconnection"),
     "text": "Of the generation capacity that entered US interconnection queues in 2000-2019, 77% was later withdrawn "
             "(LBNL 'Queued Up'); the queues exclude the data-centre loads themselves.", "n": None, "of": None,
     "period": "2000 - 2019 queue entries", "source": "Lawrence Berkeley National Laboratory, Queued Up (CC BY 4.0 data)",
     "public": "2025-12-31", "regime": ""},
    {"id": "RITTER-IPO", "types": ("earnings",), "keys": ("ipo", "initial public offering", "s-1", "listing", "first-day"),
     "text": "US IPOs 1980-2025: 9,343 offerings, mean first-day return 19.0%, median 7.0%; in 2025, 90 IPOs with a "
             "29.3% mean and 13.7% median first-day return and $13.11 billion left on the table.", "n": 9343, "of": None,
     "period": "1980 - 2025", "source": "Jay Ritter, Initial Public Offerings: Underpricing (University of Florida)",
     "public": "2025-12-24", "regime": ""},
    {"id": "NAAG-MULTISTATE", "types": ("lawsuit",), "keys": ("attorney general", "attorneys general", "multistate", "states sue"),
     "text": "Multistate attorney-general settlements run at about 25-35 a year since the early 1980s (NAAG database, "
             "which may not include every multistate matter; filing dates often missing).", "n": None, "of": None,
     "period": "early 1980s - 2026", "source": "NAAG Multistate Settlements Database", "public": "2026-06-30",
     "regime": ""},
)
# the 16% of the first Trump term's deregulatory actions is 13 of 79; "n"/"of" above carry that pair


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_BASE_RATES", "1").strip().casefold() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def record(kind: str, text: str, source: Mapping[str, Any], extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
    key = hashlib.sha1((kind + text).encode("utf-8")).hexdigest()[:14].upper()
    return dict({"evidence_id": f"EVID-BASERATE-{kind}-{key}", "source_id": "BASERATE", "event_id": "",
                 "evidence_type": "base_rate", "evidence_role": "context", "text": text, "claim": text,
                 "source_excerpt": text[:400], "source_url": source.get("url", ""),
                 "source_title": source.get("title", ""), "gap_type": "precedent", "analytical_context_only": True,
                 "direct_event_evidence": False, "admission_status": "admitted", "claim_status": "reported_claim",
                 "structured_payload": {"analytical_context_only": True, "retrieved_by": VERSION,
                                        "prohibited_uses": ["observed_event_count"]}}, **dict(extra or {}))


def summary(values: Sequence[float], unit: str = "days") -> str:
    """'median X days (range a-b), N = n' - or that there are too few cases."""
    values = sorted(v for v in values if v is not None)
    if len(values) < MIN_N:
        return f"too few cases for a base rate (N = {len(values)}; at least {MIN_N} needed)"
    return (f"median {statistics.median(values):,.0f} {unit} (range {values[0]:,.0f}-{values[-1]:,.0f}), "
            f"N = {len(values)}")


# ---------------------------------------------------------------- 1. published base rates
def published(story_type: str, text: str, as_of: str = "") -> list[dict[str, Any]]:
    low = " " + _clean(text).casefold() + " "
    out = []
    for rate in PUBLISHED:
        if story_type not in rate["types"] or not any(k in low for k in rate["keys"]):
            continue
        if as_of and rate["public"] > as_of[:10]:
            continue   # not yet public at the story's date (blind runs)
        line = (f"Base rate - {rate['text']} Period: {rate['period']}. Source: {rate['source']}."
                + (f" Regime warning: {rate['regime']}" if rate.get("regime") else ""))
        out.append(record("PUB", line, {"title": rate["source"]},
                          {"base_rate": {k: rate[k] for k in ("id", "n", "of", "period", "source")}}))
    return out


# ---------------------------------------------------------------- 2. rule durations from the Federal Register
def _fr_rows(agency: str, doc_type: str, start: str, end: str, get_json: Callable[..., Any]) -> list[Mapping[str, Any]]:
    params = [("conditions[agencies][]", agency), ("conditions[type][]", doc_type),
              ("conditions[publication_date][gte]", start), ("conditions[publication_date][lte]", end),
              ("fields[]", "regulation_id_numbers"), ("fields[]", "publication_date"), ("fields[]", "document_number"),
              ("per_page", "1000"), ("order", "oldest")]
    url = FR_API + "?" + "&".join(f"{quote(k, safe='[]')}={quote_plus(v)}" for k, v in params)
    out: list[Mapping[str, Any]] = []
    for _ in range(4):   # v13.42.3: large agencies publish over 1,000 rules in two years - follow the next pages
        data = get_json(url, None, 24 * 7, ("fr", 1.0)) or {}
        out += list(data.get("results") or [])
        url = _clean(data.get("next_page_url"))
        if not url:
            break
    return out


def _windows(end_d: date, years: int, step: int = 2) -> list[tuple[str, str]]:
    """Two-year windows keep each request under the Federal Register's 2,000-result paging cap (report, Topic 1)."""
    out = []
    for back in range(years, 0, -step):
        a = end_d - timedelta(days=365 * back)
        b = end_d - timedelta(days=365 * (back - step)) if back > step else end_d
        out.append((a.isoformat(), b.isoformat()))
    return out


def rule_durations(agency: str, as_of: str = "", get_json: Callable[..., Any] | None = None,
                   years: int = 10) -> dict[str, Any]:
    """Days from proposed rule to final rule with the same RIN, for one agency's final rules of the last `years`."""
    if get_json is None:
        from services.primary_sources import _get_json as get_json
    end = as_of[:10] or date.today().isoformat()
    end_d = datetime.fromisoformat(end).date()
    start_final = (end_d - timedelta(days=365 * years)).isoformat()
    finals = [r for a, b in _windows(end_d, years) for r in _fr_rows(agency, "RULE", a, b, get_json)]
    proposals = [r for a, b in _windows(end_d, years + 6) for r in _fr_rows(agency, "PRORULE", a, b, get_json)]
    first_proposed: dict[str, str] = {}
    for row in proposals:
        for rin in row.get("regulation_id_numbers") or []:
            d = _clean(row.get("publication_date"))
            if d and (rin not in first_proposed or d < first_proposed[rin]):
                first_proposed[rin] = d
    days = []
    for row in finals:
        d = _clean(row.get("publication_date"))
        if not d or d < start_final:
            continue
        for rin in row.get("regulation_id_numbers") or []:
            if rin in first_proposed and first_proposed[rin] < d:
                days.append((datetime.fromisoformat(d) - datetime.fromisoformat(first_proposed[rin])).days)
                break
    return {"agency": agency, "days": days, "summary": summary(days), "window": f"{start_final} to {end}"}


def duration_record(result: Mapping[str, Any]) -> dict[str, Any]:
    text = (f"Computed by code from the Federal Register: {result['agency']} final rules published {result['window']} "
            f"took {result['summary']} from the proposed rule with the same RIN.")
    return record("FRDUR", text, {"url": f"https://www.federalregister.gov/agencies/{result['agency']}",
                                  "title": "Federal Register API"},
                  {"rule_durations": {k: result[k] for k in ("agency", "summary", "window")}})


# ---------------------------------------------------------------- 3. OIRA review (reginfo.gov XML)
def _pick(fields: Mapping[str, str], *needles: str) -> str:
    if len(needles) == 1 and fields.get(needles[0]):   # exact tag first (e.g. RIN, not a tag that contains "RIN")
        return fields[needles[0]]
    for key, value in fields.items():
        if all(n in key for n in needles) and value:
            return value
    return ""


def _date(value: str) -> str:
    value = _clean(value)
    for fmt, cut in (("%Y-%m-%dT%H:%M:%S", 19), ("%Y-%m-%d", 10), ("%m/%d/%Y", 10)):
        try:
            return datetime.strptime(value[:cut], fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def oira_reviews(xml_text: str) -> list[dict[str, str]]:
    """Each review in an OIRA XML file: RIN, agency, stage, received and concluded dates. Element names are matched
    by their parts (RIN, AGENCY, RECEIVED, COMPLETED/CONCLUDED) so a renamed element does not break the parser."""
    out = []
    for element in ET.fromstring(xml_text).iter():
        fields = {child.tag.upper(): _clean(child.text) for child in element}
        rin = fields.get("RIN") or _pick(fields, "RIN")
        if not rin or len(fields) < 3:
            continue
        out.append({"rin": rin, "agency": _pick(fields, "AGENCY"), "title": _pick(fields, "TITLE")[:160],
                    "stage": _pick(fields, "STAGE"), "received": _date(_pick(fields, "RECEIVED")),
                    "concluded": _date(_pick(fields, "COMPLETED") or _pick(fields, "CONCLU")),
                    "decision": _pick(fields, "DECISION")})
    return out


def _get_bytes(url: str) -> bytes:
    from services import document_fetch
    hit = document_fetch.cached(url)
    if hit and hit.get("fetched_at", "")[:10] >= (date.today() - timedelta(days=30)).isoformat():
        return hit["body"]
    status, head, body, final = document_fetch._get(url, document_fetch.headers(pdf=False), retries=2,
                                                    max_bytes=120_000_000)
    if status >= 400:
        raise LookupError(f"HTTP {status}")
    document_fetch.store(url, body, str(head.get("content-type") or ""), final, "direct")
    return body


def oira_records(rins: Sequence[str], agency_hint: str, as_of: str = "",
                 get_text: Callable[[str], str] | None = None,
                 get_bytes: Callable[[str], bytes] | None = _get_bytes) -> list[dict[str, Any]]:
    if get_text is None:
        from services.primary_sources import _get_text as get_text
    out = []
    today = as_of[:10] or date.today().isoformat()
    if not as_of and rins:   # the under-review list is today's; a blind run at an earlier date cannot use it
        pending = {r["rin"]: r for r in oira_reviews(get_text(OIRA_UNDER_REVIEW))}
        for rin in rins:
            row = pending.get(rin)
            if row and row["received"]:
                days = (datetime.fromisoformat(today) - datetime.fromisoformat(row["received"])).days
                out.append(record("OIRA", (f"RIN {rin} ({row['title']}) is under OIRA review now: received "
                                           f"{row['received']}, {days} days so far, stage {row['stage'] or 'not stated'} "
                                           "(reginfo.gov, updated daily)."),
                                  {"url": "https://www.reginfo.gov/public/do/eoPackageMain", "title": "reginfo.gov"}))
    completed: list[dict[str, str]] = []
    try:
        completed = oira_reviews(get_text(OIRA_COMPLETED_30))
    except Exception:
        pass
    if get_bytes is not None:
        try:   # all years of completed reviews (a zip of yearly XML files), refreshed monthly
            archive = zipfile.ZipFile(io.BytesIO(get_bytes(OIRA_ALL_YEARS)))
            for name in sorted(n for n in archive.namelist() if n.lower().endswith(".xml"))[-6:]:
                completed += oira_reviews(archive.read(name).decode("utf-8", errors="replace"))
        except Exception:
            pass
    hint = _clean(agency_hint).casefold()
    hint_words = [w for w in hint.replace("-", " ").split() if len(w) > 3 and w not in {"department", "bureau", "office"}]
    days = [(datetime.fromisoformat(r["concluded"]) - datetime.fromisoformat(r["received"])).days for r in completed
            if r["received"] and r["concluded"] and r["concluded"] <= today
            and (not hint_words or any(w in r["agency"].casefold() for w in hint_words))]
    if days:
        out.append(record("OIRA", (f"Computed by code from OIRA's review files: reviews"
                                   + (f" matching '{agency_hint}'" if hint_words else "") + f" took {summary(days)} from "
                                   "receipt to conclusion."),
                          {"url": "https://www.reginfo.gov/public/do/XMLReportList", "title": "reginfo.gov XML reports"}))
    return out


# ---------------------------------------------------------------- 3b. Unified Agenda (v13.42.1)
# Report, Topic 1: the agency's own timetable for a RIN in each semi-annual Unified Agenda, and how often its
# projected date has moved ("slip"); plus the time from the rule's first agenda listing to its proposed rule.
# Page layout (checked 7 Dec 2026 on RIN 1076-AF67): a "Timetable" table of Action / Date / FR Cite, where a
# projected date has day 00 (e.g. 06/00/2025), and a list "This rule has been published in the following Unified
# Agenda(s): Spring 2025 Fall 2024 ...". Parsed by pattern, so a changed layout gives no record, not a wrong one.
_TAG = re.compile(r"<[^>]+>")
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.I | re.S)
_CELL = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.I | re.S)
_MDY = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")
_AGENDA = re.compile(r"\b(Spring|Fall)\s+(\d{4})\b")


def _strip(html_text: str) -> str:
    return _clean(_TAG.sub(" ", html_text or "").replace("&nbsp;", " ").replace("&amp;", "&"))


def agenda_timetable(html_text: str) -> list[dict[str, Any]]:
    """Rows of the Timetable table: action, date (YYYY-MM-DD, or YYYY-MM for a projected month), projected, FR cite."""
    html_text = html_text or ""
    low = html_text.casefold()
    # only the Timetable table: the legal-deadline table also carries dates. Start at the last "timetable" mention
    # that is followed by parseable rows (an earlier mention may be a menu or a script).
    starts = [i for i in range(len(low)) if low.startswith("timetable", i)]
    for at in reversed(starts):
        rows = _timetable_rows(html_text[at:])
        if rows:
            return rows
    return []


def _timetable_rows(html_text: str) -> list[dict[str, Any]]:
    out = []
    for row in _ROW.findall(html_text):
        cells = [_strip(c) for c in _CELL.findall(row)]
        if len(cells) < 2 or not cells[0] or cells[0].casefold() == "action":
            continue
        found = next(((i, m) for i, c in enumerate(cells[1:], 1) for m in [_MDY.search(c)] if m), None)
        if found:
            i, m = found
            month, day, year = m.groups()
            projected = day == "00"
            when = f"{year}-{month}" if projected else f"{year}-{month}-{day}"
        elif any("to be determined" in c.casefold() for c in cells[1:]):
            i, when, projected = 1, "", True
        else:
            continue
        cite = next((c for c in cells[i + 1:] if c), "")
        out.append({"action": cells[0][:80], "date": when, "projected": projected, "cite": cite[:40]})
    return out


def agenda_editions(html_text: str) -> list[str]:
    """pubIds (YYYYMM) of the agendas that listed the rule, oldest first."""
    text = _strip(html_text)
    at = text.casefold().find("published in the following unified agenda")
    part = text[at:at + 600] if at >= 0 else ""   # the list only, not later links that name other editions
    pubs = {f"{y}{'04' if s == 'Spring' else '10'}" for s, y in _AGENDA.findall(part)}
    return sorted(pubs)


def agenda_stage(html_text: str) -> str:
    m = re.search(r"Agenda Stage of Rulemaking:?\s*([A-Za-z ]+?Stage|Completed Actions|Long-Term Actions)",
                  _strip(html_text), re.I)
    return m.group(1).strip() if m else ""


def _edition_public(pub: str) -> str:
    """Conservative date an edition was public: spring agendas by 30 Sep, fall agendas by 31 Jan the next year."""
    year, month = int(pub[:4]), pub[4:]
    return f"{year}-09-30" if month == "04" else f"{year + 1}-01-31"


def _edition_name(pub: str) -> str:
    return ("Spring " if pub.endswith("04") else "Fall ") + pub[:4]


def _cached_text(url: str, days: int = 7) -> str:
    from services import document_fetch
    hit = document_fetch.cached(url)
    if hit and hit.get("fetched_at", "")[:10] >= (date.today() - timedelta(days=days)).isoformat():
        return hit["body"].decode("utf-8", errors="replace")
    document_fetch._pause("reginfo", 1.0)
    status, head, body, final = document_fetch._get(url, document_fetch.headers(pdf=False), retries=2)
    if status >= 400:
        raise LookupError(f"HTTP {status}")
    document_fetch.store(url, body, str(head.get("content-type") or "text/html"), final, "direct")
    return body.decode("utf-8", errors="replace")


def _target(rows: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    """The next step the agenda projects: the final rule, else the proposed rule, else the first projected row."""
    projected = [r for r in rows if r["projected"]]
    for word in ("final rule", "final action", "nprm", "proposed rule"):
        hit = next((r for r in projected if word in r["action"].casefold()), None)
        if hit:
            return hit
    return projected[0] if projected else None


def unified_agenda(rin: str, as_of: str = "", get_text: Callable[[str], str] | None = None,
                   max_editions: int = 4) -> dict[str, Any]:
    """Timetable, projected-date slip across editions, and first listing to proposed rule, for one RIN."""
    get_text = get_text or _cached_text
    current = get_text(AGENDA_RULE.format(rin=quote(rin)))
    editions = agenda_editions(current)
    if as_of:   # blind runs: only editions public by the as-of date
        editions = [p for p in editions if _edition_public(p) <= as_of[:10]]
    if not editions:
        return {"rin": rin, "editions": [], "timetable": [], "slips": [], "listing_to_nprm": None, "stage": ""}
    pages = {editions[-1]: current if not as_of else get_text(AGENDA_RULE_AT.format(pub=editions[-1], rin=quote(rin)))}
    for pub in editions[-max_editions:-1]:
        try:
            pages[pub] = get_text(AGENDA_RULE_AT.format(pub=pub, rin=quote(rin)))
        except Exception:
            continue
    latest = agenda_timetable(pages[editions[-1]])
    slips = []
    for pub in sorted(pages):
        target = _target(agenda_timetable(pages[pub]))
        if target and target["date"]:
            slips.append({"edition": pub, "action": target["action"], "date": target["date"]})
    if slips:   # compare the same step only (an older edition may project the proposal, a newer one the final rule)
        step = slips[-1]["action"].casefold()
        slips = [s for s in slips if s["action"].casefold() == step]
    def _is_proposal(action: str) -> bool:   # an NPRM, not an ANPRM (advance notice) and not a comment period
        low = action.casefold()
        return (("nprm" in low or "proposed rule" in low) and "anprm" not in low and "advance" not in low
                and "comment" not in low)

    nprm = next((r for r in latest if not r["projected"] and r["date"] and _is_proposal(r["action"])), None)
    listing_to_nprm = None
    if nprm:
        first_listed = editions[0]
        start = f"{first_listed[:4]}-{first_listed[4:]}-01"
        days = (datetime.fromisoformat(nprm["date"]) - datetime.fromisoformat(start)).days
        listing_to_nprm = None if days < 0 else {"first_edition": first_listed, "nprm": nprm["date"], "days": days,
                           "note": "first listing seen on this page; the rule may have been listed earlier"}
    return {"rin": rin, "editions": editions, "timetable": latest, "slips": slips,
            "listing_to_nprm": listing_to_nprm, "stage": agenda_stage(pages[editions[-1]])}


def _months_between(a: str, b: str) -> int:
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])


def agenda_records(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    rin = result["rin"]
    if not result.get("editions"):
        return []
    parts = []
    if result.get("stage"):
        parts.append(f"stage: {result['stage']}")
    rows = [r for r in result.get("timetable") or [] if r["date"] or r["projected"]]
    if rows:
        parts.append("timetable: " + "; ".join(
            f"{r['action']} {r['date'] or 'to be determined'}" + (" (projected)" if r["projected"] else "")
            + (f" {r['cite']}" if r["cite"] else "") for r in rows[:6]))
    slips = result.get("slips") or []
    if len(slips) >= 2:
        moves = sum(1 for a, b in zip(slips, slips[1:]) if b["date"][:7] > a["date"][:7])
        total = _months_between(slips[0]["date"][:7], slips[-1]["date"][:7])
        parts.append(f"projected {slips[-1]['action']} date across {len(slips)} agendas: "
                     + ", ".join(f"{_edition_name(s['edition'])} {s['date'][:7]}" for s in slips)
                     + f" - moved later {moves} time(s), {total:+d} months in all")
    ltn = result.get("listing_to_nprm")
    if ltn:
        parts.append(f"first agenda listing seen ({_edition_name(ltn['first_edition'])}) to proposed rule "
                     f"({ltn['nprm']}): about {ltn['days']} days ({ltn['note']})")
    if not parts:
        return []
    text = (f"Unified Agenda for RIN {rin} (the agency's own semi-annual plan, reginfo.gov; projected dates are the "
            f"agency's, not a forecast): " + " || ".join(parts) + ".")
    return [record("AGENDA", text, {"url": AGENDA_RULE.format(rin=rin), "title": "reginfo.gov Unified Agenda"},
                   {"unified_agenda": {"rin": rin, "editions": result["editions"], "slips": slips}})]


# ---------------------------------------------------------------- the stage
def prompt_block(records: Sequence[Mapping[str, Any]]) -> str:
    if not records:
        return ""
    return ("BASE RATES AND DURATIONS (how often and how fast this kind of thing happened before - published figures "
            "and figures computed by code; cite the BASERATE id and give n of N; a line marked 'too few cases' is "
            "not a base rate; say so when a regime warning applies):\n"
            + "\n".join(f"- [{r['evidence_id']}] {r['text']}" for r in records))


def build(story_type: str, labels: Sequence[str], view: Mapping[str, Any], rows: Sequence[Mapping[str, Any]],
          as_of: str | None = None, get_json: Callable[..., Any] | None = None,
          get_text: Callable[[str], str] | None = None,
          agenda_get_text: Callable[[str], str] | None = None) -> dict[str, Any]:
    """{"records", "block", "receipt"} - never raises."""
    receipt: dict[str, Any] = {"version": VERSION, "story_type": story_type, "published": 0, "computed": 0, "failed": []}
    if as_of is None:
        try:
            from services import blind_mode
            as_of = blind_mode.as_of() if blind_mode.on() else ""
        except Exception:
            as_of = ""
    text = " ".join(list(labels) + [_clean(r.get("text"))[:300] for r in rows[:20] if isinstance(r, Mapping)])
    records = published(story_type, text, as_of)
    receipt["published"] = len(records)
    parts: list[tuple[str, Callable[[], list[dict[str, Any]]]]] = []
    from services import precedent_table, entity_list_history, capacity_check, price_history
    parts.append(("precedents", lambda: precedent_table.records(story_type, text, view, as_of)))
    if story_type in {"regulation", "export"}:
        agencies, rins = [], []
        for r in view.get("primary") or []:
            meta = r.get("document_meta") or {} if isinstance(r, Mapping) else {}
            for a in meta.get("agencies") or []:
                slug = _clean(a.get("slug") if isinstance(a, Mapping) else a)
                if slug and slug not in agencies:
                    agencies.append(slug)
            rins += [x for x in meta.get("regulation_id_numbers") or [] if x not in rins]
        if story_type == "export" and "industry-and-security-bureau" not in agencies:
            agencies.append("industry-and-security-bureau")
        for agency in agencies[:2]:
            parts.append((f"fr_durations_{agency}", lambda agency=agency: [duration_record(rule_durations(agency, as_of, get_json))]))
        parts.append(("oira", lambda: oira_records(rins[:4], agencies[0] if agencies else "", as_of, get_text)))
        for rin in rins[:2]:   # v13.42.1: the agency's timetable and its slip
            parts.append((f"agenda_{rin}", lambda rin=rin: agenda_records(unified_agenda(rin, as_of, agenda_get_text))))
    parts.append(("entity_list", lambda: entity_list_history.records(story_type, text, view, as_of)))
    parts.append(("capacity", lambda: capacity_check.records(story_type, text, view, as_of)))
    parts.append(("prices", lambda: price_history.records(story_type, text, view, as_of)))
    for name, part in parts:
        try:
            got = part()
            records += got
            receipt["computed"] += len(got)
        except Exception as error:
            receipt["failed"].append(f"{name}:" + (str(error)[:60] or type(error).__name__))
    receipt["records"] = len(records)
    if precedent_table.SKIPPED:   # review of v13.42.7: library cases skipped as malformed are shown in the receipt
        receipt["precedent_cases_skipped"] = dict(precedent_table.SKIPPED)
    return {"records": records, "block": prompt_block(records), "receipt": receipt}
