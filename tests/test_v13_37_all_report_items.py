"""v13.37: the remaining items of the research report of 6 Dec - source tiers, number provenance, status-quo line,
contracts and degraded stories, statute version, page judge, Kalshi, replay cache, schemas, two-step flag, receipts,
north star, golden sets, Metaculus bot, story_inputs extraction."""
import csv
import json

from services import (expansion, forecast_card, legal_context, market_prior, receipts, replay_cache, source_tiers,
                      source_verify, stage_contracts, story_inputs, variant_view)


# ---------------------------------------------------------------- source tiers
def _cand(ids):
    return {"variant_perception": {"mechanism_chain": [{"step": "s", "evidence_ids": ids}]}}


def test_legal_insight_needs_a_primary_authority_and_no_analysis_as_fact(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_SOURCE_TIERS", "1")
    records = [{"evidence_id": "EVID-FILING-A", "text": "x"},
               {"evidence_id": "N1", "text": "news", "source_url": "https://reuters.com/a"},
               {"evidence_id": "L1", "text": "alert", "source_url": "https://www.omm.com/insights/x"},
               {"evidence_id": "EVID-STATUTE-1", "text": "s", "source_url": "https://www.flsenate.gov/Laws/Statutes/501.207"},
               {"evidence_id": "EVID-STATUTE-2", "text": "s", "source_url": "https://some-blog.com/statute"}]
    assert source_tiers.problems(_cand(["EVID-FILING-A", "N1"]), records, legal=True) == []
    assert source_tiers.problems(_cand(["N1"]), records, legal=True) == ["no_primary_authority"]
    assert source_tiers.problems(_cand(["N1"]), records, legal=False) == []
    assert "analysis_as_fact" in source_tiers.problems(_cand(["EVID-FILING-A", "L1"]), records, legal=True)
    assert source_tiers.tier(records[3]) == 1 and source_tiers.tier(records[4]) == 2


# ---------------------------------------------------------------- number provenance in the write-up
def test_write_up_sentences_with_numbers_not_in_their_cited_items_are_dropped():
    cited = [{"id": "F1", "text": "Iowa seeks up to $40,000 per violation; filed 2026-10-14"}]
    assert expansion.numbers_not_in("Iowa seeks $40,000 a violation.", cited) == []
    assert expansion.numbers_not_in("Iowa seeks $50,000 a violation.", cited) == ["50000"]


def test_status_quo_line_is_in_every_forecast_prompt():
    assert forecast_card.STATUS_QUO_LINE in forecast_card.forecast_prompt("Will X?", "2027-01-01", "court", [])
    assert "if nobody acts" in variant_view.diagnosticity_prompt({"insight": "t"})


# ---------------------------------------------------------------- contracts and degraded stories
def test_card_and_candidate_contracts(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_CONTRACTS", "1")
    ok = {"question": "Will a court rule?", "deadline": "2027-03-01", "resolves_by": "docket", "probability": 0.4}
    assert stage_contracts.card_problems(ok) == []
    bad = stage_contracts.card_problems({"question": "", "deadline": "soon", "resolves_by": "x", "probability": 0.99})
    assert {"card_question", "card_deadline", "card_probability"} <= set(bad)
    from datetime import date
    cand = {"supporting_evidence_ids": ["EVID-X"], "forecast_contract": {"deadline": "2028-01-01"},
            "variant_perception": {"forecast_probability": 1.4, "mechanism_chain": []}}
    probs = stage_contracts.candidate_problems(cand, [{"evidence_id": "EVID-Y"}], today=date(2026, 12, 6))
    assert probs == ["cites_unknown_record", "deadline_beyond_horizon", "probability_out_of_range"]


def test_degraded_story_and_run(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_CONTRACTS", "1")
    view = {"claims": [], "filings_receipt": {"candidates": 2}, "filings": []}
    assert stage_contracts.story_problems(view, legal=True) == ["filings found but none read", "no consensus claims"]
    assert stage_contracts.story_problems({"claims": [{"claim": "a"}]}, legal=True) == []
    assert stage_contracts.run_degraded([["x"], [], [], []]) is True     # 25% > 20%
    assert stage_contracts.run_degraded([["x"], [], [], [], []]) is False  # 20%


# ---------------------------------------------------------------- statute version, page judge, Kalshi
def test_statute_wording_newer_than_the_story_is_dropped():
    answer = {"text": "RULE | Fla. Stat. 501.207 | (3) | the court may order restrictions | 2025-07-01\n"
                      "RULE | Fla. Stat. 501.207 | (1) | the department may bring an action | 2027-01-01",
              "supported": [{"text": "the court may order restrictions", "sources": [{"url": "https://flsenate.gov/a"}]},
                            {"text": "the department may bring an action", "sources": [{"url": "https://flsenate.gov/a"}]}]}
    recs = legal_context.statute_records("Fla. Stat. 501.207", answer, as_of="2026-11-17")
    assert len(recs) == 1 and "in force since 2025-07-01" in recs[0]["text"]
    assert "as in force on 2026-11-17" in legal_context.statute_prompt("Fla. Stat. 501.207", "2026-11-17")


def test_page_judge_can_overrule_the_code_check(monkeypatch, tmp_path):
    monkeypatch.setenv("EVENT_INTELLIGENCE_SNAPSHOT_DIR", str(tmp_path))
    page = "The Iowa Attorney General sued in Polk County under the Iowa Consumer Fraud Act seeking $40,000."
    rec = {"evidence_id": "EVID-ACTOR-1", "text": "Actor context (found by web search): Iowa Attorney General Polk County "
           "Consumer Fraud Act $40,000", "source_url": "https://g/1"}
    kept, _ = source_verify.verify_records([rec], lambda u: (page, u), judge=lambda p: '{"supported": false}')
    assert kept == []
    kept, _ = source_verify.verify_records([rec], lambda u: (page, u), judge=lambda p: '{"supported": true}')
    assert kept and kept[0]["verification"]["judge"] is True
    assert "Iowa" in source_verify.window("Iowa Consumer Fraud", "x" * 5000 + page + "y" * 5000)


def test_kalshi_markets_are_listed_and_matched(monkeypatch):
    market_prior._KALSHI.clear()
    monkeypatch.setenv("EVENT_INTELLIGENCE_KALSHI", "1")
    events = {"events": [{"title": "Texas v OpenAI", "series_ticker": "KXTXAI", "markets": [
        {"title": "Will a Texas court order OpenAI to stop releasing new models before July 2027?",
         "last_price": 12, "close_time": "2027-07-01T00:00:00Z"}]}], "cursor": ""}
    found = market_prior.lookup("Will a Texas court order OpenAI to stop releasing new ChatGPT models by 2027-06-30?",
                                "2027-06-30", lambda p: '{"same": true}', search=lambda q: {"events": []},
                                kalshi_get=lambda url, params: events)
    assert found["matched"] and found["venue"] == "Kalshi" and found["market_probability"] == 0.12
    market_prior._KALSHI.clear()


# ---------------------------------------------------------------- replay cache and schemas
def test_record_then_replay(monkeypatch, tmp_path):
    monkeypatch.setenv("EVENT_INTELLIGENCE_REPLAY_DIR", str(tmp_path))
    monkeypatch.setenv("EVENT_INTELLIGENCE_RECORD", "1")
    k = replay_cache.key("gemini", "m", "prompt")
    assert replay_cache.wrap("gemini", k, lambda: "answer", "prompt") == "answer"
    monkeypatch.setenv("EVENT_INTELLIGENCE_RECORD", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_REPLAY", "1")
    assert replay_cache.wrap("gemini", k, lambda: 1 / 0) == "answer"
    import pytest
    with pytest.raises(replay_cache.ReplayMiss):
        replay_cache.wrap("gemini", replay_cache.key("other"), lambda: "x")


def test_outside_judge_and_grounded_search_replay(monkeypatch, tmp_path):
    from services import outside_judge
    from services.grounded_search import GeminiGroundedSearch
    monkeypatch.setenv("EVENT_INTELLIGENCE_REPLAY_DIR", str(tmp_path))
    monkeypatch.setenv("EVENT_INTELLIGENCE_REPLAY", "1")
    replay_cache.put("judge", replay_cache.key("judge", "hard", outside_judge.model(kind="hard"), "q?"), '{"ok": true}')
    assert outside_judge.ask("q?") == '{"ok": true}'
    search = GeminiGroundedSearch.__new__(GeminiGroundedSearch)
    search.model_name = "m"
    replay_cache.put("grounded", replay_cache.key("grounded-answer", "m", "p", ""), {"text": "t", "supported": []})
    assert search.answer("p")["text"] == "t"


def test_schemas_are_valid_json_schema_shapes():
    from services import clause_findings, filings
    assert clause_findings.SCHEMA["required"] and "obvious" in clause_findings.SCHEMA["properties"]
    assert "ruling" in filings.SCHEMA["properties"]["items"]["items"]["properties"]["kind"]["enum"]
    json.dumps(clause_findings.SCHEMA), json.dumps(filings.SCHEMA)


# ---------------------------------------------------------------- receipts, owner label, north star
def test_receipts_follow_up_and_owner_label(tmp_path):
    item = {"text": "Texas wants an evaluator. More.", "variant_perception": {"mechanism_chain": [
        {"step": "The petition asks for an evaluator", "evidence_ids": ["EVID-FILING-1"], "quote": "an independent evaluator"}]}}
    evidence = [{"evidence_id": "EVID-FILING-1", "source_url": "https://texasattorneygeneral.gov/p.pdf",
                 "source_title": "Petition", "verification": {"fetched_at": "2026-12-06T10:00:00"}}]
    found = receipts.rows(item, evidence)
    assert found[0]["sources"][0]["tier"] == 1 and found[0]["sources"][0]["fetched_at"] == "2026-12-06"
    assert "primary document" in receipts.markdown(found) and "an independent evaluator" in receipts.markdown(found)
    prompts = []
    receipts.follow_up(item, found, "Who decides?", lambda p: prompts.append(p) or "Answer [R1]")
    assert "ONLY the insight and its receipts" in prompts[0] and "[R1]" in prompts[0]
    path = tmp_path / "scores.csv"
    assert receipts.review_label(item["text"], path).startswith("AI analysis")
    with path.open("w", newline="") as h:
        w = csv.DictWriter(h, fieldnames=["thesis", "score"])
        w.writeheader()
        w.writerow({"thesis": "Texas wants an evaluator", "score": "8"})
    assert receipts.review_label(item["text"], path) == "Reviewed by the owner (score 8/10)"


def test_north_star_counts_8_plus_not_published_within_14_days():
    import tools.north_star as ns
    scores = [{"thesis": "A", "score": "9"}, {"thesis": "B", "score": "8"}, {"thesis": "C", "score": "5"},
              {"thesis": "D", "score": "8"}]
    pre = [{"thesis": "A", "days": "14", "published": "0"}, {"thesis": "B", "days": "14", "published": "1"}]
    r = ns.report(scores, pre)
    assert r["rated_8_plus"] == 3 and r["north_star"] == 1 and r["awaiting_14_day_check"] == 1 and r["north_star_share"] == 0.25


# ---------------------------------------------------------------- Metaculus, story inputs
def test_metaculus_questions_and_records():
    import tools.metaculus_bot as mb
    payload = {"results": [{"id": 1, "question": {"id": 11, "type": "binary", "title": "Will X?",
                                                  "scheduled_resolve_time": "2027-01-01T00:00:00Z",
                                                  "resolution_criteria": "c", "description": "d"}},
                           {"id": 2, "question": {"id": 12, "type": "numeric", "title": "How many?"}}]}
    qs = mb.open_binary_questions(payload)
    assert [q["question_id"] for q in qs] == [11] and qs[0]["deadline"] == "2027-01-01"
    recs = mb.records_from_answer({"supported": [{"text": "fact", "sources": [{"url": "u", "title": "t"}]}]})
    assert recs[0]["evidence_id"] == "WEB-1"
    result = mb.forecast(qs[0], None, [("fake", lambda p: '{"probability": 0.3, "reason": "r"}')])
    assert result["probability"] == 0.3


def test_story_inputs_runs_with_everything_switched_off(monkeypatch):
    for name in ("FILINGS", "LEGAL_CONTEXT", "CLAUSE_FINDINGS"):
        monkeypatch.setenv(f"EVENT_INTELLIGENCE_{name}", "0")

    class Orch:
        FILING_RECORDS_MAX = 10

        def _grounded_helper(self):
            return False
    view = {"labels": ["x"]}
    extra = story_inputs.build(Orch(), ["Texas sues OpenAI over deceptive safety claims"], [], [], view)
    assert isinstance(extra, list) and "procedure_block" in view


def test_canary_flags_a_drop_beyond_the_noise_band():
    import tools.canary as c
    rows = [{"mean_rubric": "0.70", "every_item": "0.10", "candidates": "8"}, {"mean_rubric": "0.72", "every_item": "0.12", "candidates": "8"},
            {"mean_rubric": "0.71", "every_item": "0.11", "candidates": "7"}, {"mean_rubric": "0.50", "every_item": "0.11", "candidates": "8"}]
    fails = c.compare(rows)
    assert len(fails) == 1 and fails[0].startswith("mean_rubric")
    assert c.compare(rows[:3]) == []


# ---------------------------------------------------------------- v13.37.2
def test_fact_rows_carry_as_of():
    from services import fact_table
    rows = fact_table.extract([{"evidence_id": "E1", "text": "The suit seeks $40,000 per violation.",
                                "published_at": "2026-11-17"}])
    assert rows and all(r.get("as_of") == "2026-11-17" for r in rows)


def test_card_must_name_a_public_record(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_CONTRACTS", "1")
    base = {"question": "Will the court rule?", "deadline": "2027-03-01", "probability": 0.4}
    assert stage_contracts.card_problems(dict(base, resolves_by="Collin County court docket")) == []
    assert stage_contracts.card_problems(dict(base, resolves_by="we will see")) == ["card_resolves_by"]


def test_analysis_cannot_support_a_premise_either(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_SOURCE_TIERS", "1")
    records = [{"evidence_id": "EVID-FILING-A", "text": "x"},
               {"evidence_id": "L1", "text": "alert", "source_url": "https://www.omm.com/x"}]
    cand = dict(_cand(["EVID-FILING-A"]), supporting_evidence_ids=["L1"])
    assert source_tiers.problems(cand, records, legal=True) == ["analysis_as_fact"]


def test_quoted_statute_words_must_fuzzy_match_the_page():
    page = "(3) The court may make such orders as are reasonable, including restrictions upon the future activities of any defendant."
    ok = source_verify.supported('Fla. Stat. 501.207 court orders: "reasonable restrictions upon the future activities of any defendant"', page)
    assert ok["quote_ratio"] >= 0.9 and ok["supported"]
    bad = source_verify.supported('Fla. Stat. 501.207 court orders: "the court shall dissolve the enterprise entirely and at once"', page)
    assert not bad["supported"] and bad["quote_ratio"] < 0.9


def test_default_reader_is_the_reports_icp(monkeypatch):
    monkeypatch.delenv("EVENT_INTELLIGENCE_READER", raising=False)
    assert "in-house counsel" in variant_view.reader() and "design-defect" in variant_view.reader()


def _degraded_report(block: str):
    from services.research_orchestrator_service import ResearchOrchestratorService
    orch = ResearchOrchestratorService.__new__(ResearchOrchestratorService)
    orch.__dict__.update({"_explored_stories": 4, "_degraded_stories": [["no consensus claims"]], "report_service": None})
    report = {"hidden_insights": [{"text": "x"}]}
    import os
    os.environ["EVENT_INTELLIGENCE_CONTRACTS"] = "1"
    os.environ["EVENT_INTELLIGENCE_DEGRADED_BLOCKS"] = block
    try:
        orch._persist_report(topic="t", report=report, release_decision={})
    finally:
        os.environ["EVENT_INTELLIGENCE_CONTRACTS"] = "0"
        os.environ.pop("EVENT_INTELLIGENCE_DEGRADED_BLOCKS", None)
    assert "_explored_stories" not in orch.__dict__
    return report


def test_degraded_run_is_flagged_and_withheld_only_when_asked():
    # v13.42.6: flagged, insights kept (each passed every check); EVENT_INTELLIGENCE_DEGRADED_BLOCKS=1 withholds
    kept = _degraded_report("0")
    assert kept["hidden_insights"] == [{"text": "x"}] and "withheld_degraded_run" not in kept
    assert kept["analysis_metadata"]["run_degraded"] == {"explored": 4, "degraded": 1,
                                                         "reasons": [["no consensus claims"]], "withheld": False}
    held = _degraded_report("1")
    assert held["hidden_insights"] == [] and held["withheld_degraded_run"] == [{"text": "x"}]


# ---------------------------------------------------------------- v13.37.3 (review of fff55cb)
def test_predictions_read_the_json_field_use_angles_and_skip_repeats():
    from services import predictability
    prompts = []
    answers = iter(['{"implication": "OpenAI will fight the evaluator demand on free speech grounds in court"}',
                    '{"implication": "OpenAI will fight the evaluator demand on free speech grounds in court"}',
                    '{"implication": "Rival chatbot makers will add age checks before any ruling to avoid suits"}',
                    '{"implication": "The court will be asked to rule on the evaluator demand before trial starts"}'])
    out = predictability.predictions({"labels": ["Texas sues OpenAI"]}, [lambda p: prompts.append(p) or next(answers)], n=3)
    assert len(out) == 3 and not any("{" in o for o in out)
    assert "for the company being acted against" in prompts[0] and "for its competitors" in prompts[1]


def test_unopened_pages_become_unverified_context_not_evidence(monkeypatch, tmp_path):
    monkeypatch.setenv("EVENT_INTELLIGENCE_SNAPSHOT_DIR", str(tmp_path))
    rec = {"evidence_id": "EVID-ACTOR-1", "text": "Actor context (found by web search): Ken Paxton - is running for Senate",
           "source_url": "https://paywalled.example/x"}

    def fetch(url):
        raise OSError("403")
    kept, receipt = source_verify.verify_records([rec], fetch, judge=lambda p: '{"supported": true}')
    assert kept == [] and len(receipt["context_only"]) == 1
    block = source_verify.context_block(receipt["context_only"], "LEGAL CONTEXT NOT CHECKED")
    assert "UNVERIFIED" in block and "do NOT cite" in block and "Paxton" in block
    ctx = {"parallel": [], "statutes": [], "actors": [rec], "receipt": {}}
    out = legal_context.verified(ctx, lambda recs: source_verify.verify_records(recs, fetch, judge=lambda p: "{}"))
    assert out["actors"] == [] and "Paxton" in out["blocks"]["unverified_block"]
    assert "context_only" not in out["receipt"]["verified"]["actors"]
