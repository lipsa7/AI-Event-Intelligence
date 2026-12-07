"""Early-access poller: see official documents before commentary does, and log when (v13.42, 7 Dec 2026).

    python tools/early_poller.py --once            # one pass over every feed
    python tools/early_poller.py --every 15        # a pass every 15 minutes until stopped (Ctrl+C)
    python tools/early_poller.py --report          # what was first seen, per feed, and the lead over the app's news

Research report of 7 Dec ("Data Sources ..."), Topic 2 and recommendation 2: poll every 10-15 minutes -
* Federal Register public inspection (/public-inspection-documents/current.json; regular filings go on display at
  8:45 a.m. ET for the next day's issue, special filings can be days earlier; keyless);
* OIRA "rules currently under review" (reginfo.gov XML, updated daily - a rule at OIRA is close to final);
* SEC EDGAR submissions for a watch list of AI-relevant companies (the SEC: "a typical processing delay of less
  than a second"; 10 requests a second, User-Agent with an email - SEC_USER_AGENT);
* PACER RSS for N.D. Cal., S.D.N.Y., D.D.C. and D. Del. (free; some courts publish partial feeds or none);
* arXiv RSS for cs.AI, cs.CL, cs.LG (no more than one request every three seconds);
* v13.42.1: Hugging Face - new model repositories of watched labs (/api/models?author=X&sort=createdAt&direction=-1,
  keyless); the UK CMA case finder's Atom feed (www.gov.uk/cma-cases.atom); the EDGAR watch list widened from 25
  name prefixes to about 100 tickers (chips, cloud, AI software, data-centre landlords and power).
Each new item is logged once with the time it was first seen (data/early_access_log.jsonl). The report says no
public source measures head start against expert commentary, so --report compares the first-seen time with the
earliest publication time of any record in the app's evidence database that mentions the same document number,
accession or link: after 4-6 weeks that is the app's own evidence of which feeds beat the "already said" problem.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

LOG = ROOT / "data" / "early_access_log.jsonl"
PUBLIC_INSPECTION = "https://www.federalregister.gov/api/v1/public-inspection-documents/current.json"
OIRA_UNDER_REVIEW = "https://www.reginfo.gov/public/do/XMLViewFileAction?f=EO_RULES_UNDER_REVIEW.xml"
# PACER RSS is published per court at /cgi-bin/rss_outside.pl; not every court publishes a full feed
PACER_COURTS = {"cand": "https://ecf.cand.uscourts.gov/cgi-bin/rss_outside.pl",
                "nysd": "https://ecf.nysd.uscourts.gov/cgi-bin/rss_outside.pl",
                "dcd": "https://ecf.dcd.uscourts.gov/cgi-bin/rss_outside.pl",
                "ded": "https://ecf.ded.uscourts.gov/cgi-bin/rss_outside.pl"}
ARXIV = {c: f"https://rss.arxiv.org/rss/{c}" for c in ("cs.AI", "cs.CL", "cs.LG")}
CMA_ATOM = {"cases": "https://www.gov.uk/cma-cases.atom"}
HF_MODELS = "https://huggingface.co/api/models?author={author}&sort=createdAt&direction=-1&limit=20"
HF_AUTHORS = ("openai", "meta-llama", "google", "mistralai", "Qwen", "deepseek-ai", "microsoft", "nvidia", "xai-org",
              "allenai", "CohereLabs", "ibm-granite", "apple", "amazon", "moonshotai", "zai-org", "MiniMaxAI",
              "black-forest-labs", "stabilityai", "tencent")
# v13.42.1: tickers (matched exactly in SEC's company_tickers.json) - chips and equipment, cloud and platforms, AI
# software, servers and networking, data-centre landlords and power suppliers named in data-centre stories
WATCH_TICKERS = ("NVDA", "AMD", "INTC", "AVGO", "QCOM", "ARM", "TSM", "ASML", "MU", "MRVL", "AMAT", "LRCX", "KLAC",
                 "SNPS", "CDNS", "TXN", "ADI", "NXPI", "ON", "MCHP", "GFS", "SMCI", "DELL", "HPE", "HPQ", "ANET", "CSCO",
                 "CIEN", "COHR", "LITE", "CRDO", "ALAB", "VRT", "ETN", "MSFT", "GOOGL", "META", "AMZN", "AAPL", "ORCL",
                 "IBM", "CRM", "NOW", "ADBE", "SNOW", "PLTR", "MDB", "DDOG", "NET", "CRWD", "PANW", "ZS", "OKTA", "INTU",
                 "WDAY", "TEAM", "SHOP", "UBER", "TSLA", "BABA", "BIDU", "PDD", "JD", "TCEHY", "SAP", "ACN", "INFY",
                 "CRWV", "NBIS", "APLD", "IREN", "CIFR", "WULF", "CORZ", "EQIX", "DLR", "AMT", "IRM", "CEG", "VST",
                 "TLN", "NRG", "NEE", "D", "SO", "DUK", "AEP", "EXC", "ENTG", "ONTO", "TER", "AMKR", "WOLF", "SOUN",
                 "AI", "PATH", "U", "RBLX", "DUOL", "APP", "TTD", "GTLB", "ESTC")
WATCH = ("NVIDIA", "MICROSOFT", "ALPHABET", "META PLATFORMS", "AMAZON COM", "ORACLE", "ADVANCED MICRO DEVICES",
         "COREWEAVE", "BROADCOM", "INTEL", "APPLE", "TAIWAN SEMICONDUCTOR", "ASML", "PALANTIR", "SUPER MICRO",
         "MICRON", "SALESFORCE", "IBM", "DELL", "TESLA", "QUALCOMM", "ARM HOLDINGS", "SNOWFLAKE", "SERVICENOW", "ADOBE")
AI_WORDS = re.compile(r"artificial intelligence|\bAI\b|machine learning|chatbot|OpenAI|Anthropic|Nvidia|algorithm|"
                      r"export|semiconductor|Entity List|data cent", re.I)
SEC_FORMS = {"8-K", "10-Q", "10-K", "S-1", "S-4", "425", "SC 13D", "DEFM14A"}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def seen_keys() -> set[str]:
    if not LOG.exists():
        return set()
    return {json.loads(line).get("key", "") for line in LOG.read_text(encoding="utf-8").splitlines() if line.strip()}


def log(items: list[dict], seen: set[str]) -> int:
    new = [i for i in items if i["key"] not in seen]
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        for item in new:
            handle.write(json.dumps(dict(item, first_seen=now()), ensure_ascii=False) + "\n")
            seen.add(item["key"])
    return len(new)


def _text(url: str, headers: dict | None = None) -> str:
    from services import document_fetch
    status, _, body, _ = document_fetch._get(url, headers or document_fetch.headers(pdf=False), retries=2)
    if status >= 400:
        raise LookupError(f"HTTP {status}")
    return body.decode("utf-8", errors="replace")


def public_inspection() -> list[dict]:
    data = json.loads(_text(PUBLIC_INSPECTION))
    out = []
    for r in data.get("results") or []:
        title = str(r.get("title") or "")
        agencies = ", ".join(a.get("name", "") if isinstance(a, dict) else str(a) for a in r.get("agencies") or [])
        out.append({"key": "FR-PI:" + str(r.get("document_number")), "feed": "federal_register_public_inspection",
                    "id": r.get("document_number"), "title": title[:200], "agency": agencies[:120],
                    "type": r.get("type"), "filing": r.get("filing_type"), "publication_date": r.get("publication_date"),
                    "url": r.get("html_url"), "ai_relevant": bool(AI_WORDS.search(title + " " + agencies))})
    return out


def oira() -> list[dict]:
    from services.story_base_rates import oira_reviews
    return [{"key": "OIRA:" + r["rin"] + ":" + r["received"], "feed": "oira_under_review", "id": r["rin"],
             "title": r["title"], "agency": r["agency"], "received": r["received"], "stage": r["stage"],
             "url": "https://www.reginfo.gov/public/do/eoPackageMain", "ai_relevant": bool(AI_WORDS.search(r["title"]))}
            for r in oira_reviews(_text(OIRA_UNDER_REVIEW))]


def edgar() -> list[dict]:
    from services import primary_sources
    headers = primary_sources.sec_headers()
    if headers is None:
        raise PermissionError("SEC_USER_AGENT not set")
    table = primary_sources._get_json(primary_sources.SEC_TICKERS, headers, 24 * 7, ("sec", 0.15))
    rows = list(table.values()) if isinstance(table, dict) else list(table or [])
    by_ticker = {str(r.get("ticker", "")).upper(): int(r["cik_str"]) for r in rows if r.get("cik_str") is not None}
    ciks = [by_ticker[t] for t in WATCH_TICKERS if t in by_ticker]
    ciks += [int(r["cik_str"]) for w in WATCH for r in rows if str(r.get("title", "")).upper().startswith(w)]
    out = []
    unique = list(dict.fromkeys(ciks))
    for cik in unique:
        time.sleep(0.15)
        try:   # review of v13.42.7: one company that fails no longer ends the whole EDGAR pass
            data = json.loads(_text(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", headers))
        except Exception as error:
            _fail("edgar", f"CIK {cik}", error)
            continue
        recent = (data.get("filings") or {}).get("recent") or {}
        for i, form in enumerate((recent.get("form") or [])[:20]):
            if form not in SEC_FORMS:
                continue
            accession = recent["accessionNumber"][i]
            out.append({"key": "SEC:" + accession, "feed": "edgar", "id": accession, "title": f"{data.get('name')} {form}",
                        "filed": (recent.get("filingDate") or [""])[i], "accepted": (recent.get("acceptanceDateTime") or [""] * (i + 1))[i],
                        "items": (recent.get("items") or [""] * (i + 1))[i],
                        "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/",
                        "ai_relevant": True})
    _all_failed("edgar", len(unique))
    return out


# v13.42.7 (bug check of 7 Dec): a feed that could not be read used to be skipped silently, so a blocked or broken
# source showed as "0 new" - indistinguishable from a quiet day. Failures are now counted per source group; when every
# source of a group fails the pass reports "failed", and a partial failure is shown beside the count.
_FAILED: dict[str, list[str]] = {}


def _fail(name: str, label: str, error: Exception) -> None:
    _FAILED.setdefault(name, []).append(f"{label}: {str(error)[:60] or type(error).__name__}")


def _all_failed(name: str, total: int) -> None:
    errors = _FAILED.get(name) or []
    if total and len(errors) >= total:
        raise RuntimeError(f"all {total} sources failed ({errors[0]})")


def rss(feeds: dict[str, str], name: str, gap: float) -> list[dict]:
    out = []
    for label, url in feeds.items():
        try:
            root = ET.fromstring(_text(url))
        except Exception as error:
            _fail(name, label, error)
            continue
        atom = "{http://www.w3.org/2005/Atom}"
        for item in list(root.iter("item")) + list(root.iter(atom + "entry")):   # RSS items and Atom entries
            title = (item.findtext("title") or item.findtext(atom + "title") or "").strip()
            link = (item.findtext("link") or "").strip()
            if not link:
                node = item.find(atom + "link")
                link = (node.get("href", "") if node is not None else "").strip()
            when = item.findtext("pubDate") or item.findtext(atom + "updated") or item.findtext(atom + "published") or ""
            summary = item.findtext("description") or item.findtext(atom + "summary") or ""
            out.append({"key": f"{name}:{link or title}", "feed": f"{name}_{label}", "id": link, "title": title[:200],
                        "published": when, "url": link,
                        "ai_relevant": bool(AI_WORDS.search(title + " " + summary[:400]))})
        time.sleep(gap)
    _all_failed(name, len(feeds))
    return out


def huggingface(authors=HF_AUTHORS, gap: float = 0.5) -> list[dict]:
    """New model repositories of watched labs, newest first (keyless Hub API)."""
    out = []
    for author in authors:
        try:
            data = json.loads(_text(HF_MODELS.format(author=author)))
        except Exception as error:
            _fail("huggingface", author, error)
            continue
        for m in data if isinstance(data, list) else []:
            repo = str(m.get("id") or m.get("modelId") or "")
            if not repo:
                continue
            out.append({"key": "HF:" + repo, "feed": "huggingface_new_models", "id": repo, "title": repo,
                        "created": m.get("createdAt", ""), "url": f"https://huggingface.co/{repo}",
                        "ai_relevant": True})
        time.sleep(gap)
    _all_failed("huggingface", len(authors))
    return out


def one_pass() -> dict[str, int | str]:
    seen, out = seen_keys(), {}
    for name, fetch in (("public_inspection", public_inspection), ("oira", oira), ("edgar", edgar),
                        ("pacer", lambda: rss(PACER_COURTS, "pacer", 1.0)), ("arxiv", lambda: rss(ARXIV, "arxiv", 3.1)),
                        ("huggingface", huggingface), ("cma", lambda: rss(CMA_ATOM, "cma", 1.0))):
        _FAILED.pop(name, None)
        try:
            out[name] = log(fetch(), seen)
            partial = _FAILED.get(name) or []
            if partial:   # some sources of the group failed: say so beside the count
                out[name] = f"{out[name]} new; {len(partial)} source(s) failed ({partial[0]})"
        except Exception as error:
            out[name] = "failed: " + (str(error)[:80] or type(error).__name__)
    return out


def report() -> int:
    if not LOG.exists():
        print("Nothing logged yet: run with --once or --every 15.")
        return 0
    items = [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines() if line.strip()]
    feeds: dict[str, list[dict]] = {}
    for item in items:
        feeds.setdefault(item["feed"], []).append(item)
    print(f"{len(items)} items logged since {min(i['first_seen'] for i in items)}")
    for feed, rows in sorted(feeds.items()):
        print(f"  {feed}: {len(rows)} ({sum(1 for r in rows if r.get('ai_relevant'))} AI-relevant)")
    leads = []
    db = ROOT / "data" / "event_intelligence.db"
    if db.exists():
        con = sqlite3.connect(str(db))
        tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
        table = next((t for t in tables if "evidence" in t.lower()), "")
        if table:
            cols = [r[1] for r in con.execute(f"pragma table_info({table})")]
            text_col = next((c for c in cols if c in {"text", "claim", "source_excerpt"}), "")
            date_col = next((c for c in cols if "published" in c), "")
            if text_col and date_col:
                for item in [i for i in items if i.get("ai_relevant") and i.get("id")][:300]:
                    row = con.execute(f"select min({date_col}) from {table} where {text_col} like ?",
                                      (f"%{item['id']}%",)).fetchone()
                    if row and row[0]:
                        try:
                            first_news = datetime.fromisoformat(str(row[0]).replace("Z", "+00:00"))
                            seen = datetime.fromisoformat(item["first_seen"])
                            if first_news.tzinfo is None:
                                first_news = first_news.replace(tzinfo=timezone.utc)
                            leads.append(((first_news - seen).total_seconds() / 3600, item))
                        except ValueError:
                            continue
    if leads:
        print("\nLead of first sight over the first record in the app's evidence that mentions it (hours):")
        for hours, item in sorted(leads, key=lambda x: -x[0])[:20]:
            print(f"  {hours:+.1f} h  {item['feed']}  {item['title'][:90]}")
    else:
        print("\nNo logged item is mentioned yet in the app's evidence database; the lead appears once runs cover them.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--every", type=int, default=0, help="minutes between passes")
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    try:
        from services import project_env
        project_env.load()
    except Exception:
        pass
    if args.report:
        return report()
    if args.every:
        while True:
            print(now(), one_pass())
            time.sleep(max(5, args.every) * 60)
    print(now(), one_pass())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
