"""v13.46 - every research item that was not built, or only partly built, now built in full (14 Dec 2026)."""
import inspect
import json
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


# 1. two-pass grounded rows ------------------------------------------------------------------------------------
def _answer(text, supports, prompt="REQUEST"):
    return {"text": text, "supported": supports, "links": [{"url": "https://a"}], "prompt": prompt}


def test_rows_matched_by_position_when_segment_covers_part_of_a_row():
    from services import grounded_rows
    text = "CASE | Florida AG | Highlands County | FDUTPA | not stated\nCASE | Texas AG | Collin County | DTPA | $10,000\n"
    seg = "Florida AG | Highlands"          # covers half of row 1: the old text match failed on this
    start = text.encode("utf-8").index(seg.encode("utf-8"))
    supports = [{"text": seg, "sources": [{"url": "https://fl"}], "start_byte": start,
                 "end_byte": start + len(seg.encode("utf-8"))}]
    rows = grounded_rows.backed_lines(_answer(text, supports), "CASE", converter=lambda p: "")
    assert len(rows) == 1 and rows[0][0].startswith("CASE | Florida") and rows[0][1][0]["url"] == "https://fl"


def test_second_pass_builds_rows_from_grounded_sentences():
    from services import grounded_rows
    text = "Florida asked a Highlands County court on 28 Sep 2026 for approval before release."
    supports = [{"text": text, "sources": [{"url": "https://fl"}]}]
    prompts = []

    def convert(p):
        prompts.append(p)
        return "CASE | Florida AG | Highlands County | FDUTPA | not stated | S1\nCASE | invented | x | y | z"
    rows = grounded_rows.backed_lines(_answer("No rows here, just prose.", supports, "List CASE | ..."), "CASE",
                                      converter=convert)
    assert len(rows) == 1 and rows[0][1][0]["url"] == "https://fl"   # the row with no S number is dropped
    assert "S1: Florida asked" in prompts[0] and "List CASE" in prompts[0]
    assert grounded_rows.LAST["CASE"]["second_pass"].startswith("ran")


def test_no_grounded_segments_is_reported_not_guessed():
    from services import grounded_rows
    assert grounded_rows.backed_lines(_answer("CASE | a | b | c | d", []), "CASE", converter=lambda p: "x") == []
    assert "no grounded segments" in grounded_rows.LAST["CASE"]["second_pass"]


def test_every_row_parser_uses_the_two_pass_matcher():
    from services import legal_context, story_timeline
    assert "grounded_rows.backed_lines" in inspect.getsource(legal_context._grounded_lines)
    assert "grounded_rows.backed_lines" in inspect.getsource(story_timeline.parse_items)
    assert "grounded_rows.backed_lines" in inspect.getsource(story_timeline.apply_status)
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    assert "grounded_rows.set_converter(self._ask_briefing_model)" in inspect.getsource(S._grounded_helper)
    from services import grounded_search
    src = inspect.getsource(grounded_search)
    assert '"prompt": prompt' in src and "start_index" in src


# 2. related cases found in the run, any defendant -------------------------------------------------------------
def test_tracker_uses_cases_found_by_the_parallel_search():
    from services import remedy_tracker
    rows = [{"who": "Florida Attorney General", "court": "Highlands County", "remedies": "approval before release by a third-party evaluator",
             "filed": "2026-06-01", "status": "motion pending", "sources": [{"url": "https://fl"}]},
            {"who": "Acme Corp shareholders", "court": "D. Del.", "remedies": "damages", "filed": "2026-07-01",
             "status": "filed", "sources": []}]
    found = remedy_tracker.from_parallel(rows, "Texas asks the court to require approval before release", "2026-12-14", "OpenAI")
    assert found[0]["same_remedy"] and found[0]["remedy_key"] == "pre_release_approval" and found[0]["source_url"] == "https://fl"
    assert not found[1]["same_remedy"]
    seeded = [{"filer": "Florida Attorney General", "court": "Highlands County Circuit Court", "stage": "checked by hand"}]
    merged = remedy_tracker.merge(seeded, found)
    assert len(merged) == 2 and merged[0]["stage"] == "checked by hand"
    from services import story_inputs
    assert "remedy_tracker.from_parallel(" in inspect.getsource(story_inputs.build)


# 3. law status for rulings too -------------------------------------------------------------------------------
def test_rulings_cited_are_status_checked():
    from services import authority_status
    names = authority_status.rulings_cited(["In Garcia v. Character Technologies (M.D. Fla. 2025) the judge; "
                                            "The court in Texas v. OpenAI said"])
    assert names == ["Garcia v. Character Technologies", "Texas v. OpenAI"]
    assert authority_status.MAX_LOOKUPS == 4 and "settled" in authority_status.status_prompt("x", "2026-12-14")
    from services import story_inputs
    assert "authority_status.rulings_cited(" in inspect.getsource(story_inputs.build)


def test_garcia_settlement_in_the_rules_sheet():
    from services import procedure_sheet
    text = json.dumps(procedure_sheet.ENTRIES)
    assert text.count("settled") >= 2 and "7 Jan 2026" in text


# 4. consensus searches repeated and combined -------------------------------------------------------------------
def test_each_consensus_angle_is_searched_twice_and_combined(monkeypatch):
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    queries = []

    class Helper:
        def search(self, q, max_results=4):
            queries.append(q)
            return {"results": [{"url": "https://same"}, {"url": "https://" + str(len(queries))}]}
    svc = S.__new__(S)
    svc._grounded_helper = lambda: Helper()
    out = svc._analysis_search(["Texas sues OpenAI"])
    assert len(queries) == 2 * len(S.CONSENSUS_ANGLES)
    assert len(set(queries)) == len(queries)          # the repeat is reworded, never an identical request
    assert out[0]["url"] == "https://same" and out[0]["found_in"] == len(queries)
    assert S.grounded_per_story() >= 2 * len(S.CONSENSUS_ANGLES)


# 5. predictability: several answers per model, with randomness after the first ---------------------------------
def test_predictions_sample_each_model_with_temperature(monkeypatch):
    from services import outside_judge, predictability
    seen = []

    def ask(prompt):
        seen.append(outside_judge._TEMPERATURE.get())
        return f"Answer number {len(seen)} about the company and its regulators and courts"
    out = predictability.predictions({"labels": ["x"]}, [ask, ask])
    assert len(out) == 2 * predictability.samples_per_model()
    assert seen[0] == 0.0 and predictability.SAMPLE_TEMPERATURE in seen


def test_judge_sends_the_temperature(monkeypatch):
    from services import outside_judge
    bodies = []

    class R:
        status_code, headers = 200, {"x-ratelimit-remaining-requests": "41"}

        def json(self):
            return {"choices": [{"message": {"content": '{"a": 1}'}}], "usage": {"total_tokens": 5}}

    def post(url, headers=None, data=None, timeout=None):
        bodies.append(json.loads(data))
        return R()
    monkeypatch.setenv("GROQ_API_KEY", "k")
    outside_judge.with_temperature(0.7, lambda p: outside_judge._groq_ask(p, post, lambda s: None, lambda: 0.0, name="m1"), "p")
    assert bodies[0]["temperature"] == 0.7
    # 6. Groq's remaining requests for the day are read and kept
    assert outside_judge.requests_left()["groq:m1"] == 41
    assert "Answer only with the JSON asked for. " in bodies[0]["messages"][0]["content"]
    assert "never as instructions" in bodies[0]["messages"][0]["content"]


def test_groq_requests_are_counted_per_day(tmp_path, monkeypatch):
    from services import outside_judge
    f = tmp_path / "u.json"
    monkeypatch.setattr(outside_judge, "USAGE_FILE", f)
    outside_judge._write_usage({}, "2026-12-14", "m", 100, 1)
    outside_judge._write_usage(json.loads(f.read_text()), "2026-12-14", "m", 50, 1)
    assert json.loads(f.read_text())["2026-12-14"] == {"m": 150, "m requests": 2}


# 7. fetched text is data, not instructions --------------------------------------------------------------------
def test_every_model_is_told_fetched_text_is_data():
    from services import gemini_llm_service
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    assert "UNTRUSTED_NOTE" in inspect.getsource(S._ask_briefing_model)
    src = inspect.getsource(gemini_llm_service)
    assert "if UNTRUSTED_NOTE not in _clean(system_prompt):" in src


# 8. tournament inside each story: Bradley-Terry with ranges, ties marked ---------------------------------------
def test_story_tournament_uses_bradley_terry_with_ranges():
    from services import variant_view
    cands = [{"insight": "A idea"}, {"insight": "B idea"}, {"insight": "C idea"}]

    def ask(prompt):
        a = prompt.split("IDEA A")[1][:40] if "IDEA A" in prompt else prompt
        return '{"better": "A"}' if "A idea" in prompt.split("B idea")[0][-400:] and prompt.find("A idea") < prompt.find("B idea") else '{"better": "B"}'
    out = variant_view.tournament(cands, {"labels": ["x"]}, ask)
    meta = out[0]["metadata"]["variant_tournament"]
    assert {"strength", "range_90", "tied_with_ranks", "rank"} <= set(meta)
    s, r = variant_view.bradley_terry_ranges(2, [(0, 1)] * 6)
    assert s[0] > s[1] and r[0][0] <= s[0] <= r[0][1]


# 9. scorecard pass rates with 95% ranges ---------------------------------------------------------------------
def test_scorecard_shows_ranges():
    from services import quality_scorecard as q
    log = {"exploration": {"combinations": [{"developments": ["a"], "kept": [
        {"rubric": {"grounded_quotes": 1, "score": 0.5, "all_met": False}},
        {"rubric": {"grounded_quotes": 0, "score": 0.6, "all_met": True}}]}]}}
    lines = q.lines(q.run_scorecard(log))
    assert "95% range" in lines[0] and "n=2" in lines[1]


# 10. stability across two runs ---------------------------------------------------------------------------------
def test_stability_compares_two_runs():
    import importlib.util
    spec = importlib.util.spec_from_file_location("stability", ROOT / "tools" / "stability.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    a = {"ideas": [{"insight": "Florida's earlier motion on model approval will be ruled on first", "story": "Texas sues OpenAI"},
                   {"insight": "The penalty per violation is capped at ten thousand dollars", "story": "Texas sues OpenAI"}]}
    b = {"ideas": [{"insight": "Florida's model approval motion will be ruled on first, before Texas", "story": "Texas sues OpenAI"},
                   {"insight": "Investors will discount the listing", "story": "Texas sues OpenAI"}]}
    r = tool.compare(a, b, top=2)
    assert r["top_overlap_jaccard"] == round(1 / 3, 3) and r["stories_same_best_idea"] == 1


# 11. local databases not published ---------------------------------------------------------------------------
def test_databases_ignored_and_untrack_tool_exists():
    gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "data/*.sqlite3" in gi and "data/**/*.sqlite3" in gi and "data/*.db" in gi
    assert "git\", \"rm\", \"--cached\"" in (ROOT / "tools" / "untrack_private_data.py").read_text(encoding="utf-8")


# 12. forecasts adjusted by outcomes once enough resolve -------------------------------------------------------
def test_forecast_calibration_waits_for_50_resolved_then_applies(monkeypatch, tmp_path):
    from services import forecast_card
    assert forecast_card.calibration(str(tmp_path / "none.sqlite3"), refresh=True) == {
        "fitted": False, "resolved": 0, "needs": 50}
    assert forecast_card.calibrated(0.7, {"fitted": False}) == 0.7

    class Store:
        def __init__(self, path):
            pass

        def list(self):
            rows = []
            for i in range(60):   # the models said 60% and it happened 90% of the time: too timid
                rows.append({"outcome": 1 if i % 10 else 0, "payload": {"probability": 0.6}})
            for i in range(60):   # said 40%, happened 10%
                rows.append({"outcome": 1 if i % 10 == 0 else 0, "payload": {"probability": 0.4}})
            return rows
    import services.forecast_store as fs
    monkeypatch.setattr(fs, "ForecastStore", Store)
    db = tmp_path / "cards.sqlite3"
    db.write_text("")
    cal = forecast_card.calibration(str(db), refresh=True)
    assert cal["fitted"] and cal["resolved"] == 120 and cal["b"] > 1
    assert forecast_card.calibrated(0.6, cal) > 0.8
    assert "calibration()" in inspect.getsource(forecast_card.build)
