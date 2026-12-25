"""R14 - blind pairwise choices between the app's own drafts, with anchors (REQUIREMENTS.md R14). Locked."""
import csv
import json

import pytest

from tools import rate_pairs


@pytest.fixture
def data(tmp_path, monkeypatch):
    for name, value in (("DATA", tmp_path), ("SHEET", tmp_path / "pair_sheet.csv"), ("KEY", tmp_path / "pair_key.json"),
                        ("RATINGS", tmp_path / "pair_ratings.csv")):
        monkeypatch.setattr(rate_pairs, name, value)
    monkeypatch.setenv("EVENT_INTELLIGENCE_CHECKLIST_CALIBRATION", str(tmp_path / "none.json"))
    (tmp_path / "drafts").mkdir()
    rows = [{"story": ["Texas"], "insight": f"Texas draft number {i} about the evaluator and the release schedule, "
                                            f"with enough words to count as a draft.", "metadata": {}} for i in range(3)]
    rows += [{"story": ["California"], "insight": "California draft about the eighty incidents and the disclosure gap "
                                                  "told to investigators, long enough.", "metadata": {}}]
    (tmp_path / "drafts" / "drafts.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return tmp_path


def fill(path, pick):
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for r in rows:
        r["choice"], r["reason"] = pick(r), "test"
    with path.open("w", encoding="utf-8", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return rows


def test_pairs_are_same_story_blind_and_scored_back_to_the_right_draft(data):
    assert rate_pairs.make(n=10, seed=1) == 0
    rows = fill(rate_pairs.SHEET, lambda r: "A" if "number 0" in r["A"] else "B" if "number 0" in r["B"] else "tie")
    assert len(rows) == 3 and all(r["story"] == "Texas" for r in rows)          # one-draft stories have no pairs
    assert all("score" not in r["A"].casefold() for r in rows)
    assert rate_pairs.score() == 0
    saved = rate_pairs.rated()
    zero_wins = [r for r in saved if "number 0" in r["a"] + r["b"]]
    assert all(("number 0" in (r["a"] if r["winner"] == "a" else r["b"])) for r in zero_wins)


def test_repeat_pairs_check_for_drift(data, capsys):
    rate_pairs.make(n=10, seed=1)
    fill(rate_pairs.SHEET, lambda r: "A")
    rate_pairs.score()
    (data / "drafts" / "drafts.jsonl").write_text(
        (data / "drafts" / "drafts.jsonl").read_text(encoding="utf-8") + "\n" + json.dumps(
            {"story": ["Texas"], "insight": "A fourth Texas draft about the hearing date and who decides it, long "
                                            "enough to be a draft.", "metadata": {}}), encoding="utf-8")
    rate_pairs.make(n=10, seed=2)
    key = json.loads(rate_pairs.KEY.read_text(encoding="utf-8"))
    assert any(v["anchor"] for v in key.values())                                  # an earlier pair is repeated
    fill(rate_pairs.SHEET, lambda r: "B")
    rate_pairs.score()
    assert "Anchor check:" in capsys.readouterr().out
