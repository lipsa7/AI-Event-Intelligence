"""Bottom-up capacity check for data-centre and capex stories (v13.42, 7 Dec 2026).

Research report of 7 Dec ("Data Sources ..."), Topic 3a and recommendation 6: for any capex or data-centre story,
check whether the site appears in Epoch AI's data-centre dataset (CC BY 4.0: power, compute, construction timeline,
from satellite imagery, permits and public documents), and set the announcement against how much queued capacity
historically reaches operation (LBNL "Queued Up": 77% of 2000-2019 queue capacity withdrawn - a published base
rate in services/story_base_rates.py). That turns "Company X announces 1 GW" into a checkable claim.
v13.42.1: the EIA-860M monthly generator file (report, Topic 3a: "is firm supply planned near the campus") - the
"Planned" sheet of the latest monthly workbook (eia.gov/electricity/data/eia860m, public domain), summed for the
state of the site: units and MW planned to start within three years, split by EIA status code (under construction
U/V/TS, approvals received T, earlier P/L/OT), the largest plants and their counties. Read with services/xlsx_rows.py
(no openpyxl needed). The file of the month before as-of is used, so blind runs read the file they could have read.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, timedelta
from typing import Any, Mapping, Sequence

EPOCH_DATA_CENTERS = "https://epoch.ai/data/data_centers/data_centers.csv"
# file name pattern seen on eia.gov and its archives (e.g. april_generator2016.xlsx); the newest month is tried first
EIA_860M = "https://www.eia.gov/electricity/data/eia860m/xls/{month}_generator{year}.xlsx"
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december")
STATUS_GROUPS = {"U": "under construction", "V": "under construction", "TS": "under construction",
                 "T": "approvals received", "P": "early (approvals not started or pending)",
                 "L": "early (approvals not started or pending)", "OT": "other"}
STATES = {"alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO",
          "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
          "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
          "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
          "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
          "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY", "north carolina": "NC",
          "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
          "rhode island": "RI", "south carolina": "SC", "south dakota": "SD", "tennessee": "TN", "texas": "TX",
          "utah": "UT", "vermont": "VT", "virginia": "VA", "washington state": "WA", "west virginia": "WV",
          "wisconsin": "WI", "wyoming": "WY"}
_TRIGGER = re.compile(r"data ?cent(?:er|re)s?|campus|gigawatt|\bgw\b|megawatt|\bmw\b|capex|capital expenditure|"
                      r"supercomputer|cluster|stargate|colossus|hyperion|build[- ]?out", re.I)


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _download(url: str) -> str:
    from services import document_fetch
    hit = document_fetch.cached(url)
    if hit and hit.get("fetched_at", "")[:10] >= (date.today() - timedelta(days=1)).isoformat():
        return hit["body"].decode("utf-8", errors="replace")
    status, head, body, final = document_fetch._get(url, document_fetch.headers(pdf=False), retries=2, max_bytes=60_000_000)
    if status >= 400:
        raise LookupError(f"HTTP {status}")
    document_fetch.store(url, body, str(head.get("content-type") or "text/csv"), final, "direct")
    return body.decode("utf-8", errors="replace")


def _columns(header: Sequence[str], *needles: str) -> list[str]:
    return [h for h in header if any(n in h.casefold() for n in needles)]


def matches(csv_text: str, names: Sequence[str]) -> list[dict[str, str]]:
    """Rows whose name, owner, user or project column contains one of the story's names."""
    reader = csv.DictReader(io.StringIO(csv_text))
    header = reader.fieldnames or []
    id_cols = _columns(header, "name", "owner", "user", "company", "operator", "project", "developer", "tenant")
    power_cols = _columns(header, "power", "mw", "gw", "capacity", "h100")
    status_cols = _columns(header, "status", "operational", "construction", "date", "timeline", "phase")
    keys = [n.casefold() for n in names if len(n) > 3]
    out = []
    for row in reader:
        ident = " | ".join(_clean(row.get(c)) for c in id_cols if _clean(row.get(c)))
        low = ident.casefold()
        if not keys or not any(k in low for k in keys):
            continue
        out.append({"site": ident[:120],
                    "power": "; ".join(f"{c}: {_clean(row.get(c))}" for c in power_cols if _clean(row.get(c)))[:200],
                    "status": "; ".join(f"{c}: {_clean(row.get(c))}" for c in status_cols if _clean(row.get(c)))[:200]})
    return out[:6]


def states_in(text: str, sites: Sequence[Mapping[str, str]] = ()) -> list[str]:
    """US state codes named in the matched sites (first) or the story text; 'Virginia' inside 'West Virginia' is not
    counted twice."""
    out: list[str] = []
    for chunk in [" ".join(s.values()) for s in sites] + [text]:
        low = " " + _clean(chunk).casefold() + " "
        for name in sorted(STATES, key=len, reverse=True):
            if f" {name}" in low or f"{name}," in low:
                low = low.replace(name, " ")
                if STATES[name] not in out:
                    out.append(STATES[name])
    return out[:2]


def _bytes(url: str) -> bytes:
    from services import document_fetch
    hit = document_fetch.cached(url)
    if hit and hit.get("fetched_at", "")[:10] >= (date.today() - timedelta(days=30)).isoformat():
        return hit["body"]
    status, head, body, final = document_fetch._get(url, document_fetch.headers(pdf=False), retries=1, max_bytes=80_000_000)
    if status >= 400:
        raise LookupError(f"HTTP {status}")
    if body[:2] == b"PK":   # keep only a real workbook: a cached error page would hide the month for 30 days
        document_fetch.store(url, body, str(head.get("content-type") or ""), final, "direct")
    return body


def eia_month_urls(as_of: str = "", back: int = 5) -> list[tuple[str, str]]:
    """(label, url) for the months before as-of. EIA publishes a month's file late in the following month, so a
    blind run starts two months back: the file for the month just before as-of was not yet public."""
    d = datetime.fromisoformat(as_of[:10]).date() if as_of else date.today()
    year, month = d.year, d.month
    if as_of:
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    out = []
    for _ in range(back):
        month -= 1
        if month == 0:
            year, month = year - 1, 12
        out.append((f"{MONTHS[month - 1].title()} {year}", EIA_860M.format(month=MONTHS[month - 1], year=year)))
    return out


def _num(value: str) -> float:
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return 0.0


def planned_by_state(data: bytes, state: str, start_year: int, years: int = 3) -> dict[str, Any]:
    """Planned generators in one state from the 'Planned' sheet: MW by status group, planned to start in
    [start_year, start_year + years]."""
    from services import xlsx_rows
    sheet = next((n for n in xlsx_rows.sheet_names(data) if n.strip().casefold() == "planned"), "Planned")
    header: list[str] = []
    col: dict[str, int] = {}
    by_group: dict[str, float] = {}
    units, plants = 0, []
    for row in xlsx_rows.rows(data, sheet):
        if not header:
            low = [c.casefold() for c in row]
            if any("plant state" in c for c in low) and any("nameplate" in c for c in low):
                header = low
                for key, needle in (("state", "plant state"), ("county", "county"), ("plant", "plant name"),
                                    ("mw", "nameplate capacity"), ("tech", "technology"),
                                    ("year", "planned operation year"), ("status", "status")):
                    col[key] = next((i for i, c in enumerate(low) if needle in c), -1)
            continue
        get = lambda k: row[col[k]] if 0 <= col.get(k, -1) < len(row) else ""
        if get("state").strip().upper() != state:
            continue
        year = int(_num(get("year")))
        if year and not (start_year <= year <= start_year + years):
            continue
        status = re.sub(r"[()]", "", get("status").split(")")[0] if get("status").startswith("(") else get("status")).strip().upper()
        group = STATUS_GROUPS.get(status.split()[0] if status else "", "other")
        mw = _num(get("mw"))
        by_group[group] = by_group.get(group, 0.0) + mw
        units += 1
        plants.append((mw, get("plant"), get("county"), get("tech"), year, group))
    plants.sort(reverse=True)
    return {"state": state, "units": units, "mw": round(sum(by_group.values()), 1),
            "by_group": {k: round(v, 1) for k, v in sorted(by_group.items(), key=lambda x: -x[1])},
            "largest": plants[:3], "found_header": bool(header)}


def eia_records(states: Sequence[str], as_of: str = "", get_bytes=None) -> list[dict[str, Any]]:
    get_bytes = get_bytes or _bytes
    data, label, url = b"", "", ""
    for label, url in eia_month_urls(as_of):
        try:
            data = get_bytes(url)
            if data[:2] == b"PK":   # an .xlsx is a zip; an HTML error page is not
                break
        except Exception:
            continue
        data = b""
    if not data:
        return []
    start = (datetime.fromisoformat(as_of[:10]).date() if as_of else date.today()).year
    from services.story_base_rates import record
    out = []
    for state in states:
        got = planned_by_state(data, state, start)
        if not got["found_header"] or not got["units"]:
            continue
        groups = "; ".join(f"{g} {mw:,.0f} MW" for g, mw in got["by_group"].items())
        biggest = "; ".join(f"{p[1]} ({p[2]} County, {p[3]}, {p[0]:,.0f} MW, {p[4] or 'year not stated'}, {p[5]})"
                            for p in got["largest"])
        text = (f"EIA-860M ({label}, planned generators): {state} has {got['units']} planned units, "
                f"{got['mw']:,.0f} MW, due to start {start}-{start + 3} - {groups}. Largest: {biggest}. Planned is "
                "not built: compare with the LBNL withdrawal rate.")
        out.append(record("EIA860M", text, {"url": url, "title": f"EIA-860M {label}"},
                          {"eia_860m": {k: got[k] for k in ("state", "units", "mw", "by_group")}}))
    return out


def records(story_type: str, text: str, view: Mapping[str, Any] | None = None, as_of: str = "") -> list[dict[str, Any]]:
    if story_type not in {"earnings", "launch", "export", "merger"} or not _TRIGGER.search(text):
        return []
    out: list[dict[str, Any]] = []
    found: list[dict[str, str]] = []
    epoch_error: Exception | None = None
    names = [n for n in (view or {}).get("story_names") or [] if n]
    if not as_of and names:   # the Epoch dataset is today's, with no history: a blind run cannot use it
        try:
            found = matches(_download(EPOCH_DATA_CENTERS), names)
        except Exception as error:   # still try EIA; the failure is reported below if nothing else came back
            epoch_error = error
    states = states_in(text, found)
    if states:   # v13.42.1: planned generation in the site's state (monthly files are kept, so blind runs work)
        try:
            out += eia_records(states, as_of)
        except Exception:
            pass
    if not found:
        if epoch_error is not None and not out:
            raise epoch_error   # shown in base_rate_receipt["failed"], as in v13.42
        return out
    from services.story_base_rates import record
    lines = [f"{r['site']} - {r['power'] or 'power not stated'}; {r['status'] or 'status not stated'}" for r in found]
    text_out = ("Epoch AI data-centre dataset (satellite imagery, permits, public documents; CC BY 4.0), sites matching "
                "the story's companies: " + " || ".join(lines) + ". Compare announced capacity with what is built "
                "and powered; most queued generation capacity never reaches operation (LBNL).")
    return [record("CAPACITY", text_out, {"url": "https://epoch.ai/data/data-centers", "title": "Epoch AI data centres"})] + out
