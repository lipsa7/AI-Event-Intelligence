"""Open the page behind each grounded-search line before it becomes evidence (v13.36, 6 Dec 2026).

Why
---
Since v13.32.2 the story timeline, and since v13.34 the parallel cases, statute text and actor context, enter the
evidence from Gemini's grounded search: a line is kept when Google's grounding ties it to a source, but nobody
opens that source. Research of 6 Dec:
* EBU/BBC "News Integrity in AI Assistants" (Oct 2025): significant issues in 45% of answers, serious sourcing
  problems in 31%; Gemini worst at 76%, mostly sourcing.
* Tow Center (Columbia, Mar 2025): eight AI search tools failed to retrieve the right article over 60% of the time
  and fabricated links.
* DeepResearch Bench FACT (ICLR 2026): Gemini-2.5-Pro Deep Research cited the most sources but with lower citation
  accuracy than Perplexity (90.24%).
* SourceCheckup (Wu et al., Stanford): split statements, FETCH each cited URL, judge support on the fetched text -
  88.0% agreement with a consensus of doctors (85.2% between individual doctors).
A line checked only against the search model's own summary is the model checked against itself.

How
---
Each grounded record's URL (a Google redirect is followed) is fetched once and its text saved under
data/snapshots/ (so a later replay or re-check needs no network and survives the page going 404 - the reason
AgentDisCo dropped FACT). The line counts as supported when every amount in it appears on the page and at least
MIN_WORD_SHARE of its distinctive words do. Unsupported or unfetchable lines are removed from the evidence and from
the writer's blocks, and counted in the receipt. Code only, no model call. Off with
EVENT_INTELLIGENCE_VERIFY_GROUNDED=0.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

VERSION = "source-verify-v1"
ROOT = Path(__file__).resolve().parents[1]
MIN_WORD_SHARE = 0.5
MIN_WORDS_FOUND = 2
TIMEOUT_SECONDS = 12
WORKERS = 6
_MONEY = re.compile(r"\$\s?([0-9][0-9,]*(?:\.[0-9]+)?)\s*(thousand|million|billion|k\b)?", re.I)
_WORD = re.compile(r"[A-Za-z][A-Za-z\-']{3,}")
STOP = {"with", "that", "this", "from", "have", "were", "will", "would", "their", "which", "about", "after",
        "before", "under", "into", "than", "there", "these", "those", "been", "being", "also", "such", "other",
        "found", "search", "court", "record", "latest", "reported", "status", "stated", "filed", "pending",
        "parallel", "action", "state", "says", "said", "case", "cases", "against", "over", "more", "most"}


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_VERIFY_GROUNDED", "1").strip().casefold() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def snapshot_dir() -> Path:
    return Path(os.getenv("EVENT_INTELLIGENCE_SNAPSHOT_DIR") or ROOT / "data" / "snapshots")


def _key(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:24]


def default_fetch(url: str) -> tuple[str, str]:
    """(text, final_url) of a page or PDF."""
    from services import filings
    body, kind, final_url = filings._fetch(url)
    text = filings.pdf_text(body) if ("pdf" in kind or body[:5] == b"%PDF-") else filings.html_text(body)
    return text, final_url


def page(url: str, fetch: Callable[[str], tuple[str, str]] | None = None) -> dict[str, Any]:
    """{"text","final_url","fetched_at"} from the snapshot store, fetching once if absent; {"error"} on failure."""
    folder = snapshot_dir()
    path = folder / f"{_key(url)}.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    try:
        text, final_url = (fetch or default_fetch)(url)
    except Exception as error:
        return {"error": type(error).__name__}
    snap = {"url": url, "final_url": final_url, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "text": text[:400_000]}
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return snap


def _amounts(text: str) -> list[str]:
    out = []
    for match in _MONEY.finditer(text or ""):
        value = float(match.group(1).replace(",", ""))
        scale = {"thousand": 1e3, "k": 1e3, "million": 1e6, "billion": 1e9}.get((match.group(2) or "").casefold().strip(), 1)
        out.append(match.group(1).replace(",", "") if scale == 1 else str(int(value * scale)))
    return out


def _page_amounts(text: str) -> set[str]:
    found = set(_amounts(text))
    found |= {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")}
    return found


QUOTE_MIN_RATIO = 0.90   # report 2a: the claimed quote must fuzzy-match the page (e.g. ratio >= 90)
_QUOTED = re.compile(r"[\"\u201c]([^\"\u201d]{15,300})[\"\u201d]")


def quote_ratio(quote: str, page_text: str) -> float:
    """Best similarity of the quote to any same-length window of the page (difflib, 0-1)."""
    import difflib
    q = " ".join(quote.casefold().split())
    words = " ".join((page_text or "").casefold().split())
    if not q or not words:
        return 0.0
    if q in words:
        return 1.0
    step = max(1, len(q) // 4)
    best = 0.0
    anchor = q.split()[0] if q.split() else ""
    starts = [i for i in range(0, max(1, len(words) - len(q) + 1), step)]
    if anchor:   # check windows near occurrences of the first word first (cheap and usually enough)
        starts = [m.start() for m in re.finditer(re.escape(anchor), words)][:200] or starts[:2000]
    for i in starts:
        best = max(best, difflib.SequenceMatcher(None, q, words[i:i + len(q) + 20]).ratio())
        if best >= 0.99:
            break
    return round(best, 3)


def supported(claim: str, page_text: str) -> dict[str, Any]:
    """Code test: every amount in the claim is on the page, and enough of its distinctive words are; a quoted
    passage in the claim must also fuzzy-match the page (v13.37.2)."""
    low = (page_text or "").casefold()
    words = list(dict.fromkeys(w.casefold() for w in _WORD.findall(claim or "") if w.casefold() not in STOP))
    found = [w for w in words if w in low]
    amounts = _amounts(claim)
    on_page = _page_amounts(page_text)
    missing = [a for a in amounts if a not in on_page]
    share = len(found) / len(words) if words else 0.0
    ok = not missing and len(found) >= min(MIN_WORDS_FOUND, len(words)) and share >= MIN_WORD_SHARE and bool(words)
    quotes = [quote_ratio(q, page_text) for q in _QUOTED.findall(claim or "")]
    if quotes and min(quotes) < QUOTE_MIN_RATIO:
        ok = False
    out = {"supported": ok, "word_share": round(share, 2), "amounts_missing": missing}
    if quotes:
        out["quote_ratio"] = min(quotes)
    return out


def claim_of(record: Mapping[str, Any]) -> str:
    """The words a grounded record asserts, without the app's own labels."""
    if isinstance(record.get("parallel_case"), Mapping):
        r = record["parallel_case"]
        return " ".join(_clean(r.get(k)) for k in ("who", "court", "law", "penalty", "remedies"))
    if isinstance(record.get("timeline"), Mapping):
        t = record["timeline"]
        return _clean(t.get("who")) + " " + _clean(t.get("what"))
    text = _clean(record.get("text"))
    return text.split("):", 1)[-1] if "):" in text else text.split(":", 1)[-1]


def context_block(records: Sequence[Mapping[str, Any]], title: str) -> str:
    """Lines whose page could not be opened: context for the writer, never citable."""
    if not records:
        return ""
    return (title + " - UNVERIFIED: the page behind each line could not be opened (paywall or blocked), so these are "
            "context only; do NOT cite them or rest a step on them:\n"
            + "\n".join(f"- {claim_of(r)[:300]}" for r in records[:8]))


def window(claim: str, page_text: str, size: int = 1500) -> str:
    """The part of the page that shares the most distinctive words with the claim."""
    words = [w.casefold() for w in _WORD.findall(claim or "") if w.casefold() not in STOP]
    text = page_text or ""
    if len(text) <= size or not words:
        return text[:size]
    low = text.casefold()
    best, best_at = -1, 0
    for start in range(0, len(text) - size + 1, size // 3):
        chunk = low[start:start + size]
        score = sum(1 for w in words if w in chunk)
        if score > best:
            best, best_at = score, start
    return text[best_at:best_at + size]


def judge_prompt(claim: str, passage: str) -> str:
    return ("PASSAGE (from the cited page):\n" + passage + "\n\nCLAIM: " + _clean(claim)
            + "\n\nDoes the PASSAGE state the CLAIM (same parties, same numbers, same action)? "
              'Return JSON {"supported": true|false}.')


def judge_on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_VERIFY_JUDGE", "1").strip().casefold() not in {"0", "false", "no"}


def _judge_says(judge: Callable[[str], Any], claim: str, page_text: str) -> bool | None:
    """v13.37 (SourceCheckup design, research report of 6 Dec 2a): after the code check, the outside judge reads
    the fetched passage itself. None when the judge could not answer (the code check then stands)."""
    try:
        answer = judge(judge_prompt(claim, window(claim, page_text)))
        match = re.search(r"\{.*\}", answer if isinstance(answer, str) else json.dumps(answer), re.S)
        return bool(json.loads(match.group(0)).get("supported")) if match else None
    except Exception:
        return None


def _default_judge() -> Callable[[str], Any] | None:
    if not judge_on():
        return None
    try:
        from services import outside_judge
        return outside_judge.ask_simple if outside_judge.available_simple() else None
    except Exception:
        return None


def verify_records(records: Sequence[Mapping[str, Any]], fetch: Callable[[str], tuple[str, str]] | None = None,
                   judge: Callable[[str], Any] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """(the records whose page supports them, receipt). Records without a URL are not grounded lines: kept as is."""
    records = [dict(r) for r in records]
    todo = [r for r in records if _clean(r.get("source_url")).startswith("http")]
    urls = sorted({_clean(r["source_url"]) for r in todo})
    pages: dict[str, dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for url, snap in zip(urls, pool.map(lambda u: page(u, fetch), urls)):
            pages[url] = snap
    kept, counts = [], {"checked": len(todo), "supported": 0, "unsupported": 0, "unfetched": 0}
    context_only: list[dict[str, Any]] = []
    for r in records:
        url = _clean(r.get("source_url"))
        if not url.startswith("http"):
            kept.append(r)
            continue
        snap = pages.get(url) or {}
        if snap.get("error") or not snap.get("text"):
            # v13.37.3 (review of fff55cb: paywalled and bot-blocking sites would wipe out the context): a line
            # whose page cannot be opened is not deleted - it is kept OUT of the evidence (no insight can cite it)
            # and shown to the writer as context only, labelled unverified. A page that opens and does not
            # support the line is still dropped.
            counts["unfetched"] += 1
            context_only.append(dict(r, verification={"status": "page_not_opened", "error": snap.get("error", "")}))
            continue
        result = supported(claim_of(r), snap["text"])
        if result["supported"]:
            ask = judge if judge is not None else _default_judge()
            if ask is not None:
                said = _judge_says(ask, claim_of(r), snap["text"])
                result["judge"] = said
                if said is False:
                    result["supported"] = False
        r["verification"] = dict(result, final_url=snap.get("final_url"), fetched_at=snap.get("fetched_at"))
        if result["supported"]:
            r["source_url_final"] = snap.get("final_url") or url
            counts["supported"] += 1
            kept.append(r)
        else:
            counts["unsupported"] += 1
    return kept, dict(counts, version=VERSION, context_only=context_only)
