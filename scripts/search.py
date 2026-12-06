#!/usr/bin/env python3
"""Step 1: run keyword searches on CourtListener and collect candidate opinions.

Resumable: each query's cursor is saved in data/search_state.json, every page
is cached, and candidates are merged into data/candidates.json keyed by
cluster_id (one cluster = one decision; it can hold several opinions).

Examples:
  python -m scripts.search --dry-run                 # show queries, spend nothing
  python -m scripts.search --counts-only             # 1 request per query: hit counts
  python -m scripts.search --groups pgs,cybercheck   # run selected groups
  python -m scripts.search --max-pages 5             # cap pages per query this run
"""
from __future__ import annotations

import argparse
import re

from src.common import (CANDIDATES_FILE, DATE_END, DATE_START, SEARCH_STATE_FILE,
                    SITE_BASE, BudgetExhausted, CourtListener, read_json,
                    write_json)
from src.queries import QUERY_GROUPS, build_queries

# Captions that suggest a criminal prosecution (used for fetch priority only).
CRIMINAL_CAPTION = re.compile(
    r"^(state|people|commonwealth|united states|government|territory|city)\b.*\bv\.?\s"
    r"|\bv\.?\s+(state|people|commonwealth|united states|the state|the people)\b"
    r"|^in re .*\b(juvenile|j\.|minor)\b",
    re.I,
)
HABEAS_CAPTION = re.compile(r"\bv\.?\s+.*\b(warden|superintendent|director|secretary|sheriff)\b", re.I)
ADMISSIBILITY_SNIPPET = re.compile(
    r"daubert|frye|rule 702|admissib|general acceptance|in limine|expert", re.I)


def strip_marks(s: str) -> str:
    return re.sub(r"</?mark>", "", s or "")


def priority(c: dict) -> int:
    """Heuristic fetch priority. Higher = fetch sooner."""
    score = 0
    core = [g for g in c["matched_groups"] if QUERY_GROUPS.get(g, {}).get("tier") == "core"]
    if core:
        score += 3
    # Only core groups earn the multi-group bonus: the broad extended groups
    # (generic_ai, cell_site, voice_gait_alpr) co-occur with noise.
    score += min(len(core), 3)
    name = c.get("caseName") or ""
    if CRIMINAL_CAPTION.search(name):
        score += 3
    if HABEAS_CAPTION.search(name):
        score -= 1
    snippets = " ".join(c.get("snippets", []))
    if ADMISSIBILITY_SNIPPET.search(snippets):
        score += 2
    return score


def merge_result(cands: dict, r: dict, qid: str, group: str) -> None:
    cid = str(r["cluster_id"])
    c = cands.get(cid)
    if c is None:
        c = {
            "cluster_id": r["cluster_id"],
            "caseName": r.get("caseName"),
            "caseNameFull": r.get("caseNameFull"),
            "court": r.get("court"),
            "court_id": r.get("court_id"),
            "court_citation_string": r.get("court_citation_string"),
            "court_jurisdiction": r.get("court_jurisdiction"),
            "dateFiled": r.get("dateFiled"),
            "docketNumber": r.get("docketNumber"),
            "docket_id": r.get("docket_id"),
            "citation": r.get("citation") or [],
            "neutralCite": r.get("neutralCite"),
            "status": r.get("status"),
            "judge": r.get("judge"),
            "posture": r.get("posture"),
            "suitNature": r.get("suitNature"),
            "citeCount": r.get("citeCount"),
            "url": SITE_BASE + (r.get("absolute_url") or ""),
            "opinions": [],
            "matched_queries": [],
            "matched_groups": [],
            "snippets": [],
        }
        cands[cid] = c
    known = {o["id"] for o in c["opinions"]}
    for o in r.get("opinions", []):
        if o.get("id") not in known:
            c["opinions"].append({"id": o.get("id"), "type": o.get("type"),
                                  "author_id": o.get("author_id")})
        snip = strip_marks(o.get("snippet", "")).strip()
        if snip and snip not in c["snippets"] and len(c["snippets"]) < 8:
            c["snippets"].append(snip)
    if qid not in c["matched_queries"]:
        c["matched_queries"].append(qid)
    if group not in c["matched_groups"]:
        c["matched_groups"].append(group)
    c["priority"] = priority(c)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--groups", help="comma-separated group ids (default: all). "
                    f"Available: {','.join(QUERY_GROUPS)}")
    ap.add_argument("--start", default=DATE_START)
    ap.add_argument("--end", default=DATE_END)
    ap.add_argument("--max-pages", type=int, default=1000, help="max pages per query this run")
    ap.add_argument("--published-only", action="store_true",
                    help="exclude unpublished/non-precedential opinions (included by default)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--counts-only", action="store_true",
                    help="fetch only the first page of each query and report hit counts")
    ap.add_argument("--restart", action="store_true", help="ignore saved cursors and start queries over")
    ap.add_argument("--reprioritize", action="store_true",
                    help="recompute fetch priority for existing candidates (free) and exit")
    args = ap.parse_args()

    if args.reprioritize:
        cands = read_json(CANDIDATES_FILE, {})
        for c in cands.values():
            c["priority"] = priority(c)
        write_json(CANDIDATES_FILE, cands)
        dist = {}
        for c in cands.values():
            dist[c["priority"]] = dist.get(c["priority"], 0) + 1
        print(f"Re-scored {len(cands)} candidates. Priority distribution: {dict(sorted(dist.items(), reverse=True))}")
        return

    groups = args.groups.split(",") if args.groups else None
    queries = build_queries(groups, args.start, args.end)
    if args.dry_run:
        for q in queries:
            print(f"[{q['qid']}] {q['q']}\n")
        print(f"{len(queries)} queries. Each results page (~20 hits) costs 1 request.")
        return

    cl = CourtListener()
    state = {} if args.restart else read_json(SEARCH_STATE_FILE, {})
    cands = read_json(CANDIDATES_FILE, {})
    print(f"Budget before: {cl.budget()}")

    try:
        for q in queries:
            st = state.get(q["qid"], {})
            if st.get("q") != q["q"]:
                st = {"q": q["q"], "next": None, "done": False, "pages": 0, "count": None}
            if st["done"] and not args.counts_only:
                print(f"[{q['qid']}] done ({st['pages']} pages, count={st['count']})")
                continue

            pages_this_run = 0
            # Counts-only always reads page 1 (cached after the first time).
            url = None if args.counts_only else st["next"]
            while pages_this_run < args.max_pages:
                first_page = url is None
                if url:
                    body = cl.get(url)
                else:
                    params = {"type": "o", "q": q["q"], "highlight": "on", "order_by": "score desc"}
                    if not args.published_only:
                        params.update({"stat_Published": "on", "stat_Unpublished": "on"})
                    body = cl.get("search/", params)
                st["count"] = body.get("count")
                results = body.get("results", [])
                for r in results:
                    merge_result(cands, r, q["qid"], q["group"])
                pages_this_run += 1
                url = body.get("next")
                # Don't rewind a cursor that is already past page 1.
                if not (first_page and st["pages"] >= 1):
                    st["pages"] += 1
                    st["next"] = url
                    st["done"] = url is None
                state[q["qid"]] = st
                write_json(SEARCH_STATE_FILE, state)
                write_json(CANDIDATES_FILE, cands)
                print(f"[{q['qid']}] page {st['pages']}: +{len(results)} hits "
                      f"(total count={st['count']}, candidates={len(cands)})", flush=True)
                if args.counts_only or url is None:
                    break
    except BudgetExhausted as e:
        print(f"\nSTOPPED: {e}")

    print(f"\nCandidates: {len(cands)} clusters. Requests this run: {cl.requests_made} "
          f"(cache hits {cl.cache_hits}). Budget now: {cl.budget()}")
    if args.counts_only:
        print("\nHit counts per query:")
        for q in queries:
            print(f"  {q['qid']:<16} {state.get(q['qid'], {}).get('count')}")


if __name__ == "__main__":
    main()
