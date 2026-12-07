"""One-call pre-check before spending a Deep run (v6.19).

Makes ONE Google-grounded Gemini call and fetches ONE returned page, then
reports whether your API key and model support Google Search grounding and
whether the fetched page yields a publication date. Cost: one grounded prompt
(it may run one or two Google queries) and no other model calls.

Usage (project folder, venv active):
    python check_setup.py
"""

from __future__ import annotations

import sys


def source_settings() -> list[str]:
    """v13.40.2: SEC EDGAR refuses requests without a contact email in the User-Agent (SEC fair-access rule), so
    earnings, merger and export stories would run without their filings and be marked degraded with no hint why.
    Values are read from the environment (.env is loaded into it); only whether they are set is printed."""
    import os
    try:
        from services import project_env   # loads .env into the environment without printing values
        project_env.load() if hasattr(project_env, "load") else None
    except Exception:
        pass
    out = []
    agent = os.getenv("SEC_USER_AGENT", "").strip()
    if "@" in agent:
        out.append("OK    SEC_USER_AGENT is set (SEC filings and XBRL figures can be read).")
    else:
        out.append("WARN  SEC_USER_AGENT is not set: earnings, merger and export stories cannot read SEC filings and "
                   "will be marked degraded. Add one line to .env with your name and a real email, e.g.\n"
                   '      SEC_USER_AGENT="Your Name your-email@example.com"')
    if os.getenv("REGULATIONS_GOV_KEY", "").strip():
        out.append("OK    REGULATIONS_GOV_KEY is set (comment dockets can be read).")
    else:
        out.append("INFO  REGULATIONS_GOV_KEY not set (optional): regulation stories skip comment dockets. A free key "
                   "comes from api.data.gov; add REGULATIONS_GOV_KEY=... to .env.")
    return out


def main() -> int:
    try:   # v13.38: required - legal stories cannot release without a filing that was read
        import pypdf  # noqa: F401
        print("OK    pypdf installed (court filings can be read).")
    except ImportError:
        print("FAIL  pypdf is not installed: pip install -r requirements.txt")
        return 1
    for line in source_settings():   # v13.40.2: settings the primary-document readers need (warnings, not failures)
        print(line)
    from services.gemini_llm_service import GeminiLLMService
    from services.grounded_search import GeminiGroundedSearch
    from services.source_fetch_service import SourceFetchService

    try:
        llm = GeminiLLMService()
    except Exception as error:
        print(f"FAIL  Gemini service could not start: {type(error).__name__}: {error}")
        return 1
    search = GeminiGroundedSearch(llm, max_calls=1)
    print(f"Search model: {search.model_name}")
    if not search.available:
        print("FAIL  This google-genai SDK has no Google Search tool. Update it: pip install -U google-genai")
        return 1
    result = search.search("central bank interest rate decision", timeout_seconds=40)
    stats = result["provider_stats"].get("gemini_search", {})
    if stats.get("status") != "ok":
        print(f"FAIL  Google-grounded call failed: {stats}. Check that the key's project allows "
              f"Search grounding for {search.model_name}, or set GEMINI_SEARCH_MODEL to a model on Google's list.")
        return 1
    print(f"OK    Google Search grounding works: {len(result['results'])} links, "
          f"{len(search.web_search_queries)} Google queries run.")
    if not result["results"]:
        print("WARN  No links returned for the test query; grounding works but returned no sources.")
        return 0
    fetcher = SourceFetchService()
    for item in result["results"][:3]:
        try:
            page = fetcher.fetch(item["url"])
        except Exception as error:
            print(f"WARN  Could not fetch {item.get('title') or item['url'][:60]}: {type(error).__name__}")
            continue
        metadata = page.get("metadata") or {}
        published = page.get("published_at") or metadata.get("published_at") or ""
        text = page.get("text_content") or ""
        print(f"OK    Fetched {page.get('canonical_url') or item['url']}")
        print(f"      text: {len(text)} characters; publication date: {published or 'NOT FOUND'}")
        if published:
            print("OK    Pages from Google links can become evidence. You can run Deep.")
        else:
            print("WARN  This page had no date tag; such pages are only used for policy facts that "
                  "state an in-force date. Try running Deep; the log line gap_research= will show yields.")
        return 0
    print("WARN  None of the returned pages could be fetched (they may block automated access).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
