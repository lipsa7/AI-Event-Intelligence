# v10: reader standard for insights (15 Nov 2026)

## Why

Of about 90 saved insights, the owner kept one: the 22 Oct breach-logs insight. What made it good
was a concrete fact (a three-month delay), a plain mechanism (the developer, not the government,
detected the breach) and a consequence for named parties. The app wrote it as a theory label
("asymmetric telemetry bottleneck ... exclusive diagnostic control"), and the claim check rejected
it because the label went beyond what the sources said.

What the saved runs showed:
- Only 5 of the 90 were ever released, and those 5 were restatements of the sources.
- Since October the claim check logged 90 decisions and passed 13.
- In the 14 Nov run, the main insight path and the briefing used the whole 260-call cap. The
  hypothesis lab, which generates about 20 candidates and ranks them, was skipped.

## What changed

1. **The owner's standard is now part of every generation prompt** (`services/reader_standard.py`).
   It is the first instruction in the main generator and in the lab's generation and evolution
   steps:
   - the insight leads with a concrete consequence, then a plain mechanism, then a "Watch for" or
     "Forecast:" line;
   - no theory labels, no overstatement, no stitching together unconnected events;
   - her verdicts on five earlier insights, as good and bad examples with the reason for each.
2. **A model-free check before any grounding call.** A candidate whose own text has no concrete,
   checkable fact (a date, delay, number, amount or named document) cannot be a hidden insight.
   - On the five rated insights, this separates the kept and "okay" ones from the weak and
     rejected ones.
   - On all 90 saved insights it rejects 48.
   - In the lab, plain anchored theses are checked first, and theses with a theory label in their
     first sentence are checked last.
3. **Calls held for the hypothesis lab.** In a deep run with a call cap, 60 calls (at most 30% of
   the cap) are kept for the lab, and other stages are refused once only those calls remain.
   Whatever the lab does not use is released for later stages
   (`EVENT_INTELLIGENCE_LAB_RESERVED_CALLS` changes the number).
4. **Leverage stays required** (the owner's product bar since 10 Oct), but it goes in the leverage
   fields. The insight text says it in plain words after the consequence.

## Not changed

- The claim check's rules for facts and conclusions.
- The judges, the report layout and the dashboard.

## How to check it worked, after one normal deep run (not a replay)

- **Run log:** look for `lab_reserved_calls=60` on the call-cap line, and a lab status other than
  `time_budget`.
- **Report, insight funnel:** rejections with reason `reader_standard_no_concrete_fact` show
  candidates that had no concrete fact.
- **Lab funnel:** `reader_standard_no_concrete_fact` counts theses dropped before grounding.
- **Insight text:** each released insight and lab thesis should open with a dated or numbered
  consequence, not a label.

## Tests

`tests/test_reader_standard.py` (9 tests) covers the verdicts, the anchor rules, the prompts, the
lab ordering and the call reservation. Three older lab test fixtures were given a date so that they
still test what they were written for. The full suite has the same 68 failures and collection
errors as before the change (missing spaCy, Streamlit and similar packages), with none added.

# v10.1: more reports released, less overreach (15 Nov 2026, evening)

## Why reports came out with nothing released

- **14 Nov:** the whole report was blocked by the release policy (`RED_TEAM_FAILED`,
  `RED-TEAM-REQUIRED`).
  - The 260-call cap was used up before the final checks ran, so the red team could not review the
    report.
  - The red-team agent catches each batch's error itself, so the existing at-the-cap fallback never
    ran.
- **10 Oct to 14 Nov:** 133 premises failed the claim check across 55 attempts. 122 of them were
  lines the app wrote itself from the leverage fields (70 incentive lines, 48 leverage lines, 4
  "X controls or holds Y" lines), not facts from the sources.
- **On 14 Nov,** three of four candidates failed on one such line alone, for example "Donald Trump
  controls or holds a voluntary accord", with 92-93% of their other claims backed.
- **Of the 29 failed insights rated "good",** 25 contained an overstating word ("exclusive",
  "forces", "structural") that the sources did not use, or a number they did not contain.

## What changed

1. **Calls held for the final checks.** Report grounding and the red team now have 40 calls (at
   most 20% of the cap) that no other stage can use.
   - If the red team still fails after calls were refused, the existing no-call review is used.
   - Change the number with `EVENT_INTELLIGENCE_FINAL_CHECK_RESERVED_CALLS`.
2. **Unbacked leverage lines no longer sink a backed insight.** When the only failed claims are the
   app's own leverage lines, the claims are checked again without them.
   - If that passes, the insight is shown without leverage, with the note "The sources did not back
     who controls what, so the leverage is not shown."
   - A failed source premise or conclusion still blocks.
3. **An overreach check before any claim check, with no model call.**
   - It finds overstating words the cited records do not use, and numbers they do not contain (for
     example "Executive Order 14434" or "a 12-to-72-hour rule").
   - The candidate goes back for repair with exactly those words named. Models fix a located error
     far more reliably than they find one (Tyen et al. 2024).
   - Deadline years in forecasts ("before 2027") are allowed.
   - Lab theses with overreach are checked last.
4. **Scope, added-detail and motive rules in the reader standard:**
   - insights stay about the one company, government or incident the records describe;
   - no number, order number, deadline or rule that no record states;
   - no motive unless a record states it.

## Replaying 14 Nov through the new rules (the claim verdicts are saved; nothing was re-run)

- The red team gets its calls, so the report is no longer blocked.
- Of the four candidates that failed only on leverage lines:
  - two are stopped by the concrete-fact check, one of which is the liability insight the owner
    rejected;
  - two would pass with leverage withheld. One of these first goes back for repair because the
    overreach check flags "74", but it would pass that check, since the 74% figure is in the
    sources.
- **This raises the release rate; it does not by itself make insights good.** One of the newly
  passing candidates links the voluntary accord to a startup's $1 billion raise, a causal link no
  source makes.

## Tests

- `tests/test_reader_standard.py` now has 17 tests.
- One older call-cap test sets the final-check reserve to 0 so it keeps testing what it was written
  for.
- The full suite has the same 68 failures and collection errors as before these changes, with none
  added.

# v10.2: predictions are judged as inferences, not as quoted facts (15 Nov 2026, night)

## The bugs

Every displayed sentence, every lab thesis and every actor move goes to the same source checker
(`services/grounding_service.py`). Its instructions had no rule for predictions, so a sentence
such as "Australia will set a fixed reporting deadline" was judged like a factual claim: "the
evidence does not state this", so unsupported. In practice this meant:

- **Display check:** after an insight passed the claim check, a forward-looking sentence shown
  with it was deleted unless the checker called it backed (14 Nov: four sentences removed,
  including one about the voluntary accord and training pauses).
- **Hypothesis lab:** a thesis is verified only when the whole thesis passes, so a thesis ending in
  a forecast could not be verified. The v10 prompt asks for that forecast sentence, so this would
  have got worse.
- **Actor moves:** a predicted move had to be backed or follow from the facts; the checker
  treated "not stated" as "not backed".

A second bug of the same kind: when a sentence was marked as needing two records and the checker
cited one, its verdict was forced down to "partly supported". That made a single-source lab thesis
unverified and deleted single-source display sentences, though the claim gate (v4.0) says a
single-source judgment is labelled, not blocked.

## The fixes

1. **A forecast rule in the checker.** A prediction is judged on its premises and its reasoning:
   - it passes as "follows from the sources" when the sources back its premises and the expectation
     follows from them;
   - "partly supported" when a premise is missing or it is stated too strongly;
   - "unsupported" when its premises are not in the sources or it does not follow;
   - "contradicted" when a source shows it will not happen.
   "Not stated by the evidence" is no longer a reason on its own. The prompt version is now
   `grounding-v1.4-forecasts-judged-on-premises`.
2. **Only facts are downgraded for resting on one record.** Conclusions, mechanisms, connections
   and forecasts keep their verdict and are labelled single-source.

## Checked and found working as intended

- **The claim check (gate v4.0):** conclusions, mechanisms, incentives and forecasts are blocked
  only when a source contradicts them.
- **The two-source rule for conclusions:** it exists only in the legacy gate mode, which is not
  the default.
- **The forecast-already-answered check:** it rejects a forecast only when the sources already
  report its outcome.

## Still open

These affect quality rather than release:
- Exploration builds candidates from pairs and triples of different developments, which
  encourages linking unconnected news.
- A deep run makes only one candidate on the main path.
- The display check removes everything when it cannot run, for example at the call limit.

## Tests

- 2 new tests in `tests/test_reader_standard.py` (19 in total).
- Three older tests that pin the checker's prompt version now expect the new version.
- The full suite has the same 68 failures and collection errors as before, with none added.

# v10.3: no stitching, more candidates, honest labels at the call limit, sharper lab (15 Nov 2026)

1. **No stitching of unconnected news** (`_development_combinations`). Developments are combined
   into one candidate only when they share a named actor (generic words such as "government" or
   "companies" do not count). On the 14 Nov data the voluntary accord and the Simons Foundation
   grant are no longer paired; each is read on its own. When nothing is linked, the top two
   developments are each read in depth instead.
2. **Two candidates per deep run on the main path** (it was one). When the model returns two, each
   must rest on a different concrete fact and make a different point.
3. **The display check at the call limit labels instead of deleting.** When the check on the
   material shown with an insight is refused by the call limit, the material is kept with the note
   "not checked against the sources because the run reached its call limit; the insight's own
   claims were checked". Any other failure still removes unchecked material.
4. **Three new steps in the hypothesis lab:**
   - **Concrete-facts step:** one cheap call before generation lists up to 8 concrete facts a
     reader would find surprising: date gaps, numbers, reversals, missing parties, clauses. Every
     generation batch starts from them. Findings without a concrete fact, or citing an unknown
     fact, are dropped.
   - **Inference-strength grade:** each evolved thesis is graded "stated", "follows", "plausible"
     or "speculative". "Stated" (one fact already says it) and "speculative" (more than one
     unstated assumption, or a motive no fact gives) are dropped. "Plausible" ranks lower.
   - **Competing-explanation test:** when the rival explanation fits the facts as well, the thesis
     is labelled "possible - another explanation fits the facts as well" and ranks lower.
   - **Stitching check:** a thesis citing facts from different developments must name the fact
     that connects them, or it is dropped.
   - The dashboard shows each lab thesis's inference strength.

**Funnel counters (lab):** `concrete_facts_dropped`, `evolution_restates_a_fact`,
`evolution_speculative`, `evolution_stitched_without_link`.

**Tests:**
- 6 new tests in `tests/test_reader_standard.py` (25 in total).
- The older combination tests' sample events now name a shared actor, so they still test what they
  were written for.
- The narrowing test's stub skips the new concrete-facts call.
- The full suite has the same 68 failures and collection errors as before, with none added.

# v11: better inputs, and a free open-model judge aligned to your ratings (15 Nov 2026)

These are the four remaining recommendations from the insight-quality research report.

## 1. Better inputs (`services/hypothesis_evidence_service.py`, gap research)

- **The original document is now read.** A new search type, "primary", looks for the document the
  development is about: the bill, rule or accord text, or the company's or agency's own notice or
  filing. It is searched first. Before, the plan was told never to search for the development
  itself, so its own document was never read.
- **Questions first.** The plan now writes up to three sharp questions whose answers would most
  change what the development means. Each search answers one of them. The questions are saved
  with the research record (`questions`).
- **Not skipped when time is short.** When a run had too little time left, gap research was
  skipped entirely; it ran in 22 of the last 40 saved runs. Now a small pass runs instead: the
  primary document and a past case, at most four pages, top development only (warning
  `gap_research_light_time_budget`). It is skipped only when less than half of the analysis time
  reserve is left.
- The limits are now 7 searches and 14 pages per development (they were 6 and 12).

## 2. A judge on a free open model, not Gemini (`services/insight_judge.py`)

- Gemini writes the insights, so a Gemini judge would grade its own family's work. The judge uses:
  - **Groq's free tier** (set `GROQ_API_KEY`), model `INSIGHT_JUDGE_MODEL`, default
    `openai/gpt-oss-120b` (open weights); or
  - **a local Ollama model** (set `INSIGHT_JUDGE_PROVIDER=ollama`), model `OLLAMA_JUDGE_MODEL`,
    default `qwen2.5:14b`, which is completely free.
- A Gemini model name is refused. `INSIGHT_JUDGE_PROVIDER=off` turns the judge off.
- It gives a pass or fail against your standard, with one plain reason.
- It does not use the Gemini call limit.

## 3. Ratings, agreement and automatic prompt tuning (`judge_tools.py`)

- **Ratings file:** `data/insight_review_90.csv`. Put "pass" or "fail" in the `your_rating`
  column; a `your_note` column is added for one optional line. Your six verdicts are already
  filled in: rows 54, 41 and 42 pass; rows 10, 84 and 86 fail. At least 20 rated rows are needed;
  40 is better.
- **Commands:**
  - `python judge_tools.py status` shows how many rows are rated and whether the judge is aligned.
  - `python judge_tools.py measure` measures the judge's agreement with you on the held-out half,
    and lists the cases where it disagreed.
  - `python judge_tools.py tune` is the automatic tuning. The model rewrites the judge's
    instructions from the cases it got wrong, and each rewrite is scored on the tuning half. The
    best rewrite is kept only if it does no worse on the held-out half, which the tuning never
    sees.
- **Aligned** means: at least 10 held-out rows, accuracy at least 80%, Cohen's kappa (agreement
  beyond chance) at least 0.6, and the same model that was measured. The result is saved in
  `data/evaluation/judge_state.json`.

## 4. Head-to-head ranking (tournament)

- When the judge is aligned, it compares up to five lab ideas, and up to five released insights,
  in every pair. Each pair is asked in both orders, and a winner counts only when both orders agree.
- Items are then ordered by wins. The report records this under
  `analysis_metadata.judge_ranking`, and each insight records its score.
- Until the judge is aligned, it is not used and the order is unchanged.
- The judge never blocks or removes an insight, so it cannot make reports less frequent.

## Tests

- 9 new tests in `tests/test_v11_judge_and_inputs.py`. They use stub models, so no API key is
  needed.
- Three older tests that pinned the search count (6) or the list of search types now expect 7
  searches and the "primary" type.
- The full suite has the same 68 failures and collection errors as before, with none added.

# v12: computed gaps, rule-based stitching, fact brief, base-rate forecasts (16 Nov 2026)

These are from the research report "Improving Insights, Leverage and Forecasts in AI Event
Intelligence". Only the changes that fit the existing code are made; some of what the report
recommends was already in place (noted below).

## 1. Computed gaps (`services/delta_extractor.py`, new; no model calls)
- Code finds the surprises a reader can check, before any model is called:
  - date gaps inside one development, e.g. "in June" to "10 September": about 3 months;
  - a date mentioned in a record against the date the record was published (the breach insight
    you approved was exactly this);
  - two amounts of the same kind that differ by at least two times.
- These go to the main generator ("COMPUTED GAPS ... prefer an insight that explains one of
  them"), to the lab's concrete-facts step and to every lab generation round. Each gap names the
  facts or evidence IDs it comes from. The gap is a fact; why it happened must be written as
  inference.

## 2. Stitching decided by code (`strategic_hypothesis_lab.py`)
- A lab thesis that joins different developments is kept only when the developments share a
  named actor, or when the fact it cites as the link names an actor of each development.
- The model's own link claim is no longer trusted on its own. Developments' actors now travel
  with the lab's facts (`editorial_briefing.select_facts`).

## 3. Fact brief instead of nothing (tiered release)
- Every report now carries `computed_gaps`, with the evidence IDs behind each gap.
- When no insight is released, the dashboard shows them under "Fact brief: gaps the sources
  show", so the run still gives its strongest checkable finding.

## 4. Leverage as concrete positions (generator instructions)
- The claim check already treats leverage the way the research recommends: control is a fact,
  dependency must follow from the facts, and incentives are labelled assumptions.
- New in the instructions: "controls" must be a position a source documents. That is, who can
  block access (a licence, export control, API term or clause), who knows first (which party
  detected or received the information, and when), or who sets the rule.
- The dependent must come with how few alternatives it has: the other options the sources name,
  or "the sources name none". The leverage fields are unchanged, so every check still works.

## 5. Forecasts get a starting probability from the base rate (`services/forecast_store.py`)
- The forecast format already had a yes/no question, a deadline, resolution criteria, a base
  rate and ICD 203 likelihood words. But the model usually left the probability empty, so only 3
  forecasts were scorable in the ledger.
- Now, when the model gives the precedent counts with their sources but no number, the code
  computes (outcome cases + 1) / (comparable cases + 2). For example, 2 of 3 gives 60%. The basis
  is stated, so the forecast can be scored with a Brier score when it resolves.
- Not done:
  - several model samples per forecast: each sample is another model call against the call
    limit;
  - automatic resolution: the ledger deliberately allows no model-decided outcomes. Watch items
    are still followed up automatically, as before.

## 6. Red team: three targeted questions (`agents/red_team_agent.py`, v4.1)
- Is the lead fact really stated by a cited source?
- Do the premises come from unconnected developments?
- If the weakest step were false, would the conclusion still hold?

## 7. Judge (`services/insight_judge.py`, `judge_tools.py`)
- Your six verdicts are built into the code, matched by row number and date. They are used only
  where your ratings file has no rating of its own, so the ratings file never has to be replaced.
- Aligned now also needs at least 3 rated pass and 3 rated fail in the held-out half, and
  balanced accuracy of at least 80%. Balanced accuracy is the average of how often the judge is
  right on passes and on fails, so a judge that fails everything cannot look good.
- `python judge_tools.py suggest` lists the unrated insights most worth rating next, likely passes
  first, to grow the few positive examples.

## Already present, not changed
- Claims are checked against all of their cited evidence together, not sentence by sentence.
- Partly supported lab ideas are narrowed and checked again.
- Pairwise comparisons are asked in both orders.
- ICD 203 likelihood words are shown on the dashboard.
- The forecast ledger computes Brier scores.

## Tests
- 10 new tests in `tests/test_v12_gaps_leverage_forecasts.py`.
- Two earlier tests were updated for the stricter rules: the linked-developments example now
  names a real link, and the alignment example has pass and fail counts.
- The prompt version is `strategic-inference-v7.11.0-computed-gaps-reader-standard`.
- The full suite has the same 68 failures and collection errors as before, with none added.

# v12.1: fixes found by a simulated deep run (18 Nov 2026)

## How the run was done
- A full deep run of this code on the 106 saved October articles (157 events, 458 evidence
  records), with every model call answered by Claude through the app's own file proxy (the
  gemini_llm_service proxy mode).
- Not covered: news download and gap research, which need the internet and Gemini's Google search.
- Outcome: abstained, with no insight released. The generator was given 24 of the 458 records,
  mostly unrelated funding rounds. The lab's 4 ideas scored 5-6 out of 10 against its 7 out of 10
  bar.

## Fixes
1. **Website navigation text is no longer an event.** Examples: "Read more here about its
   fundraise ...", "READ MORE | MY STORY | ...". One such line was a top development. There were
   8 among the 1,620 saved events, with no false matches (`_is_page_boilerplate`, at event
   admission).
2. **Computed gaps reached the generator empty.** They were computed from the raw record's short
   excerpt instead of the wording the model sees. They are now computed from the digest wording,
   grouped by incident.
3. **A computed-gap route past the two-record pair rule.** In deep mode, every insight had to sit
   on a pre-built pair of records from different actors and sources
   (`deep_candidate_requires_coherent_support_cluster`), so a single-incident finding like the
   breach delay could never be released. An insight that cites every record of a computed gap,
   plus at least one more record, now counts as linked (reason `computed_gap:<kind>`). It may rest
   on a single source.
4. **No amount gaps from headline roundups.** Amounts are compared only within one sentence that
   holds exactly two of them.
5. **The allowed event IDs no longer cut off events the shown evidence cites.** That list was
   capped at 60 entries.
6. **Leverage claims are no longer built from sentences.** When the model writes "the sources name
   no party ..." in the dependent field, or "no record states ..." as an incentive, no garbled
   claim is created to fail the check. The dependent field is a name only, with alternatives in
   their own field.
7. **Actor moves:** texts are shortened at word or sentence boundaries, not mid-word, and a move
   and its reason are joined as one sentence.

## Tests
- `tests/test_v12_1_simulation_fixes.py` (4 tests).
- The full suite has the same 68 failures and collection errors as before, with none added.

# v13: stories chosen by insight potential, deep per-story evidence, several insights, quality gates (18-19 Nov 2026)

## Why runs kept producing nothing, although the "search more around a thin story" fix was in place
- **The follow-up searches went to the wrong stories.** Stories were ranked by how much coverage
  they had, so widely copied funding rounds came first. On 14 Nov the searches went to two funding
  rounds and a foundation grant.
- **What the searches found was cut away again.** The generator's evidence took at most 2 records
  per story across about 10 unrelated stories, and only events behind a story's few chosen facts
  counted as part of it.
- **The per-story analysis never ran when the main generator returned nothing.** That is the case
  it was built for: the run abstained before reaching it.
- **A deep run could release at most 1 insight.** This was a temporary "MVP" setting, never raised.
  Exploration also stopped at the first release.
- **The lab's prompt still told the model to discard its own ideas scored below 7 out of 10,** a
  month after the code stopped filtering by that score. A simulated run's lab returned nothing.
- **Evidence records carried no publication date,** so the breach delay ("happened in June ...
  notified earlier this month") could not be computed.

## Changes
1. **Insight potential** (`services/insight_potential.py`, no model calls). A story scores for an
   official actor, incident or enforcement language, a computable gap and change against a
   baseline. It loses points when it is funding-only or launch-only (at least three quarters of its
   sentences). This score now ranks the developments, the follow-up search targets and the
   per-story exploration. A single event with an official actor and incident language qualifies for
   follow-up searches. On 10 Sep - 25 Oct news:
   - the top stories went from Birmingham Airport, an FBI keynote and a funding round;
   - to EU AI Act fines, the Australian breach and the FTC probe.
2. **Depth per story.** The top 3 developments get up to 8 records each (different sources first),
   up to two thirds of a 36-record packet. Every event of a development carries its rank.
   Near-duplicate sentences (syndicated copies) are merged before the packet is filled.
3. **Per-story exploration** groups events by verified clusters only, not by theme buckets such as
   "ai_general". It ranks stories by insight potential and keeps up to 2 candidates per story. It
   now runs when the main generator returns nothing, and continues until the run's limit.
4. **Up to 4 insights per deep run** (`EVENT_INTELLIGENCE_DEEP_MAX_INSIGHTS`, 1-8; was 1). Up to 5
   stories are explored (was 3). Every insight still passes every check.
5. **The lab** returns every idea that is neither a restatement nor speculation, with honest scores,
   and the code ranks them. The prompt no longer contradicts itself ("cover every lens" against
   "do not pad").
6. **Dates.**
   - Evidence records carry `source_published_at`.
   - The gap calculator reads timestamps such as "2026-09-24T11:52:32".
   - It reads relative dates: "earlier this month", "last month".

   The breach record now yields "'in June' was reported in a record published 2026-09-24: about 3
   months later".
7. **Earlier coverage** is cut at a sentence end, not mid-sentence.
8. **The topic box** defaults to "AI governance and regulation".
9. **Six governance and policy feeds** are added to `config/news_feeds.txt`. A feed that fails is
   skipped.

## Stopping old problems from coming back
- **`tests/test_v13_quality_regression.py`** runs on the saved news in `data/event_intelligence.db`,
  with no model calls. Each test pins an owner decision as an outcome:
  - the breach story is chosen for deep analysis (canary);
  - the top stories are not funding rounds;
  - exploration starts with high-potential stories;
  - the top story reaches the generator with at least 6 different records and no repeats;
  - several insights are allowed and exploration continues;
  - the lab prompt and code agree;
  - the breach delay is computed from the saved article.
- The canary was checked against the old ranking: it fails there and passes now.
- **`services/run_quality.py`** computes quality gates and a funnel for every run and saves them
  in the report's analysis metadata. Gates: several insights, no funding-only top stories, and
  exploration ran when nothing was released. A failed gate is logged as a warning.
  `python -m tools.run_quality` prints them for the latest report and exits 1 when a gate failed.

## Tests
- 8 new tests in `tests/test_v13_quality_regression.py`.
- Updated tests:
  - the old exploration count (3);
  - "stops at the first release";
  - the sample clusters now marked verified.
- Full suite: the same 68 failures and collection errors as before, none added.

## v13 additions (19 Nov 2026): bugs found as the simulated run reached the final checks
These are why the breach-delay insight failed after it was generated.
1. **The quality check could not see the generator's citations.** The generator stores them as
   `supporting_evidence_ids`, but the check (`insight_quality_service`) read only `evidence_ids`.
   An insight citing 10 records was marked "No supporting evidence records are attached" and sent
   to repair.
2. **A "Watch for" line turned a finding into a forecast.** The writing standard puts a signpost
   line on every insight, so the breach delay was labelled "prospective". It was then blocked for
   lacking feasibility research (`final_quality_prospective_feasibility_1_of_4`). Now an insight is
   treated as a forecast only when it predicts something outside its "Watch for" lines.
3. **The overreach check flagged dates as invented numbers.** "24 September" (from the article's
   publication date) and "September 24, 2026" were flagged. Days and years of written dates are now
   exempt.
4. **Version labels were listed as event IDs.** "EVENT-DATES-V1" was among the allowed event IDs.
   Only real event IDs are listed now.
5. **A number record's unit was repeated** ("fine percentage 3% %"). Number records now also show
   their source sentence.
6. **"Since August 2025" was treated as a delay.** Dates after since/until/by/from describe a period,
   not a late report, and are no longer computed as delays.

Simulated run state: the main generator wrote the breach-delay insight from the computed gap, and it
now passes the final quality check (it failed before because of 1-3). The run was stopped by a usage
limit before the release decision, so the number of released insights is not yet measured.

**Tests:** 11 outcome tests in `tests/test_v13_quality_regression.py`. Full suite: the same 68
failures and collection errors as before, none added.

# v13.1: any topic (19 Nov 2026)
The app serves any topic, not only AI governance.
- **`insight_potential.score(..., topic=...)`.** The funding-only and launch-only penalties apply only
  when the topic is not itself about funding or launches. For "startup funding in India", funding
  rounds are the story. The other signals are topic-neutral: official actors, incidents and
  enforcement, change and delays, computed gaps. The topic is passed to story ranking, follow-up
  search targets, exploration and the quality gates.
- **The topic box is no longer prefilled.** Its help text explains what makes a topic yield insights:
  a field with several active companies or regulators, in a few words. Too broad fills the run with
  unrelated funding and product news; too narrow leaves too few events to compare.
- **`CLAUDE.md`** (new, project root) gives the instructions that Claude Code reads at the start of
  every session: the objective, a definition of done that requires the outcome tests and
  `tools.run_quality` output, and the rules past bugs broke.
- **Tests:** 1 new test (12 in `tests/test_v13_quality_regression.py`). Full suite: no new failures.

# v13.2: cluster searches built for insights, for any topic (19 Nov 2026)
Clusters group a topic's news into stories, and the strongest clusters get targeted searches. That
is what lets a broad topic work. The searches now look for what hidden insights and next moves are
built from, written about each cluster's own subject, never the broad topic:
- **Round 1:** the original document or official statement (filing, notice, ruling, bill, contract,
  announcement); the dates (when it happened, when it was disclosed, deadlines); the official, legal
  or regulatory response.
- **Round 2:** other companies, governments or countries facing the same thing; the closest earlier
  case (precedent) and how it turned out; criticism, delays, reversals or disputed numbers.
- **Later rounds:** what the main actor said it will do next, or a deadline or vote still to come;
  the numbers; the newest reports.

Before, the angles were generic business angles ("customers", "competitors", "newest reports"),
which mostly returned more coverage of the same news. The backup template (used when no model is
available to write queries) follows the same angles. The prompt version is
`cluster-queries-v2-insight-angles`.

**Tests:** 1 new test (13 in `tests/test_v13_quality_regression.py`). Full suite: no new failures.

# v13.6: several distinct stories explored, copies of one story merged, honest quality gates (20 Nov 2026)
Found by reviewing the code and a simulated deep run on the saved corpus (10 Sep - 25 Oct 2026).
- **Every top story gets its own reading.** Exploration read at most two stories, so its limit of 5
  never came into play and a run could not reach several insights. Now each top-ranked story (by
  insight potential) gets its own single-story reading until the limit is reached
  (`_development_combinations`).
- **Copies of one story are merged** (new `services/same_story.py`). One story reported by several
  outlets arrived as several "stories" (the OpenAI / Australia breach as about ten), so exploration
  spent its slots on the same story. Two events are the same story when they share rare words
  (weighted by how rare each word is in the run), at least four words and at least two names; outlet
  names at the end of titles ("- SiliconANGLE") and bylines ("by Maria Deutscher") are ignored. A
  size guard (25 events, or 4% of the run) stops chaining. On the saved corpus the breach becomes one
  10-event story with no unrelated item. A first attempt that merged on one or two shared capitalised
  words was rejected: it built a "China" story mixing BRICS, a coal deal and a funding round.
  Known limits: a lone sentence with one name ("Despite the breach happening in June, Albanese
  said...") stays separate and can take one exploration slot; interview write-ups from one outlet
  that share its hosts' names are grouped together (low insight value).
- **Second route for single-story readings.** When no context record (rule, deadline, precedent)
  applies, the model derives the insight from the story's own records: a computed gap listed in the
  prompt, or two records that do not reconcile. In the simulation, three stories returned nothing
  because only the context-record route was offered.
- **No second opinion after an empty refinement call.** A refinement-stage call (exploration, repair
  or alternative candidate) that returns no candidate is not asked again; it doubled the calls for
  every story with nothing to say. Rejected candidates are still repaired.
- **Quality gates computed after the release decision.** The run-quality gates were computed before
  the release decision, so a run whose insights were then withheld still reported them as passed.
  They are recomputed in `_persist_report` with the withheld insights removed
  (`quality_gates.computed_after_release_decision = true`).

**Tests:** 15 outcome tests in `tests/test_v13_quality_regression.py` (2 new: several distinct
stories with one coherent breach story; outlet names and bylines do not merge unrelated funding
rounds, and no story exceeds the size guard). Full suite: the same 67 failures and collection errors
as GitHub 113edb6 (missing packages in the test machine), none added.

# v13.6.1: no story lost when copies of one story are merged (20 Nov 2026)
Review fix to v13.6. A group could belong to two stories (one shared with a larger group, one with a
smaller group). The smaller group was copied into the middle group after the middle group had
already been merged into the larger one, so its events were lost from exploration. Groups are now
joined transitively (union-find over group keys) and each merges straight into its final group.
**Tests:** 1 new test (16 in `tests/test_v13_quality_regression.py`); it fails on v13.6 and passes now.
Full suite: no new failures.

# v13.7: call budget and run time that allow several insights (20 Nov 2026)
Found by checking the 14 Nov run's call counts (data/run_costs.jsonl) against the budget code.
- **Optional work stops when its calls would be refused, not at 85% of the cap.** The ceiling
  refuses an ordinary stage once only the calls held for the hypothesis lab and the final checks
  remain (cap 260: after 160 calls), but the insight loop believed it could start more work until
  221 calls; every exploration story started in between failed on its first call. A stage with its
  own reserve (the briefing) was, in turn, stopped at 85% although its calls were held for it.
  `_call_cap_exhausted` now asks `gemini_llm_service.calls_available()` - the calls THIS stage can
  still make - and does not start optional work with fewer than 15
  (`EVENT_INTELLIGENCE_MIN_CALLS_OPTIONAL_WORK`).
- **Calls held for the stages after the insights** (focus-company research, briefing, actor moves,
  judge): 70 (`EVENT_INTELLIGENCE_AFTER_INSIGHTS_RESERVED_CALLS`, at most 20% of the cap), only
  when the cap is at least 480. Below 480 the insights keep priority, as before. The leftover goes
  back to the pool once those stages are done.
- **Deep run time limit 2400 s -> 4800 s** (`EVENT_INTELLIGENCE_DEEP_MAX_RUNTIME_SECONDS` still
  overrides it). The 14 Nov run, with one insight, already stopped actor moves and focus research on
  "time_budget"; checking each extra story's insight takes about 3-4 minutes.
- **Recommended cap for a deep run: 480 calls** (`EVENT_INTELLIGENCE_MAX_GEMINI_CALLS=480`). Basis,
  14 Nov run: pipeline 74, insight checks about 18 calls per candidate (92 for 5 candidates),
  precedent research 37, focus research 12, briefing 45, plus the lab (60) and final-check (40)
  reserves. Several insights need about 8-10 candidates checked. A lower cap still works; the run
  logs a warning and explores fewer stories.

**Tests:** 1 new test (17 in `tests/test_v13_quality_regression.py`). Full suite: no new failures.

# v13.8: a lone sentence about a story joins that story (20 Nov 2026)
- **`same_story._lone_reports_to_attach`.** A one-sentence report ("Despite the breach happening
  in June, Albanese said the tech giant only notified the government...") was too short to pass
  the same-story pair test, so it stayed a story of its own and took one of the five exploration
  slots (about 15 calls) for a story already being read. A lone report now joins a story of at
  least three events when: it names one of that story's core names (in at least half of the
  story's events, and with at least 80% of the name's mentions in the run inside that story - so
  "Albanese" counts, "Microsoft" or "American" do not); exactly one story qualifies; and at least
  25% of its weighted words occur in the story, including two uncommon non-name words ("breach",
  "incident"). On the saved corpus this joins exactly two breach reports and nothing else; the
  closest rejected cases scored at most 0.22. The breach is now one 12-event story and takes one
  exploration slot.

**Tests:** 1 new test (18 in `tests/test_v13_quality_regression.py`); it fails on v13.7 and passes
now. Full suite: no new failures.

# v13.8.1: focus research sees the calls held for it; call-budget tests (20 Nov 2026)
Review fix to v13.8. The early focus-company research decides whether to run from the calls it can
still make, but it ran outside its own path, so the calls held for it (the after-insights reserve)
counted as held for others and it was skipped although its calls were reserved. It now runs as
`focus_research` (`STAGE_PATHS`). **Tests:** 3 new (21 in `tests/test_v13_quality_regression.py`):
the whole budget at 480 calls (main path 310, optional work stops below 15, then the briefing 70,
lab 60 and final checks 40 all get their calls); focus research decides inside its own path (fails
on v13.8); no after-insights reserve below 480 (main path 160 at 260). Full suite: no new failures.

# v13.9: follow-up searches go to distinct stories, with insight angles in every round (20 Nov 2026)
- **One follow-up search slot per story** (`_distinct_story_targets`). The three clusters that get
  follow-up searches were the top three by insight potential, but copies of one story can sit in
  different clusters (each a single event). On the saved corpus the top eligible clusters held the
  FTC story twice and the breach twice. Each story now gets at most one slot (same-story test:
  `services/same_story.py`), so the slots reach three different stories.
- **Backup query template, rounds 3 and later.** When the model cannot write the queries, rounds 3+
  searched generic business angles ("launched", "partnership", "investment", "expands"), which
  return more product and funding coverage. They now follow the same angles as the model-written
  queries: the next step or deadline, the figures and timeline, the newest reports and responses.
- **"Disclosed" in a funding announcement is not an incident.** "Arceus Legal today disclosed that
  it has raised $17M" counted as incident language, so the story escaped the funding-only penalty.
  "Disclosed" next to funding words or "not"/"terms" no longer counts; a breach disclosure still does.

**Tests:** 3 new tests (24 in `tests/test_v13_quality_regression.py`); each fails on c71c735 and
passes now. Full suite: no new failures.

# v13.11: follow-up searches keep what they find (20 Nov 2026)
Found in the log of RUN-FF8F59D21FDD4ACDB17E5B8F (20 Nov, topic "artificial intelligence"). The
three stories chosen for follow-up searches were the right kind (a chatbot giving voters a wrong
deadline, Meta and Google losing control of agents, an assistant launch), and the searches found
24 on-topic events across 6 rounds - but only 1 was kept, and the searches stopped after 2 rounds
per story.
- **Why:** a new event counted only when the clustering, re-run on the grown corpus each round, put
  it in the target story's cluster, or when both carried the same mechanism or dependency tag. The
  three target stories were single-event clusters whose ids do not survive re-clustering, and most
  events carry no tags. Every other event was discarded - not added to the corpus at all.
- **Fix 1: follow-ups recognised by names.** A new event also belongs to the target story when it
  shares two distinctive names with it (or the target's actor and one distinctive name). A name is
  distinctive when it appears in at most 3 events or 10% of the corpus, so "OpenAI" or "Google" in
  an AI run do not tie unrelated stories together.
- **Fix 2: other on-topic finds are kept as context.** An event that passed the run's topic
  admission but is not part of the target story (a comparable case, a regulator's response
  elsewhere) is now kept in the corpus for the analysis, logged as `new_context_event_count`. It
  does not count as growth of the target story, so the stop rule is unchanged.

Still open, from the same log (not changed here): the precedent search reviewed relevant pages
(Reuters, March 2024: Google restricted Gemini's answers to election questions) but the review
model marked none as a past case; GDELT was rate-limited for all gap searches and NewsAPI only
covers the last 30 days, so precedent searches depend on Google search.

**Tests:** 2 new tests in `tests/test_cluster_expansion.py`; both fail on 368b421 and pass now.
Full suite: no new failures.

# v13.10 (included with v13.11): .env settings reach the run (20 Nov 2026)
Found in the log of RUN-FF8F59D21FDD4ACDB17E5B8F: no "gemini_call_cap" line, so the run had no
call ceiling although .env set EVENT_INTELLIGENCE_MAX_GEMINI_CALLS=480. The only .env loader
(agents/strategic_inference_agent.py) read the Gemini key and stopped. New services/project_env.py
loads every plain NAME=value line of the project .env at startup (the process environment wins;
values are never logged; not applied while pytest runs). The orchestrator calls it before its module
constants read the environment. **Tests:** tests/test_v13_10_project_env.py (2). Full suite: no new failures.

# v13.12: no insight shown twice; bot walls never saved as articles (20 Nov 2026)
Found in RUN-FF8F59D21FDD4ACDB17E5B8F (20 Nov) and the saved reports.
- **Insights earlier reports showed are not shown again** (owner: the breach-delay insight came back
  in about 12 runs). New services/earlier_insights.py reads the insights of earlier reports on the
  same topic (reports.sqlite3: hidden insights, lab theses, briefing implications) and the rating
  sheet (insight_review_90.csv). Word overlap does not catch these repeats: the 20 Nov candidate
  shared at most 22% of its weighted words with earlier versions of the same thesis. So the closest
  earlier insights by overlap are put to the model in ONE call that asks whether the new insight makes
  the same core claim in other words; a new fact that changes the earlier conclusion is not a repeat.
  Used (1) before any claim check in the release loop (reason `already_shown_in_earlier_report`; the
  next synthesis is told which insight it repeated), (2) on the lab's generated theses before
  evolution (funnel `repeats_of_earlier_reports`), and (3) in the lab prompt, which lists the 10 most
  recent earlier insights as "already shown". If the model fails, only near-verbatim copies are caught.
- **Bot walls are not articles.** "Federal Register :: Request Access", nature.com "Client Challenge"
  and psychologytoday "A quick browser check" were saved as articles. Their titles (checked whatever
  the page length) and wall hosts (unblock.federalregister.gov) now mark them as blocked, so the page
  is read through the Exa fallback instead.
**Tests:** tests/test_v13_12_earlier_insights.py (6) and 3 in tests/test_v13_3_exa_fallback.py.
Full suite: no new failures. Tests never read the owner's saved reports (conftest).

# v13.13: every run measured; Exa budget and logging; why a page gave no past case (20 Nov 2026)
From RUN-FF8F59D21FDD4ACDB17E5B8F (20 Nov) and the owner's request to measure each run.
- **Run metrics** (new services/run_metrics.py), computed where the report is saved, after the release
  decision; saved as `analysis_metadata.run_metrics`, logged as `run_metrics=` plus readable
  `run_metrics_summary |` lines, shown on the dashboard ("Run metrics" under the claim check) and
  printed by `python -m tools.run_quality` (`--last 5` compares runs). Groups: retrieval (sources,
  events kept by the topic check, research pages reviewed/kept, past cases, Exa pages/searches/units);
  insight funnel (checked, released, release rate, rejections by reason, repeats caught, lab theses);
  grounding (claim support rate = RAGAS faithfulness, citation coverage = ALCE, publishers per insight,
  share with a falsifier or watch signal); judge; cost (Gemini calls by stage, per released insight,
  run time). No model calls.
- **Exa per-run budget 300 -> 600 units** (about $0.60; the $5 monthly cap is unchanged). The 20 Nov run
  used 292 of 300 by mid-run. Every Exa page read, failed page and search is now logged, and a warning
  is logged once when the budget is reached.
- **Why a precedent page gave no past case.** The page review returns `case_note` (different mechanism,
  different entity, no stated year, no outcome...) and it is logged with the page in
  `gap_research_sources`. Reuters 2024 (Google restricting Gemini's election answers) was kept as a
  record but not as a past case on 20 Nov, and nothing said why.
- Not changed: skipping terms/policy pages before fetching. One of the four such pages on 20 Nov was
  relevant evidence (Google Cloud's generative-AI indemnity terms, for the "who bears the risk" question).
**Tests:** tests/test_v13_13_run_metrics.py (6). Full suite: no new failures.

# v13.14: computed-gap insights accepted, each explored story gets a repair (20 Nov 2026)
Both found in the insight stage of RUN-FF8F59D21FDD4ACDB17E5B8F (20 Nov). Exploration read four
different stories and wrote candidates; all were rejected, two of them by the code rather than the
evidence.
- **Computed-gap route in the non-obviousness check** (`services/non_obviousness.py`, version
  `non-obviousness-v5-computed-gap-route`; written as v13.11 but not part of v13.12/v13.13). The
  generator is told to build insights on computed gaps (the prompt's COMPUTED GAPS block, the v13.6
  second route), but test 1 accepted a one-story conclusion only when a context record (rule,
  deadline, precedent) was cited, so every such insight was rejected as
  `conclusion_single_development` - in this run "the public learned on 18 September that Google's
  Gemini agent breached three companies in May". A one-story conclusion now also qualifies when a
  date or amount gap is computed (`services/delta_extractor`) from its own supporting records. The
  plain-meaning, headline and expert-commentary tests still apply; the single-development ablation is
  skipped for this route (a gap computed from the story's records is supported by them by
  construction). One-story conclusions with neither a gap nor a context record are still rejected.
  (In this run the repeat check of v13.12 would also have stopped that candidate: it restates the
  breach-delay thesis shown before.)
- **One repair per explored story** (`_claim_supported_release`). The run-wide limit of extra
  attempts (`EVENT_INTELLIGENCE_DEEP_RELEASE_RETRIES`, 2) was used up by the first candidate's repair
  and alternative, so no explored candidate was ever repaired. The Forum AI election candidate - a
  new insight (procedural election questions slip past chatbots' election refusals, so models invent
  local deadlines) - failed on one premise ("Anthropic's Claude" where the source said "Claude") and
  was dropped. Each explored candidate whose failure is repairable now gets one repair of its own
  (logged as `exploration_repairs`), still bounded by the time and call budget.

**Tests:** 4 new (3 in `tests/test_v13_quality_regression.py`, 1 in
`tests/test_v6_21_4_search_coverage.py`); each of the passing-route tests fails on f37b1a5.
Full suite: no new failures.

# v13.14 review addition: repeats are checked across topics (20 Nov 2026)
The repeat check compared only with earlier reports of exactly the same topic text, so insights from an
"AI governance" run were not checked in an "artificial intelligence" run. Earlier reports of every topic
are now loaded, the same topic's first (so the prompt's "already shown" list still shows those); the
shortlist and the model call decide as before. **Tests:** test_v13_12_earlier_insights.py updated.

# v13.15: search results screened for real news before fetching; more Exa where free search is thin (20 Nov 2026)
From RUN-FF8F59D21FDD4ACDB17E5B8F ("artificial intelligence"): about a third of the 20 source slots went to
pages that mention the topic but report no event (the trailer for the film "Artificial", "Artificial
Intelligence for the Z80", Cambridge Dictionary's word of the year, a release-site post).
- **News-event screen** (new services/discovery_screen.py): after the topic filter and before any page is
  fetched, ONE model call per discovery search reads the headlines (site, headline, description) and names
  the results that do not report a concrete event (films, games, hobby projects, tutorials, reviews,
  listicles, dictionary/culture pieces, satire, access pages). Embedding relevance cannot do this: those
  pages are on topic. Fail-open (a failed call, or one that would drop everything, keeps all results);
  "when unsure, keep it". Dropped headlines and reasons are logged (`discovery_screen`) and saved in
  `source_discovery_screen`.
- **Exa top-up on the first search**: when fewer than max(max_sources, 12) news results remain, two Exa
  searches add results (new URLs only), screened the same way. Within the Exa free-credit budget.
- **Exa also when free search is thin**: research searches (gaps, precedents, challenge) now add Exa when the
  free providers return fewer than 3 results or one of them failed (GDELT was rate-limited on every gap
  search on 20 Nov while NewsAPI returned a few results, so Exa never ran for them). Before, only when
  they returned nothing.
**Tests:** tests/test_v13_15_discovery.py (5; real headlines from the 20 Nov run). Full suite: no new failures.

# v13.16: past cases no longer rejected for "different entity"; blocked stories read from another site (20 Nov 2026)
From RUN-4367E5FE6BE84506BBC92CBB (stopped when the Gemini prepaid credits ran out, 402).
- **Past cases.** The new case notes (v13.13) showed why no run has found a past case: the "SAME ENTITY"
  rule added on 20 Nov for name confusion (AMD Instinct vs the startup Instinct) was read as "a past case
  must involve the same actors". The 2018 ZTE ban reversal, the 2020 Huawei licence and the 2023 FTC
  investigation of OpenAI were all rejected as "different entity". The rule is now about name confusion
  only; a past case is expected to involve other actors and is judged on the mechanism, and its outcome
  may be its own resolution (ban lifted, suit settled).
- **Blocked by the site and by Exa.** Reuters answered 401 to the app and to Exa, losing three key
  stories (California sues OpenAI; Trump administration weighs forcing firms to disclose Chinese AI use;
  panel meeting scrapped). When both fail, the headline words in the URL are searched in Exa and the
  first report of the same story from another site is read (`retrieval_mode: exa_alternate_coverage`,
  `alternate_coverage_for`). It passes the same evidence checks. Within the Exa budget.
- Not changed: the Federal Register document over 35,000 characters is still skipped (deliberate limit on
  local extraction).
**Tests:** tests/test_v13_16_run_4367_fixes.py (4); test_v92 and the Exa fallback test updated. Full suite: no new failures.

# v13.17: Google search as the last resort for a blocked story (20 Nov 2026)
Owner: when a site blocks the app and Exa, and Exa cannot find the story elsewhere, use Google.
Chain for a page that cannot be read: (1) the publisher's page directly; (2) the same page through Exa;
(3) the same story on another site, found by Exa search on the headline words in the URL; (4) only when
Exa found no other site (Exa off, budget used, nothing found), the same search through Google (a capped
Gemini Google-Search helper of its own, default 8 searches a run, `EVENT_INTELLIGENCE_ALTERNATE_GOOGLE_SEARCHES`;
separate from the 30 research searches); (5) the GDELT context fallback. Another site's page is read
directly first, then through Exa. The source is marked `alternate_coverage_for`, `alternate_found_by`
(exa or google) and passes the same evidence checks. Google search uses Gemini: it counts toward the
call cap and needs Gemini credits (5,000 free Google queries a month on Gemini 3, then $14 per 1,000).
**Tests:** 4 more in tests/test_v13_16_run_4367_fixes.py (8). Full suite: no new failures.

## v13.18 (22 Nov 2026) - call budget after RUN-ACC0E1ED

RUN-ACC0E1EDB8AA42C192CCA5A5 (replay of RUN-4367, 480-call cap) used 285 of its 428 Gemini calls on
one-claim support checks (Flash-Lite, each resending the same ~1,500-token instructions). The stages
after the insights ran short: actor moves had 19 of 24 claim checks refused, the pairwise judge did
not run (judge_unavailable), the red team and report grounding fell back to their no-call checks.

- services/grounding_service.py: ground_claims sends up to 6 claims per request
  (EVENT_INTELLIGENCE_GROUNDING_BATCH, 1 = old behaviour). Same instructions, each claim with only
  its own evidence, same validation. A claim the batch does not answer validly is checked alone, so
  batching never changes what is accepted. `batched_checks()` does the same for callers that check
  claims one at a time on purpose (briefing, actor moves: one bad check must not void the rest).
  Only on the Gemini classifier; a supplied classifier (tests, local model) is unchanged.
  Log line: grounding_batched claims=N batches=B answered=A.
- research_orchestrator_service: after-insights reserve 70 -> 100 (max share 0.25); when it is
  released after the lab, up to 15 calls stay held for the judge (it ran after the release and found
  none left).
- Not in this version: precedent search (0 past cases again; poor retry queries) and feeding
  "already said by the sources" back into insight generation (5 of 7 candidates restated sources).
- tests/test_v13_18_grounding_batch.py (10 tests); reserve numbers updated in
  tests/test_v13_quality_regression.py. Full suite: same 55 failed / 6 errors as before (stale tests,
  missing libraries), 10 more passed.

## v13.19 (22 Nov 2026) - aimed at original insights (research report of 22 Nov)

RUN-ACC0E1ED released 0 original insights: 5 of 7 candidates restated their sources or rested on one
development, one story (California v. OpenAI) took 3 of 4 exploration slots, and 0 past cases were
accepted although the searches found good ones (Kia/Hyundai public-nuisance suits, Bonta v. Meta,
SEC v. SolarWinds) - the page reviewer rejected them for different actors or sector.

- services/story_families.py (new): one model call per run groups developments that are one story
  (an incident and the lawsuit about it, worded differently), joined before slots are given out, so
  each slot reads a different story. Word overlap could not see this (measured on the RUN-4367
  checkpoint: lawsuit vs incident 0.11, lawsuit vs an unrelated Nvidia item 0.16). Key-event discovery
  (EMNLP 2023 Findings) uses the same split: cheap candidates, an LLM decides same event / follow-up.
  Fail-open; log line story_families=...
- Exploration prompt gets an EXPECTED VIEW block: the run's published-analysis records and the
  developments' own reports, with the rule that the conclusion must not be stated by or follow
  directly from any of them (SciMON, ACL 2024: compare with retrieved prior work, ask for something
  significantly different).
- Precedent page review: compare ROLES not names, with four worked examples (Kia/Hyundai ACCEPT, Meta
  partial, FTC antitrust REJECT, SolarWinds ACCEPT); a case without its outcome on the page is still a
  case (the follow-up search looks for the outcome). Gentner, Rattermann & Forbus 1993 (surface vs
  relational similarity); Zheng et al. NeurIPS 2023 (few-shot raises judge consistency 65% -> 77.5%).
- Precedent retry query: the development is first written as a role-based mechanism, then one case
  with a known result is named and searched with a result word (settlement, ruling, ...).
- Claim-check batch 6 -> 4 (Cheng et al. 2023: drops "often occurring at b=6").
- Not verified offline: whether Gemini now accepts the logged precedent pages and whether the expected
  view lowers the restating share. Both need model calls; the story-family join is verified on the
  checkpoint (the lawsuit story gets 1 of 5 slots, was 3).
- tests/test_v13_19_originality.py (12 tests). Full suite: same 55 failed / 6 errors, 22 more passed.

## v13.20 (22 Nov 2026) - what makes the app worth reading over the news (research report of 21 Nov)

Readers trust news at 37% and AI chatbot answers at about 20% (Reuters Institute DNR 2026); summaries
are commoditised (Particle, Ground News, deep-research tools). The report's conclusion: the app's only
defensible difference is verified originality plus a public, scored track record - and a reader must
be able to SEE both.

- services/proof_line.py + dashboard: one line under every insight - whether it is stated by any of
  the N sources read, how many stories and publishers it combines, claim support a/b, how many steps
  are assumptions, whether the contrary-evidence search finished, the open forecast and its deadline.
- Dashboard: original insights first; findings their own sources already state are shown apart under
  "Already in the coverage (background, not counted as insights)". RUN-ACC0E1ED's two shown findings
  were of this kind and looked like insights.
- services/reader_ratings.py + dashboard: two yes/no questions per insight, "New to me?" and "Would I
  act on it?" (binary, Husain/Yan), saved to data/reader_ratings.jsonl.
- services/track_record.py, pages/3_Track_record.py, tools/audit.py: runs, runs with an original
  insight, abstention share, unique originals, forecasts made/resolved, Brier score, reader shares
  with 95% intervals - each with its credibility threshold (100 resolved forecasts, MacKay 2025; 50
  ratings = +/-14 points). Audit of this folder on 22 Nov: 68 runs on 1 topic, 22 with an original
  insight, 3 forecasts made, 0 resolved, 0 ratings.
- Note: replays never record forecasts (`if not replay`), so the track record grows only from live
  runs; reports saved before v6.30.2 carry no "already in the coverage" label and count as original.
- tests/test_v13_20_reader_value.py (6 tests); dashboard and track-record page rendered in Streamlit's
  AppTest without errors on the 22 Nov report.

## v13.21 (22 Nov 2026) - checking stages off the call cap

- Actor moves, the pairwise judge and the final checks (report grounding, red team) no longer count
  against the shared Gemini call ceiling and have no limit (services/gemini_llm_service.set_own_limit;
  optional EVENT_INTELLIGENCE_ACTOR_MOVES_MAX_CALLS / _FINAL_CHECKS_MAX_CALLS / _JUDGE_MAX_CALLS set
  one). In RUN-ACC0E1ED the ceiling cut 19 of 24 actor-move claim checks - never checked, so possibly
  the best moves - stopped the judge and pushed the red team and report grounding to no-call checks.
  These stages check a fixed list once, so without a limit they cannot loop. The shared ceiling still
  bounds the exploration and repair loops; its reserves are now lab 60 + briefing/focus 70.
- Contrary-evidence Google searches per run 24 -> 60 (both shown findings had an incomplete search;
  Google grounding has 5,000 free prompts a month).
- tests/test_v13_21_checks_off_the_cap.py; reserve numbers updated in two older tests.

## v13.22 (22 Nov 2026) - the editor's bar; Exa caps off

- services/par_check.py: before an ORIGINAL insight is released, one model call judges it against the
  user's own labelled examples (data/insight_review_90.csv: 4 approved, 4 rejected shown as examples)
  and a rubric from ICD 203 and the reader standard: beyond the sources, a specific mechanism, a
  consequence for a named actor, a checkable dated signal, plain substance, every step earned. Below the
  bar: not released, one repair with the missing element; if the judge cannot answer, the insight is
  held back (a quality bar does not fail open). EVENT_INTELLIGENCE_PAR_CHECK=0 turns it off.
- tools/calibrate_par.py: scores the judge on the user's held-out labels (true-positive and true-negative
  rates separately, Husain) before it is trusted - about 40 Flash calls.
- services/exa_contents.py: per-run and monthly Exa caps off by default. RUN-ACC0E1ED had 33 searches
  refused by the 600-unit run cap while $1.42 of the free credit had been spent; with no payment
  method Exa cannot charge (it stops at 402), so the caps only cost research. Env settings bring one back.
- tests/test_v13_22_par_check.py (6). Full suite: same 55 failed / 6 errors as before.

## v13.23 (22 Nov 2026) - variant view generator; the run checks itself against the objective

The objective: original insights a reader rates at par with publications that sell original analysis.
RUN-ACC0E1ED: 5 of 7 candidates restated their sources, forecasts ran 9-16 months, the briefing lines
were what any reader would guess. The generator prompt already asked for leverage, the outside view and
a forecast, but in one call for one candidate, with no statement of what readers already believe.

- services/variant_view.py, wired into each exploration slot:
  1. CONSENSUS (1 call): what informed readers of these reports already believe and expect next.
  2. The generator gets that consensus and is asked for up to THREE different variant views: the claim,
     the constraint the consensus ignores (Papic: political, economic, legal, geopolitical, time), a
     cited number, a named actor's forced move, a yes/no call resolvable in 2-12 weeks, and what you
     would see if the consensus is right instead (Steinhardt's variant perception; Marks's second-level
     thinking).
  3. Structure gate (no call): no number, no named actor, or no call within 14-84 days -> dropped.
  4. Pairwise tournament in both orders (co-scientist style) -> the winner goes to the claim-support,
     non-obviousness and editor's-bar gates.
  About 4 extra calls per slot (1 consensus + up to 6 pairwise judgments).
- services/run_metrics.py: first summary line of every run is "Objective MET / NOT MET": original
  insights that passed the editor's bar AND carry a call checkable within 12 weeks. MET needs >= 1.
- EVENT_INTELLIGENCE_VARIANT_VIEW=0 turns the variant stages off.
- tests/test_v13_23_variant_view.py (8). Full suite: same 55 failed / 6 errors as before.
- NOT verified: whether Gemini now writes insights at the bar. That needs the calibration of the
  editor's bar (tools/calibrate_par.py) and one live run; the run log's Objective line reports it.

## v13.24 (22 Nov 2026) - research report "Making AI Event Intelligence's insights match the best original-analysis publications"

Built from the report's implementation spec (stages A-H inside each exploration slot):
- A. Consensus MAP: 3-5 cited, dated claims of what coverage and analysts already believe, from the
  slot's records plus one Google-grounded search for published analysis (CONS-n ids, up to 10 a run,
  EVENT_INTELLIGENCE_CONSENSUS_SEARCHES). Also names search terms for primary records.
- B. services/primary_data.py: Federal Register (rules, comment-close and effective dates), SEC EDGAR
  full-text search (who filed which form when; SEC_USER_AGENT in .env recommended), CourtListener
  dockets (only with COURTLISTENER_API_TOKEN). Free APIs, not Gemini. Added as citable "numbers"
  records to the slot and the run, so the gates check what cites them. EVENT_INTELLIGENCE_PRIMARY_DATA=0 off.
- D. The generator must name which CONSENSUS[n] each candidate contradicts or refines, use a DIFFERENT
  lens per candidate (Papic constraints; Thompson value chain; follow the money; Green & Armstrong
  structured analogy), prefer primary-record dates and numbers, and make a 2-12 week call with a named
  resolution source; thesis in at most 35 plain words.
- E. Plain-language check (no call): thesis over 35 words or coined labels from the user's own labels
  ("structural asymmetry", "blind spot", ...) -> dropped.
- F. Novelty against the consensus map (1 call each, SciMON idea): restates it -> dropped.
- G. Pre-mortem (Klein; 1 call each): a likely failure reason already in the evidence -> dropped.
- H. Tournament (unchanged). Run line renamed "Objective (estimated, not proven ...)".
- try_variants.py: stage test of A-H on a saved run (no news retrieval), hard call ceiling.
- Not done from the spec: replacing the strategic-inference prompt itself with short per-lens calls
  (its output schema feeds every gate; kept, with the variant instruction appended); Green & Armstrong's
  mechanical base-rate rule; history-embedding novelty; retiring the hypothesis lab; briefing lines
  drawn from the winner. Tests: tests/test_v13_24_quality_stages.py (6). Full suite: same 55/6 as before.
- v13.24 also (user's direction, 22 Nov): (1) EVIDENCE FIRST - in each exploration slot a candidate is
  dropped before any judging unless every premise cites a record and its copied quote was found in an
  evidence record (quote_first's exact-substring check; no model). The old failure - an insight
  written first and found unsupported by the claim gate later - now stops at the cheapest point.
  (2) OUTSIDE JUDGE - services/outside_judge.py: novelty, pre-mortem, the tournament and the editor's
  bar (and tools/calibrate_par.py) are judged by a different model family: an open-source model on the
  user's own Ollama (localhost:11434, OpenAI-compatible endpoint; OUTSIDE_JUDGE_MODEL, else the first
  installed non-Google model - Gemma is excluded as Gemini's family). Gemini only generates. Without a
  running Ollama the run falls back to Gemini and logs "self-judged:gemini". Huang et al. ICLR 2024
  (self-correction without external feedback degrades), Zheng et al. NeurIPS 2023 (self-enhancement
  bias). tests/test_v13_24_outside_judge.py (4).

## v13.25 (22 Nov 2026) - every draft insight stays visible, with what it needs

User's rule: the run must produce insights that can be made better. Two ways candidates disappeared:
RUN-ACC0E1ED's 7 candidates were folded away under the two source-backed fallback findings (the
section opened only when nothing at all was released), and from v13.23 the exploration stages
(evidence first, structure, plain language, novelty, pre-mortem) drop variants before the claim check,
so they never reached the list of checked candidates and left no trace in the report.

- research_orchestrator_service `_variant_select`: a dropped variant's full text is kept in the run log
  (900 characters, was 160).
- dashboard: the section is now "Draft insights - written by this run, not verified, and what each one
  needs". It is open unless an ORIGINAL insight was released (a source-backed fallback no longer folds
  it away). It lists the candidates the claim check rejected and the variants dropped earlier, each with
  what it needs in plain words: "a call due within 2-12 weeks (its call is 340 days out)", "fact 2 quoted
  word for word from a source", "something the coverage does not already say", and so on.
- tests/test_v13_25_drafts.py (3).

## v13.25b (22 Nov 2026) - the quote rule no longer drops candidates

- The v13.24 evidence-first rule dropped a candidate in its exploration slot when a fact's copied quote
  was not found word for word in a source. That repeated the old failure - an insight thrown away
  instead of sourced - and it removed the candidate before the claim gate, whose challenge search
  attaches evidence and grounds the claims again. Now the quote check is recorded as a note
  (metadata evidence_check, e.g. premise_1_quote_not_found) and the candidate goes on. If the claim
  gate still finds no source, it is held back there and shown in the report's draft insights with its
  reason. tests/test_v13_24_outside_judge.py updated.

## v13.25c (22 Nov 2026) - repair, not drop; no self-judging

The v13.24 variant stages repeated the old mistake in more places than the quote rule: they threw
candidates away instead of improving them, against the research report they were built from.
- Rule misses (no number, no named actor, call outside 2-12 weeks, thesis over 35 words, jargon):
  the generator gets ONE targeted rewrite with exactly what is missing (variant_view.repair_prompt;
  report: "a rewrite runs once; the meaning is then re-verified"). Still failing -> held back and shown
  as a draft with what it needs.
- Restates the consensus: revised ONCE against the overlapping consensus claim, then re-checked
  (SciMON: revise against the prior work, do not discard).
- Pre-mortem: a failure reason already in the evidence now DOWNGRADES the candidate (ranked last), it
  does not kill it (report: "kills or downgrades").
- No outside open-source model running: novelty, pre-mortem, tournament and the editor's bar are
  SKIPPED and logged "not_judged:no_outside_model" - Gemini never judges its own insights.
  tools/calibrate_par.py refuses to run without the outside model.
- tests updated (test_v13_24_quality_stages, test_v13_22_par_check). Full suite: same 55 / 6 as before.

## v13.26 (22 Nov 2026) - one short generation call per lens (research report of 22 Nov, stage D)

The report's main recommendation, not done in v13.23-v13.25: the generator was one overloaded prompt -
about 38,000 characters of rules before the evidence, plus the variant-view rules appended on top - asked
for up to three candidates at once. Reasoning and instruction-following degrade with input length and
the number of instructions (Levy, Jacoby & Goldberg, ACL 2024; IFScale 2025), and LLM idea generation
collapses to a few themes unless diversity is forced (Si, Yang & Hashimoto, ICLR 2025).

- agents/strategic_inference_agent.py: `analyze(..., lenses=[...])`. With lenses, generation is ONE CALL
  PER LENS (`_lens_syntheses`): the lens and its rules, the story's instruction, the story's evidence and
  computed gaps, the allowed IDs, the five rule sections the validators enforce mechanically (evidence
  boundary, release contract, evidence linkage, support clusters, anchors - kept word for word) and the
  SAME output schema. One candidate per lens; a lens whose call fails is skipped. The evidence review and
  all normalisation are unchanged, so every check after it sees the same structure. Measured on a
  two-record story: each lens prompt 15,098 characters against 46,326 for the old prompt.
- services/variant_view.py `lens_instruction`: the rules for one lens - the consensus claim to contradict
  or refine (when the consensus map found one), the constraint or mechanism, a cited number or date, the
  actor and its forced move, a yes/no call resolvable in 2-12 weeks from a named public source, what you
  would see if the consensus is right, and a thesis in at most 35 plain words.
- research_orchestrator_service: each exploration slot passes the four lenses of variant_view.LENSES
  (constraints, value chain, follow the money, structured analogy); the slot log records each lens call
  (`lens_calls`: lens, result, prompt size). The old single prompt is used when
  EVENT_INTELLIGENCE_LENS_GENERATION=0 or the variant stages are off (EVENT_INTELLIGENCE_VARIANT_VIEW=0).
- try_variants.py prints each lens call's result.
- Cost: an exploration slot makes four generation calls on the Pro model instead of one (about three
  times the input tokens of that step); the evidence review is still done once per slot.
- Not verified offline: whether Gemini fills the schema as completely from the short prompt as from the
  long one (a candidate missing derivation fields is rejected by the normaliser as too thin). Check with
  try_variants.py on a saved checkpoint before a full run.
- tests/test_v13_26_lens_generation.py (4).

## v13.27 (22 Nov 2026) - the remaining items of the 22 Nov research report

- Base rate from structured analogies (Green & Armstrong, IJF 2007): services/variant_view.py
  `analogue_cases`, `rate_analogues`, `base_rate`. The outside model rates each date-checked past case 0-10
  on mechanism and says whether the expected outcome followed; the base rate is computed here
  (similarity-weighted, unknowns excluded, "weak" under 3 cases) and put into every lens instruction.
  Without the outside model it is "not rated" - Gemini never rates its own analogies.
- Hypothesis lab retired when lens generation and the variant stages are on (its call reserve freed);
  EVENT_INTELLIGENCE_KEEP_LAB=1 brings it back.
- Indicators: each candidate gives 2-3 what-to-watch signals naming the public source to watch.
- Key Assumptions Check (CIA Tradecraft Primer) added to the pre-mortem; shown under the insight as
  "Must be true for the call".
- Head to head with the user's most similar approved insight (services/par_check.py `head_to_head`), both
  orders, tie = half. Below 0.5 the insight is held back with ONE repair (missing
  "below_approved_example", the exemplar quoted as the fix) - not dropped. Runs only on the outside model.
- Briefing implications anchored on this run's original released insights (actor, constraint, dated call,
  indicators): services/editorial_briefing.py `anchor_lines`, `build_prompt(..., anchors=...)`.
- Repeat-of-earlier-run check uses the outside model when it runs (Gemini only as fallback, recorded).
- Run log objective line now gives three estimates: editor's bar passed/judged, new vs consensus, average
  win probability against the approved example. An insight the editor's bar did not judge (no outside
  model) no longer counts toward MET.
- Not done: story slots favouring stories with numbers - slots are chosen before the numbers are read.
- tests/test_v13_27_report_items.py (7); two older tests updated for the new fields.

## v13.27.1 (22 Nov 2026) - the generator side of v13.26 restored

v13.27 included v13.26's exploration side (each slot passes `lenses=` to the generator) but not its
generator side (agents/strategic_inference_agent.py `analyze(..., lenses=...)`, `_lens_syntheses`). With
the default settings every exploration call raised TypeError (logged as failed:TypeError) and, because
v13.27 retires the hypothesis lab whenever lens generation is on, a run would have explored nothing.
- agents/strategic_inference_agent.py: v13.26's lens generation (unchanged since 1d27cb3, so the file is
  v13.26's).
- tests/test_v13_26_lens_generation.py restored, plus a guard test that both sides exist together.
- try_variants.py prints each lens call again.

## v13.27.2 (22 Nov 2026) - bugs found in the paths the test setup switches off

The test setup turns the editor's bar, the variant stages and the outside judge off, so these paths only
run together in a live run. Reviewed with an exploration slot run end to end on the saved corpus (fake
model answers, no API calls) and the release loop with every stage on.
- **Two candidates per story go on, the rest are drafts** (`VARIANT_KEEP` 1 -> 2). With four lens
  candidates per slot and no outside judge there is no tournament, so the one "winner" was simply the
  first lens's candidate and the other three were discarded unseen - three Pro calls wasted per slot.
  Candidates beyond the top two are now listed as drafts ("ranked_below_slot_top").
- **A date or number word counts as a number** (`variant_view._NUMBER`). Only digits counted, so "the
  June breach was disclosed in September, three months later" failed "no_number" and cost a rewrite
  call, although the lens rules ask for "a cited number or date". Month names and number words count now
  - except "May", "one", "half", "double" and short month names, which are ordinary words ("OpenAI may face
  one more suit" would otherwise pass); beside a digit the digit counts anyway.
- **A single watch signal given as text** was split into its letters in the briefing anchors
  (`editorial_briefing.anchor_lines`).
- `variant_view.base_rate` ignores malformed entries instead of raising.
- tests/test_v13_27_2_fixes.py (4); each fails on 5cf6628. Two older tests (test_v13_23_variant_view,
  test_v13_24_outside_judge) now expect two kept per story.

## v13.27.3 (22 Nov 2026) - the local judge never picks an embedding model

- services/outside_judge.py: Ollama lists the most recently changed model first; on the user's laptop that
  is nomic-embed-text, which cannot answer a prompt, so every outside check (editor's bar, novelty,
  head-to-head, base rate, pre-mortem, tournament) would have failed. Embedding models are skipped and the
  largest installed chat model is used (llama3.1:8b on that laptop). OUTSIDE_JUDGE_MODEL or
  OLLAMA_JUDGE_MODEL still choose a model explicitly.
- tests/test_v13_27_3_judge_model.py (1).

## v13.28 (22 Nov 2026) - per-gate funnel and an editor's bar calibrated on the user's ratings

Research report of 22 Nov ("Getting AI Event Intelligence to produce original insights"), Methods 0 and 8.
- services/gate_funnel.py + tools/gate_funnel.py: for each saved report, how many candidates entered and
  left each gate (stories explored, lens calls, variant checks, claim and editor checks, precedent search)
  and why; `--sheet` writes the rejects to data/labels/rejects_<date>.csv to mark rightly / wrongly. Every
  run now logs the same funnel (`gate_funnel |` lines) and stores it in run_metrics. First result over the
  last 6 reports: 22 candidates reached the claim check, 0 passed (14 premise not supported by cited
  evidence, 6 restating sources); precedent search found cases in 3 of 18 searches, and the failures are
  retrieval failures (free providers failing 8, pages not fetchable 6, NewsAPI out of coverage 4, GDELT
  rate-limited 3), not reviewer strictness.
- services/par_check.py: the judge also scores the six rubric items 0-10; its examples are the user's 3
  most similar approved and 3 most similar rejected insights (TF-IDF, plain code), not a fixed set; the
  head-to-head exemplar comes from all approved insights.
- services/par_calibration.py: logistic regression from the item scores to the user's ratings, 5-fold
  cross-validated, threshold at cross-validated precision >= 0.7 (report target; van den Burg et al. 2025:
  a mapping fitted on ~100 labels raised agreement ~142%, few-shot ~1%). tools/calibrate_par.py scores every
  labelled row with the local model (never Gemini), fits and saves data/par_calibration.json;
  `--exemplars fixed` is the A/B against the old fixed examples.
- research_orchestrator_service `_par_check`: with a trusted calibration for the installed model the
  calibrated probability decides; without one the judge is ADVISORY - its verdict is shown on the insight
  ("editor's bar (judge not yet checked against your ratings): fail - missing ...") and nothing is held
  back by an unproven judge (EVENT_INTELLIGENCE_PAR_ADVISORY_UNTIL_TRUSTED=0 restores holding back).
- Each run logs `rate_next |` - the up to 5 candidates whose probability is nearest 0.5 (Method 8.4).
- run_metrics: an advisory pass does not count toward MET.
- tests/test_v13_28_gates_and_calibration.py (8); test_v13_22_par_check updated for advisory mode.

## v13.28.1 (22 Nov 2026): a judge is trusted only on enough rows

- **Problem:** the calibration layer let the editor's-bar judge become a gate after only 5 rows were predicted "good". It tried every threshold and kept the first one with precision of at least 0.7. On 90 rows, a judge whose scores mean nothing passed that test by luck in 13 of 200 simulated trials (6.5%). Once trusted, such a judge holds back insights.
- **Fix:** at least 15 rows must be predicted "good" before precision counts (`MIN_PREDICTED_POSITIVE = 15` in `services/par_calibration.py`). In simulation, a judge with no information was then trusted in 1 of 150 trials. Judges with a real signal were still trusted.
- **Test:** `tests/test_v13_28_1_calibration_trust.py`.

## v13.28.2 (22 Nov 2026): the best candidate is repaired, restated news gets a second try, rule texts count

These are three bugs that stopped original insights. They were found in the 22 Nov run log (5 of its 7 candidates were rejected as "already said by the sources") and in the code.

- **The best explored candidate was never repaired.** Since v13.27.2 each story gives two candidates. When the first one, the story's best, failed, the second was still waiting, so the loop moved on to it. Only the second-best candidate ever got the one repair. The repair check now runs before the loop moves on. The limit is now one repair per explored candidate (stories x 2), not one per story.
- **Candidates that restate their sources were dropped without a second try.** On 22 Nov, 5 of 7 failed this way: 3 "conclusion restates sources" and 2 "conclusion rests on one story". An explored candidate rejected for this now gets one "deepen" repair. It keeps the backed facts and adds one step no source states: a cited rule, deadline, number or past case and what it forces; a gap computed from the records; or a second story. The repair may not add facts that are not in the records. A repair is never deepened again. A main-pass candidate still leads to a different candidate, as before.
- **The text of a rule or filing could not count as a constraint.** v11 added the "primary" search (the bill, rule or filing a story is about), but the non-obviousness check never counted those records. Now they count when they come from the issuer itself: a government body, regulator, court or the organisation's own site or notice. News reports found by the same search do not count. The check still removes the rule and confirms that the story's own reports alone do not support the conclusion.
- **Without the outside judge, two of the four lenses never reached the claim check.** With no tournament, a story's top two were simply the first two lenses (constraints, value chain), so the money and past-case lenses never got through. Now candidates that already have a way past the "one story only" test go first: a cited constraint record or a computed gap. Within each group, the judge's order or the lens order is kept.
- **Tests:** `tests/test_v13_28_2_repairs.py`.

## v13.28.3 (22 Nov 2026): the local judge works or says why; rules and numbers must belong to the story; no routine forecasts

These are four problems found in the 22 Nov test run on saved data (`try_variants.py`, 2 stories, 13 Gemini calls).

- **Every local-judge check failed, and nothing said why.** qwen3:14b was picked as the judge, but every novelty, pre-mortem and ranking check returned a bare "RuntimeError". The ranking failures were skipped silently, so the "winners" were really chosen by lens order, not by the judge. The judge now:
  - tries Ollama's own endpoint (`/api/chat`, with JSON output and thinking turned off) when the OpenAI-style endpoint fails;
  - removes a `<think>` reasoning block from the reply;
  - logs the HTTP status and Ollama's own message;
  - stops for the rest of the run after 3 failures in a row, so each failed call no longer waits up to 3 minutes and the checks honestly say "not judged".

  `python tools/check_judge.py` tests the judge in seconds before a run.
- **Rule records from the wrong search were added to a story.** For California's lawsuit against OpenAI, the Federal Register search ran on "EU AI Act implementation regulation". Its 4 unrelated notices were added to the story and counted as rules an insight could build on. A record is now kept only if it shares at least 2 words with the story and at least 1 of them is distinctive, meaning it appears in at most a quarter of the run's records. Dropped records are logged as `primary_records_off_story`.
- **Numbers were borrowed from another story.** Both Texas winners carried "$121.4 billion" of AI infrastructure spending, a run-wide figure, just to meet the "has a number" rule. A figure found only in a record about something else is now a problem (`number_off_story`). It gets the usual single repair; if that fails, the candidate is shown as a draft.
- **The forecasts were routine steps.** All four winners forecast "OpenAI will file a motion to dismiss or a demurrer", which happens in nearly every lawsuit, so the forecast comes true whatever the insight says. Such a forecast is now a problem (`routine_call`). The repair asks for a call that could turn out wrong, such as a ruling, a settlement, a product or policy change, or another party's move.
- **Tests:** `tests/test_v13_28_3_judge_and_records.py`.

## v13.29 (22 Nov 2026) - Groq judge; variant perception, forecast diagnosticity, load-bearing numbers

Second research report of 22 Nov ("Making AI Event Intelligence produce original insights"), P1, P2, P4, P5.
- **Judge (P5; owner: Groq free plan, no card).** services/outside_judge.py: with GROQ_API_KEY set, the hard
  judgments (editor's bar, novelty, head-to-head, tournament) go to openai/gpt-oss-120b on GroqCloud - an
  open-weight reasoning model, not Google - with reasoning_effort medium (JudgeBench, Tan et al. ICLR 2025:
  reasoning judges 70.6-80.9% vs 50.9% for a plain GPT-4o). The classification-style checks (pre-mortem,
  past-case ratings, repeat check, number ablation) go to the local Ollama model when one is installed. Free
  plan (Groq rate-limits page): 30 requests/min, 1,000/day, 8,000 tokens/min, 200,000 tokens/day - calls are
  paced to the token-per-minute limit, Groq's retry-after is honoured, and at the daily limit the judge stops
  for the run ("not judged", never Gemini). tools/calibrate_par.py saves each scored row and resumes the next
  day; tools/check_judge.py shows the provider. OUTSIDE_JUDGE_PROVIDER=ollama|groq forces one provider.
- **Variant perception (P1).** Each lens candidate fills variant_perception: the consensus line it departs
  from (quoted), the one overlooked evidence ID of this story, a mechanism chain of at least two cited links
  carrying that fact and the named actor, the rival hypothesis and the load-bearing assumption (Steinhardt's
  four parts; ICD 203). services/variant_view.perception_problems checks every part by code; a failing
  candidate gets one repair and is otherwise a draft with what it needs. Thesis at most 25 words (was 35).
- **Forecast diagnosticity (P2).** Every outside judge available (Groq and the local model - different
  vendors) gives p(outside view), p(forecast | thesis true), p(forecast | thesis false); the forecast must be
  20-80% from base rates and at least 0.25 more likely if the thesis is right. One repair, else a draft. The
  judges see a small reference-class table (services/base_rates.py: FJC 2011 motion-to-dismiss rates and
  others; unverified rows say so).
- **Load-bearing numbers (P4).** A figure in the insight must come from a record the mechanism chain cites,
  and the local model checks that the conclusion does not hold just as well without it.
- The log now records each story's kept candidates (insight, forecast, lens, novelty, diagnosticity,
  overlooked fact); try_variants prints the variant perception and diagnosticity.
- Not built yet: P3 (a hand-curated, mechanism-tagged case library - needs verified case facts), P6 (a second
  generator vendor - none available without a paid plan), P7 (typed cross-story joins), P8 (blind pairwise
  and hindsight evaluation harness).
- tests/test_v13_29_groq_judge.py (6), tests/test_v13_29_variant_perception.py (10); conftest keeps Groq and
  the new checks off for older tests.

## v13.29.1 (22 Nov 2026): four bugs in v13.29

- **The tools never used Groq.** `tools/check_judge.py` and `tools/calibrate_par.py` load the judge module without the orchestrator, so `GROQ_API_KEY` in `.env` was never read: they reported, and calibrated, the local Ollama model instead. The judge module now loads the project `.env` itself (this is skipped in tests).
- **A failed or exhausted judge held back every original insight.** When the editor's-bar judge failed (an error, Groq's daily limit or an unreadable answer), it returned "failed". Every original insight was then held back as "below the editor's bar". A failed judge now counts as "not judged", the same as having no judge at all.
- **The repair could not fix "consensus not quoted".** It was told to copy a consensus line word for word but was never shown the consensus lines. They are now included in every repair.
- **A story could send nothing on.** v13.29 added about a dozen checks. When every candidate of a story still missed one after its repair, the story produced nothing at all; in the test run on saved data with no paid calls, all 4 candidates of a story were held back. Now the candidate with the fewest problems goes on to the claim check, ranked last and labelled `variant_passed_on_with_problems`. The claim check, non-obviousness test and editor's bar still decide whether it is released.
- **Tests:** `tests/test_v13_29_1_fixes.py`.

## v13.29.2 (22 Nov 2026): dates are not stray numbers; yes/no checks on Groq's gpt-oss-20b

From the 22 Nov `try_variants` test with the Groq judge (21 Gemini calls; 0 of 8 ideas passed every check).
- **Dates counted as stray numbers.** Two Texas drafts were held back only by `number_not_in_chain:15,` - the
  15 of "January 15, 2027" in their forecast sentence. A day of the month (month-day, day-month or ISO dates)
  is no longer a figure for the number checks (`variant_view._figures`).
- **The laptop cannot load a local judge.** qwen3:14b failed with "failed to allocate buffer of size
  6311116800" (7.9 GB RAM, under 1 GB free), so the pre-mortem and the decorative-number check never ran.
  The yes/no checks now go to openai/gpt-oss-20b on Groq by default - Groq's free-plan limits apply per model,
  so it has its own 200,000 tokens a day next to gpt-oss-120b's. OUTSIDE_JUDGE_SIMPLE_PROVIDER=ollama brings
  the local model back for machines that can load it.
- **A model that cannot load stops at once** (memory errors), instead of failing three times; a daily limit
  stops only the model that reached it.
- tools/check_judge.py tests both the hard and the yes/no judge.
- tests/test_v13_29_2_fixes.py (4); the routing test in test_v13_29_groq_judge.py updated.
- Not changed (owner's decision): the 2-12 week forecast horizon. In the test, California's forecasts were 220
  and 404 days out and still out of range after 4 rewrites; the second research report says the horizon must
  match the court calendar.

## v13.30 (22 Nov 2026): inputs, not filters - fact table, wider consensus, meaning-based novelty

Both research reports of 22 Nov: quality comes from what the generator is given to reason with.
- **Fact table (report 1, Method 1).** services/fact_table.py extracts every date (month-only too), money
  amount, percentage and counted quantity from a story's records with its evidence ID, and computes in code:
  date gaps between the story's dated events, how long after an event a record reported it, money ratios and
  percentage-point gaps within one record (never across records - different things), and counts per month.
  The table and the computed facts go into every lens prompt; a figure computed by code from records the
  mechanism chain cites counts as sourced. Measured on the saved run RUN-4367 (no model calls): 271 figures
  and 30 computed comparisons for the run (the old extractor found 0 with its settings on the same records);
  the California slot gets "in July to Nov 17, 2026: about 4 months" and "in September to Nov 17: about 2
  months".
- **Wider consensus (Method 5).** Five searches per story (analysis, agency or official statements, company
  filings, think tanks, prediction markets) instead of one; each consensus claim lists every source that
  makes it, and the most widely held claims come first. Consensus searches per run: default 60 (was 10).
- **Meaning-based novelty (Methods 5-6, SciMON).** services/semantic_novelty.py compares each candidate by
  embedding (local nomic-embed-text, 274 MB) with the consensus, the published analysis found and every
  earlier insight on the topic. At 0.80 cosine or above (Si et al.'s duplicate threshold) it is revised
  against its three nearest, at most twice; only a near-copy (0.92) is held back as a draft. No embeddings ->
  skipped and recorded. Thresholds: EVENT_INTELLIGENCE_NOVELTY_REVISE_AT / _BLOCK_AT.
- **A forecast judge from another developer (report 2, P2).** The forecast probabilities are also asked of
  Alibaba's Qwen (else Meta's Llama) on Groq's free plan, so the median is not one developer's view.
- Logs: variant_consensus now records sources per claim, analysis found by angle, fact rows and computed facts.
- tests/test_v13_30_fact_table.py (5), tests/test_v13_30_novelty_inputs.py (7).
- Still to build: past-case search by mechanism routed to Exa and Google, the case library (needs the owner's
  checks), the constraint calendar, typed cross-story joins, run-wide ranking, rubric from the owner's ratings,
  prediction-market labels, hiding the checklist from the generator, the evaluation harness.

## v13.31 (22 Nov 2026): analyst moves, link checks, limits in code, case library, quality metrics

From the two research reports of 22 Nov ("v13.30: what to fix first" and "reproducing paid-grade original
analysis"), reconciled with the earlier two: LLM judges - free or paid - answer only checkable questions
(JudgeBench measures checkable answers; on open-ended novelty the best judge agreed with expert reviewers
53.3% of the time against 56.1% between the reviewers themselves, Si et al.), novelty is decided by
evidence (meaning-distance) and "at par" by blind human comparison.
- **Quality metrics.** services/quality_scorecard.py scores every candidate on the code-checkable items of
  an "at par" rubric derived from the publications (quotes found in sources, linked steps, mechanism,
  quantified, alternatives, forecast, concise, not restated, uncontradicted) and every run on: candidates,
  mean rubric score, share meeting every item, items' pass rates, original insights released, and inputs per
  story (computed facts, consensus sources, past cases). Logged as `quality_scorecard |` lines, stored in
  run_metrics, charted on the dashboard ("Insight quality over runs"), listed by tools/quality_scorecard.py;
  try_variants prints it and appends data/stage_scores.csv (`--stage`). Reports before v13.31 recorded no
  rubric, so the trend starts with the next run.
- **Analytic moves (analyst report; AnalysisBank 2026: 1.7-3.7x more novel grounded insight).**
  services/analytic_moves.py: ten moves of the publications - mechanism explainer (Levine, Lawfare), value
  capture (Thompson), constraints (Papic), follow the money, sizing (Lex), structured analogy from the case
  library (Evans, Stoller; Green & Armstrong), variant perception, second order, change against earlier
  theses (ICD 203), absence. Chosen per story by signals read by code, one move per call, always one anchor
  (a mechanism or a number). Each ends with the publications' structure (thesis first, mechanism, number,
  rival, diagnostic forecast, what would change our mind; 150-300 words; assertive - Huang, Zang & Zheng
  2014). The gate thresholds are no longer in the prompt; code enforces them. EVENT_INTELLIGENCE_ANALYTIC_MOVES=0
  returns to the four lenses.
- **Grounding and anti-stitching (services/link_check.py).** Every mechanism step quotes the words of its
  cited record (checked by string match - 14 of 22 past candidates failed on unsupported premises), and
  consecutive steps must be connected by a record that mentions both (the EU-sandbox-to-Texas link fails).
- **Limits in code.** A thesis over 25 words gets one short call on that sentence alone, then code counts
  (length limits fail in prompts: Yuan et al., LIFEBench). Forecast horizon 7-365 days (ForecastBench
  horizons; median federal civil disposition 15.6 months) with docket/agency milestones preferred; base rate
  15-85%.
- **Contradiction pass.** A yes/no check that no record contradicts the insight (AnalysisBank: novel claims
  contradicted 9.4-28.6% of the time); one repair.
- **The LLM novelty verdict is a note, not a gate** (EVENT_INTELLIGENCE_LLM_NOVELTY_GATE=1 restores it);
  meaning-distance also covers the run's other kept candidates (one idea per mechanism across stories).
- **Case library (services/case_library.py, tools/build_case_library.py).** Drafts from CourtListener with
  mechanism tags; only cases the owner approves are used; retrieved by mechanism; cited by case ID (a case
  from memory is flagged).
- **Earlier theses** on the same actors are shown, with extends / corrects / contradicts asked for.
- **Labels and proof.** tools/rate_insights.py (rate new insights, least-sure first, toward 200+ labels);
  tools/calibrate_par.py now reports kappa, true-positive and true-negative rates and held-out metrics;
  tools/blind_pairs.py makes blind A/B sheets against analyst paragraphs and scores the win rate with a
  95% Wilson interval (about 193 judgments to tell 40% from 50%).
- Llama is gone from Groq's free tier (16 Aug 2026); the second forecast judge is Qwen only.
- Not done: MiniCheck entailment (needs free RAM the laptop lacks), the 300-600 paragraph move corpus
  (needs subscriptions; moves are hand-written from the report), splitting the orchestrator into modules.
- tests/test_v13_31_quality.py (10); older tests updated for the horizon and quotes.
- **Review pass (same version).** Fixed: a candidate with no variant perception scored as passing four rubric
  items; earlier theses were matched on the story label's bylines and photo credits ("Getty Images") instead of
  the names in its records; CourtListener v4 search puts snippets under opinions[]. Added from the reports: a
  forecast of whether a scheduled event happens (a hearing held, a rule taking effect) is rejected; an analogy
  must state where it differs; the owner's two most similar approved insights are the few-shot standard in each
  move prompt (v13.30 report, step 2); the most similar past case's outcome is the forecast's starting point
  (Green & Armstrong); the LLM novelty call is off by default (EVENT_INTELLIGENCE_LLM_NOVELTY=1) - it was
  advisory and cost Groq's daily tokens; the scorecard also counts every claim-check attempt, so saved reports
  give a baseline (0 of 22 passed across the last six runs).

## v13.31.1 (23 Nov 2026): review of v13.29.2-v13.31

- **The fact table invented a rate.** A record mentioning "around 80 other incidents", a 30 Sep subpoena and a 17 Nov lawsuit became "about 50.7 incidents a month". No source says that, and because it was "computed", the number checks counted it as sourced. A rate now needs the count and both dates in the same sentence.
- **Mentions of old events were treated as late disclosures.** "Reported later" counted any article that mentions an earlier date. It now uses the first record in the story that mentions the date.
- **The least useful gaps came first.** The fact table was sorted by the longest gap, so "December 2015 (founding) to November 2026: about 131 months" topped every story. Now late disclosures and gaps under about 13 months come first.
- **The meaning-based novelty check measured the wrong thing.** It used the search mode of the embedding model: the candidate embedded as a search query and the references as documents. That scores even near-paraphrases well below the 0.80 duplicate threshold, so the check rarely fired. Both sides now use the model's similarity mode ("clustering").
- **The first story missed its earlier theses.** Earlier insights were loaded after the consensus view that looks them up, and never reloaded in a second run in the same app session. They now load before it, fresh each run.
- **Tests:** `tests/test_v13_31_1_fixes.py`.

## v13.31.2 (23 Nov 2026) - thesis shortened again after every repair
- Run RUN-4367E5FE6BE84506BBC92CBB (2 stories, 8 candidates): mean rubric 0.726, 0 of 8 met every item, 2 kept;
  most-failed item "concise" (5 of 8). The shortener ran before the repair, and the repair rewrote the whole
  insight and lengthened the thesis again; both kept insights were passed on with problems, so the forecast,
  pre-mortem and contradiction checks never ran on them.
- `_variant_repair` now re-runs the thesis shortener whenever its output's thesis is over THESIS_MAX_WORDS.
  Covers every repair site (rule repair, semantic-novelty revision, forecast repair, contradiction fix).
- Case library: 21 cases, 20 with sourced outcomes (court/official links in `outcome_source`).
- Test: tests/test_v13_31_2_reshorten.py.

## v13.31.3 (23 Nov 2026): stories keep to their own facts; only relevant past cases

- **Every story saw the whole run's background records.** Since v13.11, each slot received every context record from the run. In the 23 Nov test, the California lawsuit's consensus map opened with IDC's "$121.4 billion" AI-spending figure, and the insight the story kept was about storage makers' share of that spending. The articles were grouped correctly; the cause was the background records passed to each slot. A context record now stays in a story's slot only if it shares distinctive words with the story's own records (the same test primary records pass). The log shows how many were left out (`context_off_story`).
- **Unrelated past cases were always shown.** The case search always returned the top 3, however distant (Gonzalez v. Google for a state attorney-general lawsuit), and untagged drafts with empty descriptions still got scores. Cases with no legal theory and no mechanism tags are now skipped, and a case must reach a similarity of 0.55 (adjustable with `EVENT_INTELLIGENCE_CASE_MIN_SIMILARITY`; not yet calibrated).
- **Tests:** `tests/test_v13_31_3_story_context.py`.

## v13.31.4 (23 Nov 2026) - stage test prints every field in full
- `try_variants.py` cut the variant perception at 600 characters and other fields at 300-400, so the rival view
  of the Texas insight was read half-finished and its ending guessed. Every field now prints in full (variant
  perception indented), the winner line shows its word count (the brief asks for 150-300), and every winning
  candidate is appended in full to `data/stage_candidates.jsonl`.
- Case library: 15 cases (public nuisance, Section 230/platforms, AI copyright, antitrust, agency power), all with
  sourced outcomes, 14 with durations.

## v13.32 (23 Nov 2026): analyst checks, library outside view, verified full write-up, evaluation tools

From the research report of 23 Nov ("Raising AI Original Insights to Paid-Analysis Standard"). Each item names the source the report gives.

| Report item | What changed |
|---|---|
| 1. Diagnostic milestone forecast + conditional + library base rate (Heuer ACH; Metaculus; ForecastBench 7/30/90/180 days; Kahneman & Tversky) | Forecast window 7-180 days (`EVENT_INTELLIGENCE_MAX_HORIZON_DAYS`, was 365). Each move asks for a milestone whose probability differs between the thesis and the rival, a `forecast_probability` (checked: `no_forecast_probability`) and a `conditional_forecast` (shown, never gated - LLMs are weakest on combination questions). `case_library.outside_view()` computes, by code, the share of library cases with a recorded outcome within 365 days, the median duration, and the similarity-weighted outcome mix of the retrieved cases; it goes into the generation prompt and into the diagnosticity prompt as the starting outside view. |
| 2. Two-sided analogy table, similarity-weighted (Green & Armstrong 2007: >= 2 analogies; 46% vs 40% modal) | With >= 2 library cases, `variant_perception.analogies` must list >= 2 of them with what is shared and where it differs (`analogy_table_incomplete`), and `contrast` must start "Unlike <case>" (`no_contrast`). Repairs now see the library cases. New optional scorecard item `precedent`. |
| 3. Three-slot legal chain (Lawfare's stated method; ICD 203 logical argumentation) | On legal stories `legal_chain` = hook -> remedy -> contested step, with the hook and remedy quoted from records (`legal_chain_incomplete`, `legal_quote_not_in_source`). |
| 4. Novelty vs the public consensus; recalibrated threshold; diverse generation; human rerank (Si et al. 2025; Meincke et al. 2024; SciMON) | Semantic novelty also compares with the story's own news paragraphs (`EVENT_INTELLIGENCE_NOVELTY_VS_NEWS`). `tools/calibrate_novelty.py` repeats Si et al.'s manual-inspection procedure (~30 labelled pairs) for nomic-embed-text. One random angle per generation call (random constraints: pool diversity 0.735 vs 0.585 zero-shot, no extra calls). `tools/rerank.py`: blind human rating of a stage test's ideas. |
| 5. Outline-then-write over a fact ledger, length by fact count, every sentence verified (STORM; FActScore; ALCE; SAFE; Zhao et al. 2025) | `services/expansion.py`: for candidates that passed every check, one Gemini call writes the full analysis from a ledger of record quotes, computed facts, library cases and the checked parts; every sentence must cite ledger IDs (or start "Assumption:"); each is checked by a yes/no "supported?" question to gpt-oss-20b (never Gemini); unsupported ones are removed; under 3 supported sentences the short version stands. About 22 words per ledger item, at most 300. Shown in the report ("Full analysis") and try_variants; never replaces the checked text. `EVENT_INTELLIGENCE_EXPANSION=0` turns it off. |
| 6. ICD 203 checks | Calibrated uncertainty -> `no_forecast_probability`; change vs prior -> `no_prior_relation`; assumptions were already required (`load_bearing_assumption`). |
| 7. Evaluation: ~100 blind pairwise human judgments, several raters, position swap, style normalisation; LLM judges only on yes/no checks (Wilson interval; JudgeBench; MT-Bench; Si et al.) | `tools/blind_pairs.py make --raters N`: one sheet per rater, A/B order swapped between raters, outlet names and bylines stripped; `score`: per-rater and per-outlet rates; "at par" only with >= 100 judgments and a lower 95% bound >= 40%; writes `data/pairwise_labels.csv` so `tools/calibrate_par.py --labels data/pairwise_labels.csv` fits the calibration on human pairwise outcomes. Style normalisation is by code, not by an LLM rewrite. |
| 8. Judge qualification on CaseHOLD/LegalBench (speculative) | `tools/qualify_judges.py`: 30-50 CaseHOLD questions to each Groq judge, accuracy appended to `data/judge_qualification.csv`. |
| 9. CHAMPS KNOW (speculative for LLMs) | One line in the forecast rules: comparison class, evidence against, avoid extremes. |

Also in v13.32:
- **Contrarian variant per move** (report item 4): each analytic move gets a second call arguing against the consequence the consensus implies (`EVENT_INTELLIGENCE_CONTRARIAN`, on by default; one extra Gemini call per move, inside try_variants' `--max-calls` cap). Each variant goes through every check.
- **Prefix caching** (report item 7): every lens call of a story now starts with the identical story block (instruction, evidence, gaps, allowed IDs, contracts, schema) and ends with the lens task, so Gemini's implicit caching can reuse it (cached tokens appear in `gemini_llm_run` usage). The contradiction and pre-mortem prompts put the story's records before the candidate for Groq's prefix cache; cached Groq tokens are left out of the per-minute pacing (Groq does not count them toward limits) and are totalled in `outside_judge.stats()` and printed by try_variants.
- **LLM style normaliser for blind pairs** (Si et al.): `make` rewrites both texts into one neutral style with the outside model; the rewrite is kept only if code confirms every number, at least 80% of the names and a length within 70-130% survived (`--no-normalize` to skip). This is rewriting, not judging - no verdict is asked of the model.
- **Texas petition facts checked**: the Attorney General's posted Original Petition (Collin County, 23 Oct 2026) brings DTPA and SCOPE Act claims (SCOPE ss. 509.051, .052, .054, .101); coverage citing the petition's prayer reports the $10,000-per-DTPA-violation penalty and the court-approved independent evaluator who must approve new models before release to Texas users, and notes the petition gives no testing standard, timetable or cost for that approval.

Older tests run with `EVENT_INTELLIGENCE_ANALYST_CHECKS`, `EVENT_INTELLIGENCE_EXPANSION`, `EVENT_INTELLIGENCE_NOVELTY_VS_NEWS` and `EVENT_INTELLIGENCE_RANDOM_CONSTRAINTS` set to 0 (tests/conftest.py); `tests/test_v13_32_analyst.py` (21 tests) turns them on. Full suite: no new failures.

## v13.32.2 (5 Dec 2026): story so far, readable expert analysis

The owner asked, about the Texas v. OpenAI insights, whether the same demand had been made before and how that went, and whether experts had already analysed the topic. They had: Florida asked a court for the same kind of order on 28 Sep 2026, a month before Texas. Law firms (O'Melveny, Troutman), IAPP, Tech Policy Press and the Cloud Security Alliance had published analysis. None of the 8 candidates of the 23 Nov test used any of it.

- **Published analysis was only site names.** Google-grounded search results held a redirect link and a site name ("omm.com"), but not what the source says. So the "12 consensus sources per story" in the 23 Nov test gave the consensus step almost nothing to read. Each result now carries `snippet`: the sentences of the search model's answer that Google's grounding ties to that source (`services/grounded_search.py`, `links()`). `try_variants` prints how many sources have text.
- **Expert analysis in the "already said" baseline.** Two more consensus searches per story: law-firm client alerts and legal analysis, and policy analysis (Lawfare, Tech Policy Press, IAPP, Just Security). These are labelled as such in the consensus prompt.
- **Story so far (`services/story_timeline.py`).** One Google-grounded question per story asks for earlier actions of the same kind by other parties, and the earlier steps of this story, each with its date and latest reported status. A second question re-checks up to 3 items still pending or unknown. Only lines that Google's grounding ties to a source are kept. Each becomes an evidence record (`EVID-TIMELINE-...`, a precedent, context only, labelled "found by web search, not a court record"), plus a "STORY SO FAR" block in every writing prompt. That block asks the writer to say how an earlier case progressed and what it implies, without calling a status current beyond its date. Logged as `story_timeline=`; printed by `try_variants`. Off with `EVENT_INTELLIGENCE_STORY_TIMELINE=0`. Cost: 2 grounded calls and 2 more consensus searches per story, inside the grounded-search budget.
- **Tests:** `tests/test_v13_32_2_timeline.py`. `tests/test_v13_30_novelty_inputs.py` now expects 7 angles. Full suite: no new failures (67, all from missing libraries).

## v13.33 (6 Dec 2026): filings, procedure sheet, forecast cards, error analysis

Research report of 6 Dec ("Why more filters won't close the gap") and the expert comparison of the same day on the Texas and Florida suits against OpenAI found three things:
- The best analysis was anchored to the filing itself (Texas petition para. 208 j; Florida's motion quoting OpenAI's own statements; what each requested order leaves out) and to the legal test the court applies.
- No expert piece gave a probability.
- The levers with a measured payoff are better inputs, averaging many forecasts, and recalibration, not more judges.

The owner's plan of 6 Dec lists items 1-5 below; the procedure sheet was added alongside.

- **Filings (`services/filings.py`).** The app finds filing links in the story's records and published analysis, plus one grounded search for the official filings. Government press pages are followed to the PDFs they link. The app reads up to 3 documents per story, using pypdf (now in requirements.txt). If pypdf is missing, the receipt says so and only web pages are read.
  - One model call per document lists the requested orders (what each covers, the exceptions it states, what it does not reach), the arguments, the legal basis, deadlines and conditions. Each item comes with its paragraph and an exact quote.
  - Code keeps an item only if its quote is found in the document.
  - Kept items become `EVID-FILING-...` records, always labelled as a request or allegation, not a finding, plus a "FROM THE FILINGS" block in every writing prompt.
  - Off with `EVENT_INTELLIGENCE_FILINGS=0`.
- **Procedure sheet (`services/procedure_sheet.py`).** Four entries: Florida temporary injunction, Texas temporary injunction, removal and remand, and the First Amendment question for orders on what a product says. Each covers who decides, the test the court applies, bond and appeal, and cites its rules.
  - Attached to a story only when its words match.
  - Each record says "not yet checked by a lawyer" until `REVIEWED` is filled in.
  - Typical times to a ruling are left out, because there is no reliable figure.
- **Variant view card (`services/forecast_card.py`).** One card per kept candidate, drafts included. It holds: the question with its date, what is already said, our view and the records behind it, the trigger, the probability with a confidence level, 3 signposts, what would prove it wrong, and any prediction-market text.
  - The card is shown in the dashboard and printed by `try_variants`.
- **Averaged forecasts.** The question is asked 6 times (`EVENT_INTELLIGENCE_FORECAST_SAMPLES`), round-robin over every available model, with the evidence in a different order each time and without the insight's own thesis.
  - Answers are averaged as log-odds, pushed slightly away from 50% (factor 1.3) and kept within 3-97%.
  - A model that fails twice is not asked again for that card.
  - Every card is logged in `data/forecasts/cards.sqlite3` with the base-rate forecast beside it. Released cards also go to the main ledger.
  - `tools/forecast_scorecard.py` compares the Brier scores and lists the cards waiting for an outcome.
  - Off with `EVENT_INTELLIGENCE_FORECAST_CARD=0`.
- **Error analysis (`tools/error_analysis.py`).** A person marks past insights from `data/reports.sqlite3` pass or fail, writes the first thing wrong, and picks or names a failure type. The insights are drawn about a third each from the top, middle and bottom of the ranking.
  - `--summary` counts failure types and the pass rate by ranking position, and says when new types stop appearing.
  - `--pairs` runs blind top-versus-bottom pairs and reports agreement with the ranking and how likely that agreement is by chance.
  - Only a person's answers are saved.
- **Off by default:** contrarian variants (`EVENT_INTELLIGENCE_CONTRARIAN=1` to turn on) and revisions toward novelty (`EVENT_INTELLIGENCE_NOVELTY_REVISIONS=1`). The distance to what is already said is still measured and recorded.
- **Tests:** `tests/test_v13_33_cards.py`. The revision test now turns revisions on itself. Full suite: no new failures (67, all from missing libraries).

## v13.33.1 (6 Dec 2026): forecasts not pushed away from 50%; why each idea failed

Research report of 6 Dec ("learn analytic moves from experts"):
- **Forecast averaging no longer extremizes by default** (factor 1.3 -> 1.0). Groups of language models are usually overconfident already (Schoenegger et al.), so pushing their average further from 50% makes that worse. Recalibrate only once resolved cards show the bias; `EVENT_INTELLIGENCE_FORECAST_EXTREMIZE` sets the factor.
- **`tools/error_analysis.py` asks why a failed idea failed**, from five causes: missing information, missing reasoning step, poorly carried out, judge error, or the expert point was wrong or not relevant. `--summary` counts the causes so the most frequent is fixed first. A label file from v13.33 gains the new column automatically.

## v13.34 (6 Dec 2026): the mechanisms behind expert-quality insight

On 6 Dec, expert insights on the state suits against OpenAI were found and scored, and for each one the question was which general mechanism gave it its quality. The app lacked seven of them. All seven are now built and work on any lawsuit story, not only Texas and Florida.

- **One reasoning step per clause (`services/clause_findings.py`).** Source: Tech Policy Press on Meta's settlement, score 9; AnalysisBank's per-step execution. Up to 4 clauses from the filings (requested orders first, then conditions, then rulings) each get one model call: who the clause binds, who it does not reach, the consequence for a named party outside the case, what would make it bite, and whether headlines already show it. The findings go to the writer as "WORKED FINDINGS". They are analysis, so they are never added to the evidence.
- **What a ruling decided and left open (`services/filings.py`).** Source: Lawfare on Garcia, score 8. A new "ruling" item for court orders records the stage, what was decided, and what was left open.
- **Parallel cases side by side (`services/legal_context.py`).** Source: IAPP, Haynes Boone, Tech Policy Press, FourWeekMBA; score 7. One grounded search per story lists the parallel actions: court, law, penalty per violation, jury demand, remedies, date and status. Only lines tied to a source are kept. Code then computes the differences: number of courts, penalty range and ratio, jury demands, number of laws relied on.
- **Statute text (`services/legal_context.py`).** Source: commentary on Florida's motion, score 7. The app finds the statute citations in the filings and asks one grounded search per statute (at most 2) for its injunction and remedy provisions. Each line is labelled "check the official text".
- **Who is acting and why (`services/legal_context.py`).** Source: Cloud Security Alliance and others. One grounded search per story for elections, funders, coalition party make-up and ties to competitors, stated neutrally. It feeds the "constraints" step.
- **Doctrine sheet (`services/procedure_sheet.py`).** Source: Platformer and The Next Web on Section 230 and design claims. Three entries are added: Section 230, product design defect and failure to warn, and state consumer-protection enforcement. All are still marked "not yet checked by a lawyer".
- **One reader (`variant_view.reader()`).** Source: Cloud Security Alliance, score 7. The default reader is a compliance or legal lead at a company building on frontier AI models; set another with `EVENT_INTELLIGENCE_READER`. Every writing prompt names the reader, and every forecast card ends with one concrete action for that reader and a date to act by.
- **Two new reasoning steps (`services/analytic_moves.py`).** "clause_consequence" is chosen first when worked findings exist. "parallel_divergence" is chosen when at least 2 parallel cases are found.
- **Switches:** `EVENT_INTELLIGENCE_LEGAL_CONTEXT=0` and `EVENT_INTELLIGENCE_CLAUSE_FINDINGS=0` turn the new stages off. Cost per story: up to 4 more grounded searches and up to 4 more short model calls, plus 1 call per card for the reader action.
- **Tests:** `tests/test_v13_34_expert_mechanisms.py`. Full suite: no new failures (67, all from missing libraries).

## v13.34 review fixes (6 Dec 2026, in v13.35)

- `services/filings.py`: the JSON template now lists `ruling` among the kinds (the instructions asked for rulings, but the template the model copies did not offer the kind).
- `services/legal_context.py`: the parallel-case and statute searches run only for a legal story (`variant_view.is_legal_story`); the actor-context search runs for every story. Saves two grounded calls on a deal or market story.

## v13.35 (6 Dec 2026): blind runs, moves learned from missed expert points, the judge check, pooled held-out scoring

Research report of 6 Dec ("does learning from expert misses work?"): the app should get closer to expert quality topic after topic by method, not by copying. That needs four things, all built here.

- **Blind runs (`services/blind_mode.py`).** `EVENT_INTELLIGENCE_BLIND=1` (or `try_variants.py --blind`, or `--topic ID`) blocks the expert publishers of the 6 Dec comparison, any site in `EVENT_INTELLIGENCE_BLIND_BLOCK` or `data/blind_blocklist.txt`, and the expert links of every topic in `data/topics/`; with `EVENT_INTELLIGENCE_AS_OF=YYYY-MM-DD` anything dated later is dropped. Applied to: grounded search results and grounded answers (a line whose only sources are blocked is dropped before the timeline and legal-context parsers see it; every grounded prompt asks for sources up to the as-of date), the free-provider and Exa results, the consensus analysis search, the slot's records, and the saved run's records in `try_variants.py`. Grounded sources carry no date, so the date rule there is a request, not a guarantee; undated records are counted. The expert pieces are also missing from the "already said" consensus in a blind run, on purpose: the test asks whether the app reaches their points by itself.
- **Learned moves (`services/move_library.py`, `tools/learn_moves.py`).** For each vital expert point the app missed on a development topic, the owner gives the cause (the five causes of `tools/error_analysis.py`). "Missing information" goes to `data/missing_inputs.csv`; "missing reasoning step" gets one Gemini call that proposes a move: trigger words, the move in general terms, an example with names replaced by roles, and a story type. A code leak guard rejects any move with a name, a two-digit-or-longer number or a quoted phrase from the tuning topic (one retry, told what leaked); the owner approves each. Held-out topics are refused. Approved moves (`data/learned_moves.jsonl`) compete in `analytic_moves.select` when at least two of their trigger words appear in a story of their type; a matching learned move always gets a slot, replacing the weakest built-in move other than the anchor, so the number of calls does not change. At most 1 per story (`EVENT_INTELLIGENCE_LEARNED_MOVES_PER_STORY`). Off with `EVENT_INTELLIGENCE_LEARNED_MOVES=0`.
- **Judge check (`tools/judge_check.py`, `services/eval_stats.py`).** About 100 human labels, half where a check passed and half where it failed, spread over the checks a reader can judge from the text (forecast, not restated, quantified, mechanism, alternatives, linked); the owner does not see what the check said. Output: each check's true-positive and true-negative rate with Wilson intervals (`data/judge_accuracy.json`), the chance a good insight passes every usable check, and in the quality scorecard the pass rates corrected for each check's error (Rogan & Gladen 1978), only for checks with at least 10 labels on each side.
- **Pooled held-out scoring (`tools/nugget_score.py`, `services/nugget_eval.py`).** Topics in `data/topics/<id>.json` (dev or held-out, as-of date, the saved run, expert pieces pasted by the owner into text files). One Gemini call per piece drafts its points; the owner approves each and marks the vital ones. After a blind `try_variants.py --topic ID` run, the outside judge (Groq, a yes/no-style check) says whether each point is in the app's text and must quote the app's words; a quote not found counts as not covered (`--manual` lets the owner mark them). The report gives vital-point recall pooled over held-out topics with a bootstrap interval over topics, topics at 80% or more, and a sign test between two versions per topic; it is flagged as not yet evidence until 6 held-out topics are scored for both versions.
- `try_variants.py` saves `topic`, `version` and the blind receipt with each candidate in `data/stage_candidates.jsonl`.
- **Tests:** `tests/test_v13_35_blind_learning.py` (14 tests). Full suite: no new failures.

## v13.36 (6 Dec 2026): from the research report of 6 Dec on correctness, originality and forecasts

Research report "AI Event Intelligence: Improving Code Correctness, Originality and Forecast Accuracy" (6 Dec). Built where it applies to this app; the rest is listed under "Not built".

- **Predictability gate (`services/predictability.py`).** Once per story, the outside judges on Groq (two model families where available) are given only the headlines and consensus claims and asked for the most important non-obvious implication (3 answers). A candidate within the novelty threshold (0.80) of any answer gets `model_predictable` and stays a draft. Source: "Artificial Hivemind" (Jiang et al., NeurIPS 2025): different model families' answers had 0.71-0.82 average similarity; law firms draft with the same models (ILTA 2025: 68% use Microsoft 365 Copilot). Off with `EVENT_INTELLIGENCE_PREDICTABILITY=0`.
- **Page check of grounded lines (`services/source_verify.py`).** The story timeline, parallel cases, statute text and actor context now enter the evidence only if the page behind the line, once fetched, contains every amount in the line and at least half its distinctive words. Pages are saved under `data/snapshots/` (re-checks need no network and survive 404s). The parallel table and its differences are recomputed from the rows that survive (`legal_context.verified`). Sources: EBU/BBC 2025 (Gemini: significant issues in 76% of answers, mostly sourcing); Tow Center 2025; SourceCheckup (fetch-then-judge, 88% agreement with doctors); AgentDisCo on FACT's 404 problem. Off with `EVENT_INTELLIGENCE_VERIFY_GROUNDED=0`.
- **Market prior (`services/market_prior.py`).** Polymarket's public search is queried with each card's question; an open yes/no market that shares enough words and that the outside judge confirms is the same event is attached to the card with its price, the price shaded for the favourite-longshot bias (under 10% or over 90%: distance to the extreme times 0.4; Burgi, Deng & Whelan, 46,282 Kalshi contracts), and the plain average of card and market (Schoenegger et al.: averaging human and machine forecasts beat either). The card's own probability is unchanged; the forecast scorecard compares cards, market and blend on resolved cards. Skipped in blind runs. Off with `EVENT_INTELLIGENCE_MARKET_PRIOR=0`.
- **Degraded stories (`quality_scorecard.degraded`).** A story whose inputs silently came back empty (no records, no consensus, filings found but none read, no grounded line surviving the page check, no prediction answers) is listed in the scorecard, so a weak result is not read as a weak idea. Source: MAST (Cemri et al., NeurIPS 2025): specification and hand-off problems caused about 79% of multi-stage LLM failures.
- **Move weights (`services/analytic_moves.py`).** "second_order" (free-standing reasoning) 1.0 -> 0.5; "sizing" +0.5 when a code-computed comparison exists; "structured_analogy" +0.5 when past cases with recorded outcomes are found. Source: ForecastBench (AI beats superforecasters on data questions, not market questions).
- **Pre-emption rate (`tools/preemption_check.py`).** For each saved winner 14 (or 30) days old, one grounded search looks for analysis saying the same; similarity >= 0.80 counts as published. `--summary` gives the rate.
- **Not changed, on checking the code:** the report advised relaxing a "20-80% clamp" on forecasts. The card's probability already runs 3-97%; the 15-85% range applies only to the outside-view base rate in the diagnosticity check, which rejects questions that are near-certain either way. That check stays.
- **Not built:** typed stage contracts for every boundary, a replay cache of model answers with a 30-story golden set, splitting the orchestrator, entering ForecastBench or a Metaculus bot tournament, a reader-facing receipts panel. Listed in the project doc's open items.
- **Tests:** `tests/test_v13_36_research_fixes.py` (10 tests). Full suite: no new failures.

## v13.37 (6 Dec 2026): every remaining item of the research report of 6 Dec

- **Source tiers (`services/source_tiers.py`).** Tier 1: filings, official statute text, issuer records; tier 2: law-firm and policy analysis; tier 3: news. A legal insight whose mechanism chain cites no tier-1 record gets `no_primary_authority`; a step resting on a tier-2 record gets `analysis_as_fact` (Vals AI legal research report, Oct 2025: general AI matched legal tools on accuracy, 80%, but not on authoritativeness, 70% vs 76%). Off with `EVENT_INTELLIGENCE_SOURCE_TIERS=0`.
- **Number provenance (`services/expansion.py`).** A write-up sentence with a figure that none of its cited ledger items contains is dropped by code before any judge call. Off with `EVENT_INTELLIGENCE_NUMBER_PROVENANCE=0`.
- **Status-quo line (`services/forecast_card.py`, `variant_view.diagnosticity_prompt`).** Every forecast starts from "what happens if nobody acts before the deadline?" (Metaculus FutureEval: bots that weighted the status quo won; about twice as many questions resolve No as Yes; Polymarket 78.5% No).
- **Stage contracts (`services/stage_contracts.py`, pydantic).** Candidate: cited records exist, deadline within the horizon, probability in range (`cites_unknown_record`, `deadline_beyond_horizon`, `probability_out_of_range`). Forecast card: question, date deadline, resolution source, probability 3-97% (`contract_problems`; a card that fails is not complete). Story: a legal story whose filings were found but none read, or with no consensus claims, is degraded and its candidates cannot be released (`story_inputs_degraded`); a run with more than 20% of stories degraded is flagged "RUN DEGRADED" (MAST, NeurIPS 2025; the 20% is the report's heuristic). Off with `EVENT_INTELLIGENCE_CONTRACTS=0`.
- **Statute version (`services/legal_context.py`).** The statute question asks for the text as in force on the story's latest date and for when the wording took effect; a line whose wording took effect after the story's date is dropped (TIDE: retrieval "trades hallucination for misgrounding").
- **Judge on the fetched page (`services/source_verify.py`).** After the code check passes, the outside judge reads the 1,500-character passage of the fetched page that best matches the line and says whether it states it (SourceCheckup design). Off with `EVENT_INTELLIGENCE_VERIFY_JUDGE=0`.
- **Kalshi (`services/market_prior.py`).** Open Kalshi events (public API, no key) are listed once per run and matched like Polymarket's; the card names the venue. Off with `EVENT_INTELLIGENCE_KALSHI=0`.
- **Replay cache (`services/replay_cache.py`).** `EVENT_INTELLIGENCE_RECORD=1` stores every Gemini, outside-judge and grounded-search answer under `data/replay/`; `EVENT_INTELLIGENCE_REPLAY=1` answers the same prompts from the store with no API call (a changed prompt raises ReplayMiss).
- **Golden set (`tools/golden_set.py`, `tests/test_golden_sets.py`).** Freeze a recorded run with expected properties (min candidates, min filing items, max degraded, min mean rubric, thesis contains, no problem code); `check` replays it through `try_variants.py --summary-json` and exits 1 on any failure. The pytest gate runs with `EVENT_INTELLIGENCE_GOLDEN=1`.
- **Schemas (`services/gemini_llm_service.py`).** `ask(..., response_schema=...)` passes a JSON schema that Gemini enforces (`response_json_schema`, when the SDK supports it); used for the filings extraction and the clause findings (Structured Output Benchmark: enforced schemas lifted Gemini-2.5-Flash's valid JSON from 0.860 to 0.956). The quote checks still decide what is kept.
- **Two-step generation (`agents/strategic_inference_agent.py`).** `EVENT_INTELLIGENCE_TWO_STEP=1`: each lens writes its analysis as prose first, then a second call converts it into the schema and may add nothing (format constraints can hurt reasoning). Doubles generation calls, so off by default; A/B it with try_variants on the same run.
- **Receipts, follow-up, owner label (`services/receipts.py`, dashboard).** Under each insight: "Reviewed by the owner (score n/10)" or "AI analysis - not yet reviewed by the owner"; a receipts panel with every step, its quote, source link, fetch date and tier; a follow-up box answered only from those receipts (one Gemini call, on request). Reuters Institute 2026: 20% trust AI news; follow-ups the most valued feature (42%); comfort 58% for mostly-human-with-AI against 16% for all-AI.
- **North star (`tools/north_star.py`).** `rate` records the owner's 0-10 score for the latest 3 winners; `report` gives the share scored 8+ and not published within 14 days (tools/preemption_check.py).
- **Metaculus bot (`tools/metaculus_bot.py`).** Open binary questions of a bot tournament, one grounded search each, the card's Groq ensemble with the status-quo line; dry run by default, `--submit` posts through the API (METACULUS_TOKEN in .env).
- **First step of splitting the orchestrator (`services/story_inputs.py`).** The filings, procedure sheet, legal context and clause findings block moved out of `_consensus_view` unchanged, behind one function; the existing tests cover it.
- **Tests:** `tests/test_v13_37_all_report_items.py` (15), `tests/test_golden_sets.py` (1 + 1 on demand). Older tests keep the new checks off through conftest. Full suite: no new failures.

## v13.37.1 (6 Dec 2026): weekly live canary

- `tools/canary.py`: a small live run (recorded, so it can become a golden set), compared with the last 5 stage runs in `data/stage_scores.csv`; exit 1 when the mean rubric, the share meeting every item or the number of candidates falls below the recent mean by more than twice their standard deviation (at least 0.05; 1 candidate). Research report of 6 Dec, 1c: replay catches code changes, a live canary catches model and web drift. `--compare-only` checks the last row without a run.
- Not built from the report, on purpose: Langfuse or other tracing (the report: useful only after stage contracts, and plain pytest with stored inputs is enough to start; it needs a server the laptop would have to host), and a ForecastBench entry (external submissions are arranged with the Forecasting Research Institute, not through an API; the Metaculus bot covers the outside benchmark).
- Test added to `tests/test_v13_37_all_report_items.py`.

## v13.37.2 (6 Dec 2026): the last gaps against the research report of 6 Dec

- **Degraded run withheld** (`_persist_report`): when more than 20% of a run's explored stories were degraded, its insights are moved to `withheld_degraded_run` instead of being released, and `analysis_metadata.run_degraded` says why (report 1b: "halt rather than publish").
- **Resolution source** (`stage_contracts.CardContract`): a forecast card's "resolves by" must name a public record (docket, court, filing, register, agency, statement, market, or a link), else `card_resolves_by` and the card is not complete (report 1a).
- **Facts stamped with their date** (`services/fact_table.py`): every fact-table row carries `as_of`, the date of the record it came from, shown in the writer's table (report 2c).
- **Analysis never as support** (`services/source_tiers.py`): `analysis_as_fact` now also applies to the premises' supporting records, not only the mechanism chain (report 2b).
- **Quotes fuzzy-matched** (`services/source_verify.py`): a quoted passage in a grounded line (statute words) must match the fetched page at a similarity of 0.90 or more (report 2a; difflib, no new package).
- **One reader** (`variant_view.DEFAULT_READER`): in-house counsel at a mid-size platform or AI product company facing state UDAP and design-defect suits (report 5d); `EVENT_INTELLIGENCE_READER` still sets another.
- Tests: 6 more in `tests/test_v13_37_all_report_items.py`. Full suite: no new failures.

## v13.37.3 (6 Dec 2026): review of fff55cb

- **Predictability check under-detected** (found by the other session's review). Every Groq call forces JSON at temperature 0, so the plain-text predictions came back wrapped in JSON (lowering similarity) and the same model with the same prompt gave the same answer twice. Now: the prompt asks for `{"implication": ""}` and the field is read; three different models where available (gpt-oss-20b, Qwen, gpt-oss-120b), each with a different angle (the company acted against, its competitors or customers, regulators or courts); a repeated answer is not counted twice.
- **Unopened pages no longer delete context** (review risk 1). A grounded line whose page cannot be opened (paywall, bot blocking) stays out of the evidence - nothing can cite it - but is shown to the writer in an "UNVERIFIED ... do NOT cite" block, for the legal context and the story timeline. A page that opens and does not support the line is still dropped.
- **pypdf warning** (review risk 2): try_variants.py warns at start when pypdf is missing, since no filing can then be read and legal stories cannot release.
- Review risk 3 (stacked checks keeping the pass rate at 0 for the wrong reasons) is left to the first run: the scorecard's degraded stories, the funnel and the judge check show which check blocks ideas; each new check has its own switch.
- Tests: 2 more in `tests/test_v13_37_all_report_items.py`. Full suite: no new failures.

## v13.38 (6 Dec 2026): getting the filing when the site blocks the download

Source: research report "Getting State Court Filings Into an Automated Python App: Workarounds Ranked for 2026" (6 Dec). Review of fff55cb, risk 2: no legal story can release without a filing that was actually read, and attorney-general sites often sit behind Akamai or Cloudflare bot screens.

- **Fallback chain (`services/document_fetch.py`, used by `filings._fetch` and the page check).** Cache first (original bytes, SHA-256, source URL, date, method, in `data/filings_cache/`; a file whose hash no longer matches is fetched again). Then: (1) direct download with an honest, complete header set (descriptive User-Agent with a contact address, `Accept: application/pdf`, `Accept-Language`, `Referer` = the press page that linked the PDF), 3 tries with exponential backoff that honours `Retry-After` (capped at 30 s), Akamai/Cloudflare screens recognised by their server header or block page and named in the receipt; (2) Wayback Machine - availability API with the as-of date in blind runs, then the CDX API (the availability API can answer empty for archived URLs), bytes from `web/<timestamp>id_/<url>`; at most 20 lookups a run, 2 s apart; optional one Save Page Now request (`EVENT_INTELLIGENCE_WAYBACK_SAVE=1`); (3) Jina Reader text (`r.jina.ai`, at most 15 a run, 3.1 s apart for the 20-a-minute keyless limit; `JINA_API_KEY` read from the environment only). `EVENT_INTELLIGENCE_FETCH_FALLBACKS` (default `wayback,jina`). Not used, per the report: browser impersonation (curl_cffi) or challenge solving.
- **Scanned PDFs (`filings._pdf_doc`).** Under 200 extracted characters a page, the PDF is sent inline to Gemini (`GeminiGroundedSearch.read_pdf`, document understanding: pages read as images, up to 50 MB / 1,000 pages, about 560 tokens a page - about 1-2 cents for 30 pages) for a page-by-page transcription; skipped above 80 pages. The record says the text was transcribed by Gemini, so the quote is close to, not guaranteed to be, verbatim. Without Gemini the receipt says `pypdf_scanned_not_transcribed`.
- **DocumentCloud copies (`filings.documentcloud`).** When fewer than 3 filings were read, a public full-text search (no login); a result is used only if its title is filing-like and shares at least two distinctive words with the story; at most 2. The record says it is a DocumentCloud copy uploaded by the newsroom named and must be checked against the official filing. `EVENT_INTELLIGENCE_DOCUMENTCLOUD=0` turns it off.
- **Gemini URL context, last resort (`GeminiGroundedSearch.url_context`).** Only when no filing could be read at all: the blocked addresses (at most 2) are read by Gemini's URL tool. It never returns the fetched text, so its items cannot be quote-checked: they are never evidence, only an "UNVERIFIED ... do NOT cite" block for the writer (added to the v13.37.3 unverified block), with each URL's retrieval status in the receipt.
- **Provenance on every filing record**: `structured_payload.document` = method, SHA-256, archive snapshot and link, cache path, text source, mirror; the record's text says when it came from the archive, a reader service, DocumentCloud or a transcription.
- **pypdf required**: `check_setup.py` fails without it (it was already in requirements.txt).
- try_variants prints, per filing, how it was obtained and where the text came from, and per failure every method tried and why.
- Not used, per the report: re:SearchTX (registration, 10 cents a page, no API, resale restricted), Florida clerk portals (manual lookup only), CourtListener/RECAP (federal filings only), PyMuPDF (AGPL), local OCR (Gemini is simpler on an 8 GB laptop).
- Tests: `tests/test_v13_38_filing_fallbacks.py` (8). Older tests keep the network fallbacks off through conftest. Full suite: no new failures.

## v13.39 (7 Dec 2026): five story types beyond lawsuits

Source: research report "Extending AI Event Intelligence beyond lawsuits: expert benchmarks, mechanisms, primary sources and test topics for five story types" (7 Dec). Finding: the lawsuit pipeline carries over once each type swaps in its own free primary document; expert pieces score 7-9 when they tie a non-obvious claim to that document and 5-6 when they do not; the biggest gap is missing reasoning moves for money and obligations.

- **Story types (`services/story_types.py`).** Each story is classified as lawsuit, regulation, merger, export, launch, earnings or other (trigger words; ties go to the type with the most specific document). Per-type tables: primary domains (the source-tier allow-list), the stage ladder that replaces "ruling decided / left open / stage", and resolution-record words.
- **Primary documents per type (`services/primary_sources.py`).** Federal Register API (no key; as-of date and agency filters - BIS for export, DOJ/FTC for mergers; effective, publication and comment-close dates kept); EUR-Lex by CELEX number (through the v13.38 fallback chain); eCFR versioner - the codified part on the day before the rule and on the as-of date, compared section by section (what changed, what did not: mechanism M9 computed by code; the later date is capped at the title's latest eCFR issue, since eCFR answers 404 for a later date); SEC EDGAR filings and XBRL company facts (needs `SEC_USER_AGENT` = name and email in .env; 10 requests a second at most, kept at about 6); lease-to-debt and backlog-to-revenue computed by code; long filings read around the lease, guarantee, variable-interest and concentration notes; Consolidated Screening List bulk file (once a day; the search API is avoided); arXiv and Hugging Face model cards (launches); price pages and system cards linked in the records. One extraction call per document (at most 3), per-type item kinds, every item's quote checked against the document; records `EVID-PRIMARY-...` are Tier 1. `EVENT_INTELLIGENCE_PRIMARY_SOURCES=0` turns it off.
- **Proof checks per type (`services/type_checks.py`, report A4-E4).** Regulation and export: dates must match the cited document's dates or text, articles and sections must exist in it; export: ECCNs must appear in the rule; earnings: every figure within 0.5% of an XBRL fact or in the filing text, percentages from the filing or computed by code; launch: figures in the card, paper or price page; merger: threshold figures in the rule or notice. New problem codes with repair text and dashboard labels. `EVENT_INTELLIGENCE_TYPE_CHECKS=0`.
- **Source-tier rule per type (`services/source_tiers.py`).** A typed story's mechanism chain needs at least one primary document from its type's list (`EVENT_INTELLIGENCE_PRIMARY_ALL_TYPES=0` keeps it lawsuit-only); 25 more analysis outlets count as Tier 2.
- **13 new analytic moves (`services/analytic_moves.py`)**, ranked by the report's frequency x score: off-balance obligations, what didn't move, authority test, headline-number decomposition, supply census, concentration chain, linked clocks, receiver response, physical bound, mirror rule, threshold structuring, readiness slip, term mismatch. Each fires only on its story types and is strengthened when its data exists (XBRL facts, a CFR diff). Not built, on the report's advice: market-implied probability (M4: no free official data; best example 5/10). Review scope (M13) is the Tunney entry of the procedure sheet.
- **Procedure sheet (8 entries):** US rulemaking (APA, CRA), EU legislation and amendment, authority test for non-court action, HSR review and 16 CFR 801.90, Tunney Act, export controls (EAR, FDPR, de minimis, GP10, Entity List), AI launch lifecycle, SEC reporting (8-K/10-Q/10-K/S-1, ASC 842, ASC 810). Not yet checked by a lawyer.
- **Prior cases per type (`legal_context.precedents`):** prior rules and delays, deals of the same structure, controls and counter-controls, launches and price moves, financings - grounded lines, checked against their pages, Tier 3, in a PRIOR CASES block.
- **Case library per type:** a case may carry `story_type`; retrieval compares only cases of the story's type (untyped cases count as lawsuits).
- **Forecast resolution records** may name the type's record (Federal Register, Official Journal, 10-Q, XBRL, price page, model card, licence, Entity List, customs).
- **Degraded rule:** a typed story whose primary documents were found but none read is degraded.
- **Blind runs:** 28 more expert sites blocked (law firms, think tanks, SemiAnalysis, Stratechery, Epoch AI and others). News sites that only reported an expert's finding (DatacenterDynamics, Forbes, The Register, Fast Company) are not blocked, as that would remove ordinary news.
- **Topics (`config/story_type_topics.json`, `tools/seed_type_topics.py`).** 40 topics: 2 dev and 6 held-out per type, with dates (month-only and vendor dates flagged to verify). 13 held-out topics had an expert piece that shaped a built-in move; they are marked contaminated and scored with the dev topics (`services/nugget_eval.py`), leaving clean held-out topics: regulation 4, merger 3, export 2, launch 6, earnings 2. `--check-links` opens the 50 expert links (the research did not).
- **Expert ideas (`config/expert_ideas_2026-12-07.json`):** the report's 50 ideas with outlet, link, score and mechanism.
- **Scorecard:** per story type - stories, candidates, kept, mean rubric, primary items, degraded. try_variants prints the story type and each primary document read or not read.
- Tests: `tests/test_v13_39_story_types.py` (18); one older test updated (an earnings story now gets the SEC reporting entry). Older tests keep the new stages off through conftest. Full suite: no new failures.

## v13.39.1 (7 Dec 2026): points of the 7 Dec report missed in v13.39

An audit of the research report against v13.39 found these points not yet built; all added now.
- **Clause step for every type** (`services/clause_findings.py`): the one-reasoning-step-per-clause stage now also runs on the primary-document items (per rule duty, deal term, price line, filing note), most consequential kinds first (report stage table: "As-is" for all five types).
- **Statute text per type** (`primary_sources.cfr_section`): the CFR sections an expert reads, fetched from eCFR as in force on the story's date (capped at the title's latest issue): mergers 16 CFR 801.90 (avoidance) and 803.10 (waiting period); export controls 15 CFR 744.11 (Entity List), 734.9 (foreign-direct-product rule), 734.4 (de minimis), 736.2 (GP10), 742.6 (advanced computing).
- **regulations.gov dockets** (report A3): docket title and public-comment count for the Federal Register document's docket; needs `REGULATIONS_GOV_KEY` (free, api.data.gov) in .env, otherwise skipped and named in the receipt.
- **8-K Exhibit 99.1** (report E3): for an 8-K the press release exhibit is read, found through the filing index, not the cover form.
- **Export stories read EDGAR** for company impact (report C3: 10-Q/8-K, e.g. a charge on restricted chips).
- **Official pages with no API** linked in the records are read as primary documents: bis.gov guidance, MOFCOM notices, FTC and DOJ pages, EC competition cases, CMA case pages, Senate and House letters, White House and Commission pages (report B3, C3).
- **Checks added** (`services/type_checks.py`): export - a party said to be on the Entity List or another list must be named in a cited Screening List record or rule (C4.3); launch - token prices normalised to per million tokens and compared with the card or page, benchmark percentages must appear in it, and a cited price page must have been stored with hash and date (D4.1, D4.3); earnings - a lease, guarantee or VIE claim must cite an item that names its note heading, and commitment, guarantee and concentration items without a note heading are dropped at extraction (E4.3); every type - written arithmetic "A x B = C" must recompute within 2% (D4.2).
- **Source caveats** (`source_tiers.INTERESTED`, report caveats): records from short-leaning, advocacy, low-tier, social or model-estimate sources, or rating-agency figures seen through press, are listed for the writer in a SOURCE CAVEATS block.
- **Authority test, one row per instrument** (report recommendation 3): executive order, grant or funding condition, licence condition, agency policy statement or guidance, preemption claim - each with its controlling test.
- Resolution records may name a leaderboard, a docket or regulations.gov; the topics note carries the report's H200/H20 caution.
- Still not built, with reasons: CELLAR SPARQL and EU consolidated-version diffs (no official limits; EUR-Lex text already read through the fallback chain); FTC early-termination share recomputation (the notice list gives no deal count to divide by); census, grid and customs datasets for M12, M10 and M14; GAAP standard text (FASB codification is not free to fetch); XBRL period matching (value only); scoring the 50 expert pieces with the app's own judges, and learned moves from the dev topics (both need runs).
- Tests: 9 more in `tests/test_v13_39_story_types.py` (27). Full suite: no new failures.

## v13.39.2 (7 Dec 2026): audit for unreasonable blocks and bugs

Every problem code blocks a candidate (one repair attempt, then dropped), so each check was re-read for cases where it would block a sound insight.

Unreasonable blocks fixed:
- **Forecast dates and figures** were checked against the document; a forecast's date or number is new by definition. Sentences that forecast or are conditional (will, could, likely, by 2027, if, estimate ...) are no longer checked for dates, sections or figures.
- **Figures and dates from the story's other records** (news, actor records) counted as "not in the filing". The check now asks "is this invented?": a figure, date, section, ECCN or listed name found in any record of the story passes; so does a sum or difference of two known figures, and a percentage that is a ratio or change of two known figures (within 1 point).
- **Launch percentages**: every percentage had to be in the card; now only benchmark scores (sentences naming a benchmark, score, accuracy or eval) are checked.
- **Entity names** before "was added to the Entity List" took the whole phrase ("In May 2019 Huawei"); now the trailing capitalised name ("Huawei").
- **Primary-document rule when none exists**: a private company has no SEC filing, a closed model may have no card, a filing can be unreachable - every insight of such a story was blocked. `no_primary_authority` now applies only when the story has at least one primary record (this also changes the v13.37 lawsuit rule: a lawsuit whose filing could not be read is no longer emptied, but is still marked degraded).
- **Run withheld for unreadable sources**: "filings found but none read" and "primary documents found but none read" no longer count toward withholding the whole run (more than 20% degraded); they are still reported. Only a broken stage (no consensus claims) does.
- **Data providers counted as analysis**: Epoch AI, Grid Strategies and newsletters in general were in the analysis list, so citing their data blocked the insight; they now cite freely with a SOURCE CAVEATS note.
- **Lawsuit stories classified as earnings or regulation** (they mention revenue or a regulation) got the earnings figure checks; a legal story is now always typed "lawsuit".
- **Case library emptied**: with no case of the story's type yet, retrieval returned none; it now falls back to all cases.
- **Note heading** check also accepts computed records and records naming a note or Item 7/8.
- **Arithmetic** check needed a real multiplication sign or the word "times" ("tax 3 = 9" matched before).

Bugs fixed:
- Consolidated Screening List bulk file (about 34 MB) was over the 25 MB download limit, so it always failed; the limit is now 80 MB for that file.
- XBRL companyfacts of a large company can pass the same limit; facts now come from one small companyconcept call per concept.
- Federal Register text pages served inside HTML are stripped to text.
- Tests: 12 more (39 in the file); one v13.39 test updated to the new primary rule. Full suite: no new failures.

## v13.47.2 (15 Dec 2026): a complete but obvious idea no longer outranks a different one

**What went wrong**
Owner, 15 Dec: "it still accepts a 4 and rejects a 6". Until the learned ranking beats guessing, new ideas were ordered by completeness alone, and the 4/10 Texas idea (the standard prior-restraint argument) scored 8.6 on completeness. A draft dropped early also never had its "is it different?" checks, because they ran only on drafts with no problems.

**What changed**
- Before ranking, every draft of a story gets the two "is it different?" checks: its closest match among the published analysis and earlier insights, and among what fresh models write from the bare news. Both use local embeddings and the story's cached model predictions, so there is no Gemini call.
- `quality_rank.difference()` turns the closer of the two into 0-10: 0 at the near-copy line (0.92 cosine), 10 at 0.5 or less, linear between. It is averaged with completeness, so an obvious idea can no longer win on completeness alone. The idea list uses the story's score and prints it as "signals (how complete and how different it is - NOT a quality rating)".
- If the local embedding model is unavailable, the difference part is skipped and completeness orders the ideas, as before.
- Tests: 1 more in `tests/test_v13_47_show_rule.py`. Full suite: no new failures.

## v13.47.1 (15 Dec 2026): the remaining problems from the 14 Dec log

Every problem in the 14 Dec stage-test log was checked against the code. Three were still open:
- **The California story got Texas's temporary-injunction rule.** v13.45 stopped records built for one story from reaching the next, but the legal-rules sheet was still matched against all the story's text, including context articles from the other story. It now reads only the story's own records, filings and built records.
- **DocumentCloud failed with "JSONDecodeError" and no reason.** The public search API (api.www.documentcloud.org/api, no key needed) is now asked with a plain JSON request first, then with the news-page headers. If the answer is still not JSON, the log names the HTTP status, content type and start of the page.
- **Every Flash helper call was logged as "editorial_briefing"**, including repairs and checks, which misled the log review. It is now logged as "flash_json_helper".
- Tests: `tests/test_v13_47_1_log_fixes.py` (3). Full suite: no new failures.

## v13.47 (15 Dec 2026): show only the strong ideas; review of v13.45-v13.46.1

Built on v13.45-v13.46.1 (the other session's package), after reviewing it against the owner's latest rule and running the full suite.

**What went wrong**
- **v13.45 showed every idea.** The owner's later rule (14 Dec) was the opposite: "dont show every idea. if you get a 6 and a 5, show only these. no need to show a 4", and never hide a 6 to show a 4. The run's printed list held every idea up to 60, and each story's shown slots still preferred ideas that passed every check over a better idea a check had dropped.
- **Two quality numbers on different scales were compared.** The idea list compared an earlier idea's rating (6/10 became 0.6) with the ranking model's probability of "good" (7+), which is a different scale. A 6/10 idea counts as "not good" on the second scale.
- **Neither learned ranking beats guessing yet.** Measured on the 94 ratings on 15 Dec: the logistic model scored AUC 0.585, with accuracy 0.638 against 0.649 for always guessing the commoner rating; the nearest-neighbour score agreed 0.606 against 0.628. A ranking that does no better than guessing should not decide what is shown.
- **The cost estimate missed the repeated "already said" searches.** v13.46 searches every angle twice, but the estimate, and so try_variants' per-story allowance, counted only the first round, 7 calls a story short.
- **Two cache tests failed in the full suite** after v13.46 added the untrusted-data note to every system prompt; the tests compared the system prompt exactly.

**What changed**
- `services/quality_rank.py`: every idea scored 0-10 with its basis: **rating** (a reviewed earlier idea), **learned + checks** (once the learned part beats guessing on held-out ratings), or **checks** (the rubric, which measures completeness, not quality). Open problems lower the score; a truth failure (quote, number or record not in the sources) is never first while another idea exists.
- **What is shown:** once quality can be estimated, ideas at or above the floor (5/10, `EVENT_INTELLIGENCE_SHOW_FLOOR`). Until then, the top 2 by checks (`EVENT_INTELLIGENCE_SHOW_MAX`) plus any earlier idea rated at or above the floor. Always at least one. This applies per story (all drafts compete, dropped ones included, plus the best earlier idea), to the run's released insights, and to the printed idea list. The full list is still saved for rating in `data/idea_lists/latest.json`. A checks number is printed as "how complete it is, NOT its quality".
- `tools/fresh_run.py`: the extra consensus search rounds are counted.
- `CLAUDE.md`: requirement 1 rewritten to the owner's latest rule; no completeness score shown as quality; the learned ranking used only once it beats guessing.
- Tests: `tests/test_v13_47_show_rule.py` (7); the two cache tests updated. Full suite: no new failures.

## v13.40 (7 Dec 2026): more insights per run - repair instead of drop, and a fresh run sized for about 7

Evidence (the app's own log of the last measured run, 23 Nov): 2 stories explored, 8 candidates, 2 kept. Drops: first sentence over 25 words (5 of 8 failed "concise"), the overlooked fact already used by the consensus (3), a past case not in the library (2), a forecast 403 days out against the 180-day window, a routine scheduled event, no number, unconnected chain links, a near-copy. Several are mechanical: they say nothing against the idea.
- **Unknown past case removed, not fatal** (`variant_view.drop_unknown_case`): the case reference and its disanalogy are taken out and the insight re-checked.
- **Second shortening try** (`_shorten_thesis`): when the first rewrite of the first sentence is still over 25 words, one more at 20 words.
- **Second focused repair** when every remaining problem is mechanical (`variant_view.MECHANICAL_PROBLEMS`: length, forecast window, routine or scheduled forecast, missing disanalogy, consensus not quoted, actor not in the chain, no number, and the v13.39 figure, date, section, ECCN, price, benchmark, note-heading, arithmetic and listed-entity checks); kept only if it leaves fewer problems. Problems about the idea itself (overlooked fact used by the consensus, near-copy, predictable, contradicted, unconnected chain) still drop it.
- **Run caps found**: a deep run released at most 4 insights (`EVENT_INTELLIGENCE_DEEP_MAX_INSIGHTS`), explored at most 5 extra stories (`EVENT_INTELLIGENCE_INSIGHT_EXPLORATION`) and read 20 sources (`EVENT_INTELLIGENCE_DEEP_MAX_SOURCES`); try_variants re-uses the 23 Nov stories (mostly two lawsuits) and tries `--slots` of them. Seven insights were not reachable.
- **`tools/fresh_run.py`**: one fresh deep run on a topic with 8 insights, 8 explored stories and 40 sources allowed, recorded for free replay, under a hard Gemini call ceiling. `--estimate` (no calls) prints the past runs' logged calls and tokens and the calls added per explored story since, counted from the code's limits, with a suggested ceiling.
- Tests: `tests/test_v13_40_more_insights.py` (4). Full suite: no new failures.

## v13.40.1 (7 Dec 2026): call limits checked

- **The "ceiling" was not the whole spend.** Since v13.21, actor moves, final checks and the judge run outside `EVENT_INTELLIGENCE_MAX_GEMINI_CALLS` with no limit unless set. `tools/fresh_run.py` now gives each its own limit (1.5 times the most it used in a logged run, at least 30; .env settings win) and prints the true maximum: ceiling plus those limits.
- **The estimate's base was too low.** It used the only live run logged (223 attempts), which stopped early (hidden insights: 8 attempts). It now uses the largest logged run (replays make real calls too), minus the off-ceiling stages, which are budgeted separately.
- **The suggested ceiling could fall below the app's own 480**, under which no calls are held for the briefing and the run explores fewer stories; it is never below 480 now, and the run warns if `--max-calls` is lower.
- **Wayback and Jina budgets were per app session, not per run** (20 and 15 lookups): a second run in the same session had none left. `document_fetch.reset()` now runs at the start of every run.
- **try_variants' default ceiling was 50 whatever the slots** (written when a slot cost 10-15 calls; now about 20-30 typical, up to about 45): the default is 40 per slot.
- **Lawsuits could get the money moves** (off-balance, concentration) when they mention leases or revenue; the moves now treat a legal story as a lawsuit, as the checks do since v13.39.2.
- Checked and fine: the story's company names (set from its records before the inputs are built), the records the checks receive (the added filing and primary records are in them), .env never overriding the run's caps (the process environment wins), every Gemini path counted against the ceiling.
- Not fixable in code: Groq's free daily tokens. Eight stories need three predictability calls each plus the outside judges for about 32 candidates; if the daily allowance runs out mid-run, those checks are skipped for the later stories (not blocked), so later stories are checked less strictly.
- Tests: 5 more in `tests/test_v13_40_more_insights.py` (9). Full suite: no new failures.

## v13.40.2 (7 Dec 2026): SEC setting in the setup check (review of b913952)

- The other session's review found that `SEC_USER_AGENT` was in neither the setup check nor an example settings file: without it every SEC fetch fails and earnings, merger and export stories are marked degraded with no hint why. `check_setup.py` now warns (with the exact .env line) when it is missing, and says whether `REGULATIONS_GOV_KEY` is set (optional); `tools/fresh_run.py` warns at start; `.env.example` lists the three source settings with placeholders. The SEC rule needs a real email from the owner, so it cannot be filled in automatically.
- The same review said the five highest-ranked reasoning steps (off-balance obligations, what didn't move, authority test, headline decomposition, bottom-up census) were not built. They are, in b913952: `services/analytic_moves.py` MOVES `off_balance`, `what_didnt_move`, `authority_test`, `decompose_number`, `supply_census`, selected by `type_signals` (line 285); with code-computed data for two (eCFR before/after comparison, XBRL lease-to-debt and backlog-to-revenue) and procedure rows for the authority test. Census, grid and customs datasets are not wired (no stable free source).
- Test: 1 more. Full suite: no new failures.

## v13.41 (7 Dec 2026): gap probes - how top analysts find the non-obvious

The owner asked for the app to learn how the 8-9 rated expert insights find what is non-obvious, rather than having a person read every article. Across those insights (Tech Policy Press, Lawfare, Moody's, Jones Walker, SemiAnalysis, CSIS, Squire Patton Boggs, Grid Strategies; research report of 7 Dec, Part 2) the move is the same. They set what everyone says against what a document, the data or a precedent shows, and report the gap and who it affects. They found each gap by asking one of ten questions. `services/gap_probes.py` asks those questions of every story.

- **The ten probes**, each with two examples written without names or figures:
  - scope: what a figure or rule actually covers;
  - condition: what it depends on;
  - unchanged: what a change did not touch;
  - authority: whether the actor has the power, and who can challenge it;
  - counterparty: how the other side responds;
  - coupling: which events move together;
  - third party: who outside the parties is affected;
  - data check: whether measured data agrees with the claim;
  - precedent: what happened the last times this structure occurred;
  - timing: obligations not yet started, and decision points coming due.
- **How probes are chosen.** Scope always runs. Precedent runs whenever there are past cases, a story timeline or parallel cases. The rest are picked by the story's words. At most 5 probes per story (`EVENT_INTELLIGENCE_GAP_PROBES_MAX`), one Gemini call each.
- **What each call sees.** The consensus claims, and the records that can contradict them, in this order: filings and primary documents, procedure and statute text, parallel cases and precedents, past cases with outcomes, code-computed facts, then news.
- **Checks by code.** A gap is kept only if:
  - its record ids exist;
  - at least one is a document, rule, precedent or computed fact, not only news;
  - it names the consensus line it departs from;
  - it does not restate a consensus claim;
  - it is not a repeat of a gap another probe found.

  Gaps citing computed facts are mapped to the facts' source records, and past cases are named rather than cited, so the writer only cites real evidence ids.
- **Use.** The best 4 gaps (ranked by document strength, a named outside party, a dated test and a figure) go to the writer as "GAPS FOUND". They are analysis, never evidence. A new first-choice reasoning step, `gap_build`, builds the insight on one of them. `try_variants` prints the probes, the gaps kept and why others were dropped.
- **Switch:** off with `EVENT_INTELLIGENCE_GAP_PROBES=0`. Cost: up to 5 Gemini calls per story.
- **Tests:** `tests/test_v13_41_gap_probes.py`, 7 tests. Full suite: no new failures (67, all from missing libraries).

## v13.41.1 (7 Dec 2026): review of v13.41 (gap probes)

Reviewed in this session: the probes read the right view keys (filings, primary, statutes, procedure, parallel, precedents, cases, computed facts - all set before the probes run), use the briefing model (not Pro), off in older tests; 9 tests pass; full suite no new failures. Two fixes:
- A probe answer that parsed to a list or other non-object raised outside the probe's error handling and lost every probe of the story; it now counts as one failed probe.
- `tools/fresh_run.py --estimate` did not count the probe calls (up to 5 a story, 40 for 8 stories); it now does, so the suggested ceiling covers them.
- try_variants VERSION was still v13.40.2.

## v13.41.2 (7 Dec 2026): gap probes - bugs, and filters that would block good gap insights

Bugs in the probes:
- **Precedent probe ran on the story's own timeline.** The story timeline exists for almost every story, so the precedent probe ran (one call) with no other case to compare; precedents now mean past cases, prior cases or parallel cases only.
- **Timeline records counted as strong evidence.** `EVID-TIMELINE-` (dated news of this story) made a news-only gap pass as "document-backed"; it is no longer strong (prior cases, `EVID-PRECEDENT-`, now are).
- **Gaps resting only on a past case ranked first** although they give the insight no record id for its overlooked fact (overlooked_fact_missing would drop it); gaps with a citable record now rank first, and a case-only gap is marked "no record to cite".
- **The writer was given "C1" instead of the consensus words.** The probe numbers consensus lines C1, C2...; the writer never sees that numbering, so it could not copy the words into consensus_quote (consensus_not_quoted). The gap now carries the claim's own words.

Filters that would have blocked good gap insights:
- **Forecast conflict.** The new gap_build step said "make the forecast the dated event that will settle it", but the forecast checks reject a scheduled event merely happening (a hearing held, a rule taking effect) and anything outside 7-180 days. The step and the probe now ask for the uncertain OUTCOME that an event 7-180 days away will show.
- **Jargon was fatal.** A banned phrase ("moat", "arms race", "blind spot", ...) was not in the mechanical list, so after one repair the insight was dropped; it is now repaired again like the length and figure faults.

Evaluation fairness:
- Some probe examples are the expert insights of topics the app is scored against (Tech Policy Press on Meta's settlement, the design-versus-content claims point on Garcia and Section 230, and the typed topics of 7 Dec). `gap_probes.EXAMPLE_TOPICS` lists them, and `nugget_eval` scores a held-out topic about one of them with the dev topics.

Reviewed and left as they are (deliberate, research-backed): first sentence at most 25 words (report of 22 Nov, now repaired twice), forecast window 7-180 days, overlooked fact already used by the consensus, near-copy, model-predictable, analysis cited as fact.
- Tests: 7 more in `tests/test_v13_41_gap_probes.py` (16). Full suite: no new failures.

## v13.42 (7 Dec 2026): base rates, durations, precedent table, early-access poller

Source: research report "Data Sources to Bring AI Event Intelligence to Expert Quality: Precedent Datasets, Early-Access Feeds, and Two Data Gaps" (7 Dec). Its finding: the largest gain for the least effort is quantified timing and outcomes - how long a rule takes from proposal to final, how long OIRA review takes, how often agencies win in court - which expert commentary rarely gives; every base rate printed as "n of N, median, range, source", never from fewer than 5 cases, with a warning when the regime has changed. And an early-access poller whose logs become the app's own evidence of head start (no public source measures it).

- **`services/story_base_rates.py`** (`services/base_rates.py`, v13.29, stays: the procedural list for the forecast judges). Records `EVID-BASERATE-...`, context (tier 3), strong evidence for the gap probes:
  - published base rates with source, period, N and the date each became public (blind runs at an earlier date do not see later figures): HSR FY2024 (59 Second Requests of 2,031 transactions, 3.0%; early termination 3 of 858 requests, with the 2021-Feb 2025 suspension as a regime warning) and FY2025 (41 Second Requests); EC (311 Phase 2 of about 10,200 notifications, 33 prohibitions); CMA 2025 (881 considered, 39 Phase 1, 4 Phase 2, 1 blocked); NYU Policy Integrity (agencies win outright 46% on average, 32% Biden-era, 23% first Trump term, 16% of its deregulatory actions); LBNL (77% of 2000-2019 queued capacity withdrawn); Ritter IPOs (9,343 since 1980, mean first-day 19.0%, median 7.0%; 2025: 90, 29.3% and 13.7%); NAAG (about 25-35 multistate settlements a year);
  - computed by code from the Federal Register API: for the agency of the story's rule, days from the proposed rule to the final rule with the same RIN, final rules of the ten years before as-of (two-year windows under the 2,000-result paging cap); RINs now fetched with every Federal Register document;
  - OIRA (reginfo.gov XML): whether the story's RIN is under review now and since when (not in blind runs: the list is today's), and how long recently completed reviews took (30-day file plus the all-years zip, monthly).
- **`services/precedent_table.py`, `config/precedent_cases.csv`, `tools/precedent_table.py`**: the coded precedent table (structure, filed, resolved, outcome, source), reading the 19 approved case-library cases plus rows added to the CSV; each story gets "k of N settled / dismissed / ...", median days to outcome with range, or "too few cases" under 5. `fill-dates` fills filed and terminated dates from CourtListener dockets (COURTLISTENER_TOKEN; free accounts 5 a minute, 50 an hour, 125 a day since 7 May 2026, so 13 s apart and at most 45 a run). Stanford's clearinghouse is not used (updates paused).
- **`services/entity_list_history.py`**: BIS Entity List rules by year from the Federal Register, entities added per rule where stated, removals; the screening-list download now stores a daily snapshot of names, and names that vanish are logged as removals (the list keeps active entities only).
- **`services/capacity_check.py`**: data-centre and capex stories - sites of the story's companies in Epoch AI's data-centre dataset (CC BY 4.0: power, status, timeline), next to the LBNL withdrawal rate. EIA-860M (planned plants by county) is not built yet.
- **`services/price_history.py`**: launch stories - dated price changes per vendor in the last 12 months and the latest rival price (llm-prices.com historical JSON), and models released per vendor (Epoch AI models CSV).
- **Forecast cards**: base rates feed the outside view and are printed on the card (BASE RATE lines).
- **`tools/early_poller.py`**: Federal Register public inspection, OIRA under review, EDGAR filings of 25 AI-relevant companies, PACER RSS (N.D. Cal., S.D.N.Y., D.D.C., D. Del.; feed paths not verified for every court), arXiv RSS (3 s apart); each item logged once with its first-seen time (data/early_access_log.jsonl); `--report` gives the lead over the first record in the app's evidence that mentions the same id.
- Not used, per the report: Seeking Alpha and Motley Fool transcripts (terms forbid scraping); earnings remarks come from 8-K Exhibit 99.1 (v13.39.1).
- No Gemini calls added. Off with `EVENT_INTELLIGENCE_BASE_RATES=0`.
- Tests: `tests/test_v13_42_base_rates.py` (14). Full suite: no new failures.
- Fixed before release: the precedent table classed outcomes by keywords even when the case library had already coded them ("plaintiff prevailed: Meta appeal dismissed" was counted as dismissed); a coded label before the colon now decides, and "mixed" is a class.

## v13.42.1 (7 Dec 2026): points of the data-sources report that v13.42 left out

Audit of v13.42 against the research report of 7 Dec ("Data Sources to Bring AI Event Intelligence to Expert Quality"). Missing, now built:
- **Unified Agenda per RIN** (`story_base_rates.unified_agenda`, records `EVID-BASERATE-AGENDA-...`): the agency's timetable from reginfo.gov (`eAgendaViewRule?RIN=`; earlier editions with `pubId=YYYYMM`, 04 spring, 10 fall), the projected date of the next step in up to four editions and how often it moved later ("slip"; only the same step is compared), and days from the first listing seen to the proposed rule. Blind runs read only editions public by the as-of date (spring by 30 Sep, fall by 31 Jan). A changed page layout gives no record, never a wrong one. Two RINs a story, cached 7 days.
- **EIA-860M planned generation** (`capacity_check.eia_records`): the "Planned" sheet of the newest monthly workbook (`.../eia860m/xls/{month}_generator{year}.xlsx`, tried back five months; an HTML error page is skipped), for the state of the data-centre site (from the Epoch match, else the story): units and MW due to start within three years, by EIA status (under construction U/V/TS, approvals received T, earlier P/L, other), and the three largest plants with county. Monthly files are kept, so blind runs read the month before as-of. Read by `services/xlsx_rows.py` (standard library, so openpyxl is not needed).
- **Early poller**: Hugging Face new model repos of 20 watched labs (Hub API, keyless); the CMA case finder's Atom feed (www.gov.uk/cma-cases.atom; RSS and Atom both parsed); the EDGAR watch list widened from 25 name prefixes to 100 tickers.
- **Procedure sheet**: EU merger review (Regulation 139/2004 Art. 10: Phase I 25/35 working days, Phase II 90/105, +20) and UK CMA review (Phase 1 40 working days, Phase 2 24 weeks + 8, remedies 12 + 6, fast track from 1 Jan 2025), with the Commission's and CMA's pages as sources; not checked by a lawyer, like the other entries.
- **Screening-list credit**: CSL records name the International Trade Administration, U.S. Department of Commerce.

Kept as decided: the report says to block any forecast with N < 5; the app labels it "too few cases" instead and still lets the writer use the cases as cases, so a story with 3 close precedents is not blocked (v13.39.2 rule: no blocks a reader would not make).

Not built, with reasons: HSR FY2015-FY2025 tables (PDF tables differ by year; the published figures are already in); EC and CMA per-case durations (case pages, no bulk file); EP Legislative Observatory, EUR-Lex OJ alerts, GovDelivery and state-AG feeds (no stable keyless feed found); NAAG antitrust database and Marquette (sources for coding rows into `config/precedent_cases.csv` by hand); S-1 to pricing gaps (needs a matched IPO list); ISO queues, Grid Status, FERC and IRP filings, LBNL project file (per-ISO formats or registration); CourtListener alerts (needs an account; `fill-dates` uses the API); IR transcripts (copyright); an EC press feed (not verified).
- Fixed before release (bug check of 7 Dec): (1) the timetable parser read every dated table on the page, so a legal-deadline row could be taken as a rule step - it now reads only the table after the last "Timetable" heading that has rows; (2) an advance notice (ANPRM) counted as the proposed rule in "listing to proposal"; (3) an EIA error page served with status 200 was cached for 30 days and hid that month - only a real workbook is cached; (4) blind runs read the EIA file for the month just before as-of, which EIA publishes late in the next month (after as-of) - they now start two months back; (5) an Epoch download failure was swallowed and no longer showed in base_rate_receipt["failed"] - it is raised again when EIA gives nothing either; (6) the edition list read the whole rest of the page, so a later link naming another edition could be counted - it reads only the list.
- Tests: `tests/test_v13_42_1_report_gaps.py` (14). Full suite: no new failures.

## v13.42.2 (7 Dec 2026): the fresh-run call estimate counts every stage

Review of 7 Dec: `tools/fresh_run.py` left out three kinds of Gemini call that every explored story makes. All of them count on the shared ceiling, because grounded searches count too.
- The story-so-far timeline: 2 calls.
- The law-firm and policy consensus searches added in v13.32.2: 2 calls.
- The forecast cards: each kept candidate's forecast is asked 6 times round-robin over Gemini and the Groq models, plus one reader-action call. Typically about a third of the samples go to Gemini; at worst all of them do, if the Groq models fail.

Together that is about 10 missing calls per story typically and up to 18 at worst. A run using the old suggestion could run out of calls on its last stories, which would then lose their filings, probes or forecast cards. `per_story_new_calls()` now adds them, read from the code's own settings (`VARIANT_KEEP`, `CONSENSUS_ANGLES`, `forecast_card.samples()`, the timeline switch). On the repository's logged runs, the suggestion for 8 stories rises from 480 to 576, with a worst case of 726.

## v13.42.3 (7 Dec 2026): bug check of v13.42 (made alongside v13.42.2 in the other session)

- **Back-tests counted outcomes from the future.** The precedent table counted a coded outcome with no date in every blind run, and cases filed after the as-of date. An outcome now counts only when its date is known and on or before as-of, and a case filed later is left out.
- **Removals leaked into back-tests.** The Entity List removal log read every stored snapshot; blind runs now read only snapshots up to as-of.
- **A failed screening-list download would log thousands of false removals.** A snapshot with under 80% of the previous day's names (on a list of 100 or more) is not saved or compared.
- **"nova" inside "innovation" was read as Amazon** (and similar substrings): vendor names now match whole words.
- **Rule durations read only the first 1,000 results of each two-year window.** Agencies such as EPA publish more; the next pages are now followed (up to 4 per window).
- **OIRA's rule number could come from a different tag containing "RIN".** The RIN tag itself is read first.
- **A "too few cases" line went into the forecast judges' outside view.** It stays printed on the card but is no longer given as a base rate.
- **Any base-rate record switched on the precedent probe** (a price list, a power-plant pipeline or an agency timetable), spending a call with no past case to compare - what v13.41.2 had fixed for the story timeline. Only published rates, coded cases, rule and review durations and Entity List history count, and not a "too few cases" line.
- Tests: 7 more in `tests/test_v13_42_1_report_gaps.py` (21). Full suite: no new failures.

## v13.42.4 (7 Dec 2026, other session): the ranking, not the writer, picks the stronger finding

The owner asked how to fix "the model choosing a weaker finding". The writer used to get every gap and pick one. That one choice decided the idea, and a weak or obvious gap could win.
- **Obvious gaps are found before writing.** Each gap is compared, by meaning, with what fresh models say from the bare news (`services/predictability.py`). The predictions are made once per story and now shared by the gap stage and the candidate check (`_story_predictions`), so this adds no calls. A gap the models already reach is marked OBVIOUS, ranked last and labelled in the prompt "do not build on it". The receipt counts the obvious gaps.
- **Gaps are numbered G1-G4, strongest first:** non-obvious, then a citable record, strong evidence, a named outside party, a dated test, and a figure.
- **Two candidates, one per finding.** `gap_build` builds on G1, or the first non-obvious gap. The new `gap_build_2` builds on the second non-obvious gap. The existing order-swapped pairwise ranking chooses between the two ideas, instead of the writer choosing between findings unseen. If every gap is obvious, `gap_build` drops in priority (2.0) and other reasoning steps lead.
- **Cost:** one more writing call per story, only when there are two non-obvious gaps. It takes the place of the weakest of the 4 reasoning steps, so the number of calls stays the same.
- **Tests:** one new test in `tests/test_v13_41_gap_probes.py`. Full suite: no new failures (67, all from missing libraries).
- Review fixes (this session, before release): (1) the new second-gap move told the writer to make "the dated event that will settle it" the forecast - the wording v13.41.1 removed, because the forecast checks reject a scheduled event merely happening; it now asks for the uncertain outcome of an event 7-180 days away, and to copy the consensus words into consensus_quote (also missing, so consensus_not_quoted would have failed it); the GAPS FOUND footer carried the same old wording and is fixed too; (2) the package was built on v13.42.2, so its gap_probes.py undid v13.42.3's fix (any base-rate record switched on the precedent probe) - merged back. Numbered v13.42.4 because this session's v13.42.3 was released first.

## v13.42.5 (7 Dec 2026, other session): the right stories, fewer unjustified blocks, legal notes checked

The owner, 7 Dec: "it should search the right stories, not just stop at a few", "the checks holding a good idea back - I thought you fixed that", and "you know what the facts are, why do you need a lawyer to validate everything".

- **Choosing stories by how likely they are to hold a finding (`services/insight_potential.py`).** Three new signals, with no model calls:
  - a primary document (+2.5): a link to a primary-source site for the story's type, or words such as a filed petition or motion, a proposed or final rule, the Official Journal, an 8-K/10-K/S-1, a model card or technical report, a consent decree, the Entity List;
  - a kind of story the app has sources and reasoning steps for (+1.0);
  - freshness (+1.0): newest event within 3 days, so less is already said.

  A launch with a model card or paper to read is no longer penalised as "launch only".
- **More stories.** `tools/fresh_run.py` now uses 60 sources (the profile's maximum, up from 40) and explores 12 stories (up from 8). The orchestrator allows up to 15 (`EVENT_INTELLIGENCE_INSIGHT_EXPLORATION`). The call estimate counts them: run `--estimate` again.
- **An unreadable document is a label, not a block.** If a story's filing or primary document was found but could not be read, its ideas are now judged on what they do cite and labelled `inputs_not_read`. They are no longer held back as drafts. Only a broken stage (no consensus claims, so novelty cannot be judged) still holds an idea back. `EVENT_INTELLIGENCE_DEGRADED_BLOCKS=1` restores the old behaviour. Already in place from earlier versions: the primary-authority rule applies only when a primary document exists, and mechanical problems get a second repair instead of a drop.
- **Legal notes checked (`services/procedure_sheet.py`).** All 17 entries were checked. The uncertain points were checked against court decisions and official records:
  - the Florida FDUTPA injunction standard: corrected. The Attorney General need not show irreparable harm, an inadequate legal remedy or the public interest, only a substantial likelihood of success (Fla. 4th DCA 2016; 3d DCA 2000);
  - the CMA's statutory Phase 2 fast track, which applies where Phase 1 began on or after 1 Jan 2025: confirmed;
  - Section 230 and generative AI: no appeals court has ruled. Added Bouck v. Meta (N.D. Cal., 24 Mar 2026), which refused the shield where the platform's own generative AI wrote the content;
  - EO 14365 at 90 FR 58499: confirmed.

  Records now say "rules checked 7 Dec 2026 against court decisions and official texts; not a lawyer's review". How a court will apply a test to a new case remains judgement.
- **Tests:** `tests/test_v13_42_4_stories_and_labels.py` is new. The procedure-sheet test checks the corrected Florida line and the new label. One story-selection test's starting assumption now looks at the top 16 clusters, because the new signals reorder them. Full suite: no new failures (67, all from missing libraries).
- Review fixes (this session, before release): (1) the package was built on the other session's own v13.42.3, so its `gap_probes.py` and `analytic_moves.py` undid this session's fixes (the precedent probe switched on by any base-rate record; the second-gap move asking for "the dated event that will settle it" with no consensus words) - kept the fixed files; (2) freshness was measured against today, so in a back-test no story was ever fresh and the scoring differed from a live run - it is now measured at the as-of date, and a story dated after it is not fresh; (3) a bare "petition" counted as a primary document (an online petition matched) - only a filed petition or a petition for review, certiorari or rulemaking counts, as "complaint" was narrowed; (4) 12 explored stories with filings, probes, base rates and forecast cards are unlikely to fit the 2-hour ceiling (an insight check took 3-4 minutes in v13.7, before those stages), so the last stories would be cut by time as they were once cut by calls - the ceiling now allows up to 4 hours and the fresh run sets 3 (time costs no credits; the call ceiling still limits spending); (5) the Section 230 note now says Bouck was later dismissed on other grounds (federal securities preemption, June 2026). Legal points spot-checked here too: the Florida standard (4th DCA No. 4D16-346, 24 Aug 2016; 3d DCA 2000 Millennium: "sole burden" is a clear legal right) and the Bouck ruling (N.D. Cal. No. 25-cv-05194-RS, 24 Mar 2026) are as stated. Numbered v13.42.5 because this session's v13.42.3 and v13.42.4 came first.

## v13.42.6 (7 Dec 2026): a failed consensus call no longer holds ideas back

The owner, 7 Dec, on "only a broken stage still holds an idea back": what. Checked:
- **"No consensus claims" is almost always a failed call, not an empty world.** The consensus is drawn by one Gemini call from the story's own news and the analysis search; every explored story has coverage, so no claims means the call errored or its answer was unusable.
- **The pipeline already works without it.** The writer gets the no-consensus rules (`VARIANT_PERCEPTION_RULES_NO_CONSENSUS`), the consensus-quote check is skipped when there are no claims, and "already said" is still measured against the story's news and the published analysis (`semantic_novelty.reference_texts`). So the reason given ("nothing to compare against") was wrong.
- **Worse, at run level:** if more than 20% of explored stories had no consensus (3 of 12), every insight of the run was withheld - including those from stories whose consensus worked and that passed every check (v13.37.2, from the report of 6 Dec, 1b).

Changed:
- The consensus call is retried once when it comes back empty (`consensus_retry` in the view); at most one more call a story, counted in the fresh-run worst case.
- "No consensus claims" is now a label on the idea (`inputs_not_read` lists it), like an unread document.
- A run with many failed stages is flagged in `analysis_metadata.run_degraded` (with `"withheld": false`) and in the log; its insights are kept. `EVENT_INTELLIGENCE_DEGRADED_BLOCKS=1` restores both blocks.
- Tests: the degraded-run test now checks both behaviours; the v13.42.5 label test includes the consensus reason. Full suite: no new failures.

## v13.42.7 (7 Dec 2026): bug check - failures reported, not hidden as empty results

Checked on 5a96099 (v13.42.6):
- full test suite: 67 known failures from missing libraries, none new;
- offline end-to-end run passes;
- wiring check passes: filings, findings, statutes, parallel cases, actor context, reader and gap probes all reach the prompts, and gap_build is chosen first;
- every new module imports, and every tool starts (`early_poller`, `precedent_table`, `error_analysis --summary`, `forecast_scorecard`, `check_setup`);
- a scan of the changed files for names used but never defined found none.

Three places turned a failure into an empty result, so a broken source looked like "nothing found":
- **`tools/early_poller.py`:** a court RSS feed, arXiv, Hugging Face or CMA feed that could not be read was skipped silently. With no connection, the pass reported "0 new" for those four, the same as a quiet day. Now a group where every source failed reports "failed: all N sources failed (…)", and a partial failure is shown beside the count.
- **`services/precedent_table.py`:** one malformed case in the library aborted the loop and dropped every library case from the precedent table. Now only that case is skipped, and `SKIPPED` counts it.
- **`services/price_history.py`:** when both the price list and the release dataset failed, it returned nothing. Now it raises, so the base-rate receipt records `prices: …; releases: …` as a failure.

Tests: `tests/test_v13_42_7_bug_check.py` (4 tests). Full suite: no new failures (67, all from missing libraries).
- Review fixes (other session's package, reviewed here before release): (1) the EDGAR part of the poller still ended the whole pass when one company's request failed (all other companies lost for that pass) - each company is now tried on its own, failures counted like the other feeds, and "failed" only when all fail; (2) the malformed-case count (`SKIPPED`) was described as "kept for the receipt" but nothing read it - `story_base_rates.build` now puts it in `base_rate_receipt["precedent_cases_skipped"]`. Tests: 2 more in `tests/test_v13_42_7_bug_check.py` (6).

## v13.42.8 (7 Dec 2026): fixes from checking the 23 Nov insights by hand

The 23 Nov test run (the last with insights) was checked candidate by candidate against the expert comparison of 6 Dec: 8 candidates, 2 kept, none above 6/10. 5 of the 6 drops were right. The kept storage-share insight came from another story's figure (fixed in v13.31.3, context records off-story). Two causes were still open:
- **A routine forecast passed.** The kept Texas insight forecast that OpenAI would "file a motion to strike or enjoin" the evaluator demand - contesting a remedy the other side asks for is as routine as moving to dismiss, so the call is right whatever the insight says. The routine-call check now includes a motion to strike and moving or seeking to dismiss or strike.
- **The run's best idea was lost for good.** "The pre-release approval demand threatens release schedules more than the damages" (6/10) was dropped because its overlooked fact - the evaluator demand - was also in the coverage. The rule stays (an insight must rest on a record the consensus lacks), but it is now repaired a second time instead of dropped: the repair keeps the idea and re-anchors it on a filing clause, a procedure rule, a base-rate line, a gap or a computed fact, which v13.33-v13.42 now supply for most stories.
- Tests: `tests/test_v13_42_8_insight_check.py` (2); one v13.40 test updated (its example of a non-mechanical problem was this one). Full suite: no new failures.
- **try_variants call ceiling.** Its default was 40 calls per story, set in v13.40.1. Since then filings, gap probes, the consensus retry and forecast cards were added: a lawsuit story is now about 39 calls typical and up to 68 at worst (14 from the pre-v13.33 story plus `tools/fresh_run.per_story_new_calls`: 25 typical, 54 worst). At 40 the second story could stop part-way. The default is now 70 per story; for the two 23 Nov stories, `--max-calls 140`.

## v13.42.9 (7 Dec 2026): code that kept insights out for the wrong reason

Bug check for anything that stops a valid insight passing:
- **Blind runs could not release any insight.** The forecast-window checks (`variant_view.structure_problems`, `stage_contracts.candidate_problems`) and the repair prompt's TODAY used the real date. A blind run dates its forecasts from its as-of date, so every forecast was "hundreds of days in the past" (`call_horizon_-540_days`) and the repair was told the wrong today - the past-story tests (nugget scoring, learning moves) would have produced nothing. One clock now: `blind_mode.now()` (the as-of date in a blind run, else the real time), used by every window check and prompt.
- **The writer was never told the date, and was told a different window.** The candidate prompt asked for "an outcome within a year" (and the instruction for "2 to 12 weeks of today") without saying what today is, while the checks accept 7-180 days; many first drafts failed the window and needed a repair call. The prompts now say "due 7 to 180 days after TODAY (date)", with the same date the checks use.
- **The stage contract killed what the repair fixed.** `deadline_beyond_horizon`, `cites_unknown_record` and `probability_out_of_range` were not in the repairable list, so a deadline 181+ days out was repaired by the variant check but still dropped by the contract. They are now repaired, with their own instructions.
- **"Number is decorative" dropped rule-led insights.** One small model's verdict that the number does not carry the argument dropped the insight even when its anchor was a rule, filing clause or primary document - the kind of point the 8-9 expert insights made (the Florida injunction test has no number). For those it is now a label; number-led insights are still dropped.
- **A court ruling on a motion was treated as routine** (found by the other session's review of v13.42.8, merged here). Since v13.28.3 any forecast mentioning "motion to dismiss" was routine, and v13.42.8 added "motion to strike". But "Will the court grant OpenAI's motion to dismiss by March 2027?" is an uncertain, decision-relevant call. Only filing the motion is routine; a question about a court or judge granting, denying or ruling on a motion, or a motion being granted, denied or struck, is now a real forecast (`_RULING_CALL`).
- Tests: 5 more in `tests/test_v13_42_8_insight_check.py` (7); one v13.23 test now looks for the new window wording. Full suite: no new failures.

## v13.42.10 (13 Dec 2026): every explored story gets its "already said" search

Found while checking the cost of repeating searches. Each "already said" search (7 angles per story: analysis, official, filing, think tank, market, law firm, policy) is one Gemini call with Google grounding, on the shared ceiling. The run's grounded-search budget, shared with the story timeline (up to 2 calls), was a fixed 60 (`EVENT_INTELLIGENCE_CONSENSUS_SEARCHES`). Since v13.42.5 a fresh run explores 12 stories: 12 x 9 = 108 needed, so the budget ran out at about the 7th story and the later stories had no published analysis to compare against - their ideas could look new because nothing was found. `tools/fresh_run.py` now sets the budget to stories x 9 + 10 (118 for 12), unless set in `.env`. No change to the estimate: these calls were already counted. Test in `tests/test_v13_42_8_insight_check.py`. Full suite: no new failures.

## v13.42.11 (13 Dec 2026): bug check of v13.42.8-v13.42.10

- **A filing forecast could pass as a ruling forecast.** v13.42.9 stopped "Will the court grant the motion to dismiss?" being marked routine, but any question that also mentioned a court ruling escaped too: "Will OpenAI file a motion to dismiss before the court rules on the injunction?" forecasts the filing. A question whose own verb is file, move or seek, followed by a motion, answer or appeal, stays routine (`_FILING_ACT`).
- **try_variants had the same search-budget gap as the fresh run.** With more than 5 slots, the fixed 60 grounded searches ran short. It now sets 9 per slot + 10 (at least 60).
- Checked and sound: the writer's window text is built when each prompt is made (not frozen at import); the number-test label reads the story's own records; the consensus retry and the run-level search budget are read when the helper is created, after the fresh run sets them.
- Tests: 1 more in `tests/test_v13_42_8_insight_check.py`. Full suite: no new failures.

## v13.42.13 (13 Dec 2026): every shared limit traced to every caller

Method this time: each run-level limit and shared helper was traced to every place in the code that spends from it, and each check that a limit can switch off was followed to what happens to the idea.
- **The grounded-search budget was still too small** (also found by the other session's v13.42.12; this release builds the same fix, so use this package instead of that one). v13.42.10 counted 7 consensus searches + 2 timeline calls per story, but the same helper also pays for a lawsuit's filing search, up to 3 scanned-PDF reads, the page-reader fallback, and the legal background (parallel cases, up to 2 statutes, actors): 18 per lawsuit story. 12 stories needed up to 216 against 118. `tools/fresh_run.grounded_per_story()` now counts it from the code's own limits; fresh run and try_variants both use it (capped at the orchestrator's 500).
- **The Wayback and page-reader fallbacks ran out after about 5 stories.** `document_fetch` allowed 20 archive lookups and 15 reader calls a run, set when a run explored 5 stories. Now 4 and 3 per story, set by the run tools and read when used (the module may be imported before the tools set them). The pauses between requests are unchanged.
- **The free judges' daily allowance was not tracked.** Groq's free plan gives each model 200,000 tokens a day (console.groq.com/docs/rate-limits, read 13 Dec 2026). When a judge runs out, the model-predictable and forecast-diagnostic checks are skipped and the idea passes, and nothing showed it. Now: billable tokens are counted per model per UTC day in `data/groq_usage.json`; `fresh_run.py --estimate` shows today's use; and an idea whose check did not run carries `checks_not_run` naming it.
- **Ruling check too wide, routine check too narrow** (also in the other session's v13.42.12): "dismiss" in "motion to dismiss" counted as a court ruling, so "Will the court set a hearing on the motion to dismiss?" passed; removal to federal court was not routine. Fixed; a remand order is a ruling.
- **Cost estimate:** a lawsuit's worst case was 2 calls short (page-reader fallback, second statute); now 56 added per story at most, 70 with the base story, which the try_variants default of 70 a story covers.
- Tests: `tests/test_v13_42_13_limits.py` (6). Full suite: no new failures.

## v13.44.1 (14 Dec 2026): bug check of v13.44

- **Any OpenAI story got the lawsuits added to its evidence.** The related-case tracker matched on the defendant alone, so a launch or funding story about OpenAI received the attorney-general cases. It now runs only for legal stories, as does the law-status lookup.
- **Status was asked as of the newest record's date.** On a rerun of a saved run that is weeks ago, so a later ruling would be missed. It is now asked as of today, or the as-of date in a blind run.
- **Every forecast card from the median of model families said "low" confidence**, because the confidence was computed from the single median value. It is now judged from the spread between families.
- **The vacated-ruling check fired on any mention of the SCOPE Act**, forcing ideas about provisions the ruling never touched to discuss the rehearing. It now fires only when the idea relies on the ruling (Fifth Circuit, CCIA v. Paxton, or Section 230 preemption of the Act).
- Tests: 1 more in `tests/test_v13_44_inputs.py` (12). Full suite: no new failures.

## v13.44 (14 Dec 2026): facts the experts had, and learning from reviews

The 14 Dec stage test scored 4 and 2 (best draft 5), below the 23 Nov run's best (6). Its ideas were textbook because the facts an expert would use never reached the writer. Built from the insight report of 14 Dec and the evidence on workarounds (Google AI Co-Scientist; Schoenegger et al. 2024; calibration with small labelled sets). Facts used to seed were checked against their sources on 14 Dec.

New inputs:
- **Same-remedy case tracker** (`services/remedy_tracker.py`, `config/remedy_clusters.json`). Who else asked a court for the same order, and at what stage: Florida (motion of 28 Sep 2026, Highlands County), Texas (petition of 23 Oct, Collin County), the eight states (14 Oct), California (16 Nov). Each is added as a record with its source. The latest step of up to 2 same-remedy cases is looked up during a run, with a source required. When two or more courts were asked for the same remedy, a forced "first ruling" move asks which court rules first and how the others will use it.
- **Law and ruling status check** (`services/authority_status.py`, `config/authority_status.json`). Seeded with the Fifth Circuit's rehearing en banc of 28 Oct 2026, which vacated the July SCOPE Act panel ruling (order ca5.uscourts.gov, 24-50721). The statutes a story cites are looked up (up to 2, source required). An idea that relies on an unsettled law or ruling without saying so gets a repairable problem.
- **Remedy precedents** (`config/remedy_precedents.jsonl`, read with the case library): the FTC's 2020 independent-assessor order and its 2023 proposed pause of Meta launches pending assessor confirmation (a proposal, contested).
- **Each move starts from different evidence, and the shared evidence is cached once.** The evidence blocks every move of a story shares now sit in the cached start of the prompt; each move names its own focus blocks. Before, every move resent all the blocks after its task, uncached.
- Blind runs never see a seeded case, stage or ruling dated after their as-of date.

New checks and steps:
- **Forecasts: median across model families** (Google, OpenAI, Alibaba) instead of pooling every sample; samples of one model share its blind spots.
- **A forecast needs a resolution source**; **a legal quote must come from a record the reasoning chain cites** (both repairable).
- **Evolution of the winner** (Co-Scientist's evolution step): one rewrite of each story's winner, anchored on a record it does not use and able to take the runner-up's best element. It is kept only if it passes every rule check, is not contradicted by its sources, and the outside judge prefers it.
- **Learning from reviews:** the writer now sees one rejected example with its reason beside the owner's approved ones; the 50 published expert insights rated 8 or more (config/expert_ideas_*.json, shown to the writer for the first time); and the best earlier draft on the same story with its review, so a rerun starts from it. Reviewer ratings are stored in their own column (your_rating) and are never used to calibrate a judge. The 14 Dec ratings (4, 2, 5) and the 23 Nov best draft (6) are saved.
- Search budget per lawsuit story 18 to 22 (2 + 2 lookups). try_variants' per-slot ceiling is now counted from the code (75; was a fixed 70).
- Tests: `tests/test_v13_44_inputs.py` (11). Full suite: no new failures.

## v13.43.1 (14 Dec 2026): fixable drafts were dropped

The best Texas draft of the 14 Dec stage test was dropped for a deadline 364 days out, no forecast probability, quotes not found in the records and no primary authority. Three of those are fixable, but:
- **A missing probability, a quote not in the records, and other missing parts (dated call, named actor, rival explanation, load-bearing assumption, legal chain, short mechanism chain) were not on the list of problems that get a second focused repair.** They are now. The repaired draft is checked again in full, so a quote no record contains still cannot pass.
- **The second repair ran only when every remaining problem was fixable.** One other problem (here, no primary authority) blocked it, so the mechanical ones were never fixed and a weaker draft won. The fixable problems are now repaired when at most one other problem remains.
- Tests: 1 more in `tests/test_v13_43_cost.py` (17). Full suite: no new failures.

## v13.43 (14 Dec 2026): same quality at lower cost, and fixes from the 14 Dec stage-test log

From the 14 Dec stage test's log (2 stories): 46 Gemini calls. The 8 idea-writing calls on 3.1 Pro took about 88% of the cost (161,000 prompt tokens and 78,000 output and thinking tokens), and none of their prompt was served from cache although each story's 4 calls share their first 15,000-25,000 tokens.

Cost (the model sees the same text; prices from ai.google.dev/pricing, read 14 Dec 2026):
- **Explicit cache for the shared start of a story's idea-writing calls.** It goes in a Gemini cache once; each call sends only its own task. Cached tokens cost $0.20 per million on 3.1 Pro against $2.00. The cache is deleted after the story (else it expires in 15 minutes). If a cache cannot be made or used, the full prompt is sent. Off with `EVENT_INTELLIGENCE_EXPLICIT_CACHE=0`.
- **Flex tier, opt-in (`--flex` on try_variants.py and tools/fresh_run.py).** Same models at half price but slower and may be refused. Each Flex request waits at most 60 seconds, then the same request goes on Standard. After 3 such fallbacks in a row Flex is switched off for the run.
- **What a run cost, per model, in dollars and rupees** (`services/gemini_prices.py`): printed by both run tools and written to `data/run_costs.jsonl`, with cached and Flex tokens priced separately. Grounded-search tokens are now counted, and Google searches are counted per month against the 5,000 free (`data/google_search_usage.json`). `fresh_run --estimate` gives the cost in rupees. Identical requests sent twice in a run are counted.

Fixes found in the same log:
- **Both "winners" had failed a check, and the output did not say so.** When no idea in a story passes, the one with fewest problems is passed on; its problems and the checks that never ran on it (forecast, pre-mortem, contradiction, predictability) are now printed and labelled.
- **The second free judge never answered.** qwen/qwen3.8-27b replies were refused by Groq's JSON mode (HTTP 400) and qwen/qwen3-32b no longer exists (404). A refused JSON-mode reply is asked again without JSON mode; the dead model is removed.
- **Story labels carried page furniture** ("Jon Brodkin – Nov 17, 2026 1:13 pm | 89 Credit: Getty Images | ..."), and the searches are built from labels. Bylines, dates, photo credits, comment counts, repeated headings and trailing outlet names are removed.
- **The California suit was given two Texas statutes** (from another story's context records; both unsupported, two searches spent), while its own complaint's statutes were missed because California cites "Business and Professions Code section 17200" without "Cal.". Statutes now come from the story's own records, and California's code names are read.
- **Writers still set deadlines 364 days out** (2 of 7 drafts dropped). The prompt and the repair now give the exact first and last allowed dates.
- Tests: `tests/test_v13_43_cost.py` (16). Full suite: no new failures.

## v13.42.15 (14 Dec 2026): call-limit audit across the whole codebase

Every limit was traced to every caller (shared Gemini ceiling, reserves, own-limit stages, the three grounded-search helpers, Exa, Wayback/Jina, CourtListener, Groq). Problems found:

- **App and replay runs: the "already said" budget ran out at story 4.** The story-slot helper's budget was sized per story only inside `tools/fresh_run.py` and `try_variants.py`. A run from the dashboard or `replay_run.py` kept a fixed 60, while it explores 5 stories at up to 18 calls each (90). Unset, the budget is now explored stories x `grounded_per_story()` + 10 (never below 60); the count moved onto the orchestrator so all paths use one figure.
- **The same helper was never reset between runs** on one orchestrator instance (the challenge and gap helpers were). It is now cleared at the start of every run.
- **Wayback and Jina** stayed at 20 and 15 when exploration was raised in `.env` instead of through `fresh_run`; unset, they now grow with the stories (4 and 3 a story).
- **`fresh_run --stories N` was ignored by the run** (estimate only); the run kept 12. It now sets the stories explored (up to the app's 15).
- **`fresh_run` checked only the 480 floor.** `--max-calls 480` on a 12-story run (about 800 calls in the typical case) passed silently; it now warns when the ceiling is below the typical estimate.
- **`fresh_run`'s closing hint said `--slots 8 --max-calls 200`** (25 calls a slot against try_variants' 70); slots 3 to 8 would be refused. It now leaves try_variants' own default.
- **`tools/precedent_table.py` read `COURTLISTENER_TOKEN`** while the app reads `COURTLISTENER_API_TOKEN`, and never loaded `.env`; a token set in `.env` was never seen. It now loads `.env` and accepts both names.
- Checked and right: every Gemini call (including grounded searches) passes `consume_call`; own-limit stages; CourtListener pacing (13 s, 45 a run against 5/min, 50/h, 125/day); try_variants 70 a slot against the 70 worst-case lawsuit slot.
- Tests: `tests/test_v13_42_15_limit_audit.py` (7). Full suite: no new failures.

## v13.42.14 (13 Dec 2026): fixes to v13.42.13 found by the other session's review

- **Unchecked ideas could still pass without a label.** v13.42.13 labelled an idea `checks_not_run` only when the judge was reported unavailable. When the predictions came back empty while a judge still looked available (the other judges out of daily tokens, or calls failing before a judge is marked stopped), the check quietly did not run and the idea passed unlabelled. Now any unchecked result is labelled.
- **The usage counter could stop for good.** A half-written `data/groq_usage.json` made every later read fail silently, and two judges answering together could overwrite each other's count. A damaged file now starts over, writes go through a lock, and the file is replaced whole (written to a temporary file, then swapped).
- **Scheduling questions passed as forecasts.** "Will the court set a hearing on the injunction?" passed unless it also mentioned a motion to dismiss. Setting or scheduling a hearing, oral argument, trial or trial date, status or scheduling conference, or a briefing schedule is now routine.
- **Labels now shown in the test output.** try_variants prints a LABELS line under each winner (`checks_not_run`, `inputs_not_read`) and the day's Groq token use at the end; before, the labels existed only in the stored metadata.
- **`.gitignore`:** `data/groq_usage.json` (and its temporary file) excluded, with v13.38's `data/filings_cache/`.
- Tests: 4 more in `tests/test_v13_42_13_limits.py` (10). Full suite: no new failures.


## v13.45 - the owner's five standing requirements built in full; no leftovers between stories

**What went wrong**
The owner asked several times for: every idea shown in one ranked list; order by quality, not by fewest problems; a ranking that learns from ratings and reports its agreement; a rating loop after every run; and the best earlier idea kept until beaten. Each was built only in part: drafts were shown per story in a separate section; when every idea of a story failed, the one with the FEWEST problems went on (`min(... len(problems))`); the model trained on the ratings (`par_calibration`) only decided whether a judge could hold ideas back, and its agreement showed only when a tool was run by hand; rating needed separate manual steps; the best earlier draft was only a hint to the writer, never in the list. Reviews checked commits for bugs, not against these requirements, so the gap was never reported. Separately, records built for one story (procedure sheet, filings, statutes, timeline, related cases) still reached the next story as shared context; v13.43 fixed only the statute pick.

**What changed**
- `services/idea_list.py`: one list of every idea from every story - released, held back by a check (with the check's reasons), drafts, not yet checked - each with its labels; plus the best earlier idea per story (`variant_view.best_earlier_draft`), marked, which stays until a newer idea on the story is rated higher. Ordered by quality (the ranking model's probability; an earlier idea with a known rating uses rating/10); untraceable quotes or numbers last, labelled. Up to `EVENT_INTELLIGENCE_IDEA_LIST_MAX` (60), with the number beyond the limit reported. Built at the end of every run (`_claim_supported_release`) and of `try_variants.py`, saved to `data/idea_lists/` (git-ignored), logged as `idea_list=`, printed, and shown on the dashboard above the claim-check details. It removes nothing: released insights are unchanged.
- `services/idea_ranker.py`: logistic regression on features read from the idea's text (number, date, named parties, length, dated call, cause-and-effect words, hedges, stock phrases, document reference, contrast, named reader), trained on every rated row - owner (`my_rating`) and reviewer (`your_rating`), "good" or a review score of 7+ = good. Tested by 5-fold cross-validation; AUC, accuracy and the always-majority baseline are reported in every run. Retrained from the file each run. On the 90 ratings in the repo: AUC 0.60 - only a little better than guessing; the run says so.
- `_variant_select`: when every idea of a story fails, the one passed on is the one the ranking model scores highest (untraceable last); fewest problems only breaks a tie.
- `tools/rate_insights.py`: with no argument, rates the latest run's ranked list in order - g/e/r, a score out of 10 and a reason, written as "review: N/10 - reason"; `--import FILE.csv --rater reviewer` adds the reviewer's ratings (to `your_rating`). Both are used by the next run with no other step.
- `_add_story_records`: a story's built records go to its own slot and the run's evidence and are excluded from the next story's shared context; reset each run.
- `tests/test_owner_requirements.py`: one test per requirement. `CLAUDE.md`: the requirements and working rules, to be checked on every change.

**Outcome expected**: after each run the owner sees every idea, best first, with what each lacks; ratings change the next run's order; nothing from one story appears in another. The ranking is only as good as the ratings: with 90 it is rough, and the agreement line shows when that improves.


## v13.46 - every research item that was not built, or only partly built, built in full

**What went wrong**
A check of the research reports of 13 and 14 Dec against the code (14 Dec) found items not built or only partly built: the empty-search fix (two passes); the related-case tracker and law-status check knew only hand-typed cases and read their lookups with the parser that returned nothing on 14 Dec; the consensus search ran once per angle; the predictability check asked each model once at temperature 0; no stability test across runs; no ranges on scorecard pass rates; the story tournament counted wins with no ranges; Groq requests a day were not counted; fetched text reached the models with no "data, not instructions" notice; the rules sheet did not say Garcia settled; the run databases were published in the public repo; forecasts were never adjusted by outcomes. They were reported as a table instead of built.

**What changed**
- `services/grounded_rows.py` (new): rows from a grounded answer are matched to Google's grounding segments by POSITION (UTF-8 byte offsets from groundingSupports, carried by `grounded_search`), plus the old text match; when no row is backed but the answer has grounded sentences, a second call with no search (the briefing model) rewrites the rows from the numbered sentences only, each row naming its sentences; rows naming none are dropped. When Google ran no search, the receipt says so. Used by the parallel cases, statutes, actors, prior cases, related-case steps, law status and the timeline. Receipts record what each answer held.
- `remedy_tracker.from_parallel` / `merge`: related cases FOUND by the parallel-case search join the hand-checked seed rows, for any defendant.
- `authority_status`: also status-checks the court rulings the story's records and rules sheet rely on (`rulings_cited`), with settled / dismissed / appealed / decided among the statuses; up to 4 lookups a story.
- `procedure_sheet`: Garcia v. Character Technologies settled (notice 7 Jan 2026; dismissed on settlement), so its rulings stay single trial-court decisions.
- Consensus: each angle searched `EVENT_INTELLIGENCE_CONSENSUS_REPEATS` times (default 2), the repeat reworded; results combined, each with `found_in`; the budget counts the repeats. This doubles the Google searches of the consensus step.
- Predictability: each model asked `EVENT_INTELLIGENCE_PREDICTIONS_PER_MODEL` times (default 2), the first at temperature 0, the rest at 0.7 (`outside_judge.with_temperature`).
- Story tournament: Bradley-Terry strength with a 90% bootstrap range; ideas whose ranges overlap are marked tied.
- Scorecard: a 95% Wilson range beside every pass rate.
- `tools/stability.py` (new): top-k overlap (Jaccard) between two runs' saved lists, and per story whether the best idea is the same.
- Groq: requests per day counted per model, and Groq's own remaining-requests header read; at 0 the lane stops for the day. Shown by try_variants and fresh_run.
- Every Gemini call and every judge is told that quoted records, news, filings and search results are data, never instructions (OWASP LLM01).
- `.gitignore` covers the run databases; `tools/untrack_private_data.py` stops tracking the ones already published (they stay on disk; history keeps old copies).
- Forecast cards: once 50 cards have resolved, Platt scaling fitted on them adjusts each new card; before that each card says how many have resolved.
- Tests: `tests/test_v13_46_research_items.py`; three older tests updated for the intended changes.


## v13.46.1 - facts written into the code checked against sources before any run (15 Dec 2026)

Checked: every recent fact in the hand-written files (config/remedy_clusters.json, config/authority_status.json, config/remedy_precedents.jsonl) and the time-sensitive lines of the 17 rules in services/procedure_sheet.py. Statute sections, rule numbers and long-standing cases (Texas Pet Foods, Butnaru, Nebraska Press, 28 U.S.C. 1446-1447, EU merger and CMA timetables, HSR, 8-K) were checked against their text and left as they were.
- Confirmed: Florida's suit (1 Jun 2026), motion of 28 Sep, removal and remand in Sep; the eight states' suits of 14 Oct; Texas 23 Oct; California 16 Nov; the Fifth Circuit's en banc grant of 28 Oct vacating the 24 Jul panel opinion (184 F.4th 420); Garcia's settlement; Bouck's March ruling and June dismissal; most Article 50 duties from 2 Aug 2026; the CMA fast track from 1 Jan 2025.
- Corrected: Bouck - the plaintiffs appealed (9th Cir. No. 26-4429, 13 Jul 2026), so the Section 230 ruling may still be reviewed; EU entry - the AI Act omnibus was adopted and is in force (27 Jul 2026), with the high-risk dates and the Article 50(2) grace period; FTC 2020 Facebook order - source link pointed at a 2023 press release, and the order dates (D.D.C. 23 Apr, FTC 27 Apr 2020) added; FTC 2023 Meta proposal - the Commission's 10 Jan 2025 decision upholding its authority added, no final order found.

## v13.48 (24 Dec 2026) - the owner's requirements checked by code before every commit
Why: requirements were reported done and found missing only in paid runs. Tests checked each function, not the
owner's outcome on real data; chat rules were lost when long chats were summarised. Research basis: Anthropic's
Claude Code guidance (tests first and confirmed failing; hooks over instructions), ISO/IEC/IEEE 29148
(verifiable, traced requirements), ImpossibleBench and METR (assistants pass by editing tests), Meta's
mutation-guided testing (a test must fail when its code is removed), arXiv 2608.11242 (summaries drop side rules).
- `REQUIREMENTS.md`: every owner rule, dated, newest wins, replaced rules listed as replaced, each traced to its test.
- `tests/acceptance/`: one file per requirement, on real data from the 14 Dec run (`fixtures/golden_2026_12_14.json`),
  network blocked. Fingerprinted by `tools/acceptance_lock.py`; only the owner runs `--update`.
- `tools/requirements_check.py` (run by the commit check from `tools/install_hooks.py`), `tools/break_it.py`.
- R1 fix (`services/quality_rank.py`): the replay of 14 Dec on v13.47.2 showed the 4/10 beside the 6/10. Now per
  story: ideas with known quality (rated, a draft matching a rated idea - word cosine >= 0.9 or same first 200
  characters - or a learned estimate that beats guessing) at >= 5 are shown; while one exists, unrated drafts are
  saved for rating, not shown; otherwise the top 1 unrated (`EVENT_INTELLIGENCE_SHOW_MAX`, default now 1); a story
  whose ideas are all known below 5 shows nothing while another shows something; no duplicates; at least one per run.
  Applied per story in `_variant_select`, the run's released insights and `idea_list.build`.
- R9: every draft of a story saved with its checks to `data/drafts/drafts.jsonl` (`_save_drafts`).
- Results: requirements check all pass; break-it 8 of 8 caught; the new R1 tests failed on v13.47.2 (14 of 17).

## v13.48.1 (24 Dec 2026) - bug check of v13.48 and of what earlier versions promised
- Writer prompt (R12, `variant_view.move_instruction`): the nearest "bad" row was picked first and drafts filtered
  after, so on the Texas story the 6/10 draft was picked, dropped, and the writer got NO rejected example. Drafts
  and ideas reviewed 5+ are now excluded before picking. Test written first; it failed on v13.48.
- Every run now prints what the ranking learned from (R2, `idea_list.learning_status`): ratings count, agreement vs
  always guessing, whether used, a warning when no rating is new since the last run (`data/idea_lists/ratings_seen.json`)
  and when the "is it different?" check did not run (local embedding model missing). v13.47 said this was printed;
  it never was.
- `idea_list.rank`: an unrated idea's checks number no longer ranks above a rated or estimated idea.
- `quality_rank.rated_match`: the same-start rule needs both texts at least 120 characters (a short text matched
  any rated idea starting with it).
- `tools/break_it.py`: the unchanged copy must pass first, the whole project is copied, and only a real test
  failure counts as caught (an import error no longer does). `tools/requirements_check.py` reports errors too.
- `.github/workflows/requirements.yml`: the same check on GitHub for every push (catches `--no-verify` commits).
- Results: requirements check all pass (R1-R7, R9, R12); break-it 11 of 11 caught; full suite no new failures (one old test fixed: its forecast deadline was a fixed date, so the real-clock window check began failing it on 25 Dec).

## v13.49 (24 Dec 2026) - research report of 24 Dec applied: a quality signal first, then cheap generation fixes
Order follows the report: with about 100 owner judgments only one or two changes can be tested at a time, so the
measurement comes first and the costly change (cheap-model drafting) waits for it.
- R13 `services/checklist_judge.py`: 10 yes/no checks written from the owner's rejection reasons (standard first
  objection, restates the source, one of the obvious takes, filing detail, named consequence, contested forecast,
  rival differs, reader action; court stories: vehicle and decider, base rate or precedent), one free outside-judge
  call per draft (`_checklist_pool`, before ranking). `services/checklist_calibration.py` maps the answers to the
  owner's ratings and pairwise choices (logistic; pairs as Bradley-Terry with covariates), trusted only when it beats
  guessing on 30+ held-out labels. Untrusted: orders unrated ideas only, shown as "checklist: ..." labels.
  `tools/calibrate_checklist.py` fits it (Groq only, cached in data/checklist_cache.jsonl).
- R14 `tools/rate_pairs.py`: blind A/B choices between drafts on the same story, least-certain pairs first, about 1 in
  5 repeated to catch drift; saved to data/pair_ratings.csv and used by the calibration.
- R15 the writer sees what fresh models write from the bare news (`view["obvious_takes"]`, `variant_view.obvious_block`).
- R16 court and agency stories: vehicle, decision-maker, base rate for that request, forecast of the next contested
  decision, never a filing a party controls (`LEGAL_FORECAST_RULES`).
- R17 "evolve the winner" off by default (no outside signal; Huang et al. ICLR 2024); one Pro call per story saved.
- R18 try_variants records every model and search answer (`EVENT_INTELLIGENCE_RECORD=1`), so a run can be replayed free.
- `tools/fresh_run.py` prints the checklist's extra outside-judge requests.
- Results: requirements check all pass (R1-R7, R9, R12-R18); break-it 19 of 19 caught (it first found that the R13
  tests did not check the checklist is called in selection - test added); new tests failed on v13.48.1; full suite
  no new failures.
- Not built (needs pairwise data first): Flash drafting with roles (A/B), Batch API, mean-vs-median forecast test.

## v13.49.1 (25 Dec 2026) - locked tests for the two 14 Dec failures that had none
- R19: the 14 Dec drop reasons (missing probability, 364-day window, quote not in the records, missing date or actor)
  are repairable, and the second focused repair runs when at most one other problem is left.
- R20: the paid Pro writer calls share one explicit cache - checked end to end with a fake Gemini client: the writer
  registers the shared start from the real move prompts, it is above Gemini's minimum size, every lens call starts
  with it, each request sends only its task with the cache name, and the cache is deleted after the story.
- Both were built earlier (v13.43, v13.43.1) but had no locked test; R20 has still never been seen in a live run.
- Results: requirements check all pass (R1-R7, R9, R12-R20); break-it 23 of 23 caught; full suite no new failures (one old test fixed: its forecast deadline was a fixed date, so the real-clock window check began failing it on 25 Dec).

## v13.50 (25 Dec 2026) - base rates for the writer: the enforcer's track record and how the same remedy fared
Why: the best insight so far (23 Nov, 6/10: the Texas evaluator demand bottlenecks OpenAI's releases) repeated what
the coverage already said and lacked the base rate an expert starts from. Paxton's recent big-tech cases ended in
billion-dollar payments plus product-design limits (Meta teen settlement; Google $1.375B), and the FTC's 2023 demand
to gate Meta's launches on an assessor was still undecided 20 months later. The writer saw neither.
- R21 `services/enforcer_record.py`: finds the enforcer in the story (state AG by name or state, or a federal
  agency); one grounded call (counted in `grounded_per_story` and in `fresh_run`'s cost estimate) lists its recent
  cases against large companies; only source-tied rows kept; settlements, median days to outcome, product terms and
  launch approvals COUNTED BY CODE; fewer than 5 resolved cases labelled SMALL SAMPLE (the case library's
  base rate needs 5, so this plaintiff's own record would otherwise never reach the writer); a blind run never sees later cases or outcomes. Block "ENFORCER'S TRACK RECORD"
  in the writer's shared evidence; records EVID-ENFORCER-... citable. Wired in `story_inputs` for legal stories.
- R22 `analytic_moves.cases_block`: each past case now carries what happened and how it differs, and an undecided
  one says how long it has been pending (since its `filed_date`, as of today or the blind date) - before, the FTC's
  Meta launch-pause demand printed "after ? days". `config/remedy_precedents.jsonl`: filed dates added.
- The court-story rule names the ENFORCER'S TRACK RECORD as the first base-rate source.
- Results: requirements check all pass (R1-R7, R9, R12-R22); break-it 31 of 31 caught; new tests failed on v13.49.1;
  full suite no new failures (`tests/test_v13_42_13_limits.py` updated: the per-story search count now includes the
  enforcer lookup).
- Not verified offline: whether Google's grounded search returns usable rows for each enforcer, and whether the
  writer uses them; the one-story run shows both (log line "enforcer_record=").

## v13.51 (25 Dec 2026) - the "From meh to good" steps in code
- R23 `_upgrade_best` (research_orchestrator_service): after the checklist judge, the story's best new draft that
  failed checklist questions gets ONE rewrite whose instructions are exactly those failures
  (`variant_view.CHECKLIST_FIXES`: move past the first take, add the unstated consequence, a named actor's action by a
  date, a contested forecast, a rival that predicts differently, the reader, the vehicle and decider, the base rate).
  The rewrite is re-checked by the code's rules and the outside judge; it joins the pool as its own candidate only
  with no more rule problems and fewer failed answers; the original stays; rated earlier ideas are never rewritten.
  One writer call (+ up to two thesis-shortening calls) and one outside-judge call per story; `fresh_run` counts it.
  `EVENT_INTELLIGENCE_UPGRADE=0` turns it off.
- R24 `services/enforcer_record.py`: found cases are kept in data/enforcer_records.json by enforcer, reused for 7 days
  without a search, merged with newer finds; a blind run neither writes it nor sees later cases from it.
- Bug check: `fresh_run`'s worst case now counts the enforcer lookup's possible second (no-search) pass.
- Tests: conftest puts the enforcer record in a per-test temporary folder.
- Results: requirements check all pass (R1-R7, R9, R12-R24); break-it 37 of 37 caught (it found one R21 removal no
  longer caught after the blind-cutoff code moved; the removal now targets the new code); new tests failed on
  v13.50; full suite no new failures.
- The lock file (tests/acceptance/LOCK.sha256) is NOT in this package: the owner reviews the test and requirement
  changes and runs `python tools/acceptance_lock.py --update` herself.

## v13.51.1 (25 Dec 2026) - the same-remedy precedent always reaches the writer
- Found by the commit check on the owner's laptop: the R22 test passed in the workspace but failed there, because
  her 21-case library (data/case_library.jsonl) pushed the FTC's 2023 Meta launch-pause precedent to 6th place for
  the Texas story; three general compliance-monitor cases filled the top 3, so the writer never saw the one
  precedent for the same remedy. A real bug, not only a test problem.
- `case_library.retrieve`: a case tagged with the remedy the story asks for (`remedy-<key>`) is always kept, in place
  of the weakest other case, whatever its similarity (also below the embeddings floor).
- The R22 tests now build their own library (six stronger-scoring monitor cases plus the seed) instead of depending
  on the local data file; one checks the word path, one the embeddings path.
- Results: requirements check all pass; break-it 38 of 38 caught; full suite no new failures.

## v13.51.2 (25 Dec 2026) - bugs found by the review session in v13.50-v13.51.1
All passed the requirements check, break-it and the full suite: the tests covered only the cases the author had in
mind. Each fix has a test that failed on v13.51.1 (R25).
- `_upgrade_best`: the rewrite carried the ORIGINAL's "is it different?" scores, so a rewrite that slid into the
  obvious take still scored as different. Now measured on its own text (`_measure_difference`) and kept only if no
  closer to the published analysis and the obvious takes than the original (when the original was measured).
- `enforcer_record.summary`: product terms matched inside words ("age" in "payment management", "usage"); now
  whole words.
- `enforcer_record.enforcer`: "Texas sues OpenAI" and "The State of Texas filed a petition" found no enforcer, so no
  lookup ran; a state named as the suing party now counts.
- `enforcer_record.lookup`: the writer got the first cases found; now the newest, by outcome date (pending: filing
  date), capped after sorting.
- Not a bug on the owner's laptop: the reviewer ratings (rows 91-94) are in her local ratings file, which the app
  loads (94 ratings); data/ is kept out of git by her rule, so they are not on GitHub.
- Results: requirements check all pass (R1-R7, R9, R12-R25); break-it 43 of 43 caught; full suite no new failures.

## v13.51.3 (25 Dec 2026) - the rewrite held to every check; the dashboard follows R1
- `_upgrade_best`: the rewrite now gets the same near_copy_of_existing and model_predictable flags as every draft (a
  still-predictable rewrite looked like it had one problem fewer than its flagged original), and carries none of the
  original's later check results - source contradiction, premortem, forecast discrimination, meaning novelty - which
  are listed under checks_not_run instead (found by the review session).
- Dashboard (`frontend/dashboard.render_idea_list` via `idea_list.dashboard_view`): shows the same ideas as the run
  printout, the ranking's learning lines and what each number is; it listed every idea written (review session; its
  v13_49_2 fix had never been installed).
- `tools/break_it.py`: the temporary copy now includes frontend/ and pages/.
- Results: requirements check all pass (R1, R1b, R2-R7, R9, R12-R25); break-it 46 of 46 caught; new tests failed on
  v13.51.2; full suite no new failures. No paid call added.

## v13.51.4 (25 Dec 2026) - a state only mentioned is not the one suing
- `enforcer_record.enforcer`: "under the laws of the State of California" gave California Attorney General, and
  "Washington accused Beijing" gave Washington Attorney General, so that office's past cases went to the writer as
  the case's base rate (found by the review session). A state now counts only when it is the one suing ("Texas
  sues", "the State of Texas filed", "State of California v. OpenAI"); bare "Washington" never counts, only "State of
  Washington" / "Washington State". Named attorneys general ("Texas Attorney General Ken Paxton") are found as before.
- Results: new tests failed on v13.51.3 (5 cases) and pass; requirements check all pass; break-it all caught; full
  suite no new failures. No paid call added.

## v13.51.5 (25 Dec 2026) - a state that is accused or sued is the defendant
- `enforcer_record.enforcer` (review session found the first three, own pass the rest): "Florida accused of rushing
  the law" and "Texas sued by Meta" made the state the one suing, so a lawsuit against a state's law would hand the
  writer that state's past cases as the plaintiff's base rate; "Texas files show the company knew" counted "files"
  (documents) as suing; "State of California v OpenAI" (no dot) found nobody. Now "files" is not a suing word,
  "accused of/by", "sued by" and "filed by" don't count, and "v" without a dot is accepted.
- Results: new tests failed on v13.51.4 (6 cases) and pass; requirements check all pass; break-it all caught (49);
  full suite no new failures. No paid call added.

## v13.52 (25 Dec 2026) - a search answer with no sources is asked again until it has sources (R26)
- Run of 25 Dec: 9 of 11 free-form search answers (filings, earlier similar cases, timeline, background, the
  enforcer's record) came back with text but no sources - the cheap search model answered from memory. Their rows
  were correctly dropped, but nothing asked again and nothing said so; the enforcer's 8 past cases never reached the
  writer. Google's docs: a model given the search tool may answer without searching (no groundingMetadata), and the
  always-search setting works only on Gemini 1.0/1.5, so 3.x models cannot be forced.
- `grounded_search._answer_live`: an answer with no sources is asked again - the same model told to search first,
  then gemini-3.6-flash, then the plain short search (which searched every time on 25 Dec), whose sourced snippets
  become rows through the existing converting step. An answer with no sources is not recorded for replay.
- Printout: "SEARCH CHECK: n of m search questions came back with sources" with, per question, whether it had
  sources and which step got them (try_variants; logged as search_check in every run). Enforcer receipt: "searched".
- Budget: up to 3 extra calls per free-form answer (14 a legal story) counted in the grounded budget and the cost
  estimate; search budget cap 500 -> 1500 (15 stories x 74). try_variants VERSION label fixed (said v13.47.2).
- Results: new tests (fake model that never searches) failed on v13.51.5 (7 of 7) and pass; requirements check all
  pass; break-it 54 of 54 caught; full suite no new failures. Typical extra cost: a few cheap calls a story.

## v13.52.1 (25 Dec 2026) - the search check per run, and in full runs (review session)
- `grounded_search.reset_answer_stats`, called from `gemini_llm_service.reset_run_counters` at each run's start: the
  search check added up every earlier run's questions when the app ran several in one session.
- `tools/fresh_run.py` prints the SEARCH CHECK lines too (only try_variants did).
- Results: new tests failed on v13.52 and pass; requirements check all pass; break-it 56 of 56 caught; full suite no
  new failures. No paid call added.

## v13.52.2 (25 Dec 2026) - own whole-code bug check after v13.52.1
- Replay broke (v13.52): an answer with no sources was left out of the replay record, so replaying that run raised
  ReplayMiss and failed the stage like an outage - and the filing search reads filing addresses from an answer's
  text - so a replay no longer reproduced its run. The FINAL answer (after the retries) is now always recorded.
- The plain search's short query was cut from the question with the blind-run suffix appended; it now uses the
  question alone (the plain search adds its own suffix). Checked: blind runs were already safe there
  (_search_live drops blocked sources) - a test now guards it.
- Who is suing: "Texas files suit against Meta" found nobody (v13.51.5 dropped "files" entirely); "Texas petitions
  show support" counted as suing. "files"/"petitions" now count only as verbs before what is filed.
- Results: new tests failed on v13.52.1 (3 cases) and pass; requirements check all pass; break-it 58 of 58 caught;
  full suite no new failures. No paid call added.

## v13.52.3 (25 Dec 2026) - a side brief is not the state's own case (review session)
- `enforcer_record.enforcer`: "Texas filed an amicus brief backing the parents" counted Texas as the one suing. A brief
  in someone else's case (amicus, friend-of-the-court, "filed a brief") no longer counts; "Texas filed suit", "files a
  lawsuit", "filed a petition" still do.
- Results: new tests failed on v13.52.2 (3 cases) and pass; requirements check all pass; break-it 59 of 59 caught;
  full suite no new failures. No paid call added.

## v13.53 (25 Dec 2026) - the enforcer's record is used, not only passed (R27)
- Run of 25 Dec (v13.52.3): every search came back with sources and Paxton's and Bonta's 8-case records reached the
  writer, but no draft of 8 used them - all failed the checklist's "base rate or precedent". The record was the 21st
  of 26 evidence blocks in an ~18,000-word prompt.
- `variant_view.move_instruction`: past cases, base rates, same-remedy cases and the enforcer's record now come last,
  right before the task (Liu et al., "Lost in the Middle", TACL 2024: models use the start and end of a long prompt
  and miss the middle).
- `analytic_moves`: new move "enforcer_base_rate" - start from the enforcer's record (COUNTED BY CODE line, an
  EVID-ENFORCER id), argue in one step why this case follows or breaks it, and start the forecast from its rate
  (outside view: Kahneman & Lovallo 1993; Green & Armstrong 2007). Strongest signal when the record has resolved
  cases, so one of the 4 writer candidates always takes it; a learned move never replaces it. Same number of calls.
- `enforcer_record`: a case filed and settled the same day (complaint filed with its settlement) is labelled "filed
  together with its settlement - no litigation" and kept out of the median time to an outcome (Bonta's record said
  "median 0 days"); the block says its rows are UNCHECKED search results - attribute every figure, never state one
  as fact, leave out implausible ones (California v. Meta showed "$17 billion").
- Results: new tests failed on v13.52.3 (4 of 4) and pass; requirements check all pass; break-it 63 of 63 caught;
  full suite no new failures. No paid call added.

## v13.54 (25 Dec 2026) - reasoning and expert takes shown (R28); questions-first writer behind a switch (R29)
- Idea list (printout and dashboard): each idea shows the REASONING stored with it - its mechanism steps with their
  record IDs, why published analysis misses it, the rival explanation, the past case used - and each story shows the
  BEST EXPERT TAKES FOUND ON THE WEB (the consensus search's published analyses, law-firm and policy first, one per
  site, with links; labelled not checked, not ranked). Both existed in the run and were never printed. No calls.
- `services/question_writer.py` (EVENT_INTELLIGENCE_WRITER=questions, or try_variants --writer questions): a Flash
  fact sheet (<= 30 facts; a fact whose record ID is not real is dropped, a quote not found in its record removed);
  six fixed expert questions answered from the sheet (remedy fit - CSA note; who changes behaviour - Daily Journal;
  arithmetic against a denominator - FT Lex; enforcer track record - outside view; filing vs coverage; next court
  step); only answers citing >= 2 facts compete, the 2 furthest from the published takes are written by one Pro call
  each with a short brief (no evidence digest, no 26 blocks; same output schema, so every check is unchanged); in
  this mode the checks are labels - no repair, shortening or rewrite calls. Research: Levy et al. ACL 2024 (longer
  inputs, worse reasoning); Liu et al. TACL 2024 (lost in the middle); Zhou et al. ICLR 2023 (least-to-most).
- `replay_cache` mode "mixed" (EVENT_INTELLIGENCE_REPLAY=mixed, or try_variants --replay-mixed): recorded answers are
  reused, only new prompts are asked live (and recorded) - the new writer runs on the 25 Dec run's saved searches.
- Results: new tests failed on v13.53 and pass; requirements check all pass; break-it 71 of 71 caught; full suite no
  new failures. The default writer is unchanged; NOT VERIFIED whether the new writer writes better - the blind
  comparison decides.

## v13.55 (25 Dec 2026) - the questions-first writer learns its questions from the story's own expert takes
- Owner: "take from current expert views - reason yourself". `question_writer`: one Flash call reads the story's expert
  takes (found by the consensus search) for the question each author asked of the case; up to 3 such questions (not
  repeating the fixed six, each ending in "?") are asked of the fact sheet beside the six. The pick still prefers the
  answers furthest from what the experts published - their questions are used, their conclusions are what to beat.
- Results: new test failed on v13.54 and passes; requirements check all pass; break-it 72 of 72 caught; full suite no
  new failures. Adds 1 + up to 3 small Flash calls a story, questions-first mode only.
