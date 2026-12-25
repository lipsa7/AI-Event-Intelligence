"""Stage test of the variant-view generator on a SAVED run - no new news retrieval (v13.24, 22 Nov 2026).

    python try_variants.py RUN-4367E5FE6BE84506BBC92CBB --slots 2 --max-calls 50

For the top --slots stories of the saved run it does what a live run does in an exploration slot:
the cited consensus map (with one Google search for published analysis), the primary records (Federal
Register, SEC EDGAR, CourtListener if COURTLISTENER_API_TOKEN is set - free, not Gemini), up to three
variant candidates through different lenses, the structure / plain-language / novelty / pre-mortem
checks and the tournament. It prints every candidate, why each dropped one was dropped, and the winner.
It does NOT run the claim-support gate, the editor's bar or the report - it answers one question
before a full paid run: does the generator now write variant views worth gating?

Hard ceiling on Gemini API attempts: --max-calls (default: the worst slot counted from the code, 75 in v13.44; was 70). One slot cost about 10-15
calls before v13.33; with filings or primary documents, clause steps, prior cases and the second repair it is about
20-30 typical and up to about 45 (tools/fresh_run.py --estimate counts it from the code). Research report of 22 Nov, offline test plan step 2 (replay generation on saved
checkpoints so only generation changes).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
VERSION = "v13.54"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_id", help="checkpoint RUN-... id")
    parser.add_argument("--slots", type=int, default=2, help="how many stories to try (default 2)")
    parser.add_argument("--max-calls", type=int, default=0, help="hard ceiling on Gemini API attempts (default: the worst slot, counted from the code, per slot)")
    # v13.35: blind runs (services/blind_mode.py) and topics for scoring against expert points (tools/nugget_score.py)
    parser.add_argument("--topic", default="", help="data/topics/<id>.json: blind run with its as-of date; candidates "
                                                    "saved under this topic for tools/nugget_score.py")
    parser.add_argument("--blind", action="store_true", help="block expert sites and anything after --as-of")
    parser.add_argument("--as-of", default="", help="YYYY-MM-DD: nothing published after it is read")
    parser.add_argument("--summary-json", default="", help="write the stage log and scorecard here (golden sets)")
    parser.add_argument("--flex", action="store_true",
                        help="v13.43: Gemini Flex tier - same models at half price, slower; falls back to Standard "
                             "per request after EVENT_INTELLIGENCE_FLEX_TIMEOUT seconds (default 60)")
    parser.add_argument("--version", default=VERSION, help=f"label saved with each candidate (default {VERSION})")
    # v13.54: the questions-first writer (services/question_writer.py), and replaying a recorded run's searches
    parser.add_argument("--writer", choices=("moves", "questions"), default="",
                        help="questions: fact sheet -> expert questions -> 2 short writer calls, checks as labels")
    parser.add_argument("--replay-mixed", action="store_true",
                        help="answer every call the run recorded from data/replay (free) and ask only new ones live "
                             "- run the same day as the recorded run: search prompts carry today's date")
    args = parser.parse_args()
    if args.writer:
        os.environ["EVENT_INTELLIGENCE_WRITER"] = args.writer
    if args.replay_mixed:
        os.environ["EVENT_INTELLIGENCE_REPLAY"] = "mixed"
    # v13.42.8: 70 per slot - a lawsuit slot is about 39 calls typical and up to 68 at worst now (14 of the pre-v13.33
    # slot + tools/fresh_run.per_story_new_calls: filings, probes, consensus retry, forecast cards); 40 could stop
    # the second story part-way
    # v13.44: the per-slot allowance is counted from the code's own limits (tools/fresh_run.slot_calls_worst) - a
    # fixed 70 fell below the worst lawsuit slot once the related-case, authority and evolution steps were added
    from tools.fresh_run import slot_calls_worst
    args.max_calls = args.max_calls or slot_calls_worst() * max(1, args.slots)
    # v13.42.11: the grounded-search budget (7 consensus searches + 2 timeline calls per story) must cover every slot
    os.environ.setdefault("EVENT_INTELLIGENCE_WAYBACK_MAX", str(max(20, 4 * max(1, args.slots))))   # v13.42.13
    os.environ.setdefault("EVENT_INTELLIGENCE_JINA_MAX", str(max(15, 3 * max(1, args.slots))))
    from tools.fresh_run import grounded_per_story   # v13.42.13: every call a story makes on that helper
    os.environ.setdefault("EVENT_INTELLIGENCE_CONSENSUS_SEARCHES",
                          str(min(1500, max(60, grounded_per_story() * max(1, args.slots) + 10))))   # v13.52: cap 500 -> 1500
    os.environ.setdefault("EVENT_INTELLIGENCE_VARIANT_VIEW", "1")
    # v13.49 (REQUIREMENTS.md R18): every model and search answer recorded (services/replay_cache.py), so the run can
    # be replayed later with no API call - the 14 Dec try_variants run was not, so only its winners could be replayed
    if os.getenv("EVENT_INTELLIGENCE_REPLAY", "").strip().casefold() != "mixed":   # v13.54: mixed records itself
        os.environ.setdefault("EVENT_INTELLIGENCE_RECORD", "1")
    try:   # v13.37.3 (review of fff55cb): without pypdf no filing is read, so legal stories cannot release
        import pypdf  # noqa: F401
    except ImportError:
        print("WARNING: pypdf is not installed (pip install -r requirements.txt). Court filings will not be read, "
              "legal stories will be marked degraded and their ideas cannot pass 'no primary authority'.")
    if args.topic:
        from services import nugget_eval
        topic_file = nugget_eval.load_topic(args.topic)
        args.blind = True
        args.as_of = args.as_of or str(topic_file.get("as_of") or "")
    if args.blind:
        os.environ["EVENT_INTELLIGENCE_BLIND"] = "1"
        if args.as_of:
            os.environ["EVENT_INTELLIGENCE_AS_OF"] = args.as_of
    from utils.logger import configure_logging
    configure_logging()
    from services import gemini_llm_service as gemini
    from services.research_orchestrator_service import ResearchOrchestratorService
    orchestrator = ResearchOrchestratorService()
    checkpoint = orchestrator._load_checkpoint(args.run_id)
    topic = checkpoint.get("topic") or "artificial intelligence"
    state = {"run_id": "STAGE-VARIANTS-" + checkpoint["run_id"], "topic": topic, "research_depth": "deep"}
    _, events, evidence, admitted_events, admitted_evidence, _ = orchestrator._restore_checkpoint(checkpoint, state)
    events = list(admitted_events or events)
    evidence = list(admitted_evidence or evidence)
    from services import blind_mode
    if blind_mode.on():   # v13.35: the saved run's own records pass the same blind filter
        dropped: dict = {}
        evidence = blind_mode.filter_rows(evidence, dropped)
        events = blind_mode.filter_rows(events, dropped)
        print(f"BLIND RUN: as of {blind_mode.as_of() or 'no date'}, {len(blind_mode.blocked_sites())} blocked sites; "
              f"removed {dropped.get('blocked_site', 0)} from blocked sites and {dropped.get('after_as_of', 0)} dated "
              f"after the as-of date; {dropped.get('undated_kept', 0)} undated records kept.")
    if args.flex:
        os.environ["EVENT_INTELLIGENCE_GEMINI_FLEX"] = "1"
    gemini.usage_snapshot(reset=True)
    gemini.reset_run_counters()   # v13.43
    gemini.set_call_budget(args.max_calls)
    log: dict = {"exploration": {"combinations": []}}
    try:
        combos = orchestrator._development_combinations(events, evidence, [], args.slots, topic=topic)[: args.slots]
        for combo in combos:
            print("\n" + "=" * 100 + "\nSTORY: " + " | ".join(combo["labels"]))
            candidates = orchestrator._exploration_candidates(
                combo=combo, topic=topic, events=events, evidence=evidence, graph_context={},
                constraints=[], blueprint={}, state=state, tried=[], tried_fingerprints=set(), log=log)
            entry = ((log.get("exploration") or {}).get("combinations") or [{}])[-1]
            if entry.get("blind"):
                print("BLIND:", entry["blind"])
            print("CONSENSUS:", entry.get("consensus"))
            print(f"Consensus claims: {entry.get('consensus_claims')}; primary records added: {entry.get('primary_records')}")
            for call in entry.get("lens_calls") or []:      # v13.26: one short generation call per lens
                print(f"  LENS {call.get('lens')}: {call.get('result')} ({call.get('prompt_characters')} prompt characters)")
            print(f"Inputs: {entry.get('computed_facts', 0)} computed facts, {entry.get('consensus_sources', 0)} consensus "
                  f"sources, {entry.get('past_cases', 0)} past cases")
            if entry.get("library_outside_view"):
                print("Outside view (case library):", entry["library_outside_view"])
            # v13.32.2: published analysis with readable text, and the story so far
            print(f"Published analysis with text: {entry.get('consensus_sources_with_text', 0)} of "
                  f"{entry.get('consensus_sources', 0)}")
            for item in entry.get("timeline") or []:
                print(f"  STORY SO FAR [{item.get('kind')}] {item.get('date')} {item.get('who')}: {item.get('what')} "
                      f"- {item.get('status')}{' as of ' + item['status_date'] if item.get('status_date') else ''}")
            # v13.33: what was read from the court documents, and the procedure rules attached
            filings = entry.get("filings") or {}
            print(f"Filings: {len(filings.get('read') or [])} document(s) read of {filings.get('candidates', 0)} found; "
                  f"{filings.get('items_kept', 0)} clause(s) kept, {filings.get('items_dropped_quote_not_found', 0)} "
                  f"dropped (quote not in the document)")
            for doc in filings.get("read") or []:
                print(f"  READ: {doc.get('title') or ''} {doc.get('url')} ({doc.get('characters')} characters, "
                      f"{doc.get('items')} clauses; via {doc.get('via') or 'direct'}, text from "
                      f"{doc.get('text_source') or 'pypdf'}{', archived ' + str(doc['snapshot'])[:8] if doc.get('snapshot') else ''})")
            for failed in filings.get("failed") or []:
                tried = "; ".join(f"{t.get('via')}: {t.get('reason')}" for t in failed.get("tried") or [])
                print(f"  NOT READ: {failed.get('url')} - {failed.get('reason')}" + (f" [{tried}]" if tried else ""))
            if "documentcloud" in filings:   # v13.38
                print(f"  DocumentCloud copies: {filings.get('documentcloud')}")
            if filings.get("url_context"):
                print(f"  Gemini URL context (unverified, not evidence): {filings.get('url_context')}")
            for clause in entry.get("filing_items") or []:
                print(f"  FILING: {clause}")
            # v13.39: the story type and its own primary documents (rule text, SEC filings, XBRL, model cards)
            primary = entry.get("primary_sources") or {}
            print(f"Story type: {entry.get('story_type') or 'unknown'}")
            if primary:
                print(f"Primary documents: {len(primary.get('read') or [])} read of {primary.get('documents_found', 0)} "
                      f"found; {primary.get('items_kept', 0)} item(s) kept, {primary.get('items_dropped_quote_not_found', 0)} "
                      f"dropped (quote not in the document); {primary.get('computed', 0)} computed by code; "
                      f"sources: {primary.get('sources') or {}}")
                for doc in primary.get("read") or []:
                    print(f"  READ: {doc.get('title') or ''} {doc.get('url')} ({doc.get('api')}, {doc.get('characters')} "
                          f"characters, {doc.get('items')} items; via {doc.get('via') or 'direct'})")
                for failed in primary.get("failed") or []:
                    print(f"  NOT READ: {failed.get('url') or failed.get('stage')} - {failed.get('reason')}")
            for item in entry.get("primary_items") or []:
                print(f"  PRIMARY: {item}")
            print("Procedure and doctrine entries:", entry.get("procedure") or "none")
            # v13.34: parallel cases, statute text, actor context, one reasoning step per clause
            for row in entry.get("parallel_rows") or []:
                print(f"  PARALLEL: {row.get('who')} | {row.get('court')} | {row.get('law')} | penalty {row.get('penalty')} "
                      f"| jury {row.get('jury')} | filed {row.get('filed')} | {row.get('status')}")
            for diff in (entry.get("legal_context") or {}).get("differences") or []:
                print(f"  DIFFERENCE: {diff}")
            for line in entry.get("statutes") or []:
                print(f"  STATUTE: {line}")
            for line in entry.get("actors") or []:
                print(f"  ACTOR: {line}")
            br = entry.get("base_rate_receipt") or {}   # v13.42
            if br:
                print(f"Base rates: {br.get('published', 0)} published, {br.get('computed', 0)} computed"
                      + (f"; failed {br.get('failed')}" if br.get("failed") else ""))
            for line in entry.get("base_rates") or []:
                print(f"  BASE RATE: {line}")
            gr = entry.get("gaps_receipt") or {}   # v13.41: gaps found by the probes
            if gr:
                print(f"Gap probes {gr.get('probes')}: {gr.get('kept', 0)} gap(s) kept; dropped {gr.get('dropped') or {}}")
            for g in entry.get("gaps") or []:
                print(f"  GAP [{g.get('probe')}] vs {g.get('consensus')}: {g.get('record_shows')} -> {g.get('consequence')}"
                      f" (for {g.get('named_party') or '?'}; settled by {g.get('settled_by') or '?'})")
            for f in entry.get("findings") or []:
                print(f"  CLAUSE FINDING [{f.get('evidence_id')}]{' (obvious)' if f.get('obvious') else ''}: "
                      f"{f.get('consequence')} - for {f.get('named_party') or '?'}; bites if {f.get('condition') or '?'}")
            for guess in entry.get("predictions") or []:   # v13.36: what fresh models say from the bare news
                print(f"  PREDICTABLE IDEA: {guess}")
            if (entry.get("legal_context") or {}).get("verified"):
                print("  PAGE CHECK:", json.dumps(entry["legal_context"]["verified"], ensure_ascii=False))
            for dropped in entry.get("variant_dropped") or []:
                score = (dropped.get("rubric") or {}).get("score")
                print(f"  DRAFT [{dropped.get('move')}] rubric {score} {dropped['problems']}: {dropped['insight']}")
            for item in candidates:
                meta = item.get("metadata") or {}
                text = item.get("insight") or item.get("text") or ""
                # v13.31.4: every field printed in full - judging truncated text led to guessed endings
                # (the rival view of 23 Nov was cut at 600 characters and filled in by hand).
                print(f"  WINNER ({len(text.split())} words):", text)
                # v13.42.14: labels that say what this idea was NOT checked on or built without
                if meta.get("variant_passed_on_with_problems"):   # v13.43: say a "winner" failed checks
                    print("    FAILED CHECKS (no idea in this story passed; this one failed fewest):",
                          meta["variant_passed_on_with_problems"])
                if meta.get("checks_not_run") or meta.get("inputs_not_read"):
                    print("    LABELS: checks not run", meta.get("checks_not_run") or [], "| inputs not read",
                          meta.get("inputs_not_read") or [])
                if item.get("analysis"):   # v13.32: the verified full write-up
                    print(f"    FULL ANALYSIS ({len(str(item['analysis']).split())} words, every sentence verified):")
                    print("      " + str(item["analysis"]).replace("\n\n", "\n      "))
                if item.get("forecast_card_text"):   # v13.33: the variant view card, averaged probability
                    print("    CARD:\n      " + str(item["forecast_card_text"]).replace("\n", "\n      "))
                print("    write-up:", json.dumps(meta.get("expansion"), ensure_ascii=False))
                print("    rubric:", json.dumps(meta.get("rubric")))
                print("    call:", json.dumps(item.get("forecast_contract") or meta.get("forecast_contract"), ensure_ascii=False))
                print("    lens:", item.get("analytical_lenses"), "| novelty:", json.dumps(meta.get("variant_novelty"), ensure_ascii=False))
                print("    pre-mortem:", json.dumps(meta.get("variant_premortem"), ensure_ascii=False))
                print("    predictability:", json.dumps(meta.get("predictability"), ensure_ascii=False))
                print("    variant perception:")
                print(json.dumps(item.get("variant_perception") or meta.get("variant_perception"), ensure_ascii=False, indent=6))
                print("    forecast diagnosticity:", json.dumps({k: v for k, v in (meta.get("variant_diagnosticity") or {}).items()
                                                              if k != "answers"}, ensure_ascii=False))
                try:    # v13.31.4: the full candidate kept on disk, so the text is never lost to a screen buffer
                    from datetime import datetime as _dt
                    out = Path(__file__).resolve().parent / "data" / "stage_candidates.jsonl"
                    with out.open("a", encoding="utf-8") as handle:
                        handle.write(json.dumps({"when": _dt.now().isoformat(timespec="seconds"),
                                                 "run_id": checkpoint["run_id"], "story": combo["labels"],
                                                 "topic": args.topic, "version": args.version,
                                                 "blind": blind_mode.receipt(), "candidate": item}, ensure_ascii=False, default=str) + "\n")
                except OSError as error:
                    print(f"    (candidate not saved: {error})")
            if not candidates:
                print("  No candidate survived (abstained for this story).")
    finally:
        used = gemini.calls_used()
        gemini.set_call_budget(None)
    # v13.31: the quality scorecard of this stage test, appended to data/stage_scores.csv for the trend
    # (python tools/quality_scorecard.py --stage).
    from services import quality_scorecard
    card = quality_scorecard.run_scorecard(log)
    print("\n" + "\n".join(quality_scorecard.lines(card)))
    try:   # v13.45 (owner requirements 1-5): every idea from every story in one ranked list, problems as labels
        from services import idea_list
        if idea_list.on():
            ideas = idea_list.build(log)
            idea_list.save(ideas, checkpoint.get("run_id", "") + "-try-variants")
            print("\n" + "\n".join(idea_list.lines(ideas)))
        for combo in (log.get("exploration") or {}).get("combinations") or []:   # v13.54
            qw = combo.get("question_writer") or {}
            if qw:
                print(f"QUESTIONS-FIRST WRITER - {(combo.get('developments') or [''])[0][:80]}: {qw.get('facts', 0)} facts "
                      f"({qw.get('facts_with_quote', 0)} with a checked quote), {qw.get('answerable', 0)} of "
                      f"{qw.get('questions', 0)} questions answerable, picked: "
                      + (", ".join(f"{p['name']} (closest published {p['closest']})" for p in qw.get("picked") or [])
                         or "none - " + str(qw.get("failed") or "fell back to the analytic moves")))
    except Exception as error:
        print(f"(idea list not built: {type(error).__name__})")
    from services import stage_contracts   # v13.37: a run with too many degraded stories is not comparable
    if stage_contracts.run_degraded([c.get("degraded") or [] for c in (log.get("exploration") or {}).get("combinations") or []]):
        print(f"RUN DEGRADED: more than {int(100 * stage_contracts.DEGRADED_RUN_SHARE)}% of stories had empty inputs - "
              "do not compare this run's scores with others.")
    if args.summary_json:   # v13.37: for tools/golden_set.py
        Path(args.summary_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.summary_json).write_text(json.dumps({"run_id": checkpoint["run_id"], "scorecard": card,
                                                       "combinations": (log.get("exploration") or {}).get("combinations") or []},
                                                      ensure_ascii=False, default=str), encoding="utf-8")
    try:
        import csv
        from datetime import datetime
        path = Path(__file__).resolve().parent / "data" / "stage_scores.csv"
        new = not path.exists()
        with path.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["when", "run_id", "candidates", "mean_rubric", "every_item",
                                                        "kept", "most_failed"])
            if new:
                writer.writeheader()
            writer.writerow({"when": datetime.now().strftime("%Y-%m-%d %H:%M"), "run_id": checkpoint["run_id"],
                             "candidates": card.get("candidates"), "mean_rubric": card.get("mean_rubric_score"),
                             "every_item": card.get("share_meeting_every_item"),
                             "kept": sum(int(c.get("variant_kept") or 0) for c in log["exploration"]["combinations"]),
                             "most_failed": json.dumps(card.get("most_failed_items"))})
    except OSError as error:
        print(f"(stage score not saved: {error})")
    try:   # v13.32: Groq prompt-cache use (cached tokens do not count toward the free limits)
        from services import outside_judge as _oj
        cached = {k.split(":", 1)[1]: v for k, v in _oj.stats().items() if k.startswith("cached_tokens:")}
        if cached:
            print("Groq cached prompt tokens:", cached)
    except Exception:
        pass
    try:   # v13.52 (R26): how many search questions really searched - on 25 Dec most did not, unnoticed
        from services import grounded_search as _gs
        if _gs.search_check_line():
            print(_gs.search_check_line())
    except Exception:
        pass
    print(f"\nGemini API attempts used by this test: {used} of at most {args.max_calls}")
    try:   # v13.43: what the test cost, per model, from the token counts and the listed prices
        from services import gemini_prices, grounded_search
        for line in gemini_prices.lines(gemini.usage_snapshot(), grounded_search.searches_this_month()):
            print(line)
        flex = gemini.flex_stats()
        if flex["served"] or flex["fell_back"]:
            print(f"Flex: {flex['served']} served at half price, {flex['fell_back']} fell back to Standard "
                  f"({flex['wait_seconds']:.0f} s waited){'; switched off after 3 in a row' if flex['off'] else ''}")
        print(f"Identical requests sent twice: {gemini.duplicate_requests()}")
    except Exception as error:
        print(f"(cost not computed: {type(error).__name__})")
    try:   # v13.42.14: the free judges' daily allowance (Groq, 200,000 tokens a day per model)
        from services import outside_judge
        today = outside_judge.usage_today()
        tokens = {m: n for m, n in today.items() if not m.endswith(outside_judge.REQUESTS_SUFFIX)}
        requests = {m[:-len(outside_judge.REQUESTS_SUFFIX)]: n for m, n in today.items()
                    if m.endswith(outside_judge.REQUESTS_SUFFIX)}
        if tokens:
            print("Groq tokens used today: " + ", ".join(f"{m} {n:,}" for m, n in sorted(tokens.items())))
        if requests:   # v13.46: the free plan's request cap per model per day
            print("Groq requests used today: " + ", ".join(f"{m} {n:,}" for m, n in sorted(requests.items())))
        left = outside_judge.requests_left()
        if left:
            print("Groq requests left today (Groq's own count): " + ", ".join(f"{m} {n:,}" for m, n in sorted(left.items())))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
