"""R3/R4 - call and search limits sized from one place; the spend ceiling stops calls (REQUIREMENTS.md).
Locked: only the owner updates LOCK.sha256."""
import pytest

from services import gemini_llm_service as g
from services.research_orchestrator_service import ResearchOrchestratorService as S


@pytest.mark.parametrize("stories", [1, 3, 5, 12])
def test_search_budget_covers_every_story(monkeypatch, stories):
    monkeypatch.setenv("EVENT_INTELLIGENCE_STORY_TIMELINE", "1")
    monkeypatch.delenv("EVENT_INTELLIGENCE_CONSENSUS_SEARCHES", raising=False)
    monkeypatch.setenv("EVENT_INTELLIGENCE_INSIGHT_EXPLORATION", str(stories))
    assert S.default_consensus_searches() >= stories * S.grounded_per_story()


def test_estimate_tool_reads_the_same_per_story_number():
    from tools import fresh_run
    assert fresh_run.grounded_per_story() == S.grounded_per_story()


def test_estimate_low_below_high_and_grows_with_stories():
    from tools import fresh_run
    lo1, hi1 = fresh_run.call_range(2)
    lo5, hi5 = fresh_run.call_range(5)
    assert 0 < lo1 < hi1 and lo5 > lo1 and hi5 > hi1


def test_ceiling_refuses_the_call_after_the_limit():
    g.set_call_budget(3)
    try:
        for _ in range(3):
            g.consume_call()
        with pytest.raises(g.GeminiCallBudgetExceeded):
            g.consume_call()
    finally:
        g.set_call_budget(None)
