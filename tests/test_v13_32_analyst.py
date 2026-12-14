"""v13.32: research report of 23 Nov - analogy table, legal chain, milestone forecast with probability, library
outside view, novelty against news, verified full write-up, optional precedent item, evaluation tools."""
import csv
import json

import pytest

from services import case_library, expansion, quality_scorecard, semantic_novelty, variant_view

RECORDS = [
    {"evidence_id": "E1", "event_id": "EV1",
     "text": "Texas sued OpenAI under the Deceptive Trade Practices Act in Collin County District Court."},
    {"evidence_id": "E2", "event_id": "EV1",
     "text": "The petition asks the court to appoint an independent evaluator to approve new ChatGPT models before release."},
]
CASES = [
    {"case_id": "CASE-FB", "name": "United States v. Facebook, Inc. (FTC privacy order)", "jurisdiction": "D.D.C.",
     "year": "2020", "key_holding": "Independent privacy assessments.", "outcome": "plaintiff prevailed: order approved",
     "time_to_outcome_days": "274", "similarity": 0.7},
    {"case_id": "CASE-AP", "name": "United States v. Apple Inc. (e-books external compliance monitor)",
     "jurisdiction": "2d Cir.", "year": "2015", "key_holding": "Monitor kept.", "outcome": "plaintiff prevailed: monitor kept",
     "time_to_outcome_days": "631", "similarity": 0.6},
]
VIEW = {"labels": ["Texas sues OpenAI"], "cases": CASES, "claims": [{"claim": "Texas filed a lawsuit against OpenAI."}]}


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_ANALYST_CHECKS", "1")


def good_candidate():
    return {"insight": "Texas wants a court to approve ChatGPT releases.", "variant_perception": {
        "analogies": [{"case_id": "CASE-FB", "shared": "independent overseer", "disanalogy": "audits after release"},
                      {"case_id": "CASE-AP", "shared": "court-imposed monitor", "disanalogy": "checks a compliance program"}],
        "contrast": "Unlike the Facebook assessor and the Apple monitor, the Texas evaluator would approve releases in advance.",
        "legal_chain": {"hook": "Texas DTPA", "hook_quote": "under the Deceptive Trade Practices Act",
                        "remedy": "pre-release evaluator",
                        "remedy_quote": "appoint an independent evaluator to approve new ChatGPT models",
                        "contested_step": "whether a deception statute supports a pre-release gate"},
        # v13.44: the records the quotes come from carry steps of the argument (quote_not_load_bearing)
        "mechanism_chain": [{"step": "Texas sues under the DTPA", "evidence_ids": ["E1"]},
                            {"step": "it asks for a pre-release evaluator", "evidence_ids": ["E2"]}],
        "forecast_probability": 0.35}}


def test_library_outside_view_is_computed_by_code():
    view = case_library.outside_view(CASES, CASES + [{"time_to_outcome_days": "100", "outcome": "defendant prevailed"}])
    assert view["library"] == {"cases": 3, "horizon_days": 365, "within": 2, "share": 0.67, "median_days": 274}
    assert view["outcome_mix"]["shares"] == {"plaintiff": 1.0}
    assert "2 of 3 cases" in view["text"]


def test_analyst_checks_pass_a_complete_candidate():
    assert variant_view.analyst_problems(good_candidate(), VIEW, RECORDS) == []


def test_analyst_checks_name_what_is_missing():
    bad = good_candidate()
    vp = bad["variant_perception"]
    vp["analogies"] = vp["analogies"][:1]
    vp["legal_chain"]["remedy_quote"] = "a remedy the records never mention at all"
    del vp["forecast_probability"]
    problems = variant_view.analyst_problems(bad, dict(VIEW, earlier_theses=["an earlier thesis"]), RECORDS)
    assert set(problems) == {"analogy_table_incomplete", "legal_quote_not_in_source", "no_forecast_probability",
                             "no_prior_relation"}


def test_contrast_must_name_a_precedent():
    cand = good_candidate()
    cand["variant_perception"]["contrast"] = "This is new."
    assert variant_view.analyst_problems(cand, VIEW, RECORDS) == ["no_contrast"]


def test_checks_off_switch(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_ANALYST_CHECKS", "0")
    assert variant_view.analyst_problems({"insight": "x"}, VIEW, RECORDS) == []


def test_repair_carries_the_new_fields():
    answer = json.dumps({"insight": "Revised.", "variant_perception": dict(good_candidate()["variant_perception"],
                                                                          rival_hypothesis="bargaining chip")})
    out = variant_view.apply_repair({"insight": "old"}, answer, ["no_contrast"])
    assert out["variant_perception"]["contrast"].startswith("Unlike")
    assert out["variant_perception"]["legal_chain"]["hook"] == "Texas DTPA"
    assert out["variant_perception"]["forecast_probability"] == 0.35


def test_move_prompt_asks_for_the_table_chain_and_milestone():
    text = variant_view.move_instruction(VIEW, "mechanism_explainer")
    assert "ANALOGIES" in text and "LEGAL MECHANISM" in text and "MILESTONE" in text


def test_horizon_is_a_milestone_window():
    assert variant_view.MAX_HORIZON_DAYS == 180


def test_novelty_compares_with_the_story_news(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_NOVELTY_VS_NEWS", "1")
    rows = semantic_novelty.reference_texts({"_records": RECORDS})
    assert any(r["kind"] == "news" for r in rows)


def test_full_write_up_keeps_only_verified_cited_sentences():
    cand = good_candidate()
    cand["variant_perception"].update({"mechanism_chain": [
        {"step": "s1", "evidence_ids": ["E1"], "quote": "Texas sued OpenAI under the Deceptive Trade Practices Act"},
        {"step": "s2", "evidence_ids": ["E2"], "quote": "approve new ChatGPT models before release"}],
        "rival_hypothesis": "a bargaining chip"})
    cand["forecast_contract"] = {"question": "Will Texas seek a temporary injunction naming the evaluator?",
                                 "deadline": "2027-03-01"}
    written = {"sections": [
        {"name": "thesis", "sentences": [{"text": "Texas wants a court gate on releases.", "ids": ["C1"]}]},
        {"name": "mechanism", "sentences": [{"text": "It sued under the DTPA.", "ids": ["F1"]},
                                            {"text": "A made-up fine of $9 billion applies.", "ids": ["F1"]},
                                            {"text": "No source here.", "ids": []}]},
        {"name": "precedent", "sentences": [{"text": "Facebook's assessor checked after the fact.", "ids": ["F5"]}]},
        {"name": "rival", "sentences": [{"text": "Assumption: Texas would trade the gate for money.", "ids": []}]}]}

    def verify(prompt):
        return json.dumps({"supported": "$9 billion" not in prompt})
    out = expansion.expand(cand, VIEW, RECORDS, write=lambda p: json.dumps(written), verify=verify)
    assert out["checked"] and "9 billion" not in out["text"] and "No source here" not in out["text"]
    assert "DTPA" in out["text"] and "Assumption:" in out["text"]
    assert {d["reason"].split(":")[0] for d in out["dropped"]} == {"unsupported", "no_ledger_id"}


def test_write_up_with_too_little_support_is_not_shown():
    cand = good_candidate()
    out = expansion.expand(dict(cand, forecast_contract={"question": "Q?", "deadline": "2027-01-01"}), VIEW, RECORDS,
                           write=lambda p: json.dumps({"sections": [{"name": "thesis", "sentences": [
                               {"text": "One.", "ids": ["F1"]}]}]}),
                           verify=lambda p: json.dumps({"supported": True}))
    assert out["text"] == "" and out["reason"] == "too_little_supported"


def test_precedent_item_only_where_it_applies():
    assert "precedent" not in quality_scorecard.score_problems([], {})
    row = quality_scorecard.score_problems(["no_contrast"], {"precedent": True})
    assert row["precedent"] == 0
    full = quality_scorecard.score_problems([], {"forecast": True, "not_restated": True, "uncontradicted": True,
                                                 "precedent": True})
    assert full["precedent"] == 1 and full["all_met"]


def test_generator_normaliser_keeps_the_new_fields():
    from agents.strategic_inference_agent import StrategicInferenceAgent
    out = StrategicInferenceAgent._normalize_variant_perception(good_candidate()["variant_perception"])
    assert out["analogies"][0]["case_id"] == "CASE-FB" and out["legal_chain"]["contested_step"]


def test_blind_pairs_parity_needs_100_judgments_and_writes_labels(tmp_path, monkeypatch):
    import tools.blind_pairs as bp
    monkeypatch.setattr(bp, "DATA", tmp_path)
    with (tmp_path / "blind_pairs_input.csv").open("w", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, fieldnames=["event", "pipeline_text", "pipeline_date", "benchmark_text",
                                          "benchmark_source", "benchmark_date"])
        w.writeheader()
        w.writerow({"event": "e", "pipeline_text": "app text here", "pipeline_date": "2026-01-01",
                    "benchmark_text": "By Ben Thompson\nStratechery says other text", "benchmark_source": "S",
                    "benchmark_date": "2026-02-01"})
    assert bp.make(raters=2, normalize=False) == 0
    sheets = sorted(tmp_path.glob("blind_sheet_r*.csv"))
    assert len(sheets) == 2
    rows = [list(csv.DictReader(p.open(encoding="utf-8"))) for p in sheets]
    assert rows[0][0]["A"] == rows[1][0]["B"]   # position swapped between raters
    assert "Stratechery" not in rows[0][0]["A"] + rows[0][0]["B"]
    for path, sheet in zip(sheets, rows):
        app_side = "A" if sheet[0]["A"].startswith("app") else "B"
        sheet[0]["choice"] = app_side
        with path.open("w", newline="", encoding="utf-8") as h:
            w = csv.DictWriter(h, fieldnames=list(sheet[0]))
            w.writeheader()
            w.writerows(sheet)
    assert bp.score() == 0
    labels = list(csv.DictReader((tmp_path / "pairwise_labels.csv").open(encoding="utf-8")))
    assert len(labels) == 2 and labels[0]["my_rating"] == "good"
    low, _ = bp.wilson(60, 100)
    assert round(low, 2) == 0.50


def test_judge_qualification_parses_answers():
    from tools import qualify_judges
    assert qualify_judges.answer_of('{"answer": 3}') == 3
    assert "HOLDINGS" in qualify_judges.prompt({"context": "x <HOLDING>", "endings": ["a", "b"], "label": 0})


def test_novelty_threshold_fit(tmp_path, monkeypatch, capsys):
    from tools import calibrate_novelty as cn
    monkeypatch.setattr(cn, "LABELS", tmp_path / "labels.csv")
    with (tmp_path / "labels.csv").open("w", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, fieldnames=["candidate", "other", "kind", "similarity", "same_point"])
        w.writeheader()
        for n, sim in enumerate([0.95, 0.9, 0.88, 0.86, 0.85, 0.7, 0.68, 0.6, 0.55, 0.5]):
            w.writerow({"candidate": f"c{n}", "other": f"o{n}", "kind": "news", "similarity": sim,
                        "same_point": "y" if sim >= 0.85 else "n"})
    assert cn.fit() == 0
    assert "EVENT_INTELLIGENCE_NOVELTY_REVISE_AT=0.85" in capsys.readouterr().out


def test_select_repairs_a_missing_legal_chain_and_writes_the_verified_analysis(monkeypatch):
    """End to end through _variant_select with the analyst checks and the write-up on (fake judges)."""
    from datetime import datetime, timedelta, timezone
    from services import outside_judge
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    from tests.test_v13_29_variant_perception import RECORDS as R29, VIEW as V29, cand, vp
    monkeypatch.setenv("EVENT_INTELLIGENCE_VARIANT_VIEW", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_VARIANT_PERCEPTION", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_EXPANSION", "1")
    monkeypatch.setattr(outside_judge, "available", lambda *a, **k: True)
    monkeypatch.setattr(outside_judge, "model", lambda *a, **k: "openai/gpt-oss-120b")
    monkeypatch.setattr(outside_judge, "available_simple", lambda: True)
    monkeypatch.setattr(outside_judge, "model_simple", lambda: "openai/gpt-oss-20b")
    near = (datetime.now(timezone.utc) + timedelta(days=60)).isoformat()

    def ask(prompt, *a, **k):
        if prompt.startswith("You are a forecaster"):
            return json.dumps({"p_outside_view": 0.45, "p_if_thesis_true": 0.7, "p_if_thesis_false": 0.3})
        if prompt.startswith("Do these source records CONTRADICT"):
            return '{"contradicted": false}'
        if prompt.startswith("Is every factual statement"):
            return '{"supported": true}'
        if prompt.startswith("Remove every number"):
            return '{"still_follows": false}'
        return '{"reasons": []}'
    monkeypatch.setattr(outside_judge, "ask", ask)
    monkeypatch.setattr(outside_judge, "ask_simple", ask)
    chain = {"hook": "California public nuisance law", "hook_quote": "California sued OpenAI over 80 loss-of-control incidents",
             "remedy": "liability for the incidents", "remedy_quote": "citing 80 incidents",
             "contested_step": "whether promotion counts as creating a nuisance"}
    fixed_vp = vp(legal_chain=chain, forecast_probability=0.4)
    missing = cand(variant_perception=vp(forecast_probability=0.4),
                   forecast_contract={"question": "Will the court let the nuisance count proceed?", "deadline": near})

    def brief(prompt):
        if prompt.startswith("Write the full analysis"):
            return {"sections": [{"name": "thesis", "sentences": [{"text": "OpenAI's exposure turns on promotion.", "ids": ["C1"]}]},
                                 {"name": "mechanism", "sentences": [{"text": "It marketed agentic browsing.", "ids": ["F1"]},
                                                                     {"text": "California counts 80 incidents.", "ids": ["F2"]}]},
                                 {"name": "rival", "sentences": [{"text": "The rival view is a disclosure deal.", "ids": ["C2"]}]}]}
        return {"insight": missing["insight"], "variant_perception": fixed_vp,
                "forecast_contract": {"question": "Will the court let the nuisance count proceed?", "deadline": near[:10],
                                      "resolution_criteria": "docket"}}
    service = S.__new__(S)
    service._ask_briefing_model = brief
    entry = {}
    kept = service._variant_select([missing], dict(V29, labels=["California sues OpenAI"]), entry, R29)
    assert len(kept) == 1
    assert kept[0]["variant_perception"]["legal_chain"]["contested_step"]
    assert kept[0]["metadata"]["variant_structure"] == ["ok"]
    assert "80 incidents" in kept[0]["analysis"] and entry["expanded"] == 1


def test_style_normaliser_is_used_only_when_facts_survive():
    from tools import blind_pairs as bp
    text = "OpenAI faces 80 incidents in California, says Bonta, and a $10,000 fine per violation looms large."
    words = len(text.split())
    keep = lambda p: json.dumps({"text": "California counts 80 incidents against OpenAI, Bonta says, with a $10,000 "
                                         "fine for each violation now likely."})
    lose = lambda p: json.dumps({"text": "California counts many incidents against OpenAI, Bonta says, with a large "
                                         "fine for each violation now likely."})
    assert bp.normalise(text, words, keep)[1] is True
    assert bp.normalise(text, words, lose) == (text, False)


def test_contrarian_variant_per_move(monkeypatch):
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    monkeypatch.setenv("EVENT_INTELLIGENCE_VARIANT_VIEW", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_ANALYTIC_MOVES", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_CONTRARIAN", "1")
    service = S.__new__(S)
    lenses = service._generation_lenses(dict(VIEW, _records=RECORDS))
    names = [l["name"] for l in lenses]
    assert any(n.endswith("_contrarian") for n in names)
    assert len([n for n in names if n.endswith("_contrarian")]) == len([n for n in names if not n.endswith("_contrarian")])
    assert "CONTRARIAN VARIANT" in [l for l in lenses if l["name"].endswith("_contrarian")][0]["instruction"]


def test_shared_prompt_parts_come_first_for_prefix_caching():
    pre = variant_view.premortem_prompt({"insight": "i", "forecast_contract": {"question": "Q?", "deadline": "2027-01-01"}},
                                        ["[E1] r"])
    assert pre.index("[E1] r") < pre.index("CALL: Q?")
    con = variant_view.contradiction_prompt({"insight": "the insight"}, ["[E1] r"])
    assert con.index("[E1] r") < con.index("INSIGHT: the insight")
    import inspect
    from agents.strategic_inference_agent import StrategicInferenceAgent
    src = inspect.getsource(StrategicInferenceAgent)
    assert src.index('"Story instruction (NOT evidence):') < src.index('TASK: ONE candidate insight through the')


def test_groq_cached_tokens_are_not_paced(monkeypatch):
    from services import outside_judge
    monkeypatch.setenv("GROQ_API_KEY", "x")

    class R:
        status_code = 200
        headers = {}

        def json(self):
            return {"choices": [{"message": {"content": '{"ok": true}'}}],
                    "usage": {"total_tokens": 5000, "prompt_tokens_details": {"cached_tokens": 4000}}}
    outside_judge._RECENT_TOKENS.clear()
    out = outside_judge._groq_ask("p", post=lambda *a, **k: R(), sleep=lambda s: None, now=lambda: 0.0, name="m")
    assert out == '{"ok": true}'
    assert outside_judge._RECENT_TOKENS["m"][-1][1] == 1000
    assert outside_judge.stats()["cached_tokens:groq:m"] >= 4000
