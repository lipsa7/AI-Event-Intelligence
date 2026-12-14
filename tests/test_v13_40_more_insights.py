"""v13.40: mechanical problems repaired instead of dropped; a fresh run sized for about 7 insights."""
import importlib
import sys

from services import variant_view


def test_unknown_case_is_removed_not_fatal():
    item = {"insight": "x", "variant_perception": {"case_id": "CASE-99", "disanalogy": "differs", "rival_hypothesis": "r"}}
    out = variant_view.drop_unknown_case(item, {"cases": [{"case_id": "CASE-1"}]})
    assert "case_id" not in out["variant_perception"] and out["variant_perception"]["rival_hypothesis"] == "r"
    kept = variant_view.drop_unknown_case(item, {"cases": [{"case_id": "CASE-99"}]})
    assert kept["variant_perception"]["case_id"] == "CASE-99"


def test_only_mechanical_problems_get_a_second_repair():
    assert variant_view.only_mechanical(["thesis_29_words", "call_horizon_403_days"])
    assert variant_view.only_mechanical(["date_not_in_primary:2026-01-01", "no_number"])
    # v13.42.8: overlooked_fact_used_by_consensus is now re-anchored by the second repair; a broken chain is not
    assert not variant_view.only_mechanical(["thesis_29_words", "link_not_connected:1->2"])
    assert not variant_view.only_mechanical([])


def test_second_shorten_try_uses_a_tighter_target(monkeypatch):
    from services.research_orchestrator_service import ResearchOrchestratorService
    orch = ResearchOrchestratorService.__new__(ResearchOrchestratorService)
    long_thesis = " ".join(["word"] * 30) + ". Rest of the insight."
    answers = iter([{"sentence": " ".join(["w"] * 27) + "."}, {"sentence": " ".join(["w"] * 18) + "."}])
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        return next(answers)
    orch._ask_briefing_model = ask
    out = orch._shorten_thesis({"insight": long_thesis})
    assert out is not None and len(variant_view.thesis_of(out["insight"]).split()) == 18
    assert f"at most {variant_view.THESIS_MAX_WORDS - 3} words" in prompts[0]
    assert f"at most {variant_view.THESIS_MAX_WORDS - 8} words" in prompts[1]


def test_fresh_run_estimate_makes_no_calls_and_raises_the_caps(capsys, monkeypatch):
    sys.path.insert(0, ".")
    fresh = importlib.import_module("tools.fresh_run")
    assert fresh.estimate(8) == 0
    out = capsys.readouterr().out
    assert "For 8 explored stories" in out and "Suggested ceiling" in out
    assert fresh.CAPS["EVENT_INTELLIGENCE_DEEP_MAX_INSIGHTS"] == "8"
    assert fresh.CAPS["EVENT_INTELLIGENCE_INSIGHT_EXPLORATION"] == "12"   # v13.42.5: more stories


# ---------------------------------------------------------------- v13.40.1: call limits
def test_off_ceiling_stages_get_their_own_limits(monkeypatch):
    fresh = importlib.import_module("tools.fresh_run")
    for env in fresh.OWN_STAGES.values():
        monkeypatch.delenv(env, raising=False)
    runs = [{"attempts": 480, "replay": True, "by_path": {"actor_moves": 31, "final_checks": 47}}]
    limits = fresh.own_limits(runs)
    assert limits == {"actor_moves": 46, "final_checks": 70, "judge": 30}
    monkeypatch.setenv("EVENT_INTELLIGENCE_JUDGE_MAX_CALLS", "12")
    assert fresh.own_limits(runs)["judge"] == 12


def test_suggested_ceiling_not_below_the_apps_own_recommendation(monkeypatch, capsys):
    fresh = importlib.import_module("tools.fresh_run")
    monkeypatch.setattr(fresh, "past_runs", lambda: [{"run_id": "R", "replay": False, "attempts": 100,
                                                       "prompt_tokens": 0, "output_tokens": 0, "by_path": {}}])
    fresh.estimate(1)
    out = capsys.readouterr().out
    ceiling = int(out.split("--max-calls ")[1].split(".")[0])
    assert ceiling >= fresh.RECOMMENDED_DEEP_CALL_CAP and "True maximum" in out


def test_fetch_budgets_reset_each_run():
    from services import document_fetch
    from services.research_orchestrator_service import ResearchOrchestratorService
    document_fetch._state["wayback"] = document_fetch.WAYBACK_MAX
    orch = ResearchOrchestratorService.__new__(ResearchOrchestratorService)
    try:
        orch._apply_call_cap("deep")
    except Exception:
        pass
    assert document_fetch._state["wayback"] == 0


def test_try_variants_default_ceiling_scales_with_slots():
    source = open("try_variants.py", encoding="utf-8").read()
    assert "slot_calls_worst() * max(1, args.slots)" in source   # v13.44: counted from the code (was 70, then 40)
    from tools.fresh_run import slot_calls_worst
    assert slot_calls_worst() > 14   # depends on which stages are on (tests switch most off)


def test_lawsuits_never_get_the_money_moves():
    from services import analytic_moves
    view = {"labels": "Attorney general lawsuit: the petition cites leases, a joint venture and a guarantee",
            "story_type": "earnings", "claims": [{"claim": "The state sued in district court."}]}
    assert "off_balance" not in analytic_moves.signals(view, [])


def test_setup_check_warns_without_sec_user_agent(monkeypatch):
    import check_setup
    from services import project_env
    monkeypatch.setattr(project_env, "load", lambda *a, **k: [])
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    lines = check_setup.source_settings()
    assert lines[0].startswith("WARN  SEC_USER_AGENT") and 'SEC_USER_AGENT="Your Name' in lines[0]
    monkeypatch.setenv("SEC_USER_AGENT", "Tool owner@example.com")
    assert check_setup.source_settings()[0].startswith("OK    SEC_USER_AGENT")
