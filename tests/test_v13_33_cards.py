"""v13.33: filings read clause by clause, procedure sheet, forecast cards averaged over several models,
the card track record, the error-analysis tool, contrarian variants and novelty revisions off by default."""
import json

import pytest

from services import filings, forecast_card, procedure_sheet, variant_view
from services.forecast_store import ForecastStore

PETITION = ("THE STATE OF TEXAS v. OPENAI. 208. The State asks the Court to enjoin Defendants from: "
            "j. Releasing any new artificial intelligence model to Texas users unless an independent third-party "
            "evaluator, approved by the Court, has reviewed its safety guardrails and approved its release. " * 30)


def _fake_fetch(pages):
    def fetch(url):
        body, kind = pages[url]
        return body, kind, url
    return fetch


def test_filing_links_and_pdf_links_are_recognised():
    assert filings.looks_like_filing("https://www.texasattorneygeneral.gov/sites/default/files/images/press/OpenAI%20Final.pdf")
    assert filings.looks_like_filing("https://ag.example.gov/news/petition-openai", "Texas petition")
    assert not filings.looks_like_filing("https://www.axios.com/2026/09/28/chatgpt-openai-florida-ban")
    html = '<p>Read the <a href="/files/OpenAI-petition.pdf">petition</a> and <a href="/logo.pdf">logo</a></p>'
    assert [d["url"] for d in filings.pdf_links(html, "https://ag.example.gov/news/x")] == \
        ["https://ag.example.gov/files/OpenAI-petition.pdf"]


def test_only_items_whose_quote_is_in_the_document_are_kept():
    answer = {"items": [
        {"kind": "order_requested", "paragraph": "208 j", "text": "No new model for Texas users without evaluator approval.",
         "quote": "unless an independent third-party evaluator, approved by the Court, has reviewed its safety guardrails",
         "covers": "OpenAI's new models for Texas users", "exceptions": "", "not_covered": "other chatbot makers"},
        {"kind": "argument", "paragraph": "12", "text": "Invented.", "quote": "OpenAI admitted it cannot control its models at all"}]}
    items, dropped = filings.verified_items(answer, PETITION.replace("evaluator,", "evaluator,\n"))
    assert len(items) == 1 and dropped == 1 and items[0]["paragraph"] == "208 j"
    rec = filings.records(items, {"url": "https://ag.example.gov/p.pdf", "title": "Texas petition"})[0]
    assert rec["evidence_id"].startswith("EVID-FILING-") and "not a court finding" in rec["text"]
    assert "Exceptions stated: none stated" in rec["text"] and "reading of the document" in rec["text"]


def test_build_reaches_the_pdf_through_the_press_page_and_reports_what_it_read(monkeypatch):
    press = "https://ag.example.gov/news/paxton-sues-openai-petition"
    pdf = "https://ag.example.gov/files/OpenAI-petition.pdf"
    page = f'<html><body><a href="{pdf}">Read the petition</a></body></html>'.encode()
    monkeypatch.setattr(filings, "pdf_text", lambda body: PETITION)
    fetch = _fake_fetch({press: (page, "text/html"), pdf: (b"%PDF-1.7 ...", "application/pdf")})
    asked = []

    def ask(prompt):
        asked.append(prompt)
        return {"items": [{"kind": "order_requested", "paragraph": "208 j", "text": "Evaluator gate for new models.",
                           "quote": "Releasing any new artificial intelligence model to Texas users unless"}]}
    got = filings.build(["Texas sues OpenAI"], [{"url": press, "title": "Paxton sues OpenAI"}], [], ask=ask, fetch=fetch)
    assert got["receipt"]["read"][0]["url"] == pdf and got["receipt"]["items_kept"] == 1
    assert "FROM THE FILINGS" in got["block"] and "208 j" in got["block"]
    assert "DOCUMENT:" in asked[0]


def test_missing_pypdf_is_reported_not_raised(monkeypatch):
    pdf = "https://ag.example.gov/files/OpenAI-petition.pdf"

    def no_pypdf(body):
        raise ImportError("pypdf")
    monkeypatch.setattr(filings, "pdf_text", no_pypdf)
    got = filings.build(["x"], [{"url": pdf}], [], ask=lambda p: {}, fetch=_fake_fetch({pdf: (b"%PDF-", "application/pdf")}))
    assert got["records"] == [] and "pip install pypdf" in got["receipt"]["failed"][0]["reason"]


def test_procedure_sheet_attaches_only_matching_rules_and_says_it_is_unchecked():
    sheet = procedure_sheet.build("Florida asks a Highlands County court for a temporary injunction against OpenAI")
    ids = sheet["receipt"]["entries"]
    assert any("FL-TEMP-INJUNCTION" in i for i in ids) and not any("TX-TEMP" in i for i in ids)
    assert "rules checked 7 Dec 2026" in sheet["records"][0]["text"] and "irreparable harm, lack of an adequate legal remedy" in sheet["records"][0]["text"] and "1.610" in sheet["records"][0]["text"]
    # v13.39: an earnings story now gets the company-reporting entry, and nothing from the lawsuit sheet
    ids = procedure_sheet.build("Nvidia reports quarterly earnings")["receipt"]["entries"]
    assert len(ids) == 1 and "US-SEC-REPORTING" in ids[0]


def test_aggregate_averages_log_odds_and_pushes_away_from_half():
    agg = forecast_card.aggregate([0.6, 0.6, 0.6, 0.6])   # v13.33.1: not extremized by default
    assert agg["probability"] == 0.6 and agg["extremize"] == 1.0 and agg["confidence"] == "high"
    assert 0.6 < forecast_card.aggregate([0.6, 0.6], extremize=1.3)["probability"] < 0.67
    assert forecast_card.aggregate([0.001, 0.002])["probability"] == forecast_card.FLOOR
    assert forecast_card.aggregate([0.2, 0.8, 0.5])["confidence"] == "low"


def test_ensemble_rotates_models_skips_failures_and_never_shows_the_thesis():
    prompts = []

    def good(p):
        prompts.append(p)
        return json.dumps({"probability": 0.3, "reason": "procedure favours the state",
                           "signposts": [{"event": "hearing set", "moves": "up", "why": "x"},
                                         {"event": "appeal filed", "moves": "down", "why": "y"}],
                           "would_prove_wrong": "a denial before March"})

    def broken(p):
        raise RuntimeError("rate limited")
    records = [{"evidence_id": "EVID-FILING-1", "text": "Requested order ...", "gap_type": "primary_document"},
               {"evidence_id": "EVID-NEWS-1", "text": "News", "gap_type": ""}]
    out = forecast_card.ensemble("Will the court rule by 2027-03-01?", "2027-03-01", "docket", records,
                                 [("gemini", good), ("groq", broken)], n=3)
    assert out["checked"] and out["n"] == 3 and out["failed"] == 2 and out["models"] == ["gemini"]
    assert len(out["signposts"]) == 2 and out["would_prove_wrong"] == "a denial before March"
    assert prompts[0].index("EVID-FILING-1") < prompts[0].index("EVID-NEWS-1")
    assert "signposts" in prompts[0] and "signposts" not in prompts[1]


def _candidate():
    return {"insight": "THESIS TEXT the state has the easier test", "supporting_evidence_ids": ["EVID-FILING-1"],
            "forecast_contract": {"question": "Will the court grant any part of Florida's motion by 2027-03-01?",
                                  "deadline": "2099-03-01T00:00:00+00:00", "resolution_criteria": "court docket"},
            "variant_perception": {"consensus_quote": "Coverage expects a long fight", "forecast_probability": 0.4,
                                   "why_consensus_misses_it": "the statute lowers the test"},
            "metadata": {"variant_diagnosticity": {"outside": 0.35}, "variant_structure": ["ok"]}}


def test_card_has_every_part_and_is_logged_and_scored(tmp_path):
    def ask(p):
        assert "THESIS TEXT" not in p
        return {"probability": 0.6, "reason": "r", "signposts": [{"event": "a", "moves": "up", "why": ""},
                                                                {"event": "b", "moves": "down", "why": ""}],
                "would_prove_wrong": "denial"}
    records = [{"evidence_id": "EVID-FILING-1", "text": "Requested order para 4", "gap_type": "primary_document"}]
    view = {"consensus": "c", "analysis": [{"angle": "market", "title": "Polymarket", "snippet": "32% yes", "url": "u"}]}
    card = forecast_card.build(_candidate(), view, records, [("a", ask), ("b", ask)], n=4)
    assert card["complete"] and card["n"] == 4 and card["baseline_probability"] == 0.35
    assert card["information_behind_it"][0]["evidence_id"] == "EVID-FILING-1"
    assert card["market_references"][0]["says"] == "32% yes"
    text = forecast_card.text(card)
    assert "QUESTION:" in text and "WATCH: a" in text and "WRONG IF: denial" in text and "base rate 35%" in text
    db = str(tmp_path / "cards.sqlite3")
    fid = forecast_card.log(card, run_id="RUN-T", released=True, db_path=db)
    store = ForecastStore(db)
    payload = store.list()[0]["payload"]
    assert payload["probability"] == card["probability"] and payload["baseline_probability"] == 0.35
    assert payload["released"] and payload["scorable"]
    store.resolve(fid, outcome=1, evidence_url="https://court.example/order", evidence_note="granted in part")
    score = forecast_card.scorecard(store.list())
    assert score["resolved_with_baseline"] == 1 and score["brier_cards"] < score["brier_base_rate"]


def test_orchestrator_adds_a_card_to_each_kept_candidate(monkeypatch, tmp_path):
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    monkeypatch.chdir(tmp_path)
    service = S.__new__(S)
    service._current_run_id = "RUN-T"
    monkeypatch.setattr(S, "_forecast_asks", lambda self: [("m", lambda p: {"probability": 0.5})])
    items, entry = [_candidate()], {}
    service._forecast_cards(items, {"consensus": "c"}, [], entry)
    assert items[0]["metadata"]["forecast_card"]["n"] == forecast_card.samples()
    assert "QUESTION:" in items[0]["forecast_card_text"] and entry["forecast_cards"][0]["probability"] == 0.5
    assert (tmp_path / "data" / "forecasts" / "cards.sqlite3").exists()


def test_contrarian_is_off_unless_asked(monkeypatch):
    monkeypatch.delenv("EVENT_INTELLIGENCE_CONTRARIAN", raising=False)
    assert not variant_view.contrarian_on()
    monkeypatch.setenv("EVENT_INTELLIGENCE_CONTRARIAN", "1")
    assert variant_view.contrarian_on()


def test_error_analysis_samples_across_the_ranking_and_counts_failure_types():
    from tools import error_analysis as ea
    payload = {"sections": {"hidden_insights": [{"text": "Released insight " * 5}], "analysis_metadata": {
        "claim_support_gate": {"exploration": {"combinations": [{
            "kept": [{"insight": "Kept top insight about the Florida motion " * 2}],
            "variant_dropped": [{"insight": "Held back with a problem about Texas " * 2, "problems": ["no_deadline"]},
                                {"insight": "Ranked below the top two about OpenAI " * 2,
                                 "problems": ["ranked_below_slot_top"]}]}]}}}}}
    items = ea.report_items(payload, "R1")
    assert sorted(i["position"] for i in items) == ["bottom", "middle", "top", "top"]
    picked = ea.stratified(items, 3, set())
    assert {i["position"] for i in picked} == {"top", "middle", "bottom"}
    assert len(ea.pairs_from(items, 5)) == 1
    rows = [{"verdict": "fail", "failure_type": "already said", "first_failure": "law firm said it", "position": "top",
             "cause": ea.CAUSES["1"]}] * 6 \
        + [{"verdict": "fail", "failure_type": "vague", "first_failure": "no date", "position": "bottom"}] * 6 \
        + [{"verdict": "pass", "position": "top"}]
    result = ea.summary(rows)
    assert result["failure_types"][0][1] == 6 and result["saturated"] and result["pass_rate_by_position"]["top"] == "1 of 7"
    assert result["causes"][0] == (ea.CAUSES["1"], 6)
    assert abs(ea.chance_of_at_least(8, 10) - 0.0547) < 0.001


def test_old_label_file_gains_the_cause_column(tmp_path):
    from tools import error_analysis as ea
    path = tmp_path / "labels.csv"
    path.write_text("date,rater,report_id,position,verdict,failure_type,first_failure,insight\n"
                    "2026-12-06,me,R1,top,fail,vague,no date,old idea\n", encoding="utf-8")
    ea._append(path, ea.FIELDS, {"verdict": "pass", "insight": "new idea"})
    rows = ea._read(path)
    assert list(rows[0].keys()) == ea.FIELDS and rows[0]["failure_type"] == "vague" and rows[1]["insight"] == "new idea"
