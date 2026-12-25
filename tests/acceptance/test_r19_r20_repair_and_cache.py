"""R19 - a draft missing only fixable parts is repaired, not dropped; R20 - the paid Pro writer calls of a story share
one explicit cache (REQUIREMENTS.md). Locked.

14 Dec: the best Texas draft was dropped for a missing probability and a 364-day window, and the Pro calls read 0%
of their prompt from cache (about 16K-25K prompt tokens each, 88% of the run's cost). The cache was built in v13.43
but never seen working; this checks the whole path - the writer registers the shared start, every lens call
starts with it, and the Gemini service sends only the task with the cache name - with a fake Gemini client.
"""
import inspect
import json
import sys
import types as pytypes

import pytest

from services import variant_view


# ---------- R19 ----------
@pytest.mark.parametrize("problems", [["no_forecast_probability"], ["call_horizon_364_days", "deadline_beyond_horizon"],
                                      ["legal_quote_not_in_source"], ["no_dated_call", "no_named_actor"]])
def test_r19_the_14_dec_drop_reasons_are_repairable(problems):
    assert variant_view.only_mechanical(problems)


def test_r19_second_repair_runs_with_one_other_problem_left():
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    src = inspect.getsource(S._variant_select)
    assert "mechanical = [p for p in problems if variant_view.only_mechanical([p])]" in src
    assert "if mechanical and len(problems) - len(mechanical) <= 1:" in src
    assert "again = self._variant_repair(item, mechanical, repair_lines)" in src


# ---------- R20 ----------
class _Cfg:
    model_fields = {}

    def __init__(self, **kw):
        self.__dict__.update(kw)


@pytest.fixture
def fake_gemini(monkeypatch):
    """A stand-in for the google-genai package and client: records what each request sent."""
    sent, made, deleted = [], [], []
    types = pytypes.SimpleNamespace(GenerateContentConfig=_Cfg, CreateCachedContentConfig=_Cfg,
                                    AutomaticFunctionCallingConfig=_Cfg, ThinkingConfig=_Cfg,
                                    HttpOptions=_Cfg, SafetySetting=_Cfg)

    class Usage:
        prompt_token_count, candidates_token_count, total_token_count = 10, 5, 15
        thoughts_token_count, cached_content_token_count = 0, 8

    class Response:
        text = json.dumps({"candidate_insights": []})
        usage_metadata = Usage()
        candidates = []

    class Models:
        def generate_content(self, model, contents, config):
            sent.append({"contents": contents, "cached": getattr(config, "cached_content", None)})
            return Response()

    class Caches:
        def create(self, model, config):
            made.append(config.contents)
            return pytypes.SimpleNamespace(name=f"cachedContents/{len(made)}")

        def delete(self, name):
            deleted.append(name)

    client = pytypes.SimpleNamespace(models=Models(), caches=Caches())
    genai = pytypes.ModuleType("google.genai")
    genai.types = types
    genai.Client = lambda *a, **k: client
    google = sys.modules.get("google") or pytypes.ModuleType("google")
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setattr(google, "genai", genai, raising=False)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", types)
    monkeypatch.delenv("EVENT_INTELLIGENCE_EXPLICIT_CACHE", raising=False)
    monkeypatch.delenv("EVENT_INTELLIGENCE_GEMINI_FLEX", raising=False)
    from services import gemini_llm_service as g
    monkeypatch.setattr(g, "proxy_dir", lambda: "", raising=False)
    service = g.GeminiLLMService(api_key="test-key", model_name="gemini-3.1-pro-preview")
    service._client, service._types = client, types
    return service, sent, made, deleted


def test_r20_service_sends_only_the_task_with_the_cache_name(fake_gemini):
    from services import gemini_llm_service as g
    service, sent, made, deleted = fake_gemini
    shared = "STORY EVIDENCE " * 2000                     # about 30,000 characters, like a real story's evidence
    key = g.share_prefix(shared)
    assert key, "a real-size shared start must be registered for caching"
    for lens in ("first_ruling", "mechanism", "value_capture"):
        service.ask(shared + f"\n\nTASK: ONE candidate insight through the {lens} lens", system_prompt="SYS")
    assert len(made) == 1                                                     # one cache per story
    assert all(s["cached"] == "cachedContents/1" for s in sent)               # every Pro call used it
    assert all(len(str(s["contents"])) < 200 for s in sent)                   # only the task was sent again
    g.release_prefix(key)
    assert deleted == ["cachedContents/1"]                                    # storage not left billing


def test_r20_writer_registers_the_shared_start_and_every_lens_call_starts_with_it(monkeypatch):
    from agents.strategic_inference_agent import StrategicInferenceAgent
    from services import gemini_llm_service as g
    registered, released, prompts = [], [], []
    monkeypatch.setattr(g, "share_prefix", lambda p: registered.append(p) or "KEY")
    monkeypatch.setattr(g, "release_prefix", lambda k: released.append(k))
    agent = StrategicInferenceAgent.__new__(StrategicInferenceAgent)
    agent._call_json = lambda **kw: prompts.append(kw["prompt"]) or {"candidate_insights": []}
    agent._call_llm = lambda **kw: ""
    view = {"labels": ["Texas sues OpenAI; petition asks the court to appoint an evaluator"],
            "claims": [{"claim": "Texas filed a petition in Collin County", "source": "news"}],
            "fact_table_block": "FACT TABLE\n" + "row: date, party, relief requested\n" * 200}
    moves = ("first_ruling", "mechanism", "value_capture")
    lenses = [{"name": n, "instruction": variant_view.move_instruction(view, n)} for n in moves]   # the real prompts
    digest = [{"evidence_id": f"EVID-{i}", "text": "record text " * 40} for i in range(60)]
    agent._lens_syntheses(lenses=lenses, full_prompt="Return exactly this top-level structure: {}",
                          support_clusters=[], digest=digest, computed_gaps_text="", selected_evidence_ids=[],
                          event_ids=[], constraint_ids=[], normalized_refinement={}, active_budget=None,
                          execution_stage="test", evidence_count=60)
    assert len(registered) == 1 and len(prompts) == 3
    assert len(registered[0]) >= g.EXPLICIT_CACHE_MIN_CHARS        # big enough for Gemini to accept the cache
    assert all(p.startswith(registered[0]) for p in prompts)       # the cache can serve every lens call
    assert "FACT TABLE" in registered[0]                           # shared evidence blocks are in the cached part
    assert released == ["KEY"]
