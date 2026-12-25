"""Questions-first writer (v13.54, 25 Dec 2026) - behind EVENT_INTELLIGENCE_WRITER=questions.

Why
---
Run of 25 Dec (v13.52.3): every input reached the writer - 8-case enforcer records, filings, procedure, 28 published
analyses - and no draft beat the owner's 6/10. Each of the 4 writer calls got ~18,500 tokens: 26 evidence blocks plus
dozens of rules, then ~15 checks, a repair and a rewrite. The drafts read like answers to the checks. The expert pieces
that scored higher (Cloud Security Alliance on the Texas suit, the Daily Journal) each start from ONE sharp question
asked of the filing ("does the remedy fit the harm alleged?", "who changes behaviour because of this?").
Reasoning degrades with input length even when the extra text is irrelevant (Levy, Jacoby & Goldberg, ACL 2024) and
models miss what sits in the middle of a long prompt (Liu et al., TACL 2024); breaking a problem into sub-questions
answered in turn helps (Zhou et al., least-to-most prompting, ICLR 2023; Press et al., self-ask, 2023).

How
---
1. Fact sheet: one Flash call turns the story's records into at most 30 numbered facts, each with its record ID and
   an exact quote that code checks against the record (a fact whose ID is unknown is dropped; a quote not found in
   its record is removed).
2. Expert questions: QUESTIONS, each answered by one small Flash call from the fact sheet only, citing fact numbers.
3. Pick (code): answers that cite at least 2 facts, ordered by distance from the published analysis and consensus
   (meaning-distance; word-overlap when no embeddings) - the PICK furthest.
4. Write: one Pro call per picked answer with a short prompt (fact sheet, the question and answer, the 3 closest
   published takes it must beat, the court calendar) - passed to the writer as a "compact" lens, so the output
   schema and every check after it are unchanged; no evidence digest, no 26 blocks.
5. In this mode the checks are labels: no repair, shortening or rewrite calls (research_orchestrator_service).

v13.55 (owner, 25 Dec: "take from current expert views - reason yourself"): the story's OWN expert takes, found by the
consensus search, are read once (one Flash call) for the question each author asked of the case to reach their point;
up to MINED of those questions are asked of the fact sheet beside the fixed six. The pick still prefers the answers
furthest from what the experts published - their questions are used, their conclusions are what to beat.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Callable, Mapping, Sequence

VERSION = "question-writer-v1"
MAX_FACTS = 30
PICK = 2
MIN_FACTS_CITED = 2
MINED = 3   # v13.55: questions learned from the story's own expert takes

# (name, question, source) - the questions behind the expert pieces rated above the app's best
QUESTIONS: tuple[tuple[str, str, str], ...] = (
    ("remedy_fit", "Does the remedy asked for fit the harm alleged? Say what the remedy would stop, and what harm it "
                   "would leave untouched.", "Cloud Security Alliance note on the Texas v. OpenAI petition"),
    ("who_changes", "Who OUTSIDE the case must change behaviour because of this - a competitor, a supplier, another "
                    "state, a customer - what exactly must they change, and by when?", "Daily Journal analysis"),
    ("arithmetic", "What does the arithmetic say? Take a penalty per violation and a count the facts give, and set the "
                   "total against the company's size or another denominator the facts give. Show the calculation.",
     "FT Lex (sizing against the denominator)"),
    ("track_record", "How did this enforcer's past cases, and this remedy where it was asked elsewhere, actually end - "
                     "and does this case follow or break that pattern? Say why.",
     "outside view - Kahneman & Lovallo 1993; Green & Armstrong 2007"),
    ("filing_vs_coverage", "What does the filing or primary document say that the press release or the news coverage "
                           "leaves out, and why does it matter?", "Lawfare / Money Stuff (read the document)"),
    ("next_step", "Which court or agency step will be decided in the next 180 days, by whom, on what legal test - and "
                  "which way do the facts point?", "litigation practice; the app's procedure sheet"),
)

_ID = re.compile(r"\b((?:EVID|CASE)-[A-Z0-9][A-Z0-9-]{2,})\b")
_PRIORITY = ("EVID-FILING", "EVID-PRIMARY", "EVID-PROCEDURE", "EVID-STATUTE", "EVID-ENFORCER", "EVID-CASES",
             "EVID-REMEDY", "EVID-AUTHORITY", "EVID-BASERATE", "EVID-TIMELINE")


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_WRITER", "").strip().casefold() == "questions"


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _map(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _json(answer: Any) -> Mapping[str, Any]:
    if isinstance(answer, Mapping):
        return answer
    text = str(answer or "")
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        return {}
    try:
        data = json.loads(text[a:b + 1])
    except ValueError:
        return {}
    return data if isinstance(data, Mapping) else {}


# ------------------------------------------------------------------ 1. fact sheet
def _record_lines(records: Sequence[Any], limit: int = 60) -> list[tuple[str, str]]:
    rows = []
    for r in records or []:
        r = _map(r)
        rid, text = _clean(r.get("evidence_id")), _clean(r.get("text") or r.get("source_excerpt"))
        if rid and text:
            rows.append((rid, text))
    rows.sort(key=lambda p: next((n for n, pre in enumerate(_PRIORITY) if p[0].startswith(pre)), len(_PRIORITY)))
    seen, out = set(), []
    for rid, text in rows:
        if rid not in seen:
            seen.add(rid)
            out.append((rid, text))
    return out[:limit]


def fact_sheet_prompt(view: Mapping[str, Any], records: Sequence[Any]) -> str:
    lines = "\n".join(f"[{rid}] {text[:420]}" for rid, text in _record_lines(records))
    cases = []
    for c in _map(view).get("cases") or []:
        c = _map(c)
        if _clean(c.get("case_id")):
            cases.append(f"[{_clean(c.get('case_id'))}] {_clean(c.get('name'))} ({_clean(c.get('jurisdiction'))}, "
                         f"{_clean(c.get('year'))}): {_clean(c.get('key_holding'))[:240]} Outcome: "
                         f"{_clean(c.get('outcome'))[:160]}")
    blocks = [_clean(view.get(k))[:2500] for k in ("procedure_block", "fact_table_block", "enforcer_block",
                                                   "remedy_block") if _clean(view.get(k))]
    return ("Make a FACT SHEET for an analyst from the RECORDS below - the facts an expert would reason from. At most "
            f"{MAX_FACTS} facts, one sentence each, most decision-relevant first. Cover, where the records state them: "
            "what is asked for (each remedy), what is alleged, the law relied on, every figure (penalties, counts, "
            "money, the company's size), dates and deadlines, the procedural stage and who decides next, how the "
            "enforcer's past cases ended, and how the same remedy fared elsewhere. Use ONLY the records. For each "
            "fact give the record ID it comes from (copied exactly) and a short exact quote (at most 25 words) copied "
            "word for word from that record.\n\nSTORY: " + " | ".join(_clean(x) for x in view.get("labels") or [])[:300]
            + "\n\nRECORDS:\n" + lines
            + ("\n\nPAST CASES:\n" + "\n".join(cases) if cases else "")
            + ("\n\nCONTEXT (IDs only from RECORDS or PAST CASES):\n" + "\n\n".join(blocks) if blocks else "")
            + '\n\nReturn JSON: {"facts":[{"fact":"one sentence","id":"EVID-... or CASE-...","quote":"exact words"}]}')


def parse_facts(answer: Any, records: Sequence[Any], view: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Numbered facts whose ID is a real record or past case; a quote not found in its record is removed."""
    text_by_id = {rid: text for rid, text in _record_lines(records, limit=10_000)}
    case_ids = {_clean(_map(c).get("case_id")) for c in view.get("cases") or [] if _clean(_map(c).get("case_id"))}
    out = []
    for raw in _json(answer).get("facts") or []:
        raw = _map(raw)
        fact, rid, quote = _clean(raw.get("fact")), _clean(raw.get("id")), _clean(raw.get("quote"))
        if not fact or (rid not in text_by_id and rid not in case_ids):
            continue
        if quote and rid in text_by_id and _squash(quote) not in _squash(text_by_id[rid]):
            quote = ""
        out.append({"n": len(out) + 1, "fact": fact[:400], "id": rid, "quote": quote[:300]})
        if len(out) >= MAX_FACTS:
            break
    return out


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9$%.]+", " ", str(text or "").casefold()).strip()


def sheet_text(facts: Sequence[Mapping[str, Any]]) -> str:
    return "\n".join(f"F{f['n']} [{f['id']}] {f['fact']}" + (f' - quote: "{f["quote"]}"' if f.get("quote") else "")
                     for f in facts)


# ------------------------------------------------------------------ 2a. questions learned from the experts (v13.55)
def expert_questions_prompt(view: Mapping[str, Any]) -> str:
    from services import idea_list
    takes = idea_list.expert_takes(view, limit=8)
    if not takes:
        return ""
    lines = "\n".join(f"T{n} ({t['site']}): {t['snippet']}" for n, t in enumerate(takes, start=1))
    fixed = "\n".join(f"- {q}" for _, q, _ in QUESTIONS)
    return ("Below are EXPERT TAKES published on this story. For each take that makes an analytical point (not a news "
            "summary), work out the QUESTION its author asked of the case to reach that point - e.g. \"does the remedy "
            "fit the harm alleged?\". Write each as a general question an analyst could ask of this story's facts. Keep "
            f"at most {MINED}, the sharpest, and leave out any that repeats one of these ALREADY-ASKED questions:\n"
            + fixed + "\n\nSTORY: " + " | ".join(_clean(x) for x in view.get("labels") or [])[:300]
            + "\n\nEXPERT TAKES:\n" + lines
            + '\n\nReturn JSON: {"questions":[{"question":"...","from":"T1"}]}')


def parse_expert_questions(answer: Any, view: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    from services import idea_list
    takes = idea_list.expert_takes(view, limit=8)
    out, seen = [], {q.casefold() for _, q, _ in QUESTIONS}
    for raw in _json(answer).get("questions") or []:
        raw = _map(raw)
        question = _clean(raw.get("question"))[:300]
        if not question or question.casefold() in seen or not question.endswith("?"):
            continue
        seen.add(question.casefold())
        m = re.match(r"T(\d+)", _clean(raw.get("from")))
        site = takes[int(m.group(1)) - 1]["site"] if m and 0 < int(m.group(1)) <= len(takes) else "expert take"
        out.append((f"expert_{len(out) + 1}", question, f"learned from {site}"))
        if len(out) >= MINED:
            break
    return out


# ------------------------------------------------------------------ 2. expert questions
def question_prompt(facts: Sequence[Mapping[str, Any]], question: str) -> str:
    return ("Answer the QUESTION as an expert analyst, using ONLY the FACT SHEET. At most 120 words. Cite the facts you "
            "use as F<number>. Go one step past what the facts say - the consequence they imply - but never state a "
            "fact the sheet does not have. If the sheet cannot answer it, set answerable to false.\n\nFACT SHEET:\n"
            + sheet_text(facts) + "\n\nQUESTION: " + question
            + '\n\nReturn JSON: {"answer":"...","facts":[1,2],"answerable":true}')


def parse_answer(answer: Any, facts: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    data = _json(answer)
    known = {f["n"] for f in facts}
    cited = []
    for n in list(data.get("facts") or []) + [int(m) for m in re.findall(r"\bF(\d+)\b", _clean(data.get("answer")))]:
        try:
            n = int(n)
        except (TypeError, ValueError):
            continue
        if n in known and n not in cited:
            cited.append(n)
    return {"answer": _clean(data.get("answer"))[:1200], "facts": cited,
            "answerable": bool(data.get("answerable", True)) and bool(_clean(data.get("answer")))}


# ------------------------------------------------------------------ 3. pick
def _published(view: Mapping[str, Any]) -> list[dict[str, str]]:
    from services import semantic_novelty
    return [r for r in semantic_novelty.reference_texts(view, []) if not r["kind"].startswith("news")]


def _overlap(a: str, b: str) -> float:
    wa = {w for w in re.findall(r"[a-z]{4,}", a.casefold())}
    wb = {w for w in re.findall(r"[a-z]{4,}", b.casefold())}
    return len(wa & wb) / max(1, len(wa | wb))


def closeness(text: str, references: Sequence[Mapping[str, str]]) -> dict[str, Any]:
    """{"max", "nearest": top 3, "method"} - meaning-distance when embeddings exist, else word overlap."""
    if not references:
        return {"max": 0.0, "nearest": [], "method": "nothing_to_compare"}
    try:
        from services import semantic_novelty
        result = semantic_novelty.check(text, references)
        if result.get("checked"):
            return {"max": float(result["max"]), "nearest": list(result.get("nearest") or []), "method": "embeddings"}
    except Exception:
        pass
    ranked = sorted(((_overlap(text, r["text"]), r) for r in references), key=lambda p: -p[0])
    return {"max": round(ranked[0][0], 3), "method": "word_overlap",
            "nearest": [{"kind": r["kind"], "text": r["text"][:300], "similarity": round(s, 3)} for s, r in ranked[:3]]}


def pick(answers: Sequence[Mapping[str, Any]], view: Mapping[str, Any], k: int = PICK) -> list[dict[str, Any]]:
    """Answers that cite at least MIN_FACTS_CITED facts, furthest from the published analysis first. Distance alone
    would reward drifting off the story, so only fact-backed answers compete."""
    refs = _published(view)
    usable = []
    for a in answers:
        if a.get("answerable") and len(a.get("facts") or []) >= MIN_FACTS_CITED:
            near = closeness(a["answer"], refs)
            usable.append(dict(a, closeness=near))
    usable.sort(key=lambda a: a["closeness"]["max"])
    return usable[:k]


# ------------------------------------------------------------------ 4. write
def writer_prompt(facts: Sequence[Mapping[str, Any]], chosen: Mapping[str, Any], view: Mapping[str, Any]) -> str:
    from services import variant_view
    nearest = "\n".join(f"- [{n.get('kind')}] {_clean(n.get('text'))[:300]}"
                        for n in _map(chosen.get("closeness")).get("nearest") or [])
    procedure = _clean(view.get("procedure_block"))[:2000]
    return ("You are a top analyst writing for in-house counsel at an AI product company. Turn the ANSWER below into ONE "
            "insight a demanding editor would publish: something the facts support but no published take states.\n\n"
            "FACT SHEET (cite the record IDs in brackets; quote only the quotes shown):\n" + sheet_text(facts)
            + "\n\nQUESTION ASKED OF THE FACTS: " + _clean(chosen.get("question"))
            + "\nANSWER (built from F" + ", F".join(str(n) for n in chosen.get("facts") or []) + "): "
            + _clean(chosen.get("answer"))
            + ("\n\nCLOSEST PUBLISHED TAKES - yours must go past these, not restate them:\n" + nearest if nearest else "")
            + ("\n\nCOURT CALENDAR AND TESTS:\n" + procedure if procedure else "")
            + "\n\nWRITE: insight = three plain sentences - the point with its concrete fact; why it follows (the "
              "mechanism, citing the facts); what it means for the reader and by when. variant_perception: the "
              "mechanism_chain is the reasoning step by step, each step with its record IDs and, where you have one, "
              "the exact quote from the FACT SHEET; give the rival explanation that would predict a different outcome. "
              "forecast_contract: a yes/no question on a court or agency step " + variant_view._window_text()
            + ", resolvable from a named public source, that comes out differently if the rival explanation is true; "
              "set variant_perception.forecast_probability. Use only facts on the sheet.")


def lenses(view: Mapping[str, Any], records: Sequence[Any], ask: Callable[[str], Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """[{"name", "instruction", "compact": True}] for the writer, and a receipt. Never raises."""
    receipt: dict[str, Any] = {"version": VERSION, "facts": 0, "questions": 0, "answerable": 0, "picked": []}
    try:
        facts = parse_facts(ask(fact_sheet_prompt(view, records)), records, view)
    except Exception as error:
        receipt["failed"] = "fact_sheet:" + type(error).__name__
        return [], receipt
    receipt["facts"] = len(facts)
    receipt["facts_with_quote"] = sum(1 for f in facts if f.get("quote"))
    if len(facts) < 3:
        receipt["failed"] = "too few facts"
        return [], receipt
    mined: list[tuple[str, str, str]] = []
    prompt = expert_questions_prompt(view)
    if prompt:   # v13.55: the questions behind this story's own expert takes
        try:
            mined = parse_expert_questions(ask(prompt), view)
        except Exception as error:
            receipt["expert_questions_failed"] = type(error).__name__
    receipt["expert_questions"] = [{"question": q, "source": s} for _, q, s in mined]
    answers = []
    for name, question, source in list(QUESTIONS) + mined:
        receipt["questions"] += 1
        try:
            a = parse_answer(ask(question_prompt(facts, question)), facts)
        except Exception as error:
            a = {"answer": "", "facts": [], "answerable": False, "error": type(error).__name__}
        answers.append(dict(a, name=name, question=question, source=source))
    receipt["answerable"] = sum(1 for a in answers if a.get("answerable"))
    receipt["answers"] = [{k: a.get(k) for k in ("name", "answerable", "facts")} | {"answer": _clean(a.get("answer"))[:300]}
                          for a in answers]
    chosen = pick(answers, view)
    receipt["picked"] = [{"name": c["name"], "closest": c["closeness"]["max"], "method": c["closeness"]["method"]}
                         for c in chosen]
    return ([{"name": "question:" + c["name"], "instruction": writer_prompt(facts, c, view), "compact": True}
             for c in chosen], receipt)
