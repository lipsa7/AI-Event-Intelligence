"""One reasoning step per clause of the filing: who it binds, who it lets off, what follows (v13.34, 6 Dec 2026).

Why
---
The best expert insight in the comparison of 6 Dec (score 9; Tech Policy Press on Meta's settlement): about
$5 billion of $17 billion depends on rivals signing equivalent terms - a mechanism found by asking of ONE clause
who it binds, who escapes it and what then follows for named third parties. v13.33 extracts the clauses but no
step reasoned about their consequences. AnalysisBank (EMNLP 2026): a move must be EXECUTED against the input's
signal in its own call, not merely supplied as context (skipping execution cost 4.6 points of insight rate).

How
---
The filing items most likely to carry consequences (requested orders, conditions and figures, court rulings;
at most MAX_CLAUSES) each get one model call that returns: who the clause binds, who it does not reach, the
consequence for a named party outside the case, and what would have to happen for it to bite. The findings are
the model's ANALYSIS: they go to the writer as a "WORKED FINDINGS" block that cites the filing id each rests on,
never into the evidence (so no check can treat them as support). Off with EVENT_INTELLIGENCE_CLAUSE_FINDINGS=0.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Callable, Mapping, Sequence

VERSION = "clause-findings-v1"
MAX_CLAUSES = 4
_ORDER = {"order_requested": 0, "fact": 1, "ruling": 2, "deadline": 3}
# v13.39.1 (research report of 7 Dec: "one reasoning step per clause ... as-is" for every type - per price or term
# line for launches, per note for earnings): items of each type's primary document, most consequential first
_PRIMARY_ORDER = {"obligation": 0, "condition": 0, "remedy": 0, "commitment": 0, "control": 1, "term": 1,
                  "guarantee": 1, "unchanged": 1, "suspension": 2, "threshold": 2, "concentration": 2, "price": 2,
                  "authority": 3, "entity": 3, "definition": 3, "cost": 3, "exception": 4, "dependency": 4,
                  "limitation": 4, "date": 5, "review_step": 5, "risk": 5, "number": 5, "benchmark": 6}
# v13.37: the answer's shape, enforced by Gemini (services/gemini_llm_service.py response_schema)
SCHEMA = {"type": "object", "properties": {k: {"type": "string"} for k in
                                           ("binds", "does_not_reach", "consequence", "named_party", "condition")}
          | {"obvious": {"type": "boolean"}},
          "required": ["binds", "does_not_reach", "consequence", "named_party", "condition", "obvious"]}


def on() -> bool:
    return os.getenv("EVENT_INTELLIGENCE_CLAUSE_FINDINGS", "1").strip() not in {"0", "false", "no"}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _parse(answer: Any) -> Mapping[str, Any]:
    if isinstance(answer, Mapping):
        return answer
    text = str(answer or "").strip()
    match = re.search(r"\{.*\}", text, re.S)
    return json.loads(match.group(0) if match else text)


def _kind_rank(record: Mapping[str, Any]) -> int | None:
    filing = _clean((record.get("filing_item") or {}).get("kind"))
    if filing in _ORDER:
        return _ORDER[filing]
    primary = _clean((record.get("primary_item") or {}).get("kind"))
    return _PRIMARY_ORDER.get(primary) if primary else None


def pick(filing_records: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Court-filing clauses, and (v13.39.1) items of a story type's primary document."""
    rows = [r for r in filing_records if isinstance(r, Mapping) and _kind_rank(r) is not None]
    rows.sort(key=lambda r: _kind_rank(r))
    return rows[:MAX_CLAUSES]


def prompt(record: Mapping[str, Any], labels: Sequence[str], context_lines: Sequence[str] = ()) -> str:
    kind = "a court filing" if record.get("filing_item") else "the story's primary document (rule, notice, filing or card)"
    return ("Reason about ONE clause of " + kind + ", as an analyst who reads documents rather than headlines.\n"
            "Story: " + " | ".join(_clean(l)[:160] for l in list(labels)[:2])
            + "\nCLAUSE [" + _clean(record.get("evidence_id")) + "]: " + _clean(record.get("text"))[:900]
            + ("\nOTHER RECORDS (for names and context):\n" + "\n".join(list(context_lines)[:10]) if context_lines else "")
            + "\n\nAnswer:\n1. binds: exactly who and what this clause would bind if granted or enforced;\n"
              "2. does_not_reach: who or what it leaves out (other companies, products, users, states, time periods);\n"
              "3. consequence: the most important consequence for a NAMED party outside the case (a competitor, a "
              "customer, another state, a partner) - one sentence, mechanism first;\n"
              "4. condition: what would have to happen for it to bite (a ruling, a deadline, someone else's action);\n"
              "5. obvious: true if a reader of the headlines would already see this consequence.\n"
              'Return JSON {"binds":"","does_not_reach":"","consequence":"","named_party":"","condition":"","obvious":false}. '
              "Use only the clause and records; if the clause has no consequence beyond the parties, say so in "
              "consequence and set named_party to \"\".")


def run(filing_records: Sequence[Mapping[str, Any]], labels: Sequence[str], ask: Callable[[str], Any],
        context_lines: Sequence[str] = ()) -> dict[str, Any]:
    """{"findings", "block", "receipt"} - never raises."""
    findings, failed = [], 0
    for record in pick(filing_records):
        try:
            data = _parse(ask(prompt(record, labels, context_lines)))
        except Exception:
            failed += 1
            continue
        finding = {k: _clean(data.get(k))[:300] for k in ("binds", "does_not_reach", "consequence", "named_party", "condition")}
        finding["obvious"] = bool(data.get("obvious"))
        finding["evidence_id"] = _clean(record.get("evidence_id"))
        if finding["consequence"]:
            findings.append(finding)
    # the non-obvious ones with a named party first: they are what the writer should build on
    findings.sort(key=lambda f: (f["obvious"], not f["named_party"]))
    return {"findings": findings, "block": block(findings),
            "receipt": {"version": VERSION, "clauses": len(pick(filing_records)), "findings": len(findings),
                        "non_obvious": sum(1 for f in findings if not f["obvious"]), "failed": failed}}


def block(findings: Sequence[Mapping[str, Any]]) -> str:
    if not findings:
        return ""
    lines = []
    for f in findings:
        lines.append(f"- on [{f['evidence_id']}]: binds {f['binds'] or '?'}; does not reach {f['does_not_reach'] or '?'}; "
                     f"consequence: {f['consequence']}"
                     + (f" (for {f['named_party']})" if f.get("named_party") else "")
                     + (f"; bites only if {f['condition']}" if f.get("condition") else "")
                     + (" [obvious from headlines]" if f.get("obvious") else ""))
    return ("WORKED FINDINGS - one reasoning step per clause of the filing (this is analysis, not evidence: cite the "
            "FILING id it rests on, and check it against the clause):\n" + "\n".join(lines)
            + "\nThe strongest insight usually builds on a finding NOT marked obvious, for a party outside the case.")
