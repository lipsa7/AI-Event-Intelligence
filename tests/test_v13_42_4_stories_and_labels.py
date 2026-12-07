"""v13.42.5: stories are ranked by how likely they are to hold a finding, more of them are explored, and an
unreadable document labels an idea instead of holding it back."""
from datetime import date

from services import insight_potential


def _event(title, url="", published=None):
    return {"title": title, "summary": title, "url": url, "published_at": published or "2020-01-01"}


def test_a_story_with_a_primary_document_outranks_the_same_story_without_one():
    with_doc = insight_potential.score([_event("The FTC filed a complaint and a motion for a temporary injunction",
                                              "https://www.ftc.gov/legal-library/browse/cases-proceedings/x")])
    without = insight_potential.score([_event("The FTC is said to be looking at the company")])
    assert "primary_document" in with_doc["parts"] and "primary_document" not in without["parts"]
    assert with_doc["score"] > without["score"]


def test_fresh_and_typed_stories_score_higher_and_a_launch_with_a_model_card_is_not_penalised():
    today = date.today().isoformat()
    fresh = insight_potential.score([_event("Commerce publishes an interim final rule adding firms to the Entity List",
                                            published=today)])
    assert {"fresh", "typed_story", "primary_document"} <= set(fresh["parts"])
    launch = insight_potential.score([_event("Company launches a new model and releases its model card and technical report"),
                                      _event("The company unveiled the model, released with a model card")])
    assert "launch_only" not in launch["parts"]


def test_fresh_run_explores_twelve_stories_from_sixty_sources():
    import importlib
    import sys
    sys.path.insert(0, ".")
    fresh = importlib.import_module("tools.fresh_run")
    assert fresh.CAPS["EVENT_INTELLIGENCE_INSIGHT_EXPLORATION"] == "12"
    assert fresh.CAPS["EVENT_INTELLIGENCE_DEEP_MAX_SOURCES"] == "60"
    from services import research_orchestrator_service as ros
    import inspect
    assert '"EVENT_INTELLIGENCE_INSIGHT_EXPLORATION", 5, 0, 15' in inspect.getsource(ros)


def test_an_unreadable_document_is_a_label_only_a_broken_stage_blocks():
    import inspect
    from services import research_orchestrator_service as ros, stage_contracts
    source = inspect.getsource(ros)
    assert 'label_meta["inputs_not_read"]' in source and "EVENT_INTELLIGENCE_DEGRADED_BLOCKS" in source
    assert "filings found but none read" in stage_contracts.SOFT_REASONS
    # v13.42.6: a failed consensus call is a label too (retried once first); the run is flagged, not withheld
    assert "no consensus claims" in stage_contracts.SOFT_REASONS
    assert "consensus_retry" in source and stage_contracts.withhold_degraded_run() is False
