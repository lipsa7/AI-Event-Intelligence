"""Small statistics for the v13.35 evaluation tools: judge accuracy, corrected pass rates, pooled recall, sign test.

Sources (research report of 6 Dec):
* Wilson score interval - the interval tools/blind_pairs.py already uses for the "at par" rule.
* Rogan & Gladen (1978), "Estimating prevalence from the results of a screening test": a pass rate measured by an
  imperfect check is corrected with the check's true-positive rate (TPR) and true-negative rate (TNR):
  true rate = (observed + TNR - 1) / (TPR + TNR - 1). The report's point: "all checks pass" compounds judge
  error (ten checks that each wrongly fail a good idea 5% of the time pass a perfect idea only 0.95^10 = 60%
  of the time), so each judge's TPR and TNR must be measured on about 100 human labels before its pass rate
  is trusted.
* Pooled nugget recall (TREC RAG / AutoNuggetizer, Pradeep et al.): reliable when pooled over topics (Kendall
  tau 0.73-0.90 with human rankings) and noisy per topic (tau 0.3-0.4). So the score is the share of ALL vital
  expert points covered across the held-out topics, with a bootstrap interval over topics; per topic only the
  direction (better or worse than the last version) is used, in a sign test.
"""
from __future__ import annotations

import math
import random
from typing import Mapping, Sequence

Z95 = 1.959964


def wilson(successes: int, n: int, z: float = Z95) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 1.0
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def judge_rates(pairs: Sequence[tuple[bool, bool]]) -> dict[str, object]:
    """pairs of (check_passed, human_passed) -> TPR, TNR, agreement, with Wilson intervals."""
    pos = [c for c, h in pairs if h]
    neg = [c for c, h in pairs if not h]
    tp, tn = sum(1 for c in pos if c), sum(1 for c in neg if not c)
    out: dict[str, object] = {"labels": len(pairs), "human_pass": len(pos), "human_fail": len(neg),
                              "agreement": round((tp + tn) / len(pairs), 3) if pairs else None}
    out["tpr"] = round(tp / len(pos), 3) if pos else None
    out["tnr"] = round(tn / len(neg), 3) if neg else None
    out["tpr_95"] = tuple(round(x, 3) for x in wilson(tp, len(pos))) if pos else None
    out["tnr_95"] = tuple(round(x, 3) for x in wilson(tn, len(neg))) if neg else None
    return out


def corrected_rate(observed: float, tpr: float, tnr: float) -> float | None:
    """Rogan-Gladen: the true pass rate behind an observed one. None when the check is no better than chance."""
    youden = tpr + tnr - 1
    if youden <= 0.05:
        return None
    return round(min(1.0, max(0.0, (observed + tnr - 1) / youden)), 3)


def usable(rates: Mapping[str, object], min_each: int = 10) -> bool:
    """Enough labels on both sides to use a judge's rates (the report's start: about 50 pass and 50 fail
    overall; at least `min_each` of each for one check)."""
    return (int(rates.get("human_pass") or 0) >= min_each and int(rates.get("human_fail") or 0) >= min_each
            and rates.get("tpr") is not None and rates.get("tnr") is not None)


def pooled_recall(topics: Mapping[str, Sequence[float]]) -> float | None:
    """topic -> support of each vital nugget (1, 0.5 or 0) -> share of all vital nuggets covered."""
    values = [v for vs in topics.values() for v in vs]
    return round(sum(values) / len(values), 3) if values else None


def bootstrap_interval(topics: Mapping[str, Sequence[float]], draws: int = 2000, seed: int = 13) -> tuple[float, float] | None:
    """95% interval of the pooled recall, resampling whole topics (the unit that varies)."""
    names = [t for t, vs in topics.items() if vs]
    if len(names) < 2:
        return None
    rng = random.Random(seed)
    stats = []
    for _ in range(draws):
        pick = [names[rng.randrange(len(names))] for _ in names]
        values = [v for t in pick for v in topics[t]]
        stats.append(sum(values) / len(values))
    stats.sort()
    return round(stats[int(0.025 * draws)], 3), round(stats[int(0.975 * draws) - 1], 3)


def sign_test(wins: int, losses: int) -> float:
    """Two-sided exact binomial p-value for wins vs losses (ties left out)."""
    n = wins + losses
    if n == 0:
        return 1.0
    k = max(wins, losses)
    tail = sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n
    return round(min(1.0, 2 * tail), 4)
