"""Grow the coded precedent table (v13.42, 7 Dec 2026).

    python tools/precedent_table.py show                       # rows, by story type and outcome
    python tools/precedent_table.py add --id NY-META-2026 --type lawsuit --structure "state AG youth harm deceptive design" \\
        --filed 2023-10-24 --resolved 2026-05-01 --outcome "settled: injunction and $X" --source https://...
    python tools/precedent_table.py fill-dates                 # filed/terminated dates from CourtListener dockets

Research report of 7 Dec ("Data Sources ..."), recommendation 3: expand from 15 to 60-100 attorney-general and
consumer-protection cases, outcomes from NAAG and Marquette, dates from CourtListener dockets; do not use Stanford's
clearinghouse (updates paused). Rows live in config/precedent_cases.csv; the approved case library is read too.
fill-dates reads each row's docket_url (a CourtListener docket link) and fills filed_date and resolved_date from
the docket's date_filed and date_terminated. It needs a free CourtListener account token in .env
(COURTLISTENER_API_TOKEN); free accounts are limited to 5 requests a minute, 50 an hour and 125 a day (Free Law Project,
since 7 May 2026), so it waits 13 seconds between dockets and stops at 45.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services import precedent_table  # noqa: E402

GAP_SECONDS = 13
MAX_PER_RUN = 45


def _read() -> list[dict[str, str]]:
    if not precedent_table.CSV_PATH.exists():
        return []
    with precedent_table.CSV_PATH.open(encoding="utf-8", newline="") as handle:
        return [dict(r) for r in csv.DictReader(handle)]


def _write(rows: list[dict[str, str]]) -> None:
    precedent_table.CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    with precedent_table.CSV_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(precedent_table.COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in precedent_table.COLUMNS})


def show() -> int:
    rows = precedent_table.rows()
    print(f"{len(rows)} coded precedents ({len(_read())} in config/precedent_cases.csv, the rest from the case library)")
    for kind, n in Counter(r.get("story_type") or "lawsuit" for r in rows).items():
        outcomes = Counter(r["outcome_class"] for r in rows if (r.get("story_type") or "lawsuit") == kind)
        print(f"  {kind}: {n} - " + ", ".join(f"{k} {v}" for k, v in outcomes.most_common()))
    return 0


def add(args: argparse.Namespace) -> int:
    rows = _read()
    if any(r.get("case_id") == args.id for r in rows):
        print(f"{args.id} is already in the table.")
        return 1
    rows.append({"case_id": args.id, "story_type": args.type, "structure": args.structure, "actor": args.actor,
                 "forum": args.forum, "filed_date": args.filed, "resolved_date": args.resolved, "outcome": args.outcome,
                 "outcome_class": precedent_table.outcome_class(args.outcome) if args.outcome else "pending",
                 "source_url": args.source, "docket_url": args.docket, "notes": args.notes})
    _write(rows)
    print(f"Added {args.id}.")
    return 0


def fill_dates() -> int:
    # v13.42.15 (bug check): the rest of the app reads COURTLISTENER_API_TOKEN (services/primary_data.py,
    # tools/build_case_library.py); this tool read COURTLISTENER_TOKEN only, so with the token set it still stopped
    # and it never loaded .env at all, so a token kept there (as its own message says) was not seen either
    from services import project_env
    project_env.load()
    token = (os.getenv("COURTLISTENER_API_TOKEN", "") or os.getenv("COURTLISTENER_TOKEN", "")).strip()
    if not token:
        print("Set COURTLISTENER_API_TOKEN in .env (a free CourtListener account token).")
        return 1
    import requests
    rows, done = _read(), 0
    for row in rows:
        match = re.search(r"/docket/(\d+)", row.get("docket_url", ""))
        if not match or (row.get("filed_date") and row.get("resolved_date")) or done >= MAX_PER_RUN:
            continue
        response = requests.get(f"https://www.courtlistener.com/api/rest/v4/dockets/{match.group(1)}/",
                                headers={"Authorization": f"Token {token}"}, timeout=30)
        done += 1
        if response.status_code == 429:
            print("CourtListener limit reached; run again later.")
            break
        if response.ok:
            data = response.json()
            row["filed_date"] = row.get("filed_date") or (data.get("date_filed") or "")
            row["resolved_date"] = row.get("resolved_date") or (data.get("date_terminated") or "")
            print(f"{row['case_id']}: filed {row['filed_date']}, terminated {row['resolved_date'] or 'open'}")
        time.sleep(GAP_SECONDS)
    _write(rows)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("show")
    sub.add_parser("fill-dates")
    a = sub.add_parser("add")
    for name in ("id", "type", "structure"):
        a.add_argument(f"--{name}", required=True)
    for name in ("actor", "forum", "filed", "resolved", "outcome", "source", "docket", "notes"):
        a.add_argument(f"--{name}", default="")
    args = parser.parse_args()
    return {"show": show, "fill-dates": fill_dates}.get(args.command, lambda: add(args))()


if __name__ == "__main__":
    raise SystemExit(main())
