"""Rank ideas by how likely the owner is to rate them good, learned from the ratings file (v13.45, 14 Dec 2026).

Owner requirement 3: "A ranking that learns from ratings. The owner's 90 rated ideas plus my ratings train the
ranking model. It's tested on ideas it wasn't trained on, and its agreement is reported, so you can see whether
it ranks well or not."

How it works, in plain words
----------------------------
* Training data: every row of data/insight_review_90.csv with a rating - the owner's (my_rating) and the
  reviewer's (your_rating, Claude's ratings after each run). "good", or a review score of 7/10 or more, counts as
  good; "explanatory/speculative" and "generic restatement" count as not good.
* What the model looks at (features): things that can be read from the idea's own text with no model call -
  a number, a date, how many named parties, length, a dated yes/no call, cause-and-effect words, hedging words,
  stock phrases, a reference to a filing or a section, a contrast with what others say, a named reader.
* Model: logistic regression (a weighted sum of the features turned into a 0-1 probability), the same small
  fitting routine as services/par_calibration.py.
* Testing on ideas it was not trained on: 5-fold cross-validation - the ratings are split into five parts; the
  model is trained on four and scores the fifth, five times, so every rated idea is scored by a model that never
  saw it. Reported: AUC (the chance that a randomly picked good idea is scored above a randomly picked not-good
  one; 0.5 is guessing, 1.0 is perfect), accuracy at 0.5 against always guessing the commoner label, and how
  many ratings it learned from.
* It is retrained at the start of every ranking from the file as it is then, so a rating added after one run is
  used by the next run with no extra step.
"""
from __future__ import annotations

import csv
import os
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

VERSION = "idea-ranker-v1"
DEFAULT_LABELS = Path(__file__).resolve().parents[1] / "data" / "insight_review_90.csv"
GOOD_SCORE = 7

_NUMBER = re.compile(r"(?<![A-Za-z])\$?\d[\d,]*(?:\.\d+)?\s*(?:%|percent|million|billion|thousand)?", re.I)
_YEAR_ONLY = re.compile(r"^(19|20)\d\d$")
_DATE = re.compile(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b|\b\d{4}-\d{2}-\d{2}\b"
                   r"|\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b", re.I)
_NAME = re.compile(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-zA-Z&]+(?:\s+[A-Z][a-zA-Z&]+)*")
_CALL = re.compile(r"\bwill\b[^.?]{0,160}\bby\s+(?:\d|end|mid|q[1-4]|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)",
                   re.I)
_MECHANISM = re.compile(r"\b(because|so that|which means|therefore|as a result|forces?|requires?|unless|until|"
                        r"if\b|only if|in turn|leaves)\b", re.I)
_HEDGE = re.compile(r"\b(may|might|could|potentially|possibly|likely|suggests?|appears?)\b", re.I)
_STOCK = re.compile(r"\b(landscape|underscores?|highlights?|signals?|paradigm|ecosystem|navigat\w+|evolving|"
                    r"crucial|pivotal|robust|leverag\w+|commoditiz\w+|neutraliz\w+|strategic(ally)?)\b", re.I)
_DOCUMENT = re.compile(r"(\bpara(graph)?\.?\s*\d|§|\bsection\s+\d|\bs\.\s*\d|\bpetition\b|\bcomplaint\b|\bfiling\b|"
                       r"\border\b|\bmotion\b|\bclause\b|\b10-[KQ]\b|\b8-K\b|\brule\b)", re.I)
_CONTRAST = re.compile(r"\b(not|rather than|instead|while|but|overlooks?|misses?|unlike|contrary)\b", re.I)
_READER = re.compile(r"\bfor\s+(?:[a-z-]+\s+){0,3}(investors?|counsel|lawyers?|companies|firms|buyers|developers|"
                     r"regulators|boards?|customers|lenders|insurers|startups|vendors)\b", re.I)

FEATURES = ("number", "date", "names", "length", "dated_call", "mechanism", "hedges", "stock_phrases", "document",
            "contrast", "named_reader")


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_IDEA_RANKER", "1").strip().casefold() not in {"0", "false", "no", "off"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def features(text: str) -> list[float]:
    text = _clean(text)
    words = max(1, len(text.split()))
    numbers = [m.group(0).strip() for m in _NUMBER.finditer(text)]
    numbers = [n for n in numbers if not _YEAR_ONLY.match(n.replace(",", ""))]
    names = {m.group(0) for m in _NAME.finditer(text)}
    return [
        1.0 if numbers else 0.0,
        1.0 if _DATE.search(text) else 0.0,
        min(len(names), 8) / 8.0,
        min(words, 120) / 120.0,
        1.0 if _CALL.search(text) else 0.0,
        min(len(_MECHANISM.findall(text)), 4) / 4.0,
        min(len(_HEDGE.findall(text)), 4) / 4.0,
        min(len(_STOCK.findall(text)), 4) / 4.0,
        1.0 if _DOCUMENT.search(text) else 0.0,
        min(len(_CONTRAST.findall(text)), 4) / 4.0,
        1.0 if _READER.search(text) else 0.0,
    ]


def _score_of(row: Mapping[str, Any]) -> int | None:
    m = re.match(r"review:\s*(\d+)/10", _clean(row.get("v7_outcome")))
    return int(m.group(1)) if m else None


def label_of(row: Mapping[str, Any]) -> int | None:
    """1 good, 0 not good, None not rated. The owner's label wins over the reviewer's."""
    for key in ("my_rating", "your_rating"):
        rating = _clean(row.get(key)).casefold()
        if rating:
            if rating == "good":
                return 1
            if rating in {"explanatory/speculative", "generic restatement", "not good", "bad"}:
                return 0
            m = re.match(r"(\d+)\s*/\s*10", rating)
            if m:
                return 1 if int(m.group(1)) >= GOOD_SCORE else 0
    score = _score_of(row)
    if score is not None:
        return 1 if score >= GOOD_SCORE else 0
    return None


def load_rows(path: str | os.PathLike | None = None) -> list[dict[str, str]]:
    target = Path(path or os.getenv("EVENT_INTELLIGENCE_RATINGS_FILE") or DEFAULT_LABELS)
    if not target.exists():
        return []
    with target.open(encoding="utf-8-sig", newline="") as handle:
        return [dict(r) for r in csv.DictReader(handle) if _clean(r.get("insight"))]


def _auc(probabilities: Sequence[float], y: Sequence[int]) -> float | None:
    pos = [p for p, v in zip(probabilities, y) if v == 1]
    neg = [p for p, v in zip(probabilities, y) if v == 0]
    if not pos or not neg:
        return None
    wins = sum(1.0 if a > b else 0.5 if a == b else 0.0 for a in pos for b in neg)
    return round(wins / (len(pos) * len(neg)), 3)


def train(rows: Sequence[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """The model and its agreement on ratings it was not trained on."""
    from services import par_calibration
    rows = load_rows() if rows is None else list(rows)
    data = [(features(r.get("insight")), label_of(r)) for r in rows]
    data = [(x, y) for x, y in data if y is not None]
    out: dict[str, Any] = {"version": VERSION, "ratings": len(data), "good": sum(y for _, y in data),
                           "features": list(FEATURES)}
    if len(data) < 10 or len({y for _, y in data}) < 2:
        out.update(trained=False, reason="fewer than 10 ratings, or only one kind of rating")
        return out
    x = [d[0] for d in data]
    y = [d[1] for d in data]
    held_out = par_calibration.cross_validate(x, y, folds=5)
    majority = max(sum(y), len(y) - sum(y)) / len(y)
    accuracy = sum(1 for p, v in zip(held_out, y) if (p >= 0.5) == bool(v)) / len(y)
    weights, bias = par_calibration.fit(x, y)
    auc = _auc(held_out, y)
    out.update(trained=True, weights=[round(w, 4) for w in weights], bias=round(bias, 4),
               held_out_auc=auc, held_out_accuracy=round(accuracy, 3), always_majority_accuracy=round(majority, 3),
               verdict=_verdict(auc, accuracy, majority))
    return out


def _verdict(auc: float | None, accuracy: float, majority: float) -> str:
    if auc is None:
        return "could not be tested"
    if auc >= 0.7 and accuracy > majority:
        return "ranks well"
    if auc >= 0.6:
        return "ranks only a little better than guessing - treat the order as rough; more ratings will improve it"
    return "ranks about as well as guessing - the order is not reliable yet; more ratings are needed"


def probability(model: Mapping[str, Any], text: str) -> float | None:
    if not model.get("trained"):
        return None
    from services import par_calibration
    return round(par_calibration._prob(model["weights"], model["bias"], features(text)), 4)


def agreement_line(model: Mapping[str, Any]) -> str:
    if not model.get("trained"):
        return f"Ranking model not trained: {model.get('reason', 'no ratings')} ({model.get('ratings', 0)} ratings)."
    return (f"Ranking model learned from {model['ratings']} ratings ({model['good']} good). On ideas it was not "
            f"trained on: AUC {model['held_out_auc']} (0.5 = guessing, 1.0 = perfect), accuracy "
            f"{model['held_out_accuracy']} vs {model['always_majority_accuracy']} for always guessing the commoner "
            f"rating. Verdict: it {model['verdict']}.")
