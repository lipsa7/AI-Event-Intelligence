"""R12 - the writer's prompt carries what the reviews taught (REQUIREMENTS.md R12). Locked.

v13.44 said the writer sees approved examples, a rejected example with its reason, and the best earlier draft on
the story. Nothing checked the actual prompt: on the Texas story the nearest "bad" row was the 6/10 draft, which was
then filtered out, so the writer got no rejected example at all. Checked here on the real prompt, no model call.
"""
import csv
import json
from pathlib import Path

import pytest

from services import par_check, variant_view

FIX = json.loads((Path(__file__).parent / "fixtures" / "golden_2026_12_14.json").read_text(encoding="utf-8"))
SIX = " ".join(FIX["ratings"][3]["insight"].split())
VIEW = {"labels": ["Texas sues OpenAI over a pre-release model evaluator"],
        "claims": [{"claim": "Texas asks a Collin County court to appoint an evaluator to approve ChatGPT models "
                             "before release", "source": "news", "independent_sources": 2}]}
EXTRA = [
    {"no": "1", "date": "2026-11-01", "my_rating": "good", "your_rating": "", "v7_outcome": "",
     "insight": "Governments learned of the AI-agent breach about three months after it happened; the developer "
                "detected and reported it on its own timetable."},
    {"no": "2", "date": "2026-11-01", "my_rating": "generic restatement", "your_rating": "", "v7_outcome": "",
     "insight": "Nvidia's quarter beat estimates and data-center revenue grew again, a sign of strong AI demand."},
]


@pytest.fixture(autouse=True)
def ratings(tmp_path, monkeypatch):
    path = tmp_path / "r.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=["no", "date", "my_rating", "your_rating", "v7_outcome", "insight"])
        w.writeheader()
        for r in EXTRA + FIX["ratings"]:
            w.writerow(r)
    monkeypatch.setenv(par_check.LABELS_ENV, str(path))


def prompt():
    return variant_view.move_instruction(VIEW, "first_ruling")


def section(text, head):
    start = text.index(head)
    end = text.find("\n\n", start)
    return text[start:end if end > 0 else None]


def test_writer_sees_an_approved_example():
    assert "INSIGHTS THE OWNER APPROVED" in prompt()


def test_writer_sees_a_rejected_example_with_its_reason():
    p = prompt()
    assert "AN INSIGHT REJECTED IN REVIEW" in p
    rejected = section(p, "AN INSIGHT REJECTED IN REVIEW")
    assert "REJECTED:" in rejected and SIX[:80] not in rejected     # the 6/10 draft is never a "rejected" example


def test_writer_starts_from_the_best_earlier_draft_on_the_story():
    p = prompt()
    assert "BEST EARLIER DRAFT ON THIS STORY (6/10" in p
    assert SIX[:80] in section(p, "BEST EARLIER DRAFT ON THIS STORY")
