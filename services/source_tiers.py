"""Source tiers: which records may carry a legal premise (v13.37, 6 Dec 2026).

Research report of 6 Dec, section 2b: Vals AI's legal research report (Oct 2025, 200 questions) found a
general-purpose model matched legal tools on accuracy (about 80%) but scored lower on AUTHORITATIVENESS (70% vs 76%):
the gap is which authority is cited. The report's rule, enforced here by code:
* Tier 1 - court filings and rulings, statute and rule text, agency dockets and notices, company filings
  (FILING, STATUTE from an official site, primary records from the issuer, Federal Register, SEC, courts);
* Tier 2 - law-firm alerts and policy analysis: for the "what is already said" map only, never as support for a
  fact;
* Tier 3 - news.
A legal insight's mechanism chain must cite at least one Tier-1 record ("no_primary_authority"), and must not rest
a step on a Tier-2 record ("analysis_as_fact"). Off with EVENT_INTELLIGENCE_SOURCE_TIERS=0.
"""
from __future__ import annotations

import os
import re
from typing import Any, Mapping, Sequence
from urllib.parse import urlparse

TIER1_PREFIXES = ("EVID-FILING-", "EVID-STATUTE-")
TIER1_GAP_TYPES = {"primary_document", "rules"}
OFFICIAL = re.compile(r"(\.gov$|\.gov\.|\.us$|\.mil$|courtlistener\.com$|uscourts\.gov$|federalregister\.gov$|sec\.gov$|"
                      r"legislature|leg\.state|flsenate\.gov$|capitol\.texas\.gov$|statutes\.capitol|law\.cornell\.edu$|"
                      r"justia\.com$|supremecourt|courts\.|\.courts\.)")
ANALYSIS = ("omm.com", "troutman.com", "haynesboone.com", "lw.com", "skadden.com", "wsgr.com", "cooley.com",
            "jdsupra.com", "lexology.com", "natlawreview.com", "iapp.org", "techpolicy.press", "lawfaremedia.org",
            "cloudsecurityalliance.org", "brookings.edu", "fourweekmba.com", "texaspolicy.com", "platformer.news")


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_SOURCE_TIERS", "1").strip().casefold() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _host(record: Mapping[str, Any]) -> str:
    for key in ("source_url_final", "source_url", "url"):
        host = (urlparse(_clean(record.get(key))).hostname or "").casefold()
        if host and "vertexaisearch" not in host and "google" not in host:
            return host[4:] if host.startswith("www.") else host
    title = _clean(record.get("source_title")).casefold()
    return title if "." in title and " " not in title else ""


def tier(record: Mapping[str, Any]) -> int:
    eid = _clean(record.get("evidence_id"))
    host = _host(record)
    if eid.startswith("EVID-FILING-"):
        return 1
    if eid.startswith("EVID-STATUTE-"):
        return 1 if host and OFFICIAL.search(host) else 2
    if eid.startswith(("EVID-PROCEDURE-", "EVID-TIMELINE-", "EVID-PARALLEL-", "EVID-ACTOR-")):
        return 3
    if _clean(record.get("gap_type")) in TIER1_GAP_TYPES and (not host or OFFICIAL.search(host)):
        return 1
    if host and OFFICIAL.search(host):
        return 1
    if host and any(host == a or host.endswith("." + a) for a in ANALYSIS):
        return 2
    return 3


def chain_ids(candidate: Mapping[str, Any]) -> list[str]:
    vp = candidate.get("variant_perception") or (candidate.get("metadata") or {}).get("variant_perception") or {}
    ids: list[str] = []
    for step in vp.get("mechanism_chain") or [] if isinstance(vp, Mapping) else []:
        if isinstance(step, Mapping):
            ids += [_clean(i) for i in step.get("evidence_ids") or [] if _clean(i)]
    return ids


def problems(candidate: Mapping[str, Any], records: Sequence[Any], legal: bool) -> list[str]:
    if not on():
        return []
    rows = {_clean(r.get("evidence_id")): r for r in records or [] if isinstance(r, Mapping)}
    cited = [rows[i] for i in chain_ids(candidate) if i in rows]
    # v13.37.2: analysis is never factual support anywhere the candidate cites it (premises too, not only the chain)
    support = [rows[_clean(i)] for i in candidate.get("supporting_evidence_ids") or [] if _clean(i) in rows]
    if not cited and not support:
        return []
    out = []
    tiers = [tier(r) for r in cited]
    if legal and cited and 1 not in tiers:
        out.append("no_primary_authority")
    if 2 in tiers or any(tier(r) == 2 for r in support):
        out.append("analysis_as_fact")
    return out
