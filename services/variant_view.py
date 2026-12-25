"""Variant view: consensus first, several competing candidates, a tournament (v13.23, 22 Nov 2026).

Why
---
The user's bar: an original insight must read at par with publications that sell original analysis.
In RUN-ACC0E1ED the generator produced 7 candidates; 5 restated their sources, the 2 shown were
restatements, forecasts ran 9-16 months, and the generic briefing lines ("state AGs will bring more
public-nuisance suits") were what any reader would guess. The strategic-inference prompt already asks
for leverage, the outside view and a forecast - but in one call, for one candidate, with no explicit
statement of what everyone already expects.

The method of professional differentiated analysis, from its own sources:
* Michael Steinhardt's "variant perception": "a well-founded view that was meaningfully different from
  market consensus", and knowing what the expectations truly are is the first step (No Bull, 2001).
* Howard Marks's second-level thinking (Oaktree memo "It's Not Easy", 2015): what is the range of
  outcomes, which will occur, how my view differs from the consensus, what happens if the consensus is
  right and what if I am.
* Marko Papic's constraints framework (Geopolitical Alpha, 2020): preferences are optional and subject
  to constraints; bet on the political, economic, geopolitical, legal and time constraints.
* Over-generate, then rank by pairwise comparison (Google AI co-scientist's Elo tournament; Si, Yang &
  Hashimoto 2024 on LLM idea duplication) - the best of several candidates, not the first.

So, per exploration slot:
1. CONSENSUS (one call): what readers of these reports already believe will happen next, cited.
2. VARIANT CANDIDATES: the generator is told the consensus and asked for up to three DIFFERENT variant
   views, each with the constraint the consensus ignores, a number, a named actor's move and a dated call.
3. STRUCTURE GATE (no call): a candidate without a number, a named actor, or a resolvable call within
   2-12 weeks is dropped - such a call can be scored in weeks (Brier needs resolved forecasts).
4. TOURNAMENT (pairwise calls): survivors are compared in both orders on the editor's rubric; the
   winner goes on to the claim-support, non-obviousness and editor's-bar gates.
"""
from __future__ import annotations

import json
from pathlib import Path
import os
import re
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

VERSION = "variant-view-v6-moves"
# v13.31: both research reports of 22 Nov - a fixed 2-12 week window does not fit court calendars (median 15.6
# months from filing to disposition for federal civil cases, Judicial Business 2025) and is not standard
# practice (ForecastBench asks at 7, 30, 90, 180 and 365 days). Forecasts may run 7 to 365 days; a docket or
# agency milestone is preferred for the near term.
MIN_HORIZON_DAYS = 7
# v13.32 (research report of 23 Nov, item 1): ForecastBench's own horizons are 7, 30, 90 and 180 days, and the
# library's median case takes about 630 days, so the forecast is a MILESTONE inside 180 days whose probability
# differs between the thesis and its rival; the final outcome goes into the outside view, not the call.
# EVENT_INTELLIGENCE_MAX_HORIZON_DAYS=365 restores the v13.31 window.
try:
    MAX_HORIZON_DAYS = int(os.getenv("EVENT_INTELLIGENCE_MAX_HORIZON_DAYS", "") or 180)
except ValueError:
    MAX_HORIZON_DAYS = 180
MAX_CANDIDATES = 3
# Any figure or date: a digit (amount, share, count, day, year), a month name ("in June"), or a number
# word ("three months", "a dozen"). v13.27.2: digits only failed "the June breach was disclosed in
# September, three months later" - a date-anchored candidate the lens rules ask for ("a cited number or date").
_MONTHS = ("january|february|march|april|june|july|august|september|october|november|december")
_NUMBER = re.compile(
    # v13.27.2 + review: "may", "one", "half", "double" and short month names ("mar", "dec") are ordinary
    # words ("OpenAI may face one more suit"), so they are left out - with a digit beside them ("May 2026",
    # "12 Dec") the digit already counts.
    r"\d|\b(?:" + _MONTHS + r"|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|hundred|"
    r"thousand|million|billion|trillion)\b", re.I)


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _clean_block(value: Any) -> str:
    return "\n".join(_clean(line) for line in str(value or "").splitlines() if _clean(line))


# v13.34 (expert comparison of 6 Dec: Cloud Security Alliance scored 7 by writing for a named reader with actions;
# research report of 6 Dec: narrow to one reader and one decision). EVENT_INTELLIGENCE_READER sets the reader.
# v13.37.2 (research report of 6 Dec, 5d: pick ONE named reader type - "in-house counsel at mid-size platforms facing
# state UDAP and design-defect suits"; the doctrine sheet and case library already lean that way).
DEFAULT_READER = ("in-house counsel at a mid-size platform or AI product company facing state consumer-protection "
                  "(UDAP) and design-defect suits, deciding whether to change product safety claims, age checks, "
                  "vendor contracts or model-version plans")


def reader() -> str:
    return _clean(os.getenv("EVENT_INTELLIGENCE_READER", "")) or DEFAULT_READER


def reader_block() -> str:
    return ("READER: write for " + reader() + ". Say what the insight changes for that reader's decision, and by when.")


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _parse(answer: Any) -> Mapping[str, Any]:
    if isinstance(answer, Mapping):
        return answer
    text = _clean(answer)
    first, last = text.find("{"), text.rfind("}")
    if first < 0 or last <= first:
        return {}
    try:
        data = json.loads(text[first:last + 1])
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, Mapping) else {}


# ---------------------------------------------------------------- 1. consensus map
# v13.24 (research report of 22 Nov, stage A): the consensus is RETRIEVED and CITED - published analysis
# found by search (institutional notes, analysts, editorials), not only the run's own reports - as 3-5
# dated claims. BIS Bulletin no. 120 had stated "AI financing shifts to debt" months before the app
# "found" it; that is what this map is for. It also names the search terms for the primary sources.
LENSES = (
    ("constraints", "Papic's constraints: the legal, financial, capacity, political or time constraint that forces a move, whatever the actor prefers"),
    ("value_chain", "Thompson's aggregation theory / value chain: which layer of the supplier-distributor-customer chain gains or loses control and margin"),
    ("follow_the_money", "follow the money: who pays, who gains, and the filed or ruled number that moves"),
    ("structured_analogy", "structured analogy (Green & Armstrong): what happened next in past cases with the same mechanism, and what that implies here"),
)


def consensus_prompt(labels: Sequence[str], records: Sequence[Mapping[str, Any]],
                     analysis: Sequence[Mapping[str, Any]] = ()) -> str:
    lines = []
    for record in list(records)[:20]:
        text = _clean(record.get("text") or record.get("source_excerpt"))[:260]
        if text:
            kind = "published analysis" if _clean(record.get("gap_type")).startswith("commentary") else "report"
            lines.append(f"[{_clean(record.get('evidence_id'))}] ({kind}) {text}")
    for n, item in enumerate(list(analysis)[:20], start=1):
        text = _clean(item.get("snippet") or item.get("title"))[:400]
        if text:
            kind = {"official": "agency or official statement", "filing": "company filing", "think_tank": "think tank",
                    "market": "prediction market", "expert": "law firm or legal expert analysis",
                    "policy": "policy analysis"}.get(_clean(item.get("angle")), "published analysis")
            lines.append(f"[CONS-{n}] ({kind}, {_clean(item.get('url'))[:90]}) {text}")
    return (
        "Developments: " + " | ".join(labels) + "\n\nSources:\n" + "\n".join(lines)
        + "\n\nList the CONSENSUS: 3 to 5 claims that most coverage and analysts already make about these developments "
          "- what they believe and what they expect to happen next. Each claim cites the source id it comes from and its "
          "date if shown. No opinions of your own. Also give short search terms (2-5 words each) for finding primary "
          "records: a US Federal Register rule or notice, an SEC filing, and a court case about these developments "
          "(empty string if none applies). For each claim list EVERY source id that makes it (how widely it is held). "
          "Return JSON {\"claims\":[{\"claim\":\"...\",\"source\":\"EVID-... or CONS-n\",\"sources\":[\"...\"],"
          "\"date\":\"\"}],\"search_terms\":{\"federal_register\":\"\",\"sec\":\"\",\"court\":\"\"}}."
    )


def consensus(labels: Sequence[str], records: Sequence[Mapping[str, Any]], ask: Callable[[str], Any],
              analysis: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    try:
        data = _parse(ask(consensus_prompt(labels, records, analysis)))
    except Exception as error:
        return {"consensus": "", "claims": [], "search_terms": {}, "error": type(error).__name__}
    claims = []
    for row in data.get("claims") or []:
        if isinstance(row, Mapping) and _clean(row.get("claim")) and _clean(row.get("source")):
            sources = {_clean(x) for x in row.get("sources") or [] if _clean(x)} | {_clean(row.get("source"))}
            claims.append({"claim": _clean(row.get("claim"))[:300], "source": _clean(row.get("source"))[:40],
                           "date": _clean(row.get("date"))[:20], "independent_sources": len(sources)})
    claims = sorted(claims, key=lambda c: -c.get("independent_sources", 1))[:5]   # v13.30: most widely held first
    terms = data.get("search_terms") if isinstance(data.get("search_terms"), Mapping) else {}
    analysis_urls = {f"CONS-{n}": _clean(item.get("url")) for n, item in enumerate(list(analysis)[:20], start=1)}
    for claim in claims:
        if claim["source"] in analysis_urls:
            claim["url"] = analysis_urls[claim["source"]]
    return {"consensus": " ".join(c["claim"] for c in claims)[:900], "claims": claims,
            "expected_next": [], "search_terms": {k: _clean(terms.get(k))[:80] for k in ("federal_register", "sec", "court")},
            "enough": len(claims) >= 3}


def base_rate_line(view: Mapping[str, Any] | None) -> str:
    rate = _mapping(_mapping(view).get("base_rate"))
    library = _clean(_mapping(_mapping(view).get("library_outside_view")).get("text"))
    out = ""
    if rate and rate.get("rate") is not None:
        out += (" OUTSIDE VIEW (Green & Armstrong structured analogies, computed): " + _clean(rate.get("text"))
                + ". Start the likelihood from this rate and say how this case differs.")
    if library:
        # v13.32 (report of 23 Nov, item 1): Kahneman & Tversky - regress the judgment toward the reference class.
        out += (" OUTSIDE VIEW FROM THE CASE LIBRARY (computed from recorded outcomes): " + library
                + ". Start forecast_probability from this and move it only for a stated difference.")
    return out


# ---------------------------------------------------------------- 2. generator instruction
def instruction(view: Mapping[str, Any], fact_ids: Sequence[str] = ()) -> str:
    claims = [c for c in view.get("claims") or [] if isinstance(c, Mapping)]
    if not claims and not _clean(view.get("consensus")):
        return ""
    listed = "\n".join(f"CONSENSUS[{n}] ({c.get('source')}{', ' + c['date'] if c.get('date') else ''}): {c['claim']}"
                       for n, c in enumerate(claims, start=1)) or f"CONSENSUS[1]: {view.get('consensus')}"
    lenses = "\n".join(f"- {name}: {text}" for name, text in LENSES)
    facts = (" Primary records (federal rules, filings, dockets) are in the evidence as " + ", ".join(list(fact_ids)[:12])
             + " - prefer their dates and numbers for the mechanism and the call." if fact_ids else "")
    return (
        "\n\nVARIANT VIEW (Steinhardt's variant perception; Marks's second-level thinking; Papic's constraints).\n"
        "WHAT INFORMED READERS ALREADY BELIEVE:\n" + listed + "\n"
        "Return up to THREE candidates, each through a DIFFERENT lens from this list and making a different point:\n"
        + lenses + "\n"
        "Each candidate must: (1) name in novel_proposition which CONSENSUS[n] it contradicts or materially refines "
        "(\"CONSENSUS[2]: ...\") and why that consensus misses it; (2) rest on the CONSTRAINT or mechanism the lens "
        "reveals - preferences and statements of intent are not constraints; (3) carry at least one cited NUMBER or "
        "date in the insight text;" + facts + " (4) name the actor and the move it is forced into; (5) give a "
        "forecast_contract - a yes/no question resolvable " + _window_text() + " from a named public source "
        "(a docket, a Federal Register date, a filing, an official statement), with its deadline and resolution rule; "
        "(6) put what you would see if the consensus is right instead in alternative_explanations; (7) put the lens "
        "name in analytical_lenses; (8) in what_to_watch give 2-3 signals, each naming the public source to watch "
        "(a docket number, an SEC form type, a Federal Register agency or document, an official channel)."
        + base_rate_line(view) + " Write the first sentence of the insight as the thesis in at most 35 plain words; "
        "no coined labels (\"structural asymmetry\", \"blind spot\", \"paradigm\"). If no candidate meets all of "
        "this, return fewer or none."
    )


def lens_instruction(view: Mapping[str, Any], lens: str, fact_ids: Sequence[str] = ()) -> str:
    """v13.26 (research report of 22 Nov, stage D): the rules for ONE lens in ONE short generation call.
    Same requirements as instruction(), for a single candidate; the consensus is listed when there is one."""
    text = dict(LENSES).get(lens, lens)
    claims = [c for c in view.get("claims") or [] if isinstance(c, Mapping)] if view else []
    listed = "\n".join(f"CONSENSUS[{n}] ({c.get('source')}{', ' + c['date'] if c.get('date') else ''}): {c['claim']}"
                       for n, c in enumerate(claims, start=1))
    if not listed and view and _clean(view.get("consensus")):
        listed = f"CONSENSUS[1]: {_clean(view.get('consensus'))}"
    facts = (" Primary records (federal rules, filings, dockets) are in the evidence as " + ", ".join(list(fact_ids)[:12])
             + " - prefer their dates and numbers." if fact_ids else "")
    return (
        f"LENS: {lens} - {text}.\n"
        + ("WHAT INFORMED READERS ALREADY BELIEVE:\n" + listed + "\n" if listed else "")
        + "Write ONE candidate through this lens only. It must: "
        + ("(1) name in novel_proposition which CONSENSUS[n] it contradicts or materially refines and why that "
           "consensus misses it; " if listed else "(1) say in novel_proposition what an informed reader of these "
           "reports would not already conclude; ")
        + "(2) rest on the constraint or mechanism this lens reveals - stated intentions are not constraints; "
          "(3) carry at least one cited number or date in the insight text;" + facts + " (4) name the actor and "
          "the move it is forced into; (5) give a forecast_contract: a yes/no question resolvable within a week to a "
          "year from a named public source (a docket, a Federal Register date, a filing, an official statement), "
          "with its deadline and resolution rule; (6) put what you would see if the consensus is right instead in "
          "alternative_explanations; (7) in what_to_watch give 2-3 signals, each naming the public source to watch (a "
          "docket number, an SEC form type, a Federal Register agency or document, an official channel). First "
          "sentence of the insight: the thesis in at most " + str(THESIS_MAX_WORDS) + " plain words, no coined labels "
          "(\"structural asymmetry\", \"blind spot\", \"paradigm\")." + base_rate_line(view)
        + (VARIANT_PERCEPTION_RULES if listed else VARIANT_PERCEPTION_RULES_NO_CONSENSUS)
        + "\n\n" + reader_block()
        + ("\n\n" + _clean_block(view.get("filings_block")) if view and view.get("filings_block") else "")
        + ("\n\n" + _clean_block(view.get("primary_block")) if view and view.get("primary_block") else "")
        + ("\n\n" + _clean_block(view.get("precedent_block")) if view and view.get("precedent_block") else "")
        + ("\n\n" + _clean_block(view.get("base_rate_block")) if view and view.get("base_rate_block") else "")
        + ("\n\n" + _clean_block(view.get("source_caveat_block")) if view and view.get("source_caveat_block") else "")
        + ("\n\n" + _clean_block(view.get("gaps_block")) if view and view.get("gaps_block") else "")
        + ("\n\n" + _clean_block(view.get("findings_block")) if view and view.get("findings_block") else "")
        + ("\n\n" + _clean_block(view.get("procedure_block")) if view and view.get("procedure_block") else "")
        + ("\n\n" + _clean_block(view.get("statute_block")) if view and view.get("statute_block") else "")
        + ("\n\n" + _clean_block(view.get("parallel_block")) if view and view.get("parallel_block") else "")
        + ("\n\n" + _clean_block(view.get("actor_block")) if view and view.get("actor_block") else "")
        + ("\n\n" + _clean_block(view.get("unverified_block")) if view and view.get("unverified_block") else "")
        + ("\n\n" + _clean_block(view.get("timeline_block")) if view and view.get("timeline_block") else "")
        + ("\n\n" + _clean_block(view.get("fact_table_block")) if view and view.get("fact_table_block") else "")
    )


# v13.29 (research report of 22 Nov, P1): variant perception as Steinhardt asked his analysts for it - the
# idea, the consensus view, the variant perception and the trigger - with ICD 203's rival hypothesis and
# load-bearing assumption. Each part except the final judgment is checked by code (perception_problems).
VARIANT_PERCEPTION_RULES = (
    " Fill variant_perception: consensus_quote = words copied exactly from one CONSENSUS line you depart from; "
    "overlooked_evidence_id = the ONE evidence ID from THIS story that the consensus does not use, and why it "
    "misses it; mechanism_chain = at least two links from that fact to the conclusion, each citing evidence IDs "
    "and quoting in \"quote\" the exact words of the cited record it rests on, "
    "with the overlooked fact and the named actor inside the chain and any number in the insight carried by a "
    "link (not added for colour); rival_hypothesis = the strongest other explanation, not a straw man; "
    "load_bearing_assumption = the one assumption that, if false, kills the thesis. The forecast must be much "
    "more likely if the thesis is right than if it is wrong - never a step that happens in almost every case "
    "(a defendant answering, moving to dismiss, appealing).")
VARIANT_PERCEPTION_RULES_NO_CONSENSUS = (VARIANT_PERCEPTION_RULES
                                        .replace("consensus_quote = words copied exactly from one CONSENSUS line you "
                                                 "depart from; ", "consensus_quote = empty; ")
                                        .replace("the consensus does not use", "these reports do not lead with")
                                        .replace("it misses it", "readers would miss it"))


# ---------------------------------------------------------------- 2b2. analyst checks (v13.32)
# Research report of 23 Nov 2026 ("Raising AI Original Insights to Paid-Analysis Standard"), items 1-3 and 6:
# * two-sided analogy table (Green & Armstrong 2007: >= 2 analogies; similarity-weighted rule 46% vs modal 40%),
#   and the "unlike X, this is Y" sentence built from its disanalogy column;
# * three-slot legal chain - statutory hook -> remedy requested -> the contested step between them (Lawfare's
#   "distinguish between the unlawful, the lawful, and the policy choices"; ICD 203 logical argumentation);
# * a milestone forecast with a stated probability (ICD 203: uncertainty expressed in calibrated terms) and a
#   conditional pair (Metaculus conditionals; ForecastBench shows LLMs weakest on combination questions, so the
#   conditional is shown for human review and never gated).
ANALOGY_RULES = (
    " ANALOGIES: fill variant_perception.analogies with at least TWO entries from PAST CASES, each "
    "{\"case_id\":\"\",\"shared\":\"what this story shares with it\",\"disanalogy\":\"where it differs\","
    "\"similarity\":0-10}; then variant_perception.contrast = one sentence of the form \"Unlike <case>, ... \" "
    "built from those disanalogies (a position, not a summary: what is new here that the precedents did not do).")
# v13.49 (research report of 24 Dec): an expert-grade legal forecast starts from the base rate for the procedural
# vehicle and targets the next CONTESTED decision - court outcomes barely beat base rates from static features (Katz,
# Bommarito & Blackman 2017: 70.2%, about 5 points over the null), and signals from the proceedings themselves are
# what move accuracy ("Reading the Bench", arXiv 2612.17521). The owner's 6/10 draft was marked down for forecasting
# a routine filing. PRISM (ACL 2026): telling the model WHAT to analyse beats more reasoning paths.
LEGAL_FORECAST_RULES = (
    " COURT OR AGENCY STORY: name the procedural vehicle (petition, injunction, motion, order) and who decides it "
    "(the court, judge or agency); state how often that kind of request succeeds, from the ENFORCER'S TRACK RECORD, "
    "PAST CASES or BASE RATES blocks (how this plaintiff's cases usually end, and how the same remedy fared "
    "elsewhere), and argue the specific deviation from it; forecast the next CONTESTED decision and its date window - "
    "never a filing a party controls or a step the schedule already makes near-certain.")
LEGAL_RULES = (
    " LEGAL MECHANISM: fill variant_perception.legal_chain = {\"hook\":\"the statute or legal theory\","
    "\"hook_quote\":\"exact words of a record naming it\",\"remedy\":\"the remedy asked for or ordered\","
    "\"remedy_quote\":\"exact words of a record naming it\",\"contested_step\":\"the step a court must accept "
    "to get from that hook to that remedy, and why it is contested\"}.")
FORECAST_RULES = (
    " FORECAST: a MILESTONE resolvable within 7 to " + str(MAX_HORIZON_DAYS) + " days (a filing, a motion that "
    "names a specific remedy, a ruling, a settlement term, another party's move), chosen so its probability is "
    "clearly different if the thesis is right than if the rival_hypothesis is right; put your probability in "
    "variant_perception.forecast_probability (0-1), starting from the outside view and naming the difference "
    "that moves it; and add variant_perception.conditional_forecast = {\"if_condition\":\"an event that may or may "
    "not happen first\",\"question\":\"yes/no question that resolves only if it does\",\"deadline\":\"ISO date\"}."
    # Mellers/Tetlock's CHAMPS KNOW training (under an hour; Brier scores 6-11% better in people - untested
    # for language models, so a short reminder only): comparison classes, hunt for evidence, avoid extremes.
    " Before the probability: compare with the comparison class, look for evidence against, and avoid 0-5% "
    "or 95-100% unless the records force it.")
# Meincke, Mollick & Terwiesch (2024, SSRN 4708466) and Terwiesch et al. (arXiv 2607.27553): random constraints
# raised the diversity of a pool of GPT-4o ideas from 0.585 (zero-shot) to 0.735 (humans 0.773) at no extra calls.
RANDOM_CONSTRAINTS = (
    "Start from the actor with the LEAST power in the story and ask what it is forced to do.",
    "Argue from the remedy asked for, not from the claim made.",
    "Assume the consensus has the facts right but the consequence wrong.",
    "Find the step that has no precedent in the PAST CASES.",
    "Follow who pays and who collects if the demand succeeds.",
    "Ask what a court would have to accept for the demand to work, and whether it ever has.",
    "Look for the number that changes the story's scale once computed.",
    "Ask what the defendant would rather concede than litigate.",
)


# Report of 23 Nov, item 4 ("over-generate with structural diversity ... a contrarian variant per move"): one more
# call per move that argues against the consensus's implied consequence - counterfactual/contrarian prompting
# widens the idea pool that plain prompting collapses (Meincke et al. 2024; Si et al. 2025: only 5% of 4,000
# seeds were non-duplicates). Each variant goes through every check like any candidate.
CONTRARIAN_RULES = (
    "\n\nCONTRARIAN VARIANT: argue the position an informed reader would most resist - that the consequence the "
    "CONSENSUS implies is wrong, or points the other way - and carry it only as far as the records support. The "
    "rival_hypothesis is then the consensus reading. If the records do not support a contrarian reading, return none.")


def contrarian_on() -> bool:
    # v13.33: off by default (owner's plan of 6 Dec, item 5; research report of 6 Dec: more candidates and more
    # judges do not raise quality). EVENT_INTELLIGENCE_CONTRARIAN=1 turns it back on while error analysis
    # (tools/error_analysis.py) shows whether it helps.
    return os.getenv("EVENT_INTELLIGENCE_CONTRARIAN", "0").strip() in {"1", "true", "yes"}


def random_constraint(seed: str = "") -> str:
    import hashlib
    if os.getenv("EVENT_INTELLIGENCE_RANDOM_CONSTRAINTS", "1").strip() in {"0", "false", "no"}:
        return ""
    n = int(hashlib.sha256((seed or "x").encode("utf-8")).hexdigest(), 16) % len(RANDOM_CONSTRAINTS)
    return "ANGLE FOR THIS CALL: " + RANDOM_CONSTRAINTS[n]


_LEGAL = re.compile(r"\b(lawsuit|sued|sues|suing|suit|court|complaint|petition|attorney general|injunction|judge|"
                    r"ruling|plaintiff|defendant|litigation|settlement|consent (?:decree|order))\b", re.I)


def is_legal_story(view: Mapping[str, Any] | None) -> bool:
    view = _mapping(view)
    text = " ".join([_clean(view.get("labels")), _clean(view.get("consensus"))]
                    + [_clean(_mapping(c).get("claim")) for c in view.get("claims") or []])
    return bool(view.get("cases")) or bool(_LEGAL.search(text))


def analyst_checks_on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_ANALYST_CHECKS", "1").strip() not in {"0", "false", "no"}


def normalize_extras(perception: Any) -> dict[str, Any]:
    """The v13.32 fields of variant_perception, cleaned (used by the generator's normaliser and by repairs)."""
    value = _mapping(perception)
    analogies = []
    for row in value.get("analogies") or []:
        row = _mapping(row)
        if _clean(row.get("case_id")):
            try:
                similarity = max(0.0, min(10.0, float(row.get("similarity"))))
            except (TypeError, ValueError):
                similarity = None
            analogies.append({"case_id": _clean(row.get("case_id"))[:60], "shared": _clean(row.get("shared"))[:300],
                              "disanalogy": _clean(row.get("disanalogy"))[:300], "similarity": similarity})
    chain = _mapping(value.get("legal_chain"))
    legal = {k: _clean(chain.get(k))[:400] for k in ("hook", "hook_quote", "remedy", "remedy_quote", "contested_step")}
    cond = _mapping(value.get("conditional_forecast"))
    conditional = {k: _clean(cond.get(k))[:300] for k in ("if_condition", "question", "deadline")}
    try:
        probability = float(value.get("forecast_probability"))
        probability = probability if 0.0 < probability < 1.0 else None
    except (TypeError, ValueError):
        probability = None
    out: dict[str, Any] = {}
    if analogies:
        out["analogies"] = analogies[:5]
    if _clean(value.get("contrast")):
        out["contrast"] = _clean(value.get("contrast"))[:400]
    if any(legal.values()):
        out["legal_chain"] = legal
    if any(conditional.values()):
        out["conditional_forecast"] = conditional
    if probability is not None:
        out["forecast_probability"] = round(probability, 3)
    return out


def _in_records(quote: str, rows: Mapping[str, Mapping[str, Any]]) -> bool:
    words = _norm_words(quote)
    if len(words.split()) < 3:
        return False
    return any(words in _norm_words(r.get("text") or r.get("claim") or r.get("source_excerpt")) for r in rows.values())


def analyst_problems(candidate: Mapping[str, Any], view: Mapping[str, Any], records: Sequence[Any]) -> list[str]:
    """v13.32 checks by code (report of 23 Nov, items 1-3 and 6). Empty list: they hold."""
    if not analyst_checks_on():
        return []
    vp = _vp(candidate)
    view = _mapping(view)
    rows = {_clean(_mapping(r).get("evidence_id")): _mapping(r) for r in records or [] if isinstance(r, Mapping)}
    problems: list[str] = []
    cases = [_mapping(c) for c in view.get("cases") or []]
    library = {_clean(c.get("case_id")): c for c in cases}
    if len(cases) >= 2:
        valid = [a for a in vp.get("analogies") or [] if _clean(_mapping(a).get("case_id")) in library
                 and _clean(_mapping(a).get("disanalogy")) and _clean(_mapping(a).get("shared"))]
        if len({_clean(_mapping(a).get("case_id")) for a in valid}) < 2:
            problems.append("analogy_table_incomplete")
        contrast = _clean(vp.get("contrast")).casefold()
        names = [w for a in valid for w in _bag_words(_clean(library[_clean(_mapping(a).get("case_id"))].get("name")))]
        if valid and (not contrast.startswith("unlike") or not any(w in contrast for w in names)):
            problems.append("no_contrast")
    if is_legal_story(view):
        chain = _mapping(vp.get("legal_chain"))
        if not all(_clean(chain.get(k)) for k in ("hook", "remedy", "contested_step")):
            problems.append("legal_chain_incomplete")
        elif rows and not (_in_records(_clean(chain.get("hook_quote")), rows)
                           and _in_records(_clean(chain.get("remedy_quote")), rows)):
            problems.append("legal_quote_not_in_source")
        elif rows:
            # v13.44 (insight report of 14 Dec, mechanism 4: the quote must carry the claim): the record a quote comes
            # from has to be cited by a mechanism_chain link - a quote that sits beside the argument proves nothing
            links = [step for step in vp.get("mechanism_chain") or [] if isinstance(step, Mapping)]
            cited = {_clean(e) for step in links for e in step.get("evidence_ids") or []}
            for key in ("hook_quote", "remedy_quote"):
                words = _norm_words(_clean(chain.get(key)))
                holders = {i for i, r in rows.items()
                           if words and words in _norm_words(r.get("text") or r.get("claim") or r.get("source_excerpt"))}
                if holders and not holders & cited:
                    problems.append("quote_not_load_bearing")
                    break
    try:
        probability = float(vp.get("forecast_probability"))
    except (TypeError, ValueError):
        probability = None
    if probability is None or not 0.0 < probability < 1.0:
        problems.append("no_forecast_probability")
    if view.get("earlier_theses") and not _clean(vp.get("prior_relation")):
        problems.append("no_prior_relation")
    return problems


def _bag_words(name: str) -> list[str]:
    stop = {"united", "states", "america", "state", "inc", "corp", "llc", "company", "the", "and", "for", "of",
            "ex", "rel", "attorney", "general", "federal", "trade", "commission", "court", "dist", "civil", "cases",
            "litigation", "re", "in", "v", "co", "prods", "grocery", "people"}
    return [w for w in re.findall(r"[a-z][a-z&-]{2,}", name.casefold()) if w not in stop][:4]


# ---------------------------------------------------------------- 2c. one analytic move per call (v13.31)
def best_earlier_draft(story: str, rows: Sequence[Mapping[str, Any]], min_score: int = 5,
                       min_similarity: float = 0.15) -> dict[str, Any] | None:
    """v13.44: the highest-scored reviewed draft ("review: N/10" in v7_outcome) close enough to this story."""
    import math
    from collections import Counter
    words = lambda t: Counter(w for w in re.findall(r"[a-z0-9]{4,}", _clean(t).casefold()))
    target = words(story)
    best = None
    for row in rows:
        m = re.match(r"review:\s*(\d+)/10", _clean(row.get("v7_outcome")))
        if not m or int(m.group(1)) < min_score:
            continue
        cand = words(row.get("insight"))
        dot = sum(v * cand.get(w, 0) for w, v in target.items())
        norm = math.sqrt(sum(v * v for v in target.values())) * math.sqrt(sum(v * v for v in cand.values()))
        sim = dot / norm if norm else 0.0
        if sim >= min_similarity and (best is None or (int(m.group(1)), sim) > (best["n"], best["sim"])):
            best = {"row": row, "n": int(m.group(1)), "score": m.group(1), "sim": sim}
    return best


def expert_examples(story: str, story_type: str = "", k: int = 2) -> list[dict[str, Any]]:
    """v13.44: the k published expert insights scored 8+ closest to the story (same story type first)."""
    import glob
    from services import par_check
    files = sorted(glob.glob(str(Path(__file__).resolve().parent.parent / "config" / "expert_ideas_*.json")))
    ideas: list[dict[str, Any]] = []
    for f in files:
        try:
            ideas += [i for i in json.loads(Path(f).read_text(encoding="utf-8")).get("ideas") or []
                      if isinstance(i, dict) and int(i.get("score") or 0) >= 8 and _clean(i.get("insight"))]
        except Exception:
            continue
    if not ideas:
        return []
    same = [i for i in ideas if _clean(i.get("story_type")) == _clean(story_type)] or ideas
    rows = [{"insight": _clean(i.get("insight")), "my_rating": "good", "_i": n} for n, i in enumerate(same)]
    picked = par_check.nearest_examples(story, rows, good=k, bad=0)
    return [same[r["_i"]] for r in picked]


SHARED_BLOCKS_MARK = "=== STORY EVIDENCE (the same for every move of this story) ==="
# v13.44: which evidence blocks each move starts from (its focus pack); a move not listed starts from the filings
FOCUS = {
    "first_ruling": ("SAME REMEDY ASKED ELSEWHERE", "PROCEDURE AND DOCTRINE", "STORY SO FAR"),
    "enforcer_base_rate": ("ENFORCER'S TRACK RECORD", "PAST CASES", "SAME REMEDY ASKED ELSEWHERE"),   # v13.53
    "structured_analogy": ("PAST CASES", "PRIOR CASES", "BASE RATES", "SAME REMEDY ASKED ELSEWHERE"),
    "parallel_divergence": ("PARALLEL CASES", "SAME REMEDY ASKED ELSEWHERE"),
    "mechanism_explainer": ("STATUTE", "STANDING OF THE LAW AND RULINGS", "FROM THE FILINGS"),
    "constraints": ("PROCEDURE AND DOCTRINE", "STANDING OF THE LAW AND RULINGS"),
    "clause_consequence": ("FROM THE FILINGS", "WORKED FINDINGS"),
    "gap_build": ("GAPS FOUND",), "gap_build_2": ("GAPS FOUND",),
    "change_vs_prior": ("EARLIER THESES", "STORY SO FAR"),
    "sizing": ("FACT TABLE", "BASE RATES"), "follow_the_money": ("FACT TABLE",),
}


def focus_line(move: str, view: Mapping[str, Any] | None = None) -> str:
    names = FOCUS.get(move.split(":", 1)[0].replace("_contrarian", ""), ("FROM THE FILINGS", "FROM THE PRIMARY DOCUMENTS"))
    return ("\nFOCUS: build this move from the evidence blocks headed " + ", ".join(names)
            + " below (other blocks are background); a move that only restates the headline is not wanted.")


def _as_of_day() -> str:
    """v13.50: "today" for durations in the prompt - the blind run's as-of date, so a replay never sees later days."""
    try:
        from services import blind_mode
        return (blind_mode.as_of() or "")[:10] if blind_mode.on() else ""
    except Exception:
        return ""


def obvious_block(view: Mapping[str, Any] | None) -> str:
    """v13.49 (research report of 24 Dec, plan step 3): the takes fresh models write from the bare news, shown to the
    writer as already said - before, they were only used to rank drafts AFTER writing, so the writer never saw the
    obvious take it had to beat (the 14 Dec 4/10 was the standard prior-restraint objection). Meincke, Mollick &
    Terwiesch (arXiv 2402.01727): listing then pushing past the first ideas brought LLM idea pools close to human
    diversity."""
    takes = [_clean(t) for t in (_mapping(view).get("obvious_takes") or []) if _clean(t)][:6]
    if not takes:
        return ""
    return ("WHAT ANY MODEL WRITES FROM THE BARE NEWS (already said - do not repeat; either contradict one with a fact "
            "from THIS story's records, or extend one with a step it misses):\n" + "\n".join(f"- {t[:300]}" for t in takes))


def move_instruction(view: Mapping[str, Any], move: str, fact_ids: Sequence[str] = ()) -> str:
    """The prompt for ONE analytic move (services/analytic_moves.py). States the purpose and the output, not the
    gate thresholds - code enforces those (both reports: rules shown to the generator get gamed)."""
    from services import analytic_moves
    claims = [c for c in (view or {}).get("claims") or [] if isinstance(c, Mapping)]
    listed = "\n".join(f"CONSENSUS[{n}] ({c.get('source')}, held by {c.get('independent_sources', 1)} source(s)): {c['claim']}"
                       for n, c in enumerate(claims, start=1))
    facts = (" Primary records (rules, filings, dockets): " + ", ".join(list(fact_ids)[:12]) + "." if fact_ids else "")
    examples = ""
    try:
        # v13.31 review (v13.30 report, step 2): the owner's own approved insights as a compact few-shot - the two
        # most similar to this story - instead of more instructions.
        from services import par_check
        story = " ".join([str((view or {}).get("labels") or "")] + [str(c.get("claim")) for c in claims])
        # v13.44 (owner, 14 Dec: "is each insight rated so the model knows what is good?"): the rated review set
        # (data/insight_review_90.csv: the owner's ratings, plus the reviewer's in its own column) now gives the writer one
        # REJECTED example with its reason beside the approved ones (contrast, not only imitation), and the
        # published expert insights scored 8+ (config/expert_ideas_*.json) show the bar itself.
        # v13.48 (bug check): a "draft" row or a reviewer row scored 5+ is not a rejected example. Before, the one
        # nearest "bad" row was picked first and THEN drafts were filtered out, so on the Texas story the 6/10 draft
        # was picked and dropped and the writer got no rejected example at all (REQUIREMENTS.md R12).
        from services import quality_rank
        all_rows = par_check.load_labels(include_reviewer=True)
        usable = [r for r in all_rows if par_check.is_pass_label(r.get("my_rating", ""))
                  or (_clean(r.get("my_rating")).casefold() != "draft"
                      and (quality_rank.rating_of(r) is None or quality_rank.rating_of(r) < quality_rank.show_floor()))]
        rated = par_check.nearest_examples(story, usable, good=2, bad=1)
        good = [r for r in rated if par_check.is_pass_label(r.get("my_rating", ""))]
        bad = [r for r in rated if not par_check.is_pass_label(r.get("my_rating", ""))]
        parts = []
        if good:
            parts.append("INSIGHTS THE OWNER APPROVED (the standard to meet; do not copy their facts):\n" + "\n".join(
                "- " + _clean(r.get("insight"))[:400] for r in good))
        if bad:
            parts.append("AN INSIGHT REJECTED IN REVIEW (do not write like this):\n" + "\n".join(
                f"- {_clean(r.get('insight'))[:300]} -> REJECTED: {_clean(r.get('my_rating'))}"
                + (f" ({_clean(r.get('v7_outcome'))[:160]})" if _clean(r.get("v7_outcome")).startswith("review:") else "")
                for r in bad))
        # v13.44 (owner, 14 Dec: the 23 Nov run had a 6/10 idea, the 14 Dec rerun showed 4-5): the best draft an
        # earlier run wrote on THIS story, with its review, so the writer starts from it instead of from nothing
        earlier = best_earlier_draft(story, par_check.load_labels(include_reviewer=True))
        if earlier:
            parts.append("BEST EARLIER DRAFT ON THIS STORY (" + earlier["score"] + "/10 in review; write a STRONGER one "
                         "- keep what works, fix what the review says, do not repeat it):\n- "
                         + _clean(earlier["row"].get("insight"))[:600] + "\n  REVIEW: "
                         + _clean(earlier["row"].get("v7_outcome"))[8:400])
        experts = expert_examples(story, (view or {}).get("story_type") or "")
        if experts:
            parts.append("PUBLISHED EXPERT INSIGHTS RATED 8 OR MORE (the bar; copy the kind of move, never the facts):\n"
                         + "\n".join(f"- {e['insight']} ({e.get('outlet')}, rated {e.get('score')})" for e in experts))
        examples = "\n\n".join(parts)
    except Exception:
        examples = ""
    # v13.44 (insight report of 14 Dec, mechanism 7; and cost): the evidence blocks below are the same for every move
    # of a story, so they go after SHARED_BLOCKS_MARK - the writer moves them into the cached shared start of the
    # prompt (agents/strategic_inference_agent._lens_syntheses), and only the move's own part follows its TASK. Each
    # move is told which blocks to START from (its focus pack), so the four calls reason from different evidence.
    head = analytic_moves.instruction(move) + focus_line(move, view)
    angle = random_constraint(move + "|" + _clean((view or {}).get("labels"))) if (random_constraint("x")
                                                                                   and analyst_checks_on()) else ""
    if angle:
        head += "\n" + angle
    blocks = [examples,
              ("WHAT INFORMED READERS ALREADY BELIEVE (do not restate it):\n" + listed) if listed else "",
              obvious_block(view),                                  # v13.49: what any model writes from the news
              analytic_moves.earlier_block((view or {}).get("earlier_theses") or []),
              reader_block(),                                       # v13.34: one reader, one decision
              _clean_block((view or {}).get("filings_block")),     # v13.33: the court documents themselves
              _clean_block((view or {}).get("primary_block")),     # v13.39: each story type's primary document
              _clean_block((view or {}).get("precedent_block")),   # v13.39: prior cases of the same type
              _clean_block((view or {}).get("source_caveat_block")),   # v13.39.1: interested or second-hand sources
              _clean_block((view or {}).get("gaps_block")),        # v13.41: consensus vs record, by probe
              _clean_block((view or {}).get("findings_block")),    # v13.34: one reasoning step per clause
              _clean_block((view or {}).get("procedure_block")),   # v13.33: who decides, by what test
              _clean_block((view or {}).get("statute_block")),     # v13.34: what the statutes say
              _clean_block((view or {}).get("parallel_block")),    # v13.34: parallel cases side by side
              _clean_block((view or {}).get("actor_block")),       # v13.34: who is acting and why
              _clean_block((view or {}).get("authority_block")),    # v13.44: standing of the law and rulings
              _clean_block((view or {}).get("unverified_block")),  # v13.37.3: unopened pages, context only
              _clean_block((view or {}).get("timeline_block")),   # v13.32.2: story so far
              _clean_block((view or {}).get("fact_table_block")),
              # v13.53 (run of 25 Dec: no draft used the enforcer's record, placed 21st of 26 blocks): the base-rate
              # material goes LAST, next to the task - models use what is at the start or end of a long prompt and
              # miss the middle (Liu et al., "Lost in the Middle", TACL 2024)
              analytic_moves.cases_block((view or {}).get("cases") or [], _as_of_day()),
              _clean_block((view or {}).get("base_rate_block")),   # v13.42: base rates and durations
              _clean_block((view or {}).get("remedy_block")),       # v13.44: same remedy asked elsewhere
              _clean_block((view or {}).get("enforcer_block"))]     # v13.50: how this enforcer's cases ended
    return (head + "\n\n" + SHARED_BLOCKS_MARK + "\n" + "\n\n".join(b for b in blocks if b)
            + "\n\nGOAL: one insight a demanding editor of a paid analysis publication would run - something these "
              "records support but no source states." + facts
            + " FORECAST: a yes/no question with a date from the records' own calendar (a hearing, a comment "
              "deadline, an effective date, a filing due date) or an outcome, " + _window_text() + ", resolvable "
              "from a named public source, that would come out differently if the rival explanation were true."
            + base_rate_line(view)
            + (VARIANT_PERCEPTION_RULES if listed else VARIANT_PERCEPTION_RULES_NO_CONSENSUS)
            + (" If you use a PAST CASE, put its case ID in variant_perception.case_id and how it differs in "
               "variant_perception.disanalogy; start the forecast's probability from the outcome of the most similar "
               "case (Green & Armstrong: the mechanical rule beat experts' overrides, 45% vs 25%)."
               if (view or {}).get("cases") else "")
            + ((ANALOGY_RULES if len((view or {}).get("cases") or []) >= 2 else "")
               + (LEGAL_RULES + LEGAL_FORECAST_RULES if is_legal_story(view) else "") + FORECAST_RULES
               if analyst_checks_on() else "")   # v13.44: the move's random angle is in its own part (head)
            + (" Put extends / corrects / contradicts and the earlier thesis in variant_perception.prior_relation."
               if (view or {}).get("earlier_theses") else ""))


# ---------------------------------------------------------------- 3. structure gate
def _deadline(candidate: Mapping[str, Any]) -> datetime | None:
    contract = _mapping(candidate.get("forecast_contract")) or _mapping(
        _mapping(candidate.get("metadata")).get("forecast_contract"))
    raw = _clean(contract.get("deadline"))
    if not raw:
        return None
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        match = re.match(r"(\d{4}-\d{2}-\d{2})", raw)
        if not match:
            return None
        value = datetime.fromisoformat(match.group(1))
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _window_text() -> str:
    """v13.42.9: the writer was told 'an outcome within a year' (and never given the date) while the checks accept
    7 to MAX_HORIZON_DAYS days from today - so many first drafts failed the window and needed a repair call."""
    from services import blind_mode
    from datetime import timedelta
    now = blind_mode.now()
    # v13.43 (14 Dec stage test: 2 of 7 drafts still set a deadline 364 days out): the exact first and last dates
    return (f"due {MIN_HORIZON_DAYS} to {MAX_HORIZON_DAYS} days after TODAY ({now.strftime('%Y-%m-%d')}), i.e. "
            f"between {(now + timedelta(days=MIN_HORIZON_DAYS)).strftime('%Y-%m-%d')} and "
            f"{(now + timedelta(days=MAX_HORIZON_DAYS)).strftime('%Y-%m-%d')}, not later")


def structure_problems(candidate: Mapping[str, Any], today: datetime | None = None) -> list[str]:
    """Reasons a candidate is not a variant view a reader can check. Empty list: it passes."""
    if today is None:
        from services import blind_mode   # v13.42.9: the as-of date in a blind run
        today = blind_mode.now()
    text = _clean(candidate.get("insight") or candidate.get("text") or candidate.get("conclusion"))
    problems: list[str] = []
    if not _NUMBER.search(text):
        problems.append("no_number")
    holder = _clean(_mapping(candidate.get("leverage_analysis")).get("holder"))
    if not holder and not re.search(r"\b[A-Z][a-zA-Z&.-]+(?:\s[A-Z][a-zA-Z&.-]+)*\b", text[1:]):
        problems.append("no_named_actor")
    deadline = _deadline(candidate)
    contract = _mapping(candidate.get("forecast_contract")) or _mapping(
        _mapping(candidate.get("metadata")).get("forecast_contract"))
    if deadline is None or not _clean(contract.get("question")):
        problems.append("no_dated_call")
    else:
        days = (deadline - today).days
        if days < MIN_HORIZON_DAYS or days > MAX_HORIZON_DAYS:
            problems.append(f"call_horizon_{days}_days")
    return problems


# v13.28.3: in the 22 Nov test all four top candidates forecast "OpenAI will file a motion to dismiss / demurrer"
# - steps a defendant takes in nearly every lawsuit, so the call is right whatever the insight says.
_ROUTINE_CALL = re.compile(
    # v13.42.8 (check of the 23 Nov insights): the kept Texas insight forecast "OpenAI will move to enjoin or strike
    # the demand" - contesting a remedy the other side asks for is as routine as moving to dismiss
    r"\b(motion to dismiss|motion to strike|move to (?:dismiss|strike)|seek to (?:dismiss|strike)|"
    r"demurrer|responsive pleading|file (?:an? )?(?:answer|response|appeal)|"
    r"respond to the (?:lawsuit|complaint|suit)|answer the (?:lawsuit|complaint)|notice of appeal|"
    # v13.42.13: removing a state case to federal court is a routine defence step (OpenAI did it in Florida)
    # v13.42.14: a court fixing a date is not an uncertain call
    r"(?:set|sets|schedule|schedules)\s+(?:a\s+|an\s+|the\s+)?(?:new\s+)?(?:hearing|oral argument|trial date|trial|"
    r"status conference|scheduling conference|briefing schedule)|"
    r"notice of removal|seek removal|remove (?:the (?:case|suit|lawsuit) )?to federal court|removal to federal court|"
    r"will (?:appeal|deny|contest|challenge) (?:the|this) (?:lawsuit|ruling|allegations|claims))\b", re.I)
_FIGURE = re.compile(r"\$?\d[\d,]*(?:\.\d+)?(?:\s?(?:billion|million|trillion|bn|m|%|percent))?", re.I)
# v13.29.2: a day of the month is part of a date, not a figure. On 22 Nov two Texas drafts were held back
# only by "number_not_in_chain:15," - the 15 of "January 15, 2027" in their forecast sentence.
_MONTH_WORD = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_DATE = re.compile(r"\b" + _MONTH_WORD + r"\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?\b|\b\d{1,2}(?:st|nd|rd|th)?\s+"
                   + _MONTH_WORD + r"(?:,?\s+\d{4})?\b|\b\d{4}-\d{2}-\d{2}\b", re.I)


def _figures(text: str) -> list[str]:
    """Figures in the text that are not part of a date (and without a trailing comma)."""
    dates = [m.span() for m in _DATE.finditer(text)]
    out = []
    for match in _FIGURE.finditer(text):
        start, end = match.span()
        if any(start < d_end and end > d_start for d_start, d_end in dates):
            continue
        figure = match.group(0).strip().rstrip(",")
        if figure:
            out.append(figure)
    return out


# v13.31 (analyst report, forecast gate): "reject ... scheduled docket events and statutory deadlines" - whether
# a scheduled hearing is held, a comment period closes or a rule takes effect on its own date is not a forecast.
_SCHEDULED = re.compile(r"\b(hearing|oral argument|conference|comment period|effective date|deadline|trial date)\b.*\b("
                        r"(?:be |is |was )?held|take[s]? place|occur|close[sd]?|take[s]? effect|pass(?:es)?|expire[sd]?)\b|"
                        r"\b(take[s]? effect|go(?:es)? into effect)\b.*\b(as scheduled|on schedule|on its effective date)\b", re.I)


# v13.42.9 (review of v13.42.8): FILING a motion is routine, a court RULING on it is not. "Will the court grant
# OpenAI's motion to dismiss by March 2027?" is an uncertain, decision-relevant call - the kind experts make - but it
# matched the routine pattern ("motion to dismiss") and was marked routine_call since v13.28.3.
_RULING_CALL = re.compile(
    r"\b(court|judge|panel|tribunal|justices?|magistrate)\b[^.?]*\b(grant|grants|granted|deny|denies|denied|rule|rules|"
    r"ruling|sustain|sustains|overrule|overrules|decide|decides|remand|remands|(?<!to )dismiss|(?<!to )dismisses)\b"
    r"|\b(?:be|is|are|being|get|gets)\s+(?:granted|denied|sustained|overruled|dismissed|struck)\b", re.I)


# v13.42.11 (bug check): "Will OpenAI file a motion to dismiss before the court rules on the injunction?" names a
# court ruling, so _RULING_CALL let it through - but what it forecasts is the filing. A question whose own verb is
# filing or moving stays routine whatever else it mentions.
_FILING_ACT = re.compile(r"\b(?:will|would)\s+[A-Z]?[\w.&' -]{0,60}?\b(?:file|files|move|moves|seek|seeks)\b[^.?]{0,40}"
                         r"\b(?:motion|demurrer|answer|appeal|to dismiss|to strike)\b", re.I)


def call_problems(candidate: Mapping[str, Any]) -> list[str]:
    contract = _mapping(candidate.get("forecast_contract")) or _mapping(
        _mapping(candidate.get("metadata")).get("forecast_contract"))
    question = _clean(contract.get("question"))
    if _ROUTINE_CALL.search(question) and (_FILING_ACT.search(question) or not _RULING_CALL.search(question)):
        return ["routine_call"]
    return ["forecast_scheduled_event"] if _SCHEDULED.search(question) else []


def resolution_problems(candidate: Mapping[str, Any]) -> list[str]:
    """v13.44 (insight report of 14 Dec, mechanisms 6 and 8): a forecast nobody can settle is not a forecast."""
    if os.getenv("EVENT_INTELLIGENCE_RESOLUTION_CHECK", "1").strip().casefold() in {"0", "false", "no"}:
        return []
    contract = _mapping(candidate.get("forecast_contract")) or _mapping(
        _mapping(candidate.get("metadata")).get("forecast_contract"))
    return ["no_resolution_source"] if _clean(contract.get("question")) and not _clean(
        contract.get("resolution_criteria")) else []


def number_problems(candidate: Mapping[str, Any], records: Sequence[Any]) -> list[str]:
    """v13.28.3: a figure in the insight that only a record about ANOTHER story contains. On 22 Nov both Texas
    winners carried "$121.4 billion" of quarterly AI infrastructure spending - a run-wide context record - to
    satisfy the number rule. A figure in one of the story's own reports, or in a context record that shares
    distinctive words with the story, is fine; a figure in no record is left to the claim check."""
    from services import primary_data
    rows = [_mapping(r) for r in records or [] if isinstance(r, Mapping)]
    story = [r for r in rows if _clean(r.get("event_id"))]
    if not story:
        return []
    story_text = " ".join(_clean(r.get("text") or r.get("claim")) for r in story)
    corpus = [_clean(r.get("text") or r.get("claim")) for r in rows]
    problems = []
    text = _clean(candidate.get("insight") or candidate.get("text"))
    for figure in _figures(text):
        digits = re.sub(r"[^\d.]", "", figure).strip(".")
        if len(digits.replace(".", "")) < 2 or (len(digits) == 4 and digits.startswith(("19", "20"))):
            continue   # single digits and years are not the figures this rule is about
        holders = [r for r in rows if digits and digits in re.sub(r"[^\d.]", " ", _clean(r.get("text") or r.get("claim"))).split()]
        if not holders or any(_clean(r.get("event_id")) for r in holders):
            continue
        kept, _ = primary_data.relevant([{"text": _clean(r.get("text") or r.get("claim"))} for r in holders],
                                        story_text, corpus)
        if not kept:
            problems.append("number_off_story:" + figure)
    return list(dict.fromkeys(problems))[:2]


# ---------------------------------------------------------------- 3f. variant perception, checked by code (P1, P4)
def _vp(candidate: Mapping[str, Any]) -> Mapping[str, Any]:
    return _mapping(candidate.get("variant_perception")) or _mapping(
        _mapping(candidate.get("metadata")).get("variant_perception"))


def _norm_words(text: Any) -> str:
    return " ".join("".join(c.casefold() if c.isalnum() else " " for c in _clean(text)).split())


def _computed_figures(view: Mapping[str, Any]) -> dict[str, set[str]]:
    try:
        from services import fact_table
        return fact_table.figures(_mapping(view).get("computed_facts") or [])
    except Exception:
        return {}


def perception_problems(candidate: Mapping[str, Any], view: Mapping[str, Any], records: Sequence[Any]) -> list[str]:
    """v13.29 (research report of 22 Nov, P1 and P4). Empty list: the variant perception holds together.
    * the consensus is QUOTED (string match against the consensus map; a paraphrase invites a straw man);
    * the overlooked fact is an evidence ID of this story that no consensus source cites;
    * a mechanism chain of at least two cited links carries the overlooked fact and the named actor;
    * a rival hypothesis and a load-bearing assumption are stated (ICD 203);
    * every figure in the insight comes from a record the chain cites (the number carries the argument)."""
    from services import primary_data
    vp = _vp(candidate)
    if not vp:
        return ["no_variant_perception"]
    rows = {_clean(_mapping(r).get("evidence_id")): _mapping(r) for r in records or [] if isinstance(r, Mapping)}
    problems: list[str] = []
    claims = [c for c in _mapping(view).get("claims") or [] if isinstance(c, Mapping)]
    quote = _norm_words(vp.get("consensus_quote"))
    if claims and (len(quote.split()) < 5 or not any(quote in _norm_words(c.get("claim")) for c in claims)):
        problems.append("consensus_not_quoted")
    fact_id = _clean(vp.get("overlooked_evidence_id"))
    fact = rows.get(fact_id)
    consensus_sources = {_clean(c.get("source")) for c in claims}
    story = [r for r in rows.values() if _clean(r.get("event_id"))]
    story_text = " ".join(_clean(r.get("text") or r.get("claim")) for r in story)
    if not fact:
        problems.append("overlooked_fact_missing")
    elif fact_id in consensus_sources:
        problems.append("overlooked_fact_used_by_consensus")
    elif not _clean(fact.get("event_id")) and story_text and not primary_data.relevant(
            [{"text": _clean(fact.get("text") or fact.get("claim"))}], story_text,
            [_clean(r.get("text")) for r in rows.values()])[0]:
        problems.append("overlooked_fact_off_story")
    chain = [step for step in vp.get("mechanism_chain") or [] if isinstance(step, Mapping)]
    cited_links = [step for step in chain if any(_clean(e) in rows for e in step.get("evidence_ids") or [])]
    if len(cited_links) < 2:
        problems.append("mechanism_chain_too_short")
    chain_ids = {_clean(e) for step in chain for e in step.get("evidence_ids") or []}
    chain_text = " ".join(_clean(step.get("step")) for step in chain).casefold()
    if fact and fact_id not in chain_ids:
        problems.append("overlooked_fact_not_in_chain")
    holder = _clean(_mapping(candidate.get("leverage_analysis")).get("holder") or _mapping(
        _mapping(candidate.get("metadata")).get("leverage_analysis")).get("holder"))
    if holder and holder.casefold().split()[0] not in chain_text:
        problems.append("actor_not_in_chain")
    # v13.31: every step quotes its record, and consecutive steps are connected by a record (anti-stitching).
    from services import link_check
    problems += link_check.problems(chain, list(rows.values()))
    case_id = _clean(vp.get("case_id"))
    if case_id and _mapping(view).get("cases") is not None and case_id not in {
            _clean(_mapping(c).get("case_id")) for c in _mapping(view).get("cases") or []}:
        problems.append("case_not_in_library")
    if case_id and not _clean(vp.get("disanalogy")):
        problems.append("no_disanalogy")   # analyst report: an analogy states where it differs
    if not _clean(vp.get("rival_hypothesis")):
        problems.append("no_rival_hypothesis")
    if not _clean(vp.get("load_bearing_assumption")):
        problems.append("no_load_bearing_assumption")
    text = _clean(candidate.get("insight") or candidate.get("text"))
    cited_text = " ".join(_clean(rows[e].get("text") or rows[e].get("claim")) for e in chain_ids if e in rows)
    for figure in _figures(text):
        digits = re.sub(r"[^\d.]", "", figure).strip(".")
        if len(digits.replace(".", "")) < 2 or (len(digits) == 4 and digits.startswith(("19", "20"))):
            continue
        computed = _computed_figures(view).get(digits, set())
        if computed and (computed & chain_ids or not chain_ids):
            continue   # v13.30: a figure computed by code from records the chain cites (services/fact_table.py)
        if digits not in re.sub(r"[^\d.]", " ", cited_text).split() and digits not in chain_text:
            problems.append("number_not_in_chain:" + figure)
            break
    return problems


# ---------------------------------------------------------------- 3g. forecast diagnosticity (P2)
# v13.29 (research report of 22 Nov, P2): a forecast is worth making only if it is genuinely uncertain (an
# outside-view probability between 20% and 80%) and DIAGNOSTIC - much more likely if the thesis is right
# than if it is wrong (gap >= 0.25). That is the Bayesian core of ACH and of ICD 203's indicators, without
# the matrix ritual that failed in the human experiments (Dhami, Belton & Mandel 2019). "OpenAI files a
# demurrer" is about 0.95 either way, so it fails without a hand-written list.
OUTSIDE_VIEW_RANGE = (0.15, 0.85)   # v13.31: analyst report - a base rate between 15% and 85%
MIN_DIAGNOSTIC_GAP = 0.25


def diagnosticity_prompt(candidate: Mapping[str, Any], outside_text: str = "") -> str:
    from services import base_rates
    contract = _mapping(candidate.get("forecast_contract")) or _mapping(
        _mapping(candidate.get("metadata")).get("forecast_contract"))
    return ("You are a forecaster. Give three probabilities for the FORECAST.\n"
            "1. p_outside_view: from base rates of comparable events only, ignoring the THESIS; start from what "
            "happens if nobody acts before the deadline (most such questions resolve NO).\n"
            "2. p_if_thesis_true: if the THESIS is right.\n3. p_if_thesis_false: if the THESIS is wrong.\n"
            + base_rates.prompt_block()
            + ("\nCASE LIBRARY OUTSIDE VIEW (computed from recorded outcomes; start p_outside_view here): "
               + _clean(outside_text) if _clean(outside_text) else "")
            + "\n\nTHESIS: " + _clean(candidate.get("insight") or candidate.get("text"))[:900]
            + "\nFORECAST: " + _clean(contract.get("question"))[:300] + " (by " + _clean(contract.get("deadline"))[:10]
            + ")\n\nReturn JSON {\"p_outside_view\":0.0,\"p_if_thesis_true\":0.0,\"p_if_thesis_false\":0.0,"
              "\"reference_class\":\"which class you used\"}.")


def diagnosticity(candidate: Mapping[str, Any], asks: Sequence[Callable[[str], Any]],
                   outside_text: str = "") -> dict[str, Any]:
    """Median over the judges that answer. {"checked", "problems", "outside", "gap", "answers"}."""
    import statistics
    answers = []
    for ask in asks:
        try:
            data = _parse(ask(diagnosticity_prompt(candidate, outside_text)))
            row = {k: float(data[k]) for k in ("p_outside_view", "p_if_thesis_true", "p_if_thesis_false")}
        except Exception:
            continue
        if all(0.0 <= v <= 1.0 for v in row.values()):
            answers.append(dict(row, reference_class=_clean(data.get("reference_class"))[:120]))
    if not answers:
        return {"checked": False, "problems": [], "answers": []}
    outside = statistics.median(a["p_outside_view"] for a in answers)
    gap = statistics.median(a["p_if_thesis_true"] - a["p_if_thesis_false"] for a in answers)
    problems = []
    if not OUTSIDE_VIEW_RANGE[0] <= outside <= OUTSIDE_VIEW_RANGE[1]:
        problems.append("forecast_not_uncertain")
    if gap < MIN_DIAGNOSTIC_GAP:
        problems.append("forecast_not_diagnostic")
    return {"checked": True, "problems": problems, "outside": round(outside, 2), "gap": round(gap, 2),
            "answers": answers}


# ---------------------------------------------------------------- 3h. load-bearing number (P4)
def ablation_prompt(candidate: Mapping[str, Any]) -> str:
    return ("Remove every number and date from this insight. Does its conclusion still follow just as well "
            "without them? If yes, the numbers were decoration.\nINSIGHT: "
            + _clean(candidate.get("insight") or candidate.get("text"))[:1200]
            + '\nReturn JSON {"still_follows": true|false, "why": "one sentence"}.')


def number_is_decorative(candidate: Mapping[str, Any], ask: Callable[[str], Any]) -> bool | None:
    if not _figures(_clean(candidate.get("insight") or candidate.get("text"))):
        return None
    try:
        value = _parse(ask(ablation_prompt(candidate))).get("still_follows")
    except Exception:
        return None
    return value if isinstance(value, bool) else None


# ---------------------------------------------------------------- 3i. contradiction pass (v13.31)
# Analyst report: novel claims were contradicted by the source 9.4-28.6% of the time in AnalysisBank's human
# audit, against 4.7-15.3% for all claims - every novel claim needs a verification pass. A yes/no check.
def contradiction_prompt(candidate: Mapping[str, Any], evidence_lines: Sequence[str]) -> str:
    # v13.32: the records (shared by every candidate of a story) before the insight, so Groq's prefix cache
    # can reuse them - cached tokens do not count toward the free plan's limits.
    return ("Do these source records CONTRADICT any statement in the insight? Contradict means a record says the "
            "opposite or gives a different fact (date, number, party, outcome); missing support is NOT a "
            "contradiction. Return JSON {\"contradicted\": true|false, \"statement\": \"\", \"evidence_id\": \"\", "
            "\"record_says\": \"\"}.\n\nRECORDS:\n" + "\n".join(list(evidence_lines)[:30])
            + "\n\nINSIGHT: " + _clean(candidate.get("insight") or candidate.get("text"))[:1500])


def contradiction(candidate: Mapping[str, Any], evidence_lines: Sequence[str], ask: Callable[[str], Any]) -> dict[str, Any]:
    try:
        data = _parse(ask(contradiction_prompt(candidate, evidence_lines)))
    except Exception as error:
        return {"checked": False, "error": type(error).__name__}
    if not isinstance(data.get("contradicted"), bool):
        return {"checked": False, "error": "bad_answer"}
    return {"checked": True, "contradicted": data["contradicted"] and bool(_clean(data.get("evidence_id"))),
            "statement": _clean(data.get("statement"))[:300], "evidence_id": _clean(data.get("evidence_id"))[:60],
            "record_says": _clean(data.get("record_says"))[:300]}


# ---------------------------------------------------------------- 3j. thesis length in code (v13.31)
# The v13.30 report: length limits fail in the prompt (gpt-4-turbo violated them 44-49% of the time, Yuan et al.;
# only 7 of 26 models met word counts in LIFEBench) and self-counting rewrites fail the same way - your 28-36
# word theses survived rewrites. So: a short call on the thesis sentence ALONE, then code counts.
def thesis_of(text: str) -> str:
    first = re.split(r"(?<=[.!?])\s+", _clean(text), maxsplit=1)
    return first[0] if first else ""


def shorten_prompt(sentence: str, limit: int) -> str:
    return (f"Rewrite this sentence in at most {limit - 3} words. Keep every name, number and date; drop "
            f"adjectives and clauses that add no fact. Return JSON {{\"sentence\": \"...\"}}.\nSENTENCE: {sentence}")


# v13.40: problems a second, focused repair can fix without changing what the insight says (the 23 Nov run dropped
# candidates for a long first sentence, an unknown case reference or a forecast window - mechanical, not the idea).
MECHANICAL_PROBLEMS = ("thesis_", "call_horizon_", "routine_call", "forecast_scheduled_event", "no_disanalogy",
                       "consensus_not_quoted", "actor_not_in_chain", "no_number", "date_not_in_primary",
                       "section_not_in_primary", "eccn_not_in_rule", "number_not_in_", "percent_not_in_filing",
                       "price_not_in_snapshot", "benchmark_not_in_primary", "note_heading_missing", "arithmetic_wrong",
                       "entity_not_on_list", "jargon:",   # v13.41.2: a banned phrase is replaced, not fatal
                       # v13.42.8 (check of the 23 Nov insights): the best idea of that run - a pre-release approval
                       # demand threatens release schedules more than the damages - rested on a fact the coverage
                       # also reported. The rule stays (the insight must rest on a record the consensus lacks), but
                       # with filings, procedure rules, base rates and computed facts now in every story, a second
                       # focused repair can usually re-anchor it instead of losing the idea.
                       "overlooked_fact_used_by_consensus",
                       # v13.42.9: the stage contract's own deadline and citation checks were not repairable, so a
                       # deadline 181+ days out was fixed by the variant repair but still killed by the contract
                       "deadline_beyond_horizon", "cites_unknown_record", "probability_out_of_range",
                       # v13.43.1 (14 Dec stage test: the best Texas draft was dropped with a missing probability and
                       # quotes not found in the records after ONE repair): a missing part is added, and a quote is
                       # replaced by the record's exact words, in the second focused repair. The repaired draft is
                       # checked again in full, so a quote no record contains still cannot pass.
                       "no_forecast_probability", "no_dated_call", "no_named_actor", "no_rival_hypothesis",
                       "no_load_bearing_assumption", "no_prior_relation", "legal_chain_incomplete",
                       "legal_quote_not_in_source", "mechanism_chain_too_short",
                       "authority_status_not_stated", "quote_not_load_bearing", "no_resolution_source")   # v13.44


def only_mechanical(problems: Sequence[str]) -> bool:
    return bool(problems) and all(any(_clean(p).startswith(m) for m in MECHANICAL_PROBLEMS) for p in problems)


def drop_unknown_case(candidate: Mapping[str, Any], view: Mapping[str, Any] | None) -> dict[str, Any]:
    """v13.40: a past case the library does not hold is removed (with its disanalogy) instead of dropping the
    insight; the analogy was decoration the library cannot back, the rest of the insight still stands."""
    known = {_clean(_mapping(c).get("case_id")) for c in _mapping(view).get("cases") or []}
    out = dict(candidate)
    for holder in ("variant_perception",):
        vp = dict(_mapping(out.get(holder)))
        if vp and _clean(vp.get("case_id")) and _clean(vp.get("case_id")) not in known:
            vp.pop("case_id", None)
            vp.pop("disanalogy", None)
            out[holder] = vp
    meta = dict(_mapping(out.get("metadata")))
    vp = dict(_mapping(meta.get("variant_perception")))
    if vp and _clean(vp.get("case_id")) and _clean(vp.get("case_id")) not in known:
        vp.pop("case_id", None)
        vp.pop("disanalogy", None)
        meta["variant_perception"] = vp
        meta["case_removed"] = "case not in the library"
        out["metadata"] = meta
    return out


def apply_short_thesis(candidate: Mapping[str, Any], answer: Any, limit: int) -> dict[str, Any] | None:
    sentence = _clean(_parse(answer).get("sentence"))
    if not sentence or len(sentence.split()) > limit:
        return None
    text = _clean(candidate.get("insight") or candidate.get("text"))
    rest = text[len(thesis_of(text)):].strip()
    out = dict(candidate)
    out["insight"] = (sentence + " " + rest).strip()
    return out


# ---------------------------------------------------------------- 2b. structured analogies (stage C)
# v13.27 (research report of 22 Nov, stage C): Green & Armstrong (International Journal of Forecasting,
# 2007) - structured analogies beat unaided experts (46% vs 32% accuracy; 60% with two or more analogies)
# when each analogy's similarity is RATED and the forecast is derived MECHANICALLY from the ratings, not
# from the analyst's favourite case. The outside model rates each past case 0-10 on mechanism and says
# whether the comparable outcome followed; the base rate is the similarity-weighted share, computed here.
def analogue_prompt(labels: Sequence[str], cases: Sequence[Mapping[str, Any]]) -> str:
    lines = [f"[{c['case_id']}] ({c.get('year') or '?'}) {c['text']}" + (f" Outcome: {c['outcome']}" if c.get("outcome") else "")
             for c in cases]
    return ("CURRENT STORY: " + " | ".join(labels) + "\n\nPAST CASES:\n" + "\n".join(lines)
            + "\n\nFor each past case rate how similar its MECHANISM is to the current story (0 = unrelated, "
              "10 = same actors' roles, same lever, same harm pathway; sector and company names do not matter) and say "
              "whether the outcome a reader would expect for the current story ACTUALLY FOLLOWED in that past case "
              "(yes, no, or unknown if the case text does not say). Return JSON {\"cases\":[{\"case_id\":\"\","
              "\"similarity\":0,\"outcome_followed\":\"yes|no|unknown\",\"expected_outcome\":\"short\"}]}.")


def analogue_cases(records: Sequence[Mapping[str, Any]], limit: int = 6) -> list[dict[str, Any]]:
    out = []
    for record in records or []:
        case = _mapping(record.get("historical_case"))
        if not case:
            continue
        text = _clean(record.get("text") or record.get("source_excerpt"))[:260]
        if text:
            out.append({"case_id": _clean(record.get("evidence_id")), "text": text,
                        "year": _clean(case.get("year") or case.get("date"))[:10],
                        "outcome": _clean(case.get("outcome") or case.get("outcome_quote"))[:200]})
    return out[:limit]


def base_rate(rated: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Similarity-weighted share of comparable cases in which the outcome followed (unknowns excluded)."""
    rated = [r for r in rated or [] if isinstance(r, Mapping)]
    usable = [r for r in rated if isinstance(r.get("similarity"), (int, float)) and r.get("outcome_followed") in {"yes", "no"}]
    weight = sum(float(r["similarity"]) for r in usable)
    if not usable or weight <= 0:
        return {"cases_rated": len(rated), "cases_used": 0, "rate": None,
                "text": "no rated past case with a known outcome"}
    rate = sum(float(r["similarity"]) for r in usable if r["outcome_followed"] == "yes") / weight
    strength = "weak (fewer than 3 cases)" if len(usable) < 3 else "usable"
    return {"cases_rated": len(rated), "cases_used": len(usable), "rate": round(rate, 2),
            "text": (f"in {len(usable)} rated past case(s), similarity-weighted, the expected outcome followed "
                     f"{round(rate * 100)}% of the time - {strength}")}


def rate_analogues(labels: Sequence[str], cases: Sequence[Mapping[str, Any]], ask: Callable[[str], Any]) -> dict[str, Any]:
    if not cases:
        return base_rate([])
    try:
        data = _parse(ask(analogue_prompt(labels, cases)))
    except Exception as error:
        return dict(base_rate([]), error=type(error).__name__)
    known = {c["case_id"] for c in cases}
    rated = []
    for row in data.get("cases") or []:
        if not isinstance(row, Mapping) or _clean(row.get("case_id")) not in known:
            continue
        try:
            similarity = max(0.0, min(10.0, float(row.get("similarity"))))
        except (TypeError, ValueError):
            continue
        followed = _clean(row.get("outcome_followed")).casefold()
        rated.append({"case_id": _clean(row.get("case_id")), "similarity": similarity,
                      "outcome_followed": followed if followed in {"yes", "no"} else "unknown",
                      "expected_outcome": _clean(row.get("expected_outcome"))[:160]})
    return dict(base_rate(rated), rated=rated)


# ---------------------------------------------------------------- 3a. evidence first
def evidence_problems(candidate: Mapping[str, Any]) -> list[str]:
    """Every premise must cite a record AND its quote must have been found in an evidence record
    (quote_first's check, recorded in the premise notes as quote_check=cited|elsewhere). A premise with
    no citation, a quote found nowhere, or one too common to attribute fails. No model call."""
    premises = [p for p in candidate.get("premises") or [] if isinstance(p, Mapping)]
    if not premises:
        return ["no_premises"]
    problems = []
    for number, premise in enumerate(premises, start=1):
        if not [e for e in premise.get("evidence_ids") or [] if _clean(e)]:
            problems.append(f"premise_{number}_uncited")
            continue
        notes = _clean(premise.get("notes"))
        match = re.search(r"quote_check=(\w+)", notes)
        status = match.group(1) if match else ""
        if status not in {"cited", "elsewhere"}:
            problems.append(f"premise_{number}_quote_{status or 'missing'}")
    return problems


# ---------------------------------------------------------------- 3b. plain language
# Coined phrases from the user's own labelled insights (data/insight_review_90.csv) and the research
# report's examples; a thesis that leans on them reads as jargon, not substance.
JARGON = ("structural asymmetry", "structural incentive asymmetry", "incentive asymmetry", "blind spot",
          "telemetry blind spot", "paradigm", "inflection point", "tectonic", "seismic shift", "structural shift",
          "new normal", "arms race", "double-edged", "moat", "flywheel", "convergence of", "nexus")
THESIS_MAX_WORDS = 25   # v13.29: research report of 22 Nov, P1 (was 35)


def plain_language_problems(candidate: Mapping[str, Any]) -> list[str]:
    text = _clean(candidate.get("insight") or candidate.get("text"))
    thesis = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0] if text else ""
    problems = []
    if len(thesis.split()) > THESIS_MAX_WORDS:
        problems.append(f"thesis_{len(thesis.split())}_words")
    lowered = text.casefold()
    used = [j for j in JARGON if j in lowered]
    if used:
        problems.append("jargon:" + ",".join(used[:3]))
    return problems


# ---------------------------------------------------------------- 3c. novelty against the consensus
def novelty_prompt(candidate: str, view: Mapping[str, Any]) -> str:
    claims = "\n".join(f"CONSENSUS[{n}]: {c.get('claim')}" for n, c in enumerate(view.get("claims") or [], start=1)) \
        or f"CONSENSUS[1]: {_clean(view.get('consensus'))}"
    return ("Does the CANDIDATE say anything that the CONSENSUS claims do not already say or directly imply?\n"
            + claims + "\n\nCANDIDATE: " + _clean(candidate)[:1200]
            + '\n\nReturn JSON {"new":true|false,"overlap_quote":"the consensus words it repeats, or empty",'
              '"what_is_new":"one sentence, or empty"}.')


def novelty(candidate: str, view: Mapping[str, Any], ask: Callable[[str], Any]) -> dict[str, Any]:
    if not view.get("claims") and not _clean(view.get("consensus")):
        return {"new": True, "checked": False}
    try:
        data = _parse(ask(novelty_prompt(candidate, view)))
    except Exception as error:
        return {"new": True, "checked": False, "error": type(error).__name__}
    if not isinstance(data.get("new"), bool):
        return {"new": True, "checked": False, "error": "bad_answer"}
    return {"new": data["new"], "checked": True, "overlap": _clean(data.get("overlap_quote"))[:200],
            "what_is_new": _clean(data.get("what_is_new"))[:200]}


# ---------------------------------------------------------------- 3d. pre-mortem
def premortem_prompt(candidate: Mapping[str, Any], evidence_lines: Sequence[str]) -> str:
    contract = _mapping(candidate.get("forecast_contract"))
    # v13.32: fixed instructions and the story's evidence first (a shared prefix Groq can cache), the call last.
    return ("Pre-mortem (Klein): imagine the CALL below FAILED by its deadline. Give the three most likely reasons "
            "it failed. For each, say whether the evidence ALREADY shows it (quote the record id). Then the KEY "
            "ASSUMPTIONS CHECK (CIA Tradecraft Primer): list up to 3 things that must be true for the call, each with "
            'what would undermine it. Return JSON {"reasons":[{"reason":"","already_in_evidence":true|false,'
            '"evidence_id":""}],"key_assumptions":[{"assumption":"","undermined_by":""}]}.'
            + "\n\nEVIDENCE ALREADY IN HAND:\n" + "\n".join(evidence_lines[:30])
            + "\n\nDEADLINE: " + (_clean(contract.get("deadline"))[:10] or "the deadline")
            + "\nCALL: " + _clean(contract.get("question"))[:300]
            + "\nINSIGHT: " + _clean(candidate.get("insight") or candidate.get("text"))[:900])


def premortem(candidate: Mapping[str, Any], evidence_lines: Sequence[str], ask: Callable[[str], Any]) -> dict[str, Any]:
    try:
        data = _parse(ask(premortem_prompt(candidate, evidence_lines)))
    except Exception as error:
        return {"killed": False, "checked": False, "error": type(error).__name__}
    reasons = [r for r in data.get("reasons") or [] if isinstance(r, Mapping)]
    shown = [r for r in reasons if r.get("already_in_evidence") is True and _clean(r.get("evidence_id"))]
    assumptions = [{"assumption": _clean(a.get("assumption"))[:200], "undermined_by": _clean(a.get("undermined_by"))[:200]}
                   for a in data.get("key_assumptions") or [] if isinstance(a, Mapping) and _clean(a.get("assumption"))][:3]
    return {"killed": bool(shown), "checked": bool(reasons), "key_assumptions": assumptions,
            "reasons": [_clean(r.get("reason"))[:160] for r in reasons[:3]],
            "evidenced": [{"reason": _clean(r.get("reason"))[:160], "evidence_id": _clean(r.get("evidence_id"))} for r in shown]}


# ---------------------------------------------------------------- 3e. repair, not drop
# v13.25c (22 Nov 2026): a candidate that misses a rule is sent back ONCE with exactly what it misses
# (the research report: "a Flash-Lite rewrite runs once; the meaning is then re-verified"; SciMON revises
# an idea against the prior work it overlaps instead of discarding it). Only if the repair still fails is
# it held back - and then shown in the report as a draft with what it needs.
NEEDS_TEXT = {
    "no_number": "put at least one number or date from the records into the insight text",
    "no_named_actor": "name the company, agency or person who acts",
    "no_dated_call": "add a yes/no forecast_contract question with a deadline and resolution rule",
    "restates_consensus": "go beyond the consensus it repeats (quoted below): say what follows from it that it does not say",
    "no_variant_perception": ("fill variant_perception: the consensus quote, the overlooked fact, the mechanism chain, "
                              "the rival hypothesis and the load-bearing assumption"),
    "consensus_not_quoted": "copy into consensus_quote the exact words of the CONSENSUS line you depart from",
    "overlooked_fact_missing": "name in overlooked_evidence_id one evidence ID from the records that the consensus does not use",
    "deadline_beyond_horizon": "move the forecast deadline to within the allowed window after TODAY",
    "cites_unknown_record": "cite only evidence IDs that appear in the RECORDS list",
    "probability_out_of_range": "give forecast_probability as a number between 0 and 1",
    "overlooked_fact_used_by_consensus": ("the overlooked fact must be one the consensus sources do NOT already use - "
                                          "keep the idea, and anchor it on a record the coverage lacks: a clause of "
                                          "the filing or rule, a PROCEDURE rule, a BASERATE line, a GAP or a computed "
                                          "fact, and put that record's id in overlooked_evidence_id"),
    "overlooked_fact_off_story": "the overlooked fact must be about THIS story, not a run-wide figure",
    "mechanism_chain_too_short": "give at least two mechanism_chain links, each citing evidence IDs",
    "overlooked_fact_not_in_chain": "put the overlooked fact's evidence ID into a mechanism_chain link - it must carry the argument",
    "actor_not_in_chain": "name the actor whose behaviour changes inside a mechanism_chain link",
    "no_rival_hypothesis": "state the strongest rival explanation (not a straw man)",
    "no_load_bearing_assumption": "state the one assumption that, if false, kills the thesis",
    "forecast_not_uncertain": ("the forecast is near-certain or near-impossible whatever the thesis says; choose one a "
                               "forecaster would put between 20% and 80% from base rates alone"),
    "forecast_not_diagnostic": ("choose a forecast that is much more likely if the thesis is right than if it is wrong "
                                "(a specific ruling, settlement term, policy change or another party's move)"),
    "number_decorative": "the conclusion holds without its number - use a number the mechanism depends on, or none",
    "too_close_to_existing": "say something the closest existing statements (listed below) do not",
    "near_copy_of_existing": "it is nearly a copy of something already said; find the step it does not state",
    "no_primary_authority": ("rest at least one step of the mechanism chain on a primary authority: a FILING, an "
                             "official STATUTE text, a PRIMARY document (rule, notice, SEC filing or XBRL fact, model "
                             "card) or the issuer's own record, not news or commentary"),
    # v13.39: per-type proof checks (services/type_checks.py)
    "date_not_in_primary": "use only dates that appear in the cited PRIMARY document (its publication, effective or comment-close date, or its text)",
    "section_not_in_primary": "name only articles or sections that exist in the cited PRIMARY document",
    "eccn_not_in_rule": "name only export classification codes that appear in the cited rule",
    "number_not_in_filing": "use figures exactly as in the cited XBRL fact or filing text, or computed by code",
    "percent_not_in_filing": "use percentages from the filing or the COMPUTED BY CODE comparisons",
    "number_not_in_primary": "use figures exactly as they appear in the cited card, paper, price page or rule",
    # v13.39.1
    "entity_not_on_list": "say a party is on a list only when a cited Screening List record or rule names it",
    "price_not_in_snapshot": "use prices exactly as on the cited price page or card (per million tokens)",
    "benchmark_not_in_primary": "use benchmark scores and percentages exactly as in the cited card, paper or page",
    "snapshot_missing": "cite a price page or card the app stored (with hash and date), not one it did not keep",
    "note_heading_missing": "cite the filing item that names the lease, guarantee or VIE note it comes from",
    "arithmetic_wrong": "redo the arithmetic: the product written does not equal the result given (2% tolerance)",
    "analysis_as_fact": "do not rest a step on a law-firm or policy analysis; cite the filing or statute it describes",
    "cites_unknown_record": "cite only evidence IDs that appear in this story's records",
    "deadline_beyond_horizon": "move the forecast deadline inside the allowed horizon",
    "story_inputs_degraded": "this story's inputs came back empty (filings not read or no consensus); it cannot be released",
    "model_predictable": ("other models write nearly this from the headline alone; build on a fact only the documents "
                          "give (a clause, a computed gap, a past case's outcome) that the obvious reading misses"),
    "case_not_in_library": "use a case from PAST CASES by its ID, or none - not a case from memory",
    "no_disanalogy": "say in variant_perception.disanalogy where the past case differs from this one",
    "forecast_scheduled_event": ("the forecast asks whether a scheduled event happens on schedule; forecast what "
                                 "comes out of it (a ruling, a settlement term, a changed rule) instead"),
    "link_unquoted": "quote in each mechanism step the exact words of the cited record it rests on",
    "link_quote_not_in_source": "each step's quote must be copied exactly from the record it cites",
    "link_not_connected": ("each mechanism step must connect to the next through a record that mentions both - "
                           "drop a fact that only sits beside the story"),
    "contradicted_by_source": "a record contradicts a statement (shown below); correct it from the record",
    "analogy_table_incomplete": ("fill variant_perception.analogies with at least two PAST CASES by ID, each with what "
                                 "it shares with this story and where it differs"),
    "no_contrast": ("write variant_perception.contrast as one sentence starting \"Unlike <case name>, ...\" from the "
                    "analogies' disanalogies - what this story does that the precedents did not"),
    "legal_chain_incomplete": ("fill variant_perception.legal_chain: the statute or theory (hook), the remedy asked for, "
                               "and the contested step a court must accept to get from one to the other"),
    "legal_quote_not_in_source": "copy hook_quote and remedy_quote exactly from records that name the statute and the remedy",
    # v13.44 (Google Co-Scientist's evolution step: refine and combine the top-ranked ideas): not a fault, a brief
    "evolve": ("make this insight sharper and more specific without changing what it claims to be true: anchor it on "
               "the strongest record it does not yet use (a RELATED CASE, an AUTHORITY STATUS line, a clause of the "
               "filing, a base rate), take over the runner-up's best-supported element if it strengthens the same "
               "point (given below), and keep every check it already meets - thesis first, a dated forecast in the "
               "window, cited records only"),
    "quote_not_load_bearing": ("cite, in a mechanism_chain link, the record each legal-chain quote comes from - the "
                               "quote must carry a step of the argument, not sit beside it"),
    "no_resolution_source": ("give forecast_contract.resolution_criteria: the public source that settles it (a docket, "
                             "an order, an official release) and the rule for YES"),
    "authority_status_not_stated": ("a law or ruling the insight relies on is not settled (see STANDING OF THE LAW AND "
                                    "RULINGS): say its current status (for example vacated, enjoined, rehearing "
                                    "pending) and what the insight depends on if it changes"),
    "no_forecast_probability": ("give variant_perception.forecast_probability between 0 and 1, starting from the outside "
                                "view and moved only for a stated difference"),
    "no_prior_relation": "say in variant_perception.prior_relation whether this extends, corrects or contradicts the earlier thesis",
    "routine_call": ("the forecast is a routine step that almost always happens (a defendant answering, moving to "
                     "dismiss or appealing). Forecast something genuinely uncertain that this insight's point predicts "
                     "and its opposite would not: a ruling, a settlement, a product, price or policy change, or "
                     "another party's move"),
}


# v13.51 (REQUIREMENTS.md R23): what each failed checklist answer asks the rewrite to do - the upgrade steps of
# "From meh to good" (doc of 25 Dec), triggered by the outside judge's answers, never by the writer judging itself
CHECKLIST_FIXES = {
    "first_objection": "it makes the first point any practitioner would raise; keep the facts but move past it - "
                       "contradict that standard take with a fact from these records, or extend it with a step it misses",
    "restates_source": "it restates the sources; add the consequence the sources do not state, for a named actor",
    "in_obvious_takes": "its main claim is one of the takes already written about this news; contradict or extend "
                        "it with a fact from these records",
    "filing_detail": "rest the claim on a specific detail of a primary document in the records (the requested "
                     "relief, a date, a named official, a docket entry, a clause), not the headline",
    "named_consequence": "say who must do what differently, and by when",
    "contested_forecast": "forecast a contested decision whose outcome is genuinely uncertain (a ruling, a "
                          "settlement term), not a filing a party controls; give its probability from the base rate",
    "rival_differs": "give a rival explanation that predicts a different observable outcome",
    "reader_action": "name which kind of reader should act on this and what they should do",
    "vehicle_and_decider": "name the procedural vehicle (petition, injunction, motion, order) and who decides it",
    "base_rate_or_precedent": "state how often this kind of request succeeds, or how the enforcer's past cases or "
                              "the same remedy elsewhere ended (ENFORCER'S TRACK RECORD, PAST CASES), and argue "
                              "the deviation",
}


def need_text(code: str) -> str:
    if code.startswith("checklist:") and code.split(":", 1)[1] in CHECKLIST_FIXES:   # v13.51
        return CHECKLIST_FIXES[code.split(":", 1)[1]]
    if code in NEEDS_TEXT:
        return NEEDS_TEXT[code]
    head = code.split(":", 1)[0]
    if head == "authority_status_not_stated":   # v13.44
        return NEEDS_TEXT[head] + " - " + code.split(":", 1)[1]
    if head in {"date_not_in_primary", "section_not_in_primary", "eccn_not_in_rule", "number_not_in_filing",
                "percent_not_in_filing", "number_not_in_primary", "entity_not_on_list", "price_not_in_snapshot",
                "benchmark_not_in_primary", "snapshot_missing", "arithmetic_wrong"} and ":" in code:   # v13.39
        return NEEDS_TEXT[head] + " (" + code.split(":", 1)[1] + " was not found)"
    for prefix in ("link_unquoted", "link_quote_not_in_source", "link_not_connected"):
        if code.startswith(prefix + ":"):
            return NEEDS_TEXT[prefix] + " (step " + code.split(":", 1)[1] + ")"
    if code.startswith("number_not_in_chain:"):
        return ("the number " + code.split(":", 1)[1] + " is not in any record the mechanism chain cites; make it a "
                "link of the chain or drop it")
    if code.startswith("number_off_story:"):
        return ("the number " + code.split(":", 1)[1] + " comes from a record about something else; use a number "
                "or date from THIS story's records, or none")
    if code.startswith("call_horizon_"):
        return (f"move the forecast deadline so it is {_window_text()} "
                "- pick the nearest checkable step on the way to the outcome (a filing, a hearing, a comment "
                "deadline, a statement)")
    if code.startswith("thesis_"):
        return f"cut the first sentence (the thesis) to at most {THESIS_MAX_WORDS} plain words"
    if code.startswith("jargon"):
        return "replace these labels with what they mean in plain words: " + code.split(":", 1)[-1]
    return code.replace("_", " ")


def repair_prompt(candidate: Mapping[str, Any], problems: Sequence[str], evidence_lines: Sequence[str],
                  overlap: str = "", today: datetime | None = None) -> str:
    if today is None:
        from services import blind_mode   # v13.42.9: the as-of date in a blind run
        today = blind_mode.now()
    fixes = "\n".join(f"- {need_text(p)}" for p in problems)
    return ("Revise this insight so it meets every point below. Keep its facts and its point; use only facts "
            "stated in the records; do not add claims the records do not support.\nTODAY: " + today.strftime("%Y-%m-%d")
            + "\nFIX:\n" + fixes
            + (f"\nTHE CONSENSUS IT REPEATS: {overlap}" if overlap else "")
            + "\n\nINSIGHT: " + _clean(candidate.get("insight") or candidate.get("text"))[:1500]
            + "\nFORECAST: " + json.dumps(_mapping(candidate.get("forecast_contract")), ensure_ascii=False)[:500]
            + "\n\nRECORDS:\n" + "\n".join(list(evidence_lines)[:30])
            + '\n\nReturn JSON {"insight":"revised text, thesis first","forecast_contract":{"question":"yes/no",'
              '"deadline":"ISO date","resolution_criteria":"public source and rule"},"holder":"named actor",'
              '"variant_perception":{"consensus_quote":"","overlooked_evidence_id":"","why_consensus_misses_it":"",'
              '"mechanism_chain":[{"step":"","evidence_ids":[],"quote":"exact words of the cited record"}],"rival_hypothesis":"",'
              '"load_bearing_assumption":"","case_id":"","disanalogy":"","prior_relation":"",'
              '"analogies":[{"case_id":"","shared":"","disanalogy":"","similarity":0}],"contrast":"Unlike ...",'
              '"legal_chain":{"hook":"","hook_quote":"","remedy":"","remedy_quote":"","contested_step":""},'
              '"forecast_probability":0.0,"conditional_forecast":{"if_condition":"","question":"","deadline":""}}}.'
            + ("\nCURRENT VARIANT PERCEPTION: " + json.dumps(_vp(candidate), ensure_ascii=False)[:3000] if _vp(candidate) else ""))


def apply_repair(candidate: Mapping[str, Any], answer: Any, problems: Sequence[str]) -> dict[str, Any] | None:
    data = _parse(answer)
    text = _clean(data.get("insight"))
    if not text:
        return None
    out = dict(candidate)
    out["insight"] = text
    contract = _mapping(data.get("forecast_contract"))
    if _clean(contract.get("question")) and _clean(contract.get("deadline")):
        out["forecast_contract"] = {k: _clean(contract.get(k)) for k in ("question", "deadline", "resolution_criteria")}
    holder = _clean(data.get("holder"))
    if holder and not _clean(_mapping(out.get("leverage_analysis")).get("holder")):
        out["leverage_analysis"] = dict(_mapping(out.get("leverage_analysis")), holder=holder)
    meta = dict(_mapping(out.get("metadata")))
    perception = _mapping(data.get("variant_perception"))
    if perception and any(_clean(v) for k, v in perception.items() if k != "mechanism_chain"):
        chain = [{"step": _clean(_mapping(x).get("step"))[:400],
                  "evidence_ids": [_clean(e) for e in _mapping(x).get("evidence_ids") or [] if _clean(e)][:6],
                  "quote": _clean(_mapping(x).get("quote"))[:400]}
                 for x in perception.get("mechanism_chain") or [] if _clean(_mapping(x).get("step"))]
        fixed = {k: _clean(perception.get(k))[:400] for k in ("consensus_quote", "overlooked_evidence_id",
                 "why_consensus_misses_it", "rival_hypothesis", "load_bearing_assumption", "case_id",
                 "disanalogy", "prior_relation")}
        fixed["mechanism_chain"] = chain[:6]
        fixed.update(normalize_extras(perception))   # v13.32
        out["variant_perception"] = fixed
        meta["variant_perception"] = fixed
    meta["variant_repaired"] =  {"fixed": list(problems), "original_insight": _clean(candidate.get("insight") or candidate.get("text"))[:900]}
    out["metadata"] = meta
    return out


# ---------------------------------------------------------------- 4. tournament
TOURNAMENT_RUBRIC = (
    "Which candidate would a demanding editor of a serious analysis publication rather publish? Prefer, in this "
    "order: a claim meaningfully different from the consensus yet well-founded; the constraint the consensus "
    "ignores, with a cited number; a named actor's forced move; a call that can be checked within weeks. Strong "
    "vocabulary is not substance; length is not quality."
)


def pair_prompt(view: Mapping[str, Any], a: str, b: str) -> str:
    return (TOURNAMENT_RUBRIC + f"\n\nCONSENSUS: {_clean(view.get('consensus'))}\n\nA: {_clean(a)[:1200]}\n\nB: {_clean(b)[:1200]}"
            + '\n\nReturn JSON {"better":"A"|"B","why":"one sentence"}.')


def tournament(candidates: Sequence[Mapping[str, Any]], view: Mapping[str, Any],
               ask: Callable[[str], Any]) -> list[Mapping[str, Any]]:
    """Candidates ordered best first by pairwise wins, each pair judged in both orders (position bias)."""
    items = list(candidates)
    if len(items) < 2:
        return items
    games: list[tuple[int, int]] = []
    wins = [0.0] * len(items)
    text = [_clean(c.get("insight") or c.get("text")) for c in items]
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            for first, second in ((i, j), (j, i)):
                try:
                    data = _parse(ask(pair_prompt(view, text[first], text[second])))
                except Exception:
                    continue
                better = _clean(data.get("better")).upper()
                if better == "A":
                    wins[first] += 1
                    games.append((first, second))
                elif better == "B":
                    wins[second] += 1
                    games.append((second, first))
    # v13.46 (research of 13 Dec, item 6): the order is by Bradley-Terry strength (a standard model that turns
    # win/loss records into scores), with a 90% range from resampling the judged games 200 times. Two ideas whose
    # ranges overlap are marked tied - pairwise verdicts flip often (about 35% under distractors, Tripathi et al.,
    # COLM 2025), so a one-win difference is not a real difference.
    strength, ranges = bradley_terry_ranges(len(items), games)
    order = sorted(range(len(items)), key=lambda k: (-strength[k], -wins[k], k))
    out = []
    for rank, k in enumerate(order):
        tied = [order[r] for r in range(len(order)) if order[r] != k
                and ranges[order[r]][0] <= ranges[k][1] and ranges[k][0] <= ranges[order[r]][1]]
        out.append(dict(items[k], metadata=dict(_mapping(items[k].get("metadata")), variant_tournament={
            "wins": wins[k], "rank": rank + 1, "of": len(items), "strength": round(strength[k], 3),
            "range_90": [round(ranges[k][0], 3), round(ranges[k][1], 3)],
            "tied_with_ranks": sorted(order.index(t) + 1 for t in tied)})))
    return out


def bradley_terry_ranges(n: int, games: Sequence[tuple[int, int]], resamples: int = 200,
                         seed: int = 22) -> tuple[list[float], list[tuple[float, float]]]:
    """Bradley-Terry strengths (share of total, so they sum to 1) and a 90% bootstrap range for each of n items.
    games: (winner, loser) pairs."""
    import random

    def fit(sample: Sequence[tuple[int, int]]) -> list[float]:
        wins = [0.5] * n             # a half win each: no item gets strength 0 from a few games
        pairs: dict[tuple[int, int], int] = {}
        for w, l in sample:
            wins[w] += 1
            key = (min(w, l), max(w, l))
            pairs[key] = pairs.get(key, 0) + 1
        p = [1.0] * n
        for _ in range(100):
            new = []
            for i in range(n):
                denom = 1.0 / (p[i] + 1.0)
                denom += sum(c / (p[i] + p[b if a == i else a]) for (a, b), c in pairs.items() if i in (a, b))
                new.append(wins[i] / denom if denom else p[i])
            total = sum(new) or 1.0
            p = [v / total for v in new]
        return p

    strength = fit(games)
    if not games:
        return strength, [(v, v) for v in strength]
    rng = random.Random(seed)
    draws = [fit([games[rng.randrange(len(games))] for _ in games]) for _ in range(resamples)]
    ranges = []
    for i in range(n):
        vals = sorted(d[i] for d in draws)
        ranges.append((vals[int(0.05 * (len(vals) - 1))], vals[int(0.95 * (len(vals) - 1))]))
    return strength, ranges
