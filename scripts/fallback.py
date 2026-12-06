#!/usr/bin/env python3
"""Recover text for decisions that CourtListener returned with no opinion text.

Some opinion records have every text field empty (often recently added, OCR-
flagged records). For each such decision this tries, in order, stopping at the
first that yields text:

  1. other opinions in the same cluster      API: 1 request (cluster) + 1 per new opinion
  2. CourtListener's stored copy of the file  API: 1 request for local_path if not
     (storage.courtlistener.com + local_path)     already recorded; the download itself
                                                  is a static file, not an API call
  3. the court's original URL (download_url)  no API request; often dead links
  4. RECAP (federal cases only, --recap)      API: 1 search + 1 per document; finds an
                                                  opinion/order PDF on the PACER docket
                                                  if someone has bought it into RECAP

If nothing works it prints where to get the text by hand; then run
  python -m scripts.add_text <cluster_id> <file.pdf|.html|.txt> --source "<url>"

Recovered decisions return to the coding queue automatically (next_batch.py).

  python -m scripts.fallback --list              # decisions with no text (free)
  python -m scripts.fallback                     # try steps 1-3 for all of them
  python -m scripts.fallback 4861540 --recap     # one decision, including RECAP
"""
from __future__ import annotations

import argparse
import time

from src.common import (OPINIONS_DIR, STORAGE_BASE, BudgetExhausted, CourtListener,
                    best_text, document_to_text, download_public, read_json,
                    set_opinion_text, write_json)
from scripts.fetch import OPINION_FIELDS

MIN_CHARS = 1000


def no_text_ids() -> list[str]:
    out = []
    for p in sorted(OPINIONS_DIR.glob("*.json")):
        rec = read_json(p, {})
        if sum(len(o.get("text") or "") for o in rec.get("opinions", [])) < 200:
            out.append(p.stem)
    return out


def try_cluster(cl, rec) -> bool:
    cid = rec["meta"]["cluster_id"]
    c = cl.get(f"clusters/{cid}/", {"fields": "id,sub_opinions,docket,filepath_pdf_scan"})
    ids = [int(u.rstrip("/").split("/")[-1]) for u in c.get("sub_opinions", [])]
    tried = {o["id"] for o in rec["opinions"]}
    print(f"    cluster lists {len(ids)} opinion(s): {ids}")
    for oid in ids:
        if oid in tried:
            continue
        body = cl.get(f"opinions/{oid}/", {"fields": OPINION_FIELDS})
        text, src = best_text(body)
        if len(text) >= MIN_CHARS:
            set_opinion_text(rec, oid, text, src, type=body.get("type"),
                             local_path=body.get("local_path"), extracted_by_ocr=body.get("extracted_by_ocr"))
            print(f"    step 1: opinion {oid} has text ({len(text):,} chars, {src})")
            return True
    return False


def file_locations(cl, rec) -> list[tuple[int, str | None, str | None]]:
    """(opinion_id, local_path, download_url) for each opinion, asking the API only
    for opinions whose local_path was never recorded."""
    out = []
    for o in rec["opinions"]:
        if "local_path" not in o:
            body = cl.get(f"opinions/{o['id']}/", {"fields": "id,local_path,download_url"})
            o["local_path"], o["download_url"] = body.get("local_path"), body.get("download_url")
        out.append((o["id"], o.get("local_path"), o.get("download_url")))
    return out


def try_url(rec, oid, url, label) -> bool:
    try:
        data, ctype = download_public(url)
        text = document_to_text(data, ctype, url)
    except Exception as e:  # noqa: BLE001 - report and move on to the next source
        print(f"    {label}: failed ({type(e).__name__}: {str(e)[:120]})")
        return False
    if len(text) < MIN_CHARS:
        print(f"    {label}: got {len(text)} chars (too little; scanned image without OCR?)")
        return False
    set_opinion_text(rec, oid, text, label, recovered_from=url)
    print(f"    {label}: recovered {len(text):,} chars from {url}")
    return True


def try_recap(cl, rec) -> bool:
    m = rec["meta"]
    if not m.get("docket_id") or m.get("court_jurisdiction") not in (None, "F", "FD", "FB", "FBP", "FS"):
        print("    step 4: no docket id or not a federal court; skipping RECAP")
        return False
    q = (f"docket_id:{m['docket_id']} AND (description:opinion OR short_description:opinion "
         f"OR description:\"memorandum and order\")")
    body = cl.get("search/", {"type": "rd", "q": q, "order_by": "dateFiled desc"})
    docs = body.get("results", [])
    print(f"    step 4: RECAP search found {len(docs)} candidate document(s)")
    for d in docs[:3]:
        if not d.get("is_available"):
            continue
        doc = cl.get(f"recap-documents/{d['id']}/", {"fields": "id,plain_text,description,filepath_local"})
        text = (doc.get("plain_text") or "").strip()
        if len(text) >= MIN_CHARS:
            set_opinion_text(rec, f"recap-{doc['id']}", text, "recap:plain_text",
                             recovered_from=f"recap-document {doc['id']}: {doc.get('description', '')[:100]}")
            print(f"    step 4: recovered {len(text):,} chars from RECAP document {doc['id']}")
            return True
    return False


def manual_hint(rec) -> None:
    m = rec["meta"]
    cites = "; ".join(m.get("citation") or [])
    print(f"    NOT RECOVERED. Get the text by hand: {m.get('caseName')} ({m.get('court_id')}, "
          f"{m.get('dateFiled')}, No. {m.get('docketNumber')}{', ' + cites if cites else ''}).\n"
          f"    Sources: the court's own opinions page; the CourtListener page {m.get('url')} "
          f"(sometimes shows a PDF link); Google Scholar; govinfo.gov (federal courts).\n"
          f"    Then: python -m scripts.add_text {m.get('cluster_id')} <file> --source \"<where you got it>\"")


def complete(cl, cid: str) -> int:
    """Fetch any opinion in the cluster we don't have yet (e.g. the majority when
    the search listed only a concurrence). Returns the number of opinions added."""
    path = OPINIONS_DIR / f"{cid}.json"
    rec = read_json(path, None)
    if rec is None:
        return 0
    c = cl.get(f"clusters/{cid}/", {"fields": "id,sub_opinions"})
    ids = [int(u.rstrip("/").split("/")[-1]) for u in c.get("sub_opinions", [])]
    have = {o["id"] for o in rec["opinions"]}
    added = 0
    for oid in ids:
        if oid in have:
            continue
        body = cl.get(f"opinions/{oid}/", {"fields": OPINION_FIELDS})
        text, src = best_text(body)
        if len(text) >= 200:
            from src.common import opinion_kind
            set_opinion_text(rec, oid, text, src, type=body.get("type"),
                             kind=opinion_kind(body.get("type")), author_str=body.get("author_str"),
                             local_path=body.get("local_path"), extracted_by_ocr=body.get("extracted_by_ocr"))
            added += 1
    rec["cluster_checked"] = True
    write_json(path, rec)
    return added


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cluster_ids", nargs="*")
    ap.add_argument("--list", action="store_true", help="list decisions with no text and exit")
    ap.add_argument("--recap", action="store_true", help="also try RECAP (federal; extra requests)")
    ap.add_argument("--complete", action="store_true",
                    help="for the given ids (or all with core-technology hits), fetch opinions in the cluster "
                         "that were never downloaded (e.g. a missing majority); coded decisions that gain text "
                         "are listed in data/batches/recode_after_complete.txt")
    args = ap.parse_args()

    if args.complete:
        from src.common import EXTRACTIONS_DIR, core_hits
        ids = args.cluster_ids or sorted(p.stem for p in OPINIONS_DIR.glob("*.json")
                                         if core_hits(read_json(p, {})) and not read_json(p, {}).get("cluster_checked"))
        cl = CourtListener()
        print(f"Checking {len(ids)} clusters for missing opinions. Budget: {cl.budget()}", flush=True)
        recode = []
        try:
            for cid in ids:
                n = complete(cl, cid)
                if n:
                    coded = (EXTRACTIONS_DIR / f"{cid}.json").exists()
                    print(f"  {cid}: +{n} opinion(s){'  (already coded -> needs re-coding)' if coded else ''}", flush=True)
                    if coded:
                        recode.append(cid)
        except BudgetExhausted as e:
            print(f"STOPPED: {e}")
        if recode:
            with open(OPINIONS_DIR.parent / "batches" / "recode_after_complete.txt", "a") as f:
                f.write("\n".join(recode) + "\n")
        print(f"Done. Requests: {cl.requests_made}. Re-code needed: {recode}")
        return

    ids = args.cluster_ids or no_text_ids()
    if args.list or not ids:
        for cid in no_text_ids():
            m = read_json(OPINIONS_DIR / f"{cid}.json", {})["meta"]
            print(f"  {cid:>10}  {m.get('court_id'):<10} {m.get('dateFiled')}  {m.get('caseName', '')[:60]}")
        if not ids:
            print("No decisions without text.")
        return

    cl = CourtListener()
    print(f"Budget before: {cl.budget()}")
    try:
        for cid in ids:
            path = OPINIONS_DIR / f"{cid}.json"
            rec = read_json(path, None)
            if rec is None:
                print(f"{cid}: not downloaded yet; run fetch.py first")
                continue
            print(f"{cid}: {rec['meta'].get('caseName')}")
            ok = try_cluster(cl, rec)
            if not ok:
                for oid, local_path, download_url in file_locations(cl, rec):
                    if local_path and try_url(rec, oid, STORAGE_BASE + local_path.lstrip("/"), "step 2 storage"):
                        ok = True
                        break
                    if download_url and try_url(rec, oid, download_url, "step 3 court url"):
                        ok = True
                        break
                    if not local_path and not download_url:
                        print(f"    opinion {oid}: no stored file and no original URL")
                    time.sleep(1)
            if not ok and args.recap:
                ok = try_recap(cl, rec)
            write_json(path, rec)
            if not ok:
                manual_hint(rec)
    except BudgetExhausted as e:
        print(f"\nSTOPPED: {e}")
    print(f"Requests: {cl.requests_made} (cache hits {cl.cache_hits}). Budget now: {cl.budget()}")


if __name__ == "__main__":
    main()
