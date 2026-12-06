#!/usr/bin/env python3
"""Show pipeline progress and the CourtListener request budget. Costs nothing."""
import collections
import os

from src.common import (CANDIDATES_FILE, EXTRACTIONS_DIR, OPINIONS_DIR, REQUEST_LOG_FILE,
                    SEARCH_STATE_FILE, MAX_PER_DAY, MAX_PER_HOUR, read_json)
import time

log = [t for t in read_json(REQUEST_LOG_FILE, []) if time.time() - t < 86400]
print(f"CourtListener requests: last hour {sum(time.time()-t < 3600 for t in log)}/{MAX_PER_HOUR}, "
      f"last 24h {len(log)}/{MAX_PER_DAY}")

state = read_json(SEARCH_STATE_FILE, {})
print(f"\nSearch: {sum(s['done'] for s in state.values())}/{len(state)} queries finished")
for qid, s in state.items():
    print(f"  {qid:<16} pages={s['pages']:<4} count={s['count']}  {'done' if s['done'] else 'in progress'}")

cands = read_json(CANDIDATES_FILE, {})
pr = collections.Counter(c.get("priority", 0) for c in cands.values())
print(f"\nCandidates: {len(cands)} decisions; by priority: {dict(sorted(pr.items(), reverse=True))}")
grp = collections.Counter(g for c in cands.values() for g in c["matched_groups"])
print("  by group:", dict(grp))

n_op = len(list(OPINIONS_DIR.glob("*.json"))) if OPINIONS_DIR.exists() else 0
print(f"\nFetched: {n_op} decisions")
st = collections.Counter()
spent = 0.0
scope = collections.Counter()
for p in EXTRACTIONS_DIR.glob("*.json") if EXTRACTIONS_DIR.exists() else []:
    ex = read_json(p, {})
    st[ex.get("status")] += 1
    spent += ex.get("cost_usd") or 0
    if ex.get("status") == "ok":
        scope[ex["extraction"]["scope_category"]] += 1
print(f"Extracted: {dict(st)}  est. spend ${spent:.2f}")
print("  scope:", dict(scope))
