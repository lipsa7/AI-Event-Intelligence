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
