"""Calibration of the checklist judge to the owner's labels (v13.49, 24 Dec 2026).

Research report of 24 Dec: map a judge's answers to human labels with a small logistic layer - it beats raw
judgments from about 20 labels (Maia Polo et al., "Bridge", arXiv 2508.12792) - and learn from blind PAIRWISE
choices, which agree with experts far better than 0-10 scores (HypoArena, arXiv 2607.15766: Kendall tau 0.90;
PairS, arXiv 2403.16950). One model learns from both:
- a rated idea: features x, label 1 when its rating is at or above the show floor (5/10);
- a pairwise choice: features x_winner - x_loser, label 1, no intercept (Bradley-Terry with covariates).
Trusted (used to rank) only when it beats guessing on HELD-OUT labels (40% held out, Husain's split): on rated ideas,
kappa above 0 and accuracy at least the majority rate + 0.02 with the Wilson lower bound above 0.5; or on pairs,
accuracy whose Wilson lower bound is above 0.5. Raw agreement alone is never enough ("Reliability without
Validity", arXiv 2606.19544). Until then the checklist only orders unrated ideas and is shown as labels.
"""
from __future__ import annotations

import json
import math
import os
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

VERSION = "checklist-calibration-v1"
PATH_ENV = "EVENT_INTELLIGENCE_CHECKLIST_CALIBRATION"
TEST_SHARE = 0.4
MIN_TEST = 30
L2 = 1.0


def path() -> Path:
    return Path(os.getenv(PATH_ENV) or Path(__file__).resolve().parents[1] / "data" / "checklist_calibration.json")


def fit(points: Sequence[tuple[Sequence[float], int]], pairs: Sequence[tuple[Sequence[float], Sequence[float]]],
        steps: int = 60) -> tuple[list[float], float]:
    """Newton's method, L2 on the weights (not the intercept). pairs are (winner_features, loser_features)."""
    rows, ys, has_bias = [], [], []
    for x, y in points:
        rows.append(list(x)), ys.append(float(y)), has_bias.append(1.0)
    for win, lose in pairs:
        rows.append([a - b for a, b in zip(win, lose)]), ys.append(1.0), has_bias.append(0.0)
        rows.append([b - a for a, b in zip(win, lose)]), ys.append(0.0), has_bias.append(0.0)   # symmetric
    if not rows:
        return [], 0.0
    design = np.hstack([np.asarray(rows, dtype=float), np.asarray(has_bias)[:, None]])
    t = np.asarray(ys)
    w = np.zeros(design.shape[1])
    penalty = np.eye(design.shape[1]) * L2
    penalty[-1, -1] = 0.0
    for _ in range(steps):
        p = 1.0 / (1.0 + np.exp(-np.clip(design @ w, -30, 30)))
        gradient = design.T @ (p - t) + penalty @ w
        hessian = design.T @ (design * (p * (1 - p))[:, None]) + penalty
        step = np.linalg.solve(hessian + 1e-9 * np.eye(len(w)), gradient)
        w -= step
        if np.max(np.abs(step)) < 1e-8:
            break
    return [float(v) for v in w[:-1]], float(w[-1])


def probability(model: Mapping[str, Any], x: Sequence[float]) -> float:
    z = sum(w * v for w, v in zip(model["weights"], x)) + model["bias"]
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def wilson_low(hits: float, n: int, z: float = 1.96) -> float:
    if n <= 0:
        return 0.0
    p = hits / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def kappa(pred: Sequence[int], truth: Sequence[int]) -> float | None:
    from services.par_calibration import kappa as _k
    return _k(pred, truth)


def evaluate(points: Sequence[tuple[Sequence[float], int]], pairs: Sequence[tuple[Sequence[float], Sequence[float]]],
             seed: int = 24) -> dict[str, Any]:
    rng = random.Random(seed)
    pi = list(range(len(points)))
    qi = list(range(len(pairs)))
    rng.shuffle(pi), rng.shuffle(qi)
    pt, qt = pi[:round(len(pi) * TEST_SHARE)], qi[:round(len(qi) * TEST_SHARE)]
    train_p = [points[i] for i in pi if i not in set(pt)]
    train_q = [pairs[i] for i in qi if i not in set(qt)]
    model = dict(zip(("weights", "bias"), fit(train_p, train_q)))
    out: dict[str, Any] = {"test_rated": len(pt), "test_pairs": len(qt)}
    if pt and model["weights"]:
        truth = [points[i][1] for i in pt]
        pred = [1 if probability(model, points[i][0]) >= 0.5 else 0 for i in pt]
        hits = sum(1 for a, b in zip(pred, truth) if a == b)
        majority = max(sum(truth), len(truth) - sum(truth)) / len(truth)
        out.update(rated_accuracy=round(hits / len(pt), 3), rated_majority=round(majority, 3),
                   rated_kappa=kappa(pred, truth), rated_wilson_low=round(wilson_low(hits, len(pt)), 3))
    if qt and model["weights"]:
        hits = sum(1 for i in qt if probability(model, pairs[i][0]) > probability(model, pairs[i][1]))
        out.update(pair_accuracy=round(hits / len(qt), 3), pair_wilson_low=round(wilson_low(hits, len(qt)), 3))
    rated_ok = (out.get("test_rated", 0) >= MIN_TEST and (out.get("rated_kappa") or 0) > 0
                and out.get("rated_accuracy", 0) >= out.get("rated_majority", 1) + 0.02
                and out.get("rated_wilson_low", 0) > 0.5)
    pairs_ok = out.get("test_pairs", 0) >= MIN_TEST and out.get("pair_wilson_low", 0) > 0.5
    out["trusted"] = bool(rated_ok or pairs_ok)
    out["why"] = ("beats guessing on held-out rated ideas" if rated_ok else "beats chance on held-out pairs"
                  if pairs_ok else f"not yet: needs {MIN_TEST}+ held-out labels that beat guessing")
    return out


def build(points, pairs) -> dict[str, Any]:
    check = evaluate(points, pairs)
    weights, bias = fit(points, pairs)
    return {"version": VERSION, "weights": weights, "bias": bias, "rated": len(points), "pairs": len(pairs),
            "evaluation": check, "trusted": check["trusted"], "fitted_at": datetime.now(timezone.utc).isoformat()}


def save(model: Mapping[str, Any]) -> Path:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(model, indent=1), encoding="utf-8")
    return target


_LOADED: dict[str, Any] = {}


def load() -> dict[str, Any] | None:
    target = path()
    key = str(target)
    try:
        stamp = target.stat().st_mtime
    except OSError:
        return None
    if _LOADED.get("key") != (key, stamp):
        try:
            _LOADED.update(key=(key, stamp), model=json.loads(target.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return None
    model = _LOADED.get("model")
    return model if isinstance(model, dict) and model.get("version") == VERSION else None


def trusted_estimate(checklist: Mapping[str, Any] | None) -> float | None:
    """0-10 quality estimate (5 = the show floor) from a trusted calibration, else None."""
    from services import checklist_judge
    model = load()
    x = checklist_judge.features(checklist)
    if not model or not model.get("trusted") or x is None or len(x) != len(model.get("weights") or []):
        return None
    return round(10.0 * probability(model, x), 2)
