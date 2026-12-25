"""
Shared pytest configuration.

The project uses normal package imports:

    from services...
    from models...
    from agents...
    from utils...

No service modules are imported or aliased here.

Tests should import the actual package contract they exercise.
"""

from __future__ import annotations

import sys

from pathlib import Path


PROJECT_ROOT = (
    Path(__file__)
    .resolve()
    .parents[1]
)


if (
    str(PROJECT_ROOT)
    not in sys.path
):
    sys.path.insert(
        0,
        str(PROJECT_ROOT),
    )

import pytest


@pytest.fixture(autouse=True)
def _no_paid_exa_calls_in_tests(monkeypatch, tmp_path):
    """v13.4: tests never call Exa (paid) or touch the real monthly counter, even with EXA_API_KEY in
    .env. Tests of the Exa code turn it back on with a fake transport."""
    monkeypatch.setenv("EXA_FALLBACK", "0")
    try:
        from services import exa_contents
        monkeypatch.setattr(exa_contents, "USAGE_FILE", tmp_path / "exa_usage.json")
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _no_earlier_reports_in_tests(monkeypatch):
    """v13.12: the owner's saved reports never change test results; tests of the earlier-insight
    check supply their own."""
    try:
        from services import earlier_insights
        monkeypatch.setattr(earlier_insights, "load", lambda topic="", data_dir=None: [])
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _no_alternate_google_search_in_tests():
    """v13.17: no test may reach the run's Google search helper left registered by another test."""
    yield
    try:
        from services import source_fetch_service
        source_fetch_service.set_google_searcher(None)
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _no_editor_bar_judge_in_tests(monkeypatch):
    """v13.22: the editor's-bar judge (services/par_check.py) needs a model; tests of the release loop
    that predate it run without it. tests/test_v13_22_par_check.py turns it on with a fake judge."""
    monkeypatch.setenv("EVENT_INTELLIGENCE_PAR_CHECK", "0")


@pytest.fixture(autouse=True)
def _no_variant_view_in_tests(monkeypatch):
    """v13.23: the consensus call and tournament need a model; older exploration tests run without them.
    tests/test_v13_23_variant_view.py turns them on with fake answers."""
    monkeypatch.setenv("EVENT_INTELLIGENCE_VARIANT_VIEW", "0")
    # v13.29: the variant-perception, diagnosticity and load-bearing-number checks need fields and judges the
    # older fixtures do not have; tests/test_v13_29_variant_perception.py turns them on.
    monkeypatch.setenv("EVENT_INTELLIGENCE_VARIANT_PERCEPTION", "0")
    # v13.30: no embedding calls to a local Ollama from tests; tests that need them use a fake service.
    monkeypatch.setenv("EVENT_INTELLIGENCE_SEMANTIC_NOVELTY", "0")
    # v13.31: older lens tests expect the four lenses; tests/test_v13_31_*.py turn the analytic moves on.
    monkeypatch.setenv("EVENT_INTELLIGENCE_ANALYTIC_MOVES", "0")
    # v13.32: the analyst checks (analogy table, legal chain, forecast probability), the full write-up, novelty
    # against news paragraphs and random angles need fields and calls the older fixtures do not have;
    # tests/test_v13_32_analyst.py turns them on.
    monkeypatch.setenv("EVENT_INTELLIGENCE_ANALYST_CHECKS", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_EXPANSION", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_STORY_TIMELINE", "0")   # v13.32.2: no grounded timeline calls in older tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_NOVELTY_VS_NEWS", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_FILINGS", "0")         # v13.33: no document downloads in older tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_FORECAST_CARD", "0")   # v13.33: no forecast samples in older tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_LEGAL_CONTEXT", "0")   # v13.34: no grounded context calls in older tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_CLAUSE_FINDINGS", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_GAP_PROBES", "0")          # v13.41: no probe calls in older tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_BASE_RATES", "0")         # v13.42: no base-rate downloads in older tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_LEARNED_MOVES", "0")   # v13.35: the owner's learned moves never change tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_BLIND", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_PREDICTABILITY", "0")    # v13.36: no prediction calls in older tests
    # v13.44: no related-case / authority lookups, no evolution rewrite, and no resolution-source check in older
    # tests (their fixtures predate the field); tests/test_v13_44_inputs.py turns them on
    monkeypatch.setenv("EVENT_INTELLIGENCE_REMEDY_TRACKER", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_AUTHORITY_STATUS", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_EVOLVE", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_RESOLUTION_CHECK", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_QUALITY_RANK", "0")   # v13.47: older tests assert the old per-story selection
    monkeypatch.setenv("EVENT_INTELLIGENCE_CHECKLIST", "0")      # v13.49: no outside-judge checklist calls in older tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_CHECKLIST_CALIBRATION", "/nonexistent/checklist_calibration.json")
    monkeypatch.setenv("EVENT_INTELLIGENCE_VERIFY_GROUNDED", "0")   # v13.36: no page fetches in older tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_MARKET_PRIOR", "0")      # v13.36: no market searches in older tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_FETCH_FALLBACKS", "")     # v13.38: no Wayback or Jina calls in tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_DOCUMENTCLOUD", "0")      # v13.38: no DocumentCloud searches in tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_PRIMARY_SOURCES", "0")    # v13.39: no Federal Register, EDGAR, arXiv calls
    monkeypatch.setenv("EVENT_INTELLIGENCE_TYPE_CHECKS", "0")        # v13.39: per-type proof checks off in older tests
    monkeypatch.setenv("EVENT_INTELLIGENCE_PRIMARY_ALL_TYPES", "0")  # v13.39: primary-document rule for lawsuits only
    monkeypatch.setenv("EVENT_INTELLIGENCE_KALSHI", "0")            # v13.37
    monkeypatch.setenv("EVENT_INTELLIGENCE_VERIFY_JUDGE", "0")      # v13.37: no support judge on fetched pages
    monkeypatch.setenv("EVENT_INTELLIGENCE_TWO_STEP", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_SOURCE_TIERS", "0")       # v13.37: older fixtures have no primary records
    monkeypatch.setenv("EVENT_INTELLIGENCE_CONTRACTS", "0")          # v13.37: older fixtures' dates predate the horizon
    monkeypatch.setenv("EVENT_INTELLIGENCE_NUMBER_PROVENANCE", "0")
    monkeypatch.setenv("EVENT_INTELLIGENCE_RANDOM_CONSTRAINTS", "0")
    from services import semantic_novelty
    semantic_novelty.reset()


@pytest.fixture(autouse=True)
def _no_outside_judge_in_tests(monkeypatch):
    """v13.24: never call a local Ollama from tests; tests that need the outside judge use fakes."""
    from services import outside_judge
    monkeypatch.setenv("OUTSIDE_JUDGE_PROVIDER", "ollama")   # v13.29: never call Groq from tests
    outside_judge.reset()
    real = outside_judge._installed
    monkeypatch.setattr(outside_judge, "_installed", lambda get=None: real(get) if get is not None else
                        list(outside_judge._CACHE.get("models") or []))
    yield
    outside_judge.reset()


@pytest.fixture(autouse=True)
def _enforcer_cache_in_tmp(monkeypatch, tmp_path):
    """v13.51: the enforcer's saved cases (services/enforcer_record.py) go to a fresh folder per test, never to
    data/ and never shared between tests."""
    monkeypatch.setenv("EVENT_INTELLIGENCE_ENFORCER_CACHE", str(tmp_path / "enforcer_records.json"))
