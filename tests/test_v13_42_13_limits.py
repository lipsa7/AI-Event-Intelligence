"""v13.42.13: limits that a 12-story run outgrew - Groq judge tokens, fallback-reader budgets - and visible labels."""
import inspect
import json


def test_groq_tokens_are_recorded_per_model_per_day(monkeypatch, tmp_path):
    from services import outside_judge
    monkeypatch.setattr(outside_judge, "USAGE_FILE", tmp_path / "groq_usage.json")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    outside_judge._record_usage("openai/gpt-oss-120b", 1200)
    outside_judge._record_usage("openai/gpt-oss-120b", 800)
    outside_judge._record_usage("openai/gpt-oss-20b", 500)
    assert outside_judge.usage_today() == {"openai/gpt-oss-120b": 2000, "openai/gpt-oss-20b": 500}
    days = json.loads((tmp_path / "groq_usage.json").read_text())
    assert len(days) == 1


def test_tests_never_write_the_real_usage_file(monkeypatch, tmp_path):
    from services import outside_judge
    monkeypatch.setattr(outside_judge, "USAGE_FILE", tmp_path / "u.json")
    outside_judge._record_usage("m", 10)   # PYTEST_CURRENT_TEST is set by pytest
    assert not (tmp_path / "u.json").exists()


def test_fallback_budgets_are_read_when_used(monkeypatch):
    from services import document_fetch
    monkeypatch.setenv("EVENT_INTELLIGENCE_WAYBACK_MAX", "48")
    assert document_fetch._limit("EVENT_INTELLIGENCE_WAYBACK_MAX", document_fetch.WAYBACK_MAX) == 48
    source = inspect.getsource(document_fetch)
    assert '_limit("EVENT_INTELLIGENCE_JINA_MAX", JINA_MAX)' in source


def test_run_tools_size_budgets_per_story_and_ideas_say_when_checks_did_not_run():
    from tools import fresh_run
    from services import research_orchestrator_service as ros
    run_src = inspect.getsource(fresh_run.run)
    assert "EVENT_INTELLIGENCE_WAYBACK_MAX" in run_src and "EVENT_INTELLIGENCE_JINA_MAX" in run_src
    src = inspect.getsource(ros)
    assert src.count('setdefault("checks_not_run", [])') >= 2


def test_grounded_budget_counts_every_call_a_lawsuit_story_makes(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_STORY_TIMELINE", "1")
    from tools import fresh_run
    from services import filings, legal_context
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    from services import authority_status, enforcer_record, remedy_tracker
    # v13.46: each consensus angle is searched S.consensus_repeats() times
    assert fresh_run.grounded_per_story() == len(S.CONSENSUS_ANGLES) * S.consensus_repeats() + 2 + 1 + filings.MAX_DOCUMENTS + 1 + \
        (1 + legal_context.MAX_STATUTES + 1) + remedy_tracker.MAX_STATUS_LOOKUPS + authority_status.MAX_LOOKUPS + \
        enforcer_record.MAX_LOOKUPS + S.answer_retries_per_story()   # v13.52: search-first retries
    # 22 since v13.44 (related-case and authority-status lookups); + the enforcer's record since v13.50
    import inspect
    assert "2 * filings.MAX_DOCUMENTS + 1 + (1 + legal_context.MAX_STATUTES + 1)" in inspect.getsource(
        fresh_run.per_story_new_calls)   # worst case counts the page-reader fallback and every statute


def test_hearing_on_a_motion_and_removal_are_routine_rulings_are_not():
    from services import variant_view

    def p(q):
        return variant_view.call_problems({"forecast_contract": {"question": q}})
    assert p("Will the court set a hearing on the motion to dismiss by 2027-02-01?") == ["routine_call"]
    assert p("Will OpenAI seek removal to federal court by 2027-01-15?") == ["routine_call"]
    assert p("Will the court grant OpenAI's motion to dismiss by 2027-03-01?") == []
    assert p("Will the federal court remand the case to state court by 2027-02-01?") == []
    assert p("Will the judge dismiss the case by 2027-04-01?") == []


# ---------------------------------------------------------------- v13.42.14 (review of v13.42.13)
def test_damaged_usage_file_starts_over_and_writes_whole(monkeypatch, tmp_path):
    from services import outside_judge
    f = tmp_path / "groq_usage.json"
    f.write_text('{"2026-12-1', encoding="utf-8")   # half-written
    monkeypatch.setattr(outside_judge, "USAGE_FILE", f)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    outside_judge._record_usage("openai/gpt-oss-120b", 700)
    assert outside_judge.usage_today() == {"openai/gpt-oss-120b": 700}
    assert not (tmp_path / "groq_usage.tmp").exists()


def test_usage_writes_are_serialised(monkeypatch, tmp_path):
    import threading
    from services import outside_judge
    monkeypatch.setattr(outside_judge, "USAGE_FILE", tmp_path / "u.json")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    threads = [threading.Thread(target=outside_judge._record_usage, args=("m", 10)) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outside_judge.usage_today() == {"m": 200}


def test_setting_a_hearing_or_trial_date_is_routine():
    from services import variant_view

    def p(q):
        return variant_view.call_problems({"forecast_contract": {"question": q}})
    assert p("Will the court set a hearing on the preliminary injunction by 2027-02-01?") == ["routine_call"]
    assert p("Will the judge schedule oral argument by 2027-03-01?") == ["routine_call"]
    assert p("Will the court grant the preliminary injunction by 2027-03-01?") == []


def test_unchecked_prediction_is_labelled_even_when_a_judge_looks_available():
    import inspect
    from services import research_orchestrator_service as ros
    assert 'elif not guess.get("checked"):' in inspect.getsource(ros)
