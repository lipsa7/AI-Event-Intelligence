"""Web search through Gemini's Google Search grounding (v6.18).

Why: the free news providers cannot reach the past (NewsAPI's free plan covers
about one month, RSS only current items, GDELT article lists only recent
months and often rate-limits), and none of them look for regulations,
incentives or dependencies on demand. Gemini's "Grounding with Google Search"
tool searches the open web and returns the pages it used
(groundingMetadata.groundingChunks[].web.uri/title).

Only the returned LINKS are used. Every page is then fetched by the existing
SourceFetchService and reviewed by HypothesisEvidenceService._process_source,
which requires an exact quote from the fetched text, a publication date, and
(for a past case) a dated passage and a quoted outcome. Nothing the search
model writes is used as evidence.

Grounded PROMPTS are capped per run (GROUNDED_SEARCH_MAX_CALLS, default 30 since
v6.24: with 6 gap searches per development plus follow-ups, the old cap of 12
was spent before the third development, which then got no searches at all, and
the expert-commentary search for the second never ran - replay
RUN-FB8AB22DBDD548B5BB6D4898).
One grounded prompt may run more than one Google query, and each query can be
billed; the queries Google actually ran (webSearchQueries) are counted and
logged.
"""

from __future__ import annotations

import concurrent.futures
import logging
import os
import re
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

logger = logging.getLogger("event_intelligence." + __name__)

VERSION = "grounded-search-v1.5"

# Models Google lists as supporting the google_search tool (Gemini API docs,
# "Grounding with Google Search", checked 2026-10-09). The extraction model
# may be one that is not listed (e.g. gemini-3.1-flash-lite), so search uses
# GEMINI_SEARCH_MODEL, else this default.
SEARCH_CAPABLE_MODELS = frozenset({
    "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite",
    "gemini-3.1-pro-preview", "gemini-3-flash-preview", "gemini-2.5-pro", "gemini-2.5-flash",
    "gemini-2.5-flash-lite", "gemini-2.0-flash",
})
DEFAULT_SEARCH_MODEL = "gemini-3.5-flash-lite"


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split()).strip()


def _env_int(name: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(os.getenv(name, default))))
    except (TypeError, ValueError):
        return default


# v6.24: pages that are not readable articles (video, social posts). In replay
# RUN-FB8AB22DBDD548B5BB6D4898 three of ten gap-research slots for one
# development went to YouTube videos.
NON_ARTICLE_HOSTS = ("youtube.com", "youtu.be", "tiktok.com", "instagram.com", "facebook.com", "x.com",
                     "twitter.com", "reddit.com", "pinterest.com", "vimeo.com", "spotify.com", "podcasts.apple.com")


NON_ARTICLE_NAMES = frozenset({"youtube", "youtu.be", "tiktok", "instagram", "facebook", "x", "twitter", "reddit",
                               "pinterest", "vimeo", "spotify", "apple podcasts"})


def is_article_source(result: Mapping[str, Any]) -> bool:
    """False for video/social pages. Grounded results carry the site in `title`
    (the URL is a Google redirect), so both are checked."""
    from urllib.parse import urlparse
    host = (urlparse(_clean(result.get("url"))).hostname or "").casefold()
    title = _clean(result.get("title")).casefold()
    for blocked in NON_ARTICLE_HOSTS:
        if host == blocked or host.endswith("." + blocked) or title == blocked or title.endswith("." + blocked):
            return False
    # v6.30.3: the shared source-credibility block list (social media, forums, user pages).
    from services import source_credibility as credibility
    if credibility.is_blocked(host) or ("." in title and credibility.is_blocked(title)):
        return False
    # v6.25 (GPT review): grounding titles can be the site NAME ("YouTube", "Reddit").
    return title not in NON_ARTICLE_NAMES


def _blind_suffix() -> str:
    """v13.35 (services/blind_mode.py): in a blind run, every grounded prompt asks for sources up to the as-of
    date and names the blocked sites."""
    try:
        from services import blind_mode
        return blind_mode.prompt_suffix()
    except Exception:
        return ""


def _blind_filter(rows: list) -> list:
    try:
        from services import blind_mode
        return blind_mode.filter_rows(rows)
    except Exception:
        return rows


# v13.43 (cost): grounded calls were counted on the call ceiling but their tokens were never recorded, and the
# Google searches they run were not counted against the 5,000 free a month (ai.google.dev/pricing, read 14 Dec
# 2026: "5,000 free search requests per month (shared across all Gemini 3.x models), then $14 per 1,000").
import threading as _threading
_SEARCH_LOCK = _threading.Lock()
SEARCH_USAGE_FILE = Path(__file__).resolve().parents[1] / "data" / "google_search_usage.json"


# v13.52 (REQUIREMENTS.md R26): what happened to the free-form grounded answers this run
ANSWER_STATS = {"asked": 0, "first try": 0, "search-first retry": 0, "stronger model": 0, "plain search": 0,
                "never searched": 0, "failed": 0}
ANSWER_STEPS: list[dict[str, Any]] = []   # per question: what was asked, whether it had sources, which step got them
DEFAULT_RETRY_MODEL = "gemini-3.6-flash"   # the model in Google's own grounding example (ai.google.dev, google-search)
SEARCH_FIRST = ("Run a Google Search before answering and answer only from what the search returns; if the search "
                "finds nothing, say NOT FOUND.\n")
RETRY_CALLS = 3   # at worst per answer: search-first retry, stronger model, plain search


def reset_answer_stats() -> None:
    """v13.52.1: called at each run's start (gemini_llm_service.reset_run_counters)."""
    for k in ANSWER_STATS:
        ANSWER_STATS[k] = 0
    ANSWER_STEPS.clear()


def _count_step(step: str) -> None:
    ANSWER_STATS[step] = ANSWER_STATS.get(step, 0) + 1


def _log_step(prompt: str, step: str, found: bool) -> None:
    ANSWER_STEPS.append({"question": short_query(prompt)[:120], "sources": found, "step": step})


def short_query(prompt: str) -> str:
    """The question in a few words, for the plain search: instructions and the row format dropped."""
    text = _clean(str(prompt).replace(SEARCH_FIRST.strip(), ""))
    text = re.sub(r"^(?:using web search,?\s*|as of \d{4}-\d{2}-\d{2},?\s*)+", "", text, flags=re.I)
    text = re.split(r"\s(?:One line per|Only cases|No other text|No commentary|exactly:)", text)[0]
    return " ".join(text.split()[:30])


def search_retry_on() -> bool:
    """One retry for an answer that came back without searching (EVENT_INTELLIGENCE_SEARCH_RETRY, default on)."""
    return os.getenv("EVENT_INTELLIGENCE_SEARCH_RETRY", "1").strip().casefold() not in {"0", "false", "no"}


def search_retry_model() -> str:
    return _clean(os.getenv("GEMINI_SEARCH_RETRY_MODEL")) or DEFAULT_RETRY_MODEL


def search_check_line() -> str:
    st = ANSWER_STATS
    if not st["asked"]:
        return ""
    found = st["asked"] - st["never searched"] - st["failed"]
    line = (f"SEARCH CHECK: {found} of {st['asked']} search questions came back with sources (first try "
            f"{st['first try']}, search-first retry {st['search-first retry']}, stronger model {st['stronger model']}, "
            f"plain search {st['plain search']}); {st['never searched']} never searched and {st['failed']} failed - "
            f"their rows were not used.")
    lines = [("WARNING - " + line) if st["never searched"] + st["failed"] else line]
    lines += [f"  {'sources' if r['sources'] else 'NO SOURCES'} ({r['step']}): {r['question']}" for r in ANSWER_STEPS]
    return "\n".join(lines)


def searches_this_month() -> int:
    from datetime import datetime, timezone
    try:
        data = json.loads(SEARCH_USAGE_FILE.read_text(encoding="utf-8"))
        return int((data or {}).get(datetime.now(timezone.utc).strftime("%Y-%m")) or 0)
    except Exception:
        return 0


def _account(model: str, response: Any) -> None:
    try:
        from services.gemini_llm_service import _usage_metadata, record_usage
        record_usage(model, _usage_metadata(response))
    except Exception:
        pass
    try:
        n = len(GeminiGroundedSearch.executed_queries(response) or [])
    except Exception:
        n = 0
    if n <= 0 or os.getenv("PYTEST_CURRENT_TEST"):
        return
    from datetime import datetime, timezone
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    with _SEARCH_LOCK:
        try:
            data = json.loads(SEARCH_USAGE_FILE.read_text(encoding="utf-8")) if SEARCH_USAGE_FILE.exists() else {}
            if not isinstance(data, dict):
                data = {}
        except Exception:
            data = {}
        try:
            data = {k: v for k, v in data.items() if k == month}
            data[month] = int(data.get(month) or 0) + n
            SEARCH_USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = SEARCH_USAGE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp, SEARCH_USAGE_FILE)
        except Exception:
            pass


class GeminiGroundedSearch:
    """search(query, from_date=, to_date=, max_results=) -> {"results": [...], "provider_stats": {...}}"""

    def __init__(self, llm: Any, *, max_calls: int | None = None, model_name: str = "") -> None:
        self.llm = llm
        self.client = getattr(llm, "_client", None)
        self.types = getattr(llm, "_types", None)
        # v6.19: one fixed, cheap, search-capable model (or GEMINI_SEARCH_MODEL),
        # so check_setup.py tests exactly the model the run will use.
        self.model_name = _clean(model_name or os.getenv("GEMINI_SEARCH_MODEL")) or DEFAULT_SEARCH_MODEL
        self.max_calls = max_calls if max_calls is not None else _env_int("GROUNDED_SEARCH_MAX_CALLS", 30, 0, 100)
        self.exhausted_queries: list[str] = []
        self.calls = 0
        self.failures: list[str] = []
        self.web_search_queries: list[str] = []

    @property
    def available(self) -> bool:
        return bool(
            self.client is not None and self.types is not None and self.model_name
            and hasattr(self.types, "Tool") and hasattr(self.types, "GoogleSearch")
            and self.calls < self.max_calls
        )

    def _prompt(self, query: str, from_date: str, to_date: str) -> str:
        window = ""
        if from_date or to_date:
            window = (f" Prefer sources published between {from_date[:10] or 'any time'} and "
                      f"{to_date[:10] or 'now'}.")
        return (
            "Search the web for news articles, official documents or regulator pages about: "
            f"{query}.{window} List the most relevant sources with one line each on what they report. "
            "Do not answer from memory."
        ) + _blind_suffix()

    DEFAULT_TIMEOUT_SECONDS = 30.0

    def search(self, query: str, *, max_results: int = 4, from_date: str = "", to_date: str = "",
               timeout_seconds: float | None = None, **_: Any) -> dict[str, Any]:
        """v13.37: recorded or replayed (services/replay_cache.py)."""
        from services import replay_cache
        if replay_cache.mode():
            k = replay_cache.key("grounded-search", self.model_name, query, max_results, from_date, to_date, _blind_suffix())
            return replay_cache.wrap("grounded", k, lambda: self._search_live(query, max_results=max_results,
                                     from_date=from_date, to_date=to_date, timeout_seconds=timeout_seconds), query)
        return self._search_live(query, max_results=max_results, from_date=from_date, to_date=to_date,
                                 timeout_seconds=timeout_seconds)

    def _search_live(self, query: str, *, max_results: int = 4, from_date: str = "", to_date: str = "",
                     timeout_seconds: float | None = None, **_: Any) -> dict[str, Any]:
        query = _clean(query)
        if not query or not self.available:
            status = "disabled" if self.calls >= self.max_calls else "unavailable"
            if status == "disabled" and query:
                # v6.24: say so loudly - a spent budget looks like "no evidence exists".
                self.exhausted_queries.append(query)
                if len(self.exhausted_queries) == 1:
                    logger.warning("grounded_search_budget_exhausted calls=%s max_calls=%s first_unsearched=%r",
                                   self.calls, self.max_calls, query[:120])
            return {"results": [], "provider_stats": {"gemini_search": {"status": status, "outcome": status.upper()}}}
        self.calls += 1
        try:
            timeout = float(timeout_seconds) if timeout_seconds else self.DEFAULT_TIMEOUT_SECONDS
        except (TypeError, ValueError):
            timeout = self.DEFAULT_TIMEOUT_SECONDS
        timeout = max(1.0, timeout) if timeout_seconds is None else max(0.01, timeout)
        try:
            config_kwargs: dict[str, Any] = {
                "tools": [self.types.Tool(google_search=self.types.GoogleSearch())],
                "temperature": 0.0,
            }
            http_options = getattr(self.types, "HttpOptions", None)
            if http_options is not None:
                # google-genai request timeout is in milliseconds.
                config_kwargs["http_options"] = http_options(timeout=max(1, int(timeout * 1000)))
            config = self.types.GenerateContentConfig(**config_kwargs)
            # Wall-clock bound as well, in case the transport ignores the
            # request timeout: the run never waits longer than `timeout`.
            from services.gemini_llm_service import consume_call
            consume_call()   # v6.36.2: grounded searches count toward an optional call ceiling too
            pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            future = pool.submit(self.client.models.generate_content, model=self.model_name,
                                 contents=self._prompt(query, from_date, to_date), config=config)
            try:
                response = future.result(timeout=timeout)
            finally:
                pool.shutdown(wait=False)
            _account(self.model_name, response)
        except concurrent.futures.TimeoutError:
            self.failures.append("TimeoutError")
            logger.warning("Grounded search timed out after %.1fs", timeout)
            return {"results": [], "provider_stats": {"gemini_search": {
                "status": "failed", "outcome": "TIMEOUT", "error": "TimeoutError"}}}
        except Exception as error:
            self.failures.append(type(error).__name__)
            logger.warning("Grounded search failed: %s", type(error).__name__)
            return {"results": [], "provider_stats": {"gemini_search": {
                "status": "failed", "outcome": "FAILED", "error": type(error).__name__}}}
        results = [r for r in self.links(response) if is_article_source(r)]
        results = _blind_filter(results)[: max(1, int(max_results or 4))]   # v13.35: blind runs
        executed = self.executed_queries(response)
        self.web_search_queries.extend(executed)
        return {"results": results, "provider_stats": {"gemini_search": {
            "status": "ok", "outcome": "SUCCESS" if results else "SUCCESS_NO_RESULTS", "results": len(results),
            "google_queries": len(executed)}}}

    @staticmethod
    def executed_queries(response: Any) -> list[str]:
        """groundingMetadata.webSearchQueries: the Google queries actually run."""
        output: list[str] = []
        for candidate in (response.get("candidates") if isinstance(response, Mapping)
                          else getattr(response, "candidates", None)) or []:
            metadata = (candidate.get("grounding_metadata") or candidate.get("groundingMetadata")
                        if isinstance(candidate, Mapping)
                        else getattr(candidate, "grounding_metadata", None) or getattr(candidate, "groundingMetadata", None))
            if metadata is None:
                continue
            queries = (metadata.get("web_search_queries") or metadata.get("webSearchQueries")
                       if isinstance(metadata, Mapping)
                       else getattr(metadata, "web_search_queries", None) or getattr(metadata, "webSearchQueries", None))
            output.extend(_clean(q) for q in queries or [] if _clean(q))
        return output

    @staticmethod
    def _get(obj: Any, *names: str) -> Any:
        for name in names:
            value = obj.get(name) if isinstance(obj, Mapping) else getattr(obj, name, None)
            if value is not None:
                return value
        return None

    @classmethod
    def supports(cls, response: Any) -> list[dict[str, Any]]:
        """v13.32.2: groundingSupports - each segment of the model's answer with the indices of the web chunks
        Google says support it."""
        get = cls._get
        out: list[dict[str, Any]] = []
        for candidate in get(response, "candidates") or []:
            metadata = get(candidate, "grounding_metadata", "groundingMetadata")
            for support in (get(metadata, "grounding_supports", "groundingSupports") or []) if metadata else []:
                segment = get(support, "segment")
                text = _clean(get(segment, "text")) if segment is not None else ""
                indices = [int(i) for i in (get(support, "grounding_chunk_indices", "groundingChunkIndices") or [])
                           if str(i).isdigit()]
                if text and indices:
                    # v13.46 (services/grounded_rows.py): where the segment sits in the answer (UTF-8 byte offsets,
                    # Gemini groundingSupports.segment.startIndex/endIndex), so rows are matched by position
                    start = get(segment, "start_index", "startIndex") if segment is not None else None
                    end = get(segment, "end_index", "endIndex") if segment is not None else None
                    entry = {"text": text, "chunks": indices}
                    if isinstance(end, int):
                        entry["start_byte"] = int(start) if isinstance(start, int) else 0
                        entry["end_byte"] = int(end)
                    out.append(entry)
        return out

    @classmethod
    def answer_text(cls, response: Any) -> str:
        text = getattr(response, "text", None) if not isinstance(response, Mapping) else response.get("text")
        if isinstance(text, str) and text.strip():
            return text
        parts = []
        for candidate in cls._get(response, "candidates") or []:
            content = cls._get(candidate, "content")
            for part in (cls._get(content, "parts") or []) if content is not None else []:
                value = cls._get(part, "text")
                if isinstance(value, str):
                    parts.append(value)
        return "\n".join(parts)

    @classmethod
    def chunks(cls, response: Any) -> list[dict[str, str]]:
        """Every grounding chunk in index order (duplicates kept, so support indices line up)."""
        get = cls._get
        out: list[dict[str, str]] = []
        for candidate in get(response, "candidates") or []:
            metadata = get(candidate, "grounding_metadata", "groundingMetadata")
            for chunk in (get(metadata, "grounding_chunks", "groundingChunks") or []) if metadata else []:
                web = get(chunk, "web")
                out.append({"url": _clean(get(web, "uri")) if web else "", "title": _clean(get(web, "title")) if web else ""})
        return out

    @classmethod
    def links(cls, response: Any) -> list[dict[str, Any]]:
        """Source links from groundingMetadata, in order, without duplicates.

        v13.32.2: each link also carries ``snippet`` - the sentences of the search model's answer that Google's
        grounding ties to that source. Without it a link was only a redirect URL and a site name ("omm.com"), so
        the consensus map's "published analysis" (CONS-n) gave the model nothing to read: on 23 Nov the
        "12 consensus sources per story" were 12 site names, and a law firm's analysis of the same lawsuit was
        invisible to the novelty checks."""
        output: list[dict[str, Any]] = []
        by_url: dict[str, dict[str, Any]] = {}
        index_to_url: dict[int, str] = {}
        for index, chunk in enumerate(cls.chunks(response)):
            url = chunk["url"]
            if not url.startswith(("http://", "https://")):
                continue
            index_to_url[index] = url
            if url in by_url:
                continue
            entry = {"url": url, "title": chunk["title"], "published_at": "",
                     "provider": "gemini_search", "rank": len(output) + 1}
            by_url[url] = entry
            output.append(entry)
        texts: dict[str, list[str]] = {}
        for support in cls.supports(response):
            for index in support["chunks"]:
                url = index_to_url.get(index)
                if url and support["text"] not in texts.setdefault(url, []):
                    texts[url].append(support["text"])
        for url, entry in by_url.items():
            if texts.get(url):
                entry["snippet"] = " ".join(texts[url])[:500]
        return output

    def answer(self, prompt: str, *, timeout_seconds: float | None = None) -> dict[str, Any]:
        """v13.37: recorded or replayed (services/replay_cache.py)."""
        from services import replay_cache
        if replay_cache.mode():
            k = replay_cache.key("grounded-answer", self.model_name, prompt, _blind_suffix())
            # v13.52.2 (own bug check): the FINAL answer is recorded even with no sources. Leaving it out (v13.52) made
            # a replay raise ReplayMiss, which fails the stage like an outage - and the filing search reads filing
            # addresses from an answer's text - so a replay no longer reproduced its run. The retries run before
            # recording, so what is recorded is already the best the run got.
            return replay_cache.wrap("grounded", k, lambda: self._answer_live(prompt, timeout_seconds=timeout_seconds), prompt)
        return self._answer_live(prompt, timeout_seconds=timeout_seconds)

    def _ask_live(self, prompt: str, model: str, timeout: float) -> Any:
        """One grounded generate_content call on MODEL (counts toward the call budget and the run ceiling)."""
        self.calls += 1
        config_kwargs: dict[str, Any] = {"tools": [self.types.Tool(google_search=self.types.GoogleSearch())],
                                         "temperature": 0.0}
        http_options = getattr(self.types, "HttpOptions", None)
        if http_options is not None:
            config_kwargs["http_options"] = http_options(timeout=max(1, int(timeout * 1000)))
        config = self.types.GenerateContentConfig(**config_kwargs)
        from services.gemini_llm_service import consume_call
        consume_call()
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = pool.submit(self.client.models.generate_content, model=model, contents=prompt, config=config)
        try:
            response = future.result(timeout=timeout)
        finally:
            pool.shutdown(wait=False)
        _account(model, response)
        return response

    def _plain_search_answer(self, prompt: str, timeout: float) -> dict[str, Any] | None:
        """v13.52 (R26) last step: the plain short search for the same question; its sourced snippets become the
        answer's supported sentences, which services/grounded_rows.py's converting step turns into rows."""
        if not self.available:
            return None
        query = short_query(prompt)
        try:
            found = self._search_live(query, max_results=8, timeout_seconds=timeout)
        except Exception as error:
            self.failures.append(type(error).__name__)
            return None
        results = [r for r in (found or {}).get("results") or []
                   if isinstance(r, Mapping) and _clean(r.get("url")) and _clean(r.get("snippet"))]
        if not results:
            return None
        supported = [{"text": _clean(r["snippet"]), "sources": [{"url": _clean(r["url"]), "title": _clean(r.get("title"))}]}
                     for r in results]
        return {"text": "", "supported": supported, "links": results, "prompt": prompt, "status": "ok",
                "searched": True, "model": self.model_name, "step": "plain search", "query": query}

    def _answer_live(self, prompt: str, *, timeout_seconds: float | None = None) -> dict[str, Any]:
        """v13.32.2: a free-form grounded question (the story timeline). Returns the answer text, each supported
        segment with its sources, and the links. Counts toward the same call budget as search().

        v13.52 (REQUIREMENTS.md R26): Google's docs say a model given the search tool may answer without searching,
        and then the answer has no groundingMetadata. On 25 Dec 9 of 11 such answers had no sources, so every row
        (the enforcer's 8 past cases among them) was dropped. An answer with no sources is asked once more, on
        the stronger search model with an instruction to search first; ANSWER_STATS counts what happened."""
        prompt = _clean(prompt)
        if not prompt or not self.available:
            return {"text": "", "supported": [], "links": [], "status": "unavailable"}
        question = prompt   # v13.52.2: the plain search adds its own blind suffix
        prompt += _blind_suffix()   # v13.35: blind runs - as-of date and blocked sites
        timeout = float(timeout_seconds or self.DEFAULT_TIMEOUT_SECONDS * 2)
        ANSWER_STATS["asked"] += 1
        used_model = self.model_name
        try:
            response = self._ask_live(prompt, self.model_name, timeout)
        except Exception as error:
            self.failures.append(type(error).__name__)
            logger.warning("Grounded answer failed: %s", type(error).__name__)
            ANSWER_STATS["failed"] += 1
            _log_step(prompt, "failed: " + type(error).__name__, False)
            return {"text": "", "supported": [], "links": [], "status": "failed:" + type(error).__name__}
        step = "first try"
        if not self.chunks(response) and search_retry_on():
            # v13.52 (review session): Gemini 2.0+ cannot be forced to search (Google: dynamic retrieval, the
            # always-search threshold, works only on Gemini 1.0/1.5), so the steps get more certain in turn -
            # the same model told to search first, the stronger model, then the plain short search, which ran
            # every time on 25 Dec (28 sources for "what experts say")
            for label, model in (("search-first retry", self.model_name), ("stronger model", search_retry_model())):
                if not self.available:
                    break
                try:
                    again = self._ask_live(SEARCH_FIRST + prompt, model, timeout)
                except Exception as error:
                    self.failures.append(type(error).__name__)
                    continue
                if self.chunks(again):
                    response, used_model, step = again, model, label
                    break
            else:
                fallback = self._plain_search_answer(question, timeout)
                if fallback is not None:   # (blind runs: _search_live already drops blocked sources)
                    _count_step("plain search")
                    _log_step(prompt, "plain search", True)
                    return fallback
        found = bool(self.chunks(response))
        if not found:
            step = "never searched"
        _count_step(step)
        _log_step(prompt, step, found)
        chunk_list = self.chunks(response)
        supported = []
        for support in self.supports(response):
            sources = [chunk_list[i] for i in support["chunks"] if 0 <= i < len(chunk_list) and chunk_list[i]["url"]]
            if sources:
                supported.append(dict({"text": support["text"], "sources": sources},
                                      **{k: support[k] for k in ("start_byte", "end_byte") if k in support}))
        out = {"text": self.answer_text(response), "supported": supported, "links": self.links(response),
               "searched": bool(chunk_list), "model": used_model, "step": step,
               "prompt": prompt,   # v13.46: the request, for the second pass of services/grounded_rows.py
               "status": "ok"}
        try:   # v13.35: a blind run never sees a line whose only sources are blocked
            from services import blind_mode
            return blind_mode.filter_grounded(out)
        except Exception:
            return out


    # ------------------------------------------------------------ v13.38: reading a filing with Gemini
    READ_TIMEOUT_SECONDS = 180.0

    def _generate(self, contents: Any, tools: list | None, timeout: float) -> Any:
        config_kwargs: dict[str, Any] = {"temperature": 0.0}
        if tools:
            config_kwargs["tools"] = tools
        http_options = getattr(self.types, "HttpOptions", None)
        if http_options is not None:
            config_kwargs["http_options"] = http_options(timeout=max(1, int(timeout * 1000)))
        config = self.types.GenerateContentConfig(**config_kwargs)
        from services.gemini_llm_service import consume_call
        consume_call()
        self.calls += 1
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = pool.submit(self.client.models.generate_content, model=self.model_name, contents=contents, config=config)
        try:
            response = future.result(timeout=timeout)
            _account(self.model_name, response)
            return response
        finally:
            pool.shutdown(wait=False)

    def read_pdf(self, body: bytes, prompt: str) -> str:
        """Gemini document understanding (report of 6 Dec 2026): the PDF is sent in the request and read page by
        page as images, so scanned filings work; up to 50 MB or 1,000 pages; about 560 tokens a page on Gemini
        3+ models. Returns the model's text (a transcription is close to, not guaranteed to be, verbatim)."""
        import hashlib as _hashlib
        from services import replay_cache
        live = lambda: self._read_pdf_live(body, prompt)
        if replay_cache.mode():
            k = replay_cache.key("gemini-read-pdf", self.model_name, _hashlib.sha256(body).hexdigest(), prompt)
            return replay_cache.wrap("grounded", k, live, prompt)
        return live()

    def _read_pdf_live(self, body: bytes, prompt: str) -> str:
        if self.client is None or self.types is None or not hasattr(self.types, "Part"):
            raise RuntimeError("gemini unavailable")
        part = self.types.Part.from_bytes(data=body, mime_type="application/pdf")
        return self.answer_text(self._generate([part, prompt], None, self.READ_TIMEOUT_SECONDS))

    def url_context(self, urls: Sequence[str], prompt: str) -> dict[str, Any]:
        """Gemini URL context (last resort): Google's cached copy or a live fetch of the addresses. The fetched
        text is never returned, so nothing it says can be quote-checked. {"text", "status": {url: status}}."""
        from services import replay_cache
        live = lambda: self._url_context_live(urls, prompt)
        if replay_cache.mode():
            k = replay_cache.key("gemini-url-context", self.model_name, list(urls), prompt)
            return replay_cache.wrap("grounded", k, live, prompt)
        return live()

    def _url_context_live(self, urls: Sequence[str], prompt: str) -> dict[str, Any]:
        if self.client is None or self.types is None or not hasattr(self.types, "UrlContext"):
            raise RuntimeError("url context unavailable")
        response = self._generate(prompt, [self.types.Tool(url_context=self.types.UrlContext())],
                                  self.DEFAULT_TIMEOUT_SECONDS * 3)
        status: dict[str, str] = {}
        for candidate in self._get(response, "candidates") or []:
            meta = self._get(candidate, "url_context_metadata", "urlContextMetadata")
            for row in (self._get(meta, "url_metadata", "urlMetadata") or []) if meta else []:
                status[_clean(self._get(row, "retrieved_url", "retrievedUrl"))] = _clean(
                    self._get(row, "url_retrieval_status", "urlRetrievalStatus"))
        return {"text": self.answer_text(response), "status": status}


class CombinedSearch:
    """Free providers first; Gemini grounded search added for the same query.

    Results are merged without duplicate URLs, and both providers' status is
    reported, so a failure of one never reads as "no evidence exists".
    """

    EXA_WHEN_FEWER_THAN = 3

    def __init__(self, primary: Any, grounded: GeminiGroundedSearch | None) -> None:
        self.primary = primary
        self.grounded = grounded

    def search(self, query: str, **kwargs: Any) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        stats: dict[str, Any] = {}
        raw: Any = None
        if self.primary is not None:
            try:
                method = getattr(self.primary, "search", None)
                raw = method(query, **kwargs) if callable(method) else self.primary(query=query, **kwargs)
            except Exception as error:
                stats["free_providers"] = {"status": "failed", "error": type(error).__name__}
        if isinstance(raw, Mapping):
            results.extend(item for item in raw.get("results") or [] if isinstance(item, Mapping))
            stats.update(raw.get("provider_stats") or {})
        elif isinstance(raw, list):
            results.extend(item for item in raw if isinstance(item, Mapping))
        free_failed = any(isinstance(v, Mapping) and (str(v.get("status") or "").casefold() == "failed"
                                                       or "RATE" in str(v.get("outcome") or v.get("error") or "").upper())
                          for v in stats.values())
        if len(results) < self.EXA_WHEN_FEWER_THAN or free_failed:
            # v13.4 (20 Nov 2026): free providers failed or found nothing (RUN-87BF: GDELT and NewsAPI
            # rate-limited) - Exa search, within its free-credit budget (services/exa_contents.py).
            # v13.15: also when they found fewer than EXA_WHEN_FEWER_THAN results or one of them failed
            # (RUN-FF8F59D2: GDELT rate-limited on every gap search while NewsAPI returned a few
            # results, so Exa never ran for them).
            try:
                from services import exa_contents
                found = exa_contents.search(query)
                if found is not None:
                    known = {_clean(item.get("url")) for item in results}
                    results.extend(item for item in found if _clean(item.get("url")) not in known)
                    stats["exa_search"] = {"status": "ok", "results": len(found)}
            except Exception as error:
                stats["exa_search"] = {"status": "failed", "error": _clean(error)[:120]}
        if self.grounded is not None:
            extra = self.grounded.search(query, **kwargs)
            stats.update(extra.get("provider_stats") or {})
            known = {_clean(item.get("url")) for item in results}
            results.extend(item for item in extra.get("results") or [] if _clean(item.get("url")) not in known)
        return {"results": _blind_filter(results), "provider_stats": stats}   # v13.35: blind runs
