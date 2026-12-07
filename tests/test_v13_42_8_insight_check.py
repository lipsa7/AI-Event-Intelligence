"""v13.42.8: fixes from checking the 23 Nov run's insights by hand."""
from services import variant_view


def _card(question):
    return {"forecast_contract": {"question": question}}


def test_contesting_a_requested_remedy_is_a_routine_call():
    q = "Will OpenAI file a motion to strike or enjoin the court-appointed evaluator remedy before June 1, 2027?"
    assert variant_view.call_problems(_card(q)) == ["routine_call"]
    assert variant_view.call_problems(_card("Will OpenAI move to dismiss the Texas suit by March?")) == ["routine_call"]
    assert variant_view.call_problems(_card("Will the court appoint an evaluator by June 1, 2027?")) == []


def test_an_idea_on_a_widely_reported_fact_gets_a_second_repair_not_a_drop():
    assert variant_view.only_mechanical(["overlooked_fact_used_by_consensus", "no_number"])
    assert "PROCEDURE" in variant_view.NEEDS_TEXT["overlooked_fact_used_by_consensus"]
