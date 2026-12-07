"""v13.42.1: points of the 7 Dec data-sources report that v13.42 left out - Unified Agenda timetable and slip,
EIA-860M planned generation, Hugging Face and CMA feeds, a wider EDGAR watch list, EU/UK merger clocks, CSL credit."""
import io
import json
import zipfile

import pytest

from services import capacity_check, procedure_sheet, story_base_rates, xlsx_rows


@pytest.fixture(autouse=True)
def _on(monkeypatch, tmp_path):
    monkeypatch.setenv("EVENT_INTELLIGENCE_BASE_RATES", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_FILING_CACHE", str(tmp_path / "cache"))


def _agenda_page(rows, editions, stage="Final Rule Stage"):
    table = "".join(f"<tr><td>{a}</td><td>{d}</td><td>{c}</td></tr>" for a, d, c in rows)
    return (f"<html><body><b>Agenda Stage of Rulemaking:</b> {stage}<b>Timetable:</b><table><tr><th>Action</th><th>Date</th>"
            f"<th>FR Cite</th></tr>{table}</table><p>This rule has been published in the following Unified "
            f"Agenda(s):</p><p>{' '.join(editions)}</p></body></html>")


def test_agenda_parsing_slip_and_listing_to_proposal():
    editions = ["Spring 2026", "Fall 2025", "Spring 2025", "Fall 2023"]
    pages = {
        "202310": _agenda_page([("NPRM", "01/00/2025", "")], editions[3:]),
        "202504": _agenda_page([("NPRM", "03/14/2025", "90 FR 1"), ("Final Rule", "12/00/2025", "")], editions[2:]),
        "202510": _agenda_page([("NPRM", "03/14/2025", "90 FR 1"), ("Final Rule", "03/00/2026", "")], editions[1:]),
        "202604": _agenda_page([("NPRM", "03/14/2025", "90 FR 1"), ("NPRM Comment Period End", "05/13/2025", ""),
                                ("Final Rule", "09/00/2026", "")], editions),
    }

    def get_text(url):
        if "pubId=" in url:
            return pages[url.split("pubId=")[1][:6]]
        return pages["202604"]

    rows = story_base_rates.agenda_timetable(pages["202604"])
    assert rows[0] == {"action": "NPRM", "date": "2025-03-14", "projected": False, "cite": "90 FR 1"}
    assert rows[-1]["projected"] and rows[-1]["date"] == "2026-09"
    assert story_base_rates.agenda_editions(pages["202604"]) == ["202310", "202504", "202510", "202604"]
    got = story_base_rates.unified_agenda("0694-AJ00", get_text=get_text)
    assert [s["date"] for s in got["slips"]] == ["2025-12", "2026-03", "2026-09"]
    assert got["listing_to_nprm"]["days"] == 530   # Fall 2023 edition (1 Oct 2023) to the NPRM of 14 Mar 2025
    assert got["stage"] == "Final Rule Stage"
    rec = story_base_rates.agenda_records(got)[0]
    assert rec["evidence_id"].startswith("EVID-BASERATE-AGENDA-")
    assert "moved later 2 time(s), +9 months in all" in rec["text"] and "agency's, not a forecast" in rec["text"]


def test_agenda_blind_run_sees_only_editions_public_by_as_of():
    pages = {"202504": _agenda_page([("Final Rule", "12/00/2025", "")], ["Spring 2025"]),
             "202510": _agenda_page([("Final Rule", "03/00/2026", "")], ["Fall 2025", "Spring 2025"])}

    def get_text(url):
        return pages[url.split("pubId=")[1][:6]] if "pubId=" in url else pages["202510"]

    got = story_base_rates.unified_agenda("X", as_of="2025-12-01", get_text=get_text)
    assert got["editions"] == ["202504"] and [s["date"] for s in got["slips"]] == ["2025-12"]
    assert story_base_rates.unified_agenda("X", as_of="2025-03-01", get_text=get_text)["editions"] == []


def test_agenda_slip_compares_the_same_step_only():
    pages = {"202504": _agenda_page([("NPRM", "06/00/2025", "")], ["Spring 2025"]),
             "202510": _agenda_page([("NPRM", "08/01/2025", "90 FR 2"), ("Final Rule", "06/00/2026", "")],
                                    ["Fall 2025", "Spring 2025"])}
    got = story_base_rates.unified_agenda("X", get_text=lambda u: pages[u.split("pubId=")[1][:6]] if "pubId=" in u
                                          else pages["202510"])
    assert [s["action"] for s in got["slips"]] == ["Final Rule"]
    assert "moved later" not in story_base_rates.agenda_records(got)[0]["text"]


def test_agenda_ignores_advance_notices_and_other_dated_tables():
    page = ("<script>var m='timetable';</script><table><tr><td>Legal Deadline</td><td>Statutory</td><td>01/01/2020</td></tr></table>"
            + _agenda_page([("ANPRM", "01/10/2024", "89 FR 1"), ("NPRM", "06/03/2025", "90 FR 9"),
                            ("Final Rule", "06/00/2026", "")], ["Spring 2026", "Fall 2023"]))
    rows = story_base_rates.agenda_timetable(page)
    assert [r["action"] for r in rows] == ["ANPRM", "NPRM", "Final Rule"]
    got = story_base_rates.unified_agenda("X", get_text=lambda u: page)
    assert got["listing_to_nprm"]["nprm"] == "2025-06-03"


def test_eia_error_page_is_not_cached(monkeypatch, tmp_path):
    from services import document_fetch
    monkeypatch.setattr(document_fetch, "_get", lambda *a, **k: (200, {}, b"<html>soon</html>", "u"))
    stored = []
    monkeypatch.setattr(document_fetch, "store", lambda *a, **k: stored.append(a))
    assert capacity_check._bytes("https://example.test/x.xlsx") == b"<html>soon</html>" and stored == []


def test_epoch_failure_still_reported_when_nothing_else_comes_back(monkeypatch):
    monkeypatch.setattr(capacity_check, "_download", lambda url: (_ for _ in ()).throw(LookupError("HTTP 503")))
    with pytest.raises(LookupError):
        capacity_check.records("earnings", "a 1 GW data center", {"story_names": ["Acme Cloud"]})


def test_agenda_layout_change_gives_no_record():
    got = story_base_rates.unified_agenda("X", get_text=lambda u: "<html>no table here</html>")
    assert story_base_rates.agenda_records(got) == []


def _xlsx(sheet_rows, name="Planned"):
    strings, index = [], {}

    def sid(text):
        if text not in index:
            index[text] = len(strings)
            strings.append(text)
        return index[text]

    def col(i):
        out = ""
        i += 1
        while i:
            i, r = divmod(i - 1, 26)
            out = chr(65 + r) + out
        return out

    body = ""
    for r, row in enumerate(sheet_rows, 1):
        cells = ""
        for c, value in enumerate(row):
            ref = f"{col(c)}{r}"
            if isinstance(value, (int, float)):
                cells += f'<c r="{ref}"><v>{value}</v></c>'
            elif value != "":
                cells += f'<c r="{ref}" t="s"><v>{sid(value)}</v></c>'
        body += f'<row r="{r}">{cells}</row>'
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns} {rel}><sheets><sheet name="Operating" sheetId="1" r:id="rId1"/>'
                                      f'<sheet name="{name}" sheetId="2" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                   '<Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData></sheetData></worksheet>")
        z.writestr("xl/worksheets/sheet2.xml", f"<worksheet {ns}><sheetData>{body}</sheetData></worksheet>")
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}>" + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
    return buf.getvalue()


PLANNED = [["U.S. Energy Information Administration - Planned generators"], [],
           ["Entity Name", "Plant Name", "Plant State", "County", "Nameplate Capacity (MW)", "Technology",
            "Planned Operation Month", "Planned Operation Year", "Status"],
           ["Utility A", "Big Gas", "TX", "Hood", 1200.5, "Natural Gas Combined Cycle", 6, 2027,
            "(U) Under construction, less than or equal to 50 percent complete"],
           ["Utility B", "Sunny", "TX", "Pecos", 300, "Solar Photovoltaic", 1, 2028, "(T) Regulatory approvals received"],
           ["Utility C", "Late", "TX", "Ector", 900, "Batteries", 1, 2035, "(P) Planned"],
           ["Utility D", "Elsewhere", "VA", "Loudoun", 500, "Batteries", 1, 2027, "(L) Regulatory approvals pending"]]


def test_xlsx_reader_reads_named_sheet():
    data = _xlsx(PLANNED)
    assert xlsx_rows.sheet_names(data) == ["Operating", "Planned"]
    rows = list(xlsx_rows.rows(data, "Planned"))
    assert rows[1][2] == "Plant State" and rows[2][4] == "1200.5"   # blank rows are skipped


def test_planned_generation_by_state_and_window():
    got = capacity_check.planned_by_state(_xlsx(PLANNED), "TX", 2026)
    assert got["units"] == 2 and got["mw"] == 1500.5   # the 2035 plant is outside 2026-2029
    assert got["by_group"] == {"under construction": 1200.5, "approvals received": 300.0}
    assert got["largest"][0][1] == "Big Gas"


def test_eia_records_try_recent_months_and_skip_html():
    calls = []

    def get_bytes(url):
        calls.append(url)
        return b"<html>not found</html>" if len(calls) == 1 else _xlsx(PLANNED)

    recs = capacity_check.eia_records(["TX"], as_of="2026-12-07", get_bytes=get_bytes)
    # blind run at 7 Dec: November's file is not public yet, so October first, then September
    assert calls[0].endswith("october_generator2026.xlsx") and calls[1].endswith("september_generator2026.xlsx")
    assert recs and "EIA-860M (September 2026" in recs[0]["text"] and "Hood County" in recs[0]["text"]
    assert recs[0]["evidence_id"].startswith("EVID-BASERATE-EIA860M-")


def test_states_found_in_sites_then_text():
    assert capacity_check.states_in("a campus in Abilene, Texas") == ["TX"]
    assert capacity_check.states_in("plans in West Virginia") == ["WV"]
    assert capacity_check.states_in("nothing here") == []


def test_eu_and_uk_merger_clocks_attach_to_merger_stories():
    ids = [e["id"] for e in procedure_sheet.matching("The European Commission opened a Phase II review of the merger")]
    assert "EU-MERGER-REVIEW" in ids
    ids = [e["id"] for e in procedure_sheet.matching("The CMA reviews the acquisition")]
    assert "UK-CMA-MERGER-REVIEW" in ids
    text = procedure_sheet.records(procedure_sheet.matching("CMA merger"))[0]["text"]
    assert "40 working days" in text and "24 weeks" in text
    assert procedure_sheet.matching("Brussels fines Meta under the DMA") == []


def test_csl_records_credit_the_trade_administration():
    from services import primary_sources
    data = {"results": [{"name": "Acme Chips Ltd", "source": "Entity List (EL) - Bureau of Industry and Security",
                         "alt_names": [], "programs": []}]}
    recs = primary_sources.screening_list(["Acme Chips"], as_of="2026-01-01", get_json=lambda *a, **k: data)
    assert "International Trade Administration" in recs[0]["text"]


def test_poller_reads_atom_huggingface_and_tickers(monkeypatch):
    import importlib
    poller = importlib.import_module("tools.early_poller")
    atom = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Microsoft / AI start-up merger inquiry</title>'
            '<link href="https://www.gov.uk/cma-cases/x"/><updated>2026-12-01T10:00:00Z</updated>'
            '<summary>artificial intelligence</summary></entry></feed>')
    monkeypatch.setattr(poller, "_text", lambda url, headers=None: atom)
    monkeypatch.setattr(poller.time, "sleep", lambda s: None)
    got = poller.rss(poller.CMA_ATOM, "cma", 0)
    assert got[0]["url"] == "https://www.gov.uk/cma-cases/x" and got[0]["ai_relevant"]
    monkeypatch.setattr(poller, "_text", lambda url, headers=None: json.dumps(
        [{"id": "Qwen/Qwen9-7B", "createdAt": "2026-12-06T00:00:00Z"}]))
    hf = poller.huggingface(("Qwen",), 0)
    assert hf[0]["key"] == "HF:Qwen/Qwen9-7B" and hf[0]["url"].endswith("Qwen/Qwen9-7B")
    assert 90 <= len(poller.WATCH_TICKERS) <= 110 and len(set(poller.WATCH_TICKERS)) == len(poller.WATCH_TICKERS)


# ---------------------------------------------------------------- v13.42.2: bug check of v13.42
def test_precedents_in_blind_runs_need_a_dated_outcome_and_a_filing_before_as_of():
    from services import precedent_table
    rows = [{"case_id": f"C{i}", "outcome_class": "settled", "filed_date": "2020-01-01",
             "resolved_date": "2021-01-01", "days": 366} for i in range(5)]
    rows += [{"case_id": "UNDATED", "outcome_class": "dismissed", "filed_date": "2020-01-01", "resolved_date": ""},
             {"case_id": "LATER", "outcome_class": "dismissed", "filed_date": "2024-01-01", "resolved_date": "2024-06-01"}]
    text = precedent_table.summary_text(rows, as_of="2023-01-01")
    assert "5 of 5 settled" in text and "dismissed" not in text
    assert "dismissed" in precedent_table.summary_text(rows)   # live runs still count them


def test_entity_list_snapshot_ignores_a_truncated_download_and_blind_runs_see_only_past_snapshots(tmp_path):
    from services import entity_list_history as elh
    full = [{"name": f"Firm {i}"} for i in range(100)]
    assert elh.snapshot(full, "2026-12-01", tmp_path) == []
    assert elh.snapshot(full[:10], "2026-12-02", tmp_path) == []   # truncated: no 90 false removals
    assert not (tmp_path / "2026-12-02.json").exists()
    assert elh.snapshot(full[1:], "2026-12-03", tmp_path) == ["Firm 0"]
    assert elh.removal_log(tmp_path) == [("2026-12-03", "Firm 0")]
    assert elh.removal_log(tmp_path, as_of="2026-12-02") == []


def test_vendor_names_match_whole_words():
    from services import price_history
    assert price_history.vendors_in("a wave of innovation in chips") == []
    assert price_history.vendors_in("Amazon Nova Pro and GPT-5 pricing") == ["openai", "amazon"]
    assert price_history.vendors_in("Meta cuts Llama prices") == ["meta"]


def test_rule_durations_follow_next_pages():
    calls = []

    def get_json(url, *a, **k):
        calls.append(url)
        if "PRORULE" in url:
            return {"results": [{"regulation_id_numbers": [f"R{i}"], "publication_date": "2018-01-01"} for i in range(6)]}
        if url.startswith("NEXT"):
            return {"results": [{"regulation_id_numbers": [f"R{i}"], "publication_date": "2021-01-01"} for i in range(3, 6)]}
        return {"results": [{"regulation_id_numbers": [f"R{i}"], "publication_date": "2021-01-01"} for i in range(3)],
                "next_page_url": "NEXT"}
    got = story_base_rates.rule_durations("epa", "2022-01-01", get_json, years=2)
    assert len(got["days"]) == 6 and any(c == "NEXT" for c in calls)


def test_oira_rin_is_taken_from_the_rin_tag():
    xml = ("<ROWS><ROW><PRINTED_RIN_NOTE>see</PRINTED_RIN_NOTE><RIN>0694-AJ01</RIN><AGENCY_CODE>0694</AGENCY_CODE>"
           "<TITLE>Rule</TITLE><DATE_RECEIVED>2026-01-02</DATE_RECEIVED></ROW></ROWS>")
    assert story_base_rates.oira_reviews(xml)[0]["rin"] == "0694-AJ01"


def test_too_few_cases_and_prices_do_not_count_as_precedents():
    from services import gap_probes
    few = {"evidence_id": "EVID-BASERATE-CASES-X", "text": "Coded precedents: 2 of 2 settled - too few cases"}
    prices = {"evidence_id": "EVID-BASERATE-PRICES-X", "text": "Price history"}
    pub = {"evidence_id": "EVID-BASERATE-PUB-X", "text": "Base rate - 59 of 2,031"}
    assert "precedent" not in gap_probes.choose({"base_rates": [few, prices]}, "a lawsuit story", n=10)
    assert "precedent" in gap_probes.choose({"base_rates": [pub]}, "a lawsuit story", n=10)


def test_second_gap_move_asks_for_an_outcome_and_the_consensus_words():
    from services import analytic_moves, gap_probes
    text = analytic_moves.MOVES["gap_build_2"]["instruction"] if hasattr(analytic_moves, "MOVES") else ""
    assert "OUTCOME" in text and "consensus_quote" in text and "dated event that will settle it" not in text
    footer = gap_probes.block([{"probe": "x", "consensus": "c", "record_shows": "r", "consequence": "q"}])
    assert "dated event that will settle it" not in footer


def test_story_freshness_uses_the_as_of_date_in_back_tests_and_bare_petition_is_not_a_document(monkeypatch):
    from services import insight_potential
    assert insight_potential.PRIMARY_WORDS.search("sign our petition to save the park") is None
    assert insight_potential.PRIMARY_WORDS.search("filed a petition for review in the D.C. Circuit")
    monkeypatch.setenv("EVENT_INTELLIGENCE_BLIND", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_AS_OF", "2025-03-10")
    event = {"title": "Commerce publishes an interim final rule", "summary": "", "published_at": "2025-03-09"}
    assert "fresh" in insight_potential.score([event])["parts"]   # fresh at as-of, though old today
    later = dict(event, published_at="2025-03-20")
    assert "fresh" not in insight_potential.score([later])["parts"]   # after as-of is not "fresh"
