"""Reproduce reliability-argument counts by admissibility standard and court stage."""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
from zipfile import BadZipFile

from scripts.reproduce import CONFIG, ROOT, load_archive, select_analysis, write_csv

REVIEW = ROOT / "data/annotations/reliability_arguments.csv"
RULING_AUDIT = ROOT / "data/annotations/evidentiary_rulings_audit.csv"
FACTORS = ("general_acceptance", "testing_validation")
SCREEN = {"daubert_fre_702", "state_daubert_equivalent"}
CELLS = ("both_credited", "general_acceptance_only", "testing_validation_only", "neither_credited")


def load_review(path, eligible_items):
    """Join the source review to each eligible evidence item with a documented challenge."""
    screened = {
        (row["cluster_id"], row["item_no"]): row for row in eligible_items
        if row["challenge_raised"] == "yes"
    }
    with path.open(newline="", encoding="utf-8") as stream:
        reviewed = list(csv.DictReader(stream))
    keys = [(row["cluster_id"], row["item_no"]) for row in reviewed]
    if len(keys) != len(set(keys)) or set(keys) != screened.keys():
        raise ValueError("The reliability review must cover every documented challenge once.")
    for key, row in zip(keys, reviewed):
        item = screened[key]
        stage = "trial" if item["court_level"] == "trial" else "appellate"
        if row["court_stage"] != stage or row["court_level"] != item["court_level"]:
            raise ValueError(f"Inconsistent court stage for item {key}.")
        if row["admissibility_standard"] != item["admissibility_standard"]:
            raise ValueError(f"Inconsistent admissibility standard for item {key}.")
        if not row["prosecution_id"] or not row["source_url"]:
            raise ValueError(f"Missing prosecution ID or source link for {key}.")
        if row["validation_target"] not in {"method", "case_specific", "both", "unclear"}:
            raise ValueError(f"Unexpected validation target for {key}.")
        for factor in FACTORS:
            raised = row[f"proponent_raised_{factor}"]
            treatment = row[f"court_treatment_{factor}"]
            if (raised not in {"yes", "no", "unclear"}
                    or treatment not in {"credited", "rejected", "unclear"}):
                raise ValueError(f"Invalid {factor} code for {key}.")
            if raised != "unclear" and not row[f"proponent_passage_{factor}"]:
                raise ValueError(f"Missing proponent passage for {key} and {factor}.")
            if treatment != "unclear" and not row[f"court_passage_{factor}"]:
                raise ValueError(f"Missing court passage for {key} and {factor}.")
        role = row["validation_role"]
        if role not in {"direct_reliability", "supports_general_acceptance", "both", "unclear"}:
            raise ValueError(f"Invalid empirical validation role for item {key}.")
        if role != "unclear" and (row["court_treatment_testing_validation"] != "credited"
                                  or not row["validation_role_passage"]):
            raise ValueError(f"Missing support for empirical validation role for item {key}.")
    return [dict(row, date_filed=screened[key]["dateFiled"]) for key, row in zip(keys, reviewed)]


def paired_cell(row):
    """Return the paired outcome or an exclusion based on what the ruling documents."""
    if any(row[f"proponent_raised_{factor}"] != "yes" for factor in FACTORS):
        return "both_arguments_not_documented"
    treatments = [row[f"court_treatment_{factor}"] for factor in FACTORS]
    if "unclear" in treatments:
        return "both_treatments_not_resolved"
    match tuple(treatments):
        case ("credited", "credited"):
            return "both_credited"
        case ("credited", "rejected"):
            return "general_acceptance_only"
        case ("rejected", "credited"):
            return "testing_validation_only"
        case _:
            return "neither_credited"


def summarize_review(rows):
    """Tabulate each court stage and retain one eligible pair per prosecution."""
    selected = {}
    for row in sorted(rows, key=lambda item: (
        item["date_filed"], int(item["cluster_id"]), int(item["item_no"])
    )):
        if paired_cell(row) in CELLS:
            selected.setdefault(row["prosecution_id"], row)
    results = []
    for stage, sample in (
        ("trial", [row for row in rows if row["court_stage"] == "trial"]),
        ("appellate", [row for row in rows if row["court_stage"] == "appellate"]),
        ("one_pair_per_prosecution", list(selected.values())),
    ):
        counts = Counter(map(paired_cell, sample))
        results.append({
            "sample": stage,
            "items": len(sample),
            "both_arguments_not_documented": counts["both_arguments_not_documented"],
            "both_treatments_not_resolved": counts["both_treatments_not_resolved"],
            "eligible_pairs": sum(counts[cell] for cell in CELLS),
            **{cell: counts[cell] for cell in CELLS},
            "discordant": counts["general_acceptance_only"] + counts["testing_validation_only"],
        })
    return results


def summarize_corpus(items, outcome_groups):
    """Count the full corpus by stage, standard, challenge and evidence disposition."""
    outcome_to_group = {
        outcome: group for group, outcomes in outcome_groups.items() for outcome in outcomes
    }
    groups = {}
    for item in items:
        stage = "trial" if item["court_level"] == "trial" else "appellate"
        key = (item["admissibility_standard"], stage)
        counts = groups.setdefault(key, Counter())
        counts[item["challenge_raised"]] += 1
        counts[outcome_to_group[item["outcome"]]] += 1
    return [
        {"admissibility_standard": standard, "court_stage": stage,
         "eligible_items": counts["yes"] + counts["no"] + counts["unclear"],
         "documented_challenge": counts["yes"],
         "documented_no_challenge": counts["no"],
         "unclear_challenge": counts["unclear"],
         **{group.lower().replace(" ", "_"): counts[group]
            for group in outcome_groups if group != "Unclear"},
         "unclear_outcome": counts["Unclear"]}
        for (standard, stage), counts in sorted(groups.items())
    ]


def summarize_arguments(reviewed):
    """Count treatment of each argument and its documented presentation by stratum."""
    groups = {}
    for row in reviewed:
        key = (row["admissibility_standard"], row["court_stage"])
        groups.setdefault(key, []).append(row)
    results = []
    for (standard, stage), rows in sorted(groups.items()):
        prosecutions = {row["prosecution_id"] for row in rows}
        supports_acceptance = sum(
            row["validation_role"] in {"both", "supports_general_acceptance"} for row in rows
        )
        for factor in FACTORS:
            presented = Counter(row[f"proponent_raised_{factor}"] for row in rows)
            court_treatment = Counter(row[f"court_treatment_{factor}"] for row in rows)
            treatment_when_raised = Counter(
                row[f"court_treatment_{factor}"] for row in rows
                if row[f"proponent_raised_{factor}"] == "yes"
            )
            results.append({
                "admissibility_standard": standard,
                "court_stage": stage,
                "argument": factor,
                "reviewed_items": len(rows),
                "distinct_reviewed_prosecutions": len(prosecutions),
                "documented_proponent_showing": presented["yes"],
                "documented_no_proponent_showing": presented["no"],
                "unclear_proponent_showing": presented["unclear"],
                "credited_when_raised": treatment_when_raised["credited"],
                "rejected_when_raised": treatment_when_raised["rejected"],
                "unclear_treatment_when_raised": treatment_when_raised["unclear"],
                "total_court_credited": court_treatment["credited"],
                "total_court_rejected": court_treatment["rejected"],
                "total_court_treatment_unclear": court_treatment["unclear"],
                "validation_used_to_support_acceptance": (
                    supports_acceptance if factor == "testing_validation" and standard not in SCREEN
                    else ""
                ),
            })
    return results


def summarize_single_arguments(reviewed):
    """Report court credit when exactly one proponent argument is documented."""
    acceptance, validation = FACTORS
    other_argument = {acceptance: validation, validation: acceptance}
    groups = {
        (cohort, "all", "all", factor): []
        for cohort in ("only_documented", "confirmed_only") for factor in FACTORS
    }
    for row in reviewed:
        for factor, other in other_argument.items():
            other_showing = row[f"proponent_raised_{other}"]
            if row[f"proponent_raised_{factor}"] != "yes" or other_showing == "yes":
                continue
            cohorts = ["only_documented"]
            if other_showing == "no":
                cohorts.append("confirmed_only")
            standard = row["admissibility_standard"]
            for cohort in cohorts:
                for stratum in (("all", "all"), (standard, "all"), (standard, row["court_stage"])):
                    key = (cohort, *stratum, factor)
                    groups.setdefault(key, []).append(row)

    results = []
    for (cohort, standard, stage, factor), rows in sorted(groups.items()):
        counts = Counter(row[f"court_treatment_{factor}"] for row in rows)
        resolved = counts["credited"] + counts["rejected"]
        results.append({
            "cohort": cohort,
            "admissibility_standard": standard,
            "court_stage": stage,
            "argument": factor,
            "items": len(rows),
            "distinct_prosecutions": len({row["prosecution_id"] for row in rows}),
            "other_argument_expressly_absent": sum(
                row[f"proponent_raised_{other_argument[factor]}"] == "no" for row in rows
            ),
            "credited": counts["credited"],
            "rejected": counts["rejected"],
            "unclear": counts["unclear"],
            "resolved": resolved,
            "pct_credited_among_resolved": round(100 * counts["credited"] / resolved, 1) if resolved else "",
        })
    return results


def summarize_ruling_audit(path, items, rulings):
    """Verify the audit screens and count the source-reviewed determinations."""
    ruling_by_id = {ruling["cluster_id"]: ruling for ruling in rulings}
    expected = {}
    for item in items:
        key = (item["cluster_id"], item["item_no"])
        if "outside_validated_conditions" in item["reasoning_factors"].split("; "):
            expected[("out_of_range", *key)] = item
        if {"hearsay", "authentication"}.intersection(item["challenge_grounds"].split("; ")):
            expected[("hearsay_authentication", *key)] = item
    with path.open(newline="", encoding="utf-8") as stream:
        records = list(csv.DictReader(stream))
    keys = [(row["audit"], row["cluster_id"], row["item_no"]) for row in records]
    if len(keys) != len(set(keys)) or set(keys) != expected.keys():
        raise ValueError("The evidentiary rulings audit must cover each screened item once per audit.")

    counts = Counter()
    for key, row in zip(keys, records):
        audit, cid, _ = key
        item = expected[key]
        jury = item["reached_factfinder"] == "yes" and ruling_by_id[cid]["trial_type"] == "jury"
        if (row["documented_jury"] != str(jury) or row["court_level"] != item["court_level"]
                or row["source_url"] != item["url"]):
            raise ValueError(f"Audit metadata differs from the frozen corpus for {key}.")
        determination = row["determination"]
        if audit == "out_of_range":
            allowed = {"weighed_against_admission", "did_not_weigh_against_admission"}
        elif jury:
            allowed = {"primary_merits", "alternative_merits", "different_basis_or_procedural"}
        else:
            allowed = {"no_documented_jury_presentation"}
        if determination not in allowed or not row["note"]:
            raise ValueError(f"Invalid or unexplained audit determination for {key}.")
        merits = allowed - {"no_documented_jury_presentation", "different_basis_or_procedural"}
        if determination in merits and not row["source_passage"]:
            raise ValueError(f"Missing source passage for audit determination {key}.")
        counts[audit, determination] += 1
        counts[audit, "screened_items"] += 1
        if jury and audit == "hearsay_authentication":
            counts[audit, "documented_jury_items"] += 1
    return [
        {"audit": audit, "determination": determination, "items": n}
        for (audit, determination), n in sorted(counts.items())
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results/reproduced")
    args = parser.parse_args()
    try:
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        _, tables = load_archive(ROOT / config["archive"])
        rulings, items = select_analysis(tables)
        reviewed = load_review(REVIEW, items)
        tables = {
            "reliability_pairs": summarize_review([
                row for row in reviewed if row["admissibility_standard"] in SCREEN
            ]),
            "admissibility_by_standard_and_stage": summarize_corpus(items, config["outcome_groups"]),
            "reliability_arguments_by_standard_and_stage": summarize_arguments(reviewed),
            "single_reliability_arguments": summarize_single_arguments(reviewed),
            "evidentiary_rulings_audit_counts": summarize_ruling_audit(RULING_AUDIT, items, rulings),
        }
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for name, rows in tables.items():
            write_csv(args.output_dir / f"{name}.csv", rows, rows[0].keys())
    except (OSError, BadZipFile, KeyError, ValueError) as error:
        parser.exit(1, f"Unable to reproduce the reliability review: {error}\n")
    print(f"Verified reviews for {len(reviewed)} challenged items in the {len(items)}-item corpus.")
    print(f"Reliability results written to {args.output_dir}")


if __name__ == "__main__":
    main()
