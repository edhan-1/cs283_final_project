#!/usr/bin/env python3
"""Add opinion text by hand for a decision CourtListener has no text for.

Takes a PDF, HTML, or plain-text file you downloaded (e.g. from the court's
website) and stores its text in data/opinions/<cluster_id>.json, recording where
it came from. The decision then returns to the coding queue automatically.
Costs no API requests if the decision is already downloaded or listed in
candidates.json.

  python -m scripts.add_text 4861540 ~/Downloads/gissantaner.pdf --source "https://www.opn.ca6.uscourts.gov/..."
"""
import argparse
from pathlib import Path

from src.common import CANDIDATES_FILE, OPINIONS_DIR, document_to_text, read_json, set_opinion_text, write_json

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("cluster_id")
ap.add_argument("file")
ap.add_argument("--source", required=True, help="where the file came from (URL or description)")
args = ap.parse_args()

path = OPINIONS_DIR / f"{args.cluster_id}.json"
rec = read_json(path, None)
if rec is None:
    meta = read_json(CANDIDATES_FILE, {}).get(str(args.cluster_id))
    if meta is None:
        raise SystemExit(f"Cluster {args.cluster_id} is not in candidates.json; add it with add_case.py first.")
    rec = {"meta": meta, "opinions": []}

f = Path(args.file).expanduser()
text = document_to_text(f.read_bytes(), name=f.name)
if len(text) < 1000:
    raise SystemExit(f"Only {len(text)} characters extracted from {f}; is it a scanned image without OCR?")

# Replace an empty opinion entry if there is one, otherwise add a manual entry.
empty = next((o for o in rec["opinions"] if not (o.get("text") or "").strip()), None)
oid = empty["id"] if empty else f"manual-{len(rec['opinions']) + 1}"
set_opinion_text(rec, oid, text, "manual", recovered_from=args.source, manual_file=f.name)
write_json(path, rec)
print(f"Stored {len(text):,} chars for {args.cluster_id} ({rec['meta'].get('caseName')}). "
      f"Keyword hits: {rec['keyword_hits']['counts'] or 'NONE'}. Run python -m scripts.next_batch to queue it.")
