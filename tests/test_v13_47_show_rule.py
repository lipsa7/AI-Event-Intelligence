"""v13.47: ideas ranked 0-10 from the ratings and checks; only those at or above the floor shown, at least one; a 6 is never hidden behind a 4."""
import pytest

from services import quality_rank


RATED = [
    {"insight": "Texas evaluator demand is a release-schedule bottleneck for OpenAI model launches",
     "v7_outcome": "review: 6/10 (reviewer) - best of 23 Nov", "my_rating": "draft"},
    {"insight": "Texas sues OpenAI and the evaluator demand fails as a prior restraint",
     "v7_outcome": "review: 4/10 (reviewer) - standard objection", "my_rating": "explanatory/speculative"},
    {"insight": "California complaint lists 80 incidents of OpenAI agent failures", "my_rating": "generic restatement"},
    {"insight": "Nvidia guidance implies data-center capex slows in 2027", "my_rating": "good"},
]


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_QUALITY_RANK", "1")
    monkeypatch.delenv("EVENT_INTELLIGENCE_SHOW_FLOOR", raising=False)


def item(text, rubric=0.8, problems=None):
    return {"insight": text, "metadata": {"rubric": {"score": rubric}, "variant_structure": problems or ["ok"]}}


def test_a_6_and_a_5_are_shown_and_the_4_is_not():
    learner = quality_rank.Learner(RATED)
    learner._useful = True                    # quality can be estimated: the floor applies
    six = {"insight": "earlier best", "metadata": {"from_earlier_run": "2026-11-23", "review_score": 6}}
    five = {"insight": "x", "metadata": {"rubric": {"score": 0.5}, "variant_structure": ["ok"]}}
    four = {"insight": "y", "metadata": {"rubric": {"score": 0.4}, "variant_structure": ["ok"]}}
    ordered = quality_rank.rank([four, five, six], learner)
    for i in ordered:   # as if the learned estimate were available for the new ideas
        if i["insight"] in {"x", "y"}:
            i["metadata"]["quality_rank"]["basis"] = "learned+checks"
    shown = quality_rank.select(ordered)
    assert [i["insight"] for i in shown] == ["earlier best", "x"]


def test_while_quality_cannot_be_estimated_a_rated_6_is_shown_without_unrated_drafts():
    # v13.48 (replaces v13.47's "top two by checks plus the rated 6"): the 14 Dec replay showed the 4/10 next to
    # the 6/10, because checks cannot tell an unrated 4 from a 5. With a rated 6 on the story, unrated drafts are
    # saved for rating, not shown (REQUIREMENTS.md R1; tests/acceptance/test_r1_show_rule.py).
    learner = quality_rank.Learner(RATED)     # 4 ratings: not useful
    six = {"insight": "earlier best", "metadata": {"from_earlier_run": "2026-11-23", "review_score": 6}}
    a, b, c = item("a", rubric=0.9), item("b", rubric=0.8), item("c", rubric=0.7)
    shown = quality_rank.shown([c, b, a, six], learner=learner)
    assert [i["insight"] for i in shown] == ["earlier best"]
    alone = quality_rank.shown([c, b, a], learner=learner)   # no rated idea: the top unrated one, by checks
    assert [i["insight"] for i in alone] == ["a"]
    assert quality_rank._meta(alone[0])["quality_rank"]["basis"] == "checks"


def test_always_at_least_one_and_truth_failures_never_first():
    learner = quality_rank.Learner(RATED)
    weak = item("a", rubric=0.3)
    shown = quality_rank.shown([weak], learner=learner)
    assert len(shown) == 1                                        # a run always shows something
    made_up = item("b", rubric=1.0, problems=["legal_quote_not_in_source"])
    plain = item("c", rubric=0.6)
    ranked = quality_rank.rank([made_up, plain], learner)
    assert ranked[0]["insight"] == "c"


def test_ranking_learns_from_the_ratings():
    learner = quality_rank.Learner(RATED)
    assert learner.useful() is False          # 4 ratings: too few to beat guessing, so not used in the score
    good = learner.predict("OpenAI launches slowed by the Texas evaluator release bottleneck")
    bad = learner.predict("California complaint lists OpenAI agent failures incidents")
    assert good["score"] > bad["score"]
    agree = learner.agreement()
    assert agree["rated"] == 4 and agree["checked"] >= 2


def test_a_dropped_draft_is_not_hidden_behind_a_weaker_passed_on_one():
    learner = quality_rank.Learner(RATED)
    learner._useful = True                    # as once enough ratings beat guessing
    dropped_better = item("Texas evaluator demand is a release bottleneck for OpenAI launches", rubric=0.75,
                          problems=["call_horizon_364_days"])
    passed_on_weaker = item("Texas sues OpenAI; evaluator demand fails as prior restraint", rubric=0.85,
                            problems=["no_primary_authority"])
    ranked = quality_rank.rank([passed_on_weaker, dropped_better], learner)
    assert ranked[0]["insight"].startswith("Texas evaluator demand is a release bottleneck")


def test_idea_list_shows_only_ideas_at_or_above_the_floor():
    from services import idea_list
    ideas = [{"insight": "Texas evaluator demand is a release bottleneck for OpenAI launches", "story": "s",
              "status": "earlier_best", "labels": [], "earlier_rating": 6},
             {"insight": "x five", "story": "s", "status": "draft", "labels": [], "rubric": {"score": 0.5}},
             {"insight": "y four", "story": "s", "status": "draft", "labels": [], "rubric": {"score": 0.4}}]
    ranked = idea_list.rank(ideas, {"trained": False})
    shown = quality_rank.select(ranked)
    assert [i["insight"] for i in shown][0] == "Texas evaluator demand is a release bottleneck for OpenAI launches"
    assert ranked[0]["quality_basis"] == "rating" and ranked[1]["quality_basis"] == "checks"
    assert "NOT a quality rating" in "\n".join(idea_list.lines({"shown": ranked[1:2], "total": 3, "floor": 5}))


def test_a_complete_but_obvious_idea_no_longer_outranks_a_different_one():
    learner = quality_rank.Learner(RATED)
    obvious = {"insight": "prior restraint", "metadata": {
        "rubric": {"score": 0.86}, "variant_structure": ["no_primary_authority"],
        "predictability": {"checked": True, "max": 0.91}, "semantic_novelty": {"checked": True, "max": 0.7}}}
    different = {"insight": "release bottleneck", "metadata": {
        "rubric": {"score": 0.75}, "variant_structure": ["call_horizon_364_days"],
        "predictability": {"checked": True, "max": 0.55}, "semantic_novelty": {"checked": True, "max": 0.5}}}
    ranked = quality_rank.rank([obvious, different], learner)
    assert ranked[0]["insight"] == "release bottleneck"
    assert quality_rank.difference(obvious["metadata"]) < 1.0 < quality_rank.difference(different["metadata"])
    assert quality_rank.difference({"rubric": {}}) is None
