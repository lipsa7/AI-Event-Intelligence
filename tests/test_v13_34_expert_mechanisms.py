"""v13.34: the mechanisms behind the expert insights of 6 Dec - one reasoning step per filing clause, what a ruling
decided and left open, parallel cases side by side, statute text, actor context, doctrine entries, one reader."""
from services import analytic_moves, clause_findings, filings, forecast_card, legal_context, procedure_sheet, variant_view


def _grounded(text, segments):
    return {"text": text, "supported": [{"text": seg, "sources": [{"url": f"https://src/{i}", "title": f"s{i}"}]}
                                        for i, seg in enumerate(segments)], "status": "ok"}


PARALLEL = _grounded(
    "CASE | Iowa Attorney General | Polk County District Court | Iowa Consumer Fraud Act | up to $40,000 | yes | "
    "age verification, penalties | 2026-10-14 | pending\n"
    "CASE | Texas Attorney General | Collin County District Court | Texas DTPA and SCOPE Act | $10,000 | not stated | "
    "evaluator approval of new models | 2026-10-23 | pending\n"
    "CASE | Invented State | Nowhere Court | Some Act | $1 | no | none | 2026-01-01 | pending\n",
    ["Iowa Consumer Fraud Act | up to $40,000", "Collin County District Court | Texas DTPA and SCOPE Act | $10,000"])


def test_parallel_cases_keep_grounded_lines_and_code_computes_the_differences():
    rows = legal_context.parse_parallel(PARALLEL)
    assert [r["who"] for r in rows] == ["Iowa Attorney General", "Texas Attorney General"]
    diffs = legal_context.differences(rows)
    assert any("$10,000 (Texas Attorney General) to $40,000 (Iowa Attorney General), 4.0 times" in d for d in diffs)
    assert any("Jury trial demanded in 1 of 2: Iowa Attorney General" in d for d in diffs)
    recs = legal_context.parallel_records(rows, diffs)
    assert recs[0]["evidence_id"].startswith("EVID-PARALLEL-") and "not a court record" in recs[0]["text"]
    assert "computed by code" in recs[-1]["text"] and "PARALLEL CASES" in legal_context.parallel_block(recs)


def test_statutes_are_found_in_filing_text_and_only_grounded_rule_lines_kept():
    cites = legal_context.statutes_cited(["relies on Fla. Stat. s. 501.207 and Tex. Bus. & Com. Code § 17.47 today"])
    assert len(cites) == 2 and "501.207" in cites[0] and "17.47" in cites[1]
    answer = _grounded("RULE | Fla. Stat. s. 501.207 | (3) | the court may make orders including reasonable restrictions "
                       "upon the future activities of any defendant\nRULE | x | (9) | invented power",
                       ["reasonable restrictions upon the future activities of any defendant"])
    recs = legal_context.statute_records(cites[0], answer)
    assert len(recs) == 1 and "check the official text" in recs[0]["text"] and recs[0]["gap_type"] == "rules"


def test_actor_context_and_build_never_raise():
    answer = _grounded("CONTEXT | Ken Paxton | is the Republican nominee for the US Senate | 2026",
                       ["is the Republican nominee for the US Senate"])
    recs = legal_context.actor_records(answer)
    assert recs and "found by web search" in recs[0]["text"] and "WHO IS ACTING" in legal_context.actor_block(recs)

    def answer_fn(prompt):
        if prompt.startswith("Using web search, list the PARALLEL"):
            return PARALLEL
        raise RuntimeError("quota")
    out = legal_context.build(["Texas sues OpenAI"], ["Paxton"], ["Fla. Stat. s. 501.207"], "", answer_fn)
    assert len(out["parallel_rows"]) == 2 and out["actors"] == [] and "actors" in out["receipt"]
    assert legal_context.build(["x"], [], [], "", None)["receipt"]["skipped"]


def _filing(kind, text="Requested order para 208 j: no new model for Texas users without an evaluator"):
    return {"evidence_id": f"EVID-FILING-{kind.upper()}", "text": text, "filing_item": {"kind": kind}}


def test_one_reasoning_step_per_clause_and_findings_stay_out_of_the_evidence():
    asked = []

    def ask(prompt):
        asked.append(prompt)
        obvious = "ARGUMENT" in prompt
        return {"binds": "OpenAI's new models for Texas users", "does_not_reach": "Anthropic, Google, open-weight models",
                "consequence": "rivals can ship in Texas while OpenAI waits for the evaluator", "named_party": "Anthropic",
                "condition": "the court grants paragraph 208 j", "obvious": obvious}
    records = [_filing("argument"), _filing("fact"), _filing("order_requested"), _filing("legal_basis")]
    out = clause_findings.run(records, ["Texas sues OpenAI"], ask)
    assert len(asked) == 2 and "ONE clause" in asked[0]           # order_requested and fact only, order first
    assert out["findings"][0]["evidence_id"] == "EVID-FILING-ORDER_REQUESTED"
    assert "WORKED FINDINGS" in out["block"] and "not evidence" in out["block"] and "(for Anthropic)" in out["block"]


def test_rulings_record_what_was_decided_and_left_open():
    doc = "The Court is not prepared to hold that the output of the model is speech at this stage of the case. " * 5
    answer = {"items": [{"kind": "ruling", "paragraph": "IV", "text": "Speech defence rejected for now.",
                         "quote": "The Court is not prepared to hold that the output of the model is speech",
                         "decided": "the speech defence does not end the case now", "left_open": "whether output is speech",
                         "stage": "motion to dismiss"}]}
    items, _ = filings.verified_items(answer, doc)
    rec = filings.records(items, {"url": "u", "title": "Order"})[0]
    assert "a court decision" in rec["text"] and "Stage: motion to dismiss" in rec["text"]
    assert "Left open: whether output is speech" in rec["text"]


def test_doctrine_entries_attach_by_topic():
    ids = procedure_sheet.build("The chatbot lawsuit says ChatGPT's design is defective and the company is liable "
                                "under the state's deceptive practices law, the attorney general says")["receipt"]["entries"]
    assert any("SECTION-230" in i for i in ids) and any("DESIGN-DEFECT" in i for i in ids) and any("UDAP" in i for i in ids)
    assert not procedure_sheet.build("The company said it raised prices")["records"]


def test_new_moves_are_chosen_when_their_inputs_exist():
    view = {"findings": [{"consequence": "x"}], "filings": [{}],
            "parallel": [{"parallel_case": {}}, {"parallel_case": {}}], "labels": ["Texas sues OpenAI"]}
    chosen = analytic_moves.select(view, [{"text": "lawsuit court injunction"}])
    assert chosen[:2] == ["clause_consequence", "parallel_divergence"]
    assert analytic_moves.select({"labels": ["x"]}, [])[:1] != ["clause_consequence"]


def test_reader_reaches_the_prompts_and_the_card(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_READER", "a product lead at an edtech company")
    view = {"claims": [{"claim": "c", "source": "E"}], "parallel_block": "PARALLEL CASES - test",
            "findings_block": "WORKED FINDINGS - test", "actor_block": "WHO IS ACTING AND WHY - test",
            "statute_block": "WHAT THE STATUTES SAY - test"}
    text = variant_view.lens_instruction(view, "constraints")
    assert "READER: write for a product lead at an edtech company" in text
    for block in ("PARALLEL CASES", "WORKED FINDINGS", "WHO IS ACTING", "WHAT THE STATUTES SAY"):
        assert block in text

    def ask(prompt):
        if "What ONE concrete thing" in prompt:
            return {"action": "Review vendor contracts for model-version pinning", "by": "2027-01-15"}
        return {"probability": 0.4, "reason": "r", "signposts": [{"event": "a", "moves": "up"}, {"event": "b", "moves": "down"}],
                "would_prove_wrong": "w"}
    card = forecast_card.build({"insight": "t", "forecast_contract": {"question": "Q?", "deadline": "2027-03-01",
                                                                      "resolution_criteria": "docket"}}, {}, [], [("m", ask)], n=2)
    assert card["reader"] == "a product lead at an edtech company" and card["act_by"] == "2027-01-15"
    assert "FOR THE READER" in forecast_card.text(card) and "pinning" in forecast_card.text(card)
