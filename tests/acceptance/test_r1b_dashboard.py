"""R1/R2 on the dashboard - it shows the same ideas as the run printout, never every idea written, with the learning
lines and what each number is (REQUIREMENTS.md R1, R2; bug found by the review session, 25 Dec). Locked."""
from pathlib import Path

from services import idea_list

RESULT = {"total": 3, "ranking_line": "ranking line",
          "learning": {"ratings": 94, "agreement": 0.606, "always_majority": 0.628, "used": False,
                       "new_since_last_run": 0, "difference_measured": True},
          "ideas": [{"rank": 1, "insight": "the 6"}, {"rank": 2, "insight": "the 5"}, {"rank": 3, "insight": "the 4"}],
          "shown": [{"rank": 1, "insight": "the 6", "quality": 6, "quality_basis": "rating", "status": "earlier_best"},
                    {"rank": 2, "insight": "the 5", "quality": 8.1, "quality_basis": "checks", "status": "draft"}]}


def test_dashboard_shows_only_the_shown_ideas_with_what_each_number_is():
    view = idea_list.dashboard_view(RESULT)
    assert [i["insight"] for i in view["items"]] == ["the 6", "the 5"]
    assert view["items"][0]["score"] == "rated 6/10" and "not a quality rating" in view["items"][1]["score"]
    assert any("RANKING LEARNED FROM 94 RATINGS" in n for n in view["notes"])
    assert any("1 other ideas are saved for rating" in n for n in view["notes"])


def test_the_dashboard_renders_that_view_not_every_idea():
    src = (Path(__file__).resolve().parents[2] / "frontend" / "dashboard.py").read_text(encoding="utf-8")
    body = src[src.index("def render_idea_list"):src.index("def render_claim_support_check")]
    assert "idea_list.dashboard_view(result)" in body and "All ideas this run" not in body
    assert 'result.get("ideas")' not in body
