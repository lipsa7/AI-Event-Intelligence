"""Source-backed rows from a Google-grounded Gemini answer, in two passes when needed (v13.46, 14 Dec 2026).

Why
---
On 14 Dec the story timeline, parallel cases and people involved came back with 0 lines for both stories, status
"ok". Each parser asked Gemini (with Google Search) for lines like "CASE | who | court | ..." and kept a line only
if one of Google's grounding segments matched it as text. Google ties sources to SPANS of the answer, chosen by
the model along its own sentences - not to our pipe-separated rows - so a segment can cover half a row or two rows
and the text match fails (research report of 14 Dec, mechanism 1; Gemini docs: groundingSupports.segment has
startIndex/endIndex into the answer text).

How (no extra call when the first pass works)
---------------------------------------------
1. Offsets first: each grounding segment is located in the answer text; a row gets the sources of every segment
   whose span overlaps the row's span. The old text match is kept as a second way.
2. Two passes when no row is backed but the answer HAS grounded segments: a second call with NO search tool
   (the briefing model) is given the original request and the grounded sentences, numbered S1, S2, ..., and
   writes the rows again from those sentences only, ending each row with the S numbers it used. A row's sources
   are the sources of the sentences it names; a row naming none is dropped.
3. If the answer has no grounded segments at all (Google ran no search), nothing can be backed: the receipt says so.
The rows still go through the page check (services/source_verify.py) where the caller has one.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping, Sequence

VERSION = "grounded-rows-v1"
_CONVERT: dict[str, Callable[[str], Any] | None] = {"ask": None}
_REFS = re.compile(r"\|\s*((?:S\d+\s*,?\s*)+)\s*$", re.I)
LAST: dict[str, Any] = {}


def set_converter(ask: Callable[[str], Any] | None) -> None:
    """The no-search model used for the second pass (set by the orchestrator at the start of a run)."""
    _CONVERT["ask"] = ask


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _is_row(line: str, prefix: str) -> bool:
    head = line.strip().lstrip("-* ").strip().upper()
    return head.startswith(prefix.upper() + " |") or head.startswith(prefix.upper() + "|")


def _offset_sources(text: str, supported: Sequence[Mapping[str, Any]]) -> list[tuple[int, int, list[dict]]]:
    """(start, end, sources) of each grounding segment as CHARACTER positions in the answer text. Gemini gives
    UTF-8 byte offsets; they are converted. Without offsets the segment text is searched for."""
    data = text.encode("utf-8")
    spans = []
    for support in supported:
        srcs = [dict(s) for s in support.get("sources") or [] if s.get("url")]
        if isinstance(support.get("end_byte"), int):
            a = len(data[:int(support.get("start_byte") or 0)].decode("utf-8", errors="ignore"))
            b = len(data[:int(support["end_byte"])].decode("utf-8", errors="ignore"))
            if b > a:
                spans.append((a, b, srcs))
                continue
        seg = str(support.get("text") or "").strip()
        if len(seg) < 8:
            continue
        start = text.find(seg)
        if start >= 0:
            spans.append((start, start + len(seg), srcs))
    return spans


def backed_lines(answer: Mapping[str, Any], prefix: str, converter: Callable[[str], Any] | None = None
                 ) -> list[tuple[str, list[dict[str, str]]]]:
    """[(row text, its sources)] for the rows starting with PREFIX that grounding ties to sources."""
    from services.story_timeline import _sources_for
    answer = answer if isinstance(answer, Mapping) else {}
    text = str(answer.get("text") or "")
    supported = [s for s in answer.get("supported") or [] if isinstance(s, Mapping)]
    receipt = {"version": VERSION, "prefix": prefix, "characters": len(text), "segments": len(supported),
               "links": len(answer.get("links") or []), "format_lines": 0, "backed_first_pass": 0,
               "second_pass": "not needed", "backed": 0}
    spans = _offset_sources(text, supported)
    out: list[tuple[str, list[dict[str, str]]]] = []
    pos = 0
    for raw in text.splitlines(keepends=True):
        start, end = pos, pos + len(raw)
        pos = end
        if not _is_row(raw, prefix):
            continue
        receipt["format_lines"] += 1
        sources: list[dict[str, str]] = []
        for s_start, s_end, srcs in spans:
            if s_start < end and s_end > start:
                sources += [s for s in srcs if s not in sources]
        for s in _sources_for(raw, supported):
            if s not in sources:
                sources.append(s)
        if sources:
            out.append((raw.strip(), sources))
    receipt["backed_first_pass"] = len(out)
    if not out:
        if not supported:
            receipt["second_pass"] = "impossible: the answer has no grounded segments (no search was run)"
        else:
            ask = converter or _CONVERT["ask"]
            if ask is None:
                receipt["second_pass"] = "no converter model"
            else:
                out = _second_pass(answer, prefix, supported, ask, receipt)
    receipt["backed"] = len(out)
    LAST[prefix] = receipt
    return out


def second_pass_prompt(request: str, prefix: str, supported: Sequence[Mapping[str, Any]]) -> str:
    sentences = "\n".join(f"S{n}: {_clean(s.get('text'))}" for n, s in enumerate(supported, start=1))
    return ("Below is a REQUEST that was answered with web search, and the SENTENCES of that answer that the search "
            "results back, numbered. Write the lines the request asks for, in exactly its format (each line starts "
            f"with '{prefix} |'), using ONLY facts stated in the sentences - no outside knowledge. End EVERY line with "
            "' | S' and the numbers of the sentences it comes from, e.g. ' | S2,S5'. Leave out anything the sentences "
            "do not state. No other text.\n\nREQUEST:\n" + _clean(request)[:3000] + "\n\nSENTENCES:\n" + sentences)


def _second_pass(answer: Mapping[str, Any], prefix: str, supported: Sequence[Mapping[str, Any]],
                 ask: Callable[[str], Any], receipt: dict[str, Any]) -> list[tuple[str, list[dict[str, str]]]]:
    try:
        reply = ask(second_pass_prompt(str(answer.get("prompt") or ""), prefix, supported))
    except Exception as error:
        receipt["second_pass"] = "failed:" + type(error).__name__
        return []
    reply = reply if isinstance(reply, str) else str((reply or {}).get("text") if isinstance(reply, Mapping) else reply)
    out = []
    for raw in reply.splitlines():
        if not _is_row(raw, prefix):
            continue
        m = _REFS.search(raw)
        if not m:
            continue
        sources: list[dict[str, str]] = []
        for n in re.findall(r"\d+", m.group(1)):
            i = int(n) - 1
            if 0 <= i < len(supported):
                sources += [dict(s) for s in supported[i].get("sources") or [] if s.get("url") and dict(s) not in sources]
        if sources:
            out.append((raw[:m.start()].strip(), sources))
    receipt["second_pass"] = f"ran: {len(out)} rows backed"
    return out
