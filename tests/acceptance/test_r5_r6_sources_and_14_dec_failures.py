"""R5/R6 - specifics trace to the run's sources; the 14 Dec failures do not come back (REQUIREMENTS.md).
Locked: only the owner updates LOCK.sha256."""
from services import legal_context, quality_rank


def test_untraceable_quote_never_first_while_another_idea_exists():
    bad = {"insight": "quotes a law line no source has", "metadata": {"rubric": {"score": 1.0},
                                                                       "variant_structure": ["legal_quote_not_in_source"]}}
    ok = {"insight": "plain idea", "metadata": {"rubric": {"score": 0.3}, "variant_structure": ["ok"]}}
    assert quality_rank.rank([bad, ok], quality_rank.Learner([]))[0]["insight"] == "plain idea"


def test_california_story_gets_california_statutes_not_texas_ones():
    ca_filing = ("Plaintiff brings this action under Business and Professions Code section 17200 and Civil Code "
                 "section 3479 against OpenAI.")
    cites = legal_context.statutes_cited([ca_filing])
    assert cites and all(c.startswith("Cal.") for c in cites)
    assert not any("Tex" in c for c in cites)


def test_forecast_window_is_the_configured_horizon_not_a_year():
    from services import variant_view
    assert variant_view.MAX_HORIZON_DAYS <= 180
