"""R15-R18 - the writer sees the obvious takes; court stories get the base-rate and contested-ruling standard;
no unsupervised improvement pass by default; every try run is recorded for free replays (REQUIREMENTS.md). Locked."""
import inspect
from pathlib import Path

from services import variant_view
from services.research_orchestrator_service import ResearchOrchestratorService as S

LEGAL_VIEW = {"labels": ["Texas sues OpenAI; petition asks the court to appoint an evaluator"],
              "claims": [{"claim": "Texas filed a petition in Collin County district court", "source": "news"}],
              "obvious_takes": ["The evaluator demand will fail as a prior restraint on speech."]}
PLAIN_VIEW = {"labels": ["Nvidia beats estimates"], "claims": [{"claim": "Nvidia revenue rose", "source": "news"}]}


def test_r15_writer_prompt_lists_the_obvious_takes_to_beat():
    p = variant_view.move_instruction(LEGAL_VIEW, "first_ruling")
    assert "WHAT ANY MODEL WRITES FROM THE BARE NEWS" in p and "prior restraint on speech" in p
    assert "WHAT ANY MODEL WRITES" not in variant_view.move_instruction(PLAIN_VIEW, "first_ruling")


def test_r15_the_story_view_gets_the_obvious_takes_before_writing():
    src = inspect.getsource(S)
    assert 'view["obvious_takes"] = [t for t in self._story_predictions(view)' in src


def test_r16_court_stories_get_the_base_rate_and_contested_ruling_standard(monkeypatch):
    monkeypatch.delenv("EVENT_INTELLIGENCE_ANALYST_CHECKS", raising=False)   # as in a real run (default on)
    legal = variant_view.move_instruction(LEGAL_VIEW, "first_ruling")
    assert "forecast the next CONTESTED decision" in legal and "how often that kind of request succeeds" in legal
    assert "CONTESTED decision" not in variant_view.move_instruction(PLAIN_VIEW, "first_ruling")


def test_r17_no_unsupervised_improvement_pass_by_default(monkeypatch):
    src = inspect.getsource(S._variant_select)
    assert 'os.getenv("EVENT_INTELLIGENCE_EVOLVE", "0").strip() in {"1", "true", "yes"}' in src


def test_r18_try_runs_record_every_answer():
    src = (Path(__file__).resolve().parents[2] / "try_variants.py").read_text(encoding="utf-8")
    assert 'os.environ.setdefault("EVENT_INTELLIGENCE_RECORD", "1")' in src
