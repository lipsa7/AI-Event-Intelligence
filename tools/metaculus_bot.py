"""Enter the forecast pipeline in a Metaculus AI bot tournament - an outside score nobody can game (v13.37).

    python tools/metaculus_bot.py --tournament <slug or id> --limit 5            # dry run: prints forecasts
    python tools/metaculus_bot.py --tournament <slug or id> --limit 5 --submit   # submits through the API

Research report of 6 Dec, section 6b: owner ratings cannot show that the app forecasts well; a public tournament can.
Metaculus runs bot-only AI Forecasting Benchmark tournaments (seasonal, 300-500 questions); a bot must submit
through the API, and a person may run it once a day (metaculus.com/aib). The Pros-minus-bots gap was -1.25
head-to-head points per question in Spring 2026, not significant (Metaculus).

For each open binary question: one Google-grounded search gathers recent sourced lines (Gemini grounding: the
only Gemini cost), then services/forecast_card.ensemble asks the Groq models (no Gemini) for 6 forecasts with the
status-quo line and averages them - the same method as the cards. Needs METACULUS_TOKEN in .env (register a bot
account at metaculus.com/aib). API: GET /api/posts/?tournaments=...&statuses=open, POST /api/questions/forecast/
[{"question": id, "probability_yes": p}]. Submitted forecasts are logged to data/metaculus_forecasts.jsonl.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
BASE = "https://www.metaculus.com"
LOG = ROOT / "data" / "metaculus_forecasts.jsonl"


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def open_binary_questions(payload: Any) -> list[dict[str, Any]]:
    out = []
    for post in (payload or {}).get("results") or []:
        q = post.get("question") if isinstance(post, dict) else None
        if not isinstance(q, dict) or q.get("type") != "binary":
            continue
        out.append({"post_id": post.get("id"), "question_id": q.get("id"), "title": _clean(q.get("title") or post.get("title")),
                    "deadline": _clean(q.get("scheduled_resolve_time") or q.get("scheduled_close_time"))[:10],
                    "criteria": _clean(q.get("resolution_criteria"))[:1500],
                    "background": _clean(q.get("description"))[:1500]})
    return out


def records_from_answer(answer: dict) -> list[dict[str, Any]]:
    out = []
    for n, seg in enumerate(answer.get("supported") or [], start=1):
        src = (seg.get("sources") or [{}])[0]
        out.append({"evidence_id": f"WEB-{n}", "text": _clean(seg.get("text")), "source_url": src.get("url", ""),
                    "source_title": src.get("title", "")})
    return out


def forecast(q: dict, grounded: Callable[[str], dict] | None, asks: list) -> dict[str, Any]:
    from services import forecast_card
    records = [{"evidence_id": "Q-BG", "text": q["background"]}] if q["background"] else []
    if grounded is not None:
        records += records_from_answer(grounded("Recent sourced facts relevant to forecasting: " + q["title"]
                                                + " Give dated facts, one line each, from search results only."))
    return forecast_card.ensemble(q["title"], q["deadline"], q["criteria"], records, asks)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tournament", required=True)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--submit", action="store_true")
    args = parser.parse_args()
    from services import outside_judge, project_env
    project_env.load()
    token = os.getenv("METACULUS_TOKEN", "").strip()
    if not token:
        print("Set METACULUS_TOKEN in .env (register a bot account at https://www.metaculus.com/aib/).")
        return 1
    import requests
    headers = {"Authorization": f"Token {token}"}
    resp = requests.get(f"{BASE}/api/posts/", headers=headers, timeout=30,
                        params={"tournaments": args.tournament, "statuses": "open", "forecast_type": "binary",
                                "limit": args.limit})
    resp.raise_for_status()
    questions = open_binary_questions(resp.json())[: args.limit]
    asks = [("groq", outside_judge.ask)] + ([("groq-other", outside_judge.ask_other_developer)]
                                             if outside_judge.provider() == "groq" else [])
    grounded = None
    try:
        from services.gemini_llm_service import GeminiLLMService
        from services.grounded_search import GeminiGroundedSearch
        helper = GeminiGroundedSearch(GeminiLLMService(), max_calls=args.limit)
        grounded = helper.answer if helper.available else None
    except Exception as error:
        print(f"(no grounded search: {type(error).__name__}; forecasting from the question text only)")
    for q in questions:
        result = forecast(q, grounded, asks)
        p = result.get("probability")
        print(f"{q['title'][:100]} -> {p} ({result.get('n')} forecasts, spread {result.get('spread')})")
        if p is None:
            continue
        entry = {"when": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tournament": args.tournament,
                 "question_id": q["question_id"], "title": q["title"], "probability": p, "submitted": False}
        if args.submit:
            r = requests.post(f"{BASE}/api/questions/forecast/", headers=headers, timeout=30,
                              json=[{"question": q["question_id"], "probability_yes": p}])
            entry["submitted"] = r.status_code < 300
            entry["status"] = r.status_code
            print(f"  submitted: HTTP {r.status_code}")
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
