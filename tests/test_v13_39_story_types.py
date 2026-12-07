"""v13.39: five story types beyond lawsuits (research report of 7 Dec 2026)."""
import json

import pytest

from services import (analytic_moves, case_library, legal_context, nugget_eval, primary_sources, procedure_sheet,
                      quality_scorecard, source_tiers, stage_contracts, story_types, type_checks)

RULE_TEXT = ("SUMMARY: This rule suspends for one year the expansion of end-user controls to affiliates. "
             "DATES: This rule is effective November 10, 2025. Section 744.8 is amended. Items classified under ECCN "
             "3A090 remain subject to the license requirements of the EAR. " * 30)


@pytest.fixture(autouse=True)
def _on(monkeypatch, tmp_path):
    monkeypatch.setenv("EVENT_INTELLIGENCE_PRIMARY_SOURCES", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_TYPE_CHECKS", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_PRIMARY_ALL_TYPES", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_SOURCE_TIERS", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_CONTRACTS", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_FILING_CACHE", str(tmp_path / "cache"))


def test_classifies_the_five_types_and_lawsuits():
    assert story_types.classify("BIS adds affiliates to the Entity List; export controls on chips tighten") == "export"
    assert story_types.classify("Google agrees acquisition of Wiz; antitrust review and HSR filing expected") == "merger"
    assert story_types.classify("Commission proposes omnibus delay to AI Act; regulation obligations postponed") == "regulation"
    assert story_types.classify("Oracle earnings: remaining performance obligations and capex in its 10-Q") == "earnings"
    assert story_types.classify("Meta launches Llama 4; model card and pricing per million tokens") == "launch"
    assert story_types.classify("Texas attorney general lawsuit; the petition asks for an injunction") == "lawsuit"
    assert story_types.classify("weather is nice") == "other"


def test_federal_register_search_respects_as_of_and_agency_and_records_dates():
    asked = []

    def get_json(url, *a, **k):
        asked.append(url)
        return {"results": [{"document_number": "2025-20797", "title": "Affiliates rule suspension", "type": "Rule",
                             "publication_date": "2025-11-12", "effective_on": "2025-11-10",
                             "html_url": "https://www.federalregister.gov/d/2025-20797",
                             "raw_text_url": "https://www.federalregister.gov/documents/full_text/text/x.txt",
                             "cfr_references": [{"title": 15, "part": 744}]}]}
    docs = primary_sources.federal_register("export", ["BIS suspends Affiliates Rule"], "2025-11-30", get_json)
    assert "industry-and-security-bureau" in asked[0] and "2025-11-30" in asked[0]
    assert docs[0]["meta"]["effective_on"] == "2025-11-10"
    assert primary_sources.cfr_cites([], docs) == [("15", "744", "")]


def test_build_reads_the_rule_keeps_quoted_items_and_tiers_them_primary():
    def get_json(url, *a, **k):
        if "federalregister" in url:
            return {"results": [{"document_number": "2025-20797", "title": "Affiliates rule suspension",
                                 "publication_date": "2025-11-12", "effective_on": "2025-11-10",
                                 "html_url": "https://www.federalregister.gov/d/2025-20797",
                                 "raw_text_url": "https://www.federalregister.gov/x.txt"}]}
        return {"results": []}

    def fetch(url):
        return RULE_TEXT.encode(), "text/plain", url

    def ask(prompt):
        assert "suspension" in prompt and "DOCUMENT:" in prompt
        return {"items": [{"kind": "suspension", "text": "One-year suspension of the affiliates expansion.",
                           "quote": "This rule suspends for one year the expansion of end-user controls"},
                          {"kind": "date", "text": "Made up.", "quote": "words that are nowhere in this rule at all"}]}
    got = primary_sources.build("export", ["BIS suspends Affiliates Rule"], [], [], ask, fetch=fetch,
                                get_json=get_json, get_text=lambda u: "", as_of="2025-11-30")
    assert got["receipt"]["items_kept"] == 1 and got["receipt"]["items_dropped_quote_not_found"] == 1
    rec = got["records"][0]
    assert rec["evidence_id"].startswith("EVID-PRIMARY-FR-") and source_tiers.tier(rec) == 1
    assert "effective on 2025-11-10" in rec["text"] and "FROM THE PRIMARY DOCUMENTS" in got["block"]
    assert "STAGE LADDER" in got["block"]


def test_cfr_diff_lists_what_did_and_did_not_move():
    before = '<DIV8 N="744.1" TYPE="SECTION">old a</DIV8><DIV8 N="744.8" TYPE="SECTION">rule x</DIV8>'
    after = '<DIV8 N="744.1" TYPE="SECTION">old a</DIV8><DIV8 N="744.8" TYPE="SECTION">rule y suspended</DIV8>'
    texts = {"2025-11-11": before, "2025-11-30": after}
    diff = primary_sources.cfr_diff("15", "744", "2025-11-11", "2025-11-30",
                                    lambda url: texts[url.split("/full/")[1][:10]])
    assert [n for n, _ in diff["changed"]] == ["744.8"] and diff["unchanged"] == ["744.1"]
    rec = primary_sources.cfr_diff_record(diff)
    assert "1 of 2 sections did not change" in rec["text"] and rec["evidence_id"].startswith("EVID-PRIMARY-CFRDIFF-")


def test_xbrl_records_compute_lease_to_debt_and_rpo_to_revenue():
    facts = [{"entity": "ORACLE CORP", "concept": c, "unit": "USD", "value": v, "end": "2025-08-31", "start": s,
              "form": "10-Q", "filed": "2025-09-10", "accession": "a", "cik": 1341439}
             for c, v, s in (("OperatingLeaseLiability", 20e9, None), ("LongTermDebt", 80e9, None),
                             ("RevenueRemainingPerformanceObligation", 455e9, None), ("Revenues", 57e9, "2024-09-01"))]
    recs = primary_sources.xbrl_records(facts)
    text = " ".join(r["text"] for r in recs)
    assert "25% of long-term debt" in text and "8.0 times revenue" in text and "not yet commenced" in text


def test_edgar_needs_a_contact_user_agent(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with pytest.raises(PermissionError):
        primary_sources.edgar_companies(["Oracle"], lambda *a, **k: {})
    monkeypatch.setenv("SEC_USER_AGENT", "Research Tool owner@example.com")
    got = primary_sources.edgar_companies(["Oracle"], lambda *a, **k: {"0": {"cik_str": 1341439, "ticker": "ORCL",
                                                                              "title": "ORACLE CORP"}})
    assert got[0]["cik"] == 1341439


def test_focus_excerpt_keeps_the_lease_note_of_a_long_filing():
    text = "x " * 100000 + " leases that have not yet commenced total $15.0 billion " + "y " * 100000
    out = primary_sources.focus_excerpt(text, budget=40000)
    assert "not yet commenced total $15.0 billion" in out and len(out) <= 40100


def test_type_checks_catch_wrong_dates_sections_eccns_and_figures():
    rule = {"evidence_id": "EVID-PRIMARY-FR-1", "text": "Effective November 10, 2025; section 744.8; ECCN 3A090.",
            "document_meta": {"effective_on": "2025-11-10", "publication_date": "2025-11-12"}}
    good = {"insight": "From 10 November 2025, section 744.8 is paused; 3A090 still needs a licence.",
            "supporting_evidence_ids": ["EVID-PRIMARY-FR-1"]}
    bad = {"insight": "From 1 December 2025, section 744.9 is paused; 4A090 still needs a licence.",
           "supporting_evidence_ids": ["EVID-PRIMARY-FR-1"]}
    assert type_checks.problems(good, [rule], "export") == []
    problems = type_checks.problems(bad, [rule], "export")
    assert {p.split(":")[0] for p in problems} == {"date_not_in_primary", "section_not_in_primary", "eccn_not_in_rule"}
    fact = {"evidence_id": "EVID-PRIMARY-XBRL-1", "text": "RPO = $455.30 billion", "xbrl_fact": {"value": 455.3e9}}
    ok = {"insight": "Backlog of $455.3 billion dwarfs revenue.", "supporting_evidence_ids": ["EVID-PRIMARY-XBRL-1"]}
    wrong = {"insight": "Backlog of $500 billion dwarfs revenue.", "supporting_evidence_ids": ["EVID-PRIMARY-XBRL-1"]}
    assert type_checks.problems(ok, [fact], "earnings") == []
    assert type_checks.problems(wrong, [fact], "earnings")[0].startswith("number_not_in_filing")


def test_source_tier_rule_applies_to_typed_stories():
    news = {"evidence_id": "EVID-NEWS-1", "source_url": "https://www.reuters.com/x"}
    candidate = {"variant_perception": {"mechanism_chain": [{"evidence_ids": ["EVID-NEWS-1"]}]}}
    filing = {"evidence_id": "EVID-PRIMARY-SEC-9", "source_url": "https://www.sec.gov/x"}
    assert "no_primary_authority" in source_tiers.problems(candidate, [news, filing], False, "earnings")
    assert "no_primary_authority" not in source_tiers.problems(candidate, [news, filing], False, "other")
    arxiv = {"evidence_id": "EVID-X", "source_url": "https://arxiv.org/abs/2412.19437", "gap_type": "primary_document"}
    assert source_tiers.tier(arxiv) == 1
    assert source_tiers.tier({"evidence_id": "EVID-Y", "source_url": "https://www.csis.org/analysis/x"}) == 2


def test_new_moves_fire_only_on_their_story_type():
    earnings = {"labels": "Meta joint venture leases and residual value guarantee keep debt off balance sheet",
                "story_type": "earnings"}
    sig = analytic_moves.signals(earnings, [{"evidence_id": "EVID-PRIMARY-XBRL-1", "text": "lease"}])
    assert sig.get("off_balance", 0) >= 3.0
    lawsuit = {"labels": "Texas lawsuit; leases mentioned in the petition", "story_type": "lawsuit"}
    assert "off_balance" not in analytic_moves.signals(lawsuit, [])
    assert "M2" not in analytic_moves.instruction("off_balance") and "lease" in analytic_moves.instruction("off_balance")


def test_procedure_entries_for_each_type():
    assert any("US-HSR-REVIEW" in i for i in procedure_sheet.build("Google acqui-hire avoids HSR filing")["receipt"]["entries"])
    assert any("US-EXPORT-CONTROLS" in i for i in procedure_sheet.build("Entity List and ECCN 3A090")["receipt"]["entries"])
    assert any("EU-LEGISLATIVE" in i for i in procedure_sheet.build("AI Act omnibus delay")["receipt"]["entries"])


def test_forecast_resolution_may_name_the_type_record():
    assert stage_contracts.PUBLIC_RECORD.search("the price page snapshot on 1 March")
    assert stage_contracts.PUBLIC_RECORD.search("Oracle's next 10-Q")


def test_degraded_when_primary_documents_found_but_none_read():
    view = {"primary_receipt": {"documents_found": 2}, "primary": []}
    assert "primary documents found but none read" in stage_contracts.story_problems(view, False)


def test_case_library_filters_by_type():
    cases = [{"case_id": "C1", "legal_theory": "deceptive practices", "mechanism_tags": ["udap"]},
             {"case_id": "C2", "story_type": "merger", "legal_theory": "acquihire avoidance", "mechanism_tags": ["hsr"]}]
    assert [c["case_id"] for c in case_library.retrieve("acquihire avoidance hsr deceptive", cases, story_type="merger")] == ["C2"]


def test_precedent_lines_become_context_records():
    answer = {"text": "PRIOR | Affiliates rule paused | BIS | 2025-11-10 | extended | 360",
              "supported": [{"text": "PRIOR | Affiliates rule paused | BIS | 2025-11-10 | extended | 360",
                             "sources": [{"url": "https://www.federalregister.gov/d/x", "title": "FR"}]}]}
    recs = legal_context.precedent_records(answer)
    assert recs and recs[0]["evidence_id"].startswith("EVID-PRECEDENT-") and source_tiers.tier(recs[0]) == 3
    assert "PRIOR CASES OF THE SAME KIND" in legal_context.precedent_block(recs)


def test_contaminated_heldout_topics_score_with_dev():
    topics = [{"topic_id": "a", "split": "heldout", "contaminated": True}, {"topic_id": "b", "split": "heldout"}]
    scores = [{"topic_id": t, "version": "v1", "support": "1.0", "vital": "1"} for t in ("a", "b")]
    out = nugget_eval.report(scores, topics, ["v1"])["versions"]["v1"]
    assert out["heldout"]["topics"] == 1 and out["dev"]["topics"] == 1
    config = json.loads(open("config/story_type_topics.json", encoding="utf-8").read())
    assert len(config["topics"]) == 40 and sum(1 for t in config["topics"] if t["split"] == "dev") == 10
    assert any(t["contaminated_by_moves"] for t in config["topics"] if t["topic_id"] == "exp-busan-truce")


def test_scorecard_reports_by_story_type():
    combos = [{"story_type": "earnings", "kept": [{"rubric": {"score": 0.8}}], "primary_items": ["x"]},
              {"story_type": "lawsuit", "variant_dropped": [{"rubric": {"score": 0.5}}]}]
    out = quality_scorecard.by_story_type(combos)
    assert out["earnings"]["kept"] == 1 and out["earnings"]["mean_rubric"] == 0.8 and out["lawsuit"]["candidates"] == 1


def test_ecfr_date_is_clamped_to_the_titles_latest_issue():
    got = primary_sources.ecfr_latest("15", lambda url, *a, **k: {"titles": [{"number": 15, "latest_issue_date": "2026-12-03"}]})
    assert got == "2026-12-03"


# ---------------------------------------------------------------- v13.39.1: report points added after the audit
def test_clause_step_runs_on_primary_items():
    from services import clause_findings
    rec = {"evidence_id": "EVID-PRIMARY-FR-1", "text": "Suspension of the affiliates rule.",
           "primary_item": {"kind": "suspension"}}
    other = {"evidence_id": "EVID-PRIMARY-FR-2", "text": "x", "primary_item": {"kind": "obligation"}}
    assert [r["evidence_id"] for r in clause_findings.pick([rec, other])] == ["EVID-PRIMARY-FR-2", "EVID-PRIMARY-FR-1"]
    assert "primary document" in clause_findings.prompt(rec, ["story"])


def test_cfr_sections_per_type_and_fetch():
    assert ("16", "801", "801.90") in primary_sources.type_cfr_sections("merger", ["Google acqui-hire of Windsurf team"])
    assert ("15", "744", "744.11") in primary_sources.type_cfr_sections("export", ["added to the Entity List"])
    rec = primary_sources.cfr_section("16", "801", "801.90", "2026-05-01",
                                      lambda url: "<SECTION><HEAD>801.90 Transactions or devices for avoidance.</HEAD>"
                                                  + "<P>Any transaction or device for the purpose of avoiding " * 10 + "</P></SECTION>")
    assert rec["evidence_id"].startswith("EVID-PRIMARY-CFR-") and "as in force on 2026-05-01" in rec["text"]


def test_dockets_need_a_key(monkeypatch):
    monkeypatch.delenv("REGULATIONS_GOV_KEY", raising=False)
    with pytest.raises(PermissionError):
        primary_sources.docket_records(["BIS-2025-0001"])
    monkeypatch.setenv("REGULATIONS_GOV_KEY", "k")

    def get_json(url, *a, **k):
        assert "api_key=k" in url
        return {"data": {"attributes": {"title": "Affiliates rule"}}} if "/dockets/" in url else {"meta": {"totalElements": 42}}
    assert "42 public comments" in primary_sources.docket_records(["BIS-2025-0001"], get_json)[0]["text"]


def test_8k_reads_exhibit_99(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "Tool owner@example.com")

    def get_json(url, *a, **k):
        if "submissions" in url:
            return {"name": "NVIDIA", "filings": {"recent": {"form": ["8-K"], "filingDate": ["2025-05-28"],
                                                            "accessionNumber": ["0001045810-25-000116"],
                                                            "primaryDocument": ["nvda-20250528.htm"]}}}
        return {"directory": {"item": [{"name": "nvda-20250528.htm"}, {"name": "q1fy26pr.htm"},
                                       {"name": "ex99-1q1fy26.htm"}]}}
    docs = primary_sources.edgar_filings(1045810, "", get_json, ("8-K",))
    assert docs[0]["url"].endswith("ex99-1q1fy26.htm")


def test_official_pages_per_type():
    rows = [{"url": "https://www.bis.gov/press-release/guidance-ascend"}, {"url": "https://www.reuters.com/x"},
            {"url": "https://www.gov.uk/cma-cases/microsoft-inflection"}, {"url": "https://www.gov.uk/other"}]
    assert [d["url"] for d in primary_sources.official_pages("export", rows)] == ["https://www.bis.gov/press-release/guidance-ascend"]
    assert [d["url"] for d in primary_sources.official_pages("merger", rows)] == ["https://www.gov.uk/cma-cases/microsoft-inflection"]


def test_earnings_money_items_need_a_note_heading():
    doc = "The leases that have not yet commenced total $15.0 billion with terms of up to fifteen years in our note."
    answer = {"items": [{"kind": "commitment", "text": "Unstarted leases.", "section": "",
                         "quote": "leases that have not yet commenced total $15.0 billion"},
                        {"kind": "commitment", "text": "Unstarted leases.", "section": "Note 9 - Leases",
                         "quote": "leases that have not yet commenced total $15.0 billion"}]}
    kept, dropped = primary_sources.verified_items(answer, doc, "earnings")
    assert len(kept) == 1 and dropped == 1 and kept[0]["section"] == "Note 9 - Leases"


def test_new_type_checks():
    csl = {"evidence_id": "EVID-PRIMARY-CSL-1", "text": "Huawei Technologies appears on the Consolidated Screening List"}
    assert type_checks.problems({"insight": "Huawei was added to the Entity List.",
                                 "supporting_evidence_ids": ["EVID-PRIMARY-CSL-1"]}, [csl], "export") == []
    assert type_checks.problems({"insight": "Acme Robotics was added to the Entity List.",
                                 "supporting_evidence_ids": ["EVID-PRIMARY-CSL-1"]}, [csl], "export")[0].startswith("entity_not_on_list")
    card = {"evidence_id": "EVID-PRIMARY-HF-1", "text": "Input: $15 per million tokens. MMLU 88.7%."}
    assert type_checks.problems({"insight": "At $0.015 per 1K tokens it scores 88.7%.",
                                 "supporting_evidence_ids": ["EVID-PRIMARY-HF-1"]}, [card], "launch") == []
    bad = type_checks.problems({"insight": "At $3 per million tokens it scores 91%.",
                                "supporting_evidence_ids": ["EVID-PRIMARY-HF-1"]}, [card], "launch")
    assert {p.split(":")[0] for p in bad} == {"price_not_in_snapshot", "benchmark_not_in_primary"}
    lease = {"evidence_id": "EVID-PRIMARY-SEC-1", "text": "Leases $15 billion", "primary_item": {"section": ""}}
    assert "note_heading_missing" in type_checks.problems({"insight": "Lease commitments of $15 billion.",
                                                           "supporting_evidence_ids": ["EVID-PRIMARY-SEC-1"]}, [lease], "earnings")
    assert type_checks.arithmetic_problems("2.788M GPU hours x $2 = $5.576M") == []
    assert type_checks.arithmetic_problems("2.788M GPU hours x $2 = $9M")


def test_source_caveats_flag_interested_and_second_hand_sources():
    from services import source_tiers
    block = source_tiers.caveat_block([{"evidence_id": "E1", "source_url": "https://www.newconstructs.com/x"},
                                       {"evidence_id": "E2", "source_url": "https://www.sec.gov/x"},
                                       {"evidence_id": "E3", "source_url": "https://www.forbes.com/sites/x"}])
    assert "short-leaning" in block and "[E3]" in block and "[E2]" not in block


def test_authority_entry_has_one_row_per_instrument():
    entry = next(e for e in procedure_sheet.ENTRIES if e["id"] == "US-EXECUTIVE-ACTION-AUTHORITY")
    heads = [line.split(":")[0] for line in entry["lines"]]
    assert {"Executive order", "Grant or funding condition", "Licence condition",
            "Agency policy statement or guidance", "Preemption claim"} <= set(heads)


# ---------------------------------------------------------------- v13.39.2: no unreasonable blocks, bugs fixed
def test_forecast_dates_and_figures_are_not_checked_against_the_document():
    rule = {"evidence_id": "EVID-PRIMARY-FR-1", "text": "Effective November 10, 2025.",
            "document_meta": {"effective_on": "2025-11-10"}}
    forecast = {"insight": "The pause took effect on 10 November 2025. BIS will likely extend it by 10 January 2027.",
                "supporting_evidence_ids": ["EVID-PRIMARY-FR-1"]}
    assert type_checks.problems(forecast, [rule], "export") == []
    fact = {"evidence_id": "EVID-PRIMARY-XBRL-1", "text": "RPO = $455.30 billion", "xbrl_fact": {"value": 455.3e9}}
    ok = {"insight": "Backlog is $455.3 billion. It could reach $600 billion by 2027.",
          "supporting_evidence_ids": ["EVID-PRIMARY-XBRL-1"]}
    assert type_checks.problems(ok, [fact], "earnings") == []


def test_figures_from_other_story_records_sums_and_ratios_are_accepted():
    lease = {"evidence_id": "EVID-PRIMARY-XBRL-1", "text": "OperatingLeaseLiability = $20.00 billion", "xbrl_fact": {"value": 20e9}}
    debt = {"evidence_id": "EVID-PRIMARY-XBRL-2", "text": "LongTermDebt = $80.00 billion", "xbrl_fact": {"value": 80e9}}
    news = {"evidence_id": "EVID-NEWS-1", "text": "Analysts put unstarted leases at $15 billion."}
    candidate = {"insight": "Lease liabilities of $20 billion plus $80 billion of debt make $100 billion; leases are 25% "
                            "of debt. With $15 billion not yet on the books, the load is bigger (note 9).",
                 "supporting_evidence_ids": ["EVID-PRIMARY-XBRL-1", "EVID-PRIMARY-XBRL-2"]}
    assert type_checks.problems(candidate, [lease, debt, news], "earnings") == []


def test_non_benchmark_percentages_in_launches_are_not_checked():
    card = {"evidence_id": "EVID-PRIMARY-HF-1", "text": "MMLU 88.7%."}
    assert type_checks.problems({"insight": "Its share of API traffic rose 30% after launch; MMLU score 88.7%.",
                                 "supporting_evidence_ids": ["EVID-PRIMARY-HF-1"]}, [card], "launch") == []


def test_entity_name_is_the_trailing_capitalised_words():
    csl = {"evidence_id": "EVID-PRIMARY-CSL-1", "text": "Huawei Technologies appears on the Consolidated Screening List"}
    assert type_checks.problems({"insight": "In May 2019 Huawei was added to the Entity List.",
                                 "supporting_evidence_ids": ["EVID-PRIMARY-CSL-1"]}, [csl], "export") == []


def test_section_named_elsewhere_in_the_story_is_not_a_problem():
    rule = {"evidence_id": "EVID-PRIMARY-FR-1", "text": "Section 744.8 is amended."}
    news = {"evidence_id": "EVID-NEWS-1", "text": "Platforms rely on Section 230 of the Communications Decency Act."}
    candidate = {"insight": "Section 744.8 changed, while Section 230 protects hosts.",
                 "supporting_evidence_ids": ["EVID-PRIMARY-FR-1"]}
    assert type_checks.problems(candidate, [rule, news], "regulation") == []


def test_primary_rule_only_when_the_story_has_a_primary_document():
    news = {"evidence_id": "EVID-NEWS-1", "source_url": "https://www.reuters.com/x"}
    candidate = {"variant_perception": {"mechanism_chain": [{"evidence_ids": ["EVID-NEWS-1"]}]}}
    # a private company: no SEC filing exists, so the insight is not blocked for lacking one
    assert "no_primary_authority" not in source_tiers.problems(candidate, [news], False, "earnings")
    filing = {"evidence_id": "EVID-PRIMARY-SEC-1", "source_url": "https://www.sec.gov/x"}
    assert "no_primary_authority" in source_tiers.problems(candidate, [news, filing], False, "earnings")


def test_data_providers_are_not_blocked_as_analysis():
    epoch = {"evidence_id": "EVID-E", "source_url": "https://epoch.ai/data-insights/x"}
    candidate = {"variant_perception": {"mechanism_chain": [{"evidence_ids": ["EVID-E"]}]}}
    assert "analysis_as_fact" not in source_tiers.problems(candidate, [epoch], False, "other")
    assert "model-based" in source_tiers.caveat(epoch)


def test_unreadable_sources_do_not_withhold_the_run():
    stories = [["primary documents found but none read"], ["filings found but none read"], [], []]
    assert stage_contracts.run_degraded(stories) is False
    assert stage_contracts.run_degraded([["no consensus claims"], [], [], []]) is True


def test_case_library_falls_back_when_no_case_of_the_type():
    cases = [{"case_id": "C1", "legal_theory": "deceptive practices", "mechanism_tags": ["udap"]}]
    assert case_library.retrieve("deceptive practices udap", cases, story_type="export")


def test_xbrl_uses_one_small_call_per_concept(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "Tool owner@example.com")
    asked = []

    def get_json(url, *a, **k):
        asked.append(url)
        if url.endswith("/RevenueRemainingPerformanceObligation.json"):
            return {"entityName": "ORACLE CORP", "units": {"USD": [{"val": 455e9, "end": "2025-08-31", "form": "10-Q",
                                                                    "filed": "2025-09-10", "accn": "a"}]}}
        raise LookupError("HTTP 404")
    facts = primary_sources.xbrl_facts(1341439, "", get_json)
    assert len(facts) == 1 and all("companyconcept" in u for u in asked)


def test_screening_list_allows_the_large_bulk_file():
    sizes = []
    primary_sources.screening_list(["Huawei"], "", lambda url, h, age, pause, max_bytes=0: sizes.append(max_bytes) or {"results": []})
    assert sizes[0] >= 40_000_000


def test_arithmetic_needs_a_real_times_sign():
    assert type_checks.arithmetic_problems("a 15% tax 3 = 9") == []
