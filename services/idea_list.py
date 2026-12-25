"""One ranked list of every idea a run wrote (v13.45, 14 Dec 2026).

Owner requirements (stated before 14 Dec, built here in full):
1. Show every idea, never drop one. All ideas from all stories go into one list (up to the run's limit).
   Problems become labels on the idea, not reasons to hide it.
2. Order by quality, not by fewest problems. Ideas with an untraceable quote or number go to the bottom,
   labelled. A made-up quote shouldn't sit at the top, but it's still shown.
3. A ranking that learns from ratings (services/idea_ranker.py), tested on ideas it was not trained on, with its
   agreement reported here.
4. A rating loop after every run (tools/rate_insights.py rates this list; the next run's ranking retrains on the
   file and the writer reads the best earlier draft - services/variant_view.best_earlier_draft).
5. The fallback: the best idea found earlier on a story stays in the list, marked, until a new idea beats it.
   "Beats it" = a newer idea on the same story is rated higher; best_earlier_draft then returns that one.

Where the ideas come from (nothing here calls a model):
* every exploration slot's kept ideas and its drafts (claim_support_gate log, exploration combinations);
* every candidate the claim check tried (log attempts), with its result and reasons;
* the released insights;
* for each story explored, the best-rated earlier idea in the ratings file, if any.
The released insights are still shown as before; this list is shown beside them and never removes anything.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

VERSION = "idea-list-v1"
# problem codes meaning a quote or a number in the idea could not be traced to its cited source
UNTRACEABLE = re.compile(r"(quote_not_in_source|quote_not_found|number_not_in_|number_off_story|unsourced_number|"
                         r"number_not_in_chain|untraced)", re.I)
STATUS_ORDER = ("released", "held_back", "draft", "not_checked", "earlier_best")


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_IDEA_LIST", "1").strip().casefold() not in {"0", "false", "no", "off"}


def max_items() -> int:
    """The run's limit on the list's length (EVENT_INTELLIGENCE_IDEA_LIST_MAX, default 60)."""
    try:
        return max(1, int(os.getenv("EVENT_INTELLIGENCE_IDEA_LIST_MAX", "60")))
    except ValueError:
        return 60


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _clean(text).casefold())[:180].strip()


def _list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, (list, tuple)) else []


def _map(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def reasoning(candidate: Mapping[str, Any]) -> list[str]:
    """v13.54 (owner, 25 Dec: "why do the drafts show no reasoning"): the reasoning the writer stored with a draft -
    its mechanism chain (each step with the records it cites), why the published view misses it, the rival
    explanation and the past case used - as short lines for the idea list. It existed and was never printed."""
    c = _map(candidate)
    vp = _map(c.get("variant_perception")) or _map(_map(c.get("metadata")).get("variant_perception"))
    out = []
    for n, step in enumerate(_list(vp.get("mechanism_chain")), start=1):
        step = _map(step)
        if _clean(step.get("step")):
            ids = [_clean(e) for e in _list(step.get("evidence_ids")) if _clean(e)][:3]
            out.append(f"{n}. {_clean(step.get('step'))[:300]}" + (f" [{', '.join(ids)}]" if ids else ""))
    for label, key in (("Why published analysis misses it", "why_consensus_misses_it"),
                       ("Rival explanation", "rival_hypothesis"), ("Assumes", "load_bearing_assumption")):
        if _clean(vp.get(key)):
            out.append(f"{label}: {_clean(vp.get(key))[:300]}")
    if _clean(vp.get("case_id")):
        out.append(f"Past case used: {_clean(vp.get('case_id'))}"
                   + (f" - differs: {_clean(vp.get('disanalogy'))[:200]}" if _clean(vp.get("disanalogy")) else ""))
    return out[:9]


ANGLE_ORDER = ("expert", "think_tank", "analysis", "filing", "official", "policy", "market")


def expert_takes(view: Mapping[str, Any], limit: int = 5) -> list[dict[str, str]]:
    """v13.54 (owner, 25 Dec: "why doesn't the app show the expert pieces it finds"): the published analyses the
    consensus search found for a story, with their links - shown beside the ideas as found on the web (not checked,
    not ranked by quality). Law-firm and policy analysis first; one per site."""
    rows, seen = [], set()
    items = [_map(a) for a in _list(_map(view).get("analysis")) if _clean(_map(a).get("snippet")) and _clean(_map(a).get("url"))]
    items.sort(key=lambda a: ANGLE_ORDER.index(_clean(a.get("angle"))) if _clean(a.get("angle")) in ANGLE_ORDER else 9)
    for a in items:
        site = _clean(a.get("title")) or _clean(a.get("url"))[:60]
        if site in seen:
            continue
        seen.add(site)
        rows.append({"site": site, "url": _clean(a.get("url")), "snippet": _clean(a.get("snippet"))[:300],
                     "angle": _clean(a.get("angle"))})
        if len(rows) >= limit:
            break
    return rows


def collect(gate_log: Mapping[str, Any], released: Sequence[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    """Every idea once, with its story, status and labels."""
    ideas: dict[str, dict[str, Any]] = {}
    story_of: dict[str, str] = {}
    logged_scores: dict[str, dict[str, Any]] = {}

    def add(text: Any, *, story: str = "", status: str, labels: Sequence[Any] = (), **extra: Any) -> None:
        text = _clean(text)
        key = _key(text)
        if not key:
            return
        item = ideas.get(key)
        if item is None:
            item = ideas[key] = {"insight": text, "story": story, "status": status, "labels": []}
        rank = {s: n for n, s in enumerate(STATUS_ORDER)}
        if rank.get(status, 9) < rank.get(item["status"], 9):   # the furthest it got: released > held back > ...
            item["status"] = status
        if story and not item.get("story"):
            item["story"] = story
        for label in labels:
            label = _clean(label)
            if label and label not in item["labels"]:
                item["labels"].append(label)
        for k, v in extra.items():
            if v not in (None, "", [], {}) and not item.get(k):
                item[k] = v

    exploration = _map(gate_log.get("exploration"))
    for combo in _list(exploration.get("combinations")):
        combo = _map(combo)
        story = _clean((_list(combo.get("developments")) or [""])[0])[:160]
        for kept in _list(combo.get("kept")):
            kept = _map(kept)
            story_of[_key(kept.get("insight"))] = story
            add(kept.get("insight"), story=story, status="not_checked", labels=_list(kept.get("problems")),
                forecast=_clean(kept.get("forecast")), move=_clean(kept.get("lens")), rubric=kept.get("rubric"),
                reasoning=_list(kept.get("reasoning")))
        for scored in _list(combo.get("quality_rank")):   # v13.47.2: the story's own score (incl. "different")
            scored = _map(scored)
            if _clean(scored.get("insight")) and scored.get("score10") is not None:
                logged_scores[_key(scored.get("insight"))] = {"score10": scored.get("score10"),
                                                              "basis": scored.get("basis") or "checks",
                                                              "parts": ({"different": scored["different"]}
                                                                        if scored.get("different") is not None else {}),
                                                              "checklist_bad": list(scored.get("checklist_bad") or [])}
        for draft in _list(combo.get("variant_dropped")):
            draft = _map(draft)
            add(draft.get("insight"), story=story, status="draft", labels=_list(draft.get("problems")),
                move=_clean(draft.get("move")), rubric=draft.get("rubric"), reasoning=_list(draft.get("reasoning")),
                forecast=_clean(draft.get("forecast")))
    for attempt in _list(gate_log.get("attempts")):
        attempt = _map(attempt)
        text = _clean(attempt.get("insight"))
        story = story_of.get(_key(text), "")
        if not story:   # attempts keep 600 characters, exploration 900: match on the shared start
            start = _key(text)[:120]
            story = next((s for k, s in story_of.items() if start and k.startswith(start)), "")
        shown = attempt.get("passed") and _clean(attempt.get("released_as")) not in {"none", "not_shown:below_par"}
        add(text, story=story, status="released" if shown or attempt.get("released_as") in {"source_backed",
                                                                                          "verified_connection"}
            else "held_back", labels=[] if attempt.get("passed") else _list(attempt.get("reasons")),
            origin=_clean(attempt.get("origin")))
    for item in released or []:
        item = _map(item)
        add(item.get("insight") or item.get("text"), status="released")
    for key, item in ideas.items():   # v13.47.2
        if key in logged_scores:
            item["logged_quality"] = logged_scores[key]
            for check in item["logged_quality"].get("checklist_bad") or []:   # v13.49: why the checklist marked it down
                label = f"checklist: {check.replace('_', ' ')}"
                if label not in item.setdefault("labels", []):
                    item["labels"].append(label)
    return list(ideas.values())


def add_earlier_best(ideas: list[dict[str, Any]], rating_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Requirement 5: per story explored, the best-rated earlier idea, marked, unless it is already in the list."""
    from services import variant_view
    have = {_key(i["insight"]) for i in ideas}
    stories = []
    for i in ideas:
        if i.get("story") and i["story"] not in stories:
            stories.append(i["story"])
    for story in stories:
        best = variant_view.best_earlier_draft(story, rating_rows)
        if not best:
            continue
        text = _clean(_map(best.get("row")).get("insight"))
        if not text or _key(text) in have:
            continue
        have.add(_key(text))
        ideas.append({"insight": text, "story": story, "status": "earlier_best",
                      "labels": [f"best earlier idea on this story (rated {best['score']}/10) - stays until a new "
                                 "idea on the story is rated higher"],
                      "earlier_rating": int(best["n"]), "earlier_date": _clean(_map(best.get("row")).get("date"))})
    return ideas


def rank(ideas: list[dict[str, Any]], model: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Requirement 2: by quality - the learned model's probability that the owner rates it good (an earlier idea
    with a known rating uses that rating / 10) - with untraceable quotes or numbers last. Problems never decide
    the order otherwise; the rubric score only breaks ties."""
    from services import idea_ranker, quality_rank
    learner = quality_rank.load_learner()
    for item in ideas:
        p = idea_ranker.probability(model, item["insight"])
        item["model_probability"] = p
        # v13.47: quality on the owner's 0-10 scale (services/quality_rank.py: learned from the ratings + the
        # checks, minus open problems), so a new idea and an earlier one rated 6/10 are compared on one scale - the
        # probability of "good" above is not on that scale (an idea rated 6 counts as "not good" there)
        if item.get("earlier_rating") is not None:
            result = {"score10": float(item["earlier_rating"]), "basis": "rating", "truth_failed": False}
        elif item.get("logged_quality"):   # v13.47.2: scored in the story with its "different" checks
            result = {"score10": float(item["logged_quality"]["score10"]), "basis": item["logged_quality"]["basis"],
                      "truth_failed": False}
        else:
            pseudo = {"insight": item["insight"], "metadata": {"rubric": item.get("rubric") or {},
                                                               "variant_structure": list(item.get("labels") or []),
                                                               "semantic_novelty": item.get("semantic_novelty") or {},
                                                               "predictability": item.get("predictability") or {}}}
            result = quality_rank.score(pseudo, learner)
        item["quality"] = result["score10"]
        item["quality_basis"] = result["basis"]
        item["metadata"] = {"quality_rank": {"score10": result["score10"], "basis": result["basis"],
                                             "truth_failed": bool(result.get("truth_failed"))}}
        item["untraceable"] = any(UNTRACEABLE.search(l) for l in item["labels"])
        if item["untraceable"] and "untraceable quote or number - ranked last" not in item["labels"]:
            item["labels"].insert(0, "untraceable quote or number - ranked last")
        rubric = _map(item.get("rubric"))
        item["rubric_score"] = rubric.get("score") if isinstance(rubric.get("score"), (int, float)) else None
    # v13.48 (bug check): a checks-only number is not on the reader's scale, so it never ranks above an idea with a
    # known rating or estimate (an unrated 8.1 on checks was listed above a rated 6)
    any_known = any(i["quality_basis"] in {"rating", "learned+checks"} for i in ideas)
    ideas.sort(key=lambda i: (i["untraceable"], i["quality_basis"] == "checks" and any_known,
                              -float(i["quality"] or 0), -float(i["rubric_score"] or 0)))
    # (v13.47: untraceable ones are never shown while another idea reaches the floor - see build())
    for n, item in enumerate(ideas, start=1):
        item["rank"] = n
    return ideas


def build(gate_log: Mapping[str, Any], released: Sequence[Mapping[str, Any]] = (),
          rating_rows: Sequence[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    from services import idea_ranker
    rows = idea_ranker.load_rows() if rating_rows is None else list(rating_rows)
    model = idea_ranker.train(rows) if idea_ranker.on() else {"trained": False, "reason": "switched off"}
    ideas = add_earlier_best(collect(gate_log, released), rows)
    ideas = rank(ideas, model)
    limit = max_items()
    kept = ideas[:limit]
    # v13.47 (owner, 14 Dec: "dont show every idea. if you get a 6 and a 5, show only these. no need to show a 4"):
    # shown = the ideas at or above the floor, best first (at least the best one); the rest are saved for rating
    from services import quality_rank
    floor = quality_rank.show_floor()
    # v13.48: per story (an unrated idea is shown only on a story with no idea rated at or above the floor)
    picked = quality_rank.select_by_story([i for i in kept if not i["untraceable"]] or kept[:1],
                                          lambda i: i.get("story") or "")
    picked_keys = {_key(i["insight"]) for i in picked}
    shown = [i for i in kept if _key(i["insight"]) in picked_keys]
    takes = {}   # v13.54: the published analyses found per story, with links
    for combo in _list(_map(gate_log.get("exploration")).get("combinations")):
        combo = _map(combo)
        story = _clean((_list(combo.get("developments")) or [""])[0])[:160]
        if story and _list(combo.get("expert_takes")) and story not in takes:
            takes[story] = _list(combo.get("expert_takes"))
    return {"version": VERSION, "ideas": kept, "shown": shown, "floor": floor, "total": len(ideas), "limit": limit,
            "expert_takes": takes,
            "beyond_limit": len(ideas) - len(kept),
            "ranking": {k: v for k, v in model.items() if k not in {"weights", "bias"}},
            "ranking_line": idea_ranker.agreement_line(model),
            "learning": learning_status(rows, ideas),
            "by_status": {s: sum(1 for i in ideas if i["status"] == s) for s in STATUS_ORDER}}


LIST_DIR = Path(__file__).resolve().parents[1] / "data" / "idea_lists"
SEEN = "ratings_seen.json"


def learning_status(rows: Sequence[Mapping[str, Any]], ideas: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """v13.48 (REQUIREMENTS.md R2): what the ranking learned from, printed every run - the number of ratings, the
    learner's agreement on ideas it was not trained on against always guessing, whether it is used, how many ratings
    are new since the last run (0 = the rating loop was skipped), and whether the "is it different?" check ran."""
    from services import quality_rank
    learner = quality_rank.Learner(rows)
    agree = learner.agreement()
    last = None
    try:
        last = json.loads((LIST_DIR / SEEN).read_text(encoding="utf-8")).get("ratings")
    except (OSError, ValueError, AttributeError):
        last = None
    measured = any(isinstance(i.get("semantic_novelty"), Mapping) and i["semantic_novelty"].get("checked")
                   or isinstance(i.get("predictability"), Mapping) and i["predictability"].get("checked")
                   or "different" in _map(_map(i.get("logged_quality")).get("parts"))
                   for i in ideas)
    return {"ratings": len(learner.rows), "agreement": agree.get("agreement"),
            "always_majority": agree.get("always_majority"), "used": learner.useful(),
            "new_since_last_run": (len(learner.rows) - int(last)) if isinstance(last, int) else None,
            "difference_measured": bool(measured)}


def learning_lines(status: Mapping[str, Any]) -> list[str]:
    if not status:
        return []
    out = [f"RANKING LEARNED FROM {status.get('ratings', 0)} RATINGS: agreement {status.get('agreement')} on ideas it "
           f"was not trained on, vs {status.get('always_majority')} for always guessing - learned part "
           + ("USED." if status.get("used") else "NOT USED (it does not beat guessing yet; rate more ideas).")]
    new = status.get("new_since_last_run")
    if new == 0:
        out.append("WARNING: NO NEW RATINGS since the last run - the next run learns nothing new. Rate this run's "
                   "ideas: python tools/rate_insights.py")
    elif new is not None:
        out.append(f"{new} new rating(s) since the last run.")
    if not status.get("difference_measured"):
        out.append("WARNING: the 'is it different?' check did not run on any idea (local embedding model missing? "
                   "run: ollama list / ollama pull nomic-embed-text) - ideas were ordered by completeness only.")
    return out


def save(result: Mapping[str, Any], run_id: str = "") -> Path | None:
    """data/idea_lists/<run>.json and latest.json - what tools/rate_insights.py rates after the run."""
    if os.getenv("PYTEST_CURRENT_TEST"):
        return None
    try:
        LIST_DIR.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(dict(result, run_id=run_id), ensure_ascii=False, default=str, indent=1)
        name = re.sub(r"[^A-Za-z0-9_-]+", "_", run_id or "run")[:80]
        (LIST_DIR / f"{name}.json").write_text(payload, encoding="utf-8")
        (LIST_DIR / "latest.json").write_text(payload, encoding="utf-8")
        learning = _map(result.get("learning"))
        if isinstance(learning.get("ratings"), int):
            (LIST_DIR / SEEN).write_text(json.dumps({"ratings": learning["ratings"]}), encoding="utf-8")
        return LIST_DIR / f"{name}.json"
    except OSError:
        return None


def lines(result: Mapping[str, Any]) -> list[str]:
    """The list as printed at the end of a run."""
    shown = result.get("shown") if result.get("shown") is not None else result.get("ideas") or []
    out = [f"IDEAS SHOWN BY THIS RUN ({len(shown)} of {result.get('total', 0)} written; quality floor "
           f"{result.get('floor', 5)}/10 for rated ideas or a learned estimate; on a story with no such idea, its top "
           f"{__import__('services.quality_rank', fromlist=['x']).max_unrated_shown()} unrated idea by checks). The others "
           "are saved for rating in data/idea_lists/latest.json.", str(result.get("ranking_line") or "")]
    out += learning_lines(_map(result.get("learning")))
    names = {"released": "RELEASED", "held_back": "HELD BACK BY A CHECK", "draft": "DRAFT",
             "not_checked": "NOT YET CHECKED", "earlier_best": "BEST EARLIER IDEA"}
    for item in shown:
        q = item.get("quality")
        basis = item.get("quality_basis")
        out.append(f"\n#{item.get('rank')} [{names.get(item.get('status'), item.get('status'))}]"
                   + ((f" rated {q:g}/10" if basis == "rating" else f" estimated quality {q:.1f}/10"
                       if basis == "learned+checks" else f" signals {q:.1f}/10 (how complete and how different it is - NOT a quality rating; "
                       "quality is not predictable until more ratings)") if isinstance(q, (int, float)) else "")
                   + (f" | story: {item['story'][:90]}" if item.get("story") else ""))
        out.append("  " + _clean(item.get("insight")))
        if item.get("forecast"):
            out.append("  FORECAST: " + _clean(item["forecast"]))
        if item.get("reasoning"):   # v13.54
            out.append("  REASONING:")
            out += ["    " + _clean(r) for r in item["reasoning"]]
        if item.get("labels"):
            out.append("  LABELS: " + "; ".join(_clean(l) for l in item["labels"][:8]))
    for story, takes in _map(result.get("expert_takes")).items():   # v13.54
        out.append(f"\nBEST EXPERT TAKES FOUND ON THE WEB - {story[:90]} (from search; not checked, not ranked by quality):")
        for t in _list(takes):
            t = _map(t)
            out.append(f"  - {t.get('site')}: {t.get('snippet')}")
            out.append(f"    {t.get('url')}")
    out.append("\nRate these: python tools/rate_insights.py   (each rating is used by the next run's ranking and writer)")
    return out


def dashboard_view(result: Mapping[str, Any]) -> dict[str, Any]:
    """v13.51.3 (REQUIREMENTS.md R1, R2; bug found by the review session): what the dashboard shows - the SAME ideas
    the run printout shows (result["shown"], never every idea written), the ranking's learning lines, and for each idea
    what its number is: the owner's rating, an estimate learned from ratings, or a completeness score only.
    Pure data, so it is tested without Streamlit."""
    shown = result.get("shown") if result.get("shown") is not None else []
    total = int(result.get("total") or 0)
    items = []
    for item in shown:
        q, basis = item.get("quality"), item.get("quality_basis")
        if isinstance(q, (int, float)):
            score = (f"rated {q:g}/10" if basis == "rating" else f"estimated quality {q:.1f}/10 (learned from ratings)"
                     if basis == "learned+checks" else f"completeness {q:.1f}/10 only - not a quality rating")
        else:
            score = ""
        items.append({"rank": item.get("rank"), "status": item.get("status"), "score": score,
                      "insight": _clean(item.get("insight")), "forecast": _clean(item.get("forecast")),
                      "labels": [_clean(l) for l in item.get("labels") or [] if _clean(l)][:8],
                      "reasoning": [_clean(r) for r in item.get("reasoning") or [] if _clean(r)],   # v13.54
                      "story": _clean(item.get("story"))[:160]})
    return {"title": f"Ideas shown by this run ({len(items)} of {total} written)",
            "notes": [str(result.get("ranking_line") or "")] + learning_lines(_map(result.get("learning")))
                     + [f"{max(0, total - len(items))} other ideas are saved for rating in data/idea_lists/latest.json."],
            "items": items,
            "expert_takes": {s: list(t) for s, t in _map(result.get("expert_takes")).items()}}   # v13.54
