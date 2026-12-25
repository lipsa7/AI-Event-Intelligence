"""R25 - bugs the review session found in v13.50-v13.51.1 do not come back (REQUIREMENTS.md R25). Locked.
Each test was run on v13.51.1 and failed there."""
import pytest

from services import enforcer_record, legal_context, predictability, semantic_novelty
from services.research_orchestrator_service import ResearchOrchestratorService as S


@pytest.mark.parametrize("text, who", [
    ("Texas sues OpenAI over ChatGPT safety", "Texas Attorney General"),
    ("The State of Texas filed a petition in Collin County district court", "Texas Attorney General"),
    ("State of California v. OpenAI", "California Attorney General"),
    ("Texas Attorney General Ken Paxton sued OpenAI", "Texas Attorney General Ken Paxton"),
])
def test_a_state_named_as_the_party_is_the_enforcer(text, who):
    assert enforcer_record.enforcer(text) == who


def test_product_terms_are_counted_on_whole_words_only():
    rows = [{"outcome": "settled", "terms": "payment management review"},
            {"outcome": "settled", "terms": "usage data review"},
            {"outcome": "settled", "terms": "teens limited by default to two hours a day"}]
    assert enforcer_record.summary(rows)["with_product_terms"] == 1


def test_the_writer_gets_the_newest_cases_first(monkeypatch):
    lines = [([f"Company {n}", "law", f"20{10 + n}-01-01", "settled", "$1", "none", f"20{11 + n}-06-01"],
              [{"url": f"https://example.org/{n}", "title": "t"}]) for n in range(12)]
    monkeypatch.setattr(legal_context, "_grounded_lines", lambda a, p: lines)
    _, rows, _ = enforcer_record.lookup("Texas Attorney General Ken Paxton", lambda p: {}, as_of="2026-12-25")
    assert len(rows) == enforcer_record.MAX_ROWS
    assert rows[0]["defendant"] == "Company 11" and rows[-1]["defendant"] == "Company 4"


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setenv("EVENT_INTELLIGENCE_UPGRADE", "1")
    s = S.__new__(S)
    s._variant_repair = lambda item, problems, lines: dict(item, insight="Release bottleneck for OpenAI, restated.")
    s._story_predictions = lambda view: ["the evaluator demand bottlenecks OpenAI's releases"]

    def judge(self, pool, view):
        for i in pool:
            i["metadata"]["checklist"] = {"checked": True, "bad": [], "good": [], "share_good": 1.0}
    monkeypatch.setattr(S, "_checklist_pool", judge)
    monkeypatch.setattr(predictability, "on", lambda: True)
    return s


def _original():
    return {"insight": "Paxton's record says the evaluator is a bargaining chip.",
            "metadata": {"rubric": {"score": 0.8}, "variant_structure": ["ok"],
                         "checklist": {"checked": True, "bad": ["named_consequence"], "share_good": 0.9},
                         "semantic_novelty": {"checked": True, "max": 0.55},
                         "predictability": {"checked": True, "max": 0.55}}}


def test_the_rewrite_is_measured_on_its_own_text_and_dropped_when_more_obvious(service, monkeypatch):
    monkeypatch.setattr(semantic_novelty, "check", lambda text, refs: {"checked": True, "max": 0.9})
    monkeypatch.setattr(predictability, "check", lambda text, predicted: {"checked": True, "max": 0.9})
    pool = [_original()]
    service._upgrade_best(pool, {}, lambda c: [], [], references=["published analysis"])
    assert len(pool) == 1                       # closer to the obvious take than the original: not added


def test_a_rewrite_no_more_obvious_is_kept_with_its_own_scores(service, monkeypatch):
    monkeypatch.setattr(semantic_novelty, "check", lambda text, refs: {"checked": True, "max": 0.52})
    monkeypatch.setattr(predictability, "check", lambda text, predicted: {"checked": True, "max": 0.52})
    pool = [_original()]
    service._upgrade_best(pool, {}, lambda c: [], [], references=["published analysis"])
    assert len(pool) == 2 and pool[1]["metadata"]["semantic_novelty"]["max"] == 0.52


def test_the_rewrite_gets_the_near_copy_and_predictable_flags_like_every_draft(service, monkeypatch):
    # v13.51.3: the original is flagged model_predictable; a rewrite that is still predictable must carry the same
    # flag, so it cannot look like it has one problem fewer
    original = _original()
    original["metadata"]["variant_structure"] = ["model_predictable"]
    original["metadata"]["predictability"] = {"checked": True, "max": 0.55, "predictable": True}
    monkeypatch.setattr(semantic_novelty, "check", lambda text, refs: {"checked": True, "max": 0.55})
    monkeypatch.setattr(predictability, "check",
                        lambda text, predicted: {"checked": True, "max": 0.55, "predictable": True})
    pool = [original]
    service._upgrade_best(pool, {}, lambda c: [], [], references=["published analysis"])
    added = [i for i in pool if i["metadata"].get("upgraded_from")]
    assert not added or "model_predictable" in added[0]["metadata"]["variant_structure"]
    monkeypatch.setattr(semantic_novelty, "check",
                        lambda text, refs: {"checked": True, "max": 0.95, "near_copy": True})
    pool = [_original()]
    service._upgrade_best(pool, {}, lambda c: [], [], references=["published analysis"])
    assert len(pool) == 1                           # a near-copy rewrite has a new problem: not added


def test_the_rewrite_does_not_carry_the_originals_later_check_results(service, monkeypatch):
    # v13.51.3 (review session): "not contradicted by a source" must not show on a text that was never checked
    monkeypatch.setattr(semantic_novelty, "check", lambda text, refs: {"checked": True, "max": 0.5})
    monkeypatch.setattr(predictability, "check", lambda text, predicted: {"checked": True, "max": 0.5})
    original = _original()
    original["metadata"].update(contradiction_check={"checked": True, "contradicted": False},
                                variant_premortem={"killed": False}, variant_diagnosticity={"diagnostic": True})
    pool = [original]
    service._upgrade_best(pool, {}, lambda c: [], [], references=["published analysis"])
    new = [i for i in pool if i["metadata"].get("upgraded_from")][0]["metadata"]
    assert not {"contradiction_check", "variant_premortem", "variant_diagnosticity"} & set(new)
    assert {"contradiction", "premortem", "forecast_diagnostic"} <= set(new["checks_not_run"])


# v13.51.4 (review session, 25 Dec): a state merely mentioned is not the one suing
import pytest as _pytest


@_pytest.mark.parametrize("text", [
    "Users filed a class action against Meta under the laws of the State of California",
    "Washington accused Beijing of violating export rules",
    "The company, incorporated in the State of Delaware, faces a private lawsuit",
    "Shareholders sued in a New York court under the laws of the State of Texas",
])
def test_a_state_only_mentioned_is_not_the_enforcer(text):
    from services import enforcer_record
    assert "Attorney General" not in enforcer_record.enforcer(text)


def test_the_state_of_washington_suing_still_counts():
    from services import enforcer_record
    assert enforcer_record.enforcer("The State of Washington sued Amazon on Monday") == "Washington Attorney General"
    assert enforcer_record.enforcer("Washington State sues Kraft Heinz") == "Washington Attorney General"


# v13.51.5 (review session + own pass, 25 Dec): a state that is accused or sued is the defendant; "files" as documents
@_pytest.mark.parametrize("text", [
    "Florida accused of rushing the law through",
    "Texas files show the company knew",
    "Texas sued by Meta over its new age-check law",
    "Utah accused by tech groups of violating the First Amendment",
    "A complaint against the State of Ohio filed by residents of Columbus",
    "Texas petitions show support for the bill",
    "Texas filed an amicus brief backing the parents",
    "Texas files a friend-of-the-court brief supporting the plaintiffs",
    "The State of Texas filed a brief in support of the families",
])
def test_a_state_accused_or_sued_is_not_the_enforcer(text):
    from services import enforcer_record
    assert "Attorney General" not in enforcer_record.enforcer(text)


@_pytest.mark.parametrize("text, expected", [
    ("State of California v OpenAI", "California Attorney General"),
    ("Texas accused OpenAI of misleading parents", "Texas Attorney General"),
    ("Texas sued Meta on Monday", "Texas Attorney General"),
    ("The State of Texas filed a petition", "Texas Attorney General"),
    ("Texas files suit against Meta", "Texas Attorney General"),
    ("Texas petitions the court to halt the release", "Texas Attorney General"),
])
def test_a_state_that_sues_still_counts(text, expected):
    from services import enforcer_record
    assert enforcer_record.enforcer(text) == expected
