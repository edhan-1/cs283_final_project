#!/usr/bin/env python3
"""In-session coding, step B: validate a coding JSON and save it as an extraction.

  python -m scripts.save_coding <cluster_id> <coding.json>
  python -m scripts.save_coding --template > data/coding_template.json   # blank skeleton

Checks the JSON against schema.py (fields, types, allowed values) and checks
that every key_quote appears verbatim in the opinion text. Nothing is saved if
there are errors; unverified quotes block saving unless --allow-unverified.
"""
import argparse
import datetime as dt
import json
import sys

from src.common import DATA, EXTRACTIONS_DIR, OPINIONS_DIR, norm_ws, read_json, write_json
from src.schema import PROMPT_VERSION, blank_template, validate

ap = argparse.ArgumentParser()
ap.add_argument("cluster_id", nargs="?")
ap.add_argument("json_file", nargs="?")
ap.add_argument("--template", action="store_true")
ap.add_argument("--allow-unverified", action="store_true")
ap.add_argument("--coder", default="review-session")
ap.add_argument("--check-only", action="store_true", help="validate schema and quotes but do not save")
args = ap.parse_args()

if args.template:
    print(json.dumps(blank_template(), indent=2))
    sys.exit()
if not (args.cluster_id and args.json_file):
    sys.exit(__doc__)

rec = read_json(OPINIONS_DIR / f"{args.cluster_id}.json", None)
if rec is None:
    sys.exit(f"No downloaded opinion for cluster {args.cluster_id}")
try:
    data = json.loads(open(args.json_file).read())
except json.JSONDecodeError as e:
    sys.exit(f"Invalid JSON: {e}")

errors = validate(data)
text = norm_ws("\n".join(o.get("text", "") for o in rec["opinions"]))
bad_quotes = []
for i, it in enumerate(data.get("evidence_items", []) if isinstance(data, dict) else []):
    for q in it.get("key_quotes", []):
        segs = [s for s in (norm_ws(x) for x in q.get("quote", "").split("...")) if len(s) > 3]
        if not segs or not all(s in text for s in segs):
            bad_quotes.append(f"item {i}: {q.get('quote', '')[:120]}")

if errors:
    print("SCHEMA ERRORS (not saved):\n  " + "\n  ".join(errors))
if bad_quotes:
    print("QUOTES NOT FOUND VERBATIM:\n  " + "\n  ".join(bad_quotes))
if errors or (bad_quotes and not args.allow_unverified):
    sys.exit(1)
if args.check_only:
    print(f"OK (check only, not saved): {args.cluster_id}")
    sys.exit(0)

write_json(EXTRACTIONS_DIR / f"{args.cluster_id}.json", {
    "cluster_id": int(args.cluster_id), "prompt_version": PROMPT_VERSION, "model": args.coder,
    "served_by": args.coder, "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
    "status": "ok", "cost_usd": 0, "extraction": data})
(DATA / "to_code" / f"{args.cluster_id}.txt").unlink(missing_ok=True)
print(f"Saved {args.cluster_id}: in_scope={data['in_scope']} ({data['scope_category']}), "
      f"{len(data['evidence_items'])} evidence item(s)"
      + (f", {len(bad_quotes)} unverified quote(s)" if bad_quotes else ""))
