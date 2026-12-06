"""Recompute the reported descriptive results from the frozen public corpus."""

import argparse
from collections import Counter
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

from analysis_tables import challenge_coverage

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "data/releases/2026-12-03/algorithmic-evidence-corpus-2026-12-03-public.zip"
COURT_LEVELS = ("trial", "intermediate_appellate", "court_of_last_resort")
OUTCOME_GROUPS = {
    "Admission decisions": ("admitted_after_challenge", "admitted_with_limitations",
                            "admitted_unchallenged", "admission_affirmed_on_appeal"),
    "Exclusion decisions": ("excluded", "excluded_in_part", "exclusion_affirmed_on_appeal",
                             "exclusion_reversed_on_appeal"),
    "Admission errors": ("admission_error_harmless", "admission_error_reversible"),
    "Procedural outcomes": ("remanded_for_admissibility_hearing", "issue_waived_or_unpreserved",
                             "not_reached"),
    "Unclear": ("unclear",),
}


def load_archive(path):
    """Check the release manifest and read the analysis CSVs without extracting files."""
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        for name, expected in manifest["sha256"].items():
            if hashlib.sha256(archive.read(name)).hexdigest() != expected:
                raise ValueError(f"Checksum mismatch for {name}")
        tables = {}
        for name in ("rulings", "evidence_items", "not_coded", "challenge_coverage"):
            data = archive.read(f"analysis/{name}.csv").decode("utf-8")
            tables[name] = list(csv.DictReader(io.StringIO(data, newline="")))
    return manifest, tables


def select_analysis(tables):
    """Select canonical rulings and check item-level eligibility against them."""
    rulings = tables["rulings"]
    by_id = {row["cluster_id"]: row for row in rulings}
    skipped = {row["cluster_id"] for row in tables["not_coded"]}
    if len(by_id) != len(rulings) or len(skipped) != len(tables["not_coded"]) or by_id.keys() & skipped:
        raise ValueError("Source record IDs must be unique across the coded and skipped tables.")
    main = [row for row in rulings if row["in_scope"] == "True" and row["is_duplicate"] == "False"]
    main_ids = {row["cluster_id"] for row in main}
    items, item_keys = [], set()
    for row in tables["evidence_items"]:
        key = (row["cluster_id"], row["item_no"])
        if key in item_keys or key[0] not in by_id:
            raise ValueError(f"Repeated or unmatched evidence item {key}")
        item_keys.add(key)
        eligible = key[0] in main_ids and row["item_scope"] == "in_scope"
        if row["analysis_eligible"] != str(eligible):
            raise ValueError(f"Inconsistent eligibility for evidence item {key}")
        if eligible:
            items.append(dict(row, analysis_eligible=True))
    return main, items


def summarize(tables, rulings, items):
    """Compute the study denominators from the underlying records."""
    coded = tables["rulings"]
    skipped = tables["not_coded"]
    sources = coded + skipped
    by_source = Counter(row["source_collection"] for row in sources)
    return {
        "candidates": len(sources),
        "coded_clusters": len(coded),
        "keyword_skips": sum(row["status"] == "skipped_no_term" for row in skipped),
        "total_evidence_items": len(tables["evidence_items"]),
        "verified_quotes": sum(int(row["quotes_verified"]) for row in coded),
        "unique_in_scope_rulings": len(rulings),
        "eligible_evidence_items": len(items),
        "eligible_challenge_status": dict(Counter(row["challenge_raised"] for row in items)),
        "by_court_level": {
            level: {"rulings": sum(row["court_level"] == level for row in rulings),
                    "eligible_items": sum(row["court_level"] == level for row in items)}
            for level in COURT_LEVELS
        },
        "by_source_collection": {
            name: {"records": count,
                   "in_scope_rulings": sum(row["source_collection"] == name for row in rulings),
                   "eligible_items": sum(row["source_collection"] == name for row in items)}
            for name, count in sorted(by_source.items())
        },
    }


def group_counts(records, dimensions):
    """Count observed labels independently for each requested dimension."""
    rows = []
    for dimension in dimensions:
        counts = Counter(record[dimension] or "Unspecified" for record in records)
        rows.extend({"group_by": dimension, "label": label, "count": count}
                    for label, count in sorted(counts.items()))
    return rows


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def reproduce(archive_path, output):
    """Verify the input, recompute results, and write tables for the paper."""
    manifest, tables = load_archive(archive_path)
    rulings, items = select_analysis(tables)
    summary = summarize(tables, rulings, items)
    for key, computed in summary.items():
        if computed != manifest["totals"][key]:
            raise ValueError(f"Recomputed total differs from the release manifest: {key}")
    coverage = challenge_coverage(items)
    if [{key: str(value) for key, value in row.items()} for row in coverage] != tables["challenge_coverage"]:
        raise ValueError("Recomputed challenge coverage differs from the archived result.")

    yearly = [
        dict(row, year=row["dateFiled"][:4])
        for row in rulings
    ]
    grouped = {label: group for group, labels in OUTCOME_GROUPS.items() for label in labels}
    item_counts = group_counts([dict(row, outcome_group=grouped[row["outcome"]]) for row in items],
                               ("technology_group", "technology_category", "software_product", "outcome",
                                "outcome_group", "admissibility_standard", "challenge_raised", "court_level"))

    output.mkdir(parents=True, exist_ok=True)
    (output / "summary.json").write_text(
        json.dumps({"release": manifest["release"], **summary}, indent=2) + "\n", encoding="utf-8"
    )
    fields = ("group_by", "label", "count")
    write_csv(output / "ruling_counts.csv",
              group_counts(yearly, ("year", "court_level", "jurisdiction_system", "source_collection")), fields)
    write_csv(output / "evidence_counts.csv", item_counts, fields)
    write_csv(output / "challenge_coverage.csv", coverage,
              ("group_by", "label", "total", "documented_challenge", "documented_no_objection",
               "unknown", "unknown_share"))
    print(f"Verified {summary['unique_in_scope_rulings']} distinct rulings and "
          f"{summary['eligible_evidence_items']} eligible evidence items.")
    print(f"Results written to {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE, help="Public corpus ZIP")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results/reproduced",
                        help="Directory for the summary and CSV tables")
    args = parser.parse_args()
    try:
        reproduce(args.archive, args.output_dir)
    except (OSError, BadZipFile, KeyError, ValueError) as error:
        parser.exit(1, f"Unable to reproduce the results: {error}\n")


if __name__ == "__main__":
    main()
