"""The variant view card, with a probability averaged over many forecasts (v13.33, 6 Dec 2026).

Why
---
Research report of 6 Dec: none of the top analysts is rated for novel ideas; they are rated for being right
in a checkable way, for being useful to a named reader's decision, and for having information first. In the
expert comparison of 6 Dec no expert piece on the Texas and Florida suits gave a single probability - the gap
the app can own. Two measured levers (Wilcox & Mandel 2023 review; Good Judgment): AGGREGATION and
RECALIBRATION, not more checklists or judges.

The card (one per kept candidate, drafts included):
  question and date - the consensus (what is already said) - our view and the specific information behind it -
  the trigger that settles it - probability and confidence - 3 signposts - what would prove us wrong.

The probability: the forecast question is asked SAMPLES times (default 6) round-robin over every model
available (Gemini, Groq's gpt-oss, the local model, Qwen from another developer), each time with the evidence
in a different order and WITHOUT the insight's own thesis (so the samples are not anchored on it). The
answers are averaged as log-odds and kept within 3-97%. They are NOT pushed away from 50% by default
(EXTREMIZE 1.0): Good Judgment's extremizing was built for human teams, and groups of language models are
usually overconfident already (Schoenegger et al., Science Advances; research report of 6 Dec, "minimal
design"), so pushing further would make that worse. Recalibrate only once enough cards have resolved to
measure the bias; EVENT_INTELLIGENCE_FORECAST_EXTREMIZE sets the factor. Confidence comes from the spread of the samples. The simple baseline for the track record is
the outside-view probability (the median "comparable events only" estimate of the diagnosticity check, else
the case library's); tools/forecast_scorecard.py compares the two Brier scores.

Every card is logged (drafts too, marked) in data/forecasts/cards.sqlite3 for scoring. Off with
EVENT_INTELLIGENCE_FORECAST_CARD=0; EVENT_INTELLIGENCE_FORECAST_SAMPLES sets the number of samples.
"""
from __future__ import annotations

import json
import math
import os
import re
import statistics
from typing import Any, Callable, Mapping, Sequence

VERSION = "forecast-card-v1"
SAMPLES = 6
EXTREMIZE = 1.0   # v13.33.1: off until resolved cards show which way the models are biased
FLOOR, CEILING = 0.03, 0.97
CARDS_DB = "data/forecasts/cards.sqlite3"


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_FORECAST_CARD", "1").strip() not in {"0", "false", "no"}


def samples() -> int:
    try:
        return max(1, min(12, int(os.getenv("EVENT_INTELLIGENCE_FORECAST_SAMPLES", "") or SAMPLES)))
    except ValueError:
        return SAMPLES


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _parse(answer: Any) -> Mapping[str, Any]:
    if isinstance(answer, Mapping):
        return answer
    text = str(answer or "").strip()
    match = re.search(r"\{.*\}", text, re.S)
    return json.loads(match.group(0) if match else text)


def contract(candidate: Mapping[str, Any]) -> dict[str, str]:
    raw = _m(candidate.get("forecast_contract")) or _m(_m(candidate.get("metadata")).get("forecast_contract"))
    return {k: _clean(raw.get(k)) for k in ("question", "deadline", "resolution_criteria")}


def evidence_lines(records: Sequence[Mapping[str, Any]], limit: int = 24) -> list[str]:
    """The records most useful to a forecaster first: filings, procedure, timeline, then the rest."""
    order = {"primary_document": 0, "rules": 1, "precedent": 2, "numbers": 3}
    rows = [r for r in records if isinstance(r, Mapping) and _clean(r.get("text"))]
    rows.sort(key=lambda r: order.get(_clean(r.get("gap_type")), 4))
    return [f"[{_clean(r.get('evidence_id'))}] {_clean(r.get('text'))[:420]}" for r in rows[:limit]]


# v13.37 (research report of 6 Dec, section 3b: Metaculus FutureEval - bots that weighted the status quo more heavily
# beat the Pros on such questions; about twice as many questions resolve No as Yes, consistent with Polymarket's
# 78.5% No share): every forecast starts from "what happens if nobody acts before the deadline?".
STATUS_QUO_LINE = ("First ask: what happens if nobody acts before the deadline? Courts, agencies and companies are "
                   "usually slower than announced, and most forecast questions resolve NO; move away from the "
                   "status quo only for a specific, scheduled reason in the evidence.")


def forecast_prompt(question: str, deadline: str, criteria: str, lines: Sequence[str], outside: str = "",
                    signposts: bool = False) -> str:
    return ("You are a careful forecaster. Estimate the probability that the answer to the QUESTION is YES.\n"
            "Start from the base rate of comparable events, then adjust for the specific evidence below; avoid "
            "0-5% and 95-100% unless the evidence settles it. Procedure entries are general rules, filings are "
            "requests or allegations, not findings.\n"
            + STATUS_QUO_LINE + "\n"
            + (f"OUTSIDE VIEW (from recorded outcomes of comparable cases): {_clean(outside)[:400]}\n" if _clean(outside) else "")
            + f"\nQUESTION: {question}\nDEADLINE: {deadline}\nRESOLVES BY: {criteria}\n\nEVIDENCE:\n" + "\n".join(lines)
            + '\n\nReturn JSON {"probability":0.0,"reason":"one sentence naming the evidence that moved you most"'
            + (',"signposts":[{"event":"an observable event before the deadline","moves":"up|down","why":""}],'
               '"would_prove_wrong":"the observation that would show this forecast was wrong"' if signposts else "")
            + "}.")


def _rotate(lines: Sequence[str], k: int) -> list[str]:
    lines = list(lines)
    if not lines:
        return lines
    k %= len(lines)
    return lines[k:] + lines[:k]


def _logit(p: float) -> float:
    return math.log(p / (1 - p))


def extremize_factor() -> float:
    try:
        return max(0.5, min(2.5, float(os.getenv("EVENT_INTELLIGENCE_FORECAST_EXTREMIZE", "") or EXTREMIZE)))
    except ValueError:
        return EXTREMIZE


def aggregate(probabilities: Sequence[float], extremize: float | None = None) -> dict[str, Any]:
    extremize = extremize_factor() if extremize is None else extremize
    ps = [min(0.99, max(0.01, float(p))) for p in probabilities]
    mean_logit = statistics.fmean(_logit(p) for p in ps)
    value = 1 / (1 + math.exp(-extremize * mean_logit))
    value = min(CEILING, max(FLOOR, value))
    spread = max(ps) - min(ps)
    confidence = "high" if spread <= 0.15 and len(ps) >= 4 else "medium" if spread <= 0.30 and len(ps) >= 3 else "low"
    return {"probability": round(value, 3), "extremize": extremize, "plain_average": round(statistics.fmean(ps), 3),
            "spread": round(spread, 3), "n": len(ps), "confidence": confidence}


def ensemble(question: str, deadline: str, criteria: str, records: Sequence[Mapping[str, Any]],
             asks: Sequence[tuple[str, Callable[[str], Any]]], n: int | None = None, outside: str = "") -> dict[str, Any]:
    n = n or samples()
    lines = evidence_lines(records)
    answers, signposts, prove_wrong, failed = [], [], "", 0
    misses: dict[str, int] = {}
    usable = list(asks)
    if not usable or not question:
        return {"checked": False, "reason": "no model" if not usable else "no forecast question"}
    step = max(1, len(lines) // max(1, n))
    for i in range(n * 2):   # failures do not count toward n; at most 2n attempts
        if len(answers) >= n or not usable:
            break
        name, ask = usable[i % len(usable)]
        want_signposts = not signposts
        try:
            data = _parse(ask(forecast_prompt(question, deadline, criteria, _rotate(lines, i * step), outside,
                                              signposts=want_signposts)))
            p = float(data.get("probability"))
            if not 0.0 <= p <= 1.0:
                raise ValueError("probability out of range")
        except Exception:
            failed += 1
            misses[name] = misses.get(name, 0) + 1
            if misses[name] >= 2:   # a model that fails twice (rate limit, no key) is not asked again this card
                usable = [(n_, a_) for n_, a_ in usable if n_ != name]
            continue
        answers.append({"model": name, "probability": round(p, 3), "reason": _clean(data.get("reason"))[:240]})
        if want_signposts:
            rows = [s for s in data.get("signposts") or [] if isinstance(s, Mapping) and _clean(s.get("event"))]
            signposts = [{"event": _clean(s.get("event"))[:200], "moves": _clean(s.get("moves"))[:6],
                          "why": _clean(s.get("why"))[:200]} for s in rows[:3]]
            prove_wrong = _clean(data.get("would_prove_wrong"))[:300]
    if not answers:
        return {"checked": False, "reason": f"no model answered ({failed} failed)"}
    by_family = family_values(answers)
    if len(by_family) >= 2:
        # v13.44 (insight report of 14 Dec, mechanism 6): samples of one model share its blind spots, so each model
        # family is first combined, then the MEDIAN across families is taken (Schoenegger et al., Science Advances
        # 2024: the median of 12 LLMs matched 925 human forecasters). Before, every sample counted alike, so the
        # family asked most often decided the card.
        pooled = aggregate([statistics.median(by_family.values())])
        pooled.update(plain_average=round(statistics.fmean(a["probability"] for a in answers), 3),
                      spread=round(max(by_family.values()) - min(by_family.values()), 3), n=len(answers),
                      families={k: round(v, 3) for k, v in by_family.items()}, method="median_of_families")
        # aggregate() saw one value, so its confidence was always "low": judged here from the families' spread
        spread = pooled["spread"]
        pooled["confidence"] = ("high" if spread <= 0.15 and len(by_family) >= 3 else
                                "medium" if spread <= 0.30 else "low")
    else:
        pooled = dict(aggregate([a["probability"] for a in answers]), method="one_family")
    return dict(pooled, checked=True, answers=answers, failed=failed,
                models=sorted({a["model"] for a in answers}), signposts=signposts, would_prove_wrong=prove_wrong)


def family(model: str) -> str:
    name = _clean(model).casefold()
    if "gemini" in name or "gemma" in name:
        return "google"
    if "gpt" in name or name.startswith("openai"):
        return "openai"
    if "qwen" in name or "other" in name:
        return "alibaba"
    if "llama" in name:
        return "meta"
    return name or "unknown"


def family_values(answers: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    """Each family's samples pooled on the log-odds scale (no extremizing) into one probability."""
    groups: dict[str, list[float]] = {}
    for a in answers:
        groups.setdefault(family(a.get("model")), []).append(min(0.99, max(0.01, float(a["probability"]))))
    return {k: 1 / (1 + math.exp(-statistics.fmean(_logit(p) for p in v))) for k, v in groups.items()}


def market_references(analysis: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Prediction-market results with a percentage in their text; shown beside the card, not matched to it."""
    out = []
    for row in analysis or []:
        row = _m(row)
        snippet = _clean(row.get("snippet"))
        if _clean(row.get("angle")) == "market" and "%" in snippet:
            out.append({"title": _clean(row.get("title"))[:80], "says": snippet[:240], "url": _clean(row.get("url"))})
    return out[:2]


def baseline(candidate: Mapping[str, Any], view: Mapping[str, Any]) -> tuple[float | None, str]:
    outside = _m(_m(candidate.get("metadata")).get("variant_diagnosticity")).get("outside")
    if isinstance(outside, (int, float)) and 0 < outside < 1:
        return round(float(outside), 3), "outside view (median 'comparable events only' estimate)"
    lib = _m(_m(view.get("library_outside_view")).get("retrieved")) or _m(_m(view.get("library_outside_view")).get("library"))
    for key in ("probability", "rate", "share"):
        value = lib.get(key)
        if isinstance(value, (int, float)) and 0 < value < 1:
            return round(float(value), 3), "case library outside view"
    return None, "no base rate available"


MIN_RESOLVED_FOR_CALIBRATION = 50
_CALIBRATION: dict[str, Any] = {}


def calibration(db_path: str = CARDS_DB, refresh: bool = False) -> dict[str, Any]:
    """v13.46 (research of 13 Dec, item 8; AIA Forecaster report: extremizing is a special case of Platt scaling):
    once MIN_RESOLVED_FOR_CALIBRATION cards have resolved, fit logit(final) = a + b * logit(raw) on them (Platt
    scaling - b above 1 means the models were too timid, below 1 too sure) and apply it to every new card. Before
    that, nothing is changed and the card says how many more resolutions are needed. Fitted once per run."""
    if _CALIBRATION.get(db_path) is not None and not refresh:
        return _CALIBRATION[db_path]
    out: dict[str, Any] = {"fitted": False, "resolved": 0, "needs": MIN_RESOLVED_FOR_CALIBRATION}
    try:
        from pathlib import Path as _P
        if _P(db_path).exists():
            from services.forecast_store import ForecastStore
            pairs = []
            for row in ForecastStore(db_path).list():
                if row.get("outcome") is None:
                    continue
                payload = _m(row.get("payload"))
                raw = payload.get("raw_probability", payload.get("probability"))
                if isinstance(raw, (int, float)) and 0 < raw < 1:
                    pairs.append((float(raw), int(row["outcome"])))
            out["resolved"] = len(pairs)
            if len(pairs) >= MIN_RESOLVED_FOR_CALIBRATION and len({o for _, o in pairs}) == 2:
                from services import par_calibration
                weights, bias = par_calibration.fit([[_logit(min(0.99, max(0.01, p)))] for p, _ in pairs],
                                                    [o for _, o in pairs], l2=0.01, steps=200)
                out.update(fitted=True, a=round(bias, 4), b=round(weights[0], 4))
    except Exception as error:
        out["error"] = type(error).__name__
    _CALIBRATION[db_path] = out
    return out


def calibrated(probability: float, cal: Mapping[str, Any]) -> float:
    if not cal.get("fitted"):
        return probability
    p = min(0.99, max(0.01, float(probability)))
    value = 1 / (1 + math.exp(-(float(cal["a"]) + float(cal["b"]) * _logit(p))))
    return round(min(CEILING, max(FLOOR, value)), 3)


def build(candidate: Mapping[str, Any], view: Mapping[str, Any], records: Sequence[Mapping[str, Any]],
          asks: Sequence[tuple[str, Callable[[str], Any]]], n: int | None = None) -> dict[str, Any]:
    deal = contract(candidate)
    vp = _m(candidate.get("variant_perception")) or _m(_m(candidate.get("metadata")).get("variant_perception"))
    by_id = {_clean(r.get("evidence_id")): r for r in records if isinstance(r, Mapping)}
    cited = [e for e in candidate.get("supporting_evidence_ids") or [] if _clean(e) in by_id]
    anchors = [i for i in cited if _clean(by_id[i].get("gap_type")) in {"primary_document", "rules", "precedent", "numbers"}]
    outside_text = _clean(_m(view.get("library_outside_view")).get("text"))
    # v13.42 (research report of 7 Dec): base rates printed as "n of N, median, range, source" on every card
    rates = [_clean(r.get("text")) for r in view.get("base_rates") or [] if isinstance(r, Mapping) and _clean(r.get("text"))]
    usable = [r for r in rates if "too few cases" not in r]   # v13.42.3: not a base rate, so not an outside view
    if usable:
        outside_text = (outside_text + " " + " ".join(usable[:3])).strip()
    result = ensemble(deal["question"], deal["deadline"], deal["resolution_criteria"], records, asks, n, outside_text)
    base, base_source = baseline(candidate, view)
    card = {
        "version": VERSION,
        "question": deal["question"], "deadline": deal["deadline"], "resolves_by": deal["resolution_criteria"],
        "consensus": _clean(vp.get("consensus_quote")) or _clean(view.get("consensus"))[:400],
        "our_view": _clean(candidate.get("insight") or candidate.get("text"))[:600],
        "information_behind_it": [{"evidence_id": i, "text": _clean(by_id[i].get("text"))[:300]} for i in (anchors or cited)[:3]],
        "why_others_miss_it": _clean(vp.get("why_consensus_misses_it"))[:400],
        "trigger": deal["resolution_criteria"] or deal["question"],
        "single_model_probability": vp.get("forecast_probability"),
        "baseline_probability": base, "baseline_source": base_source,
        "market_references": market_references(view.get("analysis") or []),
        "base_rates": rates[:3],
    }
    if result.get("checked"):
        card.update({k: result[k] for k in ("probability", "plain_average", "spread", "n", "confidence", "models",
                                            "answers", "failed")})
        # v13.46: adjusted by what resolved cards showed, once enough have resolved (Platt scaling)
        cal = calibration()
        card["calibration"] = {k: v for k, v in cal.items() if k != "error"}
        if cal.get("fitted") and isinstance(card.get("probability"), (int, float)):
            card["raw_probability"] = card["probability"]
            card["probability"] = calibrated(card["probability"], cal)
        card["signposts"] = result.get("signposts") or []
        card["would_prove_wrong"] = result.get("would_prove_wrong") or _clean(vp.get("load_bearing_assumption"))
    else:
        card.update({"probability": None, "reason": result.get("reason"), "signposts": [],
                     "would_prove_wrong": _clean(vp.get("load_bearing_assumption"))})
    # v13.34: what the named reader should do (expert comparison of 6 Dec: Cloud Security Alliance scored 7 by
    # turning its points into actions for one kind of reader). One call to the first model that answers.
    from services import variant_view as _vv
    card["reader"] = _vv.reader()
    card["reader_action"], card["act_by"] = "", ""
    for _, ask in asks:
        try:
            data = _parse(ask(action_prompt(card)))
            card["reader_action"], card["act_by"] = _clean(data.get("action"))[:300], _clean(data.get("by"))[:40]
            if card["reader_action"]:
                break
        except Exception:
            continue
    card["complete"] = bool(card["question"] and card["deadline"] and card.get("probability") is not None
                            and len(card["signposts"]) >= 2 and card["would_prove_wrong"])
    return card


def action_prompt(card: Mapping[str, Any]) -> str:
    return ("READER: " + _clean(card.get("reader")) + "\nINSIGHT: " + _clean(card.get("our_view"))[:600]
            + "\nFORECAST: " + _clean(card.get("question")) + " (by " + _clean(card.get("deadline"))[:10] + ")"
            + ("\nSIGNPOSTS: " + "; ".join(_clean(s.get("event")) for s in card.get("signposts") or []) if card.get("signposts") else "")
            + "\n\nWhat ONE concrete thing should this reader do now, and by when, given this insight? A specific "
              "action (review a named clause type, change a named claim, set a monitoring trigger, prepare a fallback), "
              'not general advice. Return JSON {"action":"","by":"YYYY-MM-DD or an event"}.')


def text(card: Mapping[str, Any]) -> str:
    """The card as plain text (report and test output)."""
    if not card:
        return ""
    p = card.get("probability")
    lines = [f"QUESTION: {card.get('question')} (by {_clean(card.get('deadline'))[:10]})",
             f"ALREADY SAID: {card.get('consensus') or 'nothing found'}",
             f"OUR VIEW: {card.get('our_view')}"]
    for info in card.get("information_behind_it") or []:
        lines.append(f"  BASED ON [{info['evidence_id']}]: {info['text']}")
    lines.append(f"SETTLED BY: {card.get('trigger')}")
    if p is not None:
        lines.append(f"PROBABILITY: {round(100 * p)}% (confidence {card.get('confidence')}; {card.get('n')} forecasts "
                     f"from {', '.join(card.get('models') or [])}, spread {round(100 * card.get('spread', 0))} points"
                     + (f"; base rate {round(100 * card['baseline_probability'])}%" if card.get("baseline_probability") else "")
                     + ")")
        cal = _m(card.get("calibration"))   # v13.46
        if cal.get("fitted"):
            lines.append(f"  ADJUSTED by {cal.get('resolved')} resolved forecasts (Platt scaling): models said "
                         f"{round(100 * card.get('raw_probability', p))}%")
        elif cal:
            lines.append(f"  NOT ADJUSTED YET: {cal.get('resolved', 0)} of {cal.get('needs')} forecasts resolved")
    else:
        lines.append(f"PROBABILITY: none ({card.get('reason')})")
    for s in card.get("signposts") or []:
        lines.append(f"  WATCH: {s['event']} -> {s['moves']} ({s['why']})")
    for rate in card.get("base_rates") or []:   # v13.42
        lines.append(f"  BASE RATE: {rate[:300]}")
    lines.append(f"WRONG IF: {card.get('would_prove_wrong') or 'not stated'}")
    if card.get("reader_action"):
        lines.append(f"FOR THE READER ({_clean(card.get('reader'))[:80]}...): {card['reader_action']}"
                     + (f" (by {card['act_by']})" if card.get("act_by") else ""))
    prior = card.get("market_prior") or {}
    if prior.get("matched"):   # v13.36
        line = (f"MARKET PRIOR: {round(100 * prior['market_probability'])}% on {prior.get('venue', 'Polymarket')} "
                f"(\"{prior['market_question'][:100]}\", ends {prior['market_end']}); shaded {round(100 * prior['market_shaded'])}%")
        if card.get("blended_probability") is not None:
            line += f"; card and market averaged: {round(100 * card['blended_probability'])}%"
        lines.append(line)
    for m in card.get("market_references") or []:
        lines.append(f"  MARKET ({m['title']}): {m['says']}")
    return "\n".join(lines)


def log(card: Mapping[str, Any], *, run_id: str, released: bool, db_path: str = CARDS_DB) -> str | None:
    """Every card with a probability goes to the cards ledger (drafts marked). Returns the forecast id."""
    if card.get("probability") is None:
        return None
    from services.forecast_store import ForecastStore
    store = ForecastStore(db_path)
    candidate = {"insight": card.get("our_view"), "forecast_contract": {
        "question": card.get("question"), "deadline": card.get("deadline"),
        "resolution_criteria": card.get("resolves_by") or card.get("trigger")},
        "metadata": {"forecast_card": dict(card), "card_released": released}}
    return store.register(run_id=run_id or "UNSAVED-RUN", candidate=candidate)["forecast_id"]


def scorecard(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Brier score of the cards against the simple base-rate forecast, on resolved cards that have both."""
    ours, base, released = [], [], []
    market, blend, ours_matched = [], [], []
    for row in rows:
        if row.get("outcome") is None:
            continue
        payload = _m(row.get("payload"))
        # v13.36: where a market matched, the card, the shaded market price and their average are scored too
        mp, bp = _m(payload.get("market_prior")).get("market_shaded"), payload.get("blended_probability")
        if isinstance(mp, (int, float)) and isinstance(bp, (int, float)) and isinstance(payload.get("probability"), (int, float)):
            o = int(row["outcome"])
            market.append((mp - o) ** 2)
            blend.append((bp - o) ** 2)
            ours_matched.append((payload["probability"] - o) ** 2)
        p, b = payload.get("probability"), payload.get("baseline_probability")
        if not isinstance(p, (int, float)) or not isinstance(b, (int, float)):
            continue
        outcome = int(row["outcome"])
        ours.append((p - outcome) ** 2)
        base.append((b - outcome) ** 2)
        released.append(bool(payload.get("released")))
    out = {"made": len(rows), "resolved_with_baseline": len(ours)}
    if ours:
        out.update({"brier_cards": round(statistics.fmean(ours), 3), "brier_base_rate": round(statistics.fmean(base), 3),
                    "cards_better_on": sum(1 for a, b in zip(ours, base) if a < b),
                    "released_resolved": sum(released)})
    if market:
        out.update({"with_market": len(market), "brier_cards_vs_market": round(statistics.fmean(ours_matched), 3),
                    "brier_market": round(statistics.fmean(market), 3), "brier_blend": round(statistics.fmean(blend), 3)})
    return out
