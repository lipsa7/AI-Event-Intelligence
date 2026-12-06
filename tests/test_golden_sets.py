"""v13.37: the golden-set gate. Runs only when EVENT_INTELLIGENCE_GOLDEN=1 and a recorded golden set exists
(tools/golden_set.py), because it replays full stages; its evaluator is always tested."""
import os

import pytest

import tools.golden_set as gs


def test_evaluator_reports_each_failed_expectation():
    summary = {"scorecard": {"candidates": 3, "mean_rubric_score": 0.7},
               "combinations": [{"kept": [{"insight": "Texas wants a court-appointed evaluator"}],
                                 "variant_dropped": [{"problems": ["number_off_story"]}],
                                 "filing_items": ["x"], "degraded": []}]}
    assert gs.evaluate(summary, {"min_candidates": "3", "thesis_contains": "evaluator", "max_degraded": "0"}) == []
    fails = gs.evaluate(summary, {"min_candidates": "4", "no_problem": "number_off_story", "min_mean_rubric": "0.8"})
    assert len(fails) == 3


@pytest.mark.skipif(os.getenv("EVENT_INTELLIGENCE_GOLDEN") != "1" or not gs.load(),
                    reason="golden sets run on demand (EVENT_INTELLIGENCE_GOLDEN=1) once recorded")
def test_golden_sets_pass_on_replay():
    assert gs.check(gs.load()) == 0
