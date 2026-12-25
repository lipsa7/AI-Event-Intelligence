# Instructions for AI assistants working on this project

Read this first, every session. These rules exist because the same bugs survived for weeks while
assistants reported the code as "done" and "as per the objective".

## The objective
The users are news readers and strategists who want to uncover hidden insights and the likely next
moves of the companies, governments and regulators in a topic's news.

Every deep run must release several (target 2-4) strategic insights about the news on the topic the owner
enters. The app serves ANY topic (AI governance is only one example); never hard-code a topic. Each must:
- rest on a concrete, checkable fact (a date gap, an amount, a named document or party);
- say what that fact changes for the organisation in the profile;
- be backed by the sources: facts supported; inferences and forecasts must follow from the facts;
- not stitch unrelated news together, restate the headline, or hide behind a theory label.

The reference insight the owner rated good: "Governments learned of the AI-agent breach about three
months after it happened; the developer, not the government, detected it and reported it on its own
timetable."

## Definition of done (no exceptions) - v13.48
`REQUIREMENTS.md` is the single list of the owner's requirements, dated, newest wins, each traced to a locked
acceptance test in `tests/acceptance/` that runs on replayed real run data with no API calls. A change is done only
when you show the OUTPUT of all of these, never a description:
- `python tools/requirements_check.py` (every requirement has its test, the tests are unchanged, all pass);
- `python tools/break_it.py` (with each requirement's code removed in a temporary copy, its test fails);
- for each new or changed behaviour: its test written FIRST, run on the old code, and shown failing there.
Never edit `tests/acceptance/` or `REQUIREMENTS.md` to make a check pass: they are fingerprinted
(`tools/acceptance_lock.py`) and the commit check (`tools/install_hooks.py`) refuses the commit. Propose the change
to the owner; she updates the lock. A new owner rule goes into REQUIREMENTS.md with its test before any code.
Anything not checkable offline is reported as NOT VERIFIED, never as done.

Also, as before, both of these:
1. `python -m pytest tests/test_v13_quality_regression.py -v` (on the saved news, no API key needed).
2. After a real deep run: `python -m tools.run_quality` (exit code 0).

Also run the full suite (`python -m pytest -q --continue-on-collection-errors tests`) and confirm no
NEW failures against the known failing list.

Never answer "is the code as per the objective?" or "is it fixed?" from reading code or docs. Answer
only from those outputs, and say plainly what has not been run.

## Rules that past bugs broke
- **Trace a run from input to output before fixing anything.** Unit tests passed while runs produced
  nothing, because each stage worked alone and they cancelled each other out. Check what actually
  reaches the generator, how many candidates each stage drops (the funnel in `run_quality`), and why.
- **Prompts and code must agree.** The code stopped filtering lab ideas by self-score, but the prompt
  still told the model to drop ideas below 7/10, so the lab returned nothing. When you change a rule,
  search the prompts for it too.
- **Field names must match between stages.** The quality check read `evidence_ids` while the generator
  wrote `supporting_evidence_ids`, so insights citing 10 records counted as unsupported. When stages
  pass data to each other, test with the real producer's output, not a hand-made sample.
- **No silent caps.** One insight per deep run ("MVP" setting) and 2 records per story made the
  objective impossible. Any cap on insights, stories, records or candidates needs a test that pins
  the owner's intent (`tests/test_v13_quality_regression.py`).
- **Pick stories by insight potential, not coverage.** The story with the most articles is usually a
  syndicated funding round (`services/insight_potential.py`). The signals must stay topic-neutral; the
  funding and launch penalties switch off when the topic is about funding or launches.
- **Every owner decision becomes an outcome test** in `tests/test_v13_quality_regression.py`, on the
  saved corpus, before it is called done.
- **Research must change the data path, not only prompts.** A better prompt cannot fix a generator
  that receives two records per story.
- **Do not trust session summaries for what is fixed.** Read `docs/CHANGES_v10_reader_standard.md`
  and run the tests.

## Delivery to the owner
- Deliver complete files laid out like the project (a folder or zip to extract and overwrite), with no
  data files.
- Explain in plain language; explain every term.
- Prefer automated fixes over manual steps.
- Validate every deliverable before sending.

## The owner's standing requirements (v13.45, updated v13.47, 15 Dec 2026) - check every change against these
These were asked for many times and were built only in pieces. `tests/test_owner_requirements.py` has one test
for each; run it before handing over ANY change, and when reviewing a commit, check it against this list, not
only for bugs.
1. **Show only the strong ideas, best first - never all of them, never a weaker one in place of a stronger
   one** (owner, 14 Dec 2026: "dont show every idea. if you get a 6 and a 5, show only these. no need to show a
   4", and "rejecting a 6 to show a 4 and 5 is not acceptable"). The exact rule is REQUIREMENTS.md R1 (v13.48):
   per story, ideas with known quality (rated, same as a rated idea, or a learned estimate that beats guessing)
   at or above 5/10; while one exists, no unrated idea beside it; otherwise the top 1 unrated idea, labelled.
   Always at least one per run. Everything else is saved for rating (`data/idea_lists/latest.json`).
2. **Order by quality, not by fewest problems.** Ideas with an untraceable quote or number go to the bottom and
   are never shown while another idea qualifies. Never pick or sort by the count of problems except to break a
   tie. Never show a completeness (checks) score as quality: an idea a reader rated 4 can score 8 on checks.
3. **A ranking that learns from ratings** (`services/quality_rank.py`, `services/idea_ranker.py`): the owner's
   ratings plus the reviewer's train it; it is tested on ideas it was not trained on, its agreement is reported in
   every run, and it is used to pick ideas only once it beats always guessing the commoner rating.
4. **A rating loop after every run** (`tools/rate_insights.py`): each shown idea is rated with a score and a
   reason; the next run's ranking and writer learn from the file with no extra step.
5. **The best earlier idea on a story is shown, marked, until a new idea is rated higher.**
6. **Nothing built for one story reaches the next story** (`_add_story_records`).

## How to work with the owner (mistakes she has had to correct repeatedly)
- Check the actual code before saying something is missing or proposing it as new.
- Build what she asked in full, in one package - never a partial piece presented as done.
- Never give an insight-quality estimate ("this will reach 7") without a real run that shows it. Say "unknown
  until a run" and what the run must show.
- Offline tests use fake model answers: they cannot show live failures (empty searches, retired models). Test
  with at least two stories in a row so leaks between stories show up.
- Before recommending something from a research report, check whether it is already built.
- Do not hand-type a story's answers into config files and then test on that story: the test measures the
  typing, not the app. Test on stories with no seeded facts.
