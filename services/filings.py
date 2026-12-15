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

VERSION = "filings-v2"   # v13.38: fallback chain, scanned PDFs, DocumentCloud, URL context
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


def _fetch(url: str, referer: str = "") -> tuple[bytes, str, str]:
    """v13.38: cache, then an honest direct download with retries, then the Wayback Machine, then Jina Reader
    (services/document_fetch.py). Raises document_fetch.Blocked with every method's reason."""
    from services import document_fetch
    return document_fetch.fetch(url, referer=referer)


def pdf_text(body: bytes) -> str:
    from pypdf import PdfReader   # ImportError is reported in the receipt
    reader = PdfReader(io.BytesIO(body))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def page_count(body: bytes) -> int:
    try:
        from pypdf import PdfReader
        return max(1, len(PdfReader(io.BytesIO(body)).pages))
    except Exception:
        return 1


def body_text(body: bytes, kind: str) -> str:
    """v13.38: PDF, Jina Reader text, or HTML."""
    if "pdf" in kind or body[:5] == b"%PDF-":
        return pdf_text(body)
    if kind.startswith("text/plain"):
        return body.decode("utf-8", errors="replace")
    return html_text(body)


def html_text(body: bytes) -> str:
    parser = _Text()
    try:
        parser.feed(body.decode("utf-8", errors="replace"))
    except Exception:
        pass
    return "\n".join(parser.parts)


SCANNED_CHARS_PER_PAGE = 200   # report of 6 Dec: under ~200 extracted characters a page, treat the PDF as scanned
TRANSCRIBE_MAX_PAGES = 80
TRANSCRIBE_PROMPT = ("This is a court filing. Transcribe its text exactly as written, in reading order, keeping "
                     "paragraph and section numbers and footnote numbers. Start each page with '=== page N ==='. "
                     "Do not summarise, correct or leave anything out; write [illegible] where you cannot read a word.")


def _provenance(url: str) -> dict[str, Any]:
    try:
        from services import document_fetch
        info = document_fetch.provenance(url)
    except Exception:
        info = {}
    return {k: info[k] for k in ("via", "sha256", "snapshot", "archive_url", "cache_path", "fetched_at") if info.get(k)}


def _pdf_doc(body: bytes, final_url: str, title: str,
             transcribe: Callable[[bytes, str], str] | None) -> dict[str, Any]:
    """v13.38: pypdf first; a scanned PDF (little or no text layer) goes to Gemini, which reads pages as images."""
    try:
        text = pdf_text(body)
    except ImportError:
        if transcribe is None:
            raise
        text = ""
    pages = page_count(body)
    out: dict[str, Any] = {"url": final_url, "title": title, "text": text, "pages": pages, "text_source": "pypdf"}
    if len(text.strip()) < SCANNED_CHARS_PER_PAGE * pages:
        if transcribe is None:
            out["text_source"] = "pypdf_scanned_not_transcribed"
        elif pages > TRANSCRIBE_MAX_PAGES:
            out["text_source"] = f"pypdf_scanned_too_long_{pages}_pages"
        else:
            read_text = _clean_lines(transcribe(body, TRANSCRIBE_PROMPT))
            if len(read_text) > len(text.strip()):
                out.update(text=read_text, text_source="gemini_transcription")
    return out


def _clean_lines(value: Any) -> str:
    return "\n".join(line.rstrip() for line in str(value or "").splitlines()).strip()


def read(doc: Mapping[str, str], fetch: Callable[..., tuple[bytes, str, str]] = _fetch,
         depth: int = 0, transcribe: Callable[[bytes, str], str] | None = None,
         referer: str = "") -> list[dict[str, Any]]:
    """[{"url","title","text","text_source",...provenance}] - a PDF, or a government page and the filing PDFs it links to."""
    body, kind, final_url = fetch(doc["url"], referer=referer) if fetch is _fetch else fetch(doc["url"])
    kind = str(kind or "").casefold()
    if "pdf" in kind or body[:5] == b"%PDF-":
        return [dict(_pdf_doc(body, final_url, doc.get("title", ""), transcribe), **_provenance(final_url))]
    if kind.startswith("text/plain"):   # v13.38: Jina Reader's text of a page or PDF the site would not serve
        return [{"url": final_url, "title": doc.get("title", ""), "text": body.decode("utf-8", errors="replace"),
                 "text_source": "reader_text", **_provenance(final_url)}]
    html = body.decode("utf-8", errors="replace")
    out = []
    if depth == 0:
        for link in pdf_links(html, final_url)[:2]:
            try:
                out += read(link, fetch, depth=1, transcribe=transcribe, referer=final_url)
            except ImportError:
                raise
            except Exception:
                continue
    if not out and looks_like_filing(final_url, doc.get("title", "")):
        out.append({"url": final_url, "title": doc.get("title", ""), "text": html_text(body), "text_source": "html",
                    **_provenance(final_url)})
    return out


# ---------------------------------------------------------------- v13.38: DocumentCloud copies
DOCUMENTCLOUD_API = "https://api.www.documentcloud.org/api/documents/search/"
DOCUMENTCLOUD_MAX = 2
_STOP = {"the", "and", "for", "with", "from", "that", "this", "over", "into", "after", "about", "against", "sues",
         "says", "court", "state", "files", "filed", "lawsuit", "suit", "attorney", "general"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9]{3,}", str(text or "").casefold()) if w not in _STOP}


def documentcloud_query(labels: Sequence[str]) -> str:
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9]{3,}", " ".join(labels[:1])) if w.casefold() not in _STOP]
    return " ".join(dict.fromkeys(words))[:120]


class NotJson(ValueError):
    """v13.47.1: the API answered with something other than JSON - the message says what came back."""


def _http_json(url: str) -> Any:
    """v13.47.1 (14 Dec log: "documentcloud": "failed:JSONDecodeError", with no clue why): the DocumentCloud API
    (api.www.documentcloud.org/api - its public search needs no key) is asked with a plain JSON Accept header first;
    the browser-like headers used for news pages can get an HTML page back. If the answer is still not JSON, the
    error names the HTTP status, content type and the start of the page, so the run log shows the real cause."""
    from services import document_fetch
    import requests
    last = None
    for headers in ({"Accept": "application/json", "User-Agent": "event-intelligence/1.0 (research tool)"},
                    document_fetch.headers(pdf=False)):
        response = requests.get(url, headers=headers, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        try:
            return response.json()
        except ValueError:
            last = (f"HTTP {response.status_code}, {response.headers.get('content-type', '?')}: "
                    + " ".join(response.text[:120].split()))
    raise NotJson(last or "not JSON")


def _http_text(url: str) -> str:
    from services import document_fetch
    import requests
    response = requests.get(url, headers=document_fetch.headers(pdf=False), timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.text


def documentcloud(labels: Sequence[str], get_json: Callable[[str], Any] = _http_json,
                  get_text: Callable[[str], str] = _http_text) -> list[dict[str, Any]]:
    """Public documents newsrooms uploaded that look like this story's filing (title is filing-like and shares
    at least two distinctive words with the story). Coverage depends on a newsroom having uploaded it, so
    each copy is labelled and must be checked against the official filing."""
    from urllib.parse import quote_plus
    query = documentcloud_query(labels)
    if not query:
        return []
    data = get_json(f"{DOCUMENTCLOUD_API}?q={quote_plus(query)}&per_page=8")
    story = _words(" ".join(labels))
    out = []
    for row in (data or {}).get("results") or []:
        title = _clean(row.get("title"))
        if (len(out) >= DOCUMENTCLOUD_MAX or not any(w in title.casefold() for w in FILING_WORDS)
                or len(_words(title) & story) < 2):
            continue
        asset, ident, slug = _clean(row.get("asset_url")), row.get("id"), _clean(row.get("slug"))
        if not (asset and ident and slug):
            continue
        try:
            text = get_text(f"{asset.rstrip('/')}/documents/{ident}/{slug}.txt")
        except Exception:
            continue
        if len(_squash(text)) < 2000:
            continue
        url = _clean(row.get("canonical_url")) or f"https://www.documentcloud.org/documents/{ident}-{slug}"
        out.append({"url": url, "title": title, "text": text, "text_source": "documentcloud_text",
                    "via": "documentcloud", "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                    "mirror_source": _clean(row.get("source"))[:80]})
    return out


# ---------------------------------------------------------------- v13.38: Gemini URL context, last resort
def url_context_prompt(urls: Sequence[str], labels: Sequence[str]) -> str:
    return (extract_prompt({"title": "court filing", "url": " ".join(urls)}, labels).split("\n\nDOCUMENT:")[0]
            + "\n\nRead the document(s) at these addresses with your URL tool and answer only from them:\n"
            + "\n".join(urls) + "\nIf you cannot open a document, return {\"items\": []}.")


def unverified_items(answer: Any) -> list[dict[str, str]]:
    if isinstance(answer, Mapping) and "items" not in answer and "text" in answer:
        answer = answer.get("text")   # GeminiGroundedSearch.url_context returns {"text", "status"}
    try:
        rows = _parse(answer).get("items") or []
    except Exception:
        return []
    return [{k: _clean(r.get(k))[:300] for k in ("kind", "paragraph", "text", "quote")}
            for r in rows if isinstance(r, Mapping) and _clean(r.get("kind")) in KINDS and _clean(r.get("text"))][:MAX_ITEMS]


def unverified_block(items: Sequence[Mapping[str, str]], urls: Sequence[str]) -> str:
    if not items:
        return ""
    lines = [f"- {LABELS.get(i['kind'], 'Item')}" + (f" (para. {i['paragraph']})" if i.get("paragraph") else "")
             + f": {i['text']}" for i in items]
    return ("FILINGS READ BY GEMINI URL CONTEXT - NOT CHECKED (" + ", ".join(u[:120] for u in urls) + "): the "
            "document text was never returned, so these quotes could not be compared with the filing. Use them as "
            "leads only; do NOT cite or quote them, and do NOT build an insight on them alone.\n" + "\n".join(lines))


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
        note = source_note(doc)   # v13.38: where the text came from, when it was not the official site's file
        if note:
            parts.append(note)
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
                                   "prohibited_uses": ["observed_event_count", "court_finding"],
                                   "document": {k: doc[k] for k in ("via", "sha256", "snapshot", "archive_url",
                                                                     "cache_path", "text_source", "mirror_source")
                                                if doc.get(k)}},
        })
    return out


def source_note(doc: Mapping[str, Any]) -> str:
    via, source = doc.get("via"), doc.get("text_source")
    notes = []
    if via == "wayback":
        notes.append(f"Read from the Internet Archive copy of {str(doc.get('snapshot', ''))[:8]} ({doc.get('archive_url', '')}).")
    elif via == "jina":
        notes.append("Read through a text-reader service because the site blocked the download.")
    elif via == "documentcloud":
        notes.append("Read from a copy uploaded to DocumentCloud" + (f" by {doc['mirror_source']}" if doc.get("mirror_source") else "")
                     + " - check against the official filing before relying on it.")
    if source == "gemini_transcription":
        notes.append("The PDF was scanned; its text was transcribed by Gemini, so the quote is close to, not "
                     "guaranteed to be, the exact wording.")
    return " ".join(notes)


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
          fetch: Callable[..., tuple[bytes, str, str]] = _fetch,
          transcribe: Callable[[bytes, str], str] | None = None,
          url_reader: Callable[[Sequence[str], str], Any] | None = None,
          mirror_search: Callable[[Sequence[str]], list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """{"records", "block", "unverified_block", "receipt"} - never raises.

    v13.38: documents the site would not serve come from the cache, the Wayback Machine or Jina Reader (fetch);
    scanned PDFs are transcribed by Gemini (transcribe); if fewer than MAX_DOCUMENTS were read, DocumentCloud
    copies are searched (mirror_search); if none was read, Gemini URL context reads the blocked addresses
    (url_reader) - its items are unverified context, never evidence."""
    receipt: dict[str, Any] = {"version": VERSION, "candidates": 0, "read": [], "failed": [], "items_kept": 0,
                               "items_dropped_quote_not_found": 0}
    found: list[dict[str, Any]] = []
    if answer is not None:
        try:
            result = answer(search_prompt(labels))
            # v13.46 (run of 14 Dec: the Texas petition search found 0 candidates with no error): what Google
            # returned, so the receipt shows whether it searched at all
            receipt["search_answer"] = {"status": _clean(result.get("status")) or "ok",
                                        "links": len(result.get("links") or []),
                                        "characters": len(_clean(result.get("text")))}
            found = [dict(link, _grounded=True) for link in result.get("links") or []]
            found += [{"url": u, "title": ""} for u in re.findall(r"https?://[^\s|)\]]+", _clean(result.get("text")))
                      if looks_like_filing(u)]
        except Exception as error:
            receipt["search"] = "failed:" + type(error).__name__
    docs = candidates(rows, analysis, found)
    receipt["candidates"] = len(docs)
    texts: list[dict[str, Any]] = []
    seen_text: set[str] = set()
    blocked: list[str] = []

    def add(got: Mapping[str, Any]) -> None:
        key = _squash(got["text"])[:2000]
        if len(_squash(got["text"])) > 2000 and key not in seen_text and len(texts) < MAX_DOCUMENTS:
            seen_text.add(key)
            texts.append(dict(got))

    for doc in docs:
        if len(texts) >= MAX_DOCUMENTS:
            break
        try:
            for got in read(doc, fetch, transcribe=transcribe):
                add(got)
        except ImportError:
            receipt["failed"].append({"url": doc["url"][:200], "reason": "pypdf not installed (pip install pypdf)"})
        except Exception as error:
            entry = {"url": doc["url"][:200], "reason": type(error).__name__}
            if getattr(error, "tried", None):
                entry["tried"] = error.tried
            receipt["failed"].append(entry)
            blocked.append(doc["url"])
    if mirror_search is None and os.getenv("EVENT_INTELLIGENCE_DOCUMENTCLOUD", "1") != "0" and docs:
        mirror_search = documentcloud
    if mirror_search is not None and len(texts) < MAX_DOCUMENTS:
        try:
            mirrors = mirror_search(list(labels))
            receipt["documentcloud"] = len(mirrors)
            for got in mirrors:
                add(got)
        except Exception as error:
            receipt["documentcloud"] = "failed:" + type(error).__name__ + (
                ": " + str(error)[:200] if isinstance(error, NotJson) else "")   # v13.47.1: say what came back
    unverified: list[dict[str, str]] = []
    if not texts and blocked and url_reader is not None:
        urls = blocked[:2]
        try:
            got = url_reader(urls, url_context_prompt(urls, labels))
            unverified = unverified_items(got)
            receipt["url_context"] = {"urls": [u[:200] for u in urls], "items_unverified": len(unverified),
                                      "retrieval": dict(got.get("status") or {}) if isinstance(got, Mapping) else {}}
        except Exception as error:
            receipt["url_context"] = {"urls": [u[:200] for u in urls], "error": type(error).__name__}
    out: list[dict[str, Any]] = []
    for doc in texts:
        if doc.get("text_source") in {"pypdf_scanned_not_transcribed"} or str(doc.get("text_source", "")).startswith("pypdf_scanned_too_long"):
            receipt["failed"].append({"url": doc["url"][:200], "reason": doc["text_source"]})
        try:
            items, dropped = verified_items(ask(extract_prompt(doc, labels)), doc["text"])
        except Exception as error:
            receipt["failed"].append({"url": doc["url"][:200], "reason": "extract:" + type(error).__name__})
            continue
        receipt["read"].append({"url": doc["url"][:200], "title": doc.get("title", "")[:120],
                                "characters": len(doc["text"]), "items": len(items),
                                **{k: doc[k] for k in ("via", "text_source", "sha256", "snapshot") if doc.get(k)}})
        receipt["items_kept"] += len(items)
        receipt["items_dropped_quote_not_found"] += dropped
        out += records(items, doc)
    return {"records": out, "block": prompt_block(out), "receipt": receipt,
            "unverified_block": unverified_block(unverified, blocked[:2])}
