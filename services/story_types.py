"""Five story types beyond lawsuits, each with its own primary document (v13.39, 7 Dec 2026).

Source: research report "Extending AI Event Intelligence beyond lawsuits: expert benchmarks, mechanisms, primary
sources and test topics for five story types" (7 Dec 2026). Its finding: the lawsuit pipeline carries over once
each type swaps in its own free primary document, which the app reads and quote-checks in place of the court
filing - regulations: Federal Register / eCFR / EUR-Lex; mergers: consent decrees, competitive impact statements
and early-termination notices (Federal Register), HSR rules (eCFR), deal filings (EDGAR); export controls: BIS
rules (Federal Register), EAR text (eCFR), the Consolidated Screening List; launches: model cards (Hugging Face),
technical reports (arXiv), price pages (snapshot); earnings: EDGAR filings and XBRL facts. Expert pieces score
7-9 when they tie a non-obvious claim to that document and 5-6 when they do not.

This module only classifies a story and holds the per-type tables the other stages read (allowed primary
domains for the source-tier rule, the stage ladder that replaces the lawsuit's "ruling status", and words a
forecast's resolution record may use).
"""
from __future__ import annotations

import re
from typing import Any, Mapping

TYPES = ("lawsuit", "regulation", "merger", "export", "launch", "earnings")

_PATTERNS: dict[str, re.Pattern[str]] = {
    "lawsuit": re.compile(r"\b(lawsuit|sued|sues|suing|complaint|petition|plaintiffs?|defendants?|class action|"
                          r"attorney general|injunction|jury|litigation)\b", re.I),
    "regulation": re.compile(r"\b(rule ?making|proposed rule|final rule|interim final|federal register|executive order|"
                             r"regulation|regulator|ai act|omnibus|code of practice|guidelines?|preempt\w*|"
                             r"comment period|effective date|delegated act|eu commission|european commission|"
                             r"state ai laws?|compliance deadline|obligations? (?:apply|take effect))\b", re.I),
    "merger": re.compile(r"\b(merger|acquisitions?|acquires?|acquired|takeover|buyout|acqui-?hire|hsr|hart-scott|"
                         r"early termination|second request|antitrust review|consent decree|tunney|divest\w*|"
                         r"minority stake|stake in|licen[cs]e-and-hire|competition authority|cma|clearance)\b", re.I),
    "export": re.compile(r"\b(export controls?|bis\b|bureau of industry|entity list|eccn|3a090|4a090|foreign direct "
                         r"product|fdpr|de minimis|licen[cs]e requirement|export licen[cs]es?|sanctions?|ofac|"
                         r"mofcom|rare[- ]earths?|affiliates rule|chip exports?|h20|h200|tariffs?)\b", re.I),
    "launch": re.compile(r"\b(launch(?:es|ed)?|unveil\w*|model card|system card|open[- ]weights?|new model|"
                         r"benchmarks?|pricing|price cut|per million tokens|api price|general availability|"
                         r"technical report|context window|distribution deal)\b", re.I),
    "earnings": re.compile(r"\b(earnings|quarterly results|revenue|guidance|capex|capital expenditure|10-k|10-q|8-k|"
                           r"s-1|ipo|bond|debt|financing|leases?|backlog|remaining performance obligations?|rpo|"
                           r"credit default|cds|rating|moody'?s|s&p|fiscal (?:year|quarter))\b", re.I),
}
# ties go to the type whose primary document is most specific
PRIORITY = ("export", "merger", "regulation", "earnings", "lawsuit", "launch")
MIN_HITS = 2

# Source-tier rule per type (report, recommendation 4): domains whose documents count as primary.
PRIMARY_DOMAINS: dict[str, tuple[str, ...]] = {
    "regulation": ("federalregister.gov", "ecfr.gov", "regulations.gov", "eur-lex.europa.eu",
                   "publications.europa.eu", "whitehouse.gov", "govinfo.gov", "congress.gov"),
    "merger": ("federalregister.gov", "ecfr.gov", "ftc.gov", "justice.gov", "sec.gov",
               "competition-cases.ec.europa.eu", "gov.uk", "courtlistener.com", "uscourts.gov",
               "senate.gov", "house.gov"),   # v13.39.1: congressional letters (report B3)
    "export": ("federalregister.gov", "ecfr.gov", "bis.gov", "bis.doc.gov", "trade.gov", "data.trade.gov",
               "treasury.gov", "mofcom.gov.cn", "sec.gov"),
    "launch": ("arxiv.org", "huggingface.co", "sec.gov"),
    "earnings": ("sec.gov",),
    "lawsuit": (),
}
ALL_PRIMARY_DOMAINS = tuple(sorted({d for v in PRIMARY_DOMAINS.values() for d in v}))

# The report's per-type version of "ruling decided / left open / stage".
STAGES: dict[str, tuple[str, ...]] = {
    "regulation": ("proposed", "interim final", "final", "effective", "suspended or delayed"),
    "merger": ("announced", "filed (HSR)", "early termination or second request", "consent decree",
               "Tunney Act ruling"),
    "export": ("guidance", "interim final rule", "effective", "licence granted or denied", "suspension"),
    "launch": ("announced", "model card or technical report", "general availability", "priced", "deprecated"),
    "earnings": ("guided", "reported", "filed", "rated"),
}

# Words a forecast card's "resolves by" may use for each type (report: forecasts resolve on FR/OJ publication,
# agency or court decision, FR rule or licence, price-page snapshot, earnings date or XBRL value).
RESOLUTION_WORDS = (r"federal register|official journal|eur-lex|ecfr|10-k|10-q|8-k|s-1|xbrl|earnings date|"
                    r"price page|pricing page|model card|system card|licen[cs]e|entity list|screening list|"
                    r"early termination|consent decree|tunney|customs|mofcom|bis\b|arxiv|hugging ?face")


def _text(value: Any) -> str:
    if isinstance(value, Mapping):
        parts = [value.get("labels"), value.get("consensus")]
        parts += [c.get("claim") if isinstance(c, Mapping) else c for c in value.get("claims") or []]
        return " ".join(str(p or "") for p in parts)
    return str(value or "")


def scores(value: Any) -> dict[str, int]:
    text = _text(value)
    return {name: len(pattern.findall(text)) for name, pattern in _PATTERNS.items()}


def classify(value: Any) -> str:
    """One of TYPES, or "other". A view (labels, consensus, claims) or plain text."""
    hits = scores(value)
    best = max(hits.values()) if hits else 0
    if best < MIN_HITS:
        return "other"
    tied = [t for t in PRIORITY if hits.get(t) == best]
    return tied[0]


def primary_domain(host: str, story_type: str | None = None) -> bool:
    host = (host or "").casefold()
    host = host[4:] if host.startswith("www.") else host
    domains = PRIMARY_DOMAINS.get(story_type or "", ()) if story_type else ALL_PRIMARY_DOMAINS
    return any(host == d or host.endswith("." + d) for d in domains)


def stage_line(story_type: str) -> str:
    stages = STAGES.get(story_type)
    if not stages:
        return ""
    return (f"STAGE LADDER for a {story_type} story (say which stage each development has reached, what that stage "
            "decides and what it leaves open): " + " -> ".join(stages) + ".")
