"""Record every model and search answer once; replay them later with no API call (v13.37, 6 Dec 2026).

Why
---
Research report of 6 Dec (task wf-7e6dbcf8), section 1c: a run cannot be re-tested, nor a refactor checked, unless
the inputs it saw are stored. Snapshot-and-replay makes most tests free and deterministic, and is what makes
splitting the 19,000-line orchestrator safe (strangler-fig refactor, report section 1e).

How
---
EVENT_INTELLIGENCE_RECORD=1  - every Gemini answer (gemini_llm_service.GeminiLLMService.ask), outside-judge answer
                               (services/outside_judge.ask) and grounded-search answer (grounded_search.answer and
                               .search) is saved under data/replay/<kind>/<hash>.json, keyed by a hash of the model
                               and the exact prompt.
EVENT_INTELLIGENCE_REPLAY=1  - the same calls are answered from that store. A prompt not in the store raises
                               ReplayMiss (the stage fails as on an outage), so a changed prompt is visible.
EVENT_INTELLIGENCE_REPLAY=mixed - v13.54: answered from the store when the prompt is there, otherwise asked live and
                               recorded - so a NEW stage (the questions-first writer) runs on a recorded run's saved
                               searches and pays only for its own calls.
Page fetches are already stored by services/source_verify.py (data/snapshots/). Off by default.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


class ReplayMiss(RuntimeError):
    pass


def mode() -> str:
    value = os.getenv("EVENT_INTELLIGENCE_REPLAY", "0").strip().casefold()
    if value == "mixed":   # v13.54
        return "mixed"
    if value in {"1", "true", "yes"}:
        return "replay"
    if os.getenv("EVENT_INTELLIGENCE_RECORD", "0").strip().casefold() in {"1", "true", "yes"}:
        return "record"
    return ""


def folder() -> Path:
    return Path(os.getenv("EVENT_INTELLIGENCE_REPLAY_DIR") or ROOT / "data" / "replay")


def key(*parts: Any) -> str:
    text = "␞".join(" ".join(str(p or "").split()) for p in parts)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def _path(kind: str, k: str) -> Path:
    return folder() / kind / f"{k}.json"


def get(kind: str, k: str) -> Any:
    path = _path(kind, k)
    if not path.exists():
        raise ReplayMiss(f"no recorded {kind} answer for this prompt ({k})")
    return json.loads(path.read_text(encoding="utf-8"))["answer"]


def put(kind: str, k: str, answer: Any, prompt: str = "") -> None:
    path = _path(kind, k)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"answer": answer, "prompt": str(prompt)[:2000]}, ensure_ascii=False, default=str),
                        encoding="utf-8")
    except OSError:
        pass


def wrap(kind: str, k: str, call, prompt: str = "") -> Any:
    """Replay -> stored answer; record -> call and store; otherwise just call."""
    m = mode()
    if m == "replay":
        return get(kind, k)
    if m == "mixed":   # v13.54: the store first, live (and recorded) only for a prompt it does not have
        try:
            return get(kind, k)
        except ReplayMiss:
            pass
    answer = call()
    if m in {"record", "mixed"}:
        put(kind, k, answer, prompt)
    return answer


def recorded(kind: str, k: str) -> bool:
    return _path(kind, k).exists()
