#!/usr/bin/env python3
"""Step 2: download full opinion text for candidates, highest priority first.

Writes one file per decision: data/opinions/<cluster_id>.json, holding search
metadata, each opinion's text, and the local keyword hits (technology mentions
plus surrounding passages) used for the free pre-filter in step 3.

Costs 1 CourtListener request per opinion. By default only the main opinion
(lead/combined/majority) is fetched; --all-opinions adds concurrences and
dissents.

Examples:
  python -m scripts.fetch --list                 # preview the queue, spend nothing
  python -m scripts.fetch --limit 40             # fetch the top 40
  python -m scripts.fetch --min-priority 6       # only high-priority candidates
"""
from __future__ import annotations

import argparse
import re
import time

from src.common import (CANDIDATES_FILE, EXTRACTIONS_DIR, OPINIONS_DIR,
                    BudgetExhausted, CourtListener, best_text, core_groups,
                    opinion_kind, read_json, write_json)
from src.queries import QUERY_GROUPS

OPINION_FIELDS = ",".join([
    "id", "type", "author_str", "per_curiam", "joined_by_str", "download_url",
    "plain_text", "html_with_citations", "html", "html_lawbox", "html_columbia",
    "html_anon_2020", "xml_harvard", "extracted_by_ocr", "local_path", "cluster",
])

TECH_REGEX = {gid: re.compile(g["regex"], re.I) for gid, g in QUERY_GROUPS.items()}


def keyword_hits(text: str, window: int = 700, max_passages: int = 12) -> dict:
    counts, spans = {}, []
    for gid, rx in TECH_REGEX.items():
        ms = list(rx.finditer(text))
        if ms:
            counts[gid] = len(ms)
            spans += [(m.start(), m.end()) for m in ms]
    spans.sort()
    passages, last_end = [], -1
    for s, e in spans:
        if s < last_end:
            continue
        a, b = max(0, s - window), min(len(text), e + window)
        passages.append(text[a:b])
        last_end = b
        if len(passages) >= max_passages:
            break
    return {"counts": counts, "passages": passages}


def queue(cands: dict, all_opinions: bool, min_priority: int) -> list[tuple[dict, list[dict]]]:
    out = []
    core = core_groups()
    # Core-technology candidates first, then by priority score.
    for c in sorted(cands.values(), key=lambda c: (not (set(c["matched_groups"]) & core),
                                                   -c.get("priority", 0), -(c.get("citeCount") or 0),
                                                   c.get("dateFiled") or "")):
        if c.get("priority", 0) < min_priority:
            continue
        ops = c["opinions"]
        if not all_opinions:
            main = [o for o in ops if opinion_kind(o.get("type")) == "main"]
            ops = main or ops[:1]
        path = OPINIONS_DIR / f"{c['cluster_id']}.json"
        # An opinion fetched with no text is retried, but only while the decision
        # has no text at all (fallback.py may have recovered it from another record).
        prev = read_json(path, {})
        got = prev.get("opinions", [])
        has_text = sum(len(o.get("text") or "") for o in got) >= 200
        if not has_text and time.time() - prev.get("no_text_checked", 0) < 7 * 86400:
            continue  # already tried this week; fallback.py handles it
        have = {o["id"] for o in got if o.get("text") or has_text}
        todo = [o for o in ops if o["id"] not in have]
        if todo:
            out.append((c, todo))
    return out


def rescan() -> None:
    """Recompute keyword hits after a regex change. Decisions auto-skipped as
    'skipped_no_term' that now have hits are released back to the coding queue."""
    changed = released = 0
    for p in sorted(OPINIONS_DIR.glob("*.json")):
        rec = read_json(p, {})
        full = "\n\n".join(op.get("text") or "" for op in rec.get("opinions", []))
        kh = keyword_hits(full)
        if kh["counts"] != rec.get("keyword_hits", {}).get("counts"):
            changed += 1
            print(f"  {p.stem:>10}  {rec.get('keyword_hits', {}).get('counts')} -> {kh['counts']}")
        rec["keyword_hits"], rec["n_chars"] = kh, len(full)
        write_json(p, rec)
        ex = EXTRACTIONS_DIR / p.name
        if kh["counts"] and read_json(ex, {}).get("status") == "skipped_no_term":
            ex.unlink()
            released += 1
            print(f"  {p.stem:>10}  released from skipped_no_term")
    print(f"Rescanned. {changed} records changed, {released} released for coding.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=None, help="max decisions to fetch this run")
    ap.add_argument("--min-priority", type=int, default=0)
    ap.add_argument("--all-opinions", action="store_true", help="also fetch concurrences/dissents")
    ap.add_argument("--list", action="store_true", help="print the queue and exit")
    ap.add_argument("--rescan", action="store_true",
                    help="recompute keyword hits for downloaded opinions with the current regexes (free)")
    args = ap.parse_args()

    if args.rescan:
        rescan()
        return

    cands = read_json(CANDIDATES_FILE, {})
    if not cands:
        raise SystemExit("No candidates yet. Run python -m scripts.search first.")
    q = queue(cands, args.all_opinions, args.min_priority)
    n_req = sum(len(t) for _, t in q)
    print(f"Queue: {len(q)} decisions, {n_req} opinion requests needed.")

    if args.list:
        for c, todo in q[: args.limit or 50]:
            print(f"  p={c['priority']:>2}  {c.get('dateFiled')}  {c.get('court_id'):<10} "
                  f"{(c.get('caseName') or '')[:60]:<60} groups={','.join(c['matched_groups'])}")
        return

    cl = CourtListener()
    print(f"Budget before: {cl.budget()}")
    done = 0
    try:
        for c, todo in q[: args.limit] if args.limit else q:
            path = OPINIONS_DIR / f"{c['cluster_id']}.json"
            rec = read_json(path, None) or {"meta": c, "opinions": []}
            rec["meta"] = c
            for o in todo:
                params = {"fields": OPINION_FIELDS}
                body = cl.get(f"opinions/{o['id']}/", params)
                text, src = best_text(body)
                if not text:
                    # Don't cache an empty record: CourtListener may add the text later.
                    cl.uncache(f"opinions/{o['id']}/", params)
                rec["opinions"] = [op for op in rec["opinions"] if op["id"] != body.get("id", o["id"])]
                rec["opinions"].append({
                    "id": body.get("id", o["id"]),
                    "type": body.get("type") or o.get("type"),
                    "kind": opinion_kind(body.get("type") or o.get("type")),
                    "author_str": body.get("author_str"),
                    "per_curiam": body.get("per_curiam"),
                    "joined_by_str": body.get("joined_by_str"),
                    "download_url": body.get("download_url"),
                    "extracted_by_ocr": body.get("extracted_by_ocr"),
                    "local_path": body.get("local_path"),
                    "text_source": src,
                    "text": text,
                })
            if sum(len(op["text"] or "") for op in rec["opinions"]) < 200:
                # Empty record: the cluster often holds an older opinion record with text.
                from scripts.fallback import try_cluster
                if not try_cluster(cl, rec):
                    rec["no_text_checked"] = time.time()
                    print(f"  [no text] {c['cluster_id']}: run python -m scripts.fallback for other sources", flush=True)
            full = "\n\n".join(op["text"] for op in rec["opinions"])
            rec["n_chars"] = len(full)
            rec["keyword_hits"] = keyword_hits(full)
            write_json(path, rec)
            done += 1
            kh = rec["keyword_hits"]["counts"]
            print(f"  [{done}] {c['cluster_id']} {(c.get('caseName') or '')[:55]:<55} "
                  f"{rec['n_chars']:>7} chars  hits={kh or 'NONE'}", flush=True)
    except BudgetExhausted as e:
        print(f"\nSTOPPED: {e}")
    print(f"\nFetched {done} decisions. Requests: {cl.requests_made} (cache hits {cl.cache_hits}). "
          f"Budget now: {cl.budget()}")


if __name__ == "__main__":
    main()
