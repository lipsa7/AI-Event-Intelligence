"""v13.42.15: call-limit audit - budgets sized to the stories explored, per-run reset, tool fixes."""
import importlib

from services import document_fetch
from services.research_orchestrator_service import ResearchOrchestratorService as S


def test_consensus_default_covers_every_explored_story(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_STORY_TIMELINE", "1")
    monkeypatch.delenv("EVENT_INTELLIGENCE_CONSENSUS_SEARCHES", raising=False)
    monkeypatch.setenv("EVENT_INTELLIGENCE_INSIGHT_EXPLORATION", "5")
    per = S.grounded_per_story()   # 18 in v13.42.15, 22 since v13.44
    assert per >= 18
    assert S.default_consensus_searches() == 5 * per + 10   # was a fixed 60: stories 4 and 5 had no search
    monkeypatch.setenv("EVENT_INTELLIGENCE_INSIGHT_EXPLORATION", "1")
    assert S.default_consensus_searches() == max(60, per + 10)   # never below the old figure (v13.52: one story needs more)
    monkeypatch.setenv("EVENT_INTELLIGENCE_INSIGHT_EXPLORATION", "15")
    assert S.default_consensus_searches() == min(S.SEARCH_BUDGET_CAP, 15 * per + 10)


def test_fresh_run_uses_the_same_count():
    from tools import fresh_run
    assert fresh_run.grounded_per_story() == S.grounded_per_story()


def test_helper_budget_reads_the_sized_default(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_STORY_TIMELINE", "1")
    monkeypatch.delenv("EVENT_INTELLIGENCE_CONSENSUS_SEARCHES", raising=False)
    monkeypatch.setenv("EVENT_INTELLIGENCE_INSIGHT_EXPLORATION", "5")
    seen = {}

    class Fake:
        available = True

        def __init__(self, llm, max_calls=None):
            seen["max_calls"] = max_calls

    import services.grounded_search as gs
    monkeypatch.setattr(gs, "GeminiGroundedSearch", Fake)
    service = S.__new__(S)
    service.extraction_agent = type("A", (), {"llm": object()})()
    assert service._grounded_helper()
    assert seen["max_calls"] == 5 * S.grounded_per_story() + 10


def test_wayback_and_jina_grow_with_stories(monkeypatch):
    monkeypatch.delenv("EVENT_INTELLIGENCE_WAYBACK_MAX", raising=False)
    monkeypatch.delenv("EVENT_INTELLIGENCE_JINA_MAX", raising=False)
    monkeypatch.setenv("EVENT_INTELLIGENCE_INSIGHT_EXPLORATION", "12")
    assert document_fetch._limit("EVENT_INTELLIGENCE_WAYBACK_MAX", 20) == 48
    assert document_fetch._limit("EVENT_INTELLIGENCE_JINA_MAX", 15) == 36
    monkeypatch.setenv("EVENT_INTELLIGENCE_INSIGHT_EXPLORATION", "5")
    assert document_fetch._limit("EVENT_INTELLIGENCE_WAYBACK_MAX", 20) == 20
    monkeypatch.setenv("EVENT_INTELLIGENCE_WAYBACK_MAX", "7")   # an explicit setting wins
    assert document_fetch._limit("EVENT_INTELLIGENCE_WAYBACK_MAX", 20) == 7


def test_call_range_matches_estimate():
    from tools import fresh_run
    low, high = fresh_run.call_range(12)
    assert 0 < low < high


def test_precedent_table_reads_the_app_token_name(monkeypatch, capsys):
    from tools import precedent_table
    monkeypatch.setenv("COURTLISTENER_API_TOKEN", "")
    monkeypatch.delenv("COURTLISTENER_TOKEN", raising=False)
    precedent_table.fill_dates()
    assert "COURTLISTENER_API_TOKEN" in capsys.readouterr().out
    src = open(precedent_table.__file__, encoding="utf-8").read()
    assert 'os.getenv("COURTLISTENER_API_TOKEN"' in src and "project_env.load()" in src


def test_fresh_run_hint_has_no_starving_ceiling():
    from tools import fresh_run
    src = open(fresh_run.__file__, encoding="utf-8").read()
    assert "--slots 8 --max-calls 200" not in src
