"""The running track record of the forecast cards against a simple base-rate forecast (v13.33, 6 Dec 2026).

    python tools/forecast_scorecard.py            # score, then the cards waiting for their outcome
    python tools/forecast_scorecard.py --due      # only cards whose deadline has passed

Resolve a card (a person, with a source):
    python -m services.forecast_store --db data/forecasts/cards.sqlite3 resolve FORECAST-... --outcome 1 \\
        --evidence-url https://... --evidence-note "what the source shows"

The Brier score is the mean of (probability - outcome)^2: 0 is perfect, 0.25 is always saying 50%. The cards are
worth publishing as forecasts only if, after about 30 resolved, their Brier score beats the base-rate forecast's
(research report of 6 Dec, kill criteria). The scorecard is also written to data/forecasts/scorecard.md.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from services import forecast_card
    from services.forecast_store import ForecastStore
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--db", default=str(ROOT / forecast_card.CARDS_DB))
    parser.add_argument("--due", action="store_true")
    args = parser.parse_args()
    if not Path(args.db).exists():
        print("No forecast cards yet - they are logged when a run makes them.")
        return 0
    rows = ForecastStore(args.db).list()
    score = forecast_card.scorecard(rows)
    lines = [f"Forecast cards: {score['made']} made, {score['resolved_with_baseline']} resolved with a base rate."]
    if score.get("brier_cards") is not None:
        lines.append(f"Brier score: cards {score['brier_cards']} vs base-rate forecast {score['brier_base_rate']} "
                     f"(lower is better); cards closer on {score['cards_better_on']} of {score['resolved_with_baseline']}.")
        if score.get("with_market"):   # v13.36
            lines.append(f"Where a prediction market matched ({score['with_market']} resolved): cards {score['brier_cards_vs_market']}, "
                         f"market {score['brier_market']}, card-and-market average {score['brier_blend']}.")
        if score["resolved_with_baseline"] < 30:
            lines.append("Fewer than 30 resolved: too few to tell the two apart yet.")
    now = datetime.now(timezone.utc)
    lines.append("\nWaiting for an outcome:")
    for row in rows:
        if row.get("outcome") is not None:
            continue
        payload = row["payload"]
        try:
            due = datetime.fromisoformat(str(payload.get("deadline")).replace("Z", "+00:00"))
            due = due if due.tzinfo else due.replace(tzinfo=timezone.utc)
        except ValueError:
            due = None
        if args.due and (due is None or due > now):
            continue
        p = payload.get("probability")
        lines.append(f"- {row['forecast_id']} | by {str(payload.get('deadline'))[:10]} | "
                     f"{round(100 * p) if isinstance(p, (int, float)) else '?'}% | "
                     f"{'released' if payload.get('released') else 'draft'} | {payload.get('question')}")
    text = "\n".join(lines)
    print(text)
    out = ROOT / "data" / "forecasts" / "scorecard.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("# Forecast scorecard\n\n" + text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
