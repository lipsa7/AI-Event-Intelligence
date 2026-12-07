"""v13.42.7 (bug check of 7 Dec): failures are reported, not hidden as empty results."""
import importlib
import json
import sys


def test_poller_reports_a_feed_whose_every_source_fails(monkeypatch):
    sys.path.insert(0, ".")
    poller = importlib.import_module("tools.early_poller")

    def down(url, *a, **k):
        raise ConnectionError("unreachable")
    monkeypatch.setattr(poller, "_text", down)
    monkeypatch.setattr(poller.time, "sleep", lambda s: None)
    poller._FAILED.clear()
    try:
        poller.rss({"a": "https://x/1", "b": "https://x/2"}, "arxiv", 0)
        raise AssertionError("should have raised")
    except RuntimeError as error:
        assert "all 2 sources failed" in str(error)


def test_poller_shows_a_partial_failure_beside_the_count(monkeypatch):
    poller = importlib.import_module("tools.early_poller")
    feed = "<rss><channel><item><title>AI rule</title><link>https://x/item</link></item></channel></rss>"

    def half(url, *a, **k):
        if url.endswith("/2"):
            raise ConnectionError("unreachable")
        return feed
    monkeypatch.setattr(poller, "_text", half)
    monkeypatch.setattr(poller.time, "sleep", lambda s: None)
    poller._FAILED.clear()
    items = poller.rss({"a": "https://x/1", "b": "https://x/2"}, "cma", 0)
    assert len(items) == 1 and len(poller._FAILED["cma"]) == 1


def test_one_bad_library_case_no_longer_drops_the_others(monkeypatch):
    from services import case_library, precedent_table
    good = {"case_id": "a", "outcome": "settled", "outcome_date": "2024-01-01", "time_measured_from": "2023-01-01"}
    bad = {"case_id": "b", "mechanism_tags": 5}   # " ".join(5) raises
    monkeypatch.setattr(case_library, "load", lambda *a, **k: [bad, good])
    out = [r for r in precedent_table.rows() if r.get("case_id") in {"a", "b"}]
    assert [r["case_id"] for r in out] == ["a"] and precedent_table.SKIPPED["malformed_case"] == 1


def test_both_price_sources_failing_is_reported(monkeypatch):
    from services import capacity_check, price_history, primary_sources

    def down(*a, **k):
        raise ConnectionError("unreachable")
    monkeypatch.setattr(primary_sources, "_get_json", down)
    monkeypatch.setattr(capacity_check, "_download", down)
    try:
        price_history.records("launch", "OpenAI cuts API prices", {}, "")
        raise AssertionError("should have raised")
    except RuntimeError as error:
        assert "prices:" in str(error) and "releases:" in str(error)


def test_one_failing_company_does_not_end_the_edgar_pass(monkeypatch):
    poller = importlib.import_module("tools.early_poller")
    from services import primary_sources
    monkeypatch.setattr(primary_sources, "sec_headers", lambda: {"User-Agent": "a b@c.d"})
    monkeypatch.setattr(primary_sources, "_get_json", lambda *a, **k: {"0": {"cik_str": 1, "ticker": "NVDA", "title": "X"},
                                                                      "1": {"cik_str": 2, "ticker": "AMD", "title": "Y"}})
    monkeypatch.setattr(poller, "WATCH", ())
    monkeypatch.setattr(poller.time, "sleep", lambda s: None)
    ok = {"name": "AMD", "filings": {"recent": {"form": ["8-K"], "accessionNumber": ["0000002-26-1"],
                                                 "filingDate": ["2026-12-07"]}}}

    def text(url, headers=None):
        if "CIK0000000001" in url:
            raise ConnectionError("unreachable")
        return json.dumps(ok)
    monkeypatch.setattr(poller, "_text", text)
    poller._FAILED.clear()
    got = poller.edgar()
    assert [g["id"] for g in got] == ["0000002-26-1"] and len(poller._FAILED["edgar"]) == 1


def test_skipped_library_cases_reach_the_base_rate_receipt(monkeypatch):
    from services import case_library, story_base_rates
    monkeypatch.setattr(case_library, "load", lambda *a, **k: [{"case_id": "b", "mechanism_tags": 5}])
    got = story_base_rates.build("lawsuit", ["a state sues over chatbot design"], {}, [], as_of="")
    assert got["receipt"]["precedent_cases_skipped"] == {"malformed_case": 1}
