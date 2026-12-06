"""v13.36: predictability gate, page check of grounded lines (snapshots), market prior, degraded stories,
move reweighting, pre-emption tracking."""
import json

from services import (analytic_moves, forecast_card, legal_context, market_prior, predictability, quality_scorecard,
                      semantic_novelty, source_verify)


class FakeEmbed:
    """Similarity = share of shared words (enough to test the thresholds)."""
    def similarities(self, text, others):
        a = set(text.lower().split())
        return [len(a & set(o.lower().split())) / max(1, len(a | set(o.lower().split()))) for o in others]


# ---------------------------------------------------------------- predictability gate
def test_predictions_use_only_headlines_and_consensus_and_skip_failures():
    view = {"labels": ["Texas sues OpenAI over minors"], "claims": [{"claim": "Texas wants an evaluator"}],
            "fact_table_block": "SECRET FACT", "filings_block": "SECRET FILING"}
    prompt = predictability.prompt(view)
    assert "Texas sues OpenAI" in prompt and "evaluator" in prompt and "SECRET" not in prompt
    calls = iter([RuntimeError("quota"), "too short", "OpenAI will fight the evaluator demand on free speech grounds",
                  "The case pressures other AI firms to add age checks before rulings arrive"])

    def ask(_):
        value = next(calls)
        if isinstance(value, Exception):
            raise value
        return value
    out = predictability.predictions(view, [ask], n=2)
    assert len(out) == 2 and out[0].startswith("OpenAI will fight")


def test_candidate_close_to_a_prediction_is_model_predictable(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_NOVELTY_REVISE_AT", "0.6")
    preds = ["openai will fight the evaluator demand on free speech grounds"]
    near = predictability.check("openai will fight the evaluator demand on free speech grounds soon", preds, FakeEmbed())
    far = predictability.check("florida's order leaves the api untouched so resellers keep minors", preds, FakeEmbed())
    assert near["predictable"] and not far["predictable"]
    assert predictability.check("x", [], FakeEmbed()) == {"checked": False, "reason": "no_predictions"}
    assert quality_scorecard.item_of("model_predictable") == "not_restated"


# ---------------------------------------------------------------- page check of grounded lines
PAGE = ("The Iowa Attorney General filed suit in Polk County District Court under the Iowa Consumer Fraud Act, "
        "seeking civil penalties of up to $40,000 per violation and an order requiring age verification.")


def _parallel(who, court, law, penalty, url):
    return legal_context.parallel_records([{"who": who, "court": court, "law": law, "penalty": penalty, "jury": "",
                                           "remedies": "", "filed": "", "status": "",
                                           "sources": [{"url": url, "title": "x"}]}], [])[0]


def test_supported_needs_every_amount_and_half_the_distinctive_words():
    assert source_verify.supported("Iowa Attorney General Polk County Iowa Consumer Fraud Act up to $40,000", PAGE)["supported"]
    wrong_amount = source_verify.supported("Iowa Attorney General Polk County Iowa Consumer Fraud Act $50,000", PAGE)
    assert not wrong_amount["supported"] and wrong_amount["amounts_missing"] == ["50000"]
    assert not source_verify.supported("Nebraska Lancaster County Uniform Deceptive Trade Practices", PAGE)["supported"]


def test_grounded_records_are_kept_only_when_the_fetched_page_supports_them_and_pages_are_snapshotted(monkeypatch, tmp_path):
    monkeypatch.setenv("EVENT_INTELLIGENCE_SNAPSHOT_DIR", str(tmp_path))
    fetched = []

    def fetch(url):
        fetched.append(url)
        if "dead" in url:
            raise OSError("404")
        return PAGE, url.replace("redirect", "final")
    good = _parallel("Iowa Attorney General", "Polk County District Court", "Iowa Consumer Fraud Act", "up to $40,000",
                     "https://g/redirect/good")
    bad = _parallel("Nebraska Attorney General", "Lancaster County", "Uniform Deceptive Trade Practices Act", "$2,000",
                    "https://g/redirect/good")
    dead = _parallel("Utah", "Salt Lake", "Utah Act", "$1,000", "https://g/redirect/dead")
    no_url = {"evidence_id": "EVID-X", "text": "computed", "source_url": ""}
    kept, receipt = source_verify.verify_records([good, bad, dead, no_url], fetch)
    assert [r["evidence_id"] for r in kept] == [good["evidence_id"], "EVID-X"]
    assert receipt["supported"] == 1 and receipt["unsupported"] == 1 and receipt["unfetched"] == 1
    assert kept[0]["source_url_final"] == "https://g/final/good"
    assert len(fetched) == 2   # one fetch per URL
    source_verify.verify_records([good], fetch)
    assert len(fetched) == 2   # the snapshot answers the second time: no network


def test_legal_context_is_rebuilt_from_the_verified_rows():
    rows = [{"who": f"State {i}", "court": f"Court {i}", "law": f"Law {i}", "penalty": p, "jury": "", "remedies": "",
             "filed": "", "status": "", "sources": [{"url": f"https://s/{i}"}]} for i, p in enumerate(["$10,000", "$40,000", "$5,000"])]
    ctx = {"parallel": legal_context.parallel_records(rows, legal_context.differences(rows)), "statutes": [], "actors": [],
           "receipt": {}}

    def verify(records):
        kept = [r for r in records if "State 2" not in r["text"]]
        return kept, {"checked": len(records), "supported": len(kept)}
    out = legal_context.verified(ctx, verify)
    assert len(out["parallel_rows"]) == 2
    assert any("$10,000" in d and "$40,000" in d for d in out["receipt"]["differences"])
    assert not any("$5,000" in d for d in out["receipt"]["differences"])
    assert "PARALLEL CASES" in out["blocks"]["parallel_block"]


# ---------------------------------------------------------------- market prior
SEARCH = {"events": [{"slug": "openai-texas", "markets": [
    {"question": "Will a Texas court order OpenAI to stop releasing new models by June 30?", "outcomes": '["Yes", "No"]',
     "outcomePrices": '["0.06", "0.94"]', "endDate": "2027-06-30T00:00:00Z", "closed": False},
    {"question": "Will Bitcoin hit 200k?", "outcomes": '["Yes", "No"]', "outcomePrices": '["0.3", "0.7"]', "closed": False}]}]}


def test_market_match_needs_word_overlap_and_a_yes_from_the_judge_and_longshots_are_shaded(monkeypatch):
    q = "Will a Texas court order OpenAI to stop releasing new ChatGPT models by 2027-06-01?"
    found = market_prior.lookup(q, "2027-06-01", lambda p: '{"same": true}', search=lambda _: SEARCH)
    assert found["matched"] and found["market_probability"] == 0.06 and found["market_shaded"] == 0.024
    assert found["market_url"] == "https://polymarket.com/event/openai-texas"
    assert not market_prior.lookup(q, "2027-06-01", lambda p: '{"same": false}', search=lambda _: SEARCH)["matched"]
    assert not market_prior.lookup("Will Nebraska fine Meta?", "", lambda p: '{"same": true}', search=lambda _: SEARCH)["matched"]
    assert market_prior.shade(0.5) == 0.5 and market_prior.shade(0.95) == 0.98
    monkeypatch.setenv("EVENT_INTELLIGENCE_BLIND", "1")
    assert market_prior.lookup(q, "", lambda p: '{"same": true}', search=lambda _: SEARCH)["reason"] == "blind run"


def test_card_gets_the_blend_and_the_scorecard_compares_card_market_and_blend():
    card = market_prior.apply({"probability": 0.30, "question": "q", "deadline": "2027-01-01"},
                              {"matched": True, "market_probability": 0.2, "market_shaded": 0.2, "market_question": "m",
                               "market_end": "2027-01-01", "market_url": ""})
    assert card["blended_probability"] == 0.25 and "MARKET PRIOR: 20%" in forecast_card.text(dict(card, signposts=[]))
    rows = [{"outcome": 0, "payload": dict(card, baseline_probability=0.5)}]
    score = forecast_card.scorecard(rows)
    assert score["with_market"] == 1 and score["brier_market"] == 0.04 and score["brier_blend"] == 0.062


# ---------------------------------------------------------------- degraded stories, move weights
def test_degraded_story_reasons():
    entry = {"developments": ["Texas sues OpenAI"], "records": 12, "consensus_claims": 0,
             "filings": {"candidates": 2}, "filing_items": [],
             "legal_context": {"verified": {"parallel": {"checked": 5, "supported": 0}}}, "predictions": []}
    reasons = quality_scorecard.degraded(entry)
    assert len(reasons) == 4 and any("filings found but none read" in r for r in reasons)
    card = quality_scorecard.run_scorecard({"exploration": {"combinations": [entry]}})
    assert card["degraded_stories"][0]["story"].startswith("Texas") and "Degraded stories" in "\n".join(
        quality_scorecard.lines(dict(card, candidates=1, mean_rubric_score=0.5, share_meeting_every_item=0.0)))
    assert quality_scorecard.degraded({"records": 3, "consensus_claims": 2}) == []


def test_free_standing_reasoning_is_weighted_below_document_and_number_moves():
    view = {"labels": ["x"], "computed_facts": [{"kind": "money_ratio"}], "cases": [{"outcome": "settled"}]}
    s = analytic_moves.signals(view, [])
    assert s["second_order"] == 0.5 and s["sizing"] >= 1.5 and s["structured_analogy"] == 3.0


def test_preemption_due_and_summary():
    import tools.preemption_check as pc
    from datetime import date
    rows = [{"when": "2026-11-01T10:00:00", "run_id": "R", "candidate": {"insight": "Texas wants an evaluator. More."}},
            {"when": "2026-12-05T10:00:00", "run_id": "R", "candidate": {"insight": "Too new."}}]
    todo = pc.due(rows, 14, set(), date(2026, 12, 6))
    assert [t["thesis"] for t in todo] == ["Texas wants an evaluator"]
    assert pc.due(rows, 14, {("Texas wants an evaluator", 14)}, date(2026, 12, 6)) == []
    lines = pc.summary([{"days": "14", "published": "1"}, {"days": "14", "published": "0"}])
    assert lines == ["Within 14 days: 1 of 2 ideas published elsewhere (50%)."]
