#!/usr/bin/env python3
"""In-session coding, step A: queue decisions for annotation.

Writes readable text files to data/to_code/<cluster_id>.txt (metadata + opinion
text) for the next N uncoded decisions. Order: most core-technology keyword hits
in the full text first, then search priority, then shortest.

Handled automatically (no reading needed):
  - no text at all            -> recorded as no_text (run fallback.py to recover text)
  - no technology term        -> recorded as skipped_no_term
  - duplicate of a coded one  -> the canonical decision's coding is copied, flagged
Held back for triage (not queued):
  - documents over --max-chars (default 400k): run `python -m scripts.triage <id>` first

  python -m scripts.next_batch 5        # queue 5
  python -m scripts.next_batch --list   # show what's pending without writing
"""
import argparse
import datetime as dt

from src.common import DATA, EXTRACTIONS_DIR, OPINIONS_DIR, core_hits, read_json, write_json
from src.dedupe import duplicate_map
from src.opinion_input import build_user_message
from src.schema import PROMPT_VERSION

TO_CODE = DATA / "to_code"

ap = argparse.ArgumentParser()
ap.add_argument("n", nargs="?", type=int, default=5)
ap.add_argument("--list", action="store_true")
ap.add_argument("--max-chars", type=int, default=400_000,
                help="hold longer documents for triage.py instead of queueing them")
args = ap.parse_args()


def record(cid: str, status: str, **extra) -> None:
    if not args.list:
        write_json(EXTRACTIONS_DIR / f"{cid}.json", {
            "cluster_id": int(cid), "prompt_version": PROMPT_VERSION, "model": "prefilter",
            "timestamp": dt.datetime.now().isoformat(timespec="seconds"), "status": status, **extra})


dups = duplicate_map()
pending, held, skipped, copied = [], [], 0, 0
deferred = 0
for p in OPINIONS_DIR.glob("*.json"):
    rec = read_json(p, {})
    n_chars = sum(len(o.get("text") or "") for o in rec.get("opinions", []))
    ex_path = EXTRACTIONS_DIR / p.name
    if ex_path.exists():
        # Text recovered later (fetch retry / fallback.py / add_text.py): re-queue.
        if read_json(ex_path, {}).get("status") == "no_text" and n_chars >= 200:
            if not args.list:
                ex_path.unlink()
        else:
            continue
    if n_chars < 200:
        record(p.stem, "no_text"); skipped += 1; continue
    if not rec.get("keyword_hits", {}).get("counts"):
        record(p.stem, "skipped_no_term"); skipped += 1; continue

    canon = dups.get(p.stem)
    canon_ex = read_json(EXTRACTIONS_DIR / f"{canon}.json", {}) if canon and canon != p.stem else {}
    if canon_ex.get("status") == "ok":
        if not args.list:
            ex = dict(canon_ex)
            ex["extraction"] = dict(canon_ex["extraction"])
            flag = f"DUPLICATE of cluster {canon} (same opinion); coding copied automatically."
            ex["extraction"]["reviewer_flags"] = (flag + " " + ex["extraction"]["reviewer_flags"]).strip()
            ex.update(cluster_id=int(p.stem), duplicate_of=int(canon), model="copied-from-duplicate",
                      timestamp=dt.datetime.now().isoformat(timespec="seconds"))
            write_json(EXTRACTIONS_DIR / p.name, ex)
        copied += 1
        print(f"  {p.stem:>10}  duplicate of coded {canon}: coding copied")
        continue

    if canon and canon != p.stem:
        deferred += 1   # wait for the canonical decision to be coded, then copy
        continue

    entry = (core_hits(rec), rec["meta"].get("priority", 0), n_chars, p.stem, rec)
    (held if n_chars > args.max_chars else pending).append(entry)

pending.sort(key=lambda x: (-x[0], -x[1], x[2]))
print(f"{len(pending)} decisions awaiting coding; {skipped} auto-recorded (no text / no tech term); "
      f"{copied} duplicates copied, {deferred} waiting on their canonical; {len(held)} held for triage (> {args.max_chars:,} chars).")
for ch, pr, n, cid, rec in held:
    print(f"  HOLD {cid:>10}  ~{n//4:>7} tokens  {rec['meta'].get('caseName', '')[:55]}  -> python -m scripts.triage {cid}")

batch = pending[: args.n]
TO_CODE.mkdir(parents=True, exist_ok=True)
for ch, pr, n, cid, rec in batch:
    path = TO_CODE / f"{cid}.txt"
    if not args.list:
        path.write_text(build_user_message(rec))
    print(f"  {cid:>10}  core_hits={ch:<4} p={pr:<3} ~{n//4:>6} tokens  "
          f"{rec['meta'].get('caseName', '')[:50]:<50} -> {path}")
