"""Reasoning moves learned from expert points the app missed (v13.35, 6 Dec 2026).

Why
---
The owner's goal: not to copy expert insights, but to build the mechanism that produced them, so the app gets
closer to expert level on each NEW topic. Research report of 6 Dec:
* AnalysisBank (Yang, Ma, Koa, Kan, EMNLP 2026): a library of moves stored as TRIGGER (a signal in the input)
  -> MOVE (the analytical step) -> EXAMPLE, retrieved by the signal and EXECUTED one move per call, raised the
  share of novel, data-grounded insight 1.7-3.7x. Workflow-level memory (Agent Workflow Memory, Buffer of
  Thoughts) did not give that gain for analysis: what transfers is the single move, not a whole recipe.
* A move learned from one topic must be stripped of that topic's names, numbers and dates, or the "learning" is
  the answer leaking into the next run. Moves are learned on DEVELOPMENT topics only and are scored on held-out
  topics (tools/nugget_score.py), so a gain there cannot come from leaked answers.

How
---
tools/learn_moves.py proposes one move per missed vital expert point whose cause the owner marked "missing
reasoning step"; the leak guard here rejects any move that contains a name, number, date or quoted phrase from
its tuning topic; the owner approves each move. Approved moves live in data/learned_moves.jsonl. When a story's
text matches a move's trigger words (and its story type), the move competes for a slot with the built-in moves
of services/analytic_moves.py and is executed in its own call like them. At most MAX_PER_STORY learned moves per
story, so the number of calls does not grow. Off with EVENT_INTELLIGENCE_LEARNED_MOVES=0.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
STORY_TYPES = ("legal", "deal", "policy", "market", "any")
PREFIX = "learned:"
_WORD = re.compile(r"[a-z][a-z\-]{2,}")
_NUMBER = re.compile(r"\d[\d,.]*")
_CAPS = re.compile(r"\b([A-Z][a-zA-Z&'\.]+(?:\s+[A-Z][a-zA-Z&'\.]+)*)")
# capitalised words that are generic legal or analytic vocabulary, not a topic's names
GENERIC = {
    "the", "a", "an", "if", "when", "where", "who", "what", "which", "then", "so", "and", "or", "for", "in", "on",
    "state", "states", "court", "courts", "attorney general", "attorneys general", "judge", "congress", "agency",
    "regulator", "section", "first amendment", "supreme court", "appeals court", "federal", "plaintiff",
    "defendant", "company", "companies", "move", "trigger", "example", "story", "reader", "use", "ask", "find",
    "check", "compare", "name", "list", "read", "say", "identify", "explain", "take", "follow", "look", "note",
    "trigger words", "do", "does", "is", "are", "this", "that", "each", "every", "any", "one", "two", "x", "y", "z",
    "party", "parties", "ruling", "order", "statute", "law", "rule", "filing", "complaint", "petition", "motion",
    "settlement", "injunction", "ceo", "ai", "us", "u.s.", "eu",
}


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_LEARNED_MOVES", "1").strip().casefold() not in {"0", "false", "no"}


def path() -> Path:
    return Path(os.getenv("EVENT_INTELLIGENCE_LEARNED_MOVES_FILE") or ROOT / "data" / "learned_moves.jsonl")


def max_per_story() -> int:
    try:
        return max(0, min(4, int(os.getenv("EVENT_INTELLIGENCE_LEARNED_MOVES_PER_STORY", "1"))))
    except ValueError:
        return 1


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


# ---------------------------------------------------------------- leak guard
def topic_terms(texts: Iterable[str]) -> set[str]:
    """Names and numbers of a tuning topic (its story, expert pieces, points and the app's own text). A capitalised
    word that only starts a sentence counts as a name unless it also appears in lower case somewhere ("Only",
    "Count" are ordinary words; "Florida" is never written in lower case)."""
    texts = [_clean(t) for t in texts]
    names: set[str] = set()
    starts: set[str] = set()
    for text in texts:
        for sentence in re.split(r"(?<=[.!?;:])\s+|\n+", text):
            tokens = re.findall(r"[A-Za-z][A-Za-z&\.\-']*", sentence)
            for i, token in enumerate(tokens):
                word = re.sub(r"'s$", "", token).strip(".'").casefold()
                if len(word) <= 2 and not token.isupper() or word in GENERIC:
                    continue
                if token[0].isupper():
                    (starts if i == 0 and not token.isupper() else names).add(word)
    lower = {w for text in texts for w in re.findall(r"\b[a-z][a-z\-']+", text)}
    terms = names | {w for w in starts if w not in lower}
    for text in texts:
        for number in _NUMBER.findall(text):
            digits = re.sub(r"\D", "", number)
            if len(digits) >= 2:
                terms.add(digits)
    return terms


def leak_problems(move: Mapping[str, Any], terms: set[str]) -> list[str]:
    """Why a proposed move would leak its tuning topic (empty = clean). Checked by code, not by a model."""
    text = " ".join(_clean(move.get(k)) for k in ("trigger", "move", "example", "name"))
    problems = []
    low = text.casefold()
    hits = sorted(t for t in terms if not t.isdigit() and re.search(r"(?<![a-z])" + re.escape(t) + r"(?![a-z])", low))
    if hits:
        problems.append("topic_name:" + ",".join(hits[:5]))
    numbers = [re.sub(r"\D", "", n) for n in _NUMBER.findall(text)]
    if any(len(n) >= 2 for n in numbers):
        problems.append("number_or_date")
    if re.search(r"[\"“][^\"”]{12,}[\"”]", text):
        problems.append("quoted_phrase")
    if not _clean(move.get("trigger")) or not _clean(move.get("move")):
        problems.append("incomplete")
    if _clean(move.get("story_type")) not in STORY_TYPES:
        problems.append("story_type")
    return problems


# ---------------------------------------------------------------- library
def load(approved_only: bool = True, file: Path | None = None) -> list[dict[str, Any]]:
    file = file or path()
    if not file.exists():
        return []
    out = []
    for line in file.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and (row.get("approved") or not approved_only) and not row.get("retired"):
            out.append(row)
    return out


def append(move: Mapping[str, Any], file: Path | None = None) -> None:
    file = file or path()
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(dict(move), ensure_ascii=False) + "\n")


def trigger_words(move: Mapping[str, Any]) -> list[str]:
    raw = move.get("trigger_words") or re.split(r"[,;/]| or ", _clean(move.get("trigger")))
    return [w for w in (_clean(x).casefold() for x in raw) if len(w) > 2][:12]


def strength(move: Mapping[str, Any], text: str, story_type: str) -> float:
    """0 when the story does not match the move's type or fewer than two of its trigger words (one if it has one)."""
    kind = _clean(move.get("story_type")) or "any"
    if kind != "any" and kind != story_type:
        return 0.0
    words = trigger_words(move)
    low = text.casefold()
    hits = sum(1 for w in words if w in low)
    if not words or hits < min(2, len(words)):
        return 0.0
    return min(3.5, 2.5 + 0.25 * (hits - 1))


def name(move: Mapping[str, Any]) -> str:
    return PREFIX + _clean(move.get("move_id"))


def by_name(key: str) -> Mapping[str, Any] | None:
    if not key.startswith(PREFIX):
        return None
    wanted = key[len(PREFIX):]
    for move in load():
        if _clean(move.get("move_id")) == wanted:
            return move
    return None


def matches(text: str, story_type: str, moves: Sequence[Mapping[str, Any]] | None = None) -> dict[str, float]:
    """Learned move name -> strength, at most max_per_story() of them, strongest first."""
    if not on():
        return {}
    scored = [(name(m), strength(m, text, story_type)) for m in (moves if moves is not None else load())]
    scored = sorted([s for s in scored if s[1] > 0], key=lambda s: -s[1])[: max_per_story()]
    return dict(scored)


def instruction(move: Mapping[str, Any]) -> dict[str, str]:
    example = _clean(move.get("example"))
    return {"source": "learned from a missed expert point (" + _clean(move.get("learned_from_cause") or "missing step")
                      + "; approved by the owner)",
            "instruction": _clean(move.get("move")) + (f" Pattern (from another story, names removed): {example}"
                                                         if example else "")}
