"""v13.38: getting the filing when the site blocks the download (research report of 6 Dec 2026)."""
import json

import pytest

from services import document_fetch, filings

PETITION = ("PLAINTIFF'S ORIGINAL PETITION. 208. Plaintiff asks the Court to enjoin Defendant from j. Releasing any new "
            "artificial intelligence model to Texas users unless an independent evaluator has certified it. " * 40)


class FakeResponse:
    def __init__(self, status, body=b"", headers=None, url=""):
        self.status_code, self._body, self.headers, self.url = status, body, headers or {}, url

    def iter_content(self, size):
        yield self._body


@pytest.fixture(autouse=True)
def _fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("EVENT_INTELLIGENCE_FILING_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("EVENT_INTELLIGENCE_FETCH_FALLBACKS", "wayback,jina")
    monkeypatch.setattr(document_fetch, "_pause", lambda name, gap: None)
    document_fetch.reset()


def _route(monkeypatch, table, seen):
    import requests

    def get(url, headers=None, timeout=None, stream=None):
        seen.append((url, dict(headers or {})))
        for prefix, response in table:
            if url.startswith(prefix):
                return response(url) if callable(response) else response
        return FakeResponse(404, b"", {}, url)
    monkeypatch.setattr(requests, "get", get)


def test_blocked_site_falls_back_to_the_wayback_copy_and_keeps_bytes_hash_and_source(monkeypatch):
    pdf = "https://www.texasattorneygeneral.gov/sites/default/files/OpenAI.pdf"
    seen = []
    _route(monkeypatch, [
        (pdf, FakeResponse(403, b"<html>Access Denied ... Reference #18.abc</html>", {"server": "AkamaiGHost"}, pdf)),
        ("https://archive.org/wayback/available", FakeResponse(200, json.dumps({"archived_snapshots": {}}).encode())),
        ("https://web.archive.org/cdx/", FakeResponse(200, json.dumps([["timestamp", "original"],
                                                                         ["20261001120000", pdf]]).encode())),
        ("https://web.archive.org/web/20261001120000id_/", FakeResponse(200, b"%PDF-1.7 bytes", {"content-type": "application/pdf"})),
    ], seen)
    body, kind, final = document_fetch.fetch(pdf, referer="https://www.texasattorneygeneral.gov/news/x", sleep=lambda s: None)
    assert body == b"%PDF-1.7 bytes" and "pdf" in kind
    info = document_fetch.provenance(final)
    assert info["via"] == "wayback" and info["snapshot"] == "20261001120000" and len(info["sha256"]) == 64
    assert "akamai" in info["tried"][0]["reason"]
    first = seen[0][1]
    assert first["Referer"].endswith("/news/x") and "application/pdf" in first["Accept"] and "github.com" in first["User-Agent"]
    # cached: a second fetch makes no request
    seen.clear()
    assert document_fetch.fetch(pdf, sleep=lambda s: None)[0] == b"%PDF-1.7 bytes" and seen == []


def test_retry_after_is_honoured_then_jina_is_used_when_no_archive(monkeypatch):
    url = "https://ag.example.gov/files/complaint.pdf"
    calls, waits = {"n": 0}, []

    def site(u):
        calls["n"] += 1
        return FakeResponse(429, b"", {"Retry-After": "7"}, u)
    _route(monkeypatch, [
        (url, site),
        ("https://archive.org/wayback/available", FakeResponse(200, b"{}")),
        ("https://web.archive.org/cdx/", FakeResponse(200, b"[]")),
        ("https://r.jina.ai/", FakeResponse(200, ("COMPLAINT. " + "The defendant designed the product. " * 30).encode())),
    ], [])
    body, kind, _ = document_fetch.fetch(url, sleep=waits.append)
    assert calls["n"] == document_fetch.RETRIES and waits[0] == 7.0
    assert kind.startswith("text/plain") and b"COMPLAINT" in body
    assert document_fetch.provenance(url)["via"] == "jina"


def test_every_method_failing_raises_blocked_with_reasons(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_FETCH_FALLBACKS", "wayback")
    url = "https://ag.example.gov/files/x.pdf"
    _route(monkeypatch, [(url, FakeResponse(403, b"", {"server": "cloudflare"}, url)),
                         ("https://archive.org/", FakeResponse(200, b"{}")), ("https://web.archive.org/cdx/", FakeResponse(200, b"[]"))], [])
    with pytest.raises(document_fetch.Blocked) as caught:
        document_fetch.fetch(url, sleep=lambda s: None)
    assert [t["via"] for t in caught.value.tried] == ["direct", "wayback"]
    assert "cloudflare" in caught.value.tried[0]["reason"] and "no archived copy" in caught.value.tried[1]["reason"]


def test_scanned_pdf_is_transcribed_by_gemini_and_the_record_says_so(monkeypatch):
    monkeypatch.setattr(filings, "pdf_text", lambda body: "")
    monkeypatch.setattr(filings, "page_count", lambda body: 30)
    sent = []

    def transcribe(body, prompt):
        sent.append((body, prompt))
        return PETITION
    doc = filings.read({"url": "u.pdf", "title": "Petition"}, fetch=lambda u: (b"%PDF-scan", "application/pdf", u),
                       transcribe=transcribe)[0]
    assert doc["text_source"] == "gemini_transcription" and sent[0][0] == b"%PDF-scan" and "exactly" in sent[0][1]
    items, _ = filings.verified_items({"items": [{"kind": "order_requested", "text": "Evaluator gate.",
                                                  "quote": "Releasing any new artificial intelligence model to Texas users unless"}]},
                                      doc["text"])
    rec = filings.records(items, doc)[0]
    assert "transcribed by Gemini" in rec["text"] and rec["structured_payload"]["document"]["text_source"] == "gemini_transcription"


def test_scanned_pdf_without_gemini_is_reported():
    import io
    from pypdf import PdfWriter
    writer, out = PdfWriter(), io.BytesIO()
    for _ in range(3):
        writer.add_blank_page(width=612, height=792)   # an image-only scan has no text layer either
    writer.write(out)
    doc = filings.read({"url": "u.pdf"}, fetch=lambda u: (out.getvalue(), "application/pdf", u))[0]
    assert doc["pages"] == 3 and doc["text_source"] == "pypdf_scanned_not_transcribed"


def test_documentcloud_copy_is_used_and_labelled_when_the_site_blocks():
    def get_json(url):
        assert "q=" in url
        return {"results": [
            {"id": 1, "slug": "texas-v-openai-petition", "title": "Texas v. OpenAI original petition",
             "asset_url": "https://s3.documentcloud.org/", "canonical_url": "https://www.documentcloud.org/documents/1-x",
             "source": "Texas Tribune"},
            {"id": 2, "slug": "recipe", "title": "Chocolate recipe", "asset_url": "https://s3.documentcloud.org/"}]}
    got = filings.documentcloud(["Texas sues OpenAI over ChatGPT safety"], get_json, lambda url: PETITION)
    assert len(got) == 1 and got[0]["via"] == "documentcloud" and got[0]["mirror_source"] == "Texas Tribune"
    rec = filings.records([{"kind": "argument", "text": "t", "quote": "q"}], got[0])[0]
    assert "DocumentCloud by Texas Tribune" in rec["text"] and "check against the official filing" in rec["text"]


def test_url_context_items_are_unverified_context_never_evidence():
    url = "https://ag.example.gov/files/blocked.pdf"

    def fetch(u):
        raise document_fetch.Blocked([{"via": "direct", "reason": "HTTP 403 (akamai bot screen)"}])

    def reader(urls, prompt):
        assert urls == [url] and "URL tool" in prompt
        return {"text": json.dumps({"items": [{"kind": "order_requested", "text": "Ban for minors.", "quote": "x"}]}),
                "status": {url: "URL_RETRIEVAL_STATUS_SUCCESS"}}
    got = filings.build(["Florida sues OpenAI"], [{"url": url}], [], ask=lambda p: {}, fetch=fetch,
                        url_reader=reader, mirror_search=lambda labels: [])
    assert got["records"] == [] and got["block"] == ""
    assert "NOT CHECKED" in got["unverified_block"] and "do NOT cite" in got["unverified_block"]
    assert got["receipt"]["url_context"]["items_unverified"] == 1
    assert got["receipt"]["failed"][0]["tried"][0]["via"] == "direct"


def test_writer_sees_filing_leads_alongside_other_unverified_context(monkeypatch):
    from services import story_inputs

    class Orch:
        FILING_RECORDS_MAX = 8

        def _grounded_helper(self):
            return False

        def _ask_briefing_model(self, p, schema=None):
            return {}
    monkeypatch.setenv("EVENT_INTELLIGENCE_FILINGS", "1")
    monkeypatch.setattr(filings, "build", lambda *a, **k: {"records": [], "block": "", "receipt": {},
                                                           "unverified_block": "FILINGS READ BY GEMINI URL CONTEXT - NOT CHECKED"})
    view = {"unverified_block": "LEGAL CONTEXT NOT CHECKED"}
    story_inputs.build(Orch(), ["Florida sues OpenAI"], [], [], view)
    assert "LEGAL CONTEXT NOT CHECKED" in view["unverified_block"] and "URL CONTEXT - NOT CHECKED" in view["unverified_block"]
