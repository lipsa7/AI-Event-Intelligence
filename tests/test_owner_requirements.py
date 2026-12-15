"""The owner's standing requirements, one test each (v13.45, 14 Dec 2026).

These guard behaviour the owner asked for more than once. A change that breaks one of them fails here, so it
cannot come back quietly. CLAUDE.md says to run this file before handing over any change.
"""
import csv
import inspect
import types

import pytest

from services import idea_list, idea_ranker

FIELDS = ["no", "date", "my_rating", "your_rating", "v7_outcome", "insight"]


def _gate_log():
    return {
        "exploration": {"combinations": [
            {"developments": ["Texas sues OpenAI over model approval"],
             "kept": [{"insight": "Texas idea A: Florida's 28 Sep motion will be ruled on first because it was filed "
                                  "earlier, so Collin County will argue against that ruling.", "forecast": "Will X by 2027-03-31?",
                       "lens": "gap_build", "problems": ["link_quote_not_in_source"]},
                      {"insight": "Texas idea B: the evaluator demand landscape underscores evolving risk.",
                       "lens": "mechanism_explainer", "problems": []}],
             "variant_dropped": [{"insight": "Texas draft C: the remedy may face a prior restraint challenge.",
                                  "problems": ["no_number", "no_named_actor"]}]},
            {"developments": ["California sues OpenAI over agent incidents"],
             "kept": [{"insight": "California idea D: the gap between 80 incidents told to investigators and 27 "
                                  "disclosed publicly is the stronger deception claim under section 17200.",
                       "lens": "clause_consequence", "problems": []}],
             "variant_dropped": []},
        ]},
        "attempts": [
            {"insight": "California idea D: the gap between 80 incidents told to investigators and 27 disclosed "
                        "publicly is the stronger deception claim under section 17200.", "passed": True,
             "released_as": "", "origin": "exploration"},
            {"insight": "Texas idea B: the evaluator demand landscape underscores evolving risk.", "passed": False,
             "reasons": ["claim_unsupported"], "origin": "exploration"},
        ],
    }


def _write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=FIELDS)
        w.writeheader()
        for n, r in enumerate(rows, start=1):
            w.writerow({**{f: "" for f in FIELDS}, "no": str(n), "date": "2026-12-01", **r})


def _ratings(n_good=8, n_bad=8):
    rows = []
    for i in range(n_good):
        rows.append({"my_rating": "good", "insight": f"Because the 28 Sep motion was filed first, the court will rule "
                                                     f"by 2027-0{1 + i % 8}-15 unless the state withdraws it {i}."})
    for i in range(n_bad):
        rows.append({"my_rating": "generic restatement",
                     "insight": f"The landscape underscores evolving strategic risk for the ecosystem {i}."})
    return rows


# requirement 1 - show every idea, never drop one; one list across stories; problems are labels
def test_r1_every_idea_from_every_story_in_one_list_with_labels():
    ideas = idea_list.collect(_gate_log())
    texts = " ".join(i["insight"] for i in ideas)
    for tag in ("idea A", "idea B", "draft C", "idea D"):
        assert tag in texts
    assert len(ideas) == 4
    assert {i["story"][:5] for i in ideas} == {"Texas", "Calif"}
    b = next(i for i in ideas if "idea B" in i["insight"])
    assert b["status"] == "held_back" and "claim_unsupported" in b["labels"]
    c = next(i for i in ideas if "draft C" in i["insight"])
    assert c["status"] == "draft" and "no_number" in c["labels"]
    assert next(i for i in ideas if "idea D" in i["insight"])["status"] == "released"


# requirement 2 - order by quality, not by fewest problems; untraceable quote or number last, labelled, shown
def test_r2_order_by_quality_untraceable_last_but_shown():
    model = idea_ranker.train(_ratings())
    ranked = idea_list.rank(idea_list.collect(_gate_log()), model)
    a = next(i for i in ranked if "idea A" in i["insight"])
    assert a["untraceable"] and a["rank"] == len(ranked) and "untraceable quote or number - ranked last" in a["labels"]
    traceable = [i for i in ranked if not i["untraceable"]]
    assert [i["quality"] for i in traceable] == sorted((i["quality"] for i in traceable), reverse=True)
    # more problems does not mean lower: the draft with two problems is ordered by its quality, not its count
    src = inspect.getsource(idea_list.rank)
    assert "len(" not in src.split("ideas.sort(")[1].split("\n")[0]


# requirement 3 - ranking learns from owner + reviewer ratings, tested on ideas it was not trained on, reported
def test_r3_ranking_learns_and_reports_held_out_agreement():
    rows = _ratings()
    rows.append({"your_rating": "good", "v7_outcome": "review: 8/10 - quotes the filing",
                 "insight": "Because para. 208 j asks for approval before release, the court will hear it by 2027-02-01."})
    model = idea_ranker.train(rows)
    assert model["trained"] and model["ratings"] == len(rows)
    assert 0.0 <= model["held_out_auc"] <= 1.0
    assert "not trained on" in idea_ranker.agreement_line(model)
    result = idea_list.build(_gate_log(), rating_rows=rows)
    assert "not trained on" in result["ranking_line"] and result["ranking"]["held_out_auc"] is not None


# requirement 4 - rating loop: a rating added after a run is used by the next run with no extra step
def test_r4_rating_added_is_used_next_run(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path
    labels = tmp_path / "ratings.csv"
    _write(labels, _ratings())
    monkeypatch.setenv("EVENT_INTELLIGENCE_RATINGS_FILE", str(labels))
    before = idea_ranker.train()["ratings"]
    spec = importlib.util.spec_from_file_location("rate_insights", Path(__file__).resolve().parents[1] / "tools" / "rate_insights.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "insight_review_90.csv").write_text(labels.read_text(encoding="utf-8"), encoding="utf-8")
    src = tmp_path / "reviewer.csv"
    with src.open("w", encoding="utf-8", newline="") as h:
        w = csv.DictWriter(h, fieldnames=["insight", "score", "reason"])
        w.writeheader()
        w.writerow({"insight": "Texas idea A new", "score": "8", "reason": "uses the earlier Florida motion"})
    assert tool.import_ratings(str(src), "reviewer") == 1
    monkeypatch.setenv("EVENT_INTELLIGENCE_RATINGS_FILE", str(tmp_path / "data" / "insight_review_90.csv"))
    after = idea_ranker.train()
    assert after["ratings"] == before + 1
    row = idea_ranker.load_rows()[-1]
    assert row["your_rating"] == "good" and row["my_rating"] == "" and row["v7_outcome"].startswith("review: 8/10")


# requirement 5 - the best earlier idea on a story stays in the list, marked, until a newer one is rated higher
def test_r5_best_earlier_idea_kept_until_beaten():
    rows = _ratings() + [
        {"my_rating": "good", "v7_outcome": "review: 7/10 - first draft",
         "insight": "Texas sues OpenAI: the approval demand follows Florida's motion on model approval."}]
    result = idea_list.build(_gate_log(), rating_rows=rows)
    earlier = [i for i in result["ideas"] if i["status"] == "earlier_best"]
    assert earlier and earlier[0]["earlier_rating"] == 7 and "stays until" in earlier[0]["labels"][0]
    beaten = rows + [{"my_rating": "good", "v7_outcome": "review: 9/10 - better",
                      "insight": "Texas sues OpenAI: Florida's earlier motion on model approval will be ruled on first."}]
    result = idea_list.build(_gate_log(), rating_rows=beaten)
    earlier = [i for i in result["ideas"] if i["status"] == "earlier_best"]
    assert earlier and earlier[0]["earlier_rating"] == 9


# requirement - nothing from one story leaks into the next story (14 Dec run)
def test_no_leftovers_from_one_story_in_the_next():
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    orch = types.SimpleNamespace()
    evidence = [{"evidence_id": "EVID-NEWS-1", "text": "news"}]
    texas = list(evidence)
    S._add_story_records(orch, [{"evidence_id": "EVID-PROCEDURE-TX", "analytical_context_only": True}], texas, evidence)
    assert "EVID-PROCEDURE-TX" in orch._story_built_ids
    src = inspect.getsource(S)
    assert "and _clean(r.get(\"evidence_id\")) not in story_built}" in src
    assert src.count("self._add_story_records(") == 3
    assert 'self.__dict__.pop("_story_built_ids", None)' in src
    # a record two stories both build still reaches the second story's own slot
    california = [evidence[0]]
    S._add_story_records(orch, [{"evidence_id": "EVID-PROCEDURE-TX", "analytical_context_only": True}], california, evidence)
    assert any(r["evidence_id"] == "EVID-PROCEDURE-TX" for r in california)


# the list is built on every run path and never removes a released insight
def test_list_built_on_every_run_path():
    from pathlib import Path
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    release = inspect.getsource(S._claim_supported_release)
    assert "idea_list.build(log, released)" in release and "return released, evidence, released_grounding" in release
    tv = (Path(__file__).resolve().parents[1] / "try_variants.py").read_text(encoding="utf-8")
    assert "idea_list.build(log)" in tv and "idea_list.lines(ideas)" in tv


def test_r2_passed_on_idea_chosen_by_quality_not_fewest_problems():
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    src = inspect.getsource(S._variant_select)
    chosen = src.split("best = min(dropped, key=lambda i: (")[1].split("dropped.remove(best)")[0]
    assert "_ir.probability(" in chosen and "UNTRACEABLE" in chosen
    assert chosen.index("_ir.probability(") < chosen.index("len(")   # fewest problems only breaks a tie
