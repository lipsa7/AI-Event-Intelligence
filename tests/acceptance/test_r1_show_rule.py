"""R1 - which ideas a run shows (REQUIREMENTS.md R1). Locked: only the owner updates tests/acceptance/LOCK.sha256.

Owner, 14 Dec 2026: "dont show every idea. if you get a 6 and a 5, show only these. no need to show a 4";
"rejecting a 6 to show a 4 and 5 one, is not acceptable"; "there should always be insights".

Replayed on the real 14 Dec run (fixtures/golden_2026_12_14.json): the Texas winner (rated 4), the dropped Texas
draft (rated 5) and the 23 Nov draft (rated 6). v13.47.2 showed the 4 next to the 6 - this file fails on it.
"""
import csv
import json
import random
from pathlib import Path

import pytest

from services import idea_list, par_check, quality_rank

FIX = json.loads((Path(__file__).parent / "fixtures" / "golden_2026_12_14.json").read_text(encoding="utf-8"))
ROWS = {r["no"]: r for r in FIX["ratings"]}
FOUR, FIVE, SIX, TWO = (ROWS[n]["insight"] for n in ("91", "93", "94", "92"))
TEXAS = ["Texas sues OpenAI over pre-release model evaluator"]
CALIFORNIA = ["California sues OpenAI over agent incidents"]


@pytest.fixture(autouse=True)
def ratings_file(tmp_path, monkeypatch):
    """The ratings the run reads, through the real loader (par_check.load_labels)."""
    path = tmp_path / "ratings.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=["no", "date", "my_rating", "your_rating", "v7_outcome", "insight"])
        w.writeheader()
        for r in FIX["ratings"]:
            w.writerow(r)
    monkeypatch.setenv(par_check.LABELS_ENV, str(path))
    for env in ("EVENT_INTELLIGENCE_SHOW_FLOOR", "EVENT_INTELLIGENCE_SHOW_MAX"):
        monkeypatch.delenv(env, raising=False)
    return path


def draft(text, rubric, problems=("ok",), story=TEXAS):
    return {"insight": text, "metadata": {"rubric": {"score": rubric}, "variant_structure": list(problems),
                                          "exploration_combination": list(story)}}


def earlier():
    item = quality_rank.earlier_best_item(FIX["texas_story"], par_check.load_labels(include_reviewer=True))
    assert item is not None, "the 23 Nov 6/10 draft must be found for a rerun of the Texas story"
    item["metadata"]["exploration_combination"] = list(TEXAS)
    return item


def texts(items):
    return [quality_rank._clean(i.get("insight")) for i in items]


@pytest.mark.parametrize("four_rubric", [0.857, 1.0])
@pytest.mark.parametrize("five_rubric", [0.3, 0.6, 0.9, 1.0])
def test_replay_14_dec_texas_shows_the_6_and_the_5_not_the_4(four_rubric, five_rubric):
    four = {"insight": FOUR, "metadata": dict(FIX["texas_winner_metadata"], rubric={"score": four_rubric},
                                              exploration_combination=list(TEXAS))}
    five = draft(FIVE, five_rubric, ["call_horizon_364_days"])
    shown = quality_rank.shown([four, five, earlier()], learner=quality_rank.load_learner())
    assert texts(shown) == [quality_rank._clean(SIX), quality_rank._clean(FIVE)]


def test_a_lightly_reworded_4_is_still_the_4():
    reworded = FOUR + " Counsel should prepare for an expedited hearing."
    shown = quality_rank.shown([draft(reworded, 1.0), draft(FIVE, 0.4), earlier()],
                               learner=quality_rank.load_learner())
    assert quality_rank._clean(reworded) not in texts(shown)
    assert texts(shown)[0] == quality_rank._clean(SIX)


def test_unrated_drafts_are_not_shown_next_to_a_strong_rated_idea():
    new = draft("OpenAI will shift its first model release after the filing to the EU, where the AI Act sandbox "
                "already accepts a pre-release evaluator, by March 2027.", 1.0)
    shown = quality_rank.shown([new, earlier()], learner=quality_rank.load_learner())
    assert texts(shown) == [quality_rank._clean(SIX)]


def test_a_story_with_no_strong_rated_idea_still_shows_one_unrated_idea():
    a = draft("Alpha idea about the Collin County docket timing and the March hearing date.", 0.9)
    b = draft("Beta idea about the remedy and its cost to rival labs in the same court.", 0.5)
    shown = quality_rank.shown([b, a], learner=quality_rank.load_learner())
    assert len(shown) == 1 and quality_rank._meta(shown[0])["quality_rank"]["basis"] == "checks"


def test_one_story_strong_idea_does_not_hide_another_story_and_known_weak_ones_stay_hidden():
    california_unrated = draft("California's 80 incidents told to investigators versus 27 disclosed publicly is the "
                               "stronger deception claim under section 17200.", 0.8, story=CALIFORNIA)
    california_rated_2 = draft(TWO, 1.0, story=CALIFORNIA)
    shown = quality_rank.shown([draft(FIVE, 0.6), earlier(), california_unrated, california_rated_2],
                               learner=quality_rank.load_learner())
    got = texts(shown)
    assert quality_rank._clean(SIX) in got and quality_rank._clean(FIVE) in got
    assert quality_rank._clean(california_unrated["insight"]) in got
    assert quality_rank._clean(TWO) not in got


def test_the_run_always_shows_at_least_one():
    shown = quality_rank.shown([draft(TWO, 1.0, story=CALIFORNIA)], learner=quality_rank.load_learner())
    assert len(shown) == 1


def test_never_the_same_idea_twice():
    shown = quality_rank.shown([earlier(), earlier(), draft(FIVE, 0.6)], learner=quality_rank.load_learner())
    assert len(texts(shown)) == len(set(texts(shown)))


def test_a_truth_failure_is_never_first():
    made_up = draft("Unrated idea quoting a statute line found in no source.", 1.0, ["legal_quote_not_in_source"])
    plain = draft("Unrated plain idea about the hearing date.", 0.4)
    ranked = quality_rank.rank([made_up, plain], quality_rank.load_learner())
    assert texts(ranked)[0] == quality_rank._clean(plain["insight"])


def test_property_known_ideas_never_shown_below_a_hidden_known_idea():
    rng = random.Random(14)
    for _ in range(200):
        pool = []
        for n in range(rng.randint(1, 6)):
            score = rng.choice([2, 3, 4, 5, 6, 7, 8])
            pool.append({"insight": f"idea {n} rated {score}", "metadata": {"from_earlier_run": "x",
                         "review_score": score, "exploration_combination": list(TEXAS)}})
        shown = quality_rank.shown(pool, learner=quality_rank.Learner([]))
        assert shown, "always at least one"
        floor = quality_rank.show_floor()
        hidden = [i for i in pool if quality_rank._clean(i["insight"]) not in texts(shown)]
        low_shown = min(quality_rank._meta(i)["quality_rank"]["score10"] for i in shown)
        for h in hidden:
            assert h["metadata"]["review_score"] <= low_shown
        if any(i["metadata"]["review_score"] >= floor for i in pool):
            assert low_shown >= floor


def test_idea_list_end_to_end_on_the_14_dec_log():
    gate_log = {"exploration": {"combinations": [
        {"developments": TEXAS,
         "kept": [{"insight": FOUR, "lens": "gap_build", "problems": ["no_primary_authority"],
                   "rubric": {"score": 0.857}}],
         "variant_dropped": [{"insight": FIVE, "problems": ["call_horizon_364_days"], "rubric": {"score": 0.7}}]},
        {"developments": CALIFORNIA,
         "kept": [{"insight": TWO, "lens": "clause_consequence", "problems": ["actor_not_in_chain"],
                   "rubric": {"score": 0.857}}],
         "variant_dropped": []}]}, "attempts": []}
    rows = par_check.load_labels(include_reviewer=True)
    result = idea_list.build(gate_log, rating_rows=rows)
    got = texts(result["shown"])
    assert quality_rank._clean(FIVE) in got
    assert quality_rank._clean(FOUR) not in got and quality_rank._clean(TWO) not in got
