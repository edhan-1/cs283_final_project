#!/usr/bin/env python3
"""Add known decisions by CourtListener cluster id (e.g. from a law review footnote).

Find the id in the opinion URL: courtlistener.com/opinion/<cluster_id>/<slug>/
Costs 2 requests per case (cluster + docket). The cases get top fetch priority.

  python -m scripts.add_case 4567890 1234567
"""
import sys

from src.common import CANDIDATES_FILE, SITE_BASE, CourtListener, read_json, write_json

ids = sys.argv[1:]
if not ids:
    sys.exit(__doc__)
cl = CourtListener()
cands = read_json(CANDIDATES_FILE, {})
for cid in ids:
    c = cl.get(f"clusters/{cid}/", {"fields": "id,case_name,case_name_full,date_filed,citations,"
                                    "precedential_status,absolute_url,docket,sub_opinions,judges"})
    d = cl.get(c["docket"], {"fields": "court_id,docket_number,id"}) if c.get("docket") else {}
    cites = [f"{x.get('volume')} {x.get('reporter')} {x.get('page')}" for x in c.get("citations", []) if isinstance(x, dict)]
    ops = [{"id": int(u.rstrip("/").split("/")[-1]), "type": "unknown", "author_id": None}
           for u in c.get("sub_opinions", [])]
    cands[str(c["id"])] = {
        "cluster_id": c["id"], "caseName": c.get("case_name"), "caseNameFull": c.get("case_name_full"),
        "court": d.get("court_id"), "court_id": d.get("court_id"), "court_citation_string": None,
        "dateFiled": c.get("date_filed"), "docketNumber": d.get("docket_number"), "docket_id": d.get("id"),
        "citation": cites, "neutralCite": None, "status": c.get("precedential_status"),
        "judge": c.get("judges"), "posture": None, "suitNature": None, "citeCount": None,
        "url": SITE_BASE + (c.get("absolute_url") or ""), "opinions": ops,
        "matched_queries": ["manual"], "matched_groups": ["manual"], "snippets": [], "priority": 99,
    }
    print(f"Added {c['id']}: {c.get('case_name')} ({d.get('court_id')}, {c.get('date_filed')}), {len(ops)} opinion(s)")
write_json(CANDIDATES_FILE, cands)
print("Now run: python -m scripts.fetch --min-priority 99   (use --all-opinions if types are unknown)")
