"""A prediction-market price beside each forecast card, and a blend of the two (v13.36, 6 Dec 2026).

Why
---
Research report of 6 Dec (task wf-7e6dbcf8):
* Schoenegger et al. ("Wisdom of the Silicon Crowd", arXiv 2402.19379): LLM forecasts improved 17-28% when shown the
  median human forecast, but "simply averaging human and machine forecasts" was more accurate still.
* Turtel et al. (arXiv 2505.17989): on 1,265 held-out Polymarket questions no model alone beat the market's own
  Brier score (market soft-Brier 0.151; o1 0.202).
* Burgi, Deng & Whelan (UCD WP25/19, 46,282 Kalshi contracts): prices are "relatively accurate", but buyers of
  contracts under 10 cents "lose over 60 percent of their money" (a favourite-longshot bias) - so prices under 10%
  (and, symmetrically, over 90%) are shaded toward the extreme: p * 0.4.
The card keeps its own probability (it is what the track record scores). The market price, the shaded price and the
plain average of card and market are added; the forecast scorecard then compares cards, market and blend.

How
---
Polymarket's public Gamma API (GET https://gamma-api.polymarket.com/public-search, no key) is searched with the
card's question words. A market counts as the same question only if it is open, shares enough distinctive words,
and the outside judge answers yes to "same event, same deadline window?" (a yes/no check, Groq). No match -> nothing
added. Skipped in blind runs (today's price would leak the future). Off with EVENT_INTELLIGENCE_MARKET_PRIOR=0.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Callable, Mapping, Sequence

VERSION = "market-prior-v1"
SEARCH_URL = "https://gamma-api.polymarket.com/public-search"
# v13.37: Kalshi's public market data (no key; docs.kalshi.com "quick start market data"). Kalshi has no text
# search, so open events are listed once per run (pages of 200) and matched by words like Polymarket's results.
KALSHI_URL = "https://api.elections.kalshi.com/trade-api/v2/events"
KALSHI_PAGES = 5
_KALSHI: dict[str, Any] = {}
LONGSHOT = 0.10
LONGSHOT_KEEP = 0.4
MIN_OVERLAP = 0.3
_WORD = re.compile(r"[a-z][a-z\-']{3,}")
STOP = {"will", "with", "that", "this", "from", "before", "after", "file", "files", "filed", "court", "than",
        "what", "when", "which", "there", "their", "under", "into", "about", "over", "least"}


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_MARKET_PRIOR", "1").strip().casefold() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def words(text: str) -> set[str]:
    return {w for w in _WORD.findall(_clean(text).casefold()) if w not in STOP}


def shade(p: float) -> float:
    """Favourite-longshot correction (Burgi, Deng & Whelan): prices under 10% (over 90%) pushed toward 0 (1)."""
    if p < LONGSHOT:
        return round(p * LONGSHOT_KEEP, 4)
    if p > 1 - LONGSHOT:
        return round(1 - (1 - p) * LONGSHOT_KEEP, 4)
    return round(p, 4)


def default_search(query: str) -> Any:
    import requests
    response = requests.get(SEARCH_URL, params={"q": query, "limit_per_type": 10}, timeout=15)
    response.raise_for_status()
    return response.json()


def _list(value: Any) -> list:
    if isinstance(value, list):
        return value
    try:
        parsed = json.loads(value or "[]")
        return parsed if isinstance(parsed, list) else []
    except (TypeError, ValueError):
        return []


def markets(payload: Any) -> list[dict[str, Any]]:
    """Open yes/no markets from a public-search answer: {"question","yes","end","url"}."""
    out = []
    events = payload.get("events") if isinstance(payload, Mapping) else []
    for event in events or []:
        for m in (event.get("markets") or []) if isinstance(event, Mapping) else []:
            if not isinstance(m, Mapping) or m.get("closed"):
                continue
            outcomes = [str(o).casefold() for o in _list(m.get("outcomes"))]
            prices = _list(m.get("outcomePrices"))
            if outcomes[:2] != ["yes", "no"] or len(prices) < 2:
                continue
            try:
                yes = float(prices[0])
            except (TypeError, ValueError):
                continue
            slug = _clean(event.get("slug"))
            out.append({"question": _clean(m.get("question")), "yes": yes, "end": _clean(m.get("endDate"))[:10],
                        "url": f"https://polymarket.com/event/{slug}" if slug else ""})
    return out


def _price(m: Mapping[str, Any]) -> float | None:
    """Kalshi yes price as a probability: last trade, else the bid/ask midpoint (cents or dollars)."""
    def num(*keys: str) -> float | None:
        for k in keys:
            try:
                v = float(m.get(k))
            except (TypeError, ValueError):
                continue
            return v / 100 if v > 1 else v
        return None
    last = num("last_price_dollars", "last_price")
    if last:
        return last
    bid, ask = num("yes_bid_dollars", "yes_bid"), num("yes_ask_dollars", "yes_ask")
    return round((bid + ask) / 2, 4) if bid is not None and ask else None


def kalshi_markets(get: Callable[[str, dict], Any] | None = None) -> list[dict[str, Any]]:
    """Open Kalshi markets {"question","yes","end","url"}, listed once per run."""
    if "markets" in _KALSHI:
        return _KALSHI["markets"]
    if get is None:
        import requests

        def get(url: str, params: dict) -> Any:
            response = requests.get(url, params=params, timeout=20)
            response.raise_for_status()
            return response.json()
    out, cursor = [], ""
    for _ in range(KALSHI_PAGES):
        params = {"status": "open", "with_nested_markets": "true", "limit": 200}
        if cursor:
            params["cursor"] = cursor
        data = get(KALSHI_URL, params)
        for event in data.get("events") or []:
            for m in event.get("markets") or []:
                p = _price(m)
                if p is None:
                    continue
                title = _clean(m.get("title") or event.get("title"))
                sub = _clean(m.get("yes_sub_title") or m.get("subtitle"))
                out.append({"question": title + (f" ({sub})" if sub and sub.casefold() not in title.casefold() else ""),
                            "yes": p, "end": _clean(m.get("close_time") or m.get("expiration_time"))[:10],
                            "url": f"https://kalshi.com/markets/{_clean(event.get('series_ticker') or event.get('event_ticker')).casefold()}",
                            "venue": "Kalshi"})
        cursor = _clean(data.get("cursor"))
        if not cursor:
            break
    _KALSHI["markets"] = out
    return out


def judge_prompt(question: str, deadline: str, market: Mapping[str, Any]) -> str:
    return ("A: " + _clean(question) + " (by " + _clean(deadline)[:10] + ")\nB: " + market["question"]
            + " (market ends " + market["end"] + ")\nDo A and B ask about the same event, so that one resolving YES "
              "almost certainly means the other does, with deadlines within about a month? "
              'Return JSON {"same": true|false}.')


def kalshi_on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_KALSHI", "1").strip().casefold() not in {"0", "false", "no"}


def lookup(question: str, deadline: str, judge: Callable[[str], Any] | None,
           search: Callable[[str], Any] | None = None,
           kalshi_get: Callable[[str, dict], Any] | None = None) -> dict[str, Any]:
    """{"matched": bool, ...}. Never raises."""
    if not _clean(question):
        return {"matched": False, "reason": "no question"}
    try:
        from services import blind_mode
        if blind_mode.on():
            return {"matched": False, "reason": "blind run"}
    except Exception:
        pass
    want = words(question)
    query = " ".join(sorted(want, key=len, reverse=True)[:6])
    found: list[dict[str, Any]] = []
    errors = []
    try:
        found += [dict(m, venue="Polymarket") for m in markets((search or default_search)(query))]
    except Exception as error:
        errors.append("polymarket:" + type(error).__name__)
    if kalshi_on():
        try:
            found += kalshi_markets(kalshi_get)
        except Exception as error:
            errors.append("kalshi:" + type(error).__name__)
    if not found and errors:
        return {"matched": False, "reason": "search failed:" + ",".join(errors)}
    scored = sorted(((len(want & words(m["question"])) / max(1, len(want)), m) for m in found), key=lambda x: -x[0])
    for overlap, m in scored[:3]:
        if overlap < MIN_OVERLAP:
            break
        if judge is None:
            return {"matched": False, "reason": "no judge to confirm a match", "candidate": m["question"]}
        try:
            answer = judge(judge_prompt(question, deadline, m))
            data = json.loads(re.search(r"\{.*\}", answer, re.S).group(0)) if isinstance(answer, str) else answer
        except Exception:
            continue
        if data.get("same") is True:
            shaded = shade(m["yes"])
            return {"matched": True, "version": VERSION, "venue": m.get("venue", "Polymarket"),
                    "market_question": m["question"], "market_url": m["url"],
                    "market_end": m["end"], "market_probability": round(m["yes"], 4), "market_shaded": shaded}
    return {"matched": False, "reason": "no matching open market", "searched": query}


def apply(card: dict[str, Any], found: Mapping[str, Any]) -> dict[str, Any]:
    card["market_prior"] = dict(found)
    p = card.get("probability")
    if found.get("matched") and isinstance(p, (int, float)):
        card["blended_probability"] = round((float(p) + float(found["market_shaded"])) / 2, 3)
    return card
