"""What the reader sees under an insight: receipts, a follow-up question, and who reviewed it (v13.37, 6 Dec 2026).

Research report of 6 Dec, section 5:
* Reuters Institute DNR 2026: 20% of people trust news from AI chatbots; the feature chatbot news users value
  most is asking follow-up questions (42%).
* Reuters Institute Generative AI and News Report 2026: comfort is 58% for news made "mostly by humans with some
  help from AI" against 16% for news made entirely by AI (among people who trust news).
* Stack Overflow 2025: the top frustration (45%) is answers that are "almost right, but not quite".
So each insight shows (1) RECEIPTS - every reasoning step with the exact quote, the source link, the date the
page was fetched and its source tier; (2) a FOLLOW-UP box answered only from those receipts and the insight's
records; (3) a label: "Reviewed by the owner (score n/10)" when the owner has scored it with tools/north_star.py,
else "AI analysis - not yet reviewed by the owner".
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
OWNER_SCORES = ROOT / "data" / "owner_scores.csv"


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def rows(item: Mapping[str, Any], evidence: Sequence[Any] = ()) -> list[dict[str, Any]]:
    """One receipt per mechanism step: step, quote, evidence IDs, and for each cited record its link, fetch date
    and tier (services/source_tiers.py)."""
    from services import source_tiers
    by_id = {_clean(_m(r).get("evidence_id")): _m(r) for r in evidence or [] if isinstance(r, Mapping)}
    vp = _m(item.get("variant_perception")) or _m(_m(item.get("metadata")).get("variant_perception"))
    out = []
    for step in vp.get("mechanism_chain") or []:
        step = _m(step)
        if not _clean(step.get("step")):
            continue
        sources = []
        for eid in [_clean(i) for i in step.get("evidence_ids") or [] if _clean(i)]:
            rec = by_id.get(eid, {})
            check = _m(rec.get("verification"))
            sources.append({"evidence_id": eid,
                            "url": _clean(rec.get("source_url_final") or rec.get("source_url")),
                            "title": _clean(rec.get("source_title"))[:120],
                            "fetched_at": _clean(check.get("fetched_at"))[:10],
                            "tier": source_tiers.tier(rec) if rec else None})
        out.append({"step": _clean(step.get("step")), "quote": _clean(step.get("quote")), "sources": sources})
    return out


TIER_NAMES = {1: "primary document", 2: "analysis", 3: "news or web"}


def markdown(receipts: Sequence[Mapping[str, Any]]) -> str:
    lines = []
    for n, r in enumerate(receipts, start=1):
        lines.append(f"**{n}. {r['step']}**")
        if r.get("quote"):
            lines.append(f"> \"{r['quote']}\"")
        for s in r.get("sources") or []:
            where = f"[{s['title'] or s['evidence_id']}]({s['url']})" if s.get("url") else s["evidence_id"]
            extra = ", ".join(x for x in (TIER_NAMES.get(s.get("tier"), ""),
                                          f"page fetched {s['fetched_at']}" if s.get("fetched_at") else "") if x)
            lines.append(f"- {where}" + (f" ({extra})" if extra else ""))
    return "\n".join(lines)


def follow_up_prompt(item: Mapping[str, Any], receipts: Sequence[Mapping[str, Any]], question: str) -> str:
    listed = "\n".join(f"[R{n}] {r['step']} - quote: \"{r.get('quote', '')}\"" for n, r in enumerate(receipts, start=1))
    return ("Answer the reader's QUESTION about this insight using ONLY the insight and its receipts. Cite the "
            "receipt numbers you use. If the receipts do not answer it, say so plainly and say what document would.\n"
            "INSIGHT: " + _clean(item.get("text") or item.get("insight"))[:1200] + "\nRECEIPTS:\n" + listed
            + "\nQUESTION: " + _clean(question)[:500])


def follow_up(item: Mapping[str, Any], receipts: Sequence[Mapping[str, Any]], question: str,
              ask: Callable[[str], Any]) -> str:
    return _clean(ask(follow_up_prompt(item, receipts, question)))


def owner_score(text: str, path: Path | None = None) -> int | None:
    """The owner's 0-10 score for this insight, if tools/north_star.py recorded one (matched on the thesis)."""
    path = path or OWNER_SCORES
    if not path.exists():
        return None
    thesis = _clean(text).split(". ")[0][:200].casefold()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if _clean(row.get("thesis"))[:200].casefold() == thesis:
                try:
                    return int(float(row.get("score") or ""))
                except ValueError:
                    return None
    return None


def review_label(text: str, path: Path | None = None) -> str:
    score = owner_score(text, path)
    return (f"Reviewed by the owner (score {score}/10)" if score is not None
            else "AI analysis - not yet reviewed by the owner")
