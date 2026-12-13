"""Blind runs: the app may not read the expert pieces it is later scored against (v13.35, 6 Dec 2026).

Why
---
Research report of 6 Dec ("does learning from expert misses work?"): a test of whether the app reaches expert
points is only valid if generation never saw them. The expert pieces of the 6 Dec comparison (Tech Policy Press,
Lawfare, Cloud Security Alliance, IAPP, Haynes Boone, Platformer ...) are exactly what the consensus searches,
the story timeline and the v13.34 parallel-case search find on the web. Two leaks are closed:

* BY SOURCE - every record, search result and grounded line whose site is on the block list is dropped
  (the default list below, plus EVENT_INTELLIGENCE_BLIND_BLOCK, plus data/blind_blocklist.txt, plus the
  expert links of every topic in data/topics/ - see tools/nugget_score.py).
* BY DATE - with an as-of date (EVENT_INTELLIGENCE_AS_OF=YYYY-MM-DD), anything dated after it is dropped and
  every grounded prompt asks for sources published on or before that date. Google-grounded sources carry no
  date, so the date rule there is a request to the search model, not a guarantee: the receipt counts them.

In a blind run the expert pieces are ALSO missing from the "already said" consensus. That is intended: a
blind test asks whether the app reaches the experts' points by itself, so it must not be pushed away from them.
The pieces are still shown to the owner (dashboard, nugget scoring); only generation is blind.

Off unless EVENT_INTELLIGENCE_BLIND=1 (try_variants.py --blind sets it).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
BLOCKLIST_FILE = ROOT / "data" / "blind_blocklist.txt"
TOPICS_DIR = ROOT / "data" / "topics"

# The publishers of the expert pieces in the comparison of 6 Dec, and the law-firm and policy sites the
# 6 Dec web check found the app's ideas already published in. A blind run must not read any of them.
DEFAULT_BLOCK = (
    "techpolicy.press", "lawfaremedia.org", "lawfareblog.com", "cloudsecurityalliance.org", "iapp.org",
    "haynesboone.com", "fourweekmba.com", "platformer.news", "thenextweb.com", "texaspolicy.com", "omm.com",
    "troutman.com", "news.bloomberglaw.com", "bloomberglaw.com",
    # v13.39: the expert outlets of the research report of 7 Dec (regulation, merger, export, launch, earnings).
    # News sites that only reported an expert's finding (DatacenterDynamics, Forbes, The Register, Fast Company)
    # are not blocked: blocking them would remove ordinary news for every story.
    "joneswalker.com", "law-ai.org", "delorscentre.eu", "hsfkramer.com", "americanbar.org", "truthonthemarket.com",
    "cei.org", "squirepattonboggs.com", "jonesday.com", "csis.org", "semianalysis.com", "stratechery.com",
    "newconstructs.com", "mattturck.com", "gridstrategiesllc.com", "epoch.ai", "cov.com", "wilmerhale.com",
    "hugheshubbard.com", "thecapitolforum.com", "ropesgray.com", "agentliability.eu", "ifre.com", "lw.com",
    "skadden.com", "wallstreetplumber.substack.com", "procurefyi.substack.com", "ctol.digital",
)
URL_KEYS = ("url", "source_url", "link", "uri")
SITE_KEYS = ("title", "source_title", "source", "source_name", "site", "domain", "source_domain")
DATE_KEYS = ("published_at", "publication_date", "source_published_at", "date")
_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_BLIND", "0").strip().casefold() in {"1", "true", "yes"}


def as_of() -> str:
    match = _DATE.search(os.getenv("EVENT_INTELLIGENCE_AS_OF", ""))
    return match.group(1) if match else ""


def now() -> "datetime":
    """v13.42.9: the run's 'today' - the as-of date (noon UTC) in a blind run, else the real time. Every forecast
    window check and the writer's TODAY use it: with the real date, every forecast a blind run wrote (dated from
    its as-of date) was 'hundreds of days in the past' and no insight of a past-story test could pass."""
    from datetime import datetime, timezone
    if on() and as_of():
        return datetime.fromisoformat(as_of() + "T12:00:00+00:00")
    return datetime.now(timezone.utc)


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _host(text: str) -> str:
    text = _clean(text).casefold()
    if "://" in text:
        text = urlparse(text).hostname or ""
    text = text.split("/")[0]
    return text[4:] if text.startswith("www.") else text


def blocked_sites() -> list[str]:
    """Hosts (or full URLs) a blind run may not read."""
    sites = list(DEFAULT_BLOCK)
    sites += [s for s in re.split(r"[,\s]+", os.getenv("EVENT_INTELLIGENCE_BLIND_BLOCK", "")) if s]
    if BLOCKLIST_FILE.exists():
        sites += [line.strip() for line in BLOCKLIST_FILE.read_text(encoding="utf-8").splitlines()
                  if line.strip() and not line.strip().startswith("#")]
    if TOPICS_DIR.exists():
        for path in sorted(TOPICS_DIR.glob("*.json")):
            try:
                topic = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            sites += [_clean(p.get("url")) for p in topic.get("expert_pieces") or [] if isinstance(p, Mapping) and p.get("url")]
    out: list[str] = []
    for site in sites:
        host = _host(site)
        if host and host not in out:
            out.append(host)
    return out


def _matches(value: str, sites: Iterable[str]) -> bool:
    host = _host(value)
    if not host:
        return False
    return any(host == s or host.endswith("." + s) for s in sites)


def is_blocked(row: Mapping[str, Any] | str, sites: Iterable[str] | None = None) -> bool:
    """True when a record, search result or URL comes from a blocked site. Grounded results carry the site in
    `title` (the URL is a Google redirect), so site-like fields are checked as well as URLs."""
    sites = list(sites if sites is not None else blocked_sites())
    if isinstance(row, str):
        return _matches(row, sites)
    if not isinstance(row, Mapping):
        return False
    for key in URL_KEYS:
        if _matches(_clean(row.get(key)), sites):
            return True
    for key in SITE_KEYS:
        value = _clean(row.get(key))
        if value and " " not in value and "." in value and _matches(value, sites):
            return True
    return False


def date_of(row: Mapping[str, Any]) -> str:
    for key in DATE_KEYS:
        match = _DATE.search(_clean(row.get(key)) if isinstance(row, Mapping) else "")
        if match:
            return match.group(1)
    return ""


def after_as_of(row: Mapping[str, Any], cutoff: str | None = None) -> bool:
    cutoff = as_of() if cutoff is None else cutoff
    day = date_of(row)
    return bool(cutoff and day and day > cutoff)


def filter_rows(rows: Iterable[Any], receipt: dict[str, Any] | None = None) -> list[Any]:
    """Rows a blind run may read. Not blind -> unchanged. Counts what was dropped in `receipt`."""
    rows = list(rows or [])
    if not on():
        return rows
    sites, cutoff = blocked_sites(), as_of()
    kept: list[Any] = []
    counts = {"blocked_site": 0, "after_as_of": 0, "undated_kept": 0}
    for row in rows:
        if not isinstance(row, Mapping):
            kept.append(row)
            continue
        if is_blocked(row, sites):
            counts["blocked_site"] += 1
            continue
        if after_as_of(row, cutoff):
            counts["after_as_of"] += 1
            continue
        if cutoff and not date_of(row):
            counts["undated_kept"] += 1
        kept.append(row)
    if receipt is not None:
        for key, value in counts.items():
            receipt[key] = receipt.get(key, 0) + value
    return kept


def prompt_suffix() -> str:
    """Added to every grounded prompt in a blind run."""
    if not on():
        return ""
    parts = []
    cutoff = as_of()
    if cutoff:
        parts.append(f"Use only sources published on or before {cutoff}; ignore anything later.")
    sites = blocked_sites()
    if sites:
        parts.append("Do not use these sites: " + ", ".join(sites[:25]) + ".")
    return (" " + " ".join(parts)) if parts else ""


def filter_grounded(answer: Mapping[str, Any]) -> dict[str, Any]:
    """A grounded answer without blocked sources: a supported line whose every source is blocked is dropped,
    so the line-level parsers (story timeline, legal context) never see it."""
    answer = dict(answer or {})
    if not on():
        return answer
    sites = blocked_sites()
    supported = []
    dropped = 0
    for seg in answer.get("supported") or []:
        sources = [s for s in seg.get("sources") or [] if not is_blocked(s, sites)]
        if sources:
            supported.append(dict(seg, sources=sources))
        else:
            dropped += 1
    answer["supported"] = supported
    answer["links"] = [l for l in answer.get("links") or [] if not is_blocked(l, sites)]
    answer["blind_dropped_lines"] = dropped
    return answer


def receipt() -> dict[str, Any]:
    return {"blind": on(), "as_of": as_of(), "blocked_sites": len(blocked_sites()) if on() else 0}
