"""A fresh live run on a broad topic with enough stories for about 7 insights (v13.40, 7 Dec 2026).

    python tools/fresh_run.py "artificial intelligence" --estimate        # offline: what it would cost, no calls
    python tools/fresh_run.py "artificial intelligence" --max-calls 400   # the run itself

Why: the stage test (try_variants.py) re-uses the 23 Nov run's stories (mostly the California and Texas suits) and
tries --slots of them, so it cannot show non-lawsuit stories or seven insights. A live deep run was capped by its
profile: at most 4 insights (EVENT_INTELLIGENCE_DEEP_MAX_INSIGHTS), 5 extra stories explored
(EVENT_INTELLIGENCE_INSIGHT_EXPLORATION) and 20 sources (EVENT_INTELLIGENCE_DEEP_MAX_SOURCES). This tool raises
those caps for one run - 8 insights, 8 explored stories, 40 sources - and sets a ceiling on Gemini calls
(EVENT_INTELLIGENCE_MAX_GEMINI_CALLS). v13.40.1: three stages run OUTSIDE that ceiling with no limit unless set (actor
moves, final checks, judge - v13.21), so this tool also gives each its own limit (1.5 times the most it used in a
logged run, at least 30), and prints the true maximum: ceiling plus those limits. Every insight still passes every check.

The estimate uses the call counts this app logged for its own past deep runs (data/run_costs.jsonl) plus the extra
calls per explored story added since (primary documents, clause steps, prior cases, repairs), counted from the code's
own limits. It prints calls and tokens, not money: Gemini prices change (the research report of 6 Dec notes the
3.8 Flash price doubles on 1 Jan 2027).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# v13.42.5 (owner, 7 Dec: "search the right stories, not just stop at a few"): 60 sources (the profile's maximum)
# so more stories are discovered, and 12 of them explored - ranked first by how likely they are to hold a finding
# (services/insight_potential.py: a readable primary document, a story type with its own sources and reasoning
# steps, freshness). The call estimate counts the extra stories.
CAPS = {"EVENT_INTELLIGENCE_DEEP_MAX_INSIGHTS": "8", "EVENT_INTELLIGENCE_INSIGHT_EXPLORATION": "12",
        "EVENT_INTELLIGENCE_DEEP_MAX_SOURCES": "60", "EVENT_INTELLIGENCE_DEEP_MAX_RUNTIME_SECONDS": "10800",
        "EVENT_INTELLIGENCE_VARIANT_VIEW": "1"}


OLD_STORY_CALLS = 14       # one explored story before v13.33: consensus + analysis search + 4 lenses + repairs
PAST_EXPLORED = 5          # the past runs explored up to 5 stories (INSIGHT_EXPLORATION default)
RECOMMENDED_DEEP_CALL_CAP = 480   # the orchestrator's own figure: below it, no calls are held for the briefing
OWN_STAGES = {"actor_moves": "EVENT_INTELLIGENCE_ACTOR_MOVES_MAX_CALLS",
              "final_checks": "EVENT_INTELLIGENCE_FINAL_CHECKS_MAX_CALLS",
              "judge": "EVENT_INTELLIGENCE_JUDGE_MAX_CALLS"}


def slot_calls_worst() -> int:
    """v13.44: the most Gemini calls one try_variants slot can make (the pre-v13.33 slot + the worst story kind)."""
    return OLD_STORY_CALLS + max(w for _, w in per_story_new_calls().values())


def grounded_per_story() -> int:
    """v13.42.13: every call one story can make on the run's grounded-search helper, counted from the code's limits.
    v13.42.15: the count lives on the orchestrator, so the app's own default budget uses the same figure."""
    from services.research_orchestrator_service import ResearchOrchestratorService as _S
    return _S.grounded_per_story()


def per_story_new_calls() -> dict[str, tuple[int, int]]:
    """(typical, worst) Gemini calls ADDED per explored story since the past runs, from the code's own limits."""
    from services import clause_findings, filings, legal_context, primary_sources
    from services import authority_status as _authority_status, remedy_tracker as _remedy_tracker
    from services import enforcer_record as _enforcer_record
    lenses = 4
    repairs_typical, repairs_worst = 1, 4          # v13.40: second shorten try and second focused repair, per candidate
    rows = {
        # search, extraction, scans, page-reader fallback, legal context (parallel cases, statutes, actors)
        # v13.42.13: worst case was 2 short - the page-reader fallback and the second statute were not counted
        # v13.44: + same-remedy status lookups and authority-status lookups (services/remedy_tracker.py,
        # services/authority_status.py); typical: one of each
        # v13.50: + the enforcer's track record (services/enforcer_record.py), one grounded call a legal story
        "lawsuit": (1 + filings.MAX_DOCUMENTS + 3 + 2 + _enforcer_record.MAX_LOOKUPS,
                    1 + 2 * filings.MAX_DOCUMENTS + 1 + (1 + legal_context.MAX_STATUTES + 1)
                    + _remedy_tracker.MAX_STATUS_LOOKUPS + _authority_status.MAX_LOOKUPS
                    + _enforcer_record.MAX_LOOKUPS),
        "typed (regulation, merger, export, launch, earnings)": (primary_sources.MAX_DOCUMENTS + 1,
                                                                 primary_sources.MAX_DOCUMENTS + 1),   # + prior cases
        "other": (0, 0),
    }
    from services import gap_probes   # v13.41.1: one call per gap probe, up to 5 a story (v13.41)
    probes = gap_probes.max_probes() if gap_probes.on() else 0
    # v13.42.2 (review of 7 Dec): calls every explored story makes that were added after the logged runs and were
    # missing here - all count on the shared ceiling (grounded searches call consume_call too):
    #   the story-so-far timeline (one question + one status re-check), the law-firm and policy consensus searches
    #   (v13.32.2), and the forecast cards: each kept candidate's forecast is asked forecast_card.samples() times
    #   round-robin over Gemini and the Groq models (typically 3 or more models answer, so about a third of the
    #   samples are Gemini; at worst only Gemini answers) plus one reader-action call, for VARIANT_KEEP candidates.
    from services import forecast_card
    from services.research_orchestrator_service import ResearchOrchestratorService as _S
    timeline = 2 if os.getenv("EVENT_INTELLIGENCE_STORY_TIMELINE", "1").strip() not in {"0", "false", "no"} else 0
    expert_angles = sum(1 for a, _ in _S.CONSENSUS_ANGLES if a in {"expert", "policy"})
    cards_on = forecast_card.on()
    n = forecast_card.samples()
    cards_typical = _S.VARIANT_KEEP * (-(-n // 3) + 1) if cards_on else 0
    cards_worst = _S.VARIANT_KEEP * (n + 1) if cards_on else 0
    # v13.47 (review of v13.46): every consensus angle is now searched consensus_repeats() times - the extra
    # searches are new calls for all seven angles (the estimate counted only the first round)
    expert_angles += len(_S.CONSENSUS_ANGLES) * (_S.consensus_repeats() - 1)
    always_typical = timeline + expert_angles + cards_typical
    always_worst = timeline + expert_angles + cards_worst + 1   # v13.42.6: one retry when the consensus comes back empty
    always_typical += 1   # v13.44: the evolution rewrite of the story's winner (one Gemini call; off by default
    always_worst += 1     # since v13.49, kept here as the margin for EVENT_INTELLIGENCE_EVOLVE=1)
    # v13.51: the checklist-led rewrite of the story's best draft (services/research_orchestrator_service
    # ._upgrade_best): one writer call, plus up to two thesis-shortening calls at worst
    if os.getenv("EVENT_INTELLIGENCE_UPGRADE", "1").strip().casefold() not in {"0", "false", "no"}:
        always_typical += 1
        always_worst += 3
    # v13.46 (services/grounded_rows.py): a second, no-search call when a grounded answer's rows do not line up
    # with Google's segments - at worst once per row-asking answer: timeline (2), parallel cases, statutes, actors,
    # same-remedy status lookups, law-status lookups; typically two of them
    second_pass_worst = timeline + 1 + legal_context.MAX_STATUTES + 1 + _remedy_tracker.MAX_STATUS_LOOKUPS \
        + _authority_status.MAX_LOOKUPS + _enforcer_record.MAX_LOOKUPS   # v13.51 bug check: the enforcer rows too
    always_typical += 2
    always_worst += second_pass_worst
    # v13.52 (R26): an answer that came back without sources is asked again (up to 3 more calls) - on 25 Dec 9 of 11
    # did, so typically one retry for most answers; at worst all three steps for every answer
    always_typical += _S.answers_per_story() if _S.answer_retries_per_story() else 0
    always_worst += _S.answer_retries_per_story()
    return {kind: (extra[0] + 2 + lenses * repairs_typical + min(2, probes) + always_typical,
                   extra[1] + clause_findings.MAX_CLAUSES + lenses * repairs_worst + probes + always_worst)
            for kind, extra in rows.items()}


def _cost_rows() -> list[dict]:
    path = ROOT / "data" / "run_costs.jsonl"
    rows = []
    for line in (path.read_text(encoding="utf-8").splitlines() if path.exists() else []):
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def rupees_per_call() -> tuple[float, float, str]:
    """v13.43: (low, high, basis) rupees per Gemini attempt. From the latest priced run when one is logged
    (its real model mix and cache share); before that, all-Flash to all-Pro at the logged runs' tokens per call."""
    from services import gemini_prices
    rate = gemini_prices.usd_inr()
    for row in reversed(_cost_rows()):
        cost, budget = row.get("cost") or {}, row.get("call_cap") or {}
        calls = int(budget.get("used") or 0) or sum(int((v or {}).get("attempts") or 0)
                                                    for v in (row.get("by_path") or {}).values())
        if cost.get("usd") and calls:
            each = float(cost["usd"]) * rate / calls
            return each, each, f"run {row.get('run_id')}'s model mix"
    runs = past_runs()
    prompt = sum(r["prompt_tokens"] for r in runs)
    out = sum(r["output_tokens"] for r in runs)
    calls = sum(r["attempts"] for r in runs) or 1
    row = {"prompt_tokens": prompt / calls, "output_tokens": out / calls}
    return (gemini_prices.cost_usd("gemini-3.8-flash", row) * rate,
            gemini_prices.cost_usd("gemini-3.1-pro-preview", row) * rate,
            "no priced run yet: every call on 3.8 Flash to every call on 3.1 Pro")


def past_runs() -> list[dict]:
    path = ROOT / "data" / "run_costs.jsonl"
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        paths = row.get("by_path") or {}
        rows.append({"run_id": row.get("run_id"), "replay": bool(row.get("replay_of")),
                     "by_path": {k: int(v.get("attempts") or 0) for k, v in paths.items()},
                     "attempts": sum(int(p.get("attempts") or 0) for p in paths.values()),
                     "prompt_tokens": sum(int(p.get("prompt_tokens") or 0) for p in paths.values()),
                     "output_tokens": sum(int(p.get("output_tokens") or 0) + int(p.get("thinking_tokens") or 0)
                                          for p in paths.values())})
    return rows


def own_limits(runs: list[dict]) -> dict[str, int]:
    """Each off-ceiling stage: 1.5 times the most it used in a logged run, at least 30 (env settings win)."""
    out = {}
    for stage, env in OWN_STAGES.items():
        if os.getenv(env, "").isdigit():
            out[stage] = int(os.environ[env])
            continue
        used = max((r["by_path"].get(stage, 0) for r in runs), default=0)
        out[stage] = max(30, int(used * 1.5))
    return out


def call_range(stories: int) -> tuple[int, int]:
    """(low, high) Gemini attempts on the shared ceiling for a run exploring this many stories."""
    runs = past_runs()
    base = max((r["attempts"] - sum(r["by_path"].get(s, 0) for s in OWN_STAGES) for r in runs),
               default=RECOMMENDED_DEEP_CALL_CAP)
    rows = per_story_new_calls()
    more = max(0, stories - PAST_EXPLORED) * OLD_STORY_CALLS
    return (base + more + stories * max(t for t, _ in rows.values()),
            base + more + stories * max(w for _, w in rows.values()))


def estimate(stories: int) -> int:
    runs = past_runs()
    print("Past deep runs logged by the app (data/run_costs.jsonl):")
    for r in runs:
        print(f"  {r['run_id']}{' (replay)' if r['replay'] else ''}: {r['attempts']} Gemini attempts, "
              f"{r['prompt_tokens']:,} prompt tokens, {r['output_tokens']:,} output and thinking tokens")
    # v13.40.1: the largest complete run, replays included - a replay makes real Gemini calls too, and the only
    # live run logged (223) stopped early (hidden insights 8 attempts), so it understates a full run.
    # off-ceiling stages are budgeted separately below, so they are taken out of the shared-ceiling base
    base = max((r["attempts"] - sum(r["by_path"].get(s, 0) for s in OWN_STAGES) for r in runs),
               default=RECOMMENDED_DEEP_CALL_CAP)
    print("\nCalls added per explored story since those runs (counted from the code's limits):")
    rows = per_story_new_calls()
    for kind, (typical, worst) in rows.items():
        print(f"  {kind}: about {typical} typical, {worst} at most")
    typical = max(t for t, _ in rows.values())
    worst = max(w for _, w in rows.values())
    more = max(0, stories - PAST_EXPLORED) * OLD_STORY_CALLS
    low, high = base + more + stories * typical, base + more + stories * worst
    ceiling = max(RECOMMENDED_DEEP_CALL_CAP, low + (high - low) // 3)
    own = own_limits(runs)
    print(f"\nFor {stories} explored stories: about {low} to {high} Gemini attempts in total (the largest logged run's "
          f"{base}, {more} for {max(0, stories - PAST_EXPLORED)} more stories, plus the work added per story).")
    print(f"Suggested ceiling: --max-calls {ceiling}. Stages outside the ceiling get their own limits: "
          + ", ".join(f"{k} {v}" for k, v in own.items())
          + f". True maximum for the run: {ceiling + sum(own.values())} Gemini attempts.")
    try:   # v13.43: in rupees
        lo, hi, basis = rupees_per_call()
        total = ceiling + sum(own.values())
        print(f"Cost at most: Rs {lo * total:,.0f}" + (f" to Rs {hi * total:,.0f}" if hi > lo else "")
              + f" ({basis}; --flex: up to half, for the calls Flex serves)")
    except Exception:
        pass
    # v13.42.13: the free outside judges (Groq) have their own daily token allowance per model. When it runs out
    # the meaning checks are skipped and the ideas carry "checks_not_run" - so show what is left today.
    from services import outside_judge
    used = outside_judge.usage_today()
    tokens = {m: n for m, n in used.items() if not m.endswith(outside_judge.REQUESTS_SUFFIX)}
    requests = {m[:-len(outside_judge.REQUESTS_SUFFIX)]: n for m, n in used.items()
                if m.endswith(outside_judge.REQUESTS_SUFFIX)}
    print(f"\nFree judges (Groq, {outside_judge.GROQ_DAILY_TOKENS:,} tokens a day per model, counted here per UTC day): "
          + (", ".join(f"{m} {n:,} tokens used" for m, n in sorted(tokens.items())) if tokens else "nothing used today")
          + ". After a run, data/groq_usage.json shows how many tokens it took.")
    # v13.49: the checklist judge asks the hard outside judge once per new draft (services/checklist_judge.py)
    from services import checklist_judge
    if checklist_judge.on():
        print(f"Checklist judge: about {stories * 8} more requests to {outside_judge.model()} "
              "(one per draft, about 8 drafts a story); when the daily request cap is hit, drafts are ranked "
              "without it (data/drafts/drafts.jsonl shows which were checked).")
    if requests:   # v13.46: Groq also caps REQUESTS a day per model (1,000; reported to drop to 100 from 14 Dec 2026)
        print("Groq requests used today: " + ", ".join(f"{m} {n:,}" for m, n in sorted(requests.items()))
              + " - check your limit on console.groq.com (Settings > Limits).")
    return 0


def run(topic: str, max_calls: int, blind: bool, as_of: str, stories: int = 0, flex: bool = False) -> int:
    for key, value in CAPS.items():
        os.environ.setdefault(key, value)
    if flex:   # v13.43: same models at half price, slower (services/gemini_llm_service.flex_wanted)
        os.environ["EVENT_INTELLIGENCE_GEMINI_FLEX"] = "1"
    if stories:   # v13.42.15 (call-limit audit): --stories was used by the estimate only; the run kept 12
        os.environ["EVENT_INTELLIGENCE_INSIGHT_EXPLORATION"] = str(min(15, stories))   # the app allows 15
    os.environ["EVENT_INTELLIGENCE_MAX_GEMINI_CALLS"] = str(max_calls)
    # v13.42.10: the run's grounded-search budget (consensus searches + story timeline share one helper) was a fixed
    # 60. Each explored story uses 7 consensus searches + up to 2 timeline calls = 9, so with 12 stories (108) the
    # budget ran out at about the 7th story and the rest had no "already said" search at all - their ideas looked
    # new because nothing published was found. Sized to the stories explored; the calls are on the shared ceiling
    # and already in the estimate (OLD_STORY_CALLS and the timeline/expert-angle counts).
    from services.research_orchestrator_service import ResearchOrchestratorService as _S
    stories = int(os.environ.get("EVENT_INTELLIGENCE_INSIGHT_EXPLORATION") or CAPS["EVENT_INTELLIGENCE_INSIGHT_EXPLORATION"])
    os.environ.setdefault("EVENT_INTELLIGENCE_WAYBACK_MAX", str(4 * stories))   # v13.42.13: per story
    os.environ.setdefault("EVENT_INTELLIGENCE_JINA_MAX", str(3 * stories))
    os.environ.setdefault("EVENT_INTELLIGENCE_CONSENSUS_SEARCHES", str(min(1500, stories * grounded_per_story() + 10)))   # v13.52: cap 500 -> 1500
    own = own_limits(past_runs())
    for stage, env in OWN_STAGES.items():
        os.environ.setdefault(env, str(own[stage]))
    if "@" not in os.getenv("SEC_USER_AGENT", ""):   # v13.40.2
        print("WARNING: SEC_USER_AGENT is not set in .env - earnings, merger and export stories cannot read SEC filings. "
              'Add: SEC_USER_AGENT="Your Name your-email@example.com"')
    if max_calls < RECOMMENDED_DEEP_CALL_CAP:
        print(f"WARNING: --max-calls {max_calls} is below the {RECOMMENDED_DEEP_CALL_CAP} the app needs to hold calls "
              "for the briefing; the run will explore fewer stories.")
    # v13.42.15 (call-limit audit): only the 480 floor was checked, so --max-calls 480 on a 12-story run (about
    # 800 calls even in the typical case) passed without a word and the later stories were refused part-way
    low, _ = call_range(stories)
    if max_calls < low:
        print(f"WARNING: --max-calls {max_calls} is below the {low} calls {stories} stories need even in the typical "
              f"case (python tools/fresh_run.py \"{topic}\" --estimate); the later stories will be cut short.")
    os.environ.setdefault("EVENT_INTELLIGENCE_RECORD", "1")   # replayable for free afterwards
    if blind:
        os.environ["EVENT_INTELLIGENCE_BLIND"] = "1"
        if as_of:
            os.environ["EVENT_INTELLIGENCE_AS_OF"] = as_of
    from utils.logger import configure_logging
    configure_logging()
    from services.research_orchestrator_service import ResearchOrchestratorService
    orchestrator = ResearchOrchestratorService()
    print(f"Fresh deep run on '{topic}': up to {os.environ['EVENT_INTELLIGENCE_DEEP_MAX_INSIGHTS']} insights, "
          f"{os.environ['EVENT_INTELLIGENCE_INSIGHT_EXPLORATION']} explored stories, "
          f"{os.environ['EVENT_INTELLIGENCE_DEEP_MAX_SOURCES']} sources, at most {max_calls} Gemini calls on the shared "
          f"ceiling plus " + ", ".join(f"{k} {os.environ[v]}" for k, v in OWN_STAGES.items())
          + f" (total at most {max_calls + sum(int(os.environ[v]) for v in OWN_STAGES.values())}).")
    report = orchestrator.run(topic, research_depth="deep")
    insights = list(report.get("hidden_insights") or report.get("insights") or [])
    meta = report.get("analysis_metadata") or {}
    print(f"\nRun {report.get('run_id')}: {len(insights)} insight(s) released.")
    if report.get("withheld_degraded_run"):
        print(f"WITHHELD (degraded run): {len(report['withheld_degraded_run'])} insight(s); reasons: {meta.get('run_degraded')}")
    for i, item in enumerate(insights, 1):
        print(f"\n[{i}] {str(item.get('insight') or item.get('text') or '')[:600]}")
    try:
        from services import quality_scorecard
        card = (meta.get("run_metrics") or {}).get("quality_scorecard") or {}
        for line in quality_scorecard.lines(card) if card else []:
            print(line)
    except Exception:
        pass
    # v13.42.15 (call-limit audit): the hint said --max-calls 200 for 8 slots - 25 a slot against try_variants'
    # own 70 a slot (a lawsuit slot can use 70), so slots 3 to 8 were refused. try_variants' default is used now.
    try:   # v13.43: what the run cost (the orchestrator writes it to data/run_costs.jsonl)
        from services import gemini_prices, grounded_search
        row = next((r for r in reversed(_cost_rows()) if r.get("run_id") == report.get("run_id")), None)
        if row and row.get("by_model"):
            print()
            for line in gemini_prices.lines(row["by_model"], grounded_search.searches_this_month()):
                print(line)
            flex = row.get("flex") or {}
            if flex.get("served") or flex.get("fell_back"):
                print(f"Flex: {flex.get('served')} served at half price, {flex.get('fell_back')} fell back to Standard")
    except Exception:
        pass
    try:   # v13.52.1 (review session): a full run prints the search check too, not only try_variants
        from services import grounded_search as _gs
        if _gs.search_check_line():
            print(_gs.search_check_line())
    except Exception:
        pass
    print(f"\nNext: python try_variants.py {report.get('run_id')} --slots 8   (re-test generation on these stories "
          "without new retrieval; try_variants sets its own per-slot ceiling)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("topic")
    parser.add_argument("--estimate", action="store_true", help="print the expected calls and stop (no API calls)")
    parser.add_argument("--stories", type=int, default=int(CAPS["EVENT_INTELLIGENCE_INSIGHT_EXPLORATION"]))
    parser.add_argument("--max-calls", type=int, default=0, help="hard ceiling on Gemini calls (required to run)")
    parser.add_argument("--blind", action="store_true")
    parser.add_argument("--as-of", default="")
    parser.add_argument("--flex", action="store_true", help="Gemini Flex tier: same models, half price, slower")
    args = parser.parse_args()
    if args.estimate or not args.max_calls:
        if not args.max_calls and not args.estimate:
            print("No --max-calls given, so only the estimate is shown.\n")
        return estimate(args.stories)
    stories = args.stories if args.stories != int(CAPS["EVENT_INTELLIGENCE_INSIGHT_EXPLORATION"]) else 0
    return run(args.topic, args.max_calls, args.blind, args.as_of, stories, args.flex)


if __name__ == "__main__":
    raise SystemExit(main())
