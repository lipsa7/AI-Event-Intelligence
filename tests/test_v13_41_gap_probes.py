"""v13.41: gap probes - the questions top analysts ask to find the non-obvious, run against the story's records."""
import re

from services import analytic_moves, gap_probes, variant_view

VIEW = {
    "labels": ["Texas sues OpenAI"],
    "claims": [{"claim": "Texas wants a court-appointed evaluator to approve new OpenAI models"},
               {"claim": "The suit is part of a wider state crackdown on AI chatbots"}],
    "filings": [{"evidence_id": "EVID-FILING-A", "text": "Requested order para 208 j: no new model for Texas users "
                 "without an evaluator approved by the court; covers OpenAI only"}],
    "cases": [{"case_id": "social-media-ag-2023", "title": "State suits against Meta", "outcome": "settled with design changes"}],
    "computed_facts": [{"kind": "money_ratio", "text": "penalty sought is 4.0 times the Texas figure",
                        "evidence_ids": ["EVID-PARALLEL-1", "EVID-PARALLEL-2"]}],
}
ROWS = [{"evidence_id": "EVID-NEWS-1", "text": "News report on the suit", "gap_type": ""}]


def test_every_probe_example_is_free_of_names_and_figures():
    for name, probe in gap_probes.PROBES.items():
        assert len(probe["examples"]) == 2 and probe["question"].endswith("?"), name
        for ex in probe["examples"]:
            assert not re.search(r"\d", ex), (name, ex)
            assert not re.search(r"(?<!^)(?<![.] )\b[A-Z][a-z]+", ex), (name, ex)   # no proper names mid-sentence


def test_scope_and_precedent_always_run_and_triggers_pick_the_rest():
    chosen = gap_probes.choose(VIEW, "Texas sues; the court may delay the rule; condition on approval", n=4)
    assert chosen[:2] == ["scope", "precedent"] and "condition" in chosen and len(chosen) == 4
    assert "precedent" not in gap_probes.choose({"labels": ["x"]}, "nothing here")


def test_evidence_puts_documents_precedents_and_facts_first_with_citable_ids():
    ev = gap_probes.evidence(VIEW, ROWS)
    assert [e["id"] for e in ev][:3] == ["EVID-FILING-A", "CASE:social-media-ag-2023", "FACT:1"]
    assert ev[1]["cite"] == [] and ev[2]["cite"] == ["EVID-PARALLEL-1", "EVID-PARALLEL-2"] and not ev[-1]["strong"]


def test_code_keeps_only_grounded_new_gaps_and_ranks_them():
    asked = []

    good = {"consensus": "C1", "record_shows": "The order would cover only OpenAI, leaving rival chatbots free to "
            "ship in Texas", "evidence_ids": ["EVID-FILING-A"], "consequence": "rivals gain share while OpenAI waits",
            "named_party": "Anthropic", "settled_by": "the court's ruling on the temporary injunction"}
    news = {"consensus": "C2", "record_shows": "A news story says it matters a great deal for everyone involved",
            "evidence_ids": ["EVID-NEWS-1"], "consequence": "y", "named_party": "", "settled_by": ""}
    restated = {"consensus": "C1", "record_shows": "Texas wants a court-appointed evaluator to approve new OpenAI models",
                "evidence_ids": ["EVID-FILING-A"], "consequence": "x", "named_party": "", "settled_by": ""}
    precedent = {"consensus": "none said", "record_shows": "Past state suits of this kind ended in design changes, "
                 "not trials", "evidence_ids": ["CASE:social-media-ag-2023"], "consequence": "a settlement is likelier",
                 "named_party": "OpenAI", "settled_by": "a settlement announcement"}

    def ask(prompt):
        asked.append(prompt)
        if "Does the record cover exactly" in prompt:
            return {"gaps": [good, news]}
        if "The last times this same structure" in prompt:
            return {"gaps": [precedent, restated]}
        return {"gaps": []}
    out = gap_probes.run(VIEW, ROWS, ["Texas sues OpenAI"], ask, "Texas sues OpenAI")
    assert "ASK THIS QUESTION" in asked[0] and "WHAT EVERYONE ALREADY SAYS" in asked[0]
    assert "Two examples" in asked[0]
    assert out["receipt"]["dropped"] == {"restates_consensus": 1, "news_only": 1}
    assert [g["probe"] for g in out["gaps"]][:1] == ["scope"] and out["gaps"][0]["cite_ids"] == ["EVID-FILING-A"]
    precedent = [g for g in out["gaps"] if g["cases"]][0]
    assert precedent["cite_ids"] == [] and "past case: social-media-ag-2023" in out["block"]
    assert "GAPS FOUND" in out["block"] and "(for Anthropic)" in out["block"]


def test_failures_and_empty_inputs_never_raise():
    def broken(prompt):
        raise RuntimeError("quota")
    out = gap_probes.run(VIEW, ROWS, ["x"], broken)
    assert out["gaps"] == [] and out["receipt"]["failed"] == len(out["receipt"]["probes"])
    assert gap_probes.run({}, [], ["x"], broken)["receipt"]["skipped"] == "no evidence"


def test_gap_build_is_chosen_first_and_the_block_reaches_both_prompts():
    view = dict(VIEW, gaps=[{"probe": "scope"}], gaps_block="GAPS FOUND - test")
    assert analytic_moves.select(view, ROWS)[0] == "gap_build"
    assert "GAPS FOUND" in variant_view.lens_instruction(view, "constraints")
    assert "GAPS FOUND" in variant_view.move_instruction(view, "gap_build")


def test_the_same_gap_from_several_probes_counts_once():
    gap = {"consensus": "C1", "record_shows": "The order would cover only OpenAI and leave rival chatbots free to ship",
           "evidence_ids": ["EVID-FILING-A"], "consequence": "rivals gain", "named_party": "Anthropic", "settled_by": "ruling"}
    out = gap_probes.run(VIEW, ROWS, ["x"], lambda p: {"gaps": [gap]}, "x")
    assert len(out["gaps"]) == 1 and out["receipt"]["dropped"]["same_as_another_gap"] == len(out["receipt"]["probes"]) - 1


def test_non_object_answer_counts_as_failed_probe():
    from services import gap_probes
    view = {"claims": [{"claim": "x"}], "filings": [{"evidence_id": "EVID-FILING-1", "text": "a filing line here"}]}
    receipt = gap_probes.run(view, [], ["story"], lambda p: ["not", "an", "object"], "story")["receipt"]
    assert receipt["kept"] == 0 and receipt["failed"] == len(receipt["probes"])


def test_fresh_run_estimate_counts_the_probe_calls(monkeypatch):
    import importlib, sys
    sys.path.insert(0, ".")
    fresh = importlib.import_module("tools.fresh_run")
    monkeypatch.setenv("EVENT_INTELLIGENCE_GAP_PROBES", "1")
    with_probes = fresh.per_story_new_calls()["other"]
    monkeypatch.setenv("EVENT_INTELLIGENCE_GAP_PROBES", "0")
    without = fresh.per_story_new_calls()["other"]
    assert with_probes[1] - without[1] == 5 and with_probes[0] > without[0]


# ---------------------------------------------------------------- v13.41.2
def test_story_timeline_alone_does_not_run_the_precedent_probe():
    from services import gap_probes
    assert "precedent" not in gap_probes.choose({"timeline": [{"date": "2026-01-01"}]}, "a story")
    assert "precedent" in gap_probes.choose({"precedents": [{"evidence_id": "EVID-PRECEDENT-1"}]}, "a story")


def test_timeline_records_are_not_strong_evidence():
    from services import gap_probes
    ev = gap_probes.evidence({}, [{"evidence_id": "EVID-TIMELINE-1", "text": "On 1 May the state filed."}])
    assert ev[0]["strong"] is False


def test_gaps_with_a_citable_record_rank_first():
    from services import gap_probes
    ev_ids = {"CASE:C1": {"strong": True}, "EVID-FILING-1": {"strong": True}}
    case_only = {"probe": "precedent", "consensus": "C1", "cases": ["C1"], "evidence_ids": ["CASE:C1"], "cite_ids": [], "named_party": "X", "settled_by": "a ruling",
                 "record_shows": "Earlier cases settled for 5 years", "consequence": "c"}
    filing = {"evidence_ids": ["EVID-FILING-1"], "cite_ids": ["EVID-FILING-1"], "named_party": "", "settled_by": "",
              "record_shows": "The petition asks for an evaluator", "consequence": "c"}
    assert gap_probes.rank_key(filing, ev_ids) > gap_probes.rank_key(case_only, ev_ids)
    assert "no record to cite" in gap_probes.block([case_only])


def test_heldout_topics_the_examples_came_from_score_as_dev():
    from services import nugget_eval
    topics = [{"topic_id": "meta", "split": "heldout", "story": "Meta settles with states over teen safety"},
              {"topic_id": "other", "split": "heldout", "story": "A new rule on drones"}]
    scores = [{"topic_id": t, "version": "v1", "support": "1.0", "vital": "1"} for t in ("meta", "other")]
    out = nugget_eval.report(scores, topics, ["v1"])["versions"]["v1"]
    assert out["heldout"]["topics"] == 1 and out["dev"]["topics"] == 1


def test_consensus_label_becomes_the_claims_own_words():
    from services import gap_probes
    view = {"claims": [{"claim": "The state will win a quick injunction against the company."}],
            "filings": [{"evidence_id": "EVID-FILING-1", "text": "The petition asks only for an evaluator."}]}
    answer = {"gaps": [{"consensus": "C1", "record_shows": "The petition asks only for a court-appointed evaluator, not a ban",
                        "evidence_ids": ["EVID-FILING-1"], "consequence": "Releases continue", "named_party": "the company",
                        "settled_by": "the ruling on the evaluator request"}]}
    got = gap_probes.run(view, [], ["story"], lambda p: answer, "story")
    assert got["gaps"][0]["consensus"].startswith("The state will win")
    assert 'consensus says: "The state will win' in got["block"]


def test_probe_and_move_ask_for_an_outcome_inside_the_forecast_window():
    from services import analytic_moves, gap_probes
    assert "7 to 180 days" in gap_probes.prompt("scope", ["s"], ["c"], [{"id": "E", "text": "t"}])
    text = analytic_moves.MOVES["gap_build"]["instruction"]
    assert "OUTCOME" in text and "7 to 180 days" in text and "consensus_quote" in text


def test_jargon_is_repairable_not_fatal():
    from services import variant_view
    assert variant_view.only_mechanical(["jargon:moat", "thesis_30_words"])


def test_v13_42_3_obvious_gaps_rank_last_and_a_second_candidate_uses_the_next_gap(monkeypatch):
    """A gap fresh models reach from the headline is marked obvious and ranked last; with two non-obvious gaps the
    app builds one candidate on each, so the pairwise ranking - not the writer - picks the stronger finding."""
    from services import predictability
    obvious_text = "rivals gain share while OpenAI waits for the evaluator"

    def fake_check(text, predicted, service=None):
        return {"checked": True, "max": 0.95 if "rivals gain share" in text else 0.3, "predictable": "rivals gain share" in text}
    monkeypatch.setattr(predictability, "check", fake_check)
    gaps = [{"consensus": "C1", "record_shows": "The order covers only OpenAI, leaving rival chatbots free to ship",
             "evidence_ids": ["EVID-FILING-A"], "consequence": obvious_text, "named_party": "Anthropic", "settled_by": "ruling"},
            {"consensus": "C2", "record_shows": "Penalties sought differ fourfold between the parallel state suits filed",
             "evidence_ids": ["FACT:1"], "consequence": "Iowa's case carries the larger exposure", "named_party": "OpenAI",
             "settled_by": "the first penalty ruling"},
            {"consensus": "none said", "record_shows": "The order names an evaluator but sets no criteria for approving models",
             "evidence_ids": ["EVID-FILING-A"], "consequence": "approval timing would be open-ended for releases",
             "named_party": "OpenAI customers", "settled_by": "the court's injunction order text"}]
    calls = iter([{"gaps": gaps[:2]}, {"gaps": gaps[2:]}])
    out = gap_probes.run(VIEW, ROWS, ["Texas sues OpenAI"], lambda p: next(calls, {"gaps": []}), "x",
                         predicted=["Rivals gain share while OpenAI waits"])
    assert out["receipt"]["obvious"] == 1 and out["gaps"][-1]["obvious"] and out["gaps"][-1]["label"] == "G3"
    assert [g["label"] for g in out["gaps"]] == ["G1", "G2", "G3"] and "OBVIOUS" in out["block"]
    view = dict(VIEW, gaps=out["gaps"], gaps_block=out["block"])
    chosen = analytic_moves.select(view, ROWS)
    assert chosen[:2] == ["gap_build", "gap_build_2"]
    all_obvious = dict(VIEW, gaps=[dict(out["gaps"][-1])])
    assert analytic_moves.signals(all_obvious, ROWS)["gap_build"] == 2.0
    assert analytic_moves.signals(all_obvious, ROWS)["gap_build_2"] == 0.0
