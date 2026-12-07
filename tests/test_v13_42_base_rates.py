"""v13.42: base rates, durations, precedent table, Entity List history, capacity, prices, early poller."""
import json

import pytest

from services import (capacity_check, entity_list_history, forecast_card, gap_probes, precedent_table, price_history,
                      source_tiers, story_base_rates)


@pytest.fixture(autouse=True)
def _on(monkeypatch, tmp_path):
    monkeypatch.setenv("EVENT_INTELLIGENCE_BASE_RATES", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_FILING_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(precedent_table, "CSV_PATH", tmp_path / "precedent_cases.csv")


def test_published_rates_match_type_and_words_and_respect_as_of():
    recs = story_base_rates.published("merger", "Google acquisition faces an HSR second request")
    ids = [r["base_rate"]["id"] for r in recs]
    assert "HSR-FY2024-SECOND-REQUEST" in ids and "FY2024" in recs[0]["text"] and "Source:" in recs[0]["text"]
    early = story_base_rates.published("merger", "early termination of the HSR waiting period")
    assert any("suspended from 2021" in r["text"] for r in early)   # regime warning
    assert story_base_rates.published("merger", "HSR second request", as_of="2025-01-01") == []   # not yet public
    assert story_base_rates.published("launch", "HSR second request") == []


def test_summary_needs_five_cases():
    assert "too few cases" in story_base_rates.summary([10, 20, 30])
    assert story_base_rates.summary([100, 200, 300, 400, 500]).startswith("median 300 days (range 100-500), N = 5")


def test_rule_durations_join_proposals_and_finals_by_rin():
    def get_json(url, *a, **k):
        if "PRORULE" in url:
            return {"results": [{"regulation_id_numbers": [f"0694-A{i}"], "publication_date": "2020-01-01"} for i in range(6)]}
        return {"results": [{"regulation_id_numbers": [f"0694-A{i}"], "publication_date": f"2021-0{i + 1}-01"} for i in range(6)]}
    got = story_base_rates.rule_durations("industry-and-security-bureau", "2026-12-01", get_json)
    assert len(set(got["days"])) == 6 and got["summary"].startswith("median")
    rec = story_base_rates.duration_record(got)
    assert rec["evidence_id"].startswith("EVID-BASERATE-FRDUR-") and "same RIN" in rec["text"]


def test_oira_reviews_parse_and_pending_rule_is_reported():
    xml = ("<OIRA_DATA><REGACT><AGENCY_CODE>0694</AGENCY_CODE><RIN>0694-AJ12</RIN><TITLE>Export rule</TITLE>"
           "<STAGE>Final Rule</STAGE><DATE_RECEIVED>2026-10-01</DATE_RECEIVED></REGACT></OIRA_DATA>")
    done = ("<OIRA_DATA>" + "".join(f"<REGACT><AGENCY>Commerce BIS</AGENCY><RIN>0694-B{i}</RIN><TITLE>t</TITLE>"
                                     f"<DATE_RECEIVED>2026-01-0{i + 1}</DATE_RECEIVED><DATE_COMPLETED>2026-03-0{i + 1}"
                                     "</DATE_COMPLETED></REGACT>" for i in range(5)) + "</OIRA_DATA>")
    reviews = story_base_rates.oira_reviews(xml)
    assert reviews[0]["rin"] == "0694-AJ12" and reviews[0]["received"] == "2026-10-01"
    recs = story_base_rates.oira_records(["0694-AJ12"], "commerce", "", lambda url: xml if "UNDER" in url else done,
                                         get_bytes=None)
    text = " ".join(r["text"] for r in recs)
    assert "under OIRA review now" in text and "median" in text


def test_blind_runs_skip_todays_oira_list():
    recs = story_base_rates.oira_records(["X"], "", "2025-01-01", lambda url: "<A/>", get_bytes=None)
    assert all("under OIRA review now" not in r["text"] for r in recs)


def test_precedent_table_counts_outcomes_and_needs_five(tmp_path):
    rows = [{"case_id": f"C{i}", "story_type": "lawsuit", "structure": "state attorney general deceptive design youth",
             "filed_date": "2023-01-01", "resolved_date": f"2024-0{i + 1}-01",
             "outcome": "settled" if i < 4 else "dismissed", "outcome_class": "settled" if i < 4 else "dismissed",
             "source_url": "https://x", "docket_url": "", "actor": "", "forum": "", "notes": f"case {i}"} for i in range(5)]
    import csv
    with precedent_table.CSV_PATH.open("w", encoding="utf-8", newline="") as h:
        w = csv.DictWriter(h, fieldnames=list(precedent_table.COLUMNS))
        w.writeheader()
        for r in rows:
            w.writerow(r)
    recs = precedent_table.records("lawsuit", "Attorney general sues over deceptive design harming youth")
    text = recs[0]["text"]
    assert "4 of 5 settled" in text and "1 of 5 dismissed" in text and "median" in text and "too few" not in text
    few = precedent_table.summary_text(rows[:3])
    assert "too few cases" in few


def test_outcome_classes():
    assert precedent_table.outcome_class("defendant prevailed: reversed, claims dismissed") == "defendant prevailed"
    assert precedent_table.outcome_class("claims dismissed with prejudice") == "dismissed"
    assert precedent_table.outcome_class("Assurance of voluntary compliance") == "settled"
    assert precedent_table.outcome_class("") == "pending"
    # the coded label wins over words in the detail (case library outcomes)
    assert precedent_table.outcome_class("plaintiff prevailed: Meta appeal dismissed for lack of jurisdiction") == "plaintiff prevailed"
    assert precedent_table.outcome_class("mixed: behavioral remedies imposed, structural divestiture rejected") == "mixed"


def test_entity_list_counts_history_and_snapshot_removals(tmp_path):
    assert entity_list_history.counts("Additions to the Entity List; adding 32 entities") == {"added": 32}
    rules = [{"date": "2025-09-16", "title": "Additions to the Entity List", "added": 32},
             {"date": "2026-11-25", "title": "Additions to the Entity List", "added": 7},
             {"date": "2026-03-01", "title": "Removal of Certain Entries From the Entity List"}]
    text = entity_list_history.history_text(sorted(rules, key=lambda r: r["date"]))
    assert "3 BIS rules" in text and "1 of them remove" in text and "median" in text
    folder = tmp_path / "snap"
    assert entity_list_history.snapshot([{"name": "A Co"}, {"name": "B Co"}], "2026-12-01", folder) == []
    assert entity_list_history.snapshot([{"name": "A Co"}], "2026-12-02", folder) == ["B Co"]
    assert entity_list_history.removal_log(folder) == [("2026-12-02", "B Co")]


def test_capacity_check_matches_story_companies():
    csv_text = "Name,Owner,Power (MW),Status\nHyperion,Meta,2000,Under construction\nOther,Acme,10,Operational\n"
    found = capacity_check.matches(csv_text, ["meta"])
    assert found == [{"site": "Hyperion | Meta", "power": "Power (MW): 2000", "status": "Status: Under construction"}]


def test_price_history_counts_dated_prices_and_rivals():
    data = {"prices": [{"vendor": "openai", "name": "gpt-x", "from_date": d, "input": 1, "output": 2}
                       for d in ("2026-03-01", "2026-06-01", "2026-09-01")]
            + [{"vendor": "anthropic", "name": "claude-y", "from_date": "2026-10-01", "input": 3, "output": 15}]}
    changes = price_history.price_changes(data, "2026-12-01")
    text = price_history.price_text(changes, ["openai"])
    assert "openai: 3 dated prices" in text and "median 92 days" in text and "anthropic claude-y on 2026-10-01" in text
    assert price_history.vendors_in("OpenAI cuts GPT prices") == ["openai"]


def test_base_rates_are_context_but_strong_for_the_probes():
    rec = story_base_rates.record("PUB", "Base rate - x", {})
    assert source_tiers.tier(rec) == 3
    assert gap_probes.evidence({"base_rates": [rec]}, [])[0]["strong"] is True
    assert "precedent" in gap_probes.choose({"base_rates": [rec]}, "story")


def test_forecast_card_prints_base_rates():
    card = {"question": "q", "deadline": "2027-01-01", "our_view": "v", "trigger": "t", "probability": 0.4,
            "confidence": "medium", "n": 3, "models": ["a"], "spread": 0.1, "signposts": [], "would_prove_wrong": "w",
            "base_rates": ["Base rate - 59 Second Requests among 2,031 (3.0%)"]}
    assert "BASE RATE: Base rate - 59 Second Requests" in forecast_card.text(card)


def test_build_never_raises_and_counts(monkeypatch):
    monkeypatch.setattr(entity_list_history, "records", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    monkeypatch.setattr(capacity_check, "records", lambda *a, **k: [])
    monkeypatch.setattr(price_history, "records", lambda *a, **k: [])
    got = story_base_rates.build("merger", ["Acquisition faces HSR second request"], {}, [], as_of="")
    assert got["receipt"]["published"] >= 1 and any("entity_list" in f for f in got["receipt"]["failed"])
    assert "BASE RATES AND DURATIONS" in got["block"]


def test_early_poller_logs_each_item_once(tmp_path, monkeypatch):
    import importlib, sys
    sys.path.insert(0, ".")
    poller = importlib.import_module("tools.early_poller")
    monkeypatch.setattr(poller, "LOG", tmp_path / "log.jsonl")
    seen = poller.seen_keys()
    items = [{"key": "FR-PI:1", "feed": "f", "id": "1", "title": "t", "ai_relevant": True}]
    assert poller.log(items, seen) == 1 and poller.log(items, seen) == 0
    assert json.loads((tmp_path / "log.jsonl").read_text().splitlines()[0])["first_seen"]
