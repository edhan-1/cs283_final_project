#!/usr/bin/env python3
"""Find duplicate decisions: one opinion stored under several CourtListener
clusters (e.g. a consolidated appeal filed under each docket number).

Two downloaded decisions are duplicates when they share a court and filing date
and their texts overlap almost entirely (Jaccard similarity of 8-word shingles
>= 0.85; page headers with different docket numbers don't matter). The lowest
cluster id in a group is the canonical one.

  python -m src.dedupe            # list duplicate groups among downloaded opinions
"""
from __future__ import annotations

import csv
import re
from collections import defaultdict

from src.common import DATA, OPINIONS_DIR, read_json

THRESHOLD = 0.85
K = 8


def shingles(text: str, k: int = K) -> set[int]:
    words = re.findall(r"[a-z]+", text.lower())
    return {hash(" ".join(words[i:i + k])) for i in range(max(len(words) - k + 1, 0))}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def duplicate_map() -> dict[str, str]:
    """{cluster_id: canonical_cluster_id} for every downloaded decision that has a
    duplicate (canonical ids map to themselves). Decisions without duplicates are absent."""
    separate_pairs = set()
    review = DATA / "separate_decisions.csv"
    if review.exists():
        with review.open(newline="", encoding="utf-8") as stream:
            separate_pairs = {frozenset((row["cluster_id"], row["other_cluster_id"]))
                              for row in csv.DictReader(stream)}
    blocks: dict[tuple, list[tuple[str, set]]] = defaultdict(list)
    for p in OPINIONS_DIR.glob("*.json"):
        rec = read_json(p, {})
        text = "\n".join(o.get("text") or "" for o in rec.get("opinions", []))
        if len(text) < 500:
            continue
        m = rec.get("meta", {})
        blocks[(m.get("court_id"), m.get("dateFiled"))].append((p.stem, shingles(text)))

    canon: dict[str, str] = {}
    for docs in blocks.values():
        if len(docs) < 2:
            continue
        docs.sort(key=lambda d: int(d[0]))
        for i, (cid, sh) in enumerate(docs):
            if cid in canon:
                continue
            for cid2, sh2 in docs[i + 1:]:
                if (cid2 not in canon and frozenset((cid, cid2)) not in separate_pairs
                        and jaccard(sh, sh2) >= THRESHOLD):
                    canon.setdefault(cid, cid)
                    canon[cid2] = cid
    review = DATA / "duplicate_decisions.csv"
    if review.exists():
        with review.open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                cid, canonical = row["cluster_id"], row["canonical_cluster_id"]
                canon[canonical] = canonical
                canon[cid] = canonical
    return canon


if __name__ == "__main__":
    groups = defaultdict(list)
    for cid, c in duplicate_map().items():
        groups[c].append(cid)
    if not groups:
        print("No duplicates among downloaded opinions.")
    for c, members in groups.items():
        names = [read_json(OPINIONS_DIR / f"{m}.json", {}).get("meta", {}).get("caseName", "") for m in sorted(members)]
        print(f"canonical {c}: " + ", ".join(f"{m} ({n})" for m, n in zip(sorted(members), names)))
