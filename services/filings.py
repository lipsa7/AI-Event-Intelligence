"""The filings themselves: petitions, motions, orders and settlements, read clause by clause (v13.33, 6 Dec 2026).

Why
---
Expert comparison of 6 Dec on the Texas and Florida suits against OpenAI: the best analysis was anchored
to the filing, not to news about it - paragraph 208 j of Texas's petition (the evaluator gate), Florida's
motion quoting OpenAI's own safety statements ("tie them to the mast"), what each requested order leaves
out (only ChatGPT, not other chatbots; no parental-consent exception). Research report of 6 Dec: "read the
document, not the headline" (Tech Policy Press found that about $5 billion of Meta's $17 billion settlement
depends on rivals). None of the app's 8 ideas of 23 Nov quoted a filing.

How
---
1. Candidate documents: links in the story's records and published analysis that look like filings (a .pdf,
   or a government page whose address names a petition, complaint, motion, order or settlement), plus one
   Google-grounded question for the filings' official pages; a government HTML page is searched for links to
   filing PDFs on it. At most MAX_DOCUMENTS are read.
2. Text: PDFs with pypdf (pip install pypdf; without it only web pages are read and the receipt says so).
3. One model call per document lists the requested orders (what each covers, its stated exceptions, what it
   does not reach), the main arguments, the legal basis and any deadlines - each with its paragraph and an
   EXACT quote. Code keeps an item only if its quote is found in the document text. "Not covered" is the
   model's reading and is labelled as analysis.
4. Kept items become citable evidence records (EVID-FILING-...) - a request or an allegation, never a court
   finding - and a "FROM THE FILINGS" block in every writing prompt.

Off with EVENT_INTELLIGENCE_FILINGS=0. Any failure returns no records; the run continues on news.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
from html.parser import HTMLParser
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urljoin, urlparse

VERSION = "filings-v1"
MAX_DOCUMENTS = 3
MAX_ITEMS = 14
MAX_BYTES = 25_000_000
TIMEOUT_SECONDS = 25
HEAD_CHARS, TAIL_CHARS = 40_000, 80_000   # requested orders ("prayer for relief") sit at the end of a petition
FILING_WORDS = ("petition", "complaint", "motion", "injunction", "order", "settlement", "judgment", "filing",
                "lawsuit", "brief", "consent", "decree", "stipulat", "plaintiff")
KINDS = ("order_requested", "argument", "legal_basis", "deadline", "fact", "ruling")
USER_AGENT = "Mozilla/5.0 (AI-Event-Intelligence research prototype; reads public court filings)"


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_FILINGS", "1").strip() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _squash(text: str) -> str:
    """Letters and digits only, lower case: PDF text breaks lines and hyphenates, so quotes are matched on this."""
    return "".join(c for c in str(text or "").casefold() if c.isalnum())


def looks_like_filing(url: str, title: str = "") -> bool:
    url_l, text = _clean(url).casefold(), (_clean(url) + " " + _clean(title)).casefold()
    if not url_l.startswith(("http://", "https://")):
        return False
    host = urlparse(url_l).netloc
    official = host.endswith(".gov") or ".gov." in host or host.endswith(".us") or "courtlistener" in host
    if url_l.split("?")[0].endswith(".pdf"):
        return official or any(w in text for w in FILING_WORDS)
    return official and any(w in text for w in FILING_WORDS)


def candidates(rows: Sequence[Mapping[str, Any]], analysis: Sequence[Mapping[str, Any]] = (),
               found: Sequence[Mapping[str, Any]] = ()) -> list[dict[str, str]]:
    out, seen = [], set()
    for row in list(found) + list(rows) + list(analysis):
        if not isinstance(row, Mapping):
            continue
        url = _clean(row.get("url") or row.get("source_url"))
        title = _clean(row.get("title") or row.get("source_title"))
        if url and url not in seen and (row.get("_grounded") or looks_like_filing(url, title)):
            seen.add(url)
            out.append({"url": url, "title": title})
    # PDFs first: a press release is only a way to reach one
    return sorted(out, key=lambda d: 0 if d["url"].split("?")[0].casefold().endswith(".pdf") else 1)


def search_prompt(labels: Sequence[str]) -> str:
    return ("Using web search, find the OFFICIAL court filings for this story - the complaint or petition, any "
            "motion for an injunction, and any court order or settlement - on the website of the attorney "
            "general, the court or a court-records service. Story: " + " | ".join(_clean(l)[:160] for l in labels[:2])
            + "\nFor each, one line: DOC | title | the page or PDF address | date. Only documents you found.")


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._href = ""
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag == "a":
            self._href = dict(attrs).get("href") or ""
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href:
            self.links.append((self._href, _clean(" ".join(self._text))))
            self._href = ""


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in {"script", "style", "nav", "header", "footer"}:
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "nav", "header", "footer"} and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def pdf_links(html: str, base_url: str) -> list[dict[str, str]]:
    parser = _Links()
    try:
        parser.feed(html)
    except Exception:
        return []
    out = []
    for href, text in parser.links:
        url = urljoin(base_url, href)
        if url.split("?")[0].casefold().endswith(".pdf") and any(
                w in (url + " " + text).casefold() for w in FILING_WORDS):
            out.append({"url": url, "title": text})
    return out


def _fetch(url: str) -> tuple[bytes, str, str]:
    import requests
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT_SECONDS, stream=True)
    response.raise_for_status()
    body = b""
    for chunk in response.iter_content(65536):
        body += chunk
        if len(body) > MAX_BYTES:
            raise ValueError("document too large")
    return body, _clean(response.headers.get("content-type")).casefold(), response.url or url


def pdf_text(body: bytes) -> str:
    from pypdf import PdfReader   # ImportError is reported in the receipt
    reader = PdfReader(io.BytesIO(body))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def html_text(body: bytes) -> str:
    parser = _Text()
    try:
        parser.feed(body.decode("utf-8", errors="replace"))
    except Exception:
        pass
    return "\n".join(parser.parts)


def read(doc: Mapping[str, str], fetch: Callable[[str], tuple[bytes, str, str]] = _fetch,
         depth: int = 0) -> list[dict[str, str]]:
    """[{"url","title","text"}] - a PDF, or a government page and the filing PDFs it links to."""
    body, kind, final_url = fetch(doc["url"])
    if "pdf" in kind or body[:5] == b"%PDF-":
        return [{"url": final_url, "title": doc.get("title", ""), "text": pdf_text(body)}]
    html = body.decode("utf-8", errors="replace")
    out = []
    if depth == 0:
        for link in pdf_links(html, final_url)[:2]:
            try:
                out += read(link, fetch, depth=1)
            except ImportError:
                raise
            except Exception:
                continue
    if not out and looks_like_filing(final_url, doc.get("title", "")):
        out.append({"url": final_url, "title": doc.get("title", ""), "text": html_text(body)})
    return out


def excerpt(text: str) -> str:
    text = str(text or "")
    if len(text) <= HEAD_CHARS + TAIL_CHARS:
        return text
    return text[:HEAD_CHARS] + "\n[... middle of the document left out ...]\n" + text[-TAIL_CHARS:]


# v13.37: the answer's shape, enforced by Gemini (response_schema); the quote check below still decides what is kept
SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "kind": {"type": "string", "enum": list(KINDS)}, "paragraph": {"type": "string"}, "text": {"type": "string"},
    "quote": {"type": "string"}, "covers": {"type": "string"}, "exceptions": {"type": "string"},
    "not_covered": {"type": "string"}, "decided": {"type": "string"}, "left_open": {"type": "string"},
    "stage": {"type": "string"}}, "required": ["kind", "text", "quote"]}}}, "required": ["items"]}


def extract_prompt(doc: Mapping[str, str], labels: Sequence[str]) -> str:
    return ("You are reading a court filing for an analyst. Story: " + " | ".join(_clean(l)[:160] for l in labels[:2])
            + "\nDocument: " + _clean(doc.get("title"))[:200] + " (" + _clean(doc.get("url"))[:200] + ")\n\n"
            "List what an expert would pull out of it, at most " + str(MAX_ITEMS) + " items:\n"
            "- order_requested: each order or remedy asked for (e.g. bans, approvals, penalties), with WHO and WHAT it "
            "covers, its EXCEPTIONS as stated (or 'none stated'), and what it does NOT reach (other companies, "
            "other products, parental consent, existing users ...);\n"
            "- argument: the main arguments, especially any that use the other side's own statements;\n"
            "- legal_basis: the statutes or legal tests relied on;\n- deadline: dates, hearings, time limits;\n"
            "- fact: a contingency, condition or number that headlines would miss;\n"
            "- ruling: for a court order or opinion, each decision - with \"decided\" (exactly what the court decided), "
            "\"left_open\" (what it expressly did not decide or left for later) and \"stage\" (e.g. motion to dismiss, "
            "temporary injunction, summary judgment, appeal).\n"
            "Every item needs \"quote\": 8 to 40 words copied EXACTLY from the document, and \"paragraph\": its "
            "paragraph or section number if the document has one.\n"
            'Return JSON {"items":[{"kind":"order_requested|argument|legal_basis|deadline|fact|ruling","paragraph":"",'
            '"text":"one plain sentence","quote":"","covers":"","exceptions":"","not_covered":"","decided":"",'
            '"left_open":"","stage":""}]}.\n\nDOCUMENT:\n'
            + excerpt(doc.get("text", "")))


def _parse(answer: Any) -> Any:
    if isinstance(answer, Mapping):
        return answer
    text = str(answer or "").strip()
    match = re.search(r"\{.*\}", text, re.S)
    return json.loads(match.group(0) if match else text)


def verified_items(answer: Any, doc_text: str) -> tuple[list[dict[str, str]], int]:
    """(items whose quote is in the document, number dropped)."""
    try:
        rows = _parse(answer).get("items") or []
    except Exception:
        return [], 0
    whole = _squash(doc_text)
    kept, dropped = [], 0
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        quote, kind = _clean(row.get("quote")), _clean(row.get("kind"))
        if kind not in KINDS or len(quote.split()) < 6 or _squash(quote) not in whole or not _clean(row.get("text")):
            dropped += 1
            continue
        kept.append({k: _clean(row.get(k))[:400] for k in ("kind", "paragraph", "text", "quote", "covers",
                                                            "exceptions", "not_covered", "decided", "left_open", "stage")})
    return kept[:MAX_ITEMS], dropped


LABELS = {"order_requested": "Requested order", "argument": "Argument", "legal_basis": "Legal basis",
          "deadline": "Date or deadline", "fact": "Condition or figure", "ruling": "Court decision"}


def records(items: Sequence[Mapping[str, str]], doc: Mapping[str, str]) -> list[dict[str, Any]]:
    out = []
    for item in items:
        where = f", para. {item['paragraph']}" if item.get("paragraph") else ""
        parts = [f"{LABELS.get(item['kind'], 'Item')} in {doc.get('title') or 'the filing'}{where} (the filing itself: "
                 + ("a court decision)" if item["kind"] == "ruling" else "a request or an allegation, not a court finding)") + ": " + item["text"]]
        if item["kind"] == "order_requested":
            if item.get("covers"):
                parts.append("Covers: " + item["covers"] + ".")
            parts.append("Exceptions stated: " + (item.get("exceptions") or "none stated") + ".")
            if item.get("not_covered"):
                parts.append("Does not reach (reading of the document, not stated in it): " + item["not_covered"] + ".")
        if item["kind"] == "ruling":   # v13.34 (Lawfare on Garcia, score 8): what was and was not decided, and when
            if item.get("stage"):
                parts.append("Stage: " + item["stage"] + ".")
            if item.get("decided"):
                parts.append("Decided: " + item["decided"] + ".")
            parts.append("Left open: " + (item.get("left_open") or "not stated") + ".")
        parts.append(f'Quoted: "{item["quote"]}"')
        text = " ".join(parts)
        key = hashlib.sha1((doc.get("url", "") + item["quote"]).encode("utf-8")).hexdigest()[:16].upper()
        out.append({
            "evidence_id": f"EVID-FILING-{key}", "source_id": "FILING", "event_id": "",
            "evidence_type": "primary_document", "evidence_role": "feasibility_evidence",
            "text": text, "source_excerpt": item["quote"], "claim": item["text"],
            "source_url": doc.get("url", ""), "source_title": doc.get("title", ""),
            "gap_type": "primary_document", "analytical_context_only": True, "direct_event_evidence": False,
            "admission_status": "admitted", "claim_status": "reported_claim",
            "filing_item": dict(item),
            "structured_payload": {"analytical_context_only": True, "retrieved_by": VERSION,
                                   "prohibited_uses": ["observed_event_count", "court_finding"]},
        })
    return out


def prompt_block(recs: Sequence[Mapping[str, Any]]) -> str:
    if not recs:
        return ""
    lines = [f"- [{r['evidence_id']}] {r['text']}" for r in recs]
    return ("FROM THE FILINGS - read from the court documents themselves (requests and allegations, not findings; "
            "cite the FILING id):\n" + "\n".join(lines)
            + "\nBuild on these first: name the paragraph, say exactly what an order would and would not cover, and "
              "what follows for the parties it reaches - and for those it leaves out.")


def build(labels: Sequence[str], rows: Sequence[Mapping[str, Any]], analysis: Sequence[Mapping[str, Any]],
          ask: Callable[[str], Any], answer: Callable[[str], Mapping[str, Any]] | None = None,
          fetch: Callable[[str], tuple[bytes, str, str]] = _fetch) -> dict[str, Any]:
    """{"records", "block", "receipt"} - never raises."""
    receipt: dict[str, Any] = {"version": VERSION, "candidates": 0, "read": [], "failed": [], "items_kept": 0,
                               "items_dropped_quote_not_found": 0}
    found: list[dict[str, Any]] = []
    if answer is not None:
        try:
            result = answer(search_prompt(labels))
            found = [dict(link, _grounded=True) for link in result.get("links") or []]
            found += [{"url": u, "title": ""} for u in re.findall(r"https?://[^\s|)\]]+", _clean(result.get("text")))
                      if looks_like_filing(u)]
        except Exception as error:
            receipt["search"] = "failed:" + type(error).__name__
    docs = candidates(rows, analysis, found)
    receipt["candidates"] = len(docs)
    texts: list[dict[str, str]] = []
    seen_text: set[str] = set()
    for doc in docs:
        if len(texts) >= MAX_DOCUMENTS:
            break
        try:
            for got in read(doc, fetch):
                key = _squash(got["text"])[:2000]
                if len(_squash(got["text"])) > 2000 and key not in seen_text and len(texts) < MAX_DOCUMENTS:
                    seen_text.add(key)
                    texts.append(got)
        except ImportError:
            receipt["failed"].append({"url": doc["url"][:200], "reason": "pypdf not installed (pip install pypdf)"})
        except Exception as error:
            receipt["failed"].append({"url": doc["url"][:200], "reason": type(error).__name__})
    out: list[dict[str, Any]] = []
    for doc in texts:
        try:
            items, dropped = verified_items(ask(extract_prompt(doc, labels)), doc["text"])
        except Exception as error:
            receipt["failed"].append({"url": doc["url"][:200], "reason": "extract:" + type(error).__name__})
            continue
        receipt["read"].append({"url": doc["url"][:200], "title": doc.get("title", "")[:120],
                                "characters": len(doc["text"]), "items": len(items)})
        receipt["items_kept"] += len(items)
        receipt["items_dropped_quote_not_found"] += dropped
        out += records(items, doc)
    return {"records": out, "block": prompt_block(out), "receipt": receipt}
