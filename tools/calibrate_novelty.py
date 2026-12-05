"""Set the novelty thresholds for YOUR embedding model by labelling about 30 pairs (v13.32).

    python tools/calibrate_novelty.py label      # show nearest-neighbour pairs from your stage tests; y / n / s / q
    python tools/calibrate_novelty.py fit        # the threshold that best separates your "same point" labels

Research report of 23 Nov 2026, item 4: the 0.80 duplicate line comes from Si et al. (ICLR 2025), who set it
"based on manual inspection" on a different encoder (all-MiniLM-L6-v2), so it does not transfer to
nomic-embed-text. Repeat their procedure: label about 30 nearest-neighbour pairs as the same point or not and
pick the threshold. Pairs are read from data/stage_candidates.jsonl (written by try_variants.py: each winner's
nearest existing statements and their similarity), so no model is called. Labels go to
data/novelty_labels.csv; `fit` prints the lines to put in .env (EVENT_INTELLIGENCE_NOVELTY_REVISE_AT /
EVENT_INTELLIGENCE_NOVELTY_BLOCK_AT). Nothing else is written.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "data" / "stage_candidates.jsonl"
LABELS = ROOT / "data" / "novelty_labels.csv"
WANTED = 30


def pairs() -> list[dict]:
    if not CANDIDATES.exists():
        return []
    out, seen = [], set()
    for line in CANDIDATES.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        cand = row.get("candidate") or {}
        text = " ".join(str(cand.get("insight") or cand.get("text") or "").split())
        nearest = ((cand.get("metadata") or {}).get("semantic_novelty") or {}).get("nearest") or []
        for near in nearest:
            other = " ".join(str(near.get("text") or "").split())
            key = (text[:120], other[:120])
            if text and other and key not in seen and near.get("similarity") is not None:
                seen.add(key)
                out.append({"candidate": text, "other": other, "kind": near.get("kind", ""),
                            "similarity": float(near["similarity"])})
    return out


def labelled() -> list[dict]:
    if not LABELS.exists():
        return []
    with LABELS.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def label() -> int:
    done = {(r["candidate"][:120], r["other"][:120]) for r in labelled()}
    todo = [p for p in pairs() if (p["candidate"][:120], p["other"][:120]) not in done]
    if not todo:
        print("No unlabelled pairs. Run python try_variants.py first (it saves winners with their nearest statements).")
        return 1
    new = not LABELS.exists()
    with LABELS.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["candidate", "other", "kind", "similarity", "same_point"])
        if new:
            writer.writeheader()
        for n, pair in enumerate(todo, start=1):
            print(f"\n[{n}/{len(todo)}] similarity {pair['similarity']:.3f} ({pair['kind']})")
            print("INSIGHT:", pair["candidate"][:700])
            print("EXISTING:", pair["other"][:700])
            answer = input("Same point (y), different (n), skip (s), quit (q)? ").strip().casefold()[:1]
            if answer == "q":
                break
            if answer in {"y", "n"}:
                writer.writerow(dict(pair, same_point=answer))
    print(f"{len(labelled())} pairs labelled (about {WANTED} wanted). Then: python tools/calibrate_novelty.py fit")
    return 0


def fit() -> int:
    rows = [(float(r["similarity"]), r["same_point"] == "y") for r in labelled()]
    if len(rows) < 10 or not any(y for _, y in rows) or all(y for _, y in rows):
        print(f"Need at least 10 labels with both answers (have {len(rows)}).")
        return 1
    best = max(sorted({s for s, _ in rows}), key=lambda t: (sum((s >= t) == y for s, y in rows), -t))
    accuracy = sum((s >= best) == y for s, y in rows) / len(rows)
    same = sorted(s for s, y in rows if y)
    print(f"{len(rows)} labels. Best single threshold: {best:.3f} (classifies {accuracy:.0%} of your labels).")
    print(f"Lowest similarity you called the same point: {same[0]:.3f}; highest you called different: "
          f"{max((s for s, y in rows if not y), default=0):.3f}.")
    print("Put in .env:")
    print(f"EVENT_INTELLIGENCE_NOVELTY_REVISE_AT={best:.2f}")
    print(f"EVENT_INTELLIGENCE_NOVELTY_BLOCK_AT={min(0.99, max(best + 0.05, same[len(same) // 2])):.2f}")
    if len(rows) < WANTED:
        print(f"(Provisional: {len(rows)} of about {WANTED} labels.)")
    return 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    raise SystemExit(label() if command == "label" else fit() if command == "fit" else (print(__doc__) or 1))
