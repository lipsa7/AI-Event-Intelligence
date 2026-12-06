"""v13.32.2: grounded search results carry what each source says; the story timeline finds earlier similar
actions and their status, keeping only lines Google's grounding ties to a source."""
import inspect

from services import story_timeline, variant_view
from services.grounded_search import GeminiGroundedSearch

TEXT = (
    "ITEM | Florida Attorney General | asked a state court to bar OpenAI from developing new models without "
    "independent third-party safety approval | 2026-09-28 | pending | 2026-11-28 | same kind\n"
    "ITEM | Eight state attorneys general | sued OpenAI over ChatGPT safety claims in their own state courts | "
    "2026-10-14 | pending | 2026-10-14 | same kind\n"
    "ITEM | Made-up regulator | did something no source says | 2026-08-01 | denied | 2026-09-01 | same kind\n"
    "ITEM | Later party | acted after the story | 2026-12-01 | pending | 2026-12-01 | same kind\n")


def _response(text, segments):
    chunks = [{"web": {"uri": "https://example.com/bgov", "title": "bgov.com"}},
              {"web": {"uri": "https://example.com/troutman", "title": "troutman.com"}}]
    supports = [{"segment": {"text": seg}, "grounding_chunk_indices": [i]} for seg, i in segments]
    return {"text": text, "candidates": [{"grounding_metadata": {"grounding_chunks": chunks,
                                                                 "grounding_supports": supports}}]}


RESPONSE = _response(TEXT, [
    ("asked a state court to bar OpenAI from developing new models without independent third-party safety approval", 0),
    ("sued OpenAI over ChatGPT safety claims in their own state courts", 1),
    ("acted after the story", 0)])


def test_search_links_carry_the_text_google_ties_to_them():
    links = GeminiGroundedSearch.links(RESPONSE)
    assert links[0]["title"] == "bgov.com" and "third-party safety approval" in links[0]["snippet"]
    assert "own state courts" in links[1]["snippet"]


def _answer_from(response):
    chunk_list = GeminiGroundedSearch.chunks(response)
    supported = [{"text": s["text"], "sources": [chunk_list[i] for i in s["chunks"]]}
                 for s in GeminiGroundedSearch.supports(response)]
    return {"text": GeminiGroundedSearch.answer_text(response), "supported": supported, "status": "ok"}


def test_only_grounded_lines_before_the_story_are_kept():
    items = story_timeline.parse_items(_answer_from(RESPONSE), story_date="2026-10-23")
    assert [i["who"] for i in items] == ["Florida Attorney General", "Eight state attorneys general"]
    assert items[0]["status"] == "pending" and items[0]["date"] == "2026-09-28"
    assert items[0]["sources"][0]["title"] == "bgov.com"


def test_status_follow_up_updates_open_items_and_records_say_what_they_are():
    calls = []
    status = _response("STATUS | 1 | pending | 2026-11-28 | no ruling on Florida's motion has been reported\n",
                       [("no ruling on Florida's motion has been reported", 0)])

    def answer(prompt):
        calls.append(prompt)
        return _answer_from(RESPONSE if len(calls) == 1 else status)
    built = story_timeline.build(["Texas sues OpenAI"], [{"claim": "Texas sued OpenAI"}], "2026-10-23", answer)
    assert len(calls) == 2 and "Florida Attorney General" in calls[1]
    assert built["receipt"]["status_updated"] == 1
    florida = built["records"][0]
    assert florida["gap_type"] == "precedent" and florida["analytical_context_only"]
    assert "not a court record" in florida["text"] and "pending as of 2026-11-28" in florida["text"]
    assert "STORY SO FAR" in built["block"] and florida["evidence_id"] in built["block"]


def test_the_timeline_and_expert_angles_reach_the_writer():
    import services.research_orchestrator_service as ros
    angles = dict(ros.ResearchOrchestratorService.CONSENSUS_ANGLES)
    assert "expert" in angles and "policy" in angles
    assert "timeline_block" in inspect.getsource(variant_view.lens_instruction)
    view = {"claims": [{"claim": "x", "source": "EVID-1"}], "timeline_block": "STORY SO FAR - test"}
    assert "STORY SO FAR" in variant_view.lens_instruction(view, "constraints")
    prompt = variant_view.consensus_prompt(["T"], [], [{"title": "omm.com", "snippet": "O'Melveny says the suit "
                                                        "follows a familiar playbook", "angle": "expert", "url": "u"}])
    assert "law firm or legal expert analysis" in prompt and "familiar playbook" in prompt
