"""R21 - the enforcer's track record reaches the writer; R22 - past cases carry their outcome, what happened and how
long a pending one has been pending (REQUIREMENTS.md). Locked.

Owner, 25 Dec: take the best insight (6/10, Texas evaluator demand as a release bottleneck) to 7. It lacked the base
rate: Paxton's recent big-tech cases ended in payments plus product-design limits, and the FTC's 2023 demand to gate
Meta's launches on an assessor was still undecided 20 months later. The writer saw neither: no enforcer record
existed, and a pending past case printed "after ? days" with no holding.
"""
import inspect

import pytest

from services import analytic_moves, case_library, enforcer_record, legal_context, variant_view

PAXTON_ROWS = [
    (["Meta", "Texas biometric law (CUBI)", "2022-02-14", "settled", "$1.4 billion", "none", "2024-07-30"],
     [{"url": "https://texasattorneygeneral.gov/meta-biometric", "title": "OAG"}]),
    (["Google", "biometric and location privacy", "2022-01-24", "settled", "$1.375 billion", "none", "2025-05-09"],
     [{"url": "https://texasattorneygeneral.gov/google", "title": "OAG"}]),
    (["Meta", "DTPA, teen safety", "2023-10-24", "settled", "$1.05 billion guaranteed",
      "teens limited by default to two hours a day; blocked midnight to 6 a.m.", "2026-06-01"],
     [{"url": "https://texasattorneygeneral.gov/meta-teens", "title": "OAG"}]),
    (["TikTok", "SCOPE Act", "2024-10-03", "pending", "none", "none", "pending"],
     [{"url": "https://texasattorneygeneral.gov/tiktok", "title": "OAG"}]),
]


def test_r21_the_enforcer_is_found_in_the_story():
    assert enforcer_record.enforcer("Texas Attorney General Ken Paxton sued OpenAI in Collin County.") == \
        "Texas Attorney General Ken Paxton"
    assert enforcer_record.enforcer("Attorney General Ken Paxton filed a petition; Texas's attorney general said...") \
        .endswith("Attorney General Ken Paxton")
    assert enforcer_record.enforcer("California's attorney general sued OpenAI on 16 Nov.") == "California Attorney General"
    assert enforcer_record.enforcer("The Federal Trade Commission asked Meta to pause launches.") == "Federal Trade Commission"
    assert enforcer_record.enforcer("Nvidia beat estimates.") == ""


def test_r21_rows_are_counted_by_code_and_reach_the_block(monkeypatch):
    monkeypatch.setattr(legal_context, "_grounded_lines", lambda answer, prefix: PAXTON_ROWS)
    asked = []
    who, rows, receipt = enforcer_record.lookup("Texas Attorney General Ken Paxton sued OpenAI.",
                                                lambda p: asked.append(p) or {}, as_of="2026-12-25")
    assert len(asked) == 1 and "Texas Attorney General Ken Paxton" in asked[0]
    assert receipt["settled"] == 3 and receipt["pending"] == 1 and receipt["with_product_terms"] == 1
    assert receipt["with_launch_approval"] == 0 and receipt["median_days_to_outcome"] is not None
    text = enforcer_record.block(who, rows)
    assert "ENFORCER'S TRACK RECORD" in text and "COUNTED BY CODE: 3 of 3 resolved cases settled" in text
    assert "SMALL SAMPLE (3 resolved) - a weak base rate" in text      # fewer than 5: shown, but labelled weak
    assert all(r["evidence_id"].startswith("EVID-ENFORCER-") and r["source_url"] for r in enforcer_record.records(who, rows))


def test_r21_a_blind_run_never_sees_later_cases_or_outcomes(monkeypatch):
    monkeypatch.setattr(legal_context, "_grounded_lines", lambda answer, prefix: PAXTON_ROWS)
    _, rows, _ = enforcer_record.lookup("Texas Attorney General Ken Paxton", lambda p: {}, cutoff="2024-12-31")
    assert len(rows) == 4 and not any(r["filed"] > "2024-12-31" for r in rows)
    settled_later = [r for r in rows if r["defendant"] == "Google" or "teen" in r["law"]]
    assert all(r["outcome"] == "pending" and not r["money"] for r in settled_later)      # outcomes after the cutoff hidden
    _, rows, _ = enforcer_record.lookup("Texas Attorney General Ken Paxton", lambda p: {}, cutoff="2024-01-01")
    assert {r["defendant"] for r in rows} == {"Meta", "Google"}                           # TikTok filed later


def test_r21_the_writer_sees_it_and_it_is_wired_and_budgeted(monkeypatch):
    view = {"labels": ["Texas sues OpenAI; petition asks the court to appoint an evaluator"],
            "claims": [{"claim": "Texas filed a petition", "source": "news"}],
            "enforcer_block": "ENFORCER'S TRACK RECORD - how Texas Attorney General Ken Paxton's cases ended"}
    assert "ENFORCER'S TRACK RECORD" in variant_view.move_instruction(view, "first_ruling")
    from services import story_inputs
    src = inspect.getsource(story_inputs)
    assert "enforcer_record.lookup(own_text, answer, as_of, cutoff)" in src and 'view["enforcer_block"]' in src
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    before = S.grounded_per_story()
    monkeypatch.setattr(enforcer_record, "MAX_LOOKUPS", enforcer_record.MAX_LOOKUPS + 3)
    from services import grounded_search   # v13.52 (R26): each lookup may be asked twice (search-first retry)
    assert S.grounded_per_story() == before + 3 * (1 + (grounded_search.RETRY_CALLS if grounded_search.search_retry_on() else 0))
    from tools import fresh_run
    monkeypatch.setattr(enforcer_record, "MAX_LOOKUPS", 1)
    worst1 = fresh_run.per_story_new_calls()["lawsuit"][1]
    monkeypatch.setattr(enforcer_record, "MAX_LOOKUPS", 4)
    # and so does the cost estimate: each lookup, plus its possible second no-search pass (v13.51 bug check)
    # v13.52 (R26): + its possible search-first retry
    assert fresh_run.per_story_new_calls()["lawsuit"][1] == worst1 + 3 * (2 + (grounded_search.RETRY_CALLS if grounded_search.search_retry_on() else 0))


TEXAS = "Texas sues OpenAI; a court-approved evaluator must approve new models before release"


def _monitor_case(n):
    return {"case_id": f"CASE-MONITOR-{n}", "name": f"Compliance monitor case {n}", "approved": True,
            "legal_theory": "court-appointed monitor independent evaluator remedy", "story_type": "lawsuit",
            "mechanism_tags": ["compliance-monitor", "independent-evaluator", "court-appointed-monitor", "remedy"],
            "key_holding": "a court approved independent evaluator monitors compliance before release of reports"}


def test_r22_the_same_remedy_precedent_always_reaches_the_writer():
    # 25 Dec, the owner's laptop: with 21 library cases the FTC launch-pause precedent ranked 6th for the Texas story
    seed = case_library.load(case_library.REMEDY_SEED)
    library = [_monitor_case(n) for n in range(6)] + seed
    cases = case_library.retrieve(TEXAS, cases=library, embed=None)
    assert "CASE-FTC-META-2023-PAUSE" in [c["case_id"] for c in cases] and len(cases) <= 3
    low = lambda story, descriptions: [0.9] * 6 + [0.1] * (len(descriptions) - 6)   # embeddings rank it last
    cases = case_library.retrieve(TEXAS, cases=library, embed=low)
    assert "CASE-FTC-META-2023-PAUSE" in [c["case_id"] for c in cases]


def test_r22_past_cases_carry_outcome_holding_and_pending_time_into_the_prompt():
    cases = case_library.load(case_library.REMEDY_SEED)        # the seed file only: no dependence on local data
    meta = next(c for c in cases if c["case_id"] == "CASE-FTC-META-2023-PAUSE")
    text = analytic_moves.cases_block([meta], "2026-12-25")
    assert "still pending after 1332 days (since 2023-05-03)" in text
    assert "what happened: The FTC proposed" in text and "how it differs:" in text
    view = {"labels": ["Texas sues OpenAI"], "claims": [{"claim": "Texas filed", "source": "news"}], "cases": cases}
    assert "still pending after" in variant_view.move_instruction(view, "first_ruling")
