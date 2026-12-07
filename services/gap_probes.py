"""Gap probes: how top analysts find the non-obvious, run on every story (v13.41, 7 Dec 2026).

Why
---
The owner asked (7 Dec) for the app to learn HOW top analysts find what is non-obvious, instead of a person
reading every article. Across the 8-9 rated insights collected on 6-7 Dec (Tech Policy Press on Meta's
settlement; Lawfare on Garcia and on licence fees; Moody's on unstarted leases; Jones Walker on the AI Act delay;
SemiAnalysis on a headline training cost; CSIS on customs refusing licensed chips; Squire Patton Boggs on two
suspensions agreed together; Grid Strategies on overstated load; the research report "Extending AI Event
Intelligence beyond lawsuits", Part 2) the move is the same: they set WHAT EVERYONE SAYS against WHAT THE RECORD,
THE DATA OR A PRECEDENT SHOWS, and report the gap and who it affects. They found the gap by asking one of a small
set of questions. Those questions are the PROBES below, each with two examples written without names or figures
(the move-library leak rule), so the model learns the move, not the topic.

How
---
1. Probes are chosen by the story's words (each has trigger words; "scope" and "precedent" always run when their
   inputs exist), at most MAX_PROBES per story - one model call each, executed against the story's evidence
   (AnalysisBank: a move must be run against the input in its own call, not just listed).
2. Each call gets the consensus claims (what is already said), and the evidence that can contradict them:
   primary documents, procedure and statute text, precedents (past cases with outcomes, the story so far,
   parallel cases) and the facts computed by code. It returns at most two GAPS: the consensus claim, what the
   record shows instead, the evidence ids, the consequence for a named party, and a dated event that would settle it.
3. Code keeps a gap only if: its evidence ids exist in this story; at least one is a primary document, a rule,
   a precedent or a computed fact (not only news); it names what the consensus says; and what it says the record
   shows is not a restatement of a consensus claim (word overlap below RESTATEMENT_OVERLAP).
4. Kept gaps are ranked by evidence strength, a named outside party, a figure and a dated test, and the best go to
   the writer as "GAPS FOUND" - analysis, never evidence - together with a first-choice reasoning step
   ("gap_build", services/analytic_moves.py) that builds the insight on one of them.
Off with EVENT_INTELLIGENCE_GAP_PROBES=0; EVENT_INTELLIGENCE_GAP_PROBES_MAX sets the number of probes (default 5).
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Callable, Mapping, Sequence

VERSION = "gap-probes-v1"
MAX_PROBES = 5
MAX_GAPS = 4
MAX_EVIDENCE_LINES = 36
RESTATEMENT_OVERLAP = 0.6

# Each probe: the question an expert asked, its trigger words, and two leak-safe examples of a gap it found.
PROBES: dict[str, dict[str, Any]] = {
    "scope": {
        "question": "Does the record cover exactly what the headline or consensus says it does? What does the "
                    "figure, rule or promise actually include, and what does it leave out?",
        "triggers": (),   # always run
        "examples": ("A widely quoted cost covered only the final training run, not the hardware or the failed attempts.",
                     "A company said it had paused building, yet its spending kept rising because the reported metric "
                     "counts leased capacity when it goes live."),
        "source": "SemiAnalysis on a headline training cost; SemiAnalysis on a paused build-out",
    },
    "condition": {
        "question": "Is any part of it conditional - on another party's action, a later approval, a threshold or a "
                    "date - so that the headline effect may never happen in full?",
        "triggers": ("settle", "agreement", "deal", "contingent", "condition", "subject to", "if ", "unless",
                     "approval", "milestone", "commitment"),
        "examples": ("A large part of a settlement's headline value applies only if rival companies accept the same "
                     "obligations, so the true cost depends on what the rivals do.",
                     "Most of a commitment had not yet started, so it was missing from the debt figures investors use."),
        "source": "Tech Policy Press on Meta's settlement; Moody's on hyperscaler leases",
    },
    "unchanged": {
        "question": "What did the change NOT touch? Which obligations, dates or parties still apply on the old terms?",
        "triggers": ("delay", "postpone", "rescind", "suspend", "pause", "amend", "omnibus", "revise", "replace",
                     "withdraw", "extend"),
        "examples": ("A delay to the heaviest duties left the disclosure duties on the original date, so teams still had "
                     "to ship those first.",
                     "A rule was paused, but the guidance issued with it raised the risk for the same exports."),
        "source": "Jones Walker on the AI Act delay; WilmerHale on the rescinded diffusion rule",
    },
    "authority": {
        "question": "Does the actor have the legal power to do this in this form? What test decides it, and who has "
                    "standing to challenge it first?",
        "triggers": ("executive order", "order", "condition", "fee", "ban", "require", "attorney general", "agency",
                     "licen", "preempt", "injunction", "rule", "law"),
        "examples": ("A payment attached to an export licence is open to challenge as an unauthorised tax, and the "
                     "companies paying it are the likeliest to sue.",
                     "An order that cannot itself override state law still bites through conditions on federal grants."),
        "source": "Lawfare on chip licence fees; Institute for Law & AI on the state-law order",
    },
    "counterparty": {
        "question": "What will the other side - the target, the receiving country, a rival or a customer - do in "
                    "response, and does that cancel or reverse the headline effect?",
        "triggers": ("export", "sanction", "tariff", "china", "ban", "control", "retaliat", "response", "rival",
                     "competitor", "customer", "import"),
        "examples": ("Licences to sell were granted, but the receiving country's customs refused entry, so the expected "
                     "sales did not arrive.",
                     "Once the rival copied the reach-abroad rule, companies in allied countries faced licence demands "
                     "from both sides."),
        "source": "CSIS on customs and licensed chips; Jones Day on mirrored export rules",
    },
    "coupling": {
        "question": "Is this tied to another clock, deal or event, so that both will move together - and what date "
                    "settles both?",
        "triggers": ("truce", "suspend", "extend", "expire", "deadline", "in exchange", "trade", "talks", "linked",
                     "pause"),
        "examples": ("Two suspensions agreed in one truce were extended together, so the expiry of one predicted the other.",
                     "A concession on one control was traded for a pause on another, so lifting either reopens both."),
        "source": "Squire Patton Boggs on the paired suspensions; CSIS one year after the truce",
    },
    "third_party": {
        "question": "Who OUTSIDE the parties bears the cost or gains - competitors left out of an order, lenders, "
                    "suppliers, customers, other states - and what should they do?",
        "triggers": (),   # always useful; chosen by rank
        "examples": ("An order aimed at one company left its competitors free to ship, handing them the market while "
                     "it waits.",
                     "Debt kept off the tenant's books still rests on the tenant's guarantee, so lenders are really "
                     "lending to the tenant."),
        "source": "expert comparison of 6 Dec (orders covering one company); IFR on an off-balance-sheet vehicle",
    },
    "data_check": {
        "question": "Does measured data - trade figures, filings, counts, prices - agree with what is being claimed? "
                    "Where it does not, which is right?",
        "triggers": ("promise", "claim", "expect", "forecast", "will", "pledge", "said", "estimate", "projected",
                     "capacity", "demand"),
        "examples": ("A year after a promise to resume exports, customs data showed shipments barely changed.",
                     "Utility forecasts of new demand from data centres overstated what the grid could connect."),
        "source": "CSIS on rare-earth exports after the truce; Grid Strategies on load forecasts",
    },
    "precedent": {
        "question": "The last times this same structure happened, what was the outcome and how long did it take - "
                    "and does the consensus expect something different this time? Why would this case differ?",
        "triggers": (),   # always run when precedents exist
        "examples": ("Earlier cases of the same kind were settled with design changes rather than tried, so a ruling "
                     "on the merits is less likely than coverage implies.",
                     "Courts in earlier suits let design claims proceed while barring content claims, which shows the "
                     "route the new suits will take."),
        "source": "Platformer on design claims; the case library's outcomes",
    },
    "timing": {
        "question": "Is there an obligation not yet started, a term shorter than the asset's life, or a decision "
                    "point coming due that turns today's news into tomorrow's choice?",
        "triggers": ("lease", "contract", "term", "renew", "backlog", "commitment", "capex", "financing", "debt",
                     "maturity", "expires"),
        "examples": ("Short renewable leases on fast-ageing equipment make every renewal a fresh spending decision.",
                     "Commitments signed but not yet started will fall due exactly when the equipment they pay for "
                     "is replaced."),
        "source": "Moody's on lease terms against chip life",
    },
}

# v13.41.2: the stories whose expert insights the probe examples were written from. A held-out test topic about
# one of them has, in effect, been shown the answer, so services/nugget_eval.py scores it with the dev topics.
EXAMPLE_TOPICS = (
    ("Tech Policy Press - Meta settlement value conditional on rivals", r"\bmeta\b.*\bsettle|\bsettle.*\bmeta\b"),
    ("Platformer / Lawfare - design claims proceed, content claims barred", r"section 230|\bgarcia\b|design (?:defect )?claims"),
    ("SemiAnalysis - headline training cost", r"deepseek"),
    ("SemiAnalysis - paused build-out, rising capex", r"microsoft.*(?:pause|data ?cent)"),
    ("Moody's - leases not yet started, lease terms", r"moody'?s|hyperscaler lease"),
    ("Jones Walker - AI Act delay left Article 50", r"ai act.*(?:delay|omnibus|article 50)|digital omnibus"),
    ("WilmerHale - diffusion rule rescinded", r"diffusion rule"),
    ("Lawfare - chip licence revenue share", r"revenue[- ]share|h20|mi308"),
    ("Institute for Law & AI - state-law executive order", r"executive order 14365|state ai laws?"),
    ("CSIS - customs refused licensed chips", r"h200"),
    ("Jones Day - mirrored export rules", r"mofcom|rare[- ]earth.*(?:control|notice)"),
    ("Squire Patton Boggs / CSIS - paired suspensions after the truce", r"busan|affiliates rule"),
    ("Grid Strategies - overstated data-centre load", r"load (?:growth|forecast)"),
    ("IFR - off-balance-sheet vehicle", r"blue owl|hyperion"),
)


def example_topic(text: str) -> str:
    low = _clean(text).casefold()
    return next((name for name, pattern in EXAMPLE_TOPICS if re.search(pattern, low)), "")


STRONG_GAPS = {"primary_document", "rules", "precedent", "numbers", "regulation", "filing"}
# v13.41.2: the story's own timeline (EVID-TIMELINE-) is dated news, not a document - it no longer makes a gap "strong"
# (source_tiers also ranks it as context, tier 3)
STRONG_PREFIXES = ("EVID-FILING-", "EVID-PRIMARY-", "EVID-STATUTE-", "EVID-PROCEDURE-", "EVID-PRECEDENT-", "EVID-BASERATE-",
                   "EVID-PARALLEL-", "EVID-FR-", "EVID-EU-", "EVID-SEC-", "EVID-FACT", "CASE:", "FACT:")
_WORD = re.compile(r"[a-z][a-z\-]{2,}")


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_GAP_PROBES", "1").strip() not in {"0", "false", "no"}


def max_probes() -> int:
    try:
        return max(1, min(len(PROBES), int(os.getenv("EVENT_INTELLIGENCE_GAP_PROBES_MAX", "") or MAX_PROBES)))
    except ValueError:
        return MAX_PROBES


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _parse(answer: Any) -> Mapping[str, Any]:
    if isinstance(answer, Mapping):
        return answer
    text = str(answer or "").strip()
    match = re.search(r"\{.*\}", text, re.S)
    return json.loads(match.group(0) if match else text)


def _words(text: str) -> set[str]:
    return set(_WORD.findall(_clean(text).casefold()))


# ---------------------------------------------------------------- evidence the probes can use
def evidence(view: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """[{id, text, strong}] - documents, rules, precedents and computed facts first, then the rest."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(eid: str, text: str, strong: bool, cite: Sequence[str] | None = None) -> None:
        eid, text = _clean(eid), _clean(text)
        if eid and text and eid not in seen:
            seen.add(eid)
            # what the writer may cite: a record's own id; a computed fact's source records; nothing for a past
            # case (it is named, and the case-library check verifies it)
            out.append({"id": eid, "text": text[:360], "strong": strong,
                        "cite": [eid] if cite is None else [_clean(c) for c in cite if _clean(c)]})

    pools = [view.get("filings"), view.get("primary"), view.get("statutes"), view.get("procedure"),
             view.get("parallel"), view.get("precedents"), view.get("base_rates")]   # v13.42: base rates
    for pool in pools:
        for r in pool or []:
            if isinstance(r, Mapping):
                add(r.get("evidence_id"), r.get("text"), True)
    for case in view.get("cases") or []:
        if isinstance(case, Mapping) and case.get("case_id"):
            add("CASE:" + _clean(case.get("case_id")),
                f"Past case: {_clean(case.get('title') or case.get('name') or case.get('summary') or case.get('mechanism'))[:200]}"
                f" Outcome: {_clean(case.get('outcome'))[:160]}", True, cite=[])
    for n, fact in enumerate(view.get("computed_facts") or []):
        if isinstance(fact, Mapping) and fact.get("text"):
            add(f"FACT:{n + 1}", f"Computed by code from {', '.join(fact.get('evidence_ids') or [])}: {fact['text']}", True,
                cite=list(fact.get("evidence_ids") or []))
    for r in rows:
        if isinstance(r, Mapping):
            eid = _clean(r.get("evidence_id"))
            strong = eid.startswith(STRONG_PREFIXES) or _clean(r.get("gap_type")) in STRONG_GAPS
            add(eid, r.get("text"), strong)
    out.sort(key=lambda e: not e["strong"])
    return out[:MAX_EVIDENCE_LINES]


def consensus_lines(view: Mapping[str, Any]) -> list[str]:
    lines = [_clean(_mapping(c).get("claim")) for c in view.get("claims") or []]
    lines = [l for l in lines if l]
    if not lines and _clean(view.get("consensus")):
        lines = [_clean(view.get("consensus"))]
    return lines[:8]


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


# ---------------------------------------------------------------- which probes
def choose(view: Mapping[str, Any], story_text: str, n: int | None = None) -> list[str]:
    n = n or max_probes()
    text = " " + _clean(story_text).casefold() + " "
    score = {}
    for name, probe in PROBES.items():
        hits = sum(1 for t in probe["triggers"] if t in text)
        score[name] = min(3, hits)
    score["scope"] = 10
    # v13.41.2: precedents are OTHER cases of the same kind; the story's own timeline is not one (it exists for
    # almost every story, so the probe ran - and spent a call - with nothing to compare against)
    # v13.42.3: only base rates that describe past cases count (published rates, coded cases, rule and review
    # durations, Entity List history) - a price list, a power-plant pipeline or an agency timetable is not a precedent
    history = [r for r in view.get("base_rates") or [] if isinstance(r, Mapping)
               and any(f"-{k}-" in _clean(r.get("evidence_id")) for k in ("PUB", "CASES", "FRDUR", "OIRA", "ENTITYLIST"))
               and "too few cases" not in _clean(r.get("text"))]
    has_precedent = bool(view.get("cases") or view.get("precedents") or view.get("parallel") or history)
    score["precedent"] = 9 if has_precedent else -1
    score["third_party"] = max(score["third_party"], 1)
    ranked = sorted((s, -i, name) for i, (name, s) in enumerate(score.items()) if s > 0)
    return [name for _, _, name in sorted(ranked, reverse=True)][:n]


def prompt(name: str, labels: Sequence[str], consensus: Sequence[str], ev: Sequence[Mapping[str, str]]) -> str:
    probe = PROBES[name]
    return ("You are a top analyst looking for what everyone else missed in this story. Story: "
            + " | ".join(_clean(l)[:160] for l in list(labels)[:2])
            + "\n\nWHAT EVERYONE ALREADY SAYS (the consensus):\n"
            + ("\n".join(f"C{i + 1}. {c}" for i, c in enumerate(consensus)) or "C1. (no published analysis found)")
            + "\n\nRECORDS (documents, rules, precedents and code-computed facts first):\n"
            + "\n".join(f"[{e['id']}] {e['text']}" for e in ev)
            + f"\n\nASK THIS QUESTION OF THE RECORDS: {probe['question']}\n"
            + "Two examples of gaps this question found in other stories (the kind of finding, not the topic):\n- "
            + "\n- ".join(probe["examples"])
            + "\n\nReturn at most 2 GAPS where the records show something the consensus does not say or gets wrong. "
              "Each gap must cite record ids, name the consensus line it departs from (C1, C2 ... or \"none said\"), "
              "and be something a reader of the headlines would not already know. If the records show no such gap, "
              'return no gaps.\nJSON {"gaps":[{"consensus":"C1 or none said","record_shows":"one sentence",'
              '"evidence_ids":[""],"consequence":"one sentence, for a named party","named_party":"",'
              '"settled_by":"an outcome still uncertain today that a dated event 7 to 180 days away will show '
              '(what will be decided or measured - not just that a hearing is held or a rule takes effect)"}]}')


# ---------------------------------------------------------------- checks by code
def verify(gap: Mapping[str, Any], ev_ids: Mapping[str, Mapping[str, str]], consensus: Sequence[str]) -> list[str]:
    problems = []
    ids = [_clean(i) for i in gap.get("evidence_ids") or [] if _clean(i)]
    known = [i for i in ids if i in ev_ids]
    if not known:
        problems.append("no_known_evidence")
    elif not any(ev_ids[i]["strong"] for i in known):
        problems.append("news_only")
    shows = _clean(gap.get("record_shows"))
    if len(shows.split()) < 6:
        problems.append("no_finding")
    ref = _clean(gap.get("consensus"))
    if not ref:
        problems.append("no_consensus_named")
    shows_words = _words(shows)
    for line in consensus:
        line_words = _words(line)
        if shows_words and line_words and len(shows_words & line_words) / len(shows_words) >= RESTATEMENT_OVERLAP:
            problems.append("restates_consensus")
            break
    return problems


def rank_key(gap: Mapping[str, Any], ev_ids: Mapping[str, Mapping[str, str]]) -> tuple:
    strong = sum(1 for i in gap["evidence_ids"] if ev_ids.get(i, {}).get("strong"))
    has_number = bool(re.search(r"\d", gap.get("record_shows", "") + gap.get("consequence", "")))
    # v13.41.2: a gap resting only on a past case has no record id the insight can cite as its overlooked fact
    # (overlooked_fact_missing would drop it), so gaps with a citable record come first
    return (bool(gap.get("cite_ids")), strong > 0, bool(gap.get("named_party")), bool(_clean(gap.get("settled_by"))),
            has_number, strong)


def run(view: Mapping[str, Any], rows: Sequence[Mapping[str, Any]], labels: Sequence[str],
        ask: Callable[[str], Any], story_text: str = "", predicted: Sequence[str] = (),
        service: Any = None) -> dict[str, Any]:
    """{"gaps", "block", "receipt"} - never raises. v13.42.4: ``predicted`` - what fresh models say from the bare
    news (services/predictability.py, made once per story) - marks a gap they already reach as obvious; obvious gaps
    are ranked last and labelled, so the writer builds on the others."""
    ev = evidence(view, rows)
    ev_ids = {e["id"]: e for e in ev}
    consensus = consensus_lines(view)
    probes = choose(view, story_text or " ".join(labels))
    receipt: dict[str, Any] = {"version": VERSION, "probes": probes, "evidence_lines": len(ev),
                               "strong_evidence": sum(1 for e in ev if e["strong"]), "kept": 0, "dropped": {}, "failed": 0}
    if not ev:
        receipt["skipped"] = "no evidence"
        return {"gaps": [], "block": "", "receipt": receipt}
    gaps: list[dict[str, Any]] = []
    for name in probes:
        try:
            data = _parse(ask(prompt(name, labels, consensus, ev)))
        except Exception:
            receipt["failed"] += 1
            continue
        if not isinstance(data, Mapping):   # v13.41.1: a list or other non-object answer counts as a failed probe
            receipt["failed"] += 1
            continue
        for raw in (data.get("gaps") or [])[:2]:
            if not isinstance(raw, Mapping):
                continue
            ref = _clean(raw.get("consensus"))
            label = re.fullmatch(r"C(\d+)\.?", ref, re.I)
            if label and 0 < int(label.group(1)) <= len(consensus):   # v13.41.2: give the writer the claim's words
                ref = consensus[int(label.group(1)) - 1]
            gap = {"probe": name, "consensus": ref[:300],
                   "record_shows": _clean(raw.get("record_shows"))[:400],
                   "evidence_ids": [_clean(i) for i in raw.get("evidence_ids") or [] if _clean(i)][:4],
                   "consequence": _clean(raw.get("consequence"))[:300], "named_party": _clean(raw.get("named_party"))[:80],
                   "settled_by": _clean(raw.get("settled_by"))[:200]}
            problems = verify(gap, ev_ids, consensus)
            cite: list[str] = []
            for i in gap["evidence_ids"]:
                cite += [c for c in ev_ids.get(i, {}).get("cite", []) if c not in cite]
            gap["cite_ids"] = cite
            gap["cases"] = [i[5:] for i in gap["evidence_ids"] if i.startswith("CASE:")]
            shows = _words(gap["record_shows"])
            if not problems and any(shows and len(shows & _words(g["record_shows"])) / len(shows) >= RESTATEMENT_OVERLAP
                                    for g in gaps):
                problems = ["same_as_another_gap"]   # one gap found by several probes counts once
            if problems:
                for p in problems:
                    receipt["dropped"][p] = receipt["dropped"].get(p, 0) + 1
                continue
            gaps.append(gap)
    obvious = 0
    for g in gaps:
        g["obvious"] = False
        if predicted:
            try:
                from services import predictability
                guess = predictability.check(g["record_shows"] + " " + g["consequence"], predicted, service=service)
                g["obvious"] = bool(guess.get("predictable"))
                g["closeness_to_prediction"] = guess.get("max")
            except Exception:
                pass
        obvious += g["obvious"]
    receipt["obvious"] = obvious
    receipt["predictions"] = len(predicted)
    # non-obvious first, then the existing order (citable record, strong evidence, named party, dated test, figure)
    gaps.sort(key=lambda g: (not g["obvious"],) + rank_key(g, ev_ids), reverse=True)
    gaps = gaps[:MAX_GAPS]
    for n, g in enumerate(gaps, start=1):
        g["label"] = f"G{n}"
    receipt["kept"] = len(gaps)
    receipt["by_probe"] = {g["probe"]: sum(1 for x in gaps if x["probe"] == g["probe"]) for g in gaps}
    return {"gaps": gaps, "block": block(gaps), "receipt": receipt}


def block(gaps: Sequence[Mapping[str, Any]]) -> str:
    if not gaps:
        return ""
    lines = []
    for g in gaps:
        lines.append(f"- {g.get('label', '')} [{g['probe']}]"
                     + (" [OBVIOUS - fresh models say this from the headline alone; do not build on it]"
                        if g.get("obvious") else "")
                     + f" consensus says: \"{g['consensus']}\" - but the record shows: {g['record_shows']} "
                     + (f"[cite {', '.join(g['cite_ids'])}]" if g.get("cite_ids") else "")
                     + (f" [past case: {', '.join(g['cases'])}]" if g.get("cases") else "")
                     + ("" if g.get("cite_ids") else " (no record to cite: use only together with a gap that has one)")
                     + f"; consequence: {g['consequence']}"
                     + (f" (for {g['named_party']})" if g.get("named_party") else "")
                     + (f"; settled by: {g['settled_by']}" if g.get("settled_by") else ""))
    return ("GAPS FOUND (G1 is the strongest) - where the records, data or precedents depart from what everyone says (analysis, not evidence: "
            "cite the record ids, and use the gap as the overlooked fact in variant_perception):\n" + "\n".join(lines)
            + "\nThe strongest insight is usually built on ONE of these gaps, told as: what everyone says, what the "
              "record shows instead, what follows for whom, and the uncertain outcome that an event 7 to 180 days "
              "away will show (not merely that the event takes place).")
