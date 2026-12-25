"""R26 (v13.52, 25 Dec 2026): a search question whose answer comes back without sources is asked once more on the
stronger search model with an instruction to search first; the run says how many really searched; the budget
counts the retries. On 25 Dec 9 of 11 answers had no sources and the enforcer's 8 past cases were dropped."""
from types import SimpleNamespace

from services import grounded_search
from services.grounded_search import GeminiGroundedSearch


def _response(text, url=""):
    meta = None
    if url:
        meta = {"grounding_chunks": [{"web": {"uri": url, "title": "src"}}],
                "grounding_supports": [{"segment": {"text": text, "start_index": 0, "end_index": len(text)},
                                        "grounding_chunk_indices": [0]}]}
    return {"text": text, "candidates": [{"content": {"parts": [{"text": text}]}, "grounding_metadata": meta}]}


class _Types:
    Tool = staticmethod(lambda **k: k)
    GoogleSearch = staticmethod(lambda **k: {})
    GenerateContentConfig = staticmethod(lambda **k: k)


def _helper(replies, monkeypatch):
    calls = []

    def generate_content(model, contents, config):
        calls.append((model, contents))
        return replies[len(calls) - 1]
    llm = SimpleNamespace(_client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)),
                          _types=_Types)
    monkeypatch.setattr("services.gemini_llm_service.consume_call", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(grounded_search, "_account", lambda *a, **k: None)
    monkeypatch.delenv("EVENT_INTELLIGENCE_RECORD", raising=False)
    monkeypatch.setattr(grounded_search, "ANSWER_STATS", {k: 0 for k in grounded_search.ANSWER_STATS})
    monkeypatch.setattr(grounded_search, "ANSWER_STEPS", [])
    return GeminiGroundedSearch(llm, max_calls=10, model_name="gemini-3.5-flash-lite"), calls


ROW = "RESULT | Google LLC | DTPA | 2022-01-24 | settled | $1.375 billion | none | 2025-05-09"


def test_first_retry_tells_the_same_model_to_search_first(monkeypatch):
    helper, calls = _helper([_response(ROW), _response(ROW, "https://texasattorneygeneral.gov/x")], monkeypatch)
    out = helper._answer_live("Using web search, list Paxton's cases. One line per case, exactly: RESULT | ...")
    assert len(calls) == 2 and calls[1][0] == "gemini-3.5-flash-lite"
    assert calls[1][1].startswith(grounded_search.SEARCH_FIRST)
    assert out["links"] and out["searched"] is True and out["step"] == "search-first retry"


def test_then_the_stronger_model(monkeypatch):
    helper, calls = _helper([_response(ROW), _response(ROW), _response(ROW, "https://a.gov/1")], monkeypatch)
    out = helper._answer_live("list Paxton's cases")
    assert [c[0] for c in calls] == ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite", grounded_search.search_retry_model()]
    assert grounded_search.search_retry_model() != "gemini-3.5-flash-lite"
    assert out["step"] == "stronger model" and out["links"]


def test_a_model_that_never_searches_falls_back_to_the_plain_search(monkeypatch):
    # the fake model never searches on the long question; the plain short search returns a sourced snippet
    snippet = "Texas reached a $1.375 billion settlement with Google in May 2025."
    helper, calls = _helper([_response(ROW), _response(ROW), _response(ROW),
                             _response(snippet, "https://texasattorneygeneral.gov/news/google")], monkeypatch)
    out = helper._answer_live("Using web search, list the most recent lawsuits brought by Texas Attorney General "
                              "Ken Paxton against large technology companies. One line per case, exactly: RESULT | x")
    assert len(calls) == 4
    assert "One line per case" not in calls[3][1] and "Paxton" in calls[3][1]   # a short query, not the long question
    assert out["step"] == "plain search" and out["searched"] is True
    assert out["supported"] and out["supported"][0]["sources"][0]["url"].startswith("https://texasattorneygeneral.gov")
    from services import grounded_rows   # the converting step turns the sourced snippet into a row
    rows = grounded_rows.backed_lines(out, "RESULT", converter=lambda prompt: (
        "RESULT | Google LLC | DTPA | 2022-01-24 | settled | $1.375 billion | none | 2025-05-09 | S1"))
    assert rows and rows[0][1][0]["url"].startswith("https://texasattorneygeneral.gov")   # a row with its source


def test_a_searched_answer_is_not_asked_again(monkeypatch):
    helper, calls = _helper([_response("RESULT | x", "https://a.gov/1")], monkeypatch)
    out = helper._answer_live("q")
    assert len(calls) == 1 and out["searched"] is True and out["step"] == "first try"


def test_never_searched_is_counted_reported_and_replayable(monkeypatch, tmp_path):
    # v13.52.2: the final answer is recorded even with no sources, so a replay reproduces the run instead of
    # failing the stage with ReplayMiss (v13.52 left it out)
    helper, calls = _helper([_response("RESULT | x")] * 4, monkeypatch)
    monkeypatch.setenv("EVENT_INTELLIGENCE_RECORD", "1")
    from services import replay_cache
    saved = {}
    monkeypatch.setattr(replay_cache, "put", lambda kind, k, answer, prompt="": saved.__setitem__(k, answer))
    out = helper.answer("q about Paxton cases")
    assert out["searched"] is False and not out["links"] and len(calls) == 4
    assert any(isinstance(v, dict) and v.get("text") == "RESULT | x" for v in saved.values())
    line = grounded_search.search_check_line()
    assert line.startswith("WARNING") and "0 of 1" in line and "NO SOURCES (never searched)" in line
    monkeypatch.setenv("EVENT_INTELLIGENCE_RECORD", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_REPLAY", "1")
    monkeypatch.setattr(replay_cache, "get", lambda kind, k: saved[k])
    assert helper.answer("q about Paxton cases")["text"] == "RESULT | x"   # replayed, no ReplayMiss, no call
    assert len(calls) == 4


def test_a_blind_run_never_sees_a_blocked_source_from_the_plain_search(monkeypatch):
    snippet = "Texas reached a settlement with Google."
    helper, calls = _helper([_response(ROW)] * 3 + [_response(snippet, "https://blocked.example/a")], monkeypatch)
    from services import blind_mode
    monkeypatch.setattr(blind_mode, "on", lambda: True)
    monkeypatch.setattr(blind_mode, "blocked_sites", lambda: ["blocked.example"])
    monkeypatch.setattr(blind_mode, "is_blocked", lambda s, sites: "blocked.example" in str(s.get("url")))
    monkeypatch.setattr(grounded_search, "_blind_suffix", lambda: "")
    out = helper._answer_live("list Paxton's cases")
    assert not out.get("links") and not any(seg.get("sources") for seg in out.get("supported") or [])
    assert out.get("step") != "plain search"


def test_the_budget_counts_the_retries(monkeypatch):
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    monkeypatch.setenv("EVENT_INTELLIGENCE_SEARCH_RETRY", "0")
    without = S.grounded_per_story()
    monkeypatch.setenv("EVENT_INTELLIGENCE_SEARCH_RETRY", "1")
    assert S.answer_retries_per_story() >= 8
    assert S.grounded_per_story() == without + S.answer_retries_per_story()
    from tools import fresh_run
    with_retry = fresh_run.per_story_new_calls()["lawsuit"]
    monkeypatch.setenv("EVENT_INTELLIGENCE_SEARCH_RETRY", "0")
    assert fresh_run.per_story_new_calls()["lawsuit"][1] < with_retry[1]


def test_try_variants_prints_the_search_check():
    from pathlib import Path
    assert "print(_gs.search_check_line())" in (Path(__file__).resolve().parents[2] / "try_variants.py").read_text(encoding="utf-8")


def test_the_search_check_starts_from_zero_each_run(monkeypatch):
    # v13.52.1 (review session): in the app several runs share one process
    helper, calls = _helper([_response("RESULT | x", "https://a.gov/1")], monkeypatch)
    helper._answer_live("q")
    assert grounded_search.ANSWER_STATS["asked"] == 1 and grounded_search.ANSWER_STEPS
    from services import gemini_llm_service
    gemini_llm_service.reset_run_counters()
    assert grounded_search.ANSWER_STATS["asked"] == 0 and not grounded_search.ANSWER_STEPS
    assert grounded_search.search_check_line() == ""


def test_a_full_run_prints_the_search_check():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[2] / "tools" / "fresh_run.py").read_text(encoding="utf-8")
    assert "print(_gs.search_check_line())" in text
