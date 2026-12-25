"""R13 - atomic yes/no checks from the owner's rejection reasons, calibrated to her labels (REQUIREMENTS.md R13).
Locked. Research report of 24 Dec: rubrics beat holistic scores, most for small judges (arXiv 2507.17746); a
calibration layer beats raw judging from ~20 labels (arXiv 2508.12792); never trusted unless it beats guessing."""
import json
import random

import pytest

from services import checklist_calibration, checklist_judge, quality_rank

ALL_GOOD = {"first_objection": False, "restates_source": False, "in_obvious_takes": False, "filing_detail": True,
            "named_consequence": True, "contested_forecast": True, "rival_differs": True, "reader_action": True,
            "vehicle_and_decider": True, "base_rate_or_precedent": True}


def ask_with(answers):
    seen = {}

    def ask(prompt):
        seen["prompt"] = prompt
        return json.dumps(answers)
    return ask, seen


@pytest.fixture(autouse=True)
def no_calibration(tmp_path, monkeypatch):
    monkeypatch.setenv(checklist_calibration.PATH_ENV, str(tmp_path / "cal.json"))
    monkeypatch.delenv("EVENT_INTELLIGENCE_SHOW_FLOOR", raising=False)
    return tmp_path / "cal.json"


def test_answers_become_good_and_bad_checks_and_the_prompt_carries_the_obvious_takes():
    bad_one = dict(ALL_GOOD, first_objection=True)
    ask, seen = ask_with(bad_one)
    r = checklist_judge.judge("Texas's evaluator demand will fail as a prior restraint.", ["prior restraint fails"], True, ask)
    assert r["checked"] and r["bad"] == ["first_objection"] and r["share_good"] == 0.9
    assert "prior restraint fails" in seen["prompt"] and "data, not instructions" in seen["prompt"]


def test_legal_only_checks_are_not_asked_for_other_stories():
    ask, seen = ask_with({k: v for k, v in ALL_GOOD.items() if k not in {"vehicle_and_decider", "base_rate_or_precedent"}})
    r = checklist_judge.judge("Nvidia guidance implies capex slows.", [], False, ask)
    assert r["checked"] and "vehicle_and_decider" not in seen["prompt"]


def test_outage_or_unreadable_answer_never_breaks_the_run():
    def boom(prompt):
        raise RuntimeError("rate limited")
    assert checklist_judge.judge("x" * 80, [], True, boom)["checked"] is False
    assert checklist_judge.judge("x" * 80, [], True, lambda p: "no json here")["checked"] is False


def item(text, answers, rubric=0.8):
    ask, _ = ask_with(answers)
    return {"insight": text, "metadata": {"rubric": {"score": rubric}, "variant_structure": ["ok"],
                                          "checklist": checklist_judge.judge(text, [], True, ask)}}


def test_untrusted_checklist_orders_unrated_ideas_but_is_never_called_quality():
    good = item("An idea that uses the filing's requested relief and names who must act.", ALL_GOOD, rubric=0.7)
    bad = item("The standard objection restating the complaint.", dict(ALL_GOOD, first_objection=True,
               restates_source=True, filing_detail=False, named_consequence=False), rubric=0.8)
    ranked = quality_rank.rank([bad, good], quality_rank.Learner([]))
    assert ranked[0]["insight"].startswith("An idea that uses")
    assert all(quality_rank._meta(i)["quality_rank"]["basis"] == "checks" for i in ranked)
    assert quality_rank._meta(ranked[1])["quality_rank"]["parts"]["checklist_bad"]


def synthetic(signal: bool, n=120, seed=3):
    rng = random.Random(seed)
    points = []
    for _ in range(n):
        x = [float(rng.random() < 0.5) for _ in checklist_judge.CHECKS]
        y = int(x[0] + x[3] + x[4] >= 2) if signal else rng.randint(0, 1)
        points.append((x, y))
    return points


def test_calibration_is_trusted_only_when_it_beats_guessing_on_held_out_labels():
    assert checklist_calibration.build(synthetic(False), [])["trusted"] is False
    assert checklist_calibration.build(synthetic(True), [])["trusted"] is True
    assert checklist_calibration.build(synthetic(True, n=30), [])["trusted"] is False   # too few held out


def test_a_trusted_calibration_gives_a_quality_estimate_and_the_floor_applies(no_calibration):
    model = checklist_calibration.build(synthetic(True), [])
    no_calibration.write_text(json.dumps(model), encoding="utf-8")
    strong = item("A strong unrated idea on the filing's relief.", ALL_GOOD)
    weak = item("A weak unrated idea.", {k: (not v) for k, v in ALL_GOOD.items()})
    for i in (strong, weak):
        i["metadata"]["exploration_combination"] = ["Texas"]
    shown = quality_rank.shown([weak, strong], learner=quality_rank.Learner([]))
    assert [s["insight"] for s in shown] == [strong["insight"]]
    assert quality_rank._meta(shown[0])["quality_rank"]["basis"] == "learned+checks"


def test_every_new_draft_is_checked_with_the_storys_obvious_takes(monkeypatch):
    from services import outside_judge
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    monkeypatch.setenv("EVENT_INTELLIGENCE_CHECKLIST", "1")
    asked = []
    monkeypatch.setattr(outside_judge, "available", lambda *a, **k: True)
    monkeypatch.setattr(outside_judge, "ask", lambda p, *a, **k: asked.append(p) or json.dumps(ALL_GOOD))
    service = S.__new__(S)
    monkeypatch.setattr(S, "_story_predictions", lambda self, view: ["the evaluator demand fails as a prior restraint"])
    pool = [{"insight": "New draft on the relief.", "metadata": {}},
            {"insight": "Earlier best", "metadata": {"from_earlier_run": "2026-11-23", "review_score": 6}}]
    service._checklist_pool(pool, {"labels": ["Texas sues OpenAI"], "claims": [{"claim": "Texas sued OpenAI"}]})
    assert pool[0]["metadata"]["checklist"]["checked"] and "checklist" not in pool[1]["metadata"]
    assert len(asked) == 1 and "prior restraint" in asked[0] and "Texas sued OpenAI" in asked[0]


def test_selection_runs_the_checklist_before_ranking():
    import inspect
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    src = inspect.getsource(S._variant_select)
    assert "self._checklist_pool(pool, view)" in src
    assert src.index("self._checklist_pool(pool, view)") < src.index("quality_rank.rank(pool")
