"""v13.43: run cost priced per model; Flex tier with Standard fallback; grounded tokens and searches counted."""
from datetime import date

import pytest

from services import gemini_llm_service as g
from services import gemini_prices as gp


def test_prices_from_the_pricing_page():
    row = {"prompt_tokens": 1_000_000, "cached_tokens": 0, "output_tokens": 1_000_000, "thinking_tokens": 0}
    assert gp.cost_usd("gemini-3.1-pro-preview", row) == pytest.approx(14.0)
    assert gp.cost_usd("gemini-3.8-flash", row, date(2026, 12, 14)) == pytest.approx(4.5)
    assert gp.cost_usd("gemini-3.8-flash", row, date(2027, 1, 1)) == pytest.approx(9.0)   # doubles on 1 Jan


def test_cached_and_flex_tokens_are_cheaper():
    full = {"prompt_tokens": 1_000_000, "cached_tokens": 0, "output_tokens": 0}
    cached = dict(full, cached_tokens=1_000_000)
    assert gp.cost_usd("gemini-3.8-flash", cached, date(2026, 12, 14)) == pytest.approx(0.075)
    assert gp.cost_usd("gemini-3.8-flash (flex)", full, date(2026, 12, 14)) == pytest.approx(0.375)
    # Pro's Flex caching is "Same as Standard"
    assert gp.cost_usd("gemini-3.1-pro-preview (flex)", cached) == pytest.approx(0.20)


def test_unknown_model_is_never_under_counted():
    row = {"prompt_tokens": 1_000_000, "output_tokens": 0}
    assert gp.cost_usd("gemini-9-ultra", row) == pytest.approx(2.0)
    assert gp.run_cost({"gemini-9-ultra": row})["assumed_prices"] == ["gemini-9-ultra"]


def test_usage_rows_keep_cached_tokens_and_flex_apart():
    g.usage_snapshot(reset=True)
    g.record_usage("gemini-3.8-flash", {"prompt_token_count": 100, "cached_content_token_count": 60})
    g.record_usage("gemini-3.8-flash", {"prompt_token_count": 50}, flex=True)
    snap = g.usage_snapshot(reset=True)
    assert snap["gemini-3.8-flash"]["cached_tokens"] == 60
    assert snap["gemini-3.8-flash (flex)"]["prompt_tokens"] == 50


def test_flex_switches_off_after_three_fallbacks_in_a_row(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_GEMINI_FLEX", "1")
    g.reset_run_counters()
    assert g.flex_wanted()
    g.flex_result(False, 60); g.flex_result(True); g.flex_result(False, 60); g.flex_result(False, 60)
    assert g.flex_wanted()                         # a served request resets the streak
    g.flex_result(False, 60)
    assert not g.flex_wanted()
    assert g.flex_stats()["fell_back"] == 4
    g.reset_run_counters()
    assert g.flex_wanted()
    monkeypatch.delenv("EVENT_INTELLIGENCE_GEMINI_FLEX")
    assert not g.flex_wanted()                     # off unless asked for


def test_flex_request_falls_back_to_standard(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_GEMINI_FLEX", "1")
    monkeypatch.delenv("EVENT_INTELLIGENCE_LLM_PROXY_DIR", raising=False)
    g.reset_run_counters()
    g.usage_snapshot(reset=True)
    tiers = []

    class Usage:
        prompt_token_count, candidates_token_count, total_token_count = 10, 5, 15
        thoughts_token_count, cached_content_token_count = 0, 0

    class Response:
        text = '{"ok": true}'
        usage_metadata = Usage()
        candidates = []

    class Models:
        def generate_content(self, model, contents, config):
            tier = getattr(config, "service_tier", None)
            tiers.append(str(getattr(tier, "value", tier)))
            if tiers[-1] == "flex":
                raise TimeoutError("flex busy")
            return Response()

    try:
        from google.genai import types
    except ImportError:
        pytest.skip("google-genai not installed")
    if "service_tier" not in types.GenerateContentConfig.model_fields:
        pytest.skip("this google-genai has no service_tier")
    monkeypatch.setenv("EVENT_INTELLIGENCE_REPLAY", "")
    service = g.GeminiLLMService(api_key="test-key", model_name="gemini-3.8-flash")
    service._client = type("C", (), {"models": Models()})()
    assert "ok" in service.ask("hello")
    assert tiers == ["flex", "standard"] or tiers == ["flex", "None"]   # Flex tried, then the same request on Standard
    assert g.flex_stats()["fell_back"] == 1
    snap = g.usage_snapshot(reset=True)
    assert "gemini-3.8-flash" in snap and "gemini-3.8-flash (flex)" not in snap   # billed as Standard


def test_flex_served_is_billed_as_flex(monkeypatch):
    try:
        from google.genai import types
    except ImportError:
        pytest.skip("google-genai not installed")
    monkeypatch.setenv("EVENT_INTELLIGENCE_GEMINI_FLEX", "1")
    g.reset_run_counters()
    g.usage_snapshot(reset=True)

    class Usage:
        prompt_token_count, candidates_token_count, total_token_count = 10, 5, 15
        thoughts_token_count, cached_content_token_count = 0, 0

    class Response:
        text = '{"ok": true}'
        usage_metadata = Usage()
        candidates = []

    class Models:
        def generate_content(self, model, contents, config):
            return Response()

    service = g.GeminiLLMService(api_key="test-key", model_name="gemini-3.8-flash")
    service._client = type("C", (), {"models": Models()})()
    service.ask("hello again")
    assert "gemini-3.8-flash (flex)" in g.usage_snapshot(reset=True)
    assert g.flex_stats()["served"] == 1


def test_duplicate_requests_are_counted():
    g.reset_run_counters()
    g.note_request("a"); g.note_request("b"); g.note_request("a")
    assert g.duplicate_requests() == 1


def test_grounded_calls_record_tokens():
    from services import grounded_search
    g.usage_snapshot(reset=True)

    class Usage:
        prompt_token_count, candidates_token_count, total_token_count = 200, 20, 220
        thoughts_token_count, cached_content_token_count = 0, 0

    class Response:
        usage_metadata = Usage()
        candidates = []

    grounded_search._account("gemini-3.5-flash-lite", Response())
    assert g.usage_snapshot(reset=True)["gemini-3.5-flash-lite"]["prompt_tokens"] == 200


def test_fresh_run_estimate_gives_rupees():
    from tools import fresh_run
    lo, hi, basis = fresh_run.rupees_per_call()
    assert 0 < lo <= hi and basis


def _fake_service(monkeypatch, fail_create=False, fail_cached=False):
    try:
        from google.genai import types  # noqa: F401
    except ImportError:
        pytest.skip("google-genai not installed")
    monkeypatch.delenv("EVENT_INTELLIGENCE_GEMINI_FLEX", raising=False)
    sent = []

    class Usage:
        prompt_token_count, candidates_token_count, total_token_count = 10, 5, 15
        thoughts_token_count, cached_content_token_count = 0, 8

    class Response:
        text = '{"ok": true}'
        usage_metadata = Usage()
        candidates = []

    class Models:
        def generate_content(self, model, contents, config):
            sent.append({"contents": contents, "cached": getattr(config, "cached_content", None),
                         "system": getattr(config, "system_instruction", None)})
            if fail_cached and getattr(config, "cached_content", None):
                raise RuntimeError("cache expired")
            return Response()

    class Caches:
        made, deleted = [], []

        def create(self, model, config):
            if fail_create:
                raise RuntimeError("too small")
            Caches.made.append({"model": model, "contents": config.contents, "system": config.system_instruction})
            return type("Cache", (), {"name": f"cachedContents/{len(Caches.made)}"})()

        def delete(self, name):
            Caches.deleted.append(name)

    service = g.GeminiLLMService(api_key="test-key", model_name="gemini-3.1-pro-preview")
    service._client = type("C", (), {"models": Models(), "caches": Caches()})()
    return service, sent, Caches


def test_shared_start_goes_in_an_explicit_cache_once(monkeypatch):
    service, sent, caches = _fake_service(monkeypatch)
    g.reset_run_counters()
    shared = "EVIDENCE " * 3000
    key = g.share_prefix(shared)
    assert key
    for lens in ("one", "two", "three"):
        service.ask(shared + f"\n\nTASK: ONE candidate insight through the {lens} lens", system_prompt="SYS")
    assert len(caches.made) == 1 and caches.made[0]["system"].startswith("SYS")     # one cache for the story
    assert all(s["cached"] == "cachedContents/1" and s["system"] is None for s in sent)
    assert sent[0]["contents"].startswith("\n\nTASK: ONE candidate") and len(sent[0]["contents"]) < 100
    assert g.cache_stats() == {"created": 1, "used": 3, "failed": 0}
    g.release_prefix(key)
    assert caches.deleted == ["cachedContents/1"]
    service.ask(shared + "\n\nTASK: later", system_prompt="SYS")          # released: full prompt again
    assert sent[-1]["cached"] is None and sent[-1]["contents"].startswith("EVIDENCE")


def test_cache_failures_send_the_full_prompt(monkeypatch):
    service, sent, _ = _fake_service(monkeypatch, fail_create=True)
    g.reset_run_counters()
    shared = "EVIDENCE " * 3000
    key = g.share_prefix(shared)
    service.ask(shared + "\n\nTASK: x", system_prompt="SYS")
    assert sent[-1]["cached"] is None and sent[-1]["contents"] == shared + "\n\nTASK: x" and sent[-1]["system"].startswith("SYS")
    g.release_prefix(key)
    service, sent, _ = _fake_service(monkeypatch, fail_cached=True)
    key = g.share_prefix(shared)
    service.ask(shared + "\n\nTASK: y", system_prompt="SYS")
    assert sent[-1]["cached"] is None and sent[-1]["contents"] == shared + "\n\nTASK: y" and sent[-1]["system"].startswith("SYS")
    g.release_prefix(key)


def test_short_or_switched_off_prefixes_are_not_cached(monkeypatch):
    assert g.share_prefix("short") == ""
    monkeypatch.setenv("EVENT_INTELLIGENCE_EXPLICIT_CACHE", "0")
    assert g.share_prefix("x" * 30000) == ""


def test_groq_json_mode_refusal_is_asked_again_without_it(monkeypatch):
    import json as _json
    from services import outside_judge
    monkeypatch.setenv("GROQ_API_KEY", "k")
    outside_judge.reset()
    outside_judge._RECENT_TOKENS.clear()
    bodies = []

    class R:
        def __init__(self, status, body):
            self.status_code, self._b, self.headers, self.text = status, body, {}, _json.dumps(body)

        def json(self):
            return self._b

    def post(url, headers, data, timeout):
        body = _json.loads(data)
        bodies.append(body)
        if "response_format" in body:
            return R(400, {"error": {"message": "Failed to validate JSON. Please adjust your prompt.",
                                     "code": "json_validate_failed"}})
        return R(200, {"choices": [{"message": {"content": 'Here: {"p": 0.4}'}}], "usage": {"total_tokens": 9}})

    assert outside_judge.ask_other_developer("x", post=post) == 'Here: {"p": 0.4}'
    assert "response_format" in bodies[0] and "response_format" not in bodies[1]
    assert outside_judge.OTHER_DEVELOPER_MODELS == ("qwen/qwen3.8-27b",)
    outside_judge.reset()


def test_story_labels_lose_page_furniture():
    from services.same_story import clean_label
    assert clean_label("Jon Brodkin – Nov 17, 2026 1:13 pm | 89 Credit: Getty Images | Visual China Group "
                       "California sued OpenAI yesterday, alle") == "California sued OpenAI yesterday, alle"
    assert clean_label("Paxton lawsuit seeks new AI model restrictions in Texas as UT assesses policy – The Daily "
                       "Texan # Paxton lawsuit seeks n") == "Paxton lawsuit seeks new AI model restrictions in Texas as UT assesses policy"
    assert clean_label("Nvidia earnings beat estimates") == "Nvidia earnings beat estimates"


def test_california_codes_are_read_without_a_state_prefix():
    from services import legal_context
    cites = legal_context.statutes_cited(["violates Business and Professions Code section 17200 and Civil Code "
                                          "section 3479", "Tex. Bus. & Com. Code s. 17.47"])
    assert cites == ["Cal. Bus. & Prof. Code § 17200", "Cal. Civ. Code § 3479"]


def test_missing_parts_and_untraced_quotes_get_the_second_repair():
    from services import variant_view
    assert variant_view.only_mechanical(["call_horizon_364_days", "no_forecast_probability",
                                         "legal_quote_not_in_source", "deadline_beyond_horizon"])
    assert not variant_view.only_mechanical(["forecast_not_uncertain"])        # a weak idea is not repaired twice
