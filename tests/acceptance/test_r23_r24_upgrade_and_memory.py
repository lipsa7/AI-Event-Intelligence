"""R23 - the story's best draft gets one rewrite aimed at its failed checklist answers, kept only if outside checks
say it improved; R24 - the enforcer's found cases are kept and reused (REQUIREMENTS.md). Locked.

Owner, 25 Dec: "include in code" the upgrade steps of the doc "From meh to good". Steps 4 and 6 (named consequence,
rival that differs) were only scored, never acted on; found cases were looked up again every run."""
import inspect
import json

import pytest

from services import enforcer_record, legal_context, variant_view
from services.research_orchestrator_service import ResearchOrchestratorService as S

BAD3 = {"checked": True, "bad": ["first_objection", "named_consequence", "rival_differs"], "good": [], "share_good": 0.7}


def draft(text, checklist, problems=("ok",), **meta):
    return {"insight": text, "metadata": dict({"checklist": checklist, "variant_structure": list(problems),
                                               "rubric": {"score": 0.8}}, **meta)}


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_UPGRADE", "1")
    s = S.__new__(S)
    s.repairs = []

    def repair(item, problems, lines):
        s.repairs.append(problems)
        return dict(item, insight="Rewritten: " + item["insight"])
    s._variant_repair = repair
    return s


def judge_with(bad):
    def pool_judge(self, pool, view):
        for i in pool:
            i["metadata"]["checklist"] = {"checked": True, "bad": list(bad), "good": [], "share_good": 0.9}
    return pool_judge


def test_r23_failed_checks_become_the_rewrite_instructions():
    assert "move past it" in variant_view.need_text("checklist:first_objection")
    assert "different observable" in variant_view.need_text("checklist:rival_differs")
    assert "who must do what" in variant_view.need_text("checklist:named_consequence")


def test_r23_an_improved_rewrite_joins_the_pool_and_the_original_stays(service, monkeypatch):
    monkeypatch.setattr(S, "_checklist_pool", judge_with(["rival_differs"]))
    pool = [draft("Best draft about the evaluator.", BAD3), draft("Weaker draft.", dict(BAD3, share_good=0.2))]
    service._upgrade_best(pool, {}, lambda c: [], [])
    assert len(service.repairs) == 1                                    # one rewrite per story
    assert service.repairs[0] == ["checklist:first_objection", "checklist:named_consequence", "checklist:rival_differs"]
    assert len(pool) == 3 and pool[0]["insight"] == "Best draft about the evaluator."
    new = pool[2]
    assert new["metadata"]["upgraded_from"].startswith("Best draft") and new["metadata"]["checklist"]["bad"] == ["rival_differs"]


def test_r23_a_rewrite_with_more_rule_problems_or_no_fewer_failures_is_dropped(service, monkeypatch):
    monkeypatch.setattr(S, "_checklist_pool", judge_with(["rival_differs"]))
    pool = [draft("Best draft.", BAD3)]
    service._upgrade_best(pool, {}, lambda c: ["no_forecast_probability"], [])   # breaks a rule check
    assert len(pool) == 1
    monkeypatch.setattr(S, "_checklist_pool", judge_with(BAD3["bad"]))
    service._upgrade_best(pool, {}, lambda c: [], [])                              # judge sees no improvement
    assert len(pool) == 1


def test_r23_never_rewrites_a_rated_earlier_idea_and_can_be_switched_off(service, monkeypatch):
    monkeypatch.setattr(S, "_checklist_pool", judge_with([]))
    pool = [draft("Earlier best.", BAD3, from_earlier_run="2026-11-23", review_score=6)]
    service._upgrade_best(pool, {}, lambda c: [], [])
    assert service.repairs == [] and len(pool) == 1
    monkeypatch.setenv("EVENT_INTELLIGENCE_UPGRADE", "0")
    service._upgrade_best([draft("New.", BAD3)], {}, lambda c: [], [])
    assert service.repairs == []


def test_r23_runs_after_the_checklist_and_before_saving_and_ranking():
    src = inspect.getsource(S._variant_select)
    a, b = src.index("self._checklist_pool(pool, view)"), src.index("self._upgrade_best(pool, view, rule_problems, repair_lines, references)")
    assert a < b < src.index("self._save_drafts(pool, view)") < src.index("quality_rank.rank(pool")


def test_r23_the_cost_estimate_counts_it(monkeypatch):
    from tools import fresh_run
    monkeypatch.setenv("EVENT_INTELLIGENCE_UPGRADE", "0")
    off = fresh_run.per_story_new_calls()["lawsuit"]
    monkeypatch.setenv("EVENT_INTELLIGENCE_UPGRADE", "1")
    on = fresh_run.per_story_new_calls()["lawsuit"]
    assert on[0] == off[0] + 1 and on[1] == off[1] + 3


ROWS = [(["Meta", "CUBI", "2022-02-14", "settled", "$1.4 billion", "none", "2024-07-30"],
         [{"url": "https://texasattorneygeneral.gov/a", "title": "OAG"}])]
MORE = [(["Google", "privacy", "2022-01-24", "settled", "$1.375 billion", "none", "2025-05-09"],
         [{"url": "https://texasattorneygeneral.gov/b", "title": "OAG"}])]


def test_r24_found_cases_are_kept_reused_and_added_to(tmp_path, monkeypatch):
    monkeypatch.setenv(enforcer_record.CACHE_ENV, str(tmp_path / "records.json"))
    calls = []
    answers = iter([ROWS, MORE])
    monkeypatch.setattr(legal_context, "_grounded_lines", lambda a, p: next(answers))
    ask = lambda p: calls.append(p) or {}
    who = "Texas Attorney General Ken Paxton sued OpenAI."
    _, rows, _ = enforcer_record.lookup(who, ask, as_of="2026-12-20")
    assert len(calls) == 1 and len(rows) == 1
    _, rows, receipt = enforcer_record.lookup(who, ask, as_of="2026-12-25")      # 5 days later: reused
    assert len(calls) == 1 and receipt["reused_from"] == "2026-12-20" and len(rows) == 1
    _, rows, _ = enforcer_record.lookup(who, ask, as_of="2027-01-05")            # stale: looked up, merged
    assert len(calls) == 2 and {r["defendant"] for r in rows} == {"Meta", "Google"}
    saved = json.loads((tmp_path / "records.json").read_text(encoding="utf-8"))
    assert len(saved["Texas Attorney General Ken Paxton"]["rows"]) == 2


def test_r24_a_blind_run_neither_writes_nor_sees_later_cases(tmp_path, monkeypatch):
    path = tmp_path / "records.json"
    monkeypatch.setenv(enforcer_record.CACHE_ENV, str(path))
    monkeypatch.setattr(legal_context, "_grounded_lines", lambda a, p: ROWS + MORE)
    _, rows, _ = enforcer_record.lookup("Texas Attorney General Ken Paxton", lambda p: {}, as_of="2024-01-01",
                                        cutoff="2024-01-01")
    assert not path.exists()
    assert all(r["outcome"] == "pending" for r in rows)                           # both settled after 2024-01-01
