"""Entity List history: additions and removals over time (v13.42, 7 Dec 2026).

Research report of 7 Dec ("Data Sources ..."), recommendation 5: parse every BIS "Additions to the Entity List" rule
from the Federal Register, and diff daily Consolidated Screening List snapshots to capture removals (the list
"only contains active entities", so removals vanish from it). Base rates: the cadence of additions, how many
entities a rule adds, how rare removals are.

* additions(): BIS rules whose title mentions the Entity List, by year, with the number of entities each rule adds
  or removes where the abstract states it ("adding 32 entities");
* snapshot(): stores today's screening-list names (data/csl_snapshots/YYYY-MM-DD.json) and returns the names that
  were on the previous snapshot and are gone now - a removal log built day by day.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import quote, quote_plus

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOTS = ROOT / "data" / "csl_snapshots"
FR_API = "https://www.federalregister.gov/api/v1/documents.json"
_COUNT = re.compile(r"\b(add(?:s|ing|ed)?|remov(?:es|ing|ed)?|revis(?:es|ing|ed)?)\s+(\d{1,3}|one|two|three|four|five|six|"
                    r"seven|eight|nine|ten|eleven|twelve)\s+(?:new\s+)?(entit(?:y|ies)|persons?|parties|addresses)", re.I)
_NUMBERS = {w: i for i, w in enumerate(("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
                                         "ten", "eleven", "twelve"))}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def counts(text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for verb, number, _ in _COUNT.findall(text or ""):
        kind = "added" if verb.casefold().startswith("add") else ("removed" if verb.casefold().startswith("remov") else "revised")
        out[kind] = out.get(kind, 0) + (int(number) if number.isdigit() else _NUMBERS.get(number.casefold(), 0))
    return out


def additions(as_of: str = "", years: int = 5, get_json: Callable[..., Any] | None = None) -> list[dict[str, Any]]:
    if get_json is None:
        from services.primary_sources import _get_json as get_json
    end = datetime.fromisoformat(as_of[:10]).date() if as_of else date.today()
    params = [("conditions[agencies][]", "industry-and-security-bureau"), ("conditions[type][]", "RULE"),
              ("conditions[term]", '"Entity List"'), ("conditions[publication_date][gte]", (end - timedelta(days=365 * years)).isoformat()),
              ("conditions[publication_date][lte]", end.isoformat()), ("fields[]", "title"), ("fields[]", "abstract"),
              ("fields[]", "publication_date"), ("fields[]", "document_number"), ("fields[]", "html_url"), ("per_page", "1000")]
    url = FR_API + "?" + "&".join(f"{quote(k, safe='[]')}={quote_plus(v)}" for k, v in params)
    data = get_json(url, None, 24, ("fr", 1.0))
    out = []
    for row in (data or {}).get("results") or []:
        title = _clean(row.get("title"))
        if "entity list" not in title.casefold():
            continue
        out.append({"date": _clean(row.get("publication_date")), "title": title[:160], "url": row.get("html_url"),
                    "document_number": row.get("document_number"),
                    **counts(title + " " + _clean(row.get("abstract")))})
    return sorted(out, key=lambda r: r["date"])


def history_text(rules: Sequence[Mapping[str, Any]], years: int = 5) -> str:
    by_year = Counter(r["date"][:4] for r in rules)
    stated = [r for r in rules if r.get("added")]
    removals = sum(1 for r in rules if "remov" in r["title"].casefold() or r.get("removed"))
    sizes = sorted(r["added"] for r in stated)
    size = (f"; where the rule states it, a median of {sizes[len(sizes) // 2]} entities added per rule "
            f"(range {sizes[0]}-{sizes[-1]}, {len(sizes)} rules)" if sizes else "")
    last = rules[-1] if rules else {}
    return (f"Computed by code from the Federal Register: {len(rules)} BIS rules on the Entity List in the last {years} "
            f"years (" + ", ".join(f"{y}: {c}" for y, c in sorted(by_year.items())) + f"){size}; {removals} of them "
            f"remove or revise entries. Latest: {last.get('date', '')} - {last.get('title', '')}.")


def snapshot(rows: Sequence[Mapping[str, Any]], today: str | None = None, folder: Path = SNAPSHOTS) -> list[str]:
    """Store today's names; return names on the previous snapshot that are no longer listed."""
    today = today or date.today().isoformat()
    names = sorted({_clean(r.get("name")) for r in rows if _clean(r.get("name"))})
    folder.mkdir(parents=True, exist_ok=True)
    previous = sorted(p for p in folder.glob("*.json") if p.stem < today)
    if previous:   # v13.42.3: a truncated or failed download would log thousands of false "removals"
        before_n = len(json.loads(previous[-1].read_text(encoding="utf-8")))
        if before_n >= 100 and len(names) < 0.8 * before_n:   # the real list has thousands of names
            return []
    (folder / f"{today}.json").write_text(json.dumps(names), encoding="utf-8")
    if not previous:
        return []
    before = set(json.loads(previous[-1].read_text(encoding="utf-8")))
    return sorted(before - set(names))


def removal_log(folder: Path = SNAPSHOTS, as_of: str = "") -> list[tuple[str, str]]:
    """(date first missing, name) across stored snapshots (only those on or before as-of in blind runs)."""
    files = sorted(p for p in folder.glob("*.json") if not as_of or p.stem <= as_of[:10])
    out = []
    for older, newer in zip(files, files[1:]):
        gone = set(json.loads(older.read_text(encoding="utf-8"))) - set(json.loads(newer.read_text(encoding="utf-8")))
        out += [(newer.stem, name) for name in sorted(gone)]
    return out


def records(story_type: str, text: str, view: Mapping[str, Any] | None = None, as_of: str = "") -> list[dict[str, Any]]:
    if story_type != "export" or not re.search(r"entity list|affiliates rule|blacklist|listed entit", text, re.I):
        return []
    from services.story_base_rates import record
    rules = additions(as_of)
    out = []
    if rules:
        out.append(record("ENTITYLIST", history_text(rules),
                          {"url": "https://www.federalregister.gov/agencies/industry-and-security-bureau",
                           "title": "Federal Register - BIS Entity List rules"}))
    log = removal_log(as_of=as_of)
    if log:
        out.append(record("ENTITYLIST", (f"Removals seen in the app's daily screening-list snapshots since {log[0][0]}: "
                                         f"{len(log)} names, e.g. " + "; ".join(f"{n} ({d})" for d, n in log[:5]) + "."),
                          {"url": "https://data.trade.gov", "title": "Consolidated Screening List snapshots"}))
    return out
