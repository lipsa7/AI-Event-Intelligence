"""Predictability gate: would other models write this insight from the bare news? (v13.36, 6 Dec 2026)

Why
---
On 23 Nov, 6 of 8 ideas were already published by law firms and policy outlets. The embedding novelty check
compares a candidate with what HAS been published; it cannot see what any model, and so any analyst drafting with
one, would write tomorrow. Research report of 6 Dec (task wf-7e6dbcf8):
* "Artificial Hivemind" (Jiang et al., arXiv 2510.22954, NeurIPS 2025): responses of DIFFERENT model families had
  average pairwise similarity 0.71-0.82; within one model, average similarity exceeded 0.8 in 79% of cases even at
  temperature 1.0. (The size of the effect is disputed - Schaeffer et al., arXiv 2609.33936 - not its direction.)
* Law firms draft with the same models (ILTA 2025 Tech Survey: 68% of about 600 firms use Microsoft 365 Copilot).
So an idea that several fresh models produce from the headline and key facts alone is "model-predictable": it is
the obvious analysis, published or not.

How
---
Once per story, PREDICTIONS models (the outside judges on Groq's free plan, different families where available)
are given ONLY the story's headlines and consensus claims - not the filings, the fact table, the case library or
the parallel cases - and asked for the single most important non-obvious implication. A candidate whose meaning
is within the novelty threshold (semantic_novelty REVISE_AT, 0.80 - the duplicate line of Si et al.) of any of
those answers gets the problem "model_predictable" and stays a draft. No embeddings or no judge -> not checked,
recorded. Off with EVENT_INTELLIGENCE_PREDICTABILITY=0. Cost: PREDICTIONS short calls per story.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Mapping, Sequence

VERSION = "predictability-v1"
PREDICTIONS = 3


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_PREDICTABILITY", "1").strip().casefold() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def prompt(view: Mapping[str, Any]) -> str:
    labels = [_clean(l)[:200] for l in list(view.get("labels") or [])[:2]]
    claims = [_clean(c.get("claim"))[:240] for c in view.get("claims") or [] if isinstance(c, Mapping) and _clean(c.get("claim"))]
    return ("NEWS: " + " | ".join(labels)
            + ("\nWHAT COVERAGE SAYS:\n" + "\n".join(f"- {c}" for c in claims[:5]) if claims else "")
            + "\n\nAs a strategy analyst, what is the single most important non-obvious implication of this news for "
              "a named company, regulator or court? Two sentences at most, no preamble.")


def predictions(view: Mapping[str, Any], asks: Sequence[Callable[[str], Any]], n: int = PREDICTIONS) -> list[str]:
    """What fresh models say from the bare news; asks are tried in turn until n answers (failures skipped)."""
    out: list[str] = []
    if not asks:
        return out
    text = prompt(view)
    for i in range(n * 2):
        if len(out) >= n:
            break
        try:
            answer = asks[i % len(asks)](text)
        except Exception:
            continue
        answer = _clean(answer if isinstance(answer, str) else (answer or {}).get("text", "") if isinstance(answer, Mapping) else answer)
        if len(answer.split()) >= 6:
            out.append(answer[:600])
    return out


def check(candidate_text: str, predicted: Sequence[str], service: Any = None) -> dict[str, Any]:
    """{"checked", "max", "nearest", "predictable"} - by meaning, with the same embeddings as the novelty check."""
    from services import semantic_novelty
    if not predicted:
        return {"checked": False, "reason": "no_predictions"}
    refs = [{"kind": "model prediction", "text": p} for p in predicted]
    result = semantic_novelty.check(candidate_text, refs, service=service)
    if not result.get("checked"):
        return result
    revise_at, _ = semantic_novelty.thresholds()
    return {"checked": True, "version": VERSION, "max": result["max"], "nearest": result["nearest"][:1],
            "predictable": result["max"] >= revise_at}
