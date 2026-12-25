"""R27 (v13.53, 25 Dec 2026): the enforcer's record is USED, not only passed. Run of 25 Dec: Paxton's and Bonta's
8 cases reached the writer (21st of 26 evidence blocks) and none of 8 drafts used them; Bonta's record said "median
0 days" because cases filed together with their settlement counted as 0-day outcomes."""
from services import analytic_moves, enforcer_record, variant_view

ROWS = [
    {"defendant": "AT&T", "law": "UCL", "filed": "2026-12-17", "outcome": "settled", "money": "$6.32 million",
     "terms": "none", "outcome_date": "2026-12-17", "days": 0},
    {"defendant": "Google", "law": "UCL", "filed": "2021-07-07", "outcome": "settled", "money": "$700 million",
     "terms": "none", "outcome_date": "2023-12-18", "days": 894},
    {"defendant": "Meta", "law": "UCL", "filed": "2023-10-24", "outcome": "settled", "money": "$1 billion",
     "terms": "design changes", "outcome_date": "2026-08-26", "days": 1037},
    {"defendant": "OpenAI", "law": "UCL", "filed": "2026-11-16", "outcome": "pending", "money": "", "terms": "",
     "outcome_date": "pending", "days": None},
]


def test_a_case_filed_with_its_settlement_is_not_a_zero_day_outcome():
    s = enforcer_record.summary(ROWS)
    assert s["median_days_to_outcome"] == 965 and s["filed_with_settlement"] == 1
    text = enforcer_record.block("California Attorney General Rob Bonta", ROWS)
    assert "filed together with its settlement" in text and "after 0 days" not in text
    assert "in litigated cases" in text


def test_the_record_is_marked_unchecked():
    text = enforcer_record.block("California Attorney General Rob Bonta", ROWS)
    assert "UNCHECKED" in text and "never state one as fact" in text


def _view():
    return {"enforcer_rows": ROWS, "enforcer_block": enforcer_record.block("CA AG", ROWS),
            "filings_block": "FROM THE FILINGS:\n- clause", "actor_block": "WHO IS ACTING AND WHY:\n- x",
            "authority_block": "STANDING OF THE LAW AND RULINGS:\n- a", "timeline_block": "STORY SO FAR:\n- t",
            "fact_table_block": "FACT TABLE:\n- f",
            "labels": ["California sued OpenAI"], "claims": [{"claim": "a"}, {"claim": "b"}]}


def test_the_record_is_the_last_evidence_block_before_the_task():
    text = variant_view.move_instruction(_view(), "mechanism_explainer")
    shared = text.split(variant_view.SHARED_BLOCKS_MARK, 1)[1].split("GOAL:", 1)[0]
    at = shared.find("ENFORCER'S TRACK RECORD")
    for other in ("FROM THE FILINGS", "WHO IS ACTING AND WHY", "STANDING OF THE LAW", "STORY SO FAR", "FACT TABLE"):
        assert at > shared.find(other) > -1, other
    assert shared[at:].rstrip().count("\n\n") == 0   # nothing after it before the task


def test_one_candidate_always_starts_from_the_record():
    view = _view()
    assert "enforcer_base_rate" in analytic_moves.select(view, [])
    assert "enforcer_base_rate" not in analytic_moves.select(dict(view, enforcer_rows=[ROWS[-1]]), [])  # none resolved
    text = variant_view.move_instruction(view, "enforcer_base_rate")
    assert "EVID-ENFORCER" in text and "ENFORCER'S TRACK RECORD" in text.split("FOCUS:", 1)[1].split("\n", 1)[0]
