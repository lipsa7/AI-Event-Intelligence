"""R2 - the app learns from every saved rating (REQUIREMENTS.md R2). Locked: only the owner updates LOCK.sha256.

Owner, 14 Dec 2026: the learning mode must be fed the ratings; a rerun must start from the best earlier idea.
"""
import csv

import pytest

from services import par_check, quality_rank, variant_view

FIELDS = ["no", "date", "my_rating", "your_rating", "v7_outcome", "insight"]


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=FIELDS)
        w.writeheader()
        for n, r in enumerate(rows, start=1):
            w.writerow({**{f: "" for f in FIELDS}, "no": str(n), "date": "2026-12-01", **r})


@pytest.fixture
def ratings(tmp_path, monkeypatch):
    rows = ([{"my_rating": "good", "insight": f"Owner-rated good idea about docket timing number {i}."} for i in range(5)]
            + [{"my_rating": "generic restatement", "insight": f"Owner-rated restatement of the landscape {i}."} for i in range(5)]
            + [{"your_rating": "draft", "v7_outcome": f"review: {s}/10 (Claude)", "insight": f"Reviewer-rated draft {s} on Texas evaluator release schedule."}
               for s in (3, 6)]
            + [{"insight": "an unrated idea"}])
    path = tmp_path / "r.csv"
    write(path, rows)
    monkeypatch.setenv(par_check.LABELS_ENV, str(path))
    return rows


def test_every_rated_row_reaches_the_ranking(ratings):
    learner = quality_rank.load_learner()
    rated = sum(1 for r in ratings if r.get("my_rating") or r.get("your_rating"))
    assert len(learner.rows) == rated == 12          # owner AND reviewer ratings; the unrated row is not a rating


def test_agreement_is_measured_on_ideas_not_trained_on(ratings):
    a = quality_rank.load_learner().agreement()
    assert a["rated"] == 12 and a["checked"] >= 10 and a["agreement"] is not None and a["always_majority"] is not None


def test_learned_part_used_only_when_it_beats_guessing(ratings):
    learner = quality_rank.load_learner()
    item = {"insight": "a new idea about docket timing", "metadata": {"rubric": {"score": 0.5}, "variant_structure": ["ok"]}}
    learner._useful = False
    assert "learned" not in quality_rank.score(item, learner)["parts"]
    learner._useful = True
    assert quality_rank.score(item, learner)["basis"] == "learned+checks"


def test_a_new_rating_changes_the_next_ranking(tmp_path, monkeypatch, ratings):
    path = tmp_path / "r.csv"
    text = "Brand new idea about Collin County hearing order and the evaluator."
    before = quality_rank.load_learner().rated_match(text)
    write(path, ratings + [{"your_rating": "draft", "v7_outcome": "review: 7/10 (Claude)", "insight": text}])
    after = quality_rank.load_learner().rated_match(text)
    assert before is None and after["score"] == 7.0


def test_rerun_starts_from_the_best_earlier_draft(ratings):
    best = variant_view.best_earlier_draft("Texas evaluator release schedule", par_check.load_labels(include_reviewer=True))
    assert best and best["n"] == 6
    item = quality_rank.earlier_best_item("Texas evaluator release schedule")
    assert item["metadata"]["review_score"] == 6 and item["metadata"]["from_earlier_run"]


def test_every_run_prints_what_the_ranking_learned_and_warns_when_nothing_new(ratings, tmp_path, monkeypatch):
    from services import idea_list
    monkeypatch.setattr(idea_list, "LIST_DIR", tmp_path)
    rows = par_check.load_labels(include_reviewer=True)
    log = {"exploration": {"combinations": [{"developments": ["Texas"], "kept": [
        {"insight": "A new idea about the docket.", "problems": [], "rubric": {"score": 0.8}}]}]}, "attempts": []}
    first = idea_list.build(log, rating_rows=rows)
    text = "\n".join(idea_list.lines(first))
    assert "RANKING LEARNED FROM 12 RATINGS" in text and "NOT USED" in text
    (tmp_path / idea_list.SEEN).write_text('{"ratings": 12}', encoding="utf-8")   # as saved by the last run
    again = "\n".join(idea_list.lines(idea_list.build(log, rating_rows=rows)))
    assert "NO NEW RATINGS since the last run" in again
    assert "'is it different?' check did not run" in again                       # nothing measured: say so
