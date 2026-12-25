# Owner's requirements - the single source of truth (v13.49.1, 25 Dec 2026)

Locked with the acceptance tests: only the owner changes this file (`python tools/acceptance_lock.py --update`).
Rules from chat that are not written here can be lost when a long chat is summarised: one study found summaries
kept 17% of side rules (arXiv 2608.11242). So every owner rule is written here, dated, and the newest wins.
The older version stays listed as replaced, so it can't come back.

## How a change counts as done
Every package message lists each requirement it touches with **the command output** below, not a description:
1. `python tools/requirements_check.py`: every requirement here has its test, the tests are unchanged
   (lock), and all of them pass on the replayed real run, with no API calls.
2. `python tools/break_it.py`: with each requirement's code removed in a temporary copy, its test fails.
3. Each new test was run on the old code first and failed (stated in the message, with the output).

Anything that cannot be checked offline is written as **NOT VERIFIED**, never "done". The commit check
(`python tools/install_hooks.py`, once) runs step 1 before every commit, for every session.
This follows Anthropic's Claude Code guidance (write tests, confirm they fail, then implement; enforce with hooks,
not instructions) and ISO/IEC/IEEE 29148 (every requirement verifiable and traced to its verification).

## Requirements traceability (verification: test / inspection / metric)

| ID | Requirement (WHEN ... THE SYSTEM SHALL ...) | Owner's words, date | Failed on old code? | Verified by |
|----|----|----|----|----|
| R1 | WHEN a run shows insights, THE SYSTEM SHALL show, per story, the ideas whose quality is known (rated, the same as a rated idea, or a learned estimate that beats guessing) at or above 5/10, best first. WHILE such an idea exists it SHALL NOT show unrated ideas next to it (they are saved for rating). On a story with no such idea it SHALL show its top 1 unrated idea, labelled unrated. It SHALL NOT show an idea known to be below 5 while another story shows something, never the same idea twice, a truth failure never first, and always at least one idea per run. | "dont show every idea. if you get a 6 and a 5, show only these. no need to show a 4" (14 Dec); "you rejecting a 6 to show a 4 and 5 one, is not acceptable" (14 Dec); "there should always be insights" (14 Dec) | yes - 14 of 17 on v13.47.2 (4/10 shown beside the 6/10) | test: tests/acceptance/test_r1_show_rule.py |
| R1-old | ~~Show every idea, never drop one; drop 3 or below~~ (v13.44) | REPLACED by R1 on 14 Dec 2026 | - | - |
| R2 | WHEN a run ranks ideas, THE SYSTEM SHALL load every saved rating (owner and reviewer), print in every run how many ratings it learned from, the ranking's agreement on ideas it was not trained on (vs always guessing), and a warning when no rating is new since the last run or the 'is it different?' check did not run, use the learned part only when it beats always guessing, and start a rerun from the best earlier draft rated 6 or above. | "where isthe fuckign learning mode. did you add your ratings" (14 Dec); "did it learn from last run insights" (14 Dec) | yes - 2 tests on old code (a rated idea was not recognised in a rerun; agreement never printed) | test: tests/acceptance/test_r2_learning.py |
| R3 | WHEN the number of stories changes, THE SYSTEM SHALL size every call and search budget from one definition per budget, and the cost estimate SHALL read the same numbers. | "is the call limits throughout code set right?" (Dec) | - (guards existing behaviour) | test: tests/acceptance/test_r3_r4_limits_and_cost.py |
| R4 | WHEN a run reaches its call ceiling (`--max-calls`), THE SYSTEM SHALL refuse further paid calls; an estimate SHALL be shown before a paid run. | "dont waste paid credits; verify before any costly run" (standing) | - (guards existing behaviour) | test: tests/acceptance/test_r3_r4_limits_and_cost.py |
| R5 | WHEN an idea has a quote, number or record not found in the run's sources, THE SYSTEM SHALL never rank it first while another idea exists. | "specifics must come from named sources" (standing) | - (guards existing behaviour) | test: tests/acceptance/test_r5_r6_sources_and_14_dec_failures.py |
| R6 | WHEN a story's own filings cite statutes, THE SYSTEM SHALL use that story's statutes (not another story's), and forecast windows SHALL stay within the configured horizon (180 days). | 14 Dec log review: California got Texas statutes; 364-day calls | - (guards existing behaviour) | test: tests/acceptance/test_r5_r6_sources_and_14_dec_failures.py |
| R7 | THE SYSTEM SHALL keep API keys out of the code and `.env` and run databases off the public repo. | "never put API keys in code"; "data/ stays out of git" (standing) | - (guards existing behaviour) | test: tests/acceptance/test_r7_hygiene.py |
| R8 | WHEN a version is delivered, the project doc SHALL get a row: what went wrong, what changed, what resulted. | standing rule | - | inspection: the doc PDF's newest version has a row for the package |
| R9 | WHEN a story's drafts are ranked, THE SYSTEM SHALL save every draft with its checks (data/drafts/drafts.jsonl), so the selection can be replayed free. | needed for R1 replays (14 Dec run saved only winners) | yes - drafts were not saved before v13.48 | test: tests/acceptance/test_r9_drafts_saved.py |
| R10 | Insights an expert would rate 7-8/10. | project objective | - | metric: owner's ratings (`python tools/rate_insights.py`); not a pass/fail gate, because only ratings can judge it |
| R11 | Every package message SHALL show the output of requirements_check and break_it, and mark anything not checked offline as NOT VERIFIED. | "you dont listen to instructions about the code objectives" (24 Dec) | - | inspection: the package message |
| R12 | WHEN the writer drafts an insight, ITS PROMPT SHALL contain the owner's approved examples, a rejected example (never a draft or an idea reviewed 5+) with its reason, and the best earlier draft on the story with its review. | "are you rating each insight, so the model knows whats considered good" (14 Dec) | yes - on v13.48 the Texas prompt had no rejected example | test: tests/acceptance/test_r12_writer_learns_from_reviews.py |
| R13 | WHEN drafts are ranked, THE SYSTEM SHALL ask the free outside judge fixed yes/no checks written from the owner's rejection reasons (standard first objection, restates the source, one of the obvious takes, filing-specific detail, named consequence, contested forecast, rival predicts differently, reader action; for court stories: vehicle and decision-maker, base rate or precedent) and SHALL use a calibration of those answers to the owner's labels as a quality estimate ONLY when it beats guessing on 30+ held-out labels; otherwise the answers only order unrated ideas and are shown as labels. | "can it differentiate between a meh insight and one that is different and valid" (14 Dec); research report 24 Dec (rubrics, arXiv 2507.17746; calibration, arXiv 2508.12792) | yes - did not exist in v13.48.1 | test: tests/acceptance/test_r13_checklist_judge.py |
| R14 | THE SYSTEM SHALL offer blind pairwise rating of drafts on the same story (random A/B order, no scores shown), pairs where the judge is least sure first, about 1 in 5 repeating an earlier pair to detect drift, and SHALL feed the choices to the calibration. | research report 24 Dec (pairwise agrees with experts: arXiv 2607.15766, 2403.16950; drift: arXiv 2511.04964) | yes - did not exist | test: tests/acceptance/test_r14_pairs.py |
| R15 | WHEN the writer drafts, ITS PROMPT SHALL list what fresh models write from the bare news, as already said, to contradict with the story's records or extend. | research report 24 Dec, plan step 3 (arXiv 2402.01727) | yes - takes were used only after writing | test: tests/acceptance/test_r15_r18_generation_and_cost.py |
| R16 | WHEN the story is a court or agency story, THE WRITER SHALL be asked for the procedural vehicle, the decision-maker, the base rate for that kind of request, and a forecast of the next contested decision - never a filing a party controls. | 6/10 draft marked down for a routine filing forecast; research report 24 Dec (Katz et al. 2017; arXiv 2612.17521) | yes - not in v13.48.1 | test: tests/acceptance/test_r15_r18_generation_and_cost.py |
| R17 | THE SYSTEM SHALL NOT run an improvement pass with no outside signal by default ("evolve the winner"); repairs triggered by a failed check stay. | research report 24 Dec (Huang et al., ICLR 2024); saves one Pro call per story | yes - was on by default | test: tests/acceptance/test_r15_r18_generation_and_cost.py |
| R18 | WHEN a try run starts, THE SYSTEM SHALL record every model and search answer so the run can be replayed with no API call. | 14 Dec try run could not be replayed | yes - only fresh_run recorded | test: tests/acceptance/test_r15_r18_generation_and_cost.py |
| R19 | WHEN a draft's remaining problems are fixable parts (missing probability, date or actor, forecast window, a quote not in the records) with at most one other problem, THE SYSTEM SHALL run a second focused repair instead of dropping it. | 14 Dec: best Texas draft dropped for a missing probability and a 364-day window | - (built v13.43.1; guarded from now) | test: tests/acceptance/test_r19_r20_repair_and_cache.py |
| R20 | WHEN a story's paid writer calls run, THE SYSTEM SHALL put the evidence every move shares in one explicit Gemini cache, send each call only its task with the cache name, and delete the cache after the story. | 14 Dec: 0% of the Pro prompts read from cache (88% of cost) | - (built v13.43, never seen live; guarded from now, checked end to end with a fake client) | test: tests/acceptance/test_r19_r20_repair_and_cache.py |

## Planned next, not built (needs the pairwise data first)
- Drafts from the cheap model (Flash) with role and constraint variety, Pro only to pick and refine: an A/B on the same stories, judged with `tools/rate_pairs.py` (about 47 pairs to detect a 70% win rate, 85 for 65%). Research report 24 Dec, plan step 4. Not switched on blind: it changes both cost and quality.
- Batch API for overnight runs (50% cost; Google Batch API docs). Not built.
- Forecast probabilities: compare mean vs median of model families and test Platt scaling once 50+ forecasts resolve (AIA Forecaster, arXiv 2511.07678). The recalibration after 50 resolved forecasts exists; the mean-vs-median comparison does not.

## Decisions taken in v13.48 for the owner to confirm
- R1: another story's single unrated idea is shown (labelled unrated) even when one story has a rated 6. This
  keeps the objective of several insights per run. To show only rated ideas when any exists, say so; it is a
  one-line change plus a test.
- R1: a draft counts as an idea already rated when its words match a rated idea at word cosine 0.9 or more, or it
  starts with the same 120 characters (both at least 120 long). This is a threshold I chose, not one from a named benchmark.
