"""Which ideas are shown, in what order, learned from the ratings (v13.45, 14 Dec 2026).

Owner's rule (14 Dec): a run always shows insights, best first; it shows only the strong ones - with a 6, a 5 and a 4
it shows the 6 and the 5, not the 4 - and it never hides a 6 to show a 4. Before, a draft with any problem left
after repair was hidden, and when every draft had one, the draft with the FEWEST problems was shown: on 14 Dec that
showed a 4 while a 5 was hidden, and the 23 Nov run hid its best idea (a 6).

How an idea is scored, 0-10 (every part is logged on the idea):
- learned: the ratings in data/insight_review_90.csv - the owner's (my_rating) and the reviewer's (your_rating,
  "review: N/10" in the notes) - by the k most similar rated ideas, weighted by similarity (k-nearest neighbours on
  TF-IDF words; plain code, no model call). Owner labels: good = 8, explanatory/speculative = 4, generic restatement
  = 2. Its leave-one-out agreement with the ratings is computed by agreement() and printed by the run tools, so it is
  never trusted silently. With 94 ratings it is a weak learner; every new rating improves it.
- checks: the code rubric's share of items met, times 10 (completeness, not quality).
- different (v13.47.2): how far the idea is from the published analysis, earlier insights and what fresh models
  write from the bare news (difference()) - so a complete but obvious idea no longer outranks a different one.
- the learned part counts only when its leave-one-out agreement beats always guessing the commoner rating
  (Learner.useful); on the 94 ratings of 14 Dec it did not, so the checks decided until more ratings arrive.
- the score is the mean of the parts available, minus 3 when a truth check failed (a quote, number or record not in
  the sources, or contradicted by them - such an idea is never ranked first while another exists) and minus 0.5 for
  each other open problem (at most 2).
- an earlier run's best idea on the same story keeps its review score and is shown, marked, until a new one beats it.

Shown (select): when quality can be estimated, every idea scoring at least SHOW_FLOOR (5), best first; while the
learned part does not beat guessing, the top SHOW_MAX (2) by checks, plus any rated earlier idea at or above the
floor; always at least one idea.
"""
from __future__ import annotations

import math
import os
import re
from collections import Counter
from typing import Any, Mapping, Sequence

VERSION = "quality-rank-v1"  # v13.47
LABEL_SCORES = {"good": 8.0, "explanatory/speculative": 4.0, "generic restatement": 2.0}
K = 5
TRUTH_PREFIXES = ("legal_quote_not_in_source", "number_not_in_", "number_off_story", "cites_unknown_record",
                  "contradicted_by_source", "link_quote_not_in_source", "date_not_in_primary", "section_not_in_primary",
                  "percent_not_in_filing", "price_not_in_snapshot", "benchmark_not_in_primary", "arithmetic_wrong")
_REVIEW = re.compile(r"review:\s*(\d+(?:\.\d+)?)/10")


def show_floor() -> float:
    try:
        return float(os.getenv("EVENT_INTELLIGENCE_SHOW_FLOOR", "") or 5.0)
    except ValueError:
        return 5.0


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _meta(item: Mapping[str, Any]) -> Mapping[str, Any]:
    meta = item.get("metadata")
    return meta if isinstance(meta, Mapping) else {}


def rating_of(row: Mapping[str, Any]) -> float | None:
    m = _REVIEW.search(_clean(row.get("v7_outcome")))
    if m:
        return float(m.group(1))
    return LABEL_SCORES.get(_clean(row.get("my_rating")).casefold())


def _words(text: str) -> Counter:
    return Counter(w for w in re.findall(r"[a-z0-9]{4,}", _clean(text).casefold()))


class Learner:
    """k-nearest-neighbour rating from the rated ideas."""

    def __init__(self, rows: Sequence[Mapping[str, Any]]) -> None:
        self.rows = [(r, rating_of(r)) for r in rows if _clean(r.get("insight"))]
        self.rows = [(r, s) for r, s in self.rows if s is not None]
        self.docs = [_words(r.get("insight")) for r, _ in self.rows]
        df = Counter(w for d in self.docs for w in d)
        self.n = len(self.docs) + 1
        self.idf = {w: math.log(self.n / (1 + c)) for w, c in df.items()}
        self.vecs = [self._vec(d) for d in self.docs]

    def _vec(self, counts: Counter) -> dict[str, float]:
        return {w: c * self.idf.get(w, math.log(self.n)) for w, c in counts.items()}

    @staticmethod
    def _cos(a: Mapping[str, float], b: Mapping[str, float]) -> float:
        dot = sum(v * b.get(w, 0.0) for w, v in a.items())
        norm = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
        return dot / norm if norm else 0.0

    def predict(self, text: str, skip: int | None = None) -> dict[str, Any] | None:
        target = self._vec(_words(text))
        own = _clean(text).casefold()
        sims = [(self._cos(target, v), i) for i, v in enumerate(self.vecs)
                if i != skip and _clean(self.rows[i][0].get("insight")).casefold() != own]
        sims = sorted((p for p in sims if p[0] > 0.05), reverse=True)[:K]
        if not sims:
            return None
        weight = sum(s for s, _ in sims)
        value = sum(s * self.rows[i][1] for s, i in sims) / weight
        return {"score": round(value, 2), "neighbours": len(sims), "similarity": round(sims[0][0], 3)}

    def useful(self) -> bool:
        """v13.47: the learned score counts only when it beats always guessing the commoner rating on ideas it was
        not trained on (leave-one-out). On the 94 ratings of 14 Dec it did not (0.606 vs 0.628), so the order then
        comes from the checks; it starts counting by itself once enough ratings make it better than guessing."""
        if not hasattr(self, "_useful"):
            a = self.agreement()
            self._useful = bool(a["agreement"] is not None and a["always_majority"] is not None
                                and a["checked"] >= 30 and a["agreement"] >= a["always_majority"] + 0.02)
        return self._useful

    def agreement(self) -> dict[str, Any]:
        """Leave-one-out: does the learner put each rated idea on the right side of SHOW_FLOOR?"""
        right = total = 0
        floor = show_floor()
        for i, (row, score) in enumerate(self.rows):
            guess = self.predict(_clean(row.get("insight")), skip=i)
            if guess is None:
                continue
            total += 1
            right += (guess["score"] >= floor) == (score >= floor)
        base = max(sum(1 for _, s in self.rows if s >= floor), sum(1 for _, s in self.rows if s < floor))
        return {"rated": len(self.rows), "checked": total, "agreement": round(right / total, 3) if total else None,
                "always_majority": round(base / len(self.rows), 3) if self.rows else None}


def load_learner() -> Learner:
    from services import par_check
    return Learner(par_check.load_labels(include_reviewer=True))


def difference(meta: Mapping[str, Any]) -> float | None:
    """v13.47.2: how different the idea is, 0-10, from evidence rather than taste - its closest match among the
    published analysis and earlier insights (semantic_novelty) and among what fresh models write from the bare news
    (predictability). At or above the near-copy line (EVENT_INTELLIGENCE_NOVELTY_BLOCK, 0.92) it scores 0; at 0.5
    cosine or less, 10; linear between. None when neither was measured."""
    closest = []
    for key in ("semantic_novelty", "predictability"):
        got = meta.get(key) if isinstance(meta.get(key), Mapping) else {}
        if got.get("checked") and got.get("max") is not None:
            closest.append(float(got["max"]))
    if not closest:
        return None
    try:
        from services import semantic_novelty
        _, block = semantic_novelty.thresholds()
    except Exception:
        block = 0.92
    top = max(closest)
    if top >= block:
        return 0.0
    if top <= 0.5:
        return 10.0
    return round(10.0 * (block - top) / (block - 0.5), 2)


def problems_of(item: Mapping[str, Any]) -> list[str]:
    meta = _meta(item)
    found = [p for p in (meta.get("variant_structure") or []) if _clean(p) and p not in {"ok", "premortem_risk_in_evidence"}]
    return [_clean(p) for p in found]


def score(item: Mapping[str, Any], learner: Learner | None = None) -> dict[str, Any]:
    meta = _meta(item)
    if meta.get("from_earlier_run"):
        value = float(meta.get("review_score") or 0)
        return {"score10": value, "parts": {"review": value}, "truth_failed": False, "basis": "rating"}
    parts: dict[str, Any] = {}
    learner = learner or load_learner()
    learned = learner.predict(_clean(item.get("insight") or item.get("text")))
    if learned:
        parts["learned_neighbours"] = learned["neighbours"]
        # used in the score only when it beats guessing (Learner.useful); always shown
        parts["learned" if learner.useful() else "learned_not_used"] = learned["score"]
    rubric = meta.get("rubric") if isinstance(meta.get("rubric"), Mapping) else {}
    if rubric.get("score") is not None:
        parts["checks"] = round(10 * float(rubric["score"]), 2)
    diff = difference(meta)
    if diff is not None:
        parts["different"] = diff
    available = [v for k, v in parts.items() if k in {"learned", "checks", "different"}]
    value = sum(available) / len(available) if available else 5.0
    problems = problems_of(item)
    truth = [p for p in problems if p.startswith(TRUTH_PREFIXES)]
    if truth:
        value -= 3.0
    value -= min(2.0, 0.5 * (len(problems) - len(truth)))
    parts["problems"] = problems
    # v13.47: what the number is. "learned+checks" is a quality estimate; "checks" is only how complete the idea is
    # (the rubric) - an idea rated 4 by a reader can score 8 on checks - so it is never shown as quality.
    basis = "learned+checks" if "learned" in parts else "checks"   # "checks" includes "different" when measured
    return {"score10": round(max(0.0, min(10.0, value)), 2), "parts": parts, "truth_failed": bool(truth),
            "basis": basis}


def rank(items: Sequence[Mapping[str, Any]], learner: Learner | None = None) -> list[dict[str, Any]]:
    """Every item with its score in metadata["quality_rank"], best first; a truth failure never first while another
    item exists."""
    learner = learner or load_learner()
    out = []
    for item in items:
        result = score(item, learner)
        meta = dict(_meta(item))
        meta["quality_rank"] = result
        out.append(dict(item, metadata=meta))
    # a known rating and a learned estimate are on the reader's scale; a checks-only number is not, so rated and
    # estimated ideas are compared by score, and checks-only ideas follow a rated idea of the same story
    any_rated = any(_meta(o)["quality_rank"]["basis"] == "rating" for o in out)   # (a list is empty while sorting)
    out.sort(key=lambda i: (_meta(i)["quality_rank"]["truth_failed"],
                            _meta(i)["quality_rank"]["basis"] == "checks" and any_rated,
                            -_meta(i)["quality_rank"]["score10"]))
    return out


def max_unrated_shown() -> int:
    """How many ideas to show when quality cannot be estimated yet (EVENT_INTELLIGENCE_SHOW_MAX, default 2)."""
    try:
        return max(1, int(os.getenv("EVENT_INTELLIGENCE_SHOW_MAX", "") or 2))
    except ValueError:
        return 2


def select(ordered: Sequence[Mapping[str, Any]], limit: int | None = None) -> list[dict[str, Any]]:
    """From ranked items: when quality can be estimated (the learned score beats guessing, or the idea was rated),
    those at or above the floor; when it cannot, the top max_unrated_shown() by checks - a floor on a completeness
    score would hide or show ideas for the wrong reason. A rated earlier idea at or above the floor is always kept
    (it stays until a new idea is RATED higher). At least one idea."""
    ordered = [dict(i) for i in ordered]
    floor = show_floor()
    rated = [i for i in ordered if _meta(i)["quality_rank"]["basis"] == "rating"
             and _meta(i)["quality_rank"]["score10"] >= floor]
    estimated = [i for i in ordered if _meta(i)["quality_rank"]["basis"] == "learned+checks"]
    if estimated:
        new = [i for i in estimated if _meta(i)["quality_rank"]["score10"] >= floor]
    else:
        new = [i for i in ordered if _meta(i)["quality_rank"]["basis"] == "checks"][:max_unrated_shown()]
    keep = [i for i in ordered if any(i is k for k in rated + new)]
    keep = keep or ordered[:1]
    return keep[:limit] if limit else keep


def shown(items: Sequence[Mapping[str, Any]], limit: int | None = None, learner: Learner | None = None) -> list[dict[str, Any]]:
    """The ideas to show (see select)."""
    return select(rank(items, learner), limit)


def earlier_best_item(story_text: str, learner_rows: Sequence[Mapping[str, Any]] | None = None,
                      min_score: float = 6.0) -> dict[str, Any] | None:
    """The best reviewed idea from an earlier run on this story, as a candidate marked from_earlier_run."""
    from services import par_check, variant_view
    rows = list(learner_rows) if learner_rows is not None else par_check.load_labels(include_reviewer=True)
    best = variant_view.best_earlier_draft(story_text, rows, min_score=int(min_score))
    if not best:
        return None
    row = best["row"]
    return {"insight": _clean(row.get("insight")),
            "metadata": {"from_earlier_run": _clean(row.get("date")), "review_score": best["n"],
                         "review": _clean(row.get("v7_outcome"))[:400],
                         "variant_structure": ["from_earlier_run"]}}
