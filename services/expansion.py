"""The full write-up of an insight that passed every check (v13.32).

Research report of 23 Nov 2026, item 5 ("long-form expansion without hallucination"):
* outline first - STORM's outline-driven pre-writing raised the share of articles editors rated organised by
  25 points absolute; the outline here is fixed: thesis -> mechanism (legal chain) -> number -> precedent and
  how this differs -> rival view -> forecast -> what would change our mind;
* closed-book writing over a FACT LEDGER - every sentence cites ledger items; the ledger holds only the
  insight's checked parts and the records, computed facts and library cases they rest on;
* length set by the number of facts, not a word floor - Zhao et al. (ACL Findings 2025): longer responses
  have lower factual precision through "facts exhaustion"; Wei et al. (SAFE): precision falls as requested
  length rises; so about one sentence per ledger item, at most 300 words;
* every sentence verified after writing - FActScore (ChatGPT 58% supported), ALCE (best models lack complete
  citation support about 50% of the time); SAFE agreed with annotators on 72% of facts and was right in 76% of
  disagreements. Here each sentence gets one yes/no "supported?" question to the outside judge (never Gemini);
  unsupported sentences are removed, and if too little survives the checked short version stands.
The expansion is shown beside the insight; it never replaces the checked text and never blocks anything.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping, Sequence

VERSION = "expansion-v1"
MAX_WORDS = 300
WORDS_PER_ITEM = 22
MIN_SENTENCES = 3
MAX_VERIFIED = 14
SECTIONS = ("thesis", "mechanism", "number", "precedent", "rival", "forecast", "what_would_change_our_mind")


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _parse(answer: Any) -> Mapping[str, Any]:
    if isinstance(answer, Mapping):
        return answer
    text = str(answer or "")
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return {}
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return {}
    return data if isinstance(data, Mapping) else {}


def ledger(candidate: Mapping[str, Any], view: Mapping[str, Any], records: Sequence[Any]) -> list[dict[str, str]]:
    """F items are facts (record quotes, computed figures, library cases); C items are the insight's checked
    parts (thesis, rival, assumption, contrast, contested step, forecast)."""
    vp = _m(candidate.get("variant_perception")) or _m(_m(candidate.get("metadata")).get("variant_perception"))
    rows = {_clean(_m(r).get("evidence_id")): _m(r) for r in records or [] if isinstance(r, Mapping)}
    items: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(prefix: str, text: str, source: str) -> None:
        text = _clean(text)[:400]
        if text and text.casefold() not in seen:
            seen.add(text.casefold())
            items.append({"id": f"{prefix}{sum(1 for i in items if i['id'].startswith(prefix)) + 1}",
                          "text": text, "source": source})

    for step in vp.get("mechanism_chain") or []:
        step = _m(step)
        if _clean(step.get("quote")):
            add("F", step["quote"], ", ".join(_clean(e) for e in step.get("evidence_ids") or []))
    fact = rows.get(_clean(vp.get("overlooked_evidence_id")))
    if fact:
        add("F", _clean(fact.get("text") or fact.get("claim"))[:400], _clean(vp.get("overlooked_evidence_id")))
    chain = _m(vp.get("legal_chain"))
    for key in ("hook_quote", "remedy_quote"):
        if _clean(chain.get(key)):
            add("F", chain[key], "record")
    if _clean(vp.get("consensus_quote")):
        add("F", "Consensus view: " + _clean(vp.get("consensus_quote")), "consensus")
    for row in list(_m(view).get("computed_facts") or [])[:8]:
        row = _m(row)
        if _clean(row.get("text")):
            add("F", row["text"], "computed by code from " + ", ".join(row.get("evidence_ids") or []))
    cases = {_clean(_m(c).get("case_id")): _m(c) for c in _m(view).get("cases") or []}
    for analogy in vp.get("analogies") or []:
        case = cases.get(_clean(_m(analogy).get("case_id")))
        if case:
            add("F", f"{case.get('name')} ({case.get('jurisdiction')}, {case.get('year')}): {case.get('key_holding')} "
                     f"Outcome: {case.get('outcome')}" + (f" after {case.get('time_to_outcome_days')} days"
                                                          if str(case.get('time_to_outcome_days') or '').isdigit() else ""),
                case.get("case_id", ""))
    outside = _clean(_m(_m(view).get("library_outside_view")).get("text"))
    if outside:
        add("F", "Case library outside view: " + outside, "computed by code")
    text = _clean(candidate.get("insight") or candidate.get("text"))
    if text:
        add("C", "Insight: " + text[:400], "checked insight")
    for label, key in (("Rival view", "rival_hypothesis"), ("Load-bearing assumption", "load_bearing_assumption"),
                       ("Contrast with precedent", "contrast")):
        if _clean(vp.get(key)):
            add("C", f"{label}: {vp[key]}", "checked part")
    if _clean(chain.get("contested_step")):
        add("C", "Contested legal step: " + chain["contested_step"], "checked part")
    contract = _m(candidate.get("forecast_contract")) or _m(_m(candidate.get("metadata")).get("forecast_contract"))
    if _clean(contract.get("question")):
        probability = vp.get("forecast_probability")
        add("C", f"Forecast: {contract.get('question')} by {_clean(contract.get('deadline'))[:10]}"
                 + (f" (probability {probability})" if probability is not None else ""), "checked forecast")
    return items


def target_words(items: Sequence[Mapping[str, str]]) -> int:
    return max(60, min(MAX_WORDS, WORDS_PER_ITEM * len(items)))


def prompt(items: Sequence[Mapping[str, str]]) -> str:
    listed = "\n".join(f"[{i['id']}] {i['text']}" for i in items)
    return ("Write the full analysis of this insight for a paid analysis publication, using ONLY the ledger "
            "below. Sections, in order: " + ", ".join(SECTIONS) + ". Every sentence must cite the ledger IDs it "
            "rests on; a sentence that states an assumption starts with \"Assumption:\" instead. Add no fact, "
            "number, date, name or case that is not in the ledger; when the ledger runs out, stop. At most "
            f"{target_words(items)} words. Plain words, no headings in the text.\n\nLEDGER:\n{listed}\n\n"
            'Return JSON {"sections":[{"name":"thesis","sentences":[{"text":"","ids":["F1"]}]}]}.')


def verify_prompt(sentence: str, cited: Sequence[Mapping[str, str]]) -> str:
    return ("Is every factual statement in SENTENCE supported by the CITED ITEMS? Judgments clearly worded as "
            "judgments (\"suggests\", \"likely\", \"we expect\") count as supported only if the cited items give their "
            "basis. Answer yes or no.\nCITED ITEMS:\n" + "\n".join(f"[{i['id']}] {i['text']}" for i in cited)
            + "\nSENTENCE: " + sentence + '\nReturn JSON {"supported": true|false, "unsupported_part": ""}.')


_FIGURE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_not_in(sentence: str, cited: Sequence[Mapping[str, str]]) -> list[str]:
    """v13.37 (research report of 6 Dec, section 2d: every number in the write-up must trace to a fact-table row or
    cited record): figures in the sentence that no cited ledger item contains."""
    pool = " ".join(_clean(i.get("text")) for i in cited).replace(",", "")
    have = set(_FIGURE.findall(pool))
    out = []
    for figure in _FIGURE.findall(sentence or ""):
        value = figure.replace(",", "").rstrip(".")
        if value and value not in have and not any(h.startswith(value + ".") or value.startswith(h + ".") for h in have):
            out.append(value)
    return out


def expand(candidate: Mapping[str, Any], view: Mapping[str, Any], records: Sequence[Any],
           write: Callable[[str], Any], verify: Callable[[str], Any]) -> dict[str, Any]:
    """{"checked", "text", "words", "sentences_written", "sentences_kept", "dropped", "ledger_items"}."""
    items = ledger(candidate, view, records)
    if len(items) < 4:
        return {"checked": False, "reason": "ledger_too_small", "ledger_items": len(items)}
    try:
        data = _parse(write(prompt(items)))
    except Exception as error:
        return {"checked": False, "reason": "write_failed:" + type(error).__name__, "ledger_items": len(items)}
    by_id = {i["id"]: i for i in items}
    written: list[tuple[str, str, list[str]]] = []
    for section in data.get("sections") or []:
        section = _m(section)
        for sentence in section.get("sentences") or []:
            sentence = _m(sentence)
            text = _clean(sentence.get("text"))
            ids = [i for i in (_clean(x) for x in sentence.get("ids") or []) if i]
            if text:
                written.append((_clean(section.get("name")), text, ids))
    kept: list[tuple[str, str]] = []
    dropped: list[dict[str, str]] = []
    verified = 0
    for name, text, ids in written:
        if text.casefold().startswith("assumption:"):
            kept.append((name, text))
            continue
        cited = [by_id[i] for i in ids if i in by_id]
        if not cited:
            dropped.append({"sentence": text[:200], "reason": "no_ledger_id"})
            continue
        missing = numbers_not_in(text, cited) if __import__("os").getenv(
            "EVENT_INTELLIGENCE_NUMBER_PROVENANCE", "1").strip() not in {"0", "false", "no"} else []
        # v13.37: number provenance, by code before any judge call (EVENT_INTELLIGENCE_NUMBER_PROVENANCE=0 off)
        if missing:
            dropped.append({"sentence": text[:200], "reason": "number_not_in_cited_items: " + ", ".join(missing[:3])})
            continue
        if verified >= MAX_VERIFIED:
            dropped.append({"sentence": text[:200], "reason": "not_verified_limit"})
            continue
        verified += 1
        try:
            answer = _parse(verify(verify_prompt(text, cited)))
        except Exception as error:
            dropped.append({"sentence": text[:200], "reason": "verify_failed:" + type(error).__name__})
            continue
        if answer.get("supported") is True:
            kept.append((name, text))
        else:
            dropped.append({"sentence": text[:200], "reason": "unsupported: " + _clean(answer.get("unsupported_part"))[:160]})
    words, out = 0, []
    for name, text in kept:
        n = len(text.split())
        if words + n > MAX_WORDS:
            break
        words += n
        out.append((name, text))
    result = {"checked": True, "version": VERSION, "ledger_items": len(items), "sentences_written": len(written),
              "sentences_kept": len(out), "dropped": dropped[:12], "words": words}
    if len(out) < MIN_SENTENCES:
        return dict(result, text="", reason="too_little_supported")
    paragraphs, current, last = [], [], None
    for name, text in out:
        if last is not None and name != last and name in {"rival", "forecast", "precedent"}:
            paragraphs.append(" ".join(current))
            current = []
        current.append(text)
        last = name
    if current:
        paragraphs.append(" ".join(current))
    return dict(result, text="\n\n".join(paragraphs))
