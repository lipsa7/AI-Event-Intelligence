"""Each story type's own primary document, read and quote-checked like a court filing (v13.39, 7 Dec 2026).

Research report of 7 Dec 2026 (services/story_types.py): one swap per type turns the lawsuit pipeline into a
regulation, merger, export-control, launch or earnings pipeline - the type's free primary document instead of
the court filing. What this module fetches, and the access limits it keeps (all from the report):

* Federal Register API (federalregister.gov/api/v1/documents.json) - no key, "be reasonable"; JSON gives the
  document number, type, publication date, effective date, comment-close date, CFR references and a plain-text
  copy. Regulations, mergers (DOJ settlements, FTC notices), export controls (BIS rules).
* eCFR versioner API - no key; the codified text on two dates, so the code can list which sections an
  amendment changed and which it left as they were (the report's "what didn't move" diff, mechanism M9).
* EUR-Lex - the act's text by CELEX number, through the v13.38 fallback chain (cache, Wayback, Jina).
* SEC EDGAR - no key, but a User-Agent with a contact email is required and the fair-access rule caps a user
  at 10 requests a second across all machines (over it: about a 10-minute block). Set SEC_USER_AGENT in .env,
  e.g. "Your Name your@email"; without it EDGAR is skipped and the receipt says so. Filings (10-K, 10-Q, 8-K,
  S-1) and XBRL company facts (lease liabilities, remaining performance obligations, debt, revenue).
* Consolidated Screening List bulk file (data.trade.gov, about 34 MB, rebuilt hourly) - downloaded at most once
  a day; the search API is avoided (429s reported after about 17 calls in 2 seconds).
* arXiv (technical reports) and the Hugging Face Hub API (model cards; anonymous limit 500 calls per 5 minutes).
Price pages and system cards have no API: a link to one in the story's records is fetched, stored with its hash
and date like any filing.

Every document goes through one extraction call; an item is kept only if its quote is found in the document
(as for filings). Kept items become Tier-1 records (EVID-PRIMARY-...). XBRL facts and eCFR diffs are computed by
code, not by a model. Off with EVENT_INTELLIGENCE_PRIMARY_SOURCES=0; any failure returns no records.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import quote, quote_plus

from services import filings

VERSION = "primary-sources-v3"   # v13.39.1
MAX_DOCUMENTS = 3
MAX_ITEMS = 12
EXCERPT_CHARS = 90_000
FR_API = "https://www.federalregister.gov/api/v1/documents.json"
FR_FIELDS = ("document_number", "title", "type", "publication_date", "effective_on", "comments_close_on",
             "html_url", "raw_text_url", "citation", "docket_ids", "cfr_references", "agencies", "abstract",
             "regulation_id_numbers")   # v13.42: RINs link a rule to its proposal and its OIRA review
FR_AGENCIES = {"export": ("industry-and-security-bureau",),
               "merger": ("justice-department", "federal-trade-commission")}
FR_TYPES = {"regulation": ("RULE", "PRORULE", "PRESDOCU", "NOTICE"), "export": ("RULE", "NOTICE"),
            "merger": ("NOTICE", "RULE")}
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
SEC_GAP = 0.15                    # well under 10 requests a second
CSL_URL = "https://data.trade.gov/downloadable_consolidated_screening_list/v1/consolidated.json"
ARXIV_API = "http://export.arxiv.org/api/query"
HF_API = "https://huggingface.co/api/models"
CELEX = re.compile(r"\b(3\d{4}[LRDQ]\d{4})\b")
KNOWN_CELEX = {"ai act": "32024R1689", "artificial intelligence act": "32024R1689",
               "digital services act": "32022R2065", "digital markets act": "32022R1925",
               "gdpr": "32016R0679", "general data protection regulation": "32016R0679"}
CFR_CITE = re.compile(r"\b(\d{1,2})\s*C\.?\s?F\.?\s?R\.?\s*(?:[Pp]arts?\s*)?(\d{1,4})(?:\.(\d+[a-z]?))?")
MODEL_NAME = re.compile(r"\b([A-Z][A-Za-z]+(?:[- ][A-Z][A-Za-z]+)?[- ]?\d+(?:\.\d+)?(?:[- ][A-Za-z]+)?)\b")

# XBRL concepts the money moves need (report, M2 off-balance obligations, M3 concentration, M1 decomposition)
XBRL_CONCEPTS = (
    "RevenueRemainingPerformanceObligation", "OperatingLeaseLiability", "FinanceLeaseLiability",
    "LesseeOperatingLeaseLiabilityPaymentsDue", "FinanceLeaseLiabilityPaymentsDue", "LongTermDebt",
    "LongTermDebtNoncurrent", "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
    "PaymentsToAcquirePropertyPlantAndEquipment", "GuaranteeObligationsMaximumExposure",
    "UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount", "CashAndCashEquivalentsAtCarryingValue")
FOCUS_WORDS = ("not yet commenced", "have not commenced", "residual value guarantee", "variable interest",
               "guarantee", "remaining performance obligation", "concentration", "% of our revenue",
               "percent of our revenue", "major customer", "purchase commitments", "purchase obligations",
               "non-gaap", "capital expenditures", "finance lease", "lease commitments", "backlog")

KINDS: dict[str, tuple[str, ...]] = {
    "regulation": ("obligation", "date", "unchanged", "authority", "dependency", "exception"),
    "merger": ("term", "threshold", "remedy", "review_step", "authority", "number"),
    "export": ("control", "entity", "condition", "date", "suspension", "authority", "exception"),
    "launch": ("price", "benchmark", "cost", "term", "date", "limitation"),
    "earnings": ("number", "commitment", "guarantee", "concentration", "definition", "risk"),
}
KIND_HELP = {
    "obligation": "a duty: WHO must do WHAT by WHEN",
    "date": "an effective, application, comment-close or suspension date",
    "unchanged": "what an amending or delaying text expressly leaves in force or on its original date",
    "authority": "the legal basis or instrument the action relies on (statute, order, grant condition)",
    "dependency": "a standard, authority or guidance the duties depend on that does not exist yet",
    "exception": "an exemption or carve-out",
    "term": "a deal or licence term (price, exclusivity, duration, who may license)",
    "threshold": "a filing threshold or waiting period",
    "remedy": "a divestiture, behavioural commitment or condition of a settlement",
    "review_step": "a step of the review (filing, early termination, second request, comment period, ruling)",
    "number": "a figure, with exactly what it measures and what it leaves out",
    "control": "an item, ECCN or technology controlled, and the licence policy",
    "entity": "a named party added, removed or covered",
    "condition": "a condition attached to a licence or approval (a payment, a reporting duty)",
    "suspension": "a suspension or pause, and when it ends",
    "price": "a price, with its unit (e.g. per million tokens)",
    "benchmark": "a benchmark score and what it was measured on",
    "cost": "a cost figure, with exactly what it covers and what it leaves out",
    "limitation": "a stated limitation or restriction of use",
    "commitment": "a commitment not yet on the balance sheet (leases not yet commenced, purchase obligations)",
    "guarantee": "a guarantee or maximum exposure (residual value, debt of a vehicle)",
    "concentration": "a customer or supplier's share of revenue, backlog or purchases",
    "definition": "how a reported metric is defined (e.g. capex including finance-lease additions)",
    "risk": "a disclosed risk tied to a counterparty, a term or a date",
}


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_PRIMARY_SOURCES", "1").strip().casefold() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _as_of() -> str:
    try:
        from services import blind_mode
        return blind_mode.as_of() if blind_mode.on() else ""
    except Exception:
        return ""


# ---------------------------------------------------------------- HTTP with a day-long cache for API answers
def _api_cache() -> Path:
    from services import document_fetch
    return document_fetch.cache_dir() / "api"


def _get_json(url: str, headers: Mapping[str, str] | None = None, max_age_hours: float = 24.0,
              pause: tuple[str, float] = ("api", 0.5), max_bytes: int = 25_000_000) -> Any:
    from services import document_fetch
    path = _api_cache() / (hashlib.sha256(url.encode("utf-8")).hexdigest()[:32] + ".json")
    if path.exists() and time.time() - path.stat().st_mtime < max_age_hours * 3600:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    document_fetch._pause(*pause)
    status, _, body, _ = document_fetch._get(url, headers or document_fetch.headers(pdf=False), retries=2,
                                             max_bytes=max_bytes)
    if status >= 400:
        raise LookupError(f"HTTP {status}")
    data = json.loads(body.decode("utf-8"))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass
    return data


def _get_text(url: str, headers: Mapping[str, str] | None = None, pause: tuple[str, float] = ("api", 0.5)) -> str:
    from services import document_fetch
    document_fetch._pause(*pause)
    status, head, body, _ = document_fetch._get(url, headers or document_fetch.headers(pdf=False), retries=2)
    if status >= 400:
        raise LookupError(f"HTTP {status}")
    return body.decode("utf-8", errors="replace")


def sec_headers() -> dict[str, str] | None:
    agent = _clean(os.getenv("SEC_USER_AGENT"))
    if "@" not in agent:
        return None
    return {"User-Agent": agent, "Accept-Encoding": "gzip, deflate", "Accept": "application/json,text/html,*/*"}


# ---------------------------------------------------------------- finding the documents
def _story_terms(labels: Sequence[str], limit: int = 6) -> str:
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", " ".join(labels[:2]))
             if w.casefold() not in filings._STOP and w.casefold() not in {"will", "into", "new"}]
    return " ".join(list(dict.fromkeys(words))[:limit])


def federal_register(story_type: str, labels: Sequence[str], as_of: str = "",
                     get_json: Callable[..., Any] = _get_json) -> list[dict[str, Any]]:
    """Up to 3 Federal Register documents for the story, newest relevant first, published on or before as_of."""
    params = [("conditions[term]", _story_terms(labels)), ("order", "relevance"), ("per_page", "5")]
    params += [("fields[]", f) for f in FR_FIELDS]
    params += [("conditions[agencies][]", a) for a in FR_AGENCIES.get(story_type, ())]
    params += [("conditions[type][]", t) for t in FR_TYPES.get(story_type, ())]
    if as_of:
        params.append(("conditions[publication_date][lte]", as_of[:10]))
    url = FR_API + "?" + "&".join(f"{quote(k, safe='[]')}={quote_plus(v)}" for k, v in params)
    data = get_json(url)
    out = []
    for row in (data or {}).get("results") or []:
        if not row.get("raw_text_url") and not row.get("html_url"):
            continue
        out.append({"url": row.get("html_url") or row.get("raw_text_url"), "text_url": row.get("raw_text_url"),
                    "title": _clean(row.get("title"))[:200], "via_api": "federal_register",
                    "meta": {k: row.get(k) for k in FR_FIELDS if row.get(k) not in (None, "", [])}})
    return out[:3]


def celex_numbers(texts: Sequence[str]) -> list[str]:
    joined = " ".join(texts)
    found = CELEX.findall(joined)
    low = joined.casefold()
    found += [c for name, c in KNOWN_CELEX.items() if name in low]
    return list(dict.fromkeys(found))[:2]


def eurlex_doc(celex: str) -> dict[str, Any]:
    return {"url": f"https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:{celex}",
            "title": f"EUR-Lex CELEX {celex}", "via_api": "eurlex", "meta": {"celex": celex}}


def cfr_cites(texts: Sequence[str], fr_rows: Sequence[Mapping[str, Any]] = ()) -> list[tuple[str, str, str]]:
    out = [(m[0], m[1], m[2] or "") for t in texts for m in CFR_CITE.findall(t or "")]
    for row in fr_rows:
        for ref in (row.get("meta") or {}).get("cfr_references") or []:
            if isinstance(ref, Mapping) and ref.get("title") and ref.get("part"):
                out.append((str(ref["title"]), str(ref["part"]), ""))
    return list(dict.fromkeys(out))[:3]


def _ecfr_sections(xml_text: str) -> dict[str, str]:
    """{section number: plain text} from an eCFR XML part."""
    out: dict[str, str] = {}
    for match in re.finditer(r'<DIV8 N="([^"]+)"[^>]*>(.*?)</DIV8>', xml_text, re.S):
        out[match.group(1)] = _clean(re.sub(r"<[^>]+>", " ", match.group(2)))
    return out


def cfr_diff(title: str, part: str, before: str, after: str,
             get_text: Callable[[str], str] = _get_text) -> dict[str, Any]:
    """Which sections of a CFR part changed between two dates and which did not (computed by code)."""
    base = "https://www.ecfr.gov/api/versioner/v1/full/{d}/title-{t}.xml?part={p}"
    old = _ecfr_sections(get_text(base.format(d=before, t=title, p=part)))
    new = _ecfr_sections(get_text(base.format(d=after, t=title, p=part)))
    changed, unchanged, added, removed = [], [], [], []
    for number in sorted(set(old) | set(new)):
        if number not in old:
            added.append(number)
        elif number not in new:
            removed.append(number)
        elif old[number] == new[number]:
            unchanged.append(number)
        else:
            ratio = difflib.SequenceMatcher(None, old[number][:20000], new[number][:20000]).ratio()
            changed.append((number, round(ratio, 3)))
    return {"title": title, "part": part, "before": before, "after": after, "changed": changed,
            "unchanged": unchanged, "added": added, "removed": removed, "sections": len(set(old) | set(new))}


def ecfr_latest(title: str, get_json: Callable[..., Any] = _get_json) -> str:
    """The title's latest issue date: eCFR answers 404 for a later date (its titles.json gives the dates)."""
    data = get_json("https://www.ecfr.gov/api/versioner/v1/titles.json")
    for row in (data or {}).get("titles") or []:
        if str(row.get("number")) == str(title):
            return str(row.get("latest_issue_date") or "")[:10]
    return ""


# v13.39.1: "statute text lookup - version per type" (report's stage table): the CFR sections an expert reads for
# each kind of story, fetched as of the story's date. Section choice: the rules the report names (16 CFR 801.90
# avoidance; HSR waiting period, 16 CFR 803.10; EAR Entity List 744.11, foreign-direct-product rule 734.9,
# de minimis 734.4, General Prohibition 10 in 736.2, advanced-computing licence requirements 742.6).
TYPE_CFR: dict[str, tuple[tuple[re.Pattern[str], tuple[str, str, str]], ...]] = {
    "merger": ((re.compile(r"acqui-?hire|licen[cs]e[- ]and[- ]hire|non-exclusive licen|avoid|minority stake", re.I),
                ("16", "801", "801.90")),
               (re.compile(r"\bhsr\b|hart-scott|waiting period|premerger|early termination", re.I), ("16", "803", "803.10"))),
    "export": ((re.compile(r"entity list|affiliates rule", re.I), ("15", "744", "744.11")),
               (re.compile(r"foreign[- ]direct[- ]product|\bfdpr\b", re.I), ("15", "734", "734.9")),
               (re.compile(r"de minimis", re.I), ("15", "734", "734.4")),
               (re.compile(r"general prohibition 10|\bgp ?10\b", re.I), ("15", "736", "736.2")),
               (re.compile(r"3a090|4a090|advanced computing|ai chips?", re.I), ("15", "742", "742.6"))),
}


def cfr_section(title: str, part: str, section: str, on_date: str,
                get_text: Callable[[str], str] = _get_text) -> dict[str, Any] | None:
    url = (f"https://www.ecfr.gov/api/versioner/v1/full/{on_date}/title-{title}.xml?part={part}&section={section}")
    text = _clean(re.sub(r"<[^>]+>", " ", get_text(url)))
    if len(text) < 200:
        return None
    body = text[:1800] + (" [...]" if len(text) > 1800 else "")
    return _record("CFR", f"Text of {title} CFR {section} as in force on {on_date} (eCFR): {body}",
                   {"url": f"https://www.ecfr.gov/on/{on_date}/title-{title}/section-{section}",
                    "title": f"{title} CFR {section}"}, {"cfr_section": {"title": title, "part": part,
                                                                        "section": section, "date": on_date}})


def type_cfr_sections(story_type: str, texts: Sequence[str]) -> list[tuple[str, str, str]]:
    joined = " ".join(texts)
    return [cite for pattern, cite in TYPE_CFR.get(story_type, ()) if pattern.search(joined)][:3]


REGULATIONS_GOV = "https://api.regulations.gov/v4"


def docket_records(docket_ids: Sequence[str], get_json: Callable[..., Any] = _get_json) -> list[dict[str, Any]]:
    """regulations.gov API v4 (report A3: key required from api.data.gov; 1,000 GET an hour): the docket's title
    and how many public comments it has. Needs REGULATIONS_GOV_KEY in .env; otherwise skipped."""
    key = _clean(os.getenv("REGULATIONS_GOV_KEY"))
    if not key:
        raise PermissionError("set REGULATIONS_GOV_KEY to read dockets")
    out = []
    for docket in list(dict.fromkeys(docket_ids))[:2]:
        info = get_json(f"{REGULATIONS_GOV}/dockets/{quote(docket)}?api_key={key}", None, 24, ("regs", 1.0))
        comments = get_json(f"{REGULATIONS_GOV}/comments?filter[docketId]={quote(docket)}&page[size]=5&api_key={key}",
                            None, 24, ("regs", 1.0))
        attributes = ((info or {}).get("data") or {}).get("attributes") or {}
        total = ((comments or {}).get("meta") or {}).get("totalElements")
        text = (f"Docket {docket}: {_clean(attributes.get('title'))[:200]}"
                + (f"; {total} public comments on regulations.gov" if total is not None else "")
                + f" (fetched {date.today().isoformat()}).")
        out.append(_record("DOCKET", text, {"url": f"https://www.regulations.gov/docket/{docket}",
                                            "title": f"regulations.gov docket {docket}"}, {"docket": docket}))
    return out


# official pages with no API, read when the story's records link to them (report B3, C3: bis.gov guidance, MOFCOM
# notices, EC and CMA case pages, FTC and DOJ pages, congressional letters)
OFFICIAL_PAGE_DOMAINS = {"export": ("bis.gov", "bis.doc.gov", "mofcom.gov.cn", "trade.gov", "treasury.gov"),
                         "merger": ("ftc.gov", "justice.gov", "competition-cases.ec.europa.eu", "gov.uk",
                                    "senate.gov", "house.gov"),
                         "regulation": ("whitehouse.gov", "ec.europa.eu", "digital-strategy.ec.europa.eu"),
                         "launch": (), "earnings": ()}


def official_pages(story_type: str, rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    from urllib.parse import urlparse
    out = []
    for row in rows or []:
        url = _clean(row.get("url") or row.get("source_url")) if isinstance(row, Mapping) else ""
        host = urlparse(url).netloc.casefold().removeprefix("www.")
        if url.startswith("http") and any(host == d or host.endswith("." + d) for d in OFFICIAL_PAGE_DOMAINS.get(story_type, ())):
            if story_type == "merger" and host.endswith("gov.uk") and "/cma-cases" not in url:
                continue
            out.append({"url": url, "title": _clean(row.get("title") or row.get("source_title"))[:200],
                        "via_api": "official_page", "meta": {}})
    return out[:2]


def cfr_diff_record(diff: Mapping[str, Any]) -> dict[str, Any] | None:
    if not diff.get("sections") or not (diff["changed"] or diff["added"] or diff["removed"]):
        return None
    cite = f"{diff['title']} CFR part {diff['part']}"
    parts = [f"Codified text of {cite} compared by code between {diff['before']} and {diff['after']} (eCFR):"]
    if diff["changed"]:
        parts.append("changed sections: " + ", ".join(n for n, _ in diff["changed"][:15]) + ".")
    if diff["added"]:
        parts.append("added: " + ", ".join(diff["added"][:10]) + ".")
    if diff["removed"]:
        parts.append("removed: " + ", ".join(diff["removed"][:10]) + ".")
    parts.append(f"{len(diff['unchanged'])} of {diff['sections']} sections did not change"
                 + (" (e.g. " + ", ".join(diff["unchanged"][:8]) + ")" if diff["unchanged"] else "") + ".")
    text = " ".join(parts)
    url = f"https://www.ecfr.gov/compare/{diff['after']}/to/{diff['before']}/title-{diff['title']}/part-{diff['part']}"
    return _record("CFRDIFF", text, {"url": url, "title": "eCFR comparison " + cite}, {"cfr_diff": dict(diff)})


def edgar_companies(names: Sequence[str], get_json: Callable[..., Any] = _get_json) -> list[dict[str, Any]]:
    headers = sec_headers()
    if headers is None:
        raise PermissionError("set SEC_USER_AGENT (name and email) to use EDGAR")
    table = get_json(SEC_TICKERS, headers, 24 * 7, ("sec", SEC_GAP))
    rows = list(table.values()) if isinstance(table, Mapping) else list(table or [])
    out = []
    for name in names:
        key = name.casefold().strip()
        if len(key) < 3:
            continue
        for row in rows:
            title = _clean(row.get("title")).casefold()
            if title == key or title.startswith(key + " ") or _clean(row.get("ticker")).casefold() == key:
                out.append({"cik": int(row["cik_str"]), "name": row.get("title"), "ticker": row.get("ticker")})
                break
        if len(out) >= 2:
            break
    return out


def edgar_filings(cik: int, as_of: str = "", get_json: Callable[..., Any] = _get_json,
                  forms: Sequence[str] = ("10-K", "10-Q", "8-K", "S-1")) -> list[dict[str, Any]]:
    data = get_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", sec_headers(), 12, ("sec", SEC_GAP))
    recent = ((data or {}).get("filings") or {}).get("recent") or {}
    out, seen_forms = [], set()
    for i, form in enumerate(recent.get("form") or []):
        filed = (recent.get("filingDate") or [""])[i] if i < len(recent.get("filingDate") or []) else ""
        if form not in forms or (as_of and filed > as_of[:10]) or form in seen_forms:
            continue
        accession = recent["accessionNumber"][i]
        document = recent["primaryDocument"][i]
        if form == "8-K":   # v13.39.1: the press release is Exhibit 99.1, not the 8-K cover (report E3)
            try:
                index = get_json(f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/index.json",
                                 sec_headers(), 24 * 30, ("sec", SEC_GAP))
                names = [_clean(item.get("name")) for item in ((index or {}).get("directory") or {}).get("item") or []]
                exhibit = next((n for n in names if re.search(r"ex-?99", n, re.I) and n.lower().endswith((".htm", ".html", ".txt"))), "")
                document = exhibit or document
            except Exception:
                pass
        out.append({"url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{document}",
                    "title": f"{data.get('name', '')} {form} filed {filed}", "via_api": "edgar",
                    "meta": {"form": form, "filed": filed, "accession": accession, "cik": cik}})
        seen_forms.add(form)
        if len(out) >= 2:
            break
    return out


def xbrl_facts(cik: int, as_of: str = "", get_json: Callable[..., Any] = _get_json) -> list[dict[str, Any]]:
    """The latest value of each XBRL_CONCEPTS fact filed on or before as_of. v13.39.2: one small companyconcept call
    per concept instead of the whole companyfacts file (tens of MB for a large company, over the size limit);
    a concept the company does not report answers 404 and is skipped."""
    out = []
    for concept in XBRL_CONCEPTS:
        try:
            data = get_json(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/us-gaap/{concept}.json",
                            sec_headers(), 12, ("sec", SEC_GAP))
        except Exception:
            continue
        units = (data or {}).get("units") or {}
        for unit, rows in units.items():
            rows = [r for r in rows if r.get("form") in {"10-K", "10-Q", "S-1", "10-K/A"} and r.get("val") is not None
                    and (not as_of or str(r.get("filed", "")) <= as_of[:10])]
            if not rows:
                continue
            best = max(rows, key=lambda r: (str(r.get("end", "")), str(r.get("filed", ""))))
            out.append({"entity": data.get("entityName", ""), "concept": concept, "unit": unit, "value": best["val"],
                        "end": best.get("end"), "start": best.get("start"), "form": best.get("form"),
                        "filed": best.get("filed"), "accession": best.get("accn"), "cik": cik})
            break
    return out


def _fmt(value: float, unit: str) -> str:
    if unit == "USD" and abs(value) >= 1e9:
        return f"${value / 1e9:,.2f} billion"
    if unit == "USD" and abs(value) >= 1e6:
        return f"${value / 1e6:,.1f} million"
    return f"{value:,.0f} {unit}"


def xbrl_records(facts: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    recs = []
    by = {f["concept"]: f for f in facts}
    for fact in facts:
        period = (f"{fact['start']} to {fact['end']}" if fact.get("start") else f"at {fact.get('end')}")
        text = (f"{fact['entity']} reported {fact['concept']} = {_fmt(float(fact['value']), fact['unit'])} "
                f"({fact['value']} {fact['unit']}) {period}, in its {fact.get('form')} filed {fact.get('filed')} "
                f"(XBRL fact, accession {fact.get('accession')}).")
        url = f"https://data.sec.gov/api/xbrl/companyconcept/CIK{int(fact['cik']):010d}/us-gaap/{fact['concept']}.json"
        recs.append(_record("XBRL", text, {"url": url, "title": f"SEC XBRL {fact['concept']}"}, {"xbrl_fact": dict(fact)}))
    # code-computed comparisons the money moves use
    debt = by.get("LongTermDebt") or by.get("LongTermDebtNoncurrent")
    leases = [by[c] for c in ("OperatingLeaseLiability", "FinanceLeaseLiability") if c in by]
    if debt and leases and float(debt["value"]):
        total = sum(float(f["value"]) for f in leases)
        recs.append(_record("XBRL", (
            f"Computed by code from XBRL: lease liabilities on the balance sheet ({_fmt(total, 'USD')}) equal "
            f"{total / float(debt['value']):.0%} of long-term debt ({_fmt(float(debt['value']), 'USD')}), "
            f"{debt['entity']}, latest filings. Leases signed but not yet commenced are NOT in these figures; look "
            "for them in the lease note."), {"url": "", "title": "computed from SEC XBRL"}, {"computed": True}))
    revenue = by.get("Revenues") or by.get("RevenueFromContractWithCustomerExcludingAssessedTax")
    rpo = by.get("RevenueRemainingPerformanceObligation")
    if rpo and revenue and float(revenue["value"]):
        recs.append(_record("XBRL", (
            f"Computed by code from XBRL: remaining performance obligations ({_fmt(float(rpo['value']), 'USD')}, "
            f"at {rpo.get('end')}) are {float(rpo['value']) / float(revenue['value']):.1f} times revenue for the "
            f"period {revenue.get('start')} to {revenue.get('end')} ({_fmt(float(revenue['value']), 'USD')}), "
            f"{rpo['entity']}."), {"url": "", "title": "computed from SEC XBRL"}, {"computed": True}))
    return recs


def screening_list(names: Sequence[str], as_of: str = "", get_json: Callable[..., Any] = _get_json) -> list[dict[str, Any]]:
    """Consolidated Screening List rows whose name or alternative name matches a story name."""
    # v13.39.2 bug fix: the bulk file is about 34 MB (report C3), over the 25 MB default limit
    data = get_json(CSL_URL, None, 24, ("csl", 2.0), 80_000_000)
    rows = (data or {}).get("results") if isinstance(data, Mapping) else data
    if not as_of:   # v13.42: today's names stored, so removals (which vanish from the list) are logged day by day
        try:
            from services import entity_list_history
            entity_list_history.snapshot(rows or [])
        except Exception:
            pass
    out = []
    keys = [n.casefold() for n in names if len(n) >= 4]
    for row in rows or []:
        names_here = [_clean(row.get("name"))] + [_clean(a) for a in row.get("alt_names") or []]
        low = [n.casefold() for n in names_here if n]
        hit = next((k for k in keys if any(k == n or n.startswith(k + " ") or n.startswith(k + ",") for n in low)), "")
        if not hit:
            continue
        start = _clean(row.get("start_date"))[:10]
        if as_of and start and start > as_of[:10]:
            continue
        text = (f"{row.get('name')} appears on the Consolidated Screening List ({_clean(row.get('source'))}"
                + (f"; programs: {', '.join(row.get('programs') or [])}" if row.get("programs") else "")
                + (f"; listed from {start}" if start else "")
                + (f"; Federal Register notice {row.get('federal_register_notice')}" if row.get("federal_register_notice") else "")
                + ") - Consolidated Screening List, International Trade Administration, U.S. Department of Commerce "
                "(data.trade.gov).")
        out.append(_record("CSL", text, {"url": _clean(row.get("source_list_url")) or CSL_URL,
                                         "title": "Consolidated Screening List"}, {"csl_row": {"name": row.get("name"),
                                                                                              "source": row.get("source")}}))
        if len(out) >= 6:
            break
    return out


def arxiv_docs(labels: Sequence[str], as_of: str = "", get_text: Callable[[str], str] = _get_text) -> list[dict[str, Any]]:
    query = " AND ".join(f"all:{w}" for w in _story_terms(labels, 4).split())
    if not query:
        return []
    xml_text = get_text(f"{ARXIV_API}?search_query={quote_plus(query)}&max_results=3&sortBy=relevance")
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = []
    for entry in ET.fromstring(xml_text).findall("a:entry", ns):
        ident = (entry.findtext("a:id", "", ns) or "").rsplit("/abs/", 1)[-1]
        published = (entry.findtext("a:published", "", ns) or "")[:10]
        if not ident or (as_of and published > as_of[:10]):
            continue
        out.append({"url": f"https://arxiv.org/pdf/{ident}", "title": _clean(entry.findtext("a:title", "", ns))[:200],
                    "via_api": "arxiv", "meta": {"arxiv_id": ident, "published": published}})
    return out[:1]


def model_names(labels: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(m.strip() for m in MODEL_NAME.findall(" ".join(labels))))[:2]


def huggingface_docs(labels: Sequence[str], as_of: str = "", get_json: Callable[..., Any] = _get_json) -> list[dict[str, Any]]:
    out = []
    for name in model_names(labels):
        rows = get_json(f"{HF_API}?search={quote_plus(name)}&sort=downloads&direction=-1&limit=3", None, 24, ("hf", 1.0))
        for row in rows or []:
            created = _clean(row.get("createdAt"))[:10]
            if as_of and created and created > as_of[:10]:
                continue
            ident = row.get("id") or row.get("modelId")
            if ident:
                out.append({"url": f"https://huggingface.co/{ident}/raw/main/README.md", "title": f"Model card {ident}",
                            "via_api": "huggingface", "meta": {"model_id": ident, "created": created}})
                break
    return out[:2]


_VENDOR_PAGE = re.compile(r"(/pricing|model[-_]card|system[-_]card|/docs/models|/models/)", re.I)


def vendor_pages(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Price pages, model cards and system cards linked from the story's records (no API exists)."""
    out = []
    for row in rows or []:
        url = _clean(row.get("url") or row.get("source_url")) if isinstance(row, Mapping) else ""
        if url.startswith("http") and _VENDOR_PAGE.search(url):
            out.append({"url": url, "title": _clean(row.get("title") or row.get("source_title"))[:200],
                        "via_api": "vendor_page", "meta": {}})
    return out[:2]


# ---------------------------------------------------------------- reading and quote-checking
def focus_excerpt(text: str, words: Sequence[str] = FOCUS_WORDS, budget: int = EXCERPT_CHARS) -> str:
    """For long filings: the head plus windows around the notes the money moves need (lease, guarantee, VIE,
    concentration), instead of head and tail only."""
    if len(text) <= budget:
        return text
    low = text.casefold()
    spans: list[tuple[int, int]] = [(0, 15000)]
    for word in words:
        start = 0
        while len(spans) < 40:
            i = low.find(word, start)
            if i < 0:
                break
            spans.append((max(0, i - 1500), i + 2500))
            start = i + 2500
    spans.sort()
    merged: list[list[int]] = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    out, used = [], 0
    for a, b in merged:
        piece = text[a:b]
        if used + len(piece) > budget:
            piece = piece[: max(0, budget - used)]
        out.append(piece)
        used += len(piece)
        if used >= budget:
            break
    return "\n[...]\n".join(out)


SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "kind": {"type": "string"}, "section": {"type": "string"}, "text": {"type": "string"}, "quote": {"type": "string"},
    "covers": {"type": "string"}, "leaves_out": {"type": "string"}, "date": {"type": "string"},
    "who": {"type": "string"}}, "required": ["kind", "text", "quote"]}}}, "required": ["items"]}


def extract_prompt(story_type: str, doc: Mapping[str, Any], labels: Sequence[str]) -> str:
    kinds = KINDS.get(story_type, KINDS["regulation"])
    meta = doc.get("meta") or {}
    meta_line = "; ".join(f"{k}: {v}" for k, v in meta.items() if k in {"type", "publication_date", "effective_on",
                                                                         "comments_close_on", "citation", "form",
                                                                         "filed", "celex", "published"})
    body = focus_excerpt(doc.get("text", "")) if story_type in {"earnings", "merger"} else filings.excerpt(doc.get("text", ""))
    return ("You are reading the primary document of a " + story_type + " story for an analyst. Story: "
            + " | ".join(_clean(l)[:160] for l in labels[:2]) + "\nDocument: " + _clean(doc.get("title"))[:200]
            + (" (" + meta_line + ")" if meta_line else "") + "\n\nList what an expert would pull out of it that "
            "headlines miss, at most " + str(MAX_ITEMS) + " items, each one of these kinds:\n"
            + "\n".join(f"- {k}: {KIND_HELP[k]}" for k in kinds)
            + "\nFor a number or cost, fill \"covers\" (exactly what it includes) and \"leaves_out\". For a duty, fill "
              "\"who\" and \"date\". Every item needs \"quote\": 8 to 40 words copied EXACTLY from the document, and "
              "\"section\": its article, section, item or note heading if it has one.\n"
              'Return JSON {"items":[{"kind":"","section":"","text":"one plain sentence","quote":"","covers":"",'
              '"leaves_out":"","date":"","who":""}]}.\n\nDOCUMENT:\n' + body)


def verified_items(answer: Any, doc_text: str, story_type: str) -> tuple[list[dict[str, str]], int]:
    try:
        rows = filings._parse(answer).get("items") or []
    except Exception:
        return [], 0
    allowed = set(KINDS.get(story_type, ()))
    whole = filings._squash(doc_text)
    kept, dropped = [], 0
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        quote_text, kind = _clean(row.get("quote")), _clean(row.get("kind"))
        if (kind not in allowed or len(quote_text.split()) < 6 or filings._squash(quote_text) not in whole
                or not _clean(row.get("text"))
                # v13.39.1 (report E4.3): a lease, guarantee or concentration item must name its note heading
                or (story_type == "earnings" and kind in {"commitment", "guarantee", "concentration"}
                    and not _clean(row.get("section")))):
            dropped += 1
            continue
        kept.append({k: _clean(row.get(k))[:400] for k in ("kind", "section", "text", "quote", "covers", "leaves_out",
                                                            "date", "who")})
    return kept[:MAX_ITEMS], dropped


def _record(kind: str, text: str, source: Mapping[str, Any], extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
    key = hashlib.sha1((kind + text).encode("utf-8")).hexdigest()[:16].upper()
    return dict({"evidence_id": f"EVID-PRIMARY-{kind}-{key}", "source_id": "PRIMARY", "event_id": "",
                 "evidence_type": "primary_document", "evidence_role": "feasibility_evidence", "text": text,
                 "source_excerpt": text[:400], "claim": text, "source_url": source.get("url", ""),
                 "source_title": source.get("title", ""), "gap_type": "primary_document",
                 "analytical_context_only": True, "direct_event_evidence": False, "admission_status": "admitted",
                 "claim_status": "reported_claim",
                 "structured_payload": {"analytical_context_only": True, "retrieved_by": VERSION,
                                        "prohibited_uses": ["observed_event_count", "court_finding"]}},
                **dict(extra or {}))


def item_records(items: Sequence[Mapping[str, str]], doc: Mapping[str, Any], story_type: str) -> list[dict[str, Any]]:
    out = []
    meta = doc.get("meta") or {}
    for item in items:
        where = f", {item['section']}" if item.get("section") else ""
        parts = [f"{item['kind'].replace('_', ' ').capitalize()} in {doc.get('title') or 'the document'}{where}: {item['text']}"]
        for key, label in (("who", "Who"), ("date", "Date"), ("covers", "Covers"),
                           ("leaves_out", "Leaves out (reading of the document)")):
            if item.get(key):
                parts.append(f"{label}: {item[key]}.")
        parts.append(f'Quoted: "{item["quote"]}"')
        dates = [f"{k.replace('_', ' ')} {meta[k]}" for k in ("publication_date", "effective_on", "comments_close_on", "filed")
                 if meta.get(k)]
        if dates:
            parts.append("Document dates: " + ", ".join(dates) + ".")
        note = filings.source_note(doc)
        if note:
            parts.append(note)
        code = {"federal_register": "FR", "eurlex": "EU", "edgar": "SEC", "arxiv": "ARXIV",
                "huggingface": "HF", "vendor_page": "PAGE", "official_page": "GOV"}.get(doc.get("via_api", ""), "DOC")
        rec = _record(code, " ".join(parts), {"url": doc.get("url", ""), "title": doc.get("title", "")},
                      {"primary_item": dict(item), "story_type": story_type, "document_meta": dict(meta)})
        rec["source_excerpt"] = item["quote"]
        rec["claim"] = item["text"]
        rec["structured_payload"]["document"] = {k: doc[k] for k in ("via", "sha256", "snapshot", "archive_url",
                                                                     "cache_path", "text_source", "fetched_at") if doc.get(k)}
        out.append(rec)
    return out


def _read(doc: Mapping[str, Any], fetch: Callable[..., tuple[bytes, str, str]]) -> dict[str, Any] | None:
    from services import document_fetch
    url = doc.get("text_url") or doc["url"]
    headers_needed = doc.get("via_api") == "edgar"
    if headers_needed:   # SEC needs its own User-Agent; the document is still cached with its hash
        hit = document_fetch.cached(url)
        if hit:
            body, kind, final = hit["body"], hit.get("kind", ""), hit.get("final_url") or url
        else:
            document_fetch._pause("sec", SEC_GAP)
            status, head, body, final = document_fetch._get(url, sec_headers() or {}, retries=2)
            if status >= 400:
                raise LookupError(f"HTTP {status}")
            kind = str(head.get("content-type") or "").casefold()
            info = document_fetch.store(url, body, kind, final, "direct")
            document_fetch.PROVENANCE[final] = {k: v for k, v in info.items() if k != "body"}
    else:
        body, kind, final = fetch(url)
    kind = str(kind or "").casefold()
    text = filings.body_text(body, kind) if ("pdf" in kind or body[:5] == b"%PDF-" or kind.startswith("text/plain")) \
        else (body.decode("utf-8", errors="replace") if url.endswith((".txt", ".md")) else filings.html_text(body))
    if "<pre" in text[:2000].lower() or "<html" in text[:500].lower():   # v13.39.2: FR text served inside HTML
        text = filings.html_text(text.encode("utf-8"))
    if len(filings._squash(text)) < 1500:
        return None
    return dict(doc, text=text, final_url=final, **filings._provenance(final))


def find(story_type: str, labels: Sequence[str], rows: Sequence[Mapping[str, Any]], names: Sequence[str],
         texts: Sequence[str], as_of: str, receipt: dict[str, Any],
         get_json: Callable[..., Any] = _get_json, get_text: Callable[[str], str] = _get_text) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(documents to read, records computed by code) for the type."""
    docs: list[dict[str, Any]] = []
    computed: list[dict[str, Any]] = []

    def attempt(name: str, function: Callable[[], Any]) -> Any:
        try:
            got = function()
            receipt.setdefault("sources", {})[name] = len(got) if isinstance(got, list) else "ok"
            return got
        except Exception as error:
            receipt.setdefault("sources", {})[name] = "failed:" + (str(error)[:80] or type(error).__name__)
            return []

    if story_type in {"regulation", "merger", "export"}:
        fr = attempt("federal_register", lambda: federal_register(story_type, labels, as_of, get_json))
        docs += fr
        if story_type == "regulation":
            docs += [eurlex_doc(c) for c in celex_numbers(list(labels) + list(texts))]
        # "what didn't move": the codified text before the rule and as of the story
        for title, part, _ in cfr_cites(list(texts), fr)[:2]:
            published = next((d["meta"].get("publication_date") for d in fr if d.get("meta", {}).get("publication_date")), "")
            after = as_of[:10] or date.today().isoformat()
            try:   # eCFR answers 404 for a date after the title's latest issue
                latest = ecfr_latest(title, get_json)
                after = min(after, latest) if latest else after
            except Exception:
                pass
            before = ((datetime.fromisoformat(published) - timedelta(days=1)).date().isoformat() if published
                      else (datetime.fromisoformat(after) - timedelta(days=365)).date().isoformat())
            diff = attempt(f"ecfr_{title}_{part}", lambda: [cfr_diff(title, part, before, after, get_text)])
            for d in diff or []:
                rec = cfr_diff_record(d)
                if rec:
                    computed.append(rec)
    if story_type == "export":
        computed += attempt("screening_list", lambda: screening_list(names, as_of, get_json)) or []
    if story_type in {"regulation", "merger", "export"}:   # v13.39.1: CFR text per type, dockets
        for title, part, section in type_cfr_sections(story_type, list(labels) + list(texts)):
            on_date = as_of[:10] or date.today().isoformat()
            try:   # eCFR answers 404 after the title's latest issue
                latest = ecfr_latest(title, get_json)
                on_date = min(on_date, latest) if latest else on_date
            except Exception:
                pass
            got = attempt(f"ecfr_{section}", lambda: [r for r in [cfr_section(title, part, section, on_date, get_text)] if r])
            computed += got or []
        dockets = [d for doc in docs for d in (doc.get("meta") or {}).get("docket_ids") or []]
        if dockets:
            computed += attempt("regulations_gov", lambda: docket_records(dockets, get_json)) or []
        docs += official_pages(story_type, rows)
    if story_type in {"earnings", "merger", "launch", "export"} and names:
        companies = attempt("edgar_companies", lambda: edgar_companies(names, get_json))
        for company in companies or []:
            if story_type == "earnings":
                computed += attempt(f"xbrl_{company['cik']}",
                                    lambda: xbrl_records(xbrl_facts(company["cik"], as_of, get_json))) or []
            forms = {"earnings": ("10-K", "10-Q", "S-1", "8-K"), "merger": ("8-K", "S-4", "DEFM14A"),
                     "launch": ("8-K",), "export": ("10-Q", "8-K")}[story_type]   # export: company impact (C3)
            docs += attempt(f"edgar_{company['cik']}", lambda: edgar_filings(company["cik"], as_of, get_json, forms)) or []
    if story_type == "launch":
        docs += attempt("huggingface", lambda: huggingface_docs(labels, as_of, get_json)) or []
        docs += attempt("arxiv", lambda: arxiv_docs(labels, as_of, get_text)) or []
        docs += vendor_pages(rows)
    seen, unique = set(), []
    for doc in docs:
        if doc["url"] not in seen:
            seen.add(doc["url"])
            unique.append(doc)
    return unique, computed


def prompt_block(recs: Sequence[Mapping[str, Any]], story_type: str) -> str:
    from services import story_types
    if not recs:
        return story_types.stage_line(story_type)
    lines = [f"- [{r['evidence_id']}] {r['text']}" for r in recs]
    return ("FROM THE PRIMARY DOCUMENTS (" + story_type + ": rule text, filings, notices, XBRL facts, model cards - "
            "the document itself, not news about it; cite the PRIMARY id):\n" + "\n".join(lines)
            + "\nBuild on these first: name the section or note, say what moved and what did not, and what follows for "
              "a named party.\n" + story_types.stage_line(story_type))


def build(story_type: str, labels: Sequence[str], rows: Sequence[Mapping[str, Any]], names: Sequence[str],
          ask: Callable[[str], Any], fetch: Callable[..., tuple[bytes, str, str]] = filings._fetch,
          get_json: Callable[..., Any] = _get_json, get_text: Callable[[str], str] = _get_text,
          as_of: str | None = None) -> dict[str, Any]:
    """{"records", "block", "receipt"} - never raises."""
    receipt: dict[str, Any] = {"version": VERSION, "story_type": story_type, "documents_found": 0, "read": [],
                               "failed": [], "items_kept": 0, "items_dropped_quote_not_found": 0, "computed": 0}
    out: list[dict[str, Any]] = []
    if story_type not in KINDS:
        receipt["skipped"] = "no primary-source reader for this type"
        return {"records": [], "block": "", "receipt": receipt}
    as_of = _as_of() if as_of is None else as_of
    texts = [_clean(r.get("text")) for r in rows if isinstance(r, Mapping)][:30]
    try:
        docs, computed = find(story_type, labels, rows, names, texts, as_of, receipt, get_json, get_text)
    except Exception as error:
        receipt["failed"].append({"stage": "find", "reason": type(error).__name__})
        docs, computed = [], []
    receipt["documents_found"] = len(docs)
    receipt["computed"] = len(computed)
    out += computed
    read_count = 0
    for doc in docs:
        if read_count >= MAX_DOCUMENTS:
            break
        try:
            got = _read(doc, fetch)
        except Exception as error:
            entry = {"url": doc["url"][:200], "reason": (str(error)[:80] or type(error).__name__)}
            if getattr(error, "tried", None):
                entry["tried"] = error.tried
            receipt["failed"].append(entry)
            continue
        if not got:
            receipt["failed"].append({"url": doc["url"][:200], "reason": "no readable text"})
            continue
        read_count += 1
        try:
            items, dropped = verified_items(ask(extract_prompt(story_type, got, labels)), got["text"], story_type)
        except Exception as error:
            receipt["failed"].append({"url": doc["url"][:200], "reason": "extract:" + type(error).__name__})
            continue
        receipt["read"].append({"url": doc["url"][:200], "title": doc.get("title", "")[:120], "api": doc.get("via_api"),
                                "characters": len(got["text"]), "items": len(items),
                                **{k: got[k] for k in ("via", "sha256", "text_source") if got.get(k)}})
        receipt["items_kept"] += len(items)
        receipt["items_dropped_quote_not_found"] += dropped
        out += item_records(items, got, story_type)
    return {"records": out, "block": prompt_block(out, story_type), "receipt": receipt}
