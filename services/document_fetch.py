"""Getting the court filing itself when the direct download is blocked (v13.38, 6 Dec 2026).

Why
---
Review of fff55cb, risk 2: no legal story can pass without a filing that was actually read, and state
attorney-general sites often sit behind Akamai or Cloudflare bot screens that turn a plain download into a
403. Research report of 6 Dec 2026 ("Getting state court filings into an automated Python app"): keep the
original PDF, not a summary; fall back, in order, to (1) a better-behaved direct download - full honest
headers, a Referer, two or three retries with exponential backoff that honour Retry-After, and a cache so a
file is never downloaded twice; (2) the Wayback Machine's archived copy (availability API, then the CDX
API because the availability API "returns empty archived_snapshots for URLs that ARE in the archive",
bytes from web/<timestamp>id_/<url>); (3) Jina Reader (r.jina.ai, 20 requests a minute without a key);
(4) a DocumentCloud search (services/filings.py); (5) Gemini URL context, whose quotes cannot be checked
because it never returns the fetched text (services/filings.py marks them unverified). Browser
impersonation (curl_cffi) and challenge solving are not used: the report calls them a terms-of-service and
legal grey zone. Store the bytes, their SHA-256 hash and the source URL so every quote can be checked
against the file.

Limits kept low on purpose: the Internet Archive's terms say access is "for scholarship and research
purposes only" and it answers heavy automated traffic with HTTP 429 (post of 15 Sep 2026); an unofficial
estimate puts CDX at about 30 requests a minute. So at most WAYBACK_MAX lookups and JINA_MAX reads a run,
with a pause between calls, and everything is cached.

Switches: EVENT_INTELLIGENCE_FETCH_FALLBACKS="wayback,jina" (empty = direct download only);
EVENT_INTELLIGENCE_WAYBACK_SAVE=1 also asks Save Page Now for a capture when no copy exists (one request,
used on a later run); JINA_API_KEY (optional, read from the environment only).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
VERSION = "document-fetch-v1"
CONTACT = os.getenv("EVENT_INTELLIGENCE_CONTACT", "https://github.com/lipsa7/AI-Event-Intelligence")
USER_AGENT = f"AI-Event-Intelligence/13.38 (research prototype; reads public court filings; +{CONTACT})"
TIMEOUT_SECONDS = 25
MAX_BYTES = 25_000_000
RETRIES = 3                      # report: "retry two or three times with exponential backoff"
BACKOFF_SECONDS = 2.0
MAX_RETRY_AFTER = 30.0
# v13.42.13 (bug check): these were per-run figures set when a run explored 5 stories; with 12 stories and up to 3
# filings plus primary documents each, the fallbacks ran out after about the 5th story. Sized per story by
# tools/fresh_run.py and try_variants.py (4 archive lookups and 3 reader calls a story); the gaps below keep the
# request rate the same whatever the total.
WAYBACK_MAX = int(os.getenv("EVENT_INTELLIGENCE_WAYBACK_MAX", "") or 20)   # lookups a run
WAYBACK_GAP = 2.0                # seconds between archive requests (~30 a minute)
JINA_MAX = int(os.getenv("EVENT_INTELLIGENCE_JINA_MAX", "") or 15)
JINA_GAP = 3.1                   # 20 requests a minute without a key
RETRYABLE = {429, 500, 502, 503, 504}

_lock = threading.Lock()
_state: dict[str, Any] = {"wayback": 0, "jina": 0, "last": {}, "saved": set()}
PROVENANCE: dict[str, dict[str, Any]] = {}   # final URL -> how the bytes were obtained


class Blocked(Exception):
    """Every method failed; .tried lists what was attempted and why each failed."""

    def __init__(self, tried: list[dict[str, str]]):
        super().__init__("; ".join(f"{t['via']}:{t['reason']}" for t in tried))
        self.tried = tried


PER_STORY = {"EVENT_INTELLIGENCE_WAYBACK_MAX": 4, "EVENT_INTELLIGENCE_JINA_MAX": 3}   # v13.42.13 sizes


def _stories() -> int:
    try:
        return max(0, int(os.getenv("EVENT_INTELLIGENCE_INSIGHT_EXPLORATION", "") or 5))
    except ValueError:
        return 5


def _limit(env: str, default: int) -> int:
    """Read at use time: the run tools set these after this module may already be imported.
    v13.42.15 (call-limit audit): unset, the limit grows with the stories explored (4 Wayback lookups and 3 Jina
    reads a story, as tools/fresh_run.py sets them) - a run started from the app or replay_run.py with
    EVENT_INTELLIGENCE_INSIGHT_EXPLORATION raised in .env kept 20 and 15 and the later stories got none."""
    try:
        raw = os.getenv(env, "")
        if raw:
            return int(raw)
    except ValueError:
        pass
    return max(default, PER_STORY.get(env, 0) * _stories())


def reset() -> None:
    with _lock:
        _state.update({"wayback": 0, "jina": 0, "last": {}, "saved": set()})
        PROVENANCE.clear()


def fallbacks() -> list[str]:
    raw = os.getenv("EVENT_INTELLIGENCE_FETCH_FALLBACKS", "wayback,jina")
    return [x.strip() for x in raw.split(",") if x.strip() in {"wayback", "jina"}]


def cache_dir() -> Path:
    return Path(os.getenv("EVENT_INTELLIGENCE_FILING_CACHE") or ROOT / "data" / "filings_cache")


def _key(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:32]


def headers(referer: str = "", pdf: bool = True) -> dict[str, str]:
    """An honest, complete header set (report, section 5): who we are, what we accept, where the link was."""
    out = {"User-Agent": USER_AGENT,
           "Accept": "application/pdf,text/html;q=0.9,*/*;q=0.8" if pdf else "text/html,*/*;q=0.8",
           "Accept-Language": "en-US,en;q=0.9"}
    if referer:
        out["Referer"] = referer
    return out


def block_reason(status: int, head: Mapping[str, str], body: bytes) -> str:
    """'akamai' / 'cloudflare' / '' - a bot screen, recognised by its server header or its block page."""
    server = str(head.get("server") or head.get("Server") or "").casefold()
    sample = body[:3000].decode("utf-8", errors="replace").casefold()
    if "akamaighost" in server or ("access denied" in sample and "reference #" in sample):
        return "akamai"
    if "cloudflare" in server or "cf-ray" in {k.casefold() for k in head} and status in {403, 503}:
        return "cloudflare"
    return ""


def _pause(name: str, gap: float) -> None:
    with _lock:
        last = _state["last"].get(name, 0.0)
        wait = last + gap - time.monotonic()
        _state["last"][name] = max(time.monotonic(), last + gap)
    if wait > 0:
        time.sleep(wait)


def _retry_after(head: Mapping[str, str]) -> float:
    try:
        return min(MAX_RETRY_AFTER, float(head.get("retry-after") or head.get("Retry-After") or 0))
    except (TypeError, ValueError):
        return 0.0


def _get(url: str, hdrs: Mapping[str, str], sleep: Callable[[float], None] = time.sleep,
         retries: int = RETRIES, max_bytes: int = MAX_BYTES) -> tuple[int, dict[str, str], bytes, str]:
    """(status, headers, body, final_url), retrying 429/5xx with exponential backoff and Retry-After."""
    import requests
    status, head, body, final = 0, {}, b"", url
    for attempt in range(retries):
        response = requests.get(url, headers=dict(hdrs), timeout=TIMEOUT_SECONDS, stream=True)
        status, head, final = response.status_code, dict(response.headers), response.url or url
        body = b""
        for chunk in response.iter_content(65536):
            body += chunk
            if len(body) > max_bytes:
                raise ValueError("document too large")
        if status not in RETRYABLE or attempt == retries - 1:
            break
        sleep(max(_retry_after(head), BACKOFF_SECONDS * (2 ** attempt)))
    return status, head, body, final


# ---------------------------------------------------------------- the cache: original bytes, hash, source
def cached(url: str) -> dict[str, Any] | None:
    meta = cache_dir() / f"{_key(url)}.json"
    if not meta.exists():
        return None
    try:
        info = json.loads(meta.read_text(encoding="utf-8"))
        body = (cache_dir() / f"{_key(url)}.bin").read_bytes()
    except (OSError, ValueError):
        return None
    if hashlib.sha256(body).hexdigest() != info.get("sha256"):
        return None   # the stored file changed - fetch again rather than cite a different file
    return dict(info, body=body, cached=True)


def store(url: str, body: bytes, kind: str, final_url: str, via: str, extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
    info = {"url": url, "final_url": final_url, "kind": kind, "via": via, "bytes": len(body),
            "sha256": hashlib.sha256(body).hexdigest(),
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **dict(extra or {})}
    try:
        folder = cache_dir()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{_key(url)}.bin").write_bytes(body)
        (folder / f"{_key(url)}.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
        info["cache_path"] = str(folder / f"{_key(url)}.bin")
    except OSError:
        pass
    return dict(info, body=body, cached=False)


# ---------------------------------------------------------------- the methods, in the report's order
def direct(url: str, referer: str = "", sleep: Callable[[float], None] = time.sleep) -> tuple[bytes, str, str]:
    status, head, body, final = _get(url, headers(referer), sleep)
    if status >= 400:
        wall = block_reason(status, head, body)
        raise PermissionError(f"HTTP {status}" + (f" ({wall} bot screen)" if wall else ""))
    return body, str(head.get("content-type") or head.get("Content-Type") or "").casefold(), final


def _wayback_budget() -> bool:
    with _lock:
        if _state["wayback"] >= _limit("EVENT_INTELLIGENCE_WAYBACK_MAX", WAYBACK_MAX):
            return False
        _state["wayback"] += 1
        return True


def wayback_snapshot(url: str, timestamp: str = "", sleep: Callable[[float], None] = time.sleep) -> tuple[str, str]:
    """(timestamp, original url) of the closest archived 200 capture, or ('', '')."""
    stamp = re.sub(r"\D", "", timestamp)[:8]
    _pause("wayback", WAYBACK_GAP)
    status, _, body, _ = _get("https://archive.org/wayback/available?url=" + quote(url, safe="")
                              + (f"&timestamp={stamp}" if stamp else ""), headers(pdf=False), sleep, retries=2)
    if status == 200:
        try:
            closest = (json.loads(body.decode("utf-8")).get("archived_snapshots") or {}).get("closest") or {}
            if closest.get("available", True) and str(closest.get("status", "200")) == "200" and closest.get("timestamp"):
                return str(closest["timestamp"]), url
        except ValueError:
            pass
    # the availability API can answer empty for archived URLs - the CDX API lists every capture
    _pause("wayback", WAYBACK_GAP)
    status, _, body, _ = _get("https://web.archive.org/cdx/search/cdx?url=" + quote(url, safe="")
                              + "&output=json&filter=statuscode:200&fl=timestamp,original&limit=-5",
                              headers(pdf=False), sleep, retries=2)
    if status == 200:
        try:
            rows = [r for r in json.loads(body.decode("utf-8") or "[]")[1:] if len(r) >= 2]
        except ValueError:
            rows = []
        if rows:
            if stamp:   # closest capture on or before the as-of date when there is one
                before = [r for r in rows if r[0][:8] <= stamp]
                rows = before or rows
            return str(rows[-1][0]), str(rows[-1][1])
    return "", ""


def wayback(url: str, timestamp: str = "", sleep: Callable[[float], None] = time.sleep) -> tuple[bytes, str, str, dict[str, str]]:
    if not _wayback_budget():
        raise RuntimeError("wayback budget spent this run")
    stamp, original = wayback_snapshot(url, timestamp, sleep)
    if not stamp:
        if os.getenv("EVENT_INTELLIGENCE_WAYBACK_SAVE", "0") == "1" and url not in _state["saved"]:
            _state["saved"].add(url)
            try:   # one Save Page Now request; the copy is used on a later run
                _pause("wayback", WAYBACK_GAP)
                _get("https://web.archive.org/save/" + url, headers(pdf=False), sleep, retries=1)
            except Exception:
                pass
            raise LookupError("no archived copy (capture requested)")
        raise LookupError("no archived copy")
    _pause("wayback", WAYBACK_GAP)
    status, head, body, _ = _get(f"https://web.archive.org/web/{stamp}id_/{original}", headers(), sleep, retries=2)
    if status >= 400 or not body:
        raise LookupError(f"archived copy HTTP {status}")
    return body, str(head.get("content-type") or "").casefold(), url, {"snapshot": stamp,
                                                                        "archive_url": f"https://web.archive.org/web/{stamp}/{original}"}


def jina(url: str, sleep: Callable[[float], None] = time.sleep) -> tuple[bytes, str, str]:
    with _lock:
        if _state["jina"] >= _limit("EVENT_INTELLIGENCE_JINA_MAX", JINA_MAX):
            raise RuntimeError("jina budget spent this run")
        _state["jina"] += 1
    _pause("jina", JINA_GAP)
    hdrs = {"User-Agent": USER_AGENT, "Accept": "text/plain", "X-Return-Format": "text"}
    key = os.getenv("JINA_API_KEY", "").strip()
    if key:
        hdrs["Authorization"] = "Bearer " + key
    status, _, body, _ = _get("https://r.jina.ai/" + url, hdrs, sleep, retries=2)
    text = body.decode("utf-8", errors="replace")
    if status >= 400 or len(text.strip()) < 500 or "access denied" in text[:2000].casefold():
        raise LookupError(f"reader HTTP {status}" if status >= 400 else "reader returned no document text")
    return body, "text/plain; via=jina", url


def fetch(url: str, referer: str = "", timestamp: str = "",
          sleep: Callable[[float], None] = time.sleep) -> tuple[bytes, str, str]:
    """(body, content type, final url). Cache first, then direct, Wayback, Jina. Raises Blocked."""
    hit = cached(url)
    if hit:
        PROVENANCE[hit.get("final_url") or url] = {k: v for k, v in hit.items() if k != "body"}
        return hit["body"], hit.get("kind", ""), hit.get("final_url") or url
    if not timestamp:
        try:
            from services import blind_mode
            timestamp = blind_mode.as_of() if blind_mode.on() else ""
        except Exception:
            timestamp = ""
    tried: list[dict[str, str]] = []
    methods: list[tuple[str, Callable[[], Any]]] = [("direct", lambda: direct(url, referer, sleep))]
    for name in fallbacks():
        if name == "wayback":
            methods.append(("wayback", lambda: wayback(url, timestamp, sleep)))
        elif name == "jina":
            methods.append(("jina", lambda: jina(url, sleep)))
    for via, method in methods:
        try:
            got = method()
        except ValueError:
            raise   # too large - no fallback will make it smaller
        except Exception as error:
            tried.append({"via": via, "reason": (str(error) or type(error).__name__)[:120]})
            continue
        body, kind, final = got[0], got[1], got[2]
        extra = dict(got[3]) if len(got) > 3 else {}
        info = store(url, body, kind, final, via, dict(extra, tried=tried))
        PROVENANCE[final] = {k: v for k, v in info.items() if k != "body"}
        return body, kind, final
    raise Blocked(tried)


def provenance(url: str) -> dict[str, Any]:
    return dict(PROVENANCE.get(url) or {})
