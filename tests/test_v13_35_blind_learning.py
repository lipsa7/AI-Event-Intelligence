"""v13.35: blind runs, moves learned from missed expert points (with the leak guard), the small judge check and
pooled held-out scoring."""
import json

from services import analytic_moves, blind_mode, eval_stats, move_library, nugget_eval, quality_scorecard


# ---------------------------------------------------------------- blind runs
def test_blind_mode_is_off_by_default_and_changes_nothing(monkeypatch):
    rows = [{"url": "https://www.techpolicy.press/x", "published_at": "2026-12-01"}]
    assert not blind_mode.on() and blind_mode.filter_rows(rows) == rows and blind_mode.prompt_suffix() == ""


def test_blind_mode_drops_expert_sites_and_records_after_the_as_of_date(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_BLIND", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_AS_OF", "2026-10-24")
    monkeypatch.setenv("EVENT_INTELLIGENCE_BLIND_BLOCK", "example-expert.org")
    rows = [{"url": "https://www.techpolicy.press/meta-settlement", "published_at": "2026-10-01"},
            {"source_url": "https://news.example-expert.org/a"},
            {"url": "https://vertexaisearch.cloud.google.com/redirect/abc", "title": "iapp.org"},   # grounded result
            {"url": "https://reuters.com/a", "published_at": "2026-11-17T10:00:00Z"},
            {"url": "https://reuters.com/b", "published_at": "2026-10-20"},
            {"url": "https://reuters.com/c"}]
    receipt = {}
    kept = blind_mode.filter_rows(rows, receipt)
    assert [r.get("url") for r in kept] == ["https://reuters.com/b", "https://reuters.com/c"]
    assert receipt == {"blocked_site": 3, "after_as_of": 1, "undated_kept": 1}
    suffix = blind_mode.prompt_suffix()
    assert "on or before 2026-10-24" in suffix and "techpolicy.press" in suffix


def test_blind_grounded_answer_loses_lines_whose_only_sources_are_blocked(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_BLIND", "1")
    answer = {"text": "CASE | a\nCASE | b", "supported": [
        {"text": "CASE | a", "sources": [{"url": "https://g/redirect/1", "title": "iapp.org"}]},
        {"text": "CASE | b", "sources": [{"url": "https://g/redirect/2", "title": "iapp.org"},
                                         {"url": "https://g/redirect/3", "title": "courtlistener.com"}]}],
        "links": [{"url": "https://g/redirect/1", "title": "iapp.org"}]}
    out = blind_mode.filter_grounded(answer)
    assert [s["text"] for s in out["supported"]] == ["CASE | b"]
    assert out["supported"][0]["sources"] == [{"url": "https://g/redirect/3", "title": "courtlistener.com"}]
    assert out["links"] == [] and out["blind_dropped_lines"] == 1


def test_topic_expert_links_are_blocked_too(monkeypatch, tmp_path):
    monkeypatch.setenv("EVENT_INTELLIGENCE_BLIND", "1")
    monkeypatch.setattr(blind_mode, "TOPICS_DIR", tmp_path)
    (tmp_path / "t.json").write_text(json.dumps({"topic_id": "t", "expert_pieces": [{"url": "https://substack.example.com/p/1"}]}))
    assert blind_mode.is_blocked({"url": "https://substack.example.com/p/2"})


# ---------------------------------------------------------------- learned moves and the leak guard
TOPIC_TEXTS = ["Florida asks court to bar OpenAI from releasing new ChatGPT models; order covers 2.3 million users",
               "Florida's requested order only covers ChatGPT, not Sora or the API"]


def test_leak_guard_rejects_tuning_topic_terms_and_accepts_the_general_move():
    terms = move_library.topic_terms(TOPIC_TEXTS)
    leaky = {"trigger": "requested order, injunction", "move": "Note that Florida's order only covers ChatGPT.",
             "example": "", "story_type": "legal"}
    problems = move_library.leak_problems(leaky, terms)
    assert any(p.startswith("topic_name:") and "florida" in p for p in problems)
    numbered = dict(leaky, move="Count the 2.3 million users the order reaches.")
    assert "number_or_date" in move_library.leak_problems(numbered, terms)
    clean = {"trigger": "requested order, injunction, prayer for relief",
             "move": "List each order the plaintiff asks for and what it leaves out: other products, other users, "
                     "existing customers; say who escapes and what they will do.",
             "example": "A state asks a court to stop the company's main product; the order leaves its other "
                        "products untouched, so rivals and the company shift users there.",
             "story_type": "legal"}
    assert move_library.leak_problems(clean, terms) == []


def test_learned_move_matches_by_trigger_takes_a_slot_and_is_executed_with_its_own_instruction(monkeypatch, tmp_path):
    path = tmp_path / "moves.jsonl"
    monkeypatch.setenv("EVENT_INTELLIGENCE_LEARNED_MOVES", "1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_LEARNED_MOVES_FILE", str(path))
    move_library.append({"move_id": "M1", "trigger": "requested order, injunction, prayer for relief",
                         "move": "List each requested order and what it leaves out.", "example": "A state ...",
                         "story_type": "legal", "approved": True})
    move_library.append({"move_id": "M2", "trigger": "merger, acquisition", "move": "x", "story_type": "deal",
                         "approved": True})
    move_library.append({"move_id": "M3", "trigger": "requested order, injunction", "move": "y",
                         "story_type": "legal", "approved": False})
    view = {"labels": ["State sues company; court asked for an injunction"], "claims": [{"claim": "a"}, {"claim": "b"}]}
    records = [{"text": "The petition's requested order seeks an injunction against the company. The lawsuit says "
                        "the court should rule."}]
    chosen = analytic_moves.select(view, records)
    assert "learned:M1" in chosen and "learned:M2" not in chosen and "learned:M3" not in chosen
    assert len(chosen) <= analytic_moves.MAX_MOVES
    assert "List each requested order" in analytic_moves.instruction("learned:M1")
    monkeypatch.setenv("EVENT_INTELLIGENCE_LEARNED_MOVES", "0")
    assert "learned:M1" not in analytic_moves.select(view, records)


def test_learning_is_refused_on_held_out_topics(monkeypatch, tmp_path):
    import tools.learn_moves as lm
    monkeypatch.setattr(nugget_eval, "TOPICS", tmp_path)
    nugget_eval.save_topic({"topic_id": "h", "split": "heldout", "story": "", "nuggets": [], "expert_pieces": []}, tmp_path)
    assert lm.learn("h", "v13.35") == 1


def test_propose_retries_once_when_the_first_move_leaks():
    import tools.learn_moves as lm
    terms = move_library.topic_terms(TOPIC_TEXTS)
    answers = iter([{"trigger": "order", "move": "Florida's order only covers ChatGPT.", "example": "", "story_type": "legal"},
                    {"trigger": "requested order, injunction", "move": "List what each requested order leaves out.",
                     "example": "A state's order reaches one product only.", "story_type": "legal"}])
    prompts = []
    move, problems = lm.propose("Florida's order covers only ChatGPT", "", terms,
                                lambda p: prompts.append(p) or next(answers))
    assert problems == [] and "leaves out" in move["move"] and "leaked the story" in prompts[1]


# ---------------------------------------------------------------- judge check
def test_judge_rates_and_rogan_gladen_correction():
    pairs = [(True, True)] * 45 + [(False, True)] * 5 + [(False, False)] * 30 + [(True, False)] * 20
    rates = eval_stats.judge_rates(pairs)
    assert rates["tpr"] == 0.9 and rates["tnr"] == 0.6 and eval_stats.usable(rates)
    assert eval_stats.corrected_rate(0.5, 0.9, 0.6) == 0.2
    assert eval_stats.corrected_rate(0.5, 0.5, 0.5) is None


def test_judge_check_samples_half_passed_half_failed_without_repeats():
    import tools.judge_check as jc
    items = [{"insight": f"insight {i}", "rubric": {"forecast": i % 2, "mechanism": 1, "concise": 0}} for i in range(40)]
    todo = jc.tasks(items, 20, set())
    assert len(todo) == 20 and sum(t["check_passed"] for t in todo) == 10
    assert all(t["check"] in jc.QUESTIONS for t in todo)
    assert len({(t["check"], t["insight"]) for t in todo}) == 20


def test_scorecard_prints_corrected_rates_only_for_checks_with_enough_labels(tmp_path):
    acc = {"forecast": eval_stats.judge_rates([(True, True)] * 18 + [(False, True)] * 2 + [(False, False)] * 12 + [(True, False)] * 8),
           "mechanism": eval_stats.judge_rates([(True, True)] * 3)}
    path = tmp_path / "acc.json"
    path.write_text(json.dumps(acc))
    lines = quality_scorecard.corrected_lines({"item_pass_rates": {"forecast": 0.5, "mechanism": 0.9}}, path)
    assert lines and "forecast 50% -> 20%" in lines[0] and "mechanism" not in lines[0]
    assert quality_scorecard.corrected_lines({"item_pass_rates": {"forecast": 0.5}}, tmp_path / "none.json") == []


# ---------------------------------------------------------------- pooled held-out scoring
def test_support_needs_a_quote_found_in_the_app_text():
    text = "The order reaches only the chatbot, so the company can move minors to its other apps."
    assert nugget_eval.parse_support('{"support":"full","quote":"reaches only the chatbot"}', text) == (1.0, "reaches only the chatbot")
    assert nugget_eval.parse_support('{"support":"full","quote":"an invented sentence here"}', text)[0] == 0.0
    assert nugget_eval.parse_support('{"support":"partial","quote":"move minors to its other apps"}', text)[0] == 0.5
    assert nugget_eval.parse_support("not json", text)[0] == 0.0


def test_pooled_report_interval_and_sign_test():
    topics = [{"topic_id": f"h{i}", "split": "heldout"} for i in range(7)] + [{"topic_id": "d1", "split": "dev"}]
    scores = []
    for i in range(7):
        for n in range(4):
            scores.append({"topic_id": f"h{i}", "version": "old", "vital": "1", "support": 0.0 if n else 1.0})
            scores.append({"topic_id": f"h{i}", "version": "new", "vital": "1", "support": 1.0 if n < 2 + (i < 6) else 0.0})
    scores.append({"topic_id": "d1", "version": "new", "vital": "1", "support": 1.0})
    scores.append({"topic_id": "h0", "version": "new", "vital": "0", "support": 0.0})   # not vital: ignored
    out = nugget_eval.report(scores, topics, ["old", "new"])
    held = out["versions"]["new"]["heldout"]
    assert held["topics"] == 7 and held["vital_nuggets"] == 28 and held["interval_95"] is not None
    assert out["versions"]["new"]["dev"]["topics"] == 1
    comp = out["comparison"]
    assert comp["better"] == 7 and comp["worse"] == 0 and comp["active"] and comp["sign_test_p"] == 0.0156
    assert eval_stats.sign_test(10, 2) < 0.05 and eval_stats.sign_test(3, 3) == 1.0


def test_app_text_for_a_topic_comes_from_the_stage_candidates():
    rows = [{"topic": "t", "version": "v13.35", "candidate": {"insight": "A", "analysis": "B", "forecast_card_text": "C"}},
            {"topic": "t", "version": "v13.34", "candidate": {"insight": "old"}},
            {"topic": "u", "version": "v13.35", "candidate": {"insight": "other"}}]
    assert nugget_eval.app_text_from_stage(rows, "t", "v13.35") == "A\n\nB\n\nC"
