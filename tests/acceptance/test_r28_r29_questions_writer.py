"""R28 (v13.54, 25 Dec 2026): each idea is shown with its reasoning, and each story with the expert takes the search
found (with links). R29: the questions-first writer (EVENT_INTELLIGENCE_WRITER=questions) and the mixed replay that
lets it run on a recorded run's searches, paying only for its own calls."""
import inspect
import json

from services import idea_list, question_writer, replay_cache

CANDIDATE = {"insight": "Texas's remedy reaches only OpenAI.", "variant_perception": {
    "mechanism_chain": [{"step": "The petition asks for an evaluator over OpenAI models only", "evidence_ids": ["EVID-FILING-1"]},
                        {"step": "Rivals face no such gate", "evidence_ids": ["EVID-PRIMARY-2"]}],
    "rival_hypothesis": "Texas will extend the demand to rivals", "why_consensus_misses_it": "coverage reads it as an industry rule"}}
VIEW = {"analysis": [
    {"url": "https://a.example/1", "title": "lawfirm.com", "snippet": "Client alert on the Texas petition", "angle": "expert"},
    {"url": "https://b.example/2", "title": "news.com", "snippet": "Texas sues OpenAI", "angle": "analysis"},
    {"url": "https://a.example/3", "title": "lawfirm.com", "snippet": "second piece, same site", "angle": "expert"},
    {"url": "", "title": "nolink.com", "snippet": "no link", "angle": "expert"}]}


# ------------------------------------------------------------------ R28
def test_r28_reasoning_is_shown_with_its_records():
    lines = idea_list.reasoning(CANDIDATE)
    assert lines[0].startswith("1. The petition asks") and "[EVID-FILING-1]" in lines[0]
    assert any(l.startswith("Rival explanation: Texas will extend") for l in lines)


def test_r28_expert_takes_have_links_one_per_site_law_firms_first():
    takes = idea_list.expert_takes(VIEW)
    assert [t["site"] for t in takes] == ["lawfirm.com", "news.com"]
    assert takes[0]["url"] == "https://a.example/1"


def test_r28_the_printout_and_dashboard_show_both():
    log = {"exploration": {"combinations": [{"developments": ["Texas sues OpenAI"],
                                              "expert_takes": idea_list.expert_takes(VIEW),
                                              "kept": [{"insight": CANDIDATE["insight"], "problems": [],
                                                        "reasoning": idea_list.reasoning(CANDIDATE)}]}]}}
    result = idea_list.build(log, rating_rows=[])
    text = "\n".join(idea_list.lines(result))
    assert "REASONING:" in text and "1. The petition asks" in text
    assert "BEST EXPERT TAKES FOUND ON THE WEB" in text and "https://a.example/1" in text
    view = idea_list.dashboard_view(result)
    assert view["items"][0]["reasoning"] and view["expert_takes"]["Texas sues OpenAI"][0]["url"] == "https://a.example/1"


def test_r28_the_run_stores_them():
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    src = inspect.getsource(S)
    assert '"reasoning": idea_list.reasoning(i)' in src and 'entry["expert_takes"] = idea_list.expert_takes(view)' in src
    assert src.count('"reasoning": _il.reasoning(i)') == 3   # every kind of draft


# ------------------------------------------------------------------ R29
RECORDS = [{"evidence_id": "EVID-FILING-1", "text": "The petition asks the court to appoint an independent evaluator to "
                                                    "approve new ChatGPT models before release in Texas."},
           {"evidence_id": "EVID-PRIMARY-2", "text": "Civil penalties of up to $10,000 per violation are sought under the DTPA."},
           {"evidence_id": "EVID-NEWS-3", "text": "Paxton said the company misled parents about safety."}]


def _fake_ask(calls):
    def ask(prompt):
        calls.append(prompt)
        if prompt.startswith("Make a FACT SHEET"):
            return {"facts": [
                {"fact": "The petition asks for an evaluator to approve new models", "id": "EVID-FILING-1",
                 "quote": "appoint an independent evaluator"},
                {"fact": "Penalties up to $10,000 per violation", "id": "EVID-PRIMARY-2", "quote": "words not in the record"},
                {"fact": "Paxton says parents were misled", "id": "EVID-NEWS-3", "quote": "misled parents"},
                {"fact": "An invented fact", "id": "EVID-MADE-UP-9", "quote": "x"}]}
        if "Does the remedy" in prompt:
            return {"answer": "The evaluator gates only OpenAI's releases (F1), while penalties (F2) apply per "
                              "violation - the remedy leaves rivals' child-safety failures untouched.", "facts": [1, 2],
                    "answerable": True}
        if "Who OUTSIDE" in prompt:
            return {"answer": "Rivals must watch the evaluator precedent F1 F3", "facts": [1, 3], "answerable": True}
        if "arithmetic" in prompt:
            return {"answer": "Only F2", "facts": [2], "answerable": True}   # one fact: not usable
        return {"answer": "", "facts": [], "answerable": False}
    return ask


def test_r29_fact_sheet_keeps_only_real_ids_and_checked_quotes():
    calls = []
    facts = question_writer.parse_facts(_fake_ask(calls)("Make a FACT SHEET"), RECORDS, {})
    assert [f["id"] for f in facts] == ["EVID-FILING-1", "EVID-PRIMARY-2", "EVID-NEWS-3"]   # invented ID dropped
    assert facts[0]["quote"] and facts[1]["quote"] == ""                                   # unverified quote removed


def test_r29_questions_then_two_short_writer_briefs(monkeypatch):
    from services import semantic_novelty
    monkeypatch.setattr(semantic_novelty, "check", lambda *a, **k: {"checked": False})
    calls = []
    view = {"labels": ["Texas sues OpenAI"], "analysis": [{"snippet": "Rivals must watch the evaluator precedent",
                                                           "angle": "expert", "url": "https://x"}],
            "procedure_block": "PROCEDURE: temporary injunction hearing within 14 days of the application"}
    lenses, receipt = question_writer.lenses(view, RECORDS, _fake_ask(calls))
    # one fact sheet + one read of the expert takes + one call per question
    assert len(calls) == 1 + 1 + len(question_writer.QUESTIONS)
    assert receipt["facts"] == 3 and receipt["answerable"] == 3
    names = [l["name"] for l in lenses]
    assert names == ["question:remedy_fit", "question:who_changes"]   # furthest from the published take first
    assert all(l["compact"] for l in lenses)
    brief = lenses[0]["instruction"]
    assert "F1 [EVID-FILING-1]" in brief and "CLOSEST PUBLISHED TAKES" in brief and "temporary injunction" in brief
    assert len(brief) < 15000


def test_r29_answers_citing_fewer_than_two_facts_never_compete(monkeypatch):
    from services import semantic_novelty
    monkeypatch.setattr(semantic_novelty, "check", lambda *a, **k: {"checked": False})
    picked = question_writer.pick([{"answer": "far away words entirely", "facts": [1], "answerable": True},
                                   {"answer": "x y", "facts": [1, 2], "answerable": True}], {"analysis": []})
    assert [p["facts"] for p in picked] == [[1, 2]]


def test_r29_the_writer_gets_a_compact_prompt_without_the_digest():
    from agents.strategic_inference_agent import StrategicInferenceAgent as A
    agent = A.__new__(A)
    sent = []
    agent._call_json = lambda **k: sent.append(k["prompt"]) or {"candidate_insights": []}
    full = "RULES\n\nReturn exactly this top-level structure:\n{\"candidate_insights\":[]}\n"
    agent._lens_syntheses(lenses=[{"name": "question:remedy_fit", "instruction": "FACT SHEET:\nF1 [EVID-1] x",
                                   "compact": True}],
                          full_prompt=full, support_clusters=[], digest=[{"evidence_id": "EVID-1", "text": "DIGEST-TEXT"}],
                          computed_gaps_text="", selected_evidence_ids=["EVID-1"], event_ids=[], constraint_ids=[],
                          normalized_refinement={"instruction": "STORY-INSTRUCTION"}, active_budget=None,
                          execution_stage="refinement", evidence_count=1)
    assert sent and "FACT SHEET" in sent[0] and "Allowed evidence IDs" in sent[0] and "top-level structure" in sent[0]
    assert "DIGEST-TEXT" not in sent[0] and "STORY-INSTRUCTION" not in sent[0]


def test_r29_switch_routes_generation_and_turns_rewrites_off(monkeypatch):
    from services.research_orchestrator_service import ResearchOrchestratorService as S
    monkeypatch.setenv("EVENT_INTELLIGENCE_WRITER", "questions")
    monkeypatch.setenv("EVENT_INTELLIGENCE_VARIANT_VIEW", "1")
    orch = S.__new__(S)
    monkeypatch.setattr(question_writer, "lenses", lambda view, records, ask: (
        [{"name": "question:remedy_fit", "instruction": "brief", "compact": True}], {"facts": 9}))
    view = {}
    assert orch._generation_lenses(view, RECORDS)[0]["compact"] and view["question_writer"] == {"facts": 9}
    asked = []
    orch._ask_briefing_model = lambda *a, **k: asked.append(1) or {}
    assert orch._variant_repair({"insight": "x"}, ["no_number"], []) is None        # no rewrite call
    assert orch._shorten_thesis({"insight": "A very long thesis sentence. Two."}) is None
    assert not asked
    monkeypatch.delenv("EVENT_INTELLIGENCE_WRITER")
    assert not question_writer.on()


def test_r29_mixed_replay_reuses_recorded_answers_and_asks_only_new_ones(monkeypatch, tmp_path):
    monkeypatch.setenv("EVENT_INTELLIGENCE_REPLAY_DIR", str(tmp_path))
    monkeypatch.setenv("EVENT_INTELLIGENCE_REPLAY", "mixed")
    monkeypatch.delenv("EVENT_INTELLIGENCE_RECORD", raising=False)
    replay_cache.put("grounded", "old", {"text": "saved"})
    live = []
    assert replay_cache.wrap("grounded", "old", lambda: live.append(1) or {"text": "new"}) == {"text": "saved"}
    assert replay_cache.wrap("grounded", "new-key", lambda: live.append(1) or {"text": "fresh"}) == {"text": "fresh"}
    assert live == [1] and replay_cache.recorded("grounded", "new-key")
    from services import gemini_llm_service
    src = inspect.getsource(gemini_llm_service)
    assert '_replay.mode() == "mixed" and _replay.recorded("gemini", _replay_key)' in src


def test_r29_try_variants_has_both_switches():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[2] / "try_variants.py").read_text(encoding="utf-8")
    assert '"--writer"' in src and '"--replay-mixed"' in src and 'os.environ["EVENT_INTELLIGENCE_REPLAY"] = "mixed"' in src


# ------------------------------------------------------------------ R29 (v13.55): questions learned from the experts
def test_r29_questions_are_learned_from_the_storys_own_expert_takes(monkeypatch):
    from services import semantic_novelty
    monkeypatch.setattr(semantic_novelty, "check", lambda *a, **k: {"checked": False})
    calls = []
    base = _fake_ask([])

    def ask(prompt):
        calls.append(prompt)
        if prompt.startswith("Below are EXPERT TAKES"):
            return {"questions": [{"question": "Does a model-only evaluator reach product-layer child-safety failures?",
                                   "from": "T1"},
                                  {"question": question_writer.QUESTIONS[0][1], "from": "T1"},   # repeats a fixed one
                                  {"question": "not a question", "from": "T1"}]}
        if "model-only evaluator" in prompt:
            return {"answer": "No: F1 gates models, not the app's design F3", "facts": [1, 3], "answerable": True}
        return base(prompt)
    view = {"labels": ["Texas sues OpenAI"], "analysis": [
        {"snippet": "A model-only evaluator misses product-layer child-safety failures", "angle": "think_tank",
         "url": "https://cloudsecurityalliance.org/x", "title": "cloudsecurityalliance.org"}]}
    lenses, receipt = question_writer.lenses(view, RECORDS, ask)
    assert receipt["expert_questions"] == [{"question": "Does a model-only evaluator reach product-layer child-safety "
                                                        "failures?", "source": "learned from cloudsecurityalliance.org"}]
    assert any("model-only evaluator reach" in c for c in calls if c.startswith("Answer the QUESTION"))
