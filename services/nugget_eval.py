"""Scoring the app against expert points on held-out topics (v13.35, 6 Dec 2026). Used by tools/nugget_score.py.

A TOPIC is one story the experts wrote about, kept in data/topics/<topic_id>.json:
    {"topic_id": "...", "split": "dev" | "heldout", "as_of": "YYYY-MM-DD", "story": "...", "run_id": "RUN-...",
     "expert_pieces": [{"url": "", "title": "", "publisher": "", "date": "", "text_file": ""}],
     "nuggets": [{"nugget_id": "N1", "text": "", "vital": true, "from": "url", "approved": true}]}
A NUGGET is one atomic point an expert made, approved by the owner; VITAL marks the points a paying reader
would most want. Only DEV topics may be used to learn moves (tools/learn_moves.py); HELD-OUT topics only score.

Research report of 6 Dec: about 6 development topics and 10-12 held-out topics; vital-nugget recall pooled over
held-out topics with an interval, and per topic only the direction of change in a sign test (for example better
on 10 of 12); each run blind (services/blind_mode.py) with the topic's as-of date. Whether the app's text
contains a point is a yes/no-style check, so it may go to the outside judge (never Gemini judging Gemini); the
judge must quote the app's words, and a quote not found in the app's text counts as not covered.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
TOPICS = ROOT / "data" / "topics"
SUPPORT = {"full": 1.0, "partial": 0.5, "none": 0.0}
ACTIVE_HELDOUT = 6   # below this many scored held-out topics the pooled number is shown but flagged


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def load_topic(topic_id: str, folder: Path | None = None) -> dict[str, Any]:
    return json.loads(((folder or TOPICS) / f"{topic_id}.json").read_text(encoding="utf-8"))


def save_topic(topic: Mapping[str, Any], folder: Path | None = None) -> Path:
    folder = folder or TOPICS
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{topic['topic_id']}.json"
    path.write_text(json.dumps(topic, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def all_topics(folder: Path | None = None) -> list[dict[str, Any]]:
    folder = folder or TOPICS
    out = []
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        try:
            out.append(json.loads(path.read_text(encoding="utf-8")))
        except ValueError:
            continue
    return out


def approved_nuggets(topic: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [n for n in topic.get("nuggets") or [] if isinstance(n, Mapping) and n.get("approved") and _clean(n.get("text"))]


def draft_prompt(piece_text: str, story: str) -> str:
    return ("Below is an expert analysis of this story: " + _clean(story)[:300] + "\nList its distinct ANALYTICAL "
            "points as atomic claims (one point each, 8-30 words, plain words) - the conclusions and mechanisms the "
            "expert adds, not background facts every news report states. Mark vital=true for the 1-4 points a "
            "decision-maker would most pay for. 3 to 8 points.\n"
            'Return JSON {"nuggets":[{"text":"","vital":true}]}.\n\nEXPERT TEXT:\n' + str(piece_text or "")[:12000])


def support_prompt(nugget: str, app_text: str) -> str:
    return ("POINT made by an expert: " + _clean(nugget) + "\n\nTEXT written by an analysis app:\n" + str(app_text)[:9000]
            + "\n\nDoes the TEXT make the same POINT (same claim or mechanism, any wording)? full = it makes the point; "
              "partial = it makes part of it or a weaker version; none = it does not. Quote the words of the TEXT "
              "that make it (empty for none).\n"
              'Return JSON {"support":"full|partial|none","quote":""}.')


def parse_support(answer: Any, app_text: str) -> tuple[float, str]:
    """(1, 0.5 or 0, quote). A claimed match whose quote is not in the app's text counts as 0."""
    text = answer if isinstance(answer, str) else json.dumps(answer)
    match = re.search(r"\{.*\}", text or "", re.S)
    try:
        data = json.loads(match.group(0) if match else text)
    except (ValueError, TypeError):
        return 0.0, ""
    level = SUPPORT.get(_clean(data.get("support")).casefold(), 0.0)
    quote = _clean(data.get("quote"))
    if level > 0:
        squash = lambda s: re.sub(r"[^a-z0-9 ]", "", _clean(s).casefold())
        if len(quote) < 8 or squash(quote)[:120] not in squash(app_text):
            return 0.0, quote
    return level, quote


def app_text_from_stage(rows: Iterable[Mapping[str, Any]], topic_id: str, version: str) -> str:
    """Everything the app wrote for one topic and version in the stage test (winners with write-up and card)."""
    parts = []
    for row in rows:
        if _clean(row.get("topic")) != topic_id or (version and _clean(row.get("version")) != version):
            continue
        cand = row.get("candidate") or {}
        for key in ("insight", "text", "analysis", "forecast_card_text"):
            if _clean(cand.get(key)):
                parts.append(_clean(cand.get(key)))
    return "\n\n".join(dict.fromkeys(parts))


def report(scores: Sequence[Mapping[str, Any]], topics: Sequence[Mapping[str, Any]], versions: Sequence[str]) -> dict[str, Any]:
    """Pooled vital recall per version on held-out (and dev) topics, and a per-topic sign test between versions."""
    from services import eval_stats
    # v13.39: a held-out topic whose expert piece shaped a built-in move is scored with the dev topics
    # v13.41.2: also when the topic is one the gap-probe examples were written from (services/gap_probes.py)
    try:
        from services.gap_probes import example_topic
    except Exception:
        example_topic = lambda text: ""
    split = {t["topic_id"]: ("dev" if t.get("contaminated") or example_topic(
        " ".join(str(t.get(k) or "") for k in ("story", "title", "topic_id"))) else t.get("split", "dev")) for t in topics}
    out: dict[str, Any] = {"versions": {}}
    per_topic: dict[str, dict[str, float]] = {}
    for version in versions:
        by_split: dict[str, dict[str, list[float]]] = {"heldout": {}, "dev": {}}
        for row in scores:
            if row.get("version") != version or str(row.get("vital")) not in {"1", "True", "true"}:
                continue
            topic = row["topic_id"]
            by_split.setdefault(split.get(topic, "dev"), {}).setdefault(topic, []).append(float(row["support"]))
        entry = {}
        for name, topics_scores in by_split.items():
            entry[name] = {"topics": len(topics_scores), "vital_nuggets": sum(len(v) for v in topics_scores.values()),
                           "pooled_vital_recall": eval_stats.pooled_recall(topics_scores),
                           "interval_95": eval_stats.bootstrap_interval(topics_scores),
                           "topics_at_80_percent": sum(1 for v in topics_scores.values() if v and sum(v) / len(v) >= 0.8)}
        out["versions"][version] = entry
        per_topic[version] = {t: sum(v) / len(v) for t, v in by_split["heldout"].items() if v}
    if len(versions) >= 2:
        old, new = per_topic[versions[0]], per_topic[versions[1]]
        both = sorted(set(old) & set(new))
        wins = sum(1 for t in both if new[t] > old[t])
        losses = sum(1 for t in both if new[t] < old[t])
        out["comparison"] = {"from": versions[0], "to": versions[1], "heldout_topics_both": len(both), "better": wins,
                             "worse": losses, "same": len(both) - wins - losses,
                             "sign_test_p": eval_stats.sign_test(wins, losses),
                             "active": len(both) >= ACTIVE_HELDOUT}
    return out
