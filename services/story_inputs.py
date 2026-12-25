"""The inputs that make a story's analysis expert-grade, built per story (v13.37: moved out of
research_orchestrator_service._consensus_view, unchanged - the first step of splitting that 19,000-line file,
research report of 6 Dec, section 1e: extract one stage at a time behind its own interface, checked by tests).

v13.33 filings and the procedure sheet, v13.34 parallel cases, statute text, actor context and clause findings,
v13.36 the page check of grounded lines, v13.37 statute version by the story's date and schema-enforced answers.
Returns the records to add to the story's evidence; fills `view` with the blocks the writer reads.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Mapping, Sequence

logger = logging.getLogger("event_intelligence.services.research_orchestrator_service")


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def build(orch: Any, labels: Sequence[str], rows: Sequence[Any], analysis: Sequence[Any], view: dict) -> list[dict[str, Any]]:
    from services import variant_view
    # v13.33 (expert comparison of 6 Dec): the court documents themselves, read clause by clause, and the
    # procedure sheet - who decides, by what test, what can happen next (services/filings.py,
    # services/procedure_sheet.py). Both are added to the evidence so insights can cite them.
    extra_records: list[dict[str, Any]] = []
    story_words = " ".join(list(labels) + [_clean(_as_mapping(r).get("text"))[:600] for r in rows[:20]])
    try:
        from services import filings
        if filings.on():
            helper = orch._grounded_helper()
            got = filings.build(list(labels), rows, analysis,
                                ask=lambda p: orch._ask_briefing_model(p, schema=filings.SCHEMA),
                                answer=getattr(helper, "answer", None) if helper else None,
                                # v13.38: scanned PDFs read by Gemini; Gemini URL context as the last resort
                                transcribe=getattr(helper, "read_pdf", None) if helper else None,
                                url_reader=getattr(helper, "url_context", None) if helper else None)
            view["filings"] = got["records"][: orch.FILING_RECORDS_MAX]
            view["filings_block"] = filings.prompt_block(view["filings"])
            view["filings_receipt"] = got["receipt"]
            view["filings_unverified_block"] = got.get("unverified_block", "")
            extra_records += view["filings"]
            logger.info("filings=%s", json.dumps({"developments": list(labels)[:2], "receipt": got["receipt"]},
                                                 ensure_ascii=False))
    except Exception as error:
        logger.info("filings failed: %s", type(error).__name__)
    # v13.39 (research report of 7 Dec): regulation, merger, export, launch and earnings stories read their own
    # primary document (services/primary_sources.py) and get prior cases of the same kind.
    try:
        from services import story_types
        view["story_type"] = story_types.classify({"labels": " ".join(labels), "consensus": view.get("consensus"),
                                                   "claims": list(view.get("claims") or [])
                                                   + [_clean(_as_mapping(r).get("text"))[:300] for r in rows[:12]]})
        from services import variant_view
        if variant_view.is_legal_story(view):   # v13.39.2: a legal story is checked as a lawsuit
            view["story_type"] = "lawsuit"
    except Exception as error:
        view["story_type"] = "other"
        logger.info("story type failed: %s", type(error).__name__)
    if view["story_type"] not in {"lawsuit", "other"}:
        try:
            from services import primary_sources
            if primary_sources.on():
                got = primary_sources.build(view["story_type"], list(labels), rows, list(view.get("story_names") or []),
                                            ask=lambda p: orch._ask_briefing_model(p, schema=primary_sources.SCHEMA))
                view["primary"] = got["records"][: orch.FILING_RECORDS_MAX * 2]
                view["primary_block"] = got["block"]
                view["primary_receipt"] = got["receipt"]
                extra_records += view["primary"]
                logger.info("primary_sources=%s", json.dumps({"developments": list(labels)[:2], "receipt": got["receipt"]},
                                                             ensure_ascii=False, default=str))
        except Exception as error:
            logger.info("primary sources failed: %s", type(error).__name__)
        try:
            from services import legal_context
            helper = orch._grounded_helper()
            if legal_context.on() and helper and hasattr(helper, "answer"):
                prior = legal_context.precedents(view["story_type"], list(labels), helper.answer)
                from services import source_verify
                if source_verify.on() and prior:
                    prior, check = source_verify.verify_records(prior)
                    view["precedent_check"] = {k: v for k, v in check.items() if k != "context_only"}
                view["precedents"] = prior
                view["precedent_block"] = legal_context.precedent_block(prior)
                extra_records += prior
        except Exception as error:
            logger.info("precedents failed: %s", type(error).__name__)
    try:   # v13.42: base rates and durations (research report of 7 Dec, "Data Sources ...")
        from services import story_base_rates
        if story_base_rates.on():
            got = story_base_rates.build(view.get("story_type") or "other", list(labels), view, rows)
            view["base_rates"] = got["records"]
            view["base_rate_block"] = got["block"]
            view["base_rate_receipt"] = got["receipt"]
            extra_records += got["records"]
            logger.info("base_rates=%s", json.dumps({"developments": list(labels)[:2], "receipt": got["receipt"]},
                                                    ensure_ascii=False, default=str))
    except Exception as error:
        logger.info("base rates failed: %s", type(error).__name__)
    try:   # v13.39.1: flag self-reported, model-estimated, second-hand or interested sources for the writer
        from services import source_tiers
        view["source_caveat_block"] = source_tiers.caveat_block(list(rows) + list(extra_records))
    except Exception as error:
        logger.info("source caveats failed: %s", type(error).__name__)
    try:
        from services import procedure_sheet
        # v13.47.1 (14 Dec log: the California story got Texas's temporary-injunction rule): the sheet is matched
        # against the story's OWN records and filings, not the kept context articles from other stories
        own_ids = getattr(orch, "_story_own_ids", None) or set()
        sheet_words = " ".join(list(labels) + [_clean(_as_mapping(r).get("text"))[:600] for r in rows
                                               if _clean(_as_mapping(r).get("evidence_id")) in own_ids][:20]) \
            if own_ids else story_words
        sheet = procedure_sheet.build(sheet_words + " " + " ".join(_clean(r.get("text")) for r in extra_records))
        view["procedure"] = sheet["records"]
        view["procedure_block"] = sheet["block"]
        extra_records += sheet["records"]
        logger.info("procedure_sheet=%s", json.dumps(sheet["receipt"], ensure_ascii=False))
    except Exception as error:
        logger.info("procedure sheet failed: %s", type(error).__name__)
    # v13.34 (expert comparison of 6 Dec): parallel cases side by side, the statute text the filings rely on,
    # and who is acting and why (services/legal_context.py) - sourced context added to the evidence; then one
    # reasoning step per clause of the filings (services/clause_findings.py) - analysis for the writer only.
    try:
        from services import legal_context
        if legal_context.on():
            helper = orch._grounded_helper()
            own_ids = getattr(orch, "_story_own_ids", None) or set()
            own_words = " ".join(list(labels) + [_clean(_as_mapping(r).get("text"))[:600] for r in rows
                                                 if _clean(_as_mapping(r).get("evidence_id")) in own_ids][:20]) \
                if own_ids else story_words
            ctx = legal_context.build(list(labels), view.get("story_names") or [],
                                      [_clean(r.get("text")) for r in view.get("filings") or []], own_words,
                                      getattr(helper, "answer", None) if helper else None,
                                      legal=variant_view.is_legal_story(view),
                                      as_of=max((_clean(_as_mapping(r).get("published_at"))[:10] for r in rows
                                                 if _clean(_as_mapping(r).get("published_at"))[:4].isdigit()), default=""))
            from services import source_verify   # v13.36: only lines the opened page supports
            if source_verify.on():
                ctx = legal_context.verified(ctx, source_verify.verify_records)
            view["parallel"], view["statutes"], view["actors"] = ctx["parallel"], ctx["statutes"], ctx["actors"]
            view["parallel_rows"] = ctx.get("parallel_rows") or []
            view.update(ctx["blocks"])
            view["legal_context_receipt"] = ctx["receipt"]
            extra_records += ctx["parallel"] + ctx["statutes"] + ctx["actors"]
            logger.info("legal_context=%s", json.dumps({"developments": list(labels)[:2], "receipt": ctx["receipt"]},
                                                       ensure_ascii=False))
    except Exception as error:
        logger.info("legal context failed: %s", type(error).__name__)
    # v13.44 (insight report of 14 Dec, mechanisms 2 and 3): who else asked a court for this remedy, and whether
    # every law and ruling involved still stands - both added to the evidence as records with their sources.
    try:
        from services import authority_status, remedy_tracker
        helper = orch._grounded_helper()
        answer = getattr(helper, "answer", None) if helper else None
        own_ids = getattr(orch, "_story_own_ids", None) or set()
        own_text = " ".join(list(labels) + [_clean(_as_mapping(r).get("text"))[:800] for r in rows
                                            if not own_ids or _clean(_as_mapping(r).get("evidence_id")) in own_ids][:20]
                            + [_clean(r.get("text"))[:4000] for r in view.get("filings") or []])
        from services import blind_mode as _blind
        cutoff = (_blind.as_of() or "")[:10] if _blind.on() else ""
        # v13.44 bug check: status is asked as of TODAY (or the blind as-of date), not the newest record's date -
        # a rerun of a saved run would otherwise ask how things stood weeks ago
        as_of = cutoff or _blind.now().strftime("%Y-%m-%d")
        # v13.44 bug check: only legal stories get related cases - any OpenAI story (a launch, a funding round)
        # matched the defendant and got the lawsuits added to its evidence
        if remedy_tracker.on() and variant_view.is_legal_story(view):
            # v13.46: the hand-checked seed rows plus the related cases FOUND in this run by the parallel-case
            # search, so any story gets a tracker, not only the ones typed into config/remedy_clusters.json
            names = list(view.get("story_names") or [])
            found = remedy_tracker.from_parallel(view.get("parallel_rows") or [], own_text, as_of,
                                                 defendant=names[0] if names else "")
            remedy_rows = remedy_tracker.merge(remedy_tracker.match(own_text), found)
            if cutoff:   # a blind run never sees a case filed, or a stage reported, after its as-of date
                remedy_rows = [r if _clean(r.get("stage_as_of"))[:10] <= cutoff else
                               dict(r, stage=f"stage after filing not known as of {cutoff}", stage_as_of=cutoff)
                               for r in remedy_rows if _clean(r.get("filed"))[:10] <= cutoff]
            if remedy_rows:
                view["remedy_rows"] = remedy_rows
                view["remedy_block"] = remedy_tracker.block(remedy_rows)
                extra_records += remedy_tracker.records(remedy_rows)
                looked, receipt = remedy_tracker.status_lookups(remedy_rows, answer, as_of)
                extra_records += looked
                view["remedy_receipt"] = dict(receipt, rows=len(remedy_rows),
                                              same_remedy=sum(1 for r in remedy_rows if r.get("same_remedy")))
                logger.info("remedy_tracker=%s", json.dumps(view["remedy_receipt"], ensure_ascii=False))
        # v13.50 (REQUIREMENTS.md R21): how this enforcer's past cases against large companies ended - the base
        # rate an expert starts from (services/enforcer_record.py); one grounded call, legal stories only
        from services import enforcer_record
        if enforcer_record.on() and variant_view.is_legal_story(view):
            who, enforcer_rows, receipt = enforcer_record.lookup(own_text, answer, as_of, cutoff)
            if enforcer_rows:
                view["enforcer_rows"] = enforcer_rows
                view["enforcer_block"] = enforcer_record.block(who, enforcer_rows)
                extra_records += enforcer_record.records(who, enforcer_rows)
            view["enforcer_receipt"] = receipt
            logger.info("enforcer_record=%s", json.dumps(receipt, ensure_ascii=False, default=str))
        try:   # v13.52 (R26): how many search questions so far came back with sources
            from services import grounded_search as _gs
            logger.info("search_check=%s", json.dumps(_gs.ANSWER_STATS))
        except Exception:
            pass
        if authority_status.on() and variant_view.is_legal_story(view):
            auths = [a for a in authority_status.mentioned(own_text)
                     if not cutoff or _clean(a.get("as_of"))[:10] <= cutoff]
            extra_records += authority_status.seed_records(auths)
            seeded = " ".join(_clean(a.get("authority")) for a in auths).casefold()
            cites = [c for c in (_as_mapping(view.get("legal_context_receipt")).get("statutes_cited") or [])
                     if _clean(c).casefold() not in seeded]
            # v13.46: plus the court rulings the story's records and procedure entries rely on
            cites += [c for c in authority_status.rulings_cited(   # rulings the rules lean on first, then the news
                [_clean(r.get("text")) for r in view.get("procedure") or []] + [own_text])
                if _clean(c).casefold() not in seeded and c not in cites]
            recs, unsettled, receipt = authority_status.lookups(cites, answer, as_of)
            extra_records += recs
            view["authorities"] = auths + unsettled
            view["authority_block"] = authority_status.block(view["authorities"])
            view["authority_receipt"] = dict(receipt, seeded=len(auths))
            logger.info("authority_status=%s", json.dumps(view["authority_receipt"], ensure_ascii=False))
    except Exception as error:
        logger.info("remedy tracker / authority status failed: %s", type(error).__name__)
    if view.get("filings_unverified_block"):   # v13.38: after legal context, which sets unverified_block
        view["unverified_block"] = "\n\n".join(b for b in (view.get("unverified_block"), view["filings_unverified_block"]) if b)
    try:
        from services import clause_findings
        clauses = list(view.get("filings") or []) + list(view.get("primary") or [])   # v13.39.1: every type
        if clause_findings.on() and clauses:
            context_lines = [f"[{_clean(r.get('evidence_id'))}] {_clean(r.get('text'))[:240]}"
                             for r in (rows[:6] + list(view.get("parallel") or [])[:3] + list(view.get("actors") or [])[:2])
                             if isinstance(r, Mapping)]
            worked = clause_findings.run(clauses, list(labels),
                                         lambda p: orch._ask_briefing_model(p, schema=clause_findings.SCHEMA),
                                         context_lines)
            view["findings"] = worked["findings"]
            view["findings_block"] = worked["block"]
            view["findings_receipt"] = worked["receipt"]
            logger.info("clause_findings=%s", json.dumps(worked["receipt"], ensure_ascii=False))
    except Exception as error:
        logger.info("clause findings failed: %s", type(error).__name__)
    return extra_records
