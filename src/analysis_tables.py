"""Tabulations shared by the working export and the frozen-corpus analysis."""

from collections import Counter, defaultdict


def challenge_coverage(items):
    """Count documented challenges, documented non-objections, and unknowns."""
    counts = defaultdict(Counter)
    for item in items:
        if not item["analysis_eligible"]:
            continue
        status = item["challenge_raised"]
        counts["overall", "All eligible items"][status] += 1
        for field in ("technology_group", "technology_category", "jurisdiction_system", "state_or_circuit", "court_level"):
            counts[field, item[field] or "Unspecified"][status] += 1

    rows = []
    for (field, label), statuses in sorted(counts.items()):
        total = statuses.total()
        rows.append({"group_by": field, "label": label, "total": total,
                     "documented_challenge": statuses["yes"], "documented_no_objection": statuses["no"],
                     "unknown": statuses["unclear"], "unknown_share": round(statuses["unclear"] / total, 6)})
    return rows
