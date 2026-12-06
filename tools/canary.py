"""Weekly live canary: a few stories run live, compared with the recent runs' noise band (v13.37.1, 6 Dec 2026).

    python tools/canary.py RUN-... --slots 2 --max-calls 120      # live run, recorded, then compared
    python tools/canary.py --compare-only                         # compare the last row of data/stage_scores.csv

Research report of 6 Dec, section 1c: replayed golden sets catch code changes for free, but not drift in the models
or the web (a provider update, a site that now blocks the app). A small live run each week, compared with the last
runs, catches that. The run is recorded (EVENT_INTELLIGENCE_RECORD=1), so it can become a new golden set. It fails
(exit 1) when the mean rubric score, the share meeting every item or the number of candidates falls below the
recent mean by more than the noise band: twice the standard deviation of the last 5 runs, at least 0.05 (the 0.05
floor is an engineering choice, not a sourced figure).
"""
from __future__ import annotations

import argparse
import csv
import os
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCORES = ROOT / "data" / "stage_scores.csv"
METRICS = ("mean_rubric", "every_item", "candidates")
MIN_BAND = 0.05


def _rows() -> list[dict]:
    if not SCORES.exists():
        return []
    with SCORES.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _num(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def compare(rows: list[dict], window: int = 5) -> list[str]:
    """Metrics of the last row that fell below the previous `window` rows' mean by more than the band."""
    if len(rows) < 3:
        return []
    last, before = rows[-1], rows[-1 - window:-1]
    fails = []
    for m in METRICS:
        history = [v for v in (_num(r.get(m)) for r in before) if v is not None]
        now = _num(last.get(m))
        if now is None or len(history) < 2:
            continue
        mean = statistics.fmean(history)
        band = max(MIN_BAND if m != "candidates" else 1.0, 2 * statistics.pstdev(history))
        if now < mean - band:
            fails.append(f"{m}: {now} is below the recent mean {round(mean, 3)} by more than {round(band, 3)}")
    return fails


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("run_id", nargs="?")
    parser.add_argument("--slots", type=int, default=2)
    parser.add_argument("--max-calls", type=int, default=120)
    parser.add_argument("--compare-only", action="store_true")
    args = parser.parse_args()
    if not args.compare_only:
        if not args.run_id:
            parser.error("give a RUN-... id or --compare-only")
        env = dict(os.environ, EVENT_INTELLIGENCE_RECORD="1")
        env.pop("EVENT_INTELLIGENCE_REPLAY", None)
        code = subprocess.run([sys.executable, str(ROOT / "try_variants.py"), args.run_id, "--slots", str(args.slots),
                               "--max-calls", str(args.max_calls), "--version", "canary"], env=env).returncode
        if code:
            print("Canary run failed to finish.")
            return 1
    fails = compare(_rows())
    print("\n".join("DRIFT " + f for f in fails) if fails else "Canary within the recent noise band.")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
