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


# ---------------------------------------------------------------- v13.42.9: code that kept good insights out
def test_blind_runs_check_forecast_windows_against_the_as_of_date(monkeypatch):
    from services import blind_mode, stage_contracts
    monkeypatch.setenv("EVENT_INTELLIGENCE_BLIND", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_AS_OF", "2025-03-10")
    card = {"insight": "Texas asks for an evaluator; 3 hearings set.", "forecast_contract":
            {"question": "Will the court grant the injunction by 2025-05-20?", "deadline": "2025-05-20"}}
    assert blind_mode.now().strftime("%Y-%m-%d") == "2025-03-10"
    assert not [p for p in variant_view.structure_problems(card) if p.startswith("call_horizon_")]
    assert "deadline_beyond_horizon" not in stage_contracts.candidate_problems(card, [])
    assert "TODAY: 2025-03-10" in variant_view.repair_prompt(card, ["no_number"], [])
    monkeypatch.setenv("EVENT_INTELLIGENCE_BLIND", "0")
    assert any(p.startswith("call_horizon_-") for p in variant_view.structure_problems(card))   # live: in the past


def test_writer_is_told_the_date_and_the_window_the_checks_use(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_BLIND", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_AS_OF", "2025-03-10")
    text = variant_view._window_text()
    assert "2025-03-10" in text and f"{variant_view.MAX_HORIZON_DAYS} days" in text
    import inspect
    assert "or an outcome within a year" not in inspect.getsource(variant_view)


def test_contract_problems_are_repairable():
    assert variant_view.only_mechanical(["deadline_beyond_horizon", "cites_unknown_record"])
    assert variant_view.NEEDS_TEXT["cites_unknown_record"].startswith("cite only")


def test_number_test_does_not_drop_rule_anchored_insights():
    import inspect
    from services import research_orchestrator_service as ros
    source = inspect.getsource(ros)
    assert "number_decorative_label_only" in source and '"EVID-PROCEDURE"' in source


def test_v13_42_9_a_court_ruling_on_a_motion_is_not_routine():
    """Filing a motion is routine; a court granting or denying it is a real forecast."""
    from services import variant_view

    def problems(q):
        return variant_view.call_problems({"forecast_contract": {"question": q}})
    assert problems("Will OpenAI file a motion to dismiss Texas's petition by 2027-01-15?") == ["routine_call"]
    assert problems("Will OpenAI move to strike the evaluator demand by 2027-01-15?") == ["routine_call"]
    assert problems("Will the court grant OpenAI's motion to dismiss by 2027-03-01?") == []
    assert problems("Will OpenAI's motion to strike the evaluator demand be granted by 2027-03-01?") == []
    assert problems("Will the judge deny the motion to dismiss in the Florida case by 2027-02-01?") == []


def test_fresh_run_sizes_the_grounded_search_budget_to_the_stories(monkeypatch):
    """v13.42.10: a fixed 60 ran out at about the 7th of 12 stories (7 consensus searches + 2 timeline calls each)."""
    import inspect
    from tools import fresh_run
    source = inspect.getsource(fresh_run.run)
    assert "EVENT_INTELLIGENCE_CONSENSUS_SEARCHES" in source and "grounded_per_story()" in source   # v13.42.13
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    assert 12 * (len(S.CONSENSUS_ANGLES) + 2) + 10 > 60


def test_filing_question_that_mentions_a_ruling_is_still_routine():
    from services import variant_view

    def problems(q):
        return variant_view.call_problems({"forecast_contract": {"question": q}})
    assert problems("Will OpenAI file a motion to dismiss before the court rules on the injunction?") == ["routine_call"]
    assert problems("Will the court grant OpenAI's motion to dismiss by 2027-03-01?") == []
    assert problems("Will the judge deny the motion to strike that OpenAI filed in January?") == []
