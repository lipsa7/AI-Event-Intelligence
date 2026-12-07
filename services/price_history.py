"""Price and release cadence for launch stories (v13.42, 7 Dec 2026).

Research report of 7 Dec ("Data Sources ..."), recommendation 7: ingest a CC BY LLM price-history file and Epoch
AI's models dataset for "price cut cadence" and "how fast rivals matched" cards.
* Prices: llm-prices.com historical-v1.json (Simon Willison's llm-prices; each price has from_date and to_date, so
  every change is dated). For each vendor named in the story: how many price changes in the 12 months before
  as-of, and the median days between them; and the latest cut by any other vendor after the story vendor's
  latest cut (how fast rivals moved).
* Releases: Epoch AI all_ai_models.csv (CC BY 4.0): models released per organisation in the 12 months before
  as-of, and the median days between their releases.
"""
from __future__ import annotations

import csv
import io
import re
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Mapping, Sequence

PRICES = "https://www.llm-prices.com/historical-v1.json"
EPOCH_MODELS = "https://epoch.ai/data/all_ai_models.csv"
VENDORS = {"openai": ("openai", "chatgpt", "gpt-"), "anthropic": ("anthropic", "claude"),
           "google": ("google", "gemini", "deepmind"), "meta": ("meta ", "llama"), "deepseek": ("deepseek",),
           "xai": ("xai", "grok"), "mistral": ("mistral",), "amazon": ("amazon", "nova"), "alibaba": ("alibaba", "qwen")}
_TRIGGER = re.compile(r"price|pricing|per million tokens|launch|release|model|cheaper|cut", re.I)


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _key_re(key: str) -> re.Pattern[str]:
    key = key.strip()
    return re.compile(r"(?<![a-z0-9])" + re.escape(key) + ("" if key.endswith("-") else r"(?![a-z])"))


def vendors_in(text: str) -> list[str]:
    """Vendors named as whole words (v13.42.3: "nova" inside "innovation" no longer means Amazon)."""
    low = _clean(text).casefold()
    return [v for v, keys in VENDORS.items() if any(_key_re(k).search(low) for k in keys)]


def _median_gap(dates: Sequence[str]) -> str:
    ds = sorted({d[:10] for d in dates if d})
    gaps = [(datetime.fromisoformat(b) - datetime.fromisoformat(a)).days for a, b in zip(ds, ds[1:])]
    return f"median {statistics.median(gaps):.0f} days between them" if len(gaps) >= 2 else "too few to give a gap"


def price_changes(data: Mapping[str, Any], as_of: str) -> dict[str, list[dict[str, Any]]]:
    """Per vendor: price records whose from_date falls in the 12 months before as_of (each is a dated price)."""
    end = datetime.fromisoformat(as_of[:10]).date() if as_of else date.today()
    start = end - timedelta(days=365)
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in data.get("prices") or []:
        d = _clean(p.get("from_date"))[:10]
        if d and start.isoformat() <= d <= end.isoformat():
            out[_clean(p.get("vendor")).casefold()].append(p)
    return out


def price_text(changes: Mapping[str, Sequence[Mapping[str, Any]]], vendors: Sequence[str]) -> str:
    parts = []
    for v in vendors:
        rows = changes.get(v) or []
        if rows:
            parts.append(f"{v}: {len(rows)} dated prices set in the last 12 months ({_median_gap([r.get('from_date') for r in rows])})")
    rivals = {k: rows for k, rows in changes.items() if k not in vendors and rows}
    if rivals:
        latest = max((r for rows in rivals.values() for r in rows), key=lambda r: r.get("from_date") or "")
        parts.append(f"latest rival price set: {latest.get('vendor')} {latest.get('name')} on {str(latest.get('from_date'))[:10]} "
                     f"(${latest.get('input')} in / ${latest.get('output')} out per million tokens)")
    return "; ".join(parts)


def releases(csv_text: str, vendors: Sequence[str], as_of: str) -> str:
    reader = csv.DictReader(io.StringIO(csv_text))
    header = reader.fieldnames or []
    org_col = next((h for h in header if "organization" in h.casefold() or "organisation" in h.casefold()), "")
    date_col = next((h for h in header if "publication date" in h.casefold() or h.casefold() in {"date", "release date"}), "")
    if not org_col or not date_col:
        return ""
    end = datetime.fromisoformat(as_of[:10]).date() if as_of else date.today()
    start = (end - timedelta(days=365)).isoformat()
    by_vendor: dict[str, list[str]] = defaultdict(list)
    for row in reader:
        d = _clean(row.get(date_col))[:10]
        org = _clean(row.get(org_col)).casefold()
        if not d or not (start <= d <= end.isoformat()):
            continue
        for v in vendors:
            if any(k.strip() in org for k in VENDORS[v]):
                by_vendor[v].append(d)
    return "; ".join(f"{v}: {len(ds)} models released in the last 12 months ({_median_gap(ds)})" for v, ds in by_vendor.items() if ds)


def records(story_type: str, text: str, view: Mapping[str, Any] | None = None, as_of: str = "") -> list[dict[str, Any]]:
    if story_type != "launch" or not _TRIGGER.search(text):
        return []
    vendors = vendors_in(text)
    if not vendors:
        return []
    from services.capacity_check import _download
    from services.primary_sources import _get_json
    from services.story_base_rates import record
    out = []
    try:
        line = price_text(price_changes(_get_json(PRICES, None, 24, ("prices", 1.0)), as_of), vendors)
        if line:
            out.append(record("PRICES", "Price history (llm-prices.com, list prices, dated changes): " + line + ".",
                              {"url": "https://www.llm-prices.com", "title": "llm-prices historical"}))
    except Exception as error:
        price_error: Exception | None = error
    else:
        price_error = None
    try:
        line = releases(_download(EPOCH_MODELS), vendors, as_of)
        if line:
            out.append(record("RELEASES", "Release cadence (Epoch AI models dataset, CC BY 4.0): " + line + ".",
                              {"url": "https://epoch.ai/data/ai-models", "title": "Epoch AI models"}))
    except Exception as error:
        # v13.42.7 (bug check of 7 Dec): both sources failing used to return nothing silently, so the run's receipt
        # could not tell "no price change" from "could not read the price sources"; now it records the failure
        if price_error is not None and not out:
            raise RuntimeError(f"prices: {str(price_error)[:40] or type(price_error).__name__}; "
                               f"releases: {str(error)[:40] or type(error).__name__}") from error
    return out
