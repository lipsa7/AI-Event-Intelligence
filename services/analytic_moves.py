"""Analytic moves of the publications that sell original analysis, chosen per story by signal (v13.31).

Research report of 22 Nov, "Reproducing paid-grade original analysis in an AI news pipeline":
* The best analysts' originality comes from a small number of reusable moves applied to a stable framework
  and a memory of their own positions (Thompson "rarely starts from scratch"; Levine explains the legal or
  financial mechanism; Lex sizes a number against the right denominator; Stoller reads the record against
  the public story; Evans and Hobart reason from historical patterns; ICD 203 asks for alternatives and for
  change against earlier judgments).
* AnalysisBank (Yang, Ma, Koa, Kan, arXiv 2609.00818): store each move as data_signal -> analytical_move,
  retrieve it by the SIGNAL, and execute ONE move per call. That raised the share of novel, data-grounded
  insight 1.7-3.7x over structural prompting; skipping per-move execution cost 4.6 points because "the
  composer defaults to the generic analytical moves". In 42% of traced cases the baseline had the data but
  did "not draw the analytical inference" - the pipeline's "restates the news" failure.
The four lenses of v13.26 (constraints, value chain, follow the money, structured analogy) are four of
these moves. Signals are read by code from the story's records, fact table, consensus and case memory.

Every move ends with the same structure (report: BLUF thesis -> mechanism -> number -> rival -> forecast
-> what would change our mind; 150-300 words; assertive and concise - Huang, Zang & Zheng, The Accounting
Review 2014: analyst text is "more useful when it places more emphasis on nonfinancial topics, is written
more assertively and concisely"). The exact gate thresholds are NOT in the prompt (both reports: rules shown
to the generator get gamed, as with the borrowed numbers); code enforces them.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

VERSION = "analytic-moves-v2"   # v13.39: 13 mechanisms for five more story types
MAX_MOVES = 4

_LEGAL = re.compile(r"\b(sue[sd]?|lawsuit|complaint|court|judge|ruling|settle(?:d|ment)|injunction|statute|act\b|"
                    r"rule(?:making)?|regulation|regulator|agency|order|subpoena|attorney general|antitrust|"
                    r"export control|entity list|ban|fine[sd]?|penalt)", re.I)
_DEAL = re.compile(r"\b(deal|partnership|acqui(?:re|sition)|launch(?:es|ed)?|pricing|price[sd]?|licens|distribut|"
                   r"app store|platform|api\b|contract|investment|stake|merger)", re.I)
_INTENT = re.compile(r"\b(plans?|vow(?:s|ed)?|pledge[sd]?|intends?|threaten(?:s|ed)?|wants?|seeks?|promis(?:e|ed)|"
                     r"will (?:not )?(?:resist|fight|comply|appeal|block|require))\b", re.I)
_DOCUMENT = re.compile(r"\b(filing|complaint|ruling|opinion|rule|notice|10-K|10-Q|8-K|order|bill|act)\b", re.I)

MOVES: dict[str, dict[str, str]] = {
    # v13.44 (insight report of 14 Dec, mechanism 2): several courts asked for the same remedy - who rules first
    "first_ruling": {
        "source": "litigation practice; insight report of 14 Dec 2026",
        "instruction": "Several courts have been asked for the same remedy (SAME REMEDY ASKED ELSEWHERE). Work out "
                       "which court is likely to rule on it first, from the stage each case has reached (a motion "
                       "already filed and pending comes before a petition with no motion), and how that ruling would "
                       "be used in the other cases (persuasive authority, a template for the order, a reason to wait "
                       "or settle). The thesis names the court that rules first and the consequence for the others; "
                       "cite the RELATED CASE records (EVID-CASES-...) in the mechanism chain; the forecast asks "
                       "whether that court rules on the remedy by a date in the allowed window."},
    # v13.53 (run of 25 Dec: the enforcer's record reached the writer and no draft used it): one candidate per legal
    # story starts from it - the outside view (Kahneman & Lovallo 1993; Green & Armstrong 2007: start from the
    # reference class, then adjust)
    "enforcer_base_rate": {
        "source": "outside view - Kahneman & Lovallo 1993; Green & Armstrong 2007; Tetlock, Superforecasting",
        "instruction": "Start from ENFORCER'S TRACK RECORD: say how this enforcer's resolved cases against large "
                       "companies ended, using the COUNTED BY CODE line (how many settled, how long litigated cases "
                       "took, how many ended with product or design terms or an approval before launch), and cite an "
                       "ENFORCER record id (EVID-ENFORCER-...) in the mechanism chain. Then argue in one step why THIS "
                       "case will follow that pattern or break it, from a fact in this story's own records. Attribute "
                       "the record's figures as reported. The forecast's probability starts from the record's rate "
                       "and moves only by what that one fact justifies."},
    "mechanism_explainer": {
        "source": "Money Stuff (Levine), Lawfare",
        "instruction": "Name the specific statute, rule section or legal test that decides the outcome, quote its "
                       "operative words from the records, and explain in at most three steps how it turns the "
                       "reported facts into a consequence for a named party. Do not restate the news."},
    "value_capture": {
        "source": "Stratechery (Thompson, Aggregation Theory)",
        "instruction": "Identify who controls demand (the user relationship), who supplies, and who is being "
                       "commoditised; say whose margin rises and whose falls, and whether this confirms or "
                       "contradicts the earlier theses listed."},
    "constraints": {
        "source": "Papic, Geopolitical Alpha",
        "instruction": "List the binding constraints on the actor - legal, political (votes, an upcoming election, "
                       "funders, as in WHO IS ACTING AND WHY), economic or market, geopolitical, time - each with a "
                       "record that shows it, and predict the outcome the constraints allow, not the one the actor "
                       "says it prefers."},
    "follow_the_money": {
        "source": "Levine, Stoller, sell-side research",
        "instruction": "Using figures from the fact table or filings, show each party's exposure (revenue, contract "
                       "value, fine, cost) and explain the action by the exposure; say where the stated motive and "
                       "the exposure diverge."},
    "sizing": {
        "source": "FT Lex",
        "instruction": "Put the headline number next to the denominator that changes its meaning (share of "
                       "revenue, of cash flow, of the market, of last year's volume) - use the COMPUTED BY CODE "
                       "figures - and say whether it is material."},
    "structured_analogy": {
        "source": "Evans, Stoller, Hobart; Green & Armstrong 2007",
        "instruction": "Take the closest case from PAST CASES (by mechanism, not topic). State two points where it "
                       "matches and one where it differs, its outcome and how long the outcome took, and use that "
                       "as the base rate. Cite its case ID; do not use a case from memory."},
    "variant_perception": {
        "source": "Steinhardt; Eurasia Group 'red herrings'",
        "instruction": "Take the consensus view (quote it) and the one public-record fact those sources do not use, "
                       "and explain why that fact changes the conclusion."},
    "second_order": {
        "source": "Thompson, Evans",
        "instruction": "Given the first-order effect, name who must respond next - a different actor from those in "
                       "the story - and their most constrained response, with the record that shows the constraint."},
    "change_vs_prior": {
        "source": "ICD 203 (explain change or consistency); Thompson quoting his own earlier pieces",
        "instruction": "Say whether this development strengthens, weakens or overturns the EARLIER THESES listed, "
                       "and what that changes in the forecast."},
    # v13.41 (owner, 7 Dec: learn how top analysts find the non-obvious): build on a gap found by the probes
    "gap_build": {
        "source": "the common move of the 8-9 rated expert insights of 6-7 Dec (services/gap_probes.py)",
        "instruction": "Build the insight on gap G1 from GAPS FOUND (if G1 is marked OBVIOUS, use the first gap that "
                       "is not) - the strongest: a primary document or precedent and a named outside party. Say what everyone says, what the record shows instead "
                       "(quote it and cite the record id), what follows for whom, and make the forecast the OUTCOME "
                       "(not merely that the event takes place) of an event 7 to 180 days away that will show which "
                       "side is right. Copy the consensus line's exact words into consensus_quote, and put the gap's "
                       "record in overlooked_evidence_id."},
    "gap_build_2": {
        "source": "v13.42.4: a second candidate on the next gap, so the ranking chooses between findings",
        "instruction": "Build the insight on the SECOND gap in GAPS FOUND that is not marked OBVIOUS (not the first). "
                       "Say what everyone says, what the record shows instead (quote it and cite the record id), what "
                       "follows for whom, and make the forecast the OUTCOME (not merely that the event takes place) of "
                       "an event 7 to 180 days away that will show which side is right. Copy the consensus line's exact "
                       "words into consensus_quote, and put the gap's record in overlooked_evidence_id."},
    # v13.34 (expert comparison of 6 Dec): the mechanisms behind the best expert insights on the state suits
    "clause_consequence": {
        "source": "Tech Policy Press on Meta's settlement (rivals clause); AnalysisBank per-signal execution",
        "instruction": "Take ONE clause from FROM THE FILINGS - preferably one in WORKED FINDINGS not marked obvious - "
                       "and follow it: who it binds, who it does not reach, and the consequence for a named party "
                       "OUTSIDE the case (a competitor, a customer, another state). Quote the clause and cite its "
                       "FILING id; the forecast is the event that makes the clause bite."},
    "parallel_divergence": {
        "source": "IAPP, Haynes Boone, Tech Policy Press on the nine parallel state suits",
        "instruction": "Use PARALLEL CASES: say which court is likely to rule first and why (its test, its stage, its "
                       "remedy or penalty), where the stakes are highest, and how that first ruling will be used "
                       "in the other courts. Cite the PARALLEL ids; the forecast is that first ruling."},
    "absence": {
        "source": "AnalysisBank absent-mechanism signals; Hobart",
        "instruction": "Identify what the filing, ruling or rule conspicuously does not contain (no damages figure, "
                       "no compliance date, no named enforcer) and explain why that gap matters for a named party."},
    # v13.39 (research report of 7 Dec, 50 top expert ideas across regulations, mergers, export controls,
    # launches and earnings): the mechanisms the app lacked, ranked by frequency x average score. M4
    # (market-implied probability) is left out on the report's advice (no free official data; best example 5/10);
    # M13 (review scope) is covered by the procedure sheet.
    "off_balance": {
        "source": "Moody's on hyperscaler leases; IFR and S&P on Meta-Blue Owl; New Constructs on CoreWeave",
        "instruction": "Read the lease, guarantee and variable-interest notes in FROM THE PRIMARY DOCUMENTS or the "
                       "XBRL facts: add commitments not yet started, guarantees and maximum exposure to the reported "
                       "debt, and say who really carries the risk. Example: debt kept off the tenant's books still "
                       "rests on the tenant's guarantee, so lenders are really lending to the tenant."},
    "what_didnt_move": {
        "source": "Jones Walker on the AI Act delay; Covington, WilmerHale on BIS rules",
        "instruction": "When part of a rule is delayed, rescinded or remedied, list every obligation, mark which ones "
                       "the amending text names, and say which still apply on the old terms (use a CFRDIFF record "
                       "when there is one). Example: a delay to the heaviest duties left the disclosure duties on the "
                       "original date, so a product team still had to ship labels first."},
    "authority_test": {
        "source": "Lawfare on chip-licence fees; Institute for Law & AI on the state-law executive order",
        "instruction": "For a government action that is not a court ruling (an order, a grant condition, a licence "
                       "condition, a policy statement), name the actual instrument, the legal test that decides "
                       "whether it binds, and who has standing to challenge it; rank the levers by real bite. Example: "
                       "an order that cannot itself override local laws still bites through grant conditions."},
    "decompose_number": {
        "source": "SemiAnalysis on DeepSeek's cost; CEI recomputing early terminations; Grid Strategies",
        "instruction": "Take the striking headline number, find in the primary document exactly what it covers and "
                       "what it leaves out, and rebuild the fuller figure from the document's own inputs (show the "
                       "arithmetic). Example: the cited cost covered only the final training run at a rental rate, not "
                       "owned hardware or failed experiments."},
    "supply_census": {
        "source": "SemiAnalysis site census; Epoch AI compute hubs",
        "instruction": "Test an aggregate claim about capacity (chips, megawatts, facilities) by counting from the "
                       "records unit by unit, and say how far the count is from the headline and why."},
    "concentration_chain": {
        "source": "Matt Turck and New Constructs on CoreWeave; SemiAnalysis on Oracle",
        "instruction": "When one customer is a large share of revenue or backlog, chain the supplier's credit and "
                       "growth to that customer's ability to pay, and name the customer's funding milestone to watch. "
                       "Example: when a single buyer dominates the backlog, the supplier's bond prices track that "
                       "buyer's fundraising."},
    "linked_clocks": {
        "source": "Squire Patton Boggs and CSIS on the Affiliates Rule and rare-earth suspensions",
        "instruction": "When two measures were suspended in the same bargain, link their expiry dates, forecast that "
                       "they expire or extend together, and give the date that resolves it."},
    "receiver_response": {
        "source": "CSIS on licensed chips refused at the receiving customs; rare-earth imports a year on",
        "instruction": "When a control is relaxed or tightened, check the receiving side's response (customs, "
                       "buy-local guidance, substitution) before forecasting sales or supply. Example: licences were "
                       "granted, but the receiving customs authority refused entry."},
    "physical_bound": {
        "source": "SemiAnalysis on grid reserves; CSIS on chip yields",
        "instruction": "Check the plan against its physical limit (power, wafers, yield, grid connection) using the "
                       "records, and say which limit binds first and when."},
    "mirror_rule": {
        "source": "Jones Day on China's extraterritorial controls; CSIS on allies' authorities",
        "instruction": "When a rival copies a control tool, map each clause to the original (de minimis share, "
                       "foreign-direct-product rule, ownership rule) and name who lacks an equivalent or now faces "
                       "demands from both sides."},
    "threshold_structuring": {
        "source": "HSF Kramer on HSR avoidance (16 CFR 801.90); Truth on the Market on acqui-hires",
        "instruction": "When a deal is shaped as a licence, a minority stake or a hiring, test it separately against "
                       "the filing rule's avoidance clause and the substantive harm test - the answers can differ - "
                       "and name who could act afterwards."},
    "readiness_slip": {
        "source": "Timelex and Delors Centre on the AI Act omnibus",
        "instruction": "When duties depend on standards, guidance or authorities that do not exist yet, check each "
                       "dependency's status, forecast the slip, and flag the window where a duty applies while the "
                       "delay is still being debated."},
    "term_mismatch": {
        "source": "Moody's on short data-centre leases against chip life",
        "instruction": "Compare the contract term with the asset's useful life and mark each renewal date as a "
                       "spending decision for a named party."},
}

STRUCTURE = (
    "Write the insight as: (1) the thesis in one short assertive sentence; (2) the mechanism; (3) the number that "
    "carries it; (4) the strongest rival explanation; (5) a dated forecast that would come out differently if the "
    "rival were true - not a step that happens in almost every case; (6) what would change your mind. 150-300 "
    "words, plain words, no coined labels. Strategic, legal and non-financial points count; a bearish conclusion "
    "is fine. Every fact comes from the records; quote the words each mechanism step rests on.")


# v13.39: trigger words of the new mechanisms (research report of 7 Dec)
_TRIGGERS: dict[str, re.Pattern[str]] = {
    "off_balance": re.compile(r"\b(lease[sd]?|special purpose vehicle|spv|joint venture|off[- ]balance|guarantee[sd]?|"
                              r"variable interest|financing vehicle|private credit)\b", re.I),
    "what_didnt_move": re.compile(r"\b(delay(?:s|ed)?|postpone[sd]?|rescind(?:s|ed)?|rescission|suspend(?:s|ed)?|"
                                  r"suspension|pause[sd]?|amend(?:s|ed|ment)?|omnibus|remed(?:y|ies)|carve[- ]outs?)\b", re.I),
    "authority_test": re.compile(r"\b(executive order|grant conditions?|funding conditions?|licen[cs]e conditions?|"
                                 r"revenue[- ]share|policy statement|preempt\w*|task force|condition(?:s|ed)? on)\b", re.I),
    "decompose_number": re.compile(r"\b(cost(?:s|ing)? (?:only|just)|trained for|training cost|price cut|capex|"
                                   r"capital expenditure|per million tokens|headline|claims? (?:of|that)|share of deals)\b", re.I),
    "supply_census": re.compile(r"\b(gigawatts?|\bgw\b|megawatts?|data ?cent(?:er|re)s?|clusters?|gpus?|chips? shipped|"
                                r"capacity)\b", re.I),
    "concentration_chain": re.compile(r"\b(largest customer|single customer|customer concentration|% of (?:its |our )?"
                                      r"revenue|backlog|remaining performance obligations?|rpo|anchor tenant)\b", re.I),
    "linked_clocks": re.compile(r"\b(truce|in exchange for|reciprocal|both sides|suspension (?:until|through)|"
                                r"extended (?:to|until)|one[- ]year (?:pause|suspension))\b", re.I),
    "receiver_response": re.compile(r"\b(customs|import ban|buy local|domestic alternatives?|substitut\w*|"
                                    r"localization|self[- ]sufficien\w*|retaliat\w*)\b", re.I),
    "physical_bound": re.compile(r"\b(power|grid|interconnect\w*|yield|wafers?|fab capacity|electricity|substations?)\b", re.I),
    "mirror_rule": re.compile(r"\b(extraterritorial|mirror\w*|copies|copied|modelled on|modeled on|its own entity list|"
                              r"unreliable entity|countermeasures?)\b", re.I),
    "threshold_structuring": re.compile(r"\b(acqui-?hires?|licen[cs]e[- ]and[- ]hire|non-exclusive licen[cs]e|"
                                        r"minority (?:stake|investment)|reverse acqui|hsr|avoid(?:s|ed|ance)? (?:of )?"
                                        r"(?:review|filing))\b", re.I),
    "readiness_slip": re.compile(r"\b(standards? (?:not|are not|aren't) ready|harmoni[sz]ed standards?|guidance "
                                 r"(?:delayed|missing)|not yet designated|implementing acts?|codes? of practice)\b", re.I),
    "term_mismatch": re.compile(r"\b(lease terms?|useful life|renewal|depreciat\w*|short[- ]term leases?)\b", re.I),
}
# report rank 1-15 by frequency x average score (M2 37.0 ... M15 9.0), scaled to the existing strengths
_BASE = {"off_balance": 3.0, "what_didnt_move": 3.0, "authority_test": 2.9, "decompose_number": 2.7,
         "supply_census": 2.4, "concentration_chain": 2.2, "linked_clocks": 2.0, "receiver_response": 2.0,
         "physical_bound": 1.8, "mirror_rule": 1.5, "threshold_structuring": 1.5, "readiness_slip": 1.3,
         "term_mismatch": 1.2}
# a mechanism needs its story type's kind of story (or its primary data) to fire
_TYPES = {"off_balance": {"earnings", "merger"}, "what_didnt_move": {"regulation", "export", "merger"},
          "authority_test": {"regulation", "export"}, "decompose_number": {"launch", "earnings", "merger", "regulation"},
          "supply_census": {"earnings", "launch", "export"}, "concentration_chain": {"earnings"},
          "linked_clocks": {"export"}, "receiver_response": {"export"}, "physical_bound": {"earnings", "launch", "export"},
          "mirror_rule": {"export"}, "threshold_structuring": {"merger"}, "readiness_slip": {"regulation"},
          "term_mismatch": {"earnings"}}


def type_signals(text: str, view: Mapping[str, Any], records: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    """v13.39: strength of each new mechanism - its trigger words, the story's type, and whether the primary
    data it needs is in the records (XBRL facts, a CFR diff, primary-document items)."""
    from services import story_types
    kind = view.get("story_type") or story_types.classify(view)
    try:   # v13.40.1: a legal story is a lawsuit here too (as in the checks, v13.39.2)
        from services import variant_view
        if variant_view.is_legal_story(view):
            kind = "lawsuit"
    except Exception:
        pass
    primary = [r for r in records or [] if isinstance(r, Mapping) and str(r.get("evidence_id", "")).startswith("EVID-PRIMARY-")]
    has_xbrl = any("-XBRL-" in str(r.get("evidence_id")) for r in primary)
    has_diff = any("-CFRDIFF-" in str(r.get("evidence_id")) for r in primary)
    out = {}
    for move, pattern in _TRIGGERS.items():
        hits = len(pattern.findall(text))
        if not hits or kind not in _TYPES[move]:
            continue
        value = _BASE[move] * min(1.0, 0.5 + hits / 4)
        if primary:
            value += 0.5
        if move in {"off_balance", "concentration_chain", "term_mismatch"} and has_xbrl:
            value += 0.5
        if move == "what_didnt_move" and has_diff:
            value += 1.0
        out[move] = round(value, 2)
    return out


def _text(view: Mapping[str, Any], records: Sequence[Mapping[str, Any]]) -> str:
    parts = [str(view.get("labels") or "")] + [str(r.get("text") or "") for r in records or [] if isinstance(r, Mapping)]
    return " ".join(parts)


def signals(view: Mapping[str, Any], records: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    """Move -> strength (0 = not triggered). Plain code over the story's text, fact table, consensus and memory."""
    text = _text(view, records)
    legal = len(_LEGAL.findall(text))
    computed = view.get("computed_facts") or []
    money = [r for r in view.get("fact_rows") or [] if isinstance(r, Mapping) and r.get("kind") in {"money", "percent", "count"}]
    out = {
        "mechanism_explainer": min(3.0, legal / 2),
        "value_capture": min(3.0, len(_DEAL.findall(text)) / 2),
        "constraints": min(3.0, len(_INTENT.findall(text)) / 2 + (0.5 if legal else 0)),
        "follow_the_money": 1.0 + min(2.0, len(money) / 3),
        "sizing": min(3.0, len(money) / 2 + len([c for c in computed if c.get("kind") in {"money_ratio", "rate"}])),
        "structured_analogy": 2.5 if view.get("cases") else 0.8,
        "variant_perception": 2.0 if len(view.get("claims") or []) >= 2 else 0.0,
        # v13.36 (research report of 6 Dec: AI beats superforecasters only on data-rich questions - ForecastBench,
        # DeepMind "green tree" - and model-written reasoning converges across vendors): free-standing reasoning
        # moves are weighted down, document- and number-anchored moves up.
        "second_order": 0.5,
        "change_vs_prior": 2.5 if view.get("earlier_theses") else 0.0,
        "absence": 1.5 if (legal and _DOCUMENT.search(text)) else 0.0,
        # v13.34: strongest when the filings were actually read, or when parallel cases were found
        "clause_consequence": 3.5 if view.get("findings") else (2.5 if view.get("filings") else 0.0),
        # v13.41: first choice when the probes found a gap backed by a document, rule, precedent or computed fact
        # v13.42.4: weaker when every gap is obvious (fresh models reach it from the headline); a second candidate
        # is built on the next non-obvious gap, so the pairwise ranking - not the writer - picks the stronger finding
        "gap_build": (4.0 if any(not g.get("obvious") for g in view.get("gaps") or [] if isinstance(g, Mapping))
                      else 2.0) if view.get("gaps") else 0.0,
        "gap_build_2": 3.9 if sum(1 for g in view.get("gaps") or [] if isinstance(g, Mapping)
                                  and not g.get("obvious")) >= 2 else 0.0,
        "parallel_divergence": 3.0 if len([r for r in view.get("parallel") or [] if isinstance(r, Mapping)
                                          and "parallel_case" in r]) >= 2 else 0.0,
        # v13.44: the strongest signal when two or more courts were asked for the same remedy
        "first_ruling": 4.5 if sum(1 for r in view.get("remedy_rows") or [] if isinstance(r, Mapping)
                                   and r.get("same_remedy")) >= 2 else 0.0,
        # v13.53: the strongest signal of all when the enforcer's record has resolved cases - always one candidate
        "enforcer_base_rate": 5.0 if any(isinstance(r, Mapping) and r.get("outcome") and "pending" not in r["outcome"]
                                         for r in view.get("enforcer_rows") or []) else 0.0,
    }
    if view.get("actors"):
        out["constraints"] += 0.5
    try:   # v13.39: mechanisms for regulation, merger, export, launch and earnings stories
        out.update(type_signals(text, view, records))
    except Exception:
        pass
    # v13.35: moves learned from missed expert points (services/move_library.py), matched by trigger words
    try:
        from services import move_library
        out.update(move_library.matches(text, story_type(text)))
    except Exception:
        pass
    if computed and any(c.get("kind") in {"date_gap", "reported_later"} for c in computed):
        out["mechanism_explainer"] += 0.5
    if computed:   # v13.36: a code-computed comparison exists - the sizing move uses it
        out["sizing"] += 0.5
    if any(isinstance(c, Mapping) and c.get("outcome") for c in view.get("cases") or []):
        out["structured_analogy"] += 0.5   # v13.36: past cases with recorded outcomes
    return out


def select(view: Mapping[str, Any], records: Sequence[Mapping[str, Any]], limit: int = MAX_MOVES) -> list[str]:
    """The strongest-signalled moves, at most `limit`, always including one anchor move (a mechanism or a number)
    so no candidate is pure framing. Diversity: one candidate per move (AnalysisBank; Si et al. found 200
    unique ideas in 4,000 seeds when one prompt is sampled repeatedly)."""
    strength = signals(view, records)
    ranked = [name for name, value in sorted(strength.items(), key=lambda kv: -kv[1]) if value > 0]
    chosen = ranked[:limit]
    anchors = [m for m in ("mechanism_explainer", "sizing", "follow_the_money", "decompose_number", "off_balance",
                           "what_didnt_move") if strength.get(m, 0) > 0]
    if anchors and not set(chosen) & set(anchors):
        chosen = chosen[:limit - 1] + [anchors[0]]
    # v13.35: a learned move that matched always gets a slot (it is what the held-out test measures); it takes
    # the place of the weakest built-in move that is not the anchor, so the number of calls does not change.
    learned = [m for m in ranked if m.startswith("learned:") and m not in chosen]
    for move in learned:
        replaceable = [m for m in reversed(chosen) if not m.startswith("learned:") and m not in anchors[:1]
                       and m != "enforcer_base_rate"]   # v13.53: the base-rate candidate keeps its slot
        if len(chosen) < limit:
            chosen.append(move)
        elif replaceable:
            chosen[chosen.index(replaceable[0])] = move
    return chosen


def story_type(text: str) -> str:
    """legal, deal or policy - for matching learned moves to the kind of story they were learned on."""
    if len(_LEGAL.findall(text or "")) >= 2:
        return "legal"
    if len(_DEAL.findall(text or "")) >= 2:
        return "deal"
    return "policy"


def instruction(move: str) -> str:
    entry = MOVES.get(move)
    if entry is None and move.startswith("learned:"):   # v13.35
        from services import move_library
        learned = move_library.by_name(move)
        entry = move_library.instruction(learned) if learned else None
    entry = entry or {"instruction": move, "source": ""}
    return (f"MOVE: {move} ({entry['source']}). {entry['instruction']}\n{STRUCTURE}")


def _outcome_text(case: Mapping[str, Any], today: str = "") -> str:
    """v13.50: the outcome with its duration - "after N days" when decided, "still pending after N days (since
    DATE)" when not. Before, a pending case printed "after ? days", so the writer never saw that the FTC's 2023
    launch-pause demand against Meta was still undecided 20 months later."""
    from datetime import date
    outcome = str(case.get("outcome") or "not recorded")
    days = case.get("time_to_outcome_days")
    if days not in (None, ""):
        return f"{outcome} after {days} days"
    start = str(case.get("filed_date") or "")[:10]
    if start and not str(case.get("outcome_date") or "").strip():
        try:
            elapsed = (date.fromisoformat(today[:10] or date.today().isoformat()) - date.fromisoformat(start)).days
            return f"{outcome}; still pending after {elapsed} days (since {start})"
        except ValueError:
            pass
    return outcome


def cases_block(cases: Sequence[Mapping[str, Any]], today: str = "") -> str:
    if not cases:
        return ""
    lines = ["PAST CASES (curated library; cite the case ID; outcomes and durations are recorded facts):"]
    for case in cases:
        lines.append(f"- {case.get('case_id')}: {case.get('name')} ({case.get('jurisdiction')}, {case.get('year')}) - "
                     f"theory: {case.get('legal_theory')}; mechanism: {', '.join(case.get('mechanism_tags') or [])}; "
                     f"outcome: {_outcome_text(case, today)}"
                     + (f"; what happened: {str(case.get('key_holding'))[:400]}" if case.get("key_holding") else "")
                     + (f"; how it differs: {str(case.get('disanalogy_notes'))[:200]}" if case.get("disanalogy_notes") else ""))
    return "\n".join(lines)


def earlier_block(theses: Sequence[str]) -> str:
    if not theses:
        return ""
    return ("EARLIER THESES OF THIS APP ON THESE ACTORS (say whether this extends, corrects or contradicts them; "
            "do not repeat them):\n" + "\n".join(f"- {t[:300]}" for t in theses[:3]))
