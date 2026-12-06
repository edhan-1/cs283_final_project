#!/usr/bin/env python3
"""Step 4: flatten extractions into analysis files in data/output/.

  rulings.csv          one row per annotated decision, plus CourtListener metadata
  evidence_items.csv   one row per algorithmic evidence item (joins to rulings on cluster_id)
  challenge_coverage.csv  counts and unknown shares for analysis-eligible evidence
  dataset.jsonl        full nested records (metadata + extraction + quote checks)
  not_coded.csv        decisions without an annotation (no tech term, no text, errors), for audit
  codebook.csv         every field with its description and allowed values
  review.csv           current coding columns alongside preserved reviewer entries

Every key_quote is checked against the opinion text (whitespace/quote-normalized);
quote_verified=false means a reviewer should look closely.
Duplicates (one opinion filed under several clusters) keep their rows, flagged
with is_duplicate=true and a shared canonical_cluster_id: filter on
is_duplicate=false before counting.

  python export.py                 # all coded decisions
  python export.py --in-scope-only # restrict rulings/evidence files to in_scope=true
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict

from common import DATA, EXTRACTIONS_DIR, OPINIONS_DIR, OUTPUT_DIR, norm_ws, read_json
from dedupe import duplicate_map
from queries import QUERY_GROUPS
from schema import DNA_TECH_CATEGORIES, EVIDENCE_ITEM, EXTRACTION_SCHEMA

META_COLS = ["cluster_id", "canonical_cluster_id", "is_duplicate", "caseName", "court_id", "court",
             "dateFiled", "citation", "docketNumber", "status", "matched_groups", "matched_tiers", "url",
             "source_collection", "supplemental_source_id", "source_document_number",
             "source_decision_date", "source_discovery"]
RUN_COLS = ["prompt_version", "n_chars", "text_sources"]
REVIEW_COLS = ["reviewer_in_scope", "reviewer_outcome_correct", "reviewer_notes", "reviewed_by", "review_date"]
ITEM_EXPORT_COLS = ("technology_group", "item_scope", "item_scope_reason", "analysis_eligible",
                    "documented_challenge_stages", "trial_objection", "challenge_source")


def flat(v):
    if isinstance(v, list):
        if v and isinstance(v[0], dict):
            return json.dumps(v, ensure_ascii=False)
        return "; ".join(str(x) for x in v)
    return v


def verify_quotes(items: list[dict], text_norm: str) -> tuple[int, int]:
    ok = total = 0
    for it in items:
        for q in it.get("key_quotes", []):
            total += 1
            segs = [s for s in (norm_ws(x) for x in q["quote"].split("...")) if len(s) > 3]
            q["verified"] = bool(segs) and all(s in text_norm for s in segs)
            ok += q["verified"]
    return ok, total


def write_csv(path, rows, cols):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: flat(r.get(k, "")) for k in cols})


def refresh_review(path, rulings, items):
    coding_cols = ["cluster_id", "caseName", "dateFiled", "court_id", "in_scope", "scope_category",
                   "tech_categories", "outcomes", "extraction_confidence", "reviewer_flags",
                   "quotes_verified", "quotes_total", "url"]
    reviewer_cols = list(REVIEW_COLS)
    existing = {}
    if path.exists():
        with path.open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            reviewer_cols.extend(c for c in (reader.fieldnames or [])
                                 if c not in coding_cols and c not in REVIEW_COLS)
            existing = {row["cluster_id"]: row for row in reader}

    outcomes = defaultdict(list)
    for item in items:
        outcomes[item["cluster_id"]].append(item["outcome"])
    new_count = 0
    for ruling in rulings:
        cid = str(ruling["cluster_id"])
        if cid not in existing:
            new_count += 1
        row = dict(existing.get(cid, {}))
        row.update({column: ruling.get(column, "") for column in coding_cols if column != "outcomes"})
        row["outcomes"] = outcomes[ruling["cluster_id"]]
        existing[cid] = row

    temp = path.with_suffix(".csv.tmp")
    write_csv(temp, existing.values(), coding_cols + reviewer_cols)
    temp.replace(path)
    return new_count


def codebook_rows():
    rows = []
    for level, props in (("ruling", EXTRACTION_SCHEMA["properties"]), ("evidence_item", EVIDENCE_ITEM["properties"])):
        for name, spec in props.items():
            allowed = spec.get("enum") or spec.get("items", {}).get("enum") or ""
            if name == "key_quotes":
                allowed = "objects: quote, supports, verified"
            rows.append({"level": level, "field": name, "type": spec["type"],
                         "allowed_values": "; ".join(allowed) if isinstance(allowed, (list, tuple)) else allowed,
                         "description": spec.get("description", "")})
    for c, d in [("matched_groups", "search query groups that found this decision"),
                 ("matched_tiers", "core = technology named in the scope; extended = borderline category"),
                 ("quotes_verified / quotes_total", "key quotes found verbatim in the opinion text"),
                 ("quote_verified", "per evidence item: all of its key quotes were found verbatim")]:
        rows.append({"level": "derived", "field": c, "type": "", "allowed_values": "", "description": d})
    for field, kind, values, description in [
        ("source_collection", "string", "courtlistener_opinion_search; supplemental_trial_review",
         "Collection in which this decision entered the corpus."),
        ("supplemental_source_id", "string", "", "Identifier in the supplemental trial source audit."),
        ("source_document_number", "string", "", "Docket entry number of the supplemental ruling, when known."),
        ("source_decision_date", "string", "", "Date on the supplemental ruling, which may precede filing."),
        ("source_discovery", "string", "", "Public source used to collect the supplemental ruling."),
        ("technology_group", "string", "", "DNA groups probabilistic genotyping, DNA database matching, and other DNA analysis. Other technologies keep their category."),
        ("item_scope", "string", "in_scope; audit_only; unclear", "Scope of the evidence item under the study definition."),
        ("item_scope_reason", "string", "", "Reason for an item-specific scope exception or uncertainty."),
        ("analysis_eligible", "boolean", "True; False", "The item meets the study's scope and belongs to a canonical ruling."),
        ("documented_challenge_stages", "array", "pretrial; trial; post_trial; appeal",
         "Stages established in the supplemental source review. A blank means no stage is documented in that review."),
        ("trial_objection", "string", "yes; no; unclear",
         "Whether the supplemental review established an objection when the evidence was offered at trial."),
        ("challenge_source", "string", "", "Source and locator for the supplemental challenge review."),
    ]:
        rows.append({"level": "derived", "field": field, "type": kind, "allowed_values": values,
                     "description": description})
    return rows


def item_notes(filename):
    path = DATA / filename
    if not path.exists():
        return {}
    notes = {}
    with path.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            key = (int(row.pop("cluster_id")), int(row.pop("item_no")))
            if key in notes:
                raise ValueError(f"Duplicate evidence item {key} in {filename}")
            notes[key] = row
    return notes


def challenge_coverage(items):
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in-scope-only", action="store_true")
    args = ap.parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    rulings, items, not_coded, jsonl = [], [], [], []
    dups = duplicate_map()
    scope_notes = item_notes("evidence_item_scope.csv")
    challenge_notes = item_notes("evidence_challenge_sources.csv")
    for p in sorted(EXTRACTIONS_DIR.glob("*.json")):
        ex = read_json(p, {})
        rec = read_json(OPINIONS_DIR / f"{p.stem}.json", {})
        m = rec.get("meta", {})
        meta = {k: m.get(k) for k in META_COLS}
        meta["source_collection"] = m.get("source_collection") or "courtlistener_opinion_search"
        meta["cluster_id"] = m.get("cluster_id") or int(p.stem)
        meta["canonical_cluster_id"] = int(dups.get(p.stem, p.stem))
        meta["is_duplicate"] = meta["canonical_cluster_id"] != meta["cluster_id"]
        meta["matched_tiers"] = sorted({QUERY_GROUPS[g]["tier"] for g in m.get("matched_groups", []) if g in QUERY_GROUPS})
        run = {"prompt_version": ex.get("prompt_version"),
               "n_chars": rec.get("n_chars"),
               "text_sources": sorted({o.get("text_source") for o in rec.get("opinions", [])})}
        if ex.get("status") != "ok":
            not_coded.append({**meta, "status": ex.get("status"), "error": ex.get("error", ""),
                              "keyword_hits": json.dumps(rec.get("keyword_hits", {}).get("counts", {}))})
            continue
        e = ex["extraction"]
        ev = e.get("evidence_items", [])
        for n, item in enumerate(ev, 1):
            key = (meta["cluster_id"], n)
            scope_note = scope_notes.pop(key, {})
            challenge_note = challenge_notes.pop(key, {})
            item_scope = scope_note.get("item_scope", "in_scope" if e["in_scope"] else "audit_only")
            if item_scope not in ("in_scope", "audit_only", "unclear") or (item_scope == "in_scope" and not e["in_scope"]):
                raise ValueError(f"Invalid evidence item scope for {key}: {item_scope}")
            item.update(
                technology_group="dna" if item["technology_category"] in DNA_TECH_CATEGORIES else item["technology_category"],
                item_scope=item_scope,
                item_scope_reason=scope_note.get("item_scope_reason", ""),
                analysis_eligible=(item_scope == "in_scope" and not meta["is_duplicate"]),
                documented_challenge_stages=challenge_note.get("documented_challenge_stages", "").split(),
                trial_objection=challenge_note.get("trial_objection", "unclear"),
                challenge_source=challenge_note.get("challenge_source", ""),
            )
        text_norm = norm_ws("\n".join(o.get("text", "") for o in rec.get("opinions", [])))
        q_ok, q_tot = verify_quotes(ev, text_norm)
        jsonl.append({"metadata": meta, "run": run, "extraction": e})
        if args.in_scope_only and not e.get("in_scope"):
            continue

        top = {k: v for k, v in e.items() if k != "evidence_items"}
        rulings.append({**meta, **top, **run,
                        "n_evidence_items": len(ev),
                        "tech_categories": sorted({i["technology_category"] for i in ev}),
                        "products": sorted({i["software_product"] for i in ev if i["software_product"]}),
                        "any_successfully_introduced": any(i["successfully_introduced"] in ("yes", "partial") for i in ev),
                        "quotes_verified": q_ok, "quotes_total": q_tot})
        for n, it in enumerate(ev, 1):
            items.append({"cluster_id": meta["cluster_id"], "canonical_cluster_id": meta["canonical_cluster_id"],
                          "is_duplicate": meta["is_duplicate"], "item_no": n, "caseName": meta["caseName"],
                          "court_id": meta["court_id"], "dateFiled": meta["dateFiled"],
                          "year": (meta["dateFiled"] or "")[:4],
                          "in_scope": e["in_scope"], "scope_category": e["scope_category"],
                          "jurisdiction_system": e["jurisdiction_system"],
                          "state_or_circuit": e["state_or_circuit"], "court_level": e["court_level"],
                          "procedural_posture": e["procedural_posture"],
                          "source_collection": meta["source_collection"],
                          **it,
                          "quote_verified": all(q.get("verified") for q in it.get("key_quotes", [])),
                          "url": meta["url"]})

    if scope_notes or challenge_notes:
        raise ValueError(f"Evidence review refers to missing rows: {sorted(scope_notes.keys() | challenge_notes.keys())}")
    top_cols = [k for k in EXTRACTION_SCHEMA["properties"] if k != "evidence_items"]
    ruling_cols = META_COLS + top_cols + ["n_evidence_items", "tech_categories", "products",
                                          "any_successfully_introduced", "quotes_verified", "quotes_total"] + RUN_COLS
    item_cols = ["cluster_id", "canonical_cluster_id", "is_duplicate", "item_no", "caseName", "court_id", "dateFiled", "year", "in_scope",
                 "scope_category", "jurisdiction_system", "state_or_circuit", "court_level",
                 "procedural_posture", "source_collection"] + list(ITEM_EXPORT_COLS) + list(EVIDENCE_ITEM["properties"]) + ["quote_verified", "url"]

    write_csv(OUTPUT_DIR / "rulings.csv", rulings, ruling_cols)
    write_csv(OUTPUT_DIR / "evidence_items.csv", items, item_cols)
    write_csv(OUTPUT_DIR / "challenge_coverage.csv", challenge_coverage(items),
              ["group_by", "label", "total", "documented_challenge", "documented_no_objection", "unknown", "unknown_share"])
    write_csv(OUTPUT_DIR / "not_coded.csv", not_coded, META_COLS + ["status", "error", "keyword_hits"])
    write_csv(OUTPUT_DIR / "codebook.csv", codebook_rows(), ["level", "field", "type", "allowed_values", "description"])
    with open(OUTPUT_DIR / "dataset.jsonl", "w", encoding="utf-8") as f:
        for r in jsonl:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    new_count = refresh_review(OUTPUT_DIR / "review.csv", rulings, items)

    n_in = sum(1 for r in jsonl if r["extraction"].get("in_scope"))
    print(f"Coded decisions: {len(jsonl)} ({n_in} in scope). Rulings rows: {len(rulings)}. "
          f"Evidence items: {len(items)}. Not coded: {len(not_coded)}. "
          f"Review sheet: {len(rulings)} current rows, including {new_count} new rows.\nOutput: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
