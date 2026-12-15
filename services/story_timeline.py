"""Story so far: earlier similar actions and how they progressed (v13.32.2, 5 Dec 2026).

Why
---
Owner, 5 Dec 2026, on the Texas v. OpenAI insights: "it can add that this also happened and how that one
progressed or other similar things from past". Florida had asked a court for the same kind of order (outside
approval before new OpenAI models) on 28 Sep 2026, a month before Texas; none of the 8 candidates of the 23 Nov
test knew it, and published analysis did (Cloud Security Alliance, Winzheng, AI Policy Desk). Analysts place a
development in its run of earlier, similar moves and say how those went (research report of 22 Nov, Method 2:
search by mechanism, with outcome words, and record time to outcome; Green & Armstrong 2007).

What it does (two Google-grounded Gemini calls per story, inside the run's grounded-search budget)
1. Ask for earlier actions OF THE SAME KIND by other parties, and the earlier steps of this story, each with its
   date and its latest reported status and the date of that status - one line per item in a fixed format.
2. For up to three items still "pending" or "unknown", ask again for the latest status.
Only lines that Google's grounding ties to a source are kept (groundingSupports), each with its source link.
Each kept item becomes an evidence record (gap_type "precedent", context only) the writer can cite, and a
"STORY SO FAR" block in the generation prompt. Items are search findings, not verified court records: the record
text says so, and the status is stated "as of" its date.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any, Callable, Mapping, Sequence

VERSION = "story-timeline-v1"
MAX_ITEMS = 8
MAX_STATUS_CHECKS = 3
STATUSES = ("pending", "granted", "denied", "settled", "dismissed", "withdrawn", "ruled", "enacted", "unknown")
_LINE = re.compile(r"^\s*(?:[-*]\s*)?ITEM\s*\|(.+)$", re.I)
_STATUS_LINE = re.compile(r"^\s*(?:[-*]\s*)?STATUS\s*\|(.+)$", re.I)
_DATE = re.compile(r"\b(20\d\d|19\d\d)-(\d\d)-(\d\d)\b")


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _date(value: Any) -> str:
    found = _DATE.search(_clean(value))
    if not found:
        return ""
    try:
        return datetime(int(found.group(1)), int(found.group(2)), int(found.group(3))).date().isoformat()
    except ValueError:
        return ""


def _status(value: Any) -> str:
    text = _clean(value).casefold()
    for status in STATUSES:
        if status in text:
            return status
    return "unknown"


def prompt(labels: Sequence[str], claims: Sequence[Mapping[str, Any]], story_date: str) -> str:
    story = " | ".join(_clean(l)[:160] for l in list(labels)[:2])
    said = "\n".join("- " + _clean(c.get("claim"))[:260] for c in list(claims)[:4] if isinstance(c, Mapping))
    return (
        f"STORY ({story_date or 'recent'}): {story}\n" + (f"What coverage says:\n{said}\n" if said else "")
        + "\nUsing web search, find (a) EARLIER actions of the SAME KIND by OTHER parties - the same type of actor "
          "making the same type of demand, legal move or decision (for example another state asking a court for a "
          "similar order, or an earlier case resting on the same legal theory against a technology company), and "
          "(b) the earlier steps of THIS story (investigations, subpoenas, letters, earlier filings). Only items dated "
          f"before {story_date or 'this story'}. For each, give its LATEST reported status and the date of that "
          "status. Write ONE line per item, at most 8, exactly in this format and nothing else:\n"
          "ITEM | who (named party) | what they did or asked for (one plain sentence) | YYYY-MM-DD it happened | "
          "status: pending, granted, denied, settled, dismissed, withdrawn, ruled, enacted or unknown | "
          "YYYY-MM-DD of that status | same kind or same story\n"
          "Only items you found in search results. No commentary.")


def status_prompt(items: Sequence[Mapping[str, Any]]) -> str:
    listed = "\n".join(f"{n}. {it['who']}: {it['what']} ({it['date']})" for n, it in enumerate(items, start=1))
    return ("Using web search, give the LATEST reported status of each of these, with the date of that status:\n"
            + listed + "\nOne line per item, exactly: STATUS | item number | pending, granted, denied, settled, "
            "dismissed, withdrawn, ruled, enacted or unknown | YYYY-MM-DD of that status | what happened, one plain "
            "sentence\nOnly what search results show. No commentary.")


def _sources_for(line: str, supported: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """The sources Google's grounding ties to text inside this line."""
    folded = _clean(line).casefold()
    out: list[dict[str, str]] = []
    for support in supported:
        segment = _clean(support.get("text")).casefold()
        if len(segment) < 12:
            continue
        if segment in folded or folded in segment or _overlap(segment, folded) >= 0.7:
            for source in support.get("sources") or []:
                if source.get("url") and source not in out:
                    out.append(dict(source))
    return out


def _overlap(segment: str, line: str) -> float:
    words = [w for w in re.findall(r"[a-z0-9]{3,}", segment)]
    if not words:
        return 0.0
    have = set(re.findall(r"[a-z0-9]{3,}", line))
    return sum(1 for w in words if w in have) / len(words)


def parse_items(answer: Mapping[str, Any], story_date: str = "") -> list[dict[str, Any]]:
    # v13.46: rows matched to Google's grounding by position, second no-search pass when none match
    from services import grounded_rows
    backed = dict(grounded_rows.backed_lines(answer, "ITEM"))
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in backed:
        match = _LINE.match(raw)
        if not match:
            continue
        cells = [_clean(c) for c in match.group(1).split("|")]
        if len(cells) < 4:
            continue
        who, what, date = cells[0][:120], cells[1][:300], _date(cells[2])
        status = _status(cells[3]) if len(cells) > 3 else "unknown"
        status_date = _date(cells[4]) if len(cells) > 4 else ""
        kind = "same story" if len(cells) > 5 and "story" in cells[5].casefold() else "same kind"
        if not who or not what or not date:
            continue
        if story_date and date > story_date:
            continue
        sources = backed.get(raw) or []
        if not sources:
            continue   # not tied to any source by Google's grounding: dropped
        key = (who + "|" + date).casefold()
        if key in seen:
            continue
        seen.add(key)
        items.append({"who": who, "what": what, "date": date, "status": status, "status_date": status_date,
                      "kind": kind, "sources": sources[:2]})
    return items[:MAX_ITEMS]


def apply_status(items: list[dict[str, Any]], checked: Sequence[Mapping[str, Any]], answer: Mapping[str, Any]) -> int:
    """Update the items in ``checked`` (the order sent in status_prompt) from the status answer."""
    from services import grounded_rows   # v13.46
    backed = dict(grounded_rows.backed_lines(answer, "STATUS"))
    updated = 0
    for raw in backed:
        match = _STATUS_LINE.match(raw)
        if not match:
            continue
        cells = [_clean(c) for c in match.group(1).split("|")]
        if len(cells) < 3 or not cells[0].isdigit():
            continue
        n = int(cells[0])
        if not 1 <= n <= len(checked):
            continue
        sources = backed.get(raw) or []
        if not sources:
            continue
        item = checked[n - 1]
        status, status_date = _status(cells[1]), _date(cells[2])
        if status == "unknown" and not status_date:
            continue
        item.update({"status": status, "status_date": status_date or item.get("status_date", ""),
                     "status_note": cells[3][:240] if len(cells) > 3 else ""})
        for source in sources[:2]:
            if source not in item["sources"]:
                item["sources"].append(source)
        updated += 1
    return updated


def records(items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for item in items:
        key = hashlib.sha1((item["who"] + item["what"] + item["date"]).encode("utf-8")).hexdigest()[:16].upper()
        status = item["status"] + (f" as of {item['status_date']}" if item.get("status_date") else "")
        note = f" {item['status_note']}" if item.get("status_note") else ""
        source = (item.get("sources") or [{}])[0]
        out.append({
            "evidence_id": f"EVID-TIMELINE-{key}",
            "text": (f"Earlier {'step in this story' if item['kind'] == 'same story' else 'similar action'} "
                     f"(found by web search, not a court record): {item['who']} - {item['what']} on {item['date']}. "
                     f"Latest reported status: {status}.{note}"),
            "source_url": source.get("url", ""), "source_title": source.get("title", ""),
            "published_at": item.get("status_date") or item["date"],
            "gap_type": "precedent", "analytical_context_only": True, "event_id": "",
            "historical_case": item["kind"] != "same story",
            "timeline": dict(item),
        })
    return out


def prompt_block(recs: Sequence[Mapping[str, Any]]) -> str:
    if not recs:
        return ""
    lines = [f"- [{r['evidence_id']}] {r['text'][r['text'].find(':') + 2:]}" for r in recs]
    return ("STORY SO FAR - earlier similar actions and earlier steps, with their latest reported status (found by "
            "web search; cite the TIMELINE id when you use one):\n" + "\n".join(lines)
            + "\nWhere one bears on this story, say how it progressed and what that implies here (for example: the "
              "same request made earlier is still undecided, or was denied). Do not call a status current beyond "
              "its stated date.")


def build(labels: Sequence[str], claims: Sequence[Mapping[str, Any]], story_date: str,
          answer: Callable[[str], Mapping[str, Any]]) -> dict[str, Any]:
    first = answer(prompt(labels, claims, story_date))
    items = parse_items(first, story_date)
    from services import grounded_rows as _gr
    receipt = {"version": VERSION, "status": first.get("status", "ok"), "lines_kept": len(items),
               "status_checked": 0, "status_updated": 0,
               "answer": dict(_gr.LAST.get("ITEM") or {})}   # v13.46: why 0 lines, when it is
    open_items = [it for it in items if it["status"] in {"pending", "unknown"}][:MAX_STATUS_CHECKS]
    if open_items:
        second = answer(status_prompt(open_items))
        receipt["status_checked"] = len(open_items)
        receipt["status_updated"] = apply_status(items, open_items, second)
    recs = records(items)
    return {"items": items, "records": recs, "block": prompt_block(recs), "receipt": receipt}
