"""v13.44: same-remedy tracker, authority status, remedy precedents, focus packs with shared cached blocks,
median of model families, load-bearing quotes, resolution source, evolution of the winner."""
import pytest

from services import authority_status, forecast_card, remedy_tracker, variant_view


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    for name in ("REMEDY_TRACKER", "AUTHORITY_STATUS", "EVOLVE", "RESOLUTION_CHECK", "ANALYST_CHECKS"):
        monkeypatch.setenv("EVENT_INTELLIGENCE_" + name, "1")


TEXAS = ("Texas Attorney General sues OpenAI and Sam Altman; the petition asks the court to bar any new model "
         "release unless a court-approved independent third-party evaluator approves its release")


def test_tracker_finds_the_same_remedy_asked_elsewhere():
    rows = remedy_tracker.match(TEXAS)
    same = [r for r in rows if r["same_remedy"]]
    assert {r["filer"] for r in same} >= {"Florida Attorney General", "Texas Attorney General"}
    block = remedy_tracker.block(rows)
    assert block.index("Florida") < block.index("Texas")            # earliest first
    recs = remedy_tracker.records(rows)
    assert all(r["evidence_id"].startswith("EVID-CASES-") and r["source_url"] for r in recs)
    assert remedy_tracker.match("Nvidia earnings beat estimates") == []


def test_status_lookup_keeps_only_source_tied_lines():
    rows = [dict(r, stage_as_of="2026-11-01") for r in remedy_tracker.match(TEXAS) if r["same_remedy"]]

    def answer(prompt):
        return {"text": "STEP | 2026-12-01 | hearing set on the temporary-injunction motion | Highlands County",
                "supported": [{"text": "STEP | 2026-12-01 | hearing set on the temporary-injunction motion",
                               "sources": [{"url": "https://example.org/docket", "title": "docket"}]}]}

    recs, receipt = remedy_tracker.status_lookups(rows, answer, "2026-12-14")
    assert receipt["looked_up"] == remedy_tracker.MAX_STATUS_LOOKUPS and recs
    assert "reported; check the docket" in recs[0]["text"] and recs[0]["source_url"] == "https://example.org/docket"
    recs, receipt = remedy_tracker.status_lookups(rows, lambda p: {"text": "STEP | 2026-12-01 | x | y", "supported": []},
                                                  "2026-12-14")
    assert recs == []                                                 # no source: nothing kept


def test_vacated_ruling_is_flagged_unless_the_idea_says_so():
    auths = authority_status.mentioned("Texas pleads a SCOPE Act count against OpenAI")
    assert auths and auths[0]["unsettled"]
    assert authority_status.seed_records(auths)[0]["source_url"].startswith("https://www.ca5.uscourts.gov")
    bad = "The Fifth Circuit held Section 230 preempts the SCOPE Act, so Texas's count fails."
    good = "The Fifth Circuit's panel ruling on the SCOPE Act was vacated for rehearing en banc, so the count survives for now."
    assert authority_status.problems(bad, auths)[0].startswith("authority_status_not_stated")
    assert authority_status.problems(good, auths) == []
    assert authority_status.problems("Section 230 immunity fits poorly for a chatbot's own output", auths) == []
    assert variant_view.only_mechanical(authority_status.problems(bad, auths))


def test_remedy_precedents_are_found_by_remedy_type():
    from services import case_library
    found = case_library.retrieve("court-approved independent evaluator must approve each new model release",
                                  case_library.load(), k=2)
    assert {c["case_id"] for c in found} == {"CASE-FTC-FB-2020-ASSESSOR", "CASE-FTC-META-2023-PAUSE"}


def test_moves_share_their_evidence_blocks_and_differ_in_focus():
    view = {"labels": ["Texas sues OpenAI"], "claims": [{"claim": "c", "source": "s"}],
            "remedy_rows": [r for r in remedy_tracker.match(TEXAS)],
            "remedy_block": remedy_tracker.block(remedy_tracker.match(TEXAS))}
    a = variant_view.move_instruction(view, "first_ruling")
    b = variant_view.move_instruction(view, "constraints")
    head_a, tail_a = a.split(variant_view.SHARED_BLOCKS_MARK)
    head_b, tail_b = b.split(variant_view.SHARED_BLOCKS_MARK)
    assert tail_a == tail_b and "SAME REMEDY ASKED ELSEWHERE" in tail_a       # cached once per story
    assert "FOCUS" in head_a and head_a != head_b
    from services import analytic_moves
    assert analytic_moves.signals(view, [])["first_ruling"] > 4


def test_lens_prompt_puts_shared_blocks_before_task():
    from agents.strategic_inference_agent import _lens_own_part
    mark = variant_view.SHARED_BLOCKS_MARK
    assert _lens_own_part("HEAD\n" + mark + "\nBLOCKS\nEXTRA", mark, "\nBLOCKS") == "HEAD\n\nEXTRA"
    assert _lens_own_part("no mark", mark, "\nBLOCKS") == "no mark"


def test_forecast_takes_the_median_of_model_families():
    answers = [{"model": "gemini", "probability": 0.9}, {"model": "gemini", "probability": 0.9},
               {"model": "gemini", "probability": 0.9}, {"model": "openai/gpt-oss-120b", "probability": 0.3},
               {"model": "openai/gpt-oss-20b", "probability": 0.3}, {"model": "other-developer", "probability": 0.4}]
    fams = forecast_card.family_values(answers)
    assert set(fams) == {"google", "openai", "alibaba"}
    asks = [(a["model"], (lambda p, v=a["probability"]: '{"probability": %s, "reason": "r"}' % v)) for a in answers]
    card = forecast_card.ensemble("Will X happen?", "2027-03-01", "docket", [{"evidence_id": "E1", "text": "t"}],
                                  asks, n=6)
    assert card["method"] == "median_of_families"
    assert card["probability"] < 0.6          # three Gemini samples no longer outvote two other families


def test_forecast_needs_a_resolution_source_and_quotes_must_carry_a_step():
    cand = {"insight": "x", "forecast_contract": {"question": "Will the court rule on the motion by 2027-03-01?",
                                                  "deadline": "2027-03-01", "resolution_criteria": ""}}
    assert variant_view.resolution_problems(cand) == ["no_resolution_source"]
    assert variant_view.call_problems(cand) == []
    assert variant_view.only_mechanical(["no_resolution_source", "quote_not_load_bearing"])
    assert "evolve" in variant_view.NEEDS_TEXT


def test_quote_from_a_record_the_chain_does_not_cite_is_flagged():
    records = [{"evidence_id": "E1", "text": "the state may seek an injunction under section 17.47 of the code"},
               {"evidence_id": "E2", "text": "the petition asks the court to bar release of any new model"}]
    view = {"labels": ["Texas sues OpenAI in court"], "claims": [], "story_type": "lawsuit",
            "filings": [{"text": "petition"}]}
    vp = {"legal_chain": {"hook": "DTPA", "hook_quote": "may seek an injunction under section 17.47",
                          "remedy": "bar", "remedy_quote": "bar release of any new model", "contested_step": "x"},
          "mechanism_chain": [{"step": "a", "evidence_ids": ["E2"]}], "forecast_probability": 0.4}
    cand = {"insight": "Texas sues OpenAI in court", "variant_perception": vp}
    if not variant_view.is_legal_story(view) or not variant_view.analyst_checks_on():
        return
    assert "quote_not_load_bearing" in variant_view.analyst_problems(cand, view, records)
    vp["mechanism_chain"].append({"step": "b", "evidence_ids": ["E1"]})
    assert "quote_not_load_bearing" not in variant_view.analyst_problems(cand, view, records)


def test_writer_sees_a_rejected_example_and_expert_insights(tmp_path, monkeypatch):
    path = tmp_path / "labels.csv"
    path.write_text("no,date,my_rating,your_rating,v7_outcome,insight\n"
                    "1,2026-12-14,good,,,Texas evaluator demand copies Florida's pending motion\n"
                    "2,2026-12-14,,generic restatement,review: 2/10 restates the complaint,Texas sued OpenAI over safety\n",
                    encoding="utf-8")
    monkeypatch.setenv("EVENT_INTELLIGENCE_PAR_LABELS", str(path))
    text = variant_view.move_instruction({"labels": ["Texas sues OpenAI"], "claims": [{"claim": "c", "source": "s"}]},
                                         "constraints")
    assert "INSIGHTS THE OWNER APPROVED" in text and "REJECTED: generic restatement" in text
    assert "restates the complaint" in text
    assert "PUBLISHED EXPERT INSIGHTS RATED 8 OR MORE" in text


def test_best_earlier_draft_on_the_story_is_shown_to_beat():
    rows = [{"insight": "Texas's pre-release evaluator demand is a release-schedule bottleneck for OpenAI",
             "my_rating": "draft", "v7_outcome": "review: 6/10 (Claude) - best of 23 Nov"},
            {"insight": "Texas sues OpenAI, prior restraint", "my_rating": "explanatory/speculative",
             "v7_outcome": "review: 4/10 (Claude) - standard objection"},
            {"insight": "Nvidia margins", "my_rating": "good", "v7_outcome": "review: 8/10"}]
    best = variant_view.best_earlier_draft("Texas attorney general OpenAI pre-release evaluator lawsuit", rows)
    assert best and best["score"] == "6"
    assert variant_view.best_earlier_draft("EU chip export rules", rows) is None


def test_median_card_confidence_and_narrow_authority_problem():
    answers = [{"model": "gemini", "probability": 0.40}, {"model": "openai/gpt-oss-120b", "probability": 0.45},
               {"model": "other-developer", "probability": 0.42}]
    asks = [(a["model"], (lambda p, v=a["probability"]: '{"probability": %s, "reason": "r"}' % v)) for a in answers]
    card = forecast_card.ensemble("Will X?", "2027-03-01", "docket", [{"evidence_id": "E1", "text": "t"}], asks, n=3)
    assert card["confidence"] == "high"                  # three families agree; was always "low"
    auths = authority_status.mentioned("SCOPE Act count")
    assert authority_status.problems("Texas also pleads a SCOPE Act count on parental tools.", auths) == []
