#!/usr/bin/env python3
"""Compare two sets of codings field by field (e.g. a calibration run by another
model against the accepted codings).

  python -m scripts.compare_codings data/calib data/codings        # every id present in the first dir
"""
import json
import sys
from pathlib import Path

TOP = ["in_scope", "scope_category", "jurisdiction_system", "court_level", "procedural_posture",
       "trial_occurred", "trial_type", "primary_offense_category", "case_disposition"]
ITEM = ["technology_category", "software_product", "method_type", "link_to_defendant", "offered_by",
        "stage_used", "reached_factfinder", "witness_affiliation", "challenge_raised", "challenge_grounds",
        "admissibility_standard", "hearing_held", "outcome", "successfully_introduced"]


def norm(v):
    return sorted(v) if isinstance(v, list) else v


def main(a_dir: str, b_dir: str) -> None:
    agree = total = 0
    for pa in sorted(Path(a_dir).glob("*.json")):
        pb = Path(b_dir) / pa.name
        if not pb.exists():
            continue
        a, b = json.loads(pa.read_text()), json.loads(pb.read_text())
        diffs = []
        for k in TOP:
            total += 1
            if norm(a.get(k)) == norm(b.get(k)):
                agree += 1
            else:
                diffs.append(f"{k}: {a.get(k)!r} vs {b.get(k)!r}")
        ia, ib = a.get("evidence_items", []), b.get("evidence_items", [])
        if len(ia) != len(ib):
            diffs.append(f"n_items: {len(ia)} vs {len(ib)} "
                         f"({[i['technology_category'] for i in ia]} vs {[i['technology_category'] for i in ib]})")
        by_cat = {i["technology_category"]: i for i in ib}
        for i in ia:
            j = by_cat.get(i["technology_category"])
            if j is None:
                continue
            for k in ITEM:
                total += 1
                if norm(i.get(k)) == norm(j.get(k)):
                    agree += 1
                else:
                    diffs.append(f"[{i['technology_category']}] {k}: {i.get(k)!r} vs {j.get(k)!r}")
        print(f"\n{pa.stem}: {len(diffs)} differences")
        for d in diffs:
            print(f"   {d}")
    print(f"\nField agreement: {agree}/{total} ({agree / max(total, 1):.0%}). Left = {a_dir}, right = {b_dir}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
