"""R9 - every draft of a story is saved with its checks, so selection can be replayed free (REQUIREMENTS.md R9).
Locked: only the owner updates LOCK.sha256."""
import json

from services.research_orchestrator_service import ResearchOrchestratorService as S


def test_every_draft_is_saved_with_its_checks(tmp_path, monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_DRAFTS_DIR", str(tmp_path))
    service = S.__new__(S)
    pool = [{"insight": "passed draft", "metadata": {"rubric": {"score": 0.8}, "variant_structure": ["ok"]}},
            {"insight": "dropped draft", "metadata": {"rubric": {"score": 0.6}, "variant_structure": ["no_number"]}},
            {"insight": "earlier best", "metadata": {"from_earlier_run": "2026-11-23", "review_score": 6}}]
    service._save_drafts(pool, {"labels": ["Texas sues OpenAI"]})
    lines = [json.loads(l) for l in (tmp_path / "drafts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [l["insight"] for l in lines] == ["passed draft", "dropped draft", "earlier best"]
    assert lines[1]["metadata"]["variant_structure"] == ["no_number"] and lines[0]["metadata"]["rubric"]["score"] == 0.8
    assert lines[2]["metadata"]["review_score"] == 6 and lines[0]["story"] == ["Texas sues OpenAI"]


def test_selection_saves_the_pool_before_ranking():
    import inspect
    src = inspect.getsource(S._variant_select)
    assert src.index("self._save_drafts(pool, view)") < src.index("quality_rank.rank(pool")
