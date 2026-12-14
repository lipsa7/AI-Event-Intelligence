"""What a run cost in Gemini money (v13.43, 14 Dec 2026).

Why: the logs counted calls and tokens per stage but not per model or price, so a run's cost could only be
given as a range (all-Flash to all-Pro). This turns the per-model token counts into dollars and rupees.

Prices: Gemini API pricing page (ai.google.dev/pricing, read 14 Dec 2026), paid tier, USD per 1M tokens,
prompts up to 200k tokens. Cached input = the "context caching" price (implicit cache hits are billed at it).
Flex tier = half of Standard (ai.google.dev/gemini-api/docs/flex-inference: "priced at 50% of the standard
API"); the pricing page lists Pro's and 3 Flash Preview's Flex caching as "Same as Standard".
Google Search grounding: 5,000 free search requests a month shared across Gemini 3 models, then $14 per 1,000.
Models not on the page (gemini-3.5-flash, gemini-3.7-flash) are priced as 3.8 Flash and marked "assumed".
"""
from __future__ import annotations

import os
from datetime import date
from typing import Any, Mapping

SOURCE = "ai.google.dev/pricing, read 14 Dec 2026"
# model: (input, output incl. thinking, cached input) - Standard tier, through 31 Dec 2026
PRICES = {
    "gemini-3.1-pro-preview": (2.00, 12.00, 0.20),
    "gemini-3.8-flash": (0.75, 3.75, 0.075),
    "gemini-3.6-flash": (0.75, 3.75, 0.075),
    "gemini-3.5-flash-lite": (0.30, 2.50, 0.03),
    "gemini-3.1-flash-lite": (0.25, 1.50, 0.025),
    "gemini-3-flash-preview": (0.50, 3.00, 0.05),
}
# from 1 Jan 2027 (same page): 3.8 and 3.6 Flash double
PRICES_2027 = {"gemini-3.8-flash": (1.50, 7.50, 0.15), "gemini-3.6-flash": (1.50, 7.50, 0.15)}
ASSUMED = {"gemini-3.5-flash": "gemini-3.8-flash", "gemini-3.7-flash": "gemini-3.8-flash"}
FLEX_CACHE_SAME = {"gemini-3.1-pro-preview", "gemini-3-flash-preview"}
SEARCH_FREE_PER_MONTH = 5000
SEARCH_PER_1000 = 14.0
# rupees per dollar: set EVENT_INTELLIGENCE_USD_INR to today's rate; the default is the latest dated quote found
# (currencyconvert.online mid-market, 96.5) and goes stale
USD_INR_DEFAULT = 96.5


def usd_inr() -> float:
    try:
        return float(os.getenv("EVENT_INTELLIGENCE_USD_INR", "") or USD_INR_DEFAULT)
    except ValueError:
        return USD_INR_DEFAULT


def price(model: str, on: date | None = None) -> tuple[tuple[float, float, float], bool]:
    """((input, output, cached) USD per 1M, assumed?) for the Standard tier."""
    name = str(model or "").replace(" (flex)", "").strip().casefold()
    for prefix in ("models/",):
        name = name[len(prefix):] if name.startswith(prefix) else name
    assumed = name not in PRICES
    key = ASSUMED.get(name, name)
    if key not in PRICES:
        key, assumed = "gemini-3.1-pro-preview", True   # unknown model: priced as the dearest, never under-counted
    on = on or date.today()
    table = PRICES_2027 if on >= date(2027, 1, 1) and key in PRICES_2027 else PRICES
    return table.get(key, PRICES[key]), assumed


def cost_usd(model: str, row: Mapping[str, Any], on: date | None = None) -> float:
    """One per-model usage row (prompt_tokens, cached_tokens, output_tokens, thinking_tokens) in dollars.
    A model name ending " (flex)" is billed at half (caching kept at Standard where the page says so)."""
    (p_in, p_out, p_cache), _ = price(model, on)
    flex = str(model).endswith(" (flex)")
    prompt = int(row.get("prompt_tokens") or 0)
    cached = min(prompt, int(row.get("cached_tokens") or 0))   # Gemini counts cached tokens inside the prompt
    out = int(row.get("output_tokens") or 0) + int(row.get("thinking_tokens") or 0)
    base = str(model).replace(" (flex)", "").strip().casefold()
    half = 0.5 if flex else 1.0
    cache_rate = p_cache if (flex and base in FLEX_CACHE_SAME) else p_cache * half
    return ((prompt - cached) * p_in * half + cached * cache_rate + out * p_out * half) / 1_000_000


def run_cost(by_model: Mapping[str, Mapping[str, Any]], on: date | None = None) -> dict[str, Any]:
    rows = {m: round(cost_usd(m, r, on), 4) for m, r in (by_model or {}).items()}
    total = round(sum(rows.values()), 4)
    assumed = sorted({m for m in rows if price(m, on)[1]})
    return {"usd": total, "inr": round(total * usd_inr(), 2), "usd_inr": usd_inr(), "by_model_usd": rows,
            "assumed_prices": assumed, "source": SOURCE}


def lines(by_model: Mapping[str, Mapping[str, Any]], searches_this_month: int | None = None) -> list[str]:
    cost = run_cost(by_model)
    out = [f"Gemini cost of this run: ${cost['usd']:.2f} = Rs {cost['inr']:.0f} (at Rs {cost['usd_inr']} a dollar; "
           f"prices from {SOURCE})"]
    for model, row in sorted((by_model or {}).items()):
        prompt = int(row.get("prompt_tokens") or 0)
        cached = int(row.get("cached_tokens") or 0)
        out.append(f"  {model}: {int(row.get('calls') or 0)} calls, {prompt:,} prompt tokens "
                   f"({(100 * cached / prompt) if prompt else 0:.0f}% cached), "
                   f"{int(row.get('output_tokens') or 0) + int(row.get('thinking_tokens') or 0):,} output+thinking, "
                   f"${cost['by_model_usd'][model]:.3f}")
    if cost["assumed_prices"]:
        out.append("  (no listed price for " + ", ".join(cost["assumed_prices"]) + " - priced as a listed model)")
    if searches_this_month is not None:
        left = SEARCH_FREE_PER_MONTH - searches_this_month
        out.append(f"Google searches this month: {searches_this_month:,} of {SEARCH_FREE_PER_MONTH:,} free"
                   + (f" ({-left:,} over: ${-left * SEARCH_PER_1000 / 1000:.2f})" if left < 0 else ""))
    return out
