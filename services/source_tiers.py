"""Source tiers: which records may carry a legal premise (v13.37, 6 Dec 2026).

Research report of 6 Dec, section 2b: Vals AI's legal research report (Oct 2025, 200 questions) found a
general-purpose model matched legal tools on accuracy (about 80%) but scored lower on AUTHORITATIVENESS (70% vs 76%):
the gap is which authority is cited. The report's rule, enforced here by code:
* Tier 1 - court filings and rulings, statute and rule text, agency dockets and notices, company filings
  (FILING, STATUTE from an official site, primary records from the issuer, Federal Register, SEC, courts);
* Tier 2 - law-firm alerts and policy analysis: for the "what is already said" map only, never as support for a
  fact;
* Tier 3 - news.
A legal insight's (v13.39: or any typed story's) mechanism chain must cite at least one Tier-1 record ("no_primary_authority"), and must not rest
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
            "cloudsecurityalliance.org", "brookings.edu", "fourweekmba.com", "texaspolicy.com", "platformer.news",
            # v13.39: analysis outlets of the research report of 7 Dec (regulation, merger, export, launch, earnings)
            "joneswalker.com", "law-ai.org", "delorscentre.eu", "hsfkramer.com", "americanbar.org",
            "truthonthemarket.com", "cei.org", "squirepattonboggs.com", "jonesday.com", "csis.org", "semianalysis.com",
            "stratechery.com", "newconstructs.com", "mattturck.com", "cov.com",
            "wilmerhale.com", "hugheshubbard.com", "thecapitolforum.com", "ropesgray.com", "agentliability.eu",
            "ifre.com", "ctol.digital")
# v13.39.2: data providers (Epoch AI, SemiAnalysis's datasets, Grid Strategies) and newsletters in general are not
# treated as "analysis" - citing their figures is allowed, with a SOURCE CAVEATS note (INTERESTED below)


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
    if eid.startswith(("EVID-FILING-", "EVID-PRIMARY-")):   # v13.39: each story type's primary document
        return 1
    if eid.startswith("EVID-STATUTE-"):
        return 1 if host and OFFICIAL.search(host) else 2
    if eid.startswith(("EVID-PROCEDURE-", "EVID-TIMELINE-", "EVID-PARALLEL-", "EVID-ACTOR-", "EVID-PRECEDENT-",
                       "EVID-BASERATE-")):   # v13.42: base rates are context
        return 3
    if _clean(record.get("gap_type")) in TIER1_GAP_TYPES and (not host or OFFICIAL.search(host)):
        return 1
    if host and OFFICIAL.search(host):
        return 1
    try:   # v13.39: per-type allow-list (research report of 7 Dec, recommendation 4)
        from services import story_types
        if host and story_types.primary_domain(host) and _clean(record.get("gap_type")) in TIER1_GAP_TYPES:
            return 1
    except Exception:
        pass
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


# v13.39.1 (research report of 7 Dec, caveats): sources whose figures are self-reported, model outputs, seen
# second-hand, or from an interested party - the underlying filing, rule text or model card is still needed.
INTERESTED: dict[str, str] = {
    "newconstructs.com": "short-leaning research firm",
    "cei.org": "advocacy outlet", "truthonthemarket.com": "think-tank with a stated leaning",
    "ctol.digital": "low-tier outlet", "substack.com": "newsletter, not reviewed",
    "semianalysis.com": "proprietary model estimates", "epoch.ai": "model-based estimates",
    "gridstrategiesllc.com": "consultancy estimate",
    "x.com": "social post", "linkedin.com": "social post",
    "datacenterdynamics.com": "rating-agency figure seen through press - get the filing",
    "forbes.com": "rating-agency figure seen through press - get the filing",
}


def caveat(record: Mapping[str, Any]) -> str:
    host = _host(record)
    return next((note for domain, note in INTERESTED.items() if host == domain or host.endswith("." + domain)), "")


def caveat_block(records: Sequence[Any]) -> str:
    lines = [f"- [{_clean(r.get('evidence_id'))}] {note}" for r in records or [] if isinstance(r, Mapping)
             for note in [caveat(r)] if note]
    if not lines:
        return ""
    return ("SOURCE CAVEATS (self-reported, model-estimated, second-hand or interested sources - say so if you use "
            "them, and prefer the underlying filing, rule text or model card):\n" + "\n".join(lines[:12]))


def all_types_on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_PRIMARY_ALL_TYPES", "1").strip().casefold() not in {"0", "false", "no"}


def needs_primary(legal: bool, story_type: str = "") -> bool:
    """v13.39: a lawsuit needs a filing; a regulation, merger, export-control, launch or earnings story needs at
    least one document from its type's list (research report of 7 Dec: "at least one primary document from the
    type's list"). EVENT_INTELLIGENCE_PRIMARY_ALL_TYPES=0 keeps the rule for lawsuits only."""
    return legal or (all_types_on() and story_type in {"regulation", "merger", "export", "launch", "earnings"})


def problems(candidate: Mapping[str, Any], records: Sequence[Any], legal: bool, story_type: str = "") -> list[str]:
    if not on():
        return []
    legal = needs_primary(legal, story_type)
    rows = {_clean(r.get("evidence_id")): r for r in records or [] if isinstance(r, Mapping)}
    cited = [rows[i] for i in chain_ids(candidate) if i in rows]
    # v13.37.2: analysis is never factual support anywhere the candidate cites it (premises too, not only the chain)
    support = [rows[_clean(i)] for i in candidate.get("supporting_evidence_ids") or [] if _clean(i) in rows]
    if not cited and not support:
        return []
    out = []
    tiers = [tier(r) for r in cited]
    # v13.39.2: required only when the story has a primary document at all - a private company has no SEC filing, a
    # closed model may have no card, a filing can be unreachable; blocking every insight then is unreasonable.
    available = any(tier(r) == 1 for r in rows.values())
    if legal and cited and 1 not in tiers and available:
        out.append("no_primary_authority")
    if 2 in tiers or any(tier(r) == 2 for r in support):
        out.append("analysis_as_fact")
    return out
