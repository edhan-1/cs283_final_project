# Algorithmic evidence corpus

**Frozen December 3, 2026**

The corpus covers U.S. criminal rulings on software-generated inferences offered at trial to identify or link a defendant. The release preserves the coded corpus, supporting passages, source links, and records used to audit eligibility.

| Deciding court | Distinct in-scope rulings | Eligible evidence items |
| --- | ---: | ---: |
| Trial | 26 | 26 |
| Intermediate appellate | 204 | 216 |
| Court of last resort | 28 | 28 |
| **Total** | **258** | **270** |

Of the 270 eligible items, 181 have a documented challenge, 4 have a documented absence of an objection, and 85 have unknown challenge status. The unknown share is 31.5%.

## Search and coverage

The original CourtListener opinion search was completed on November 30, 2026, with a configured filing window from January 1, 2010 through December 31, 2026. It yielded 1,462 records. The targeted trial-court review was frozen on December 3, 2026. It added 15 source-linked trial orders found through GovInfo, RECAP attachments, court filings, and public copies of judicial text. Thirteen of those orders are in scope.

The trial supplement is a targeted sample of available records. Many evidentiary rulings are oral or appear only on dockets, and public trial-court coverage varies across jurisdictions. Report the trial and appellate results separately and treat the counts as descriptive of the recovered records.

## How to use the release

- Use `in_scope=True` and `is_duplicate=False` for ruling-level analysis. Use `analysis_eligible=True` for evidence-item analysis.
- Use `source_collection` to distinguish CourtListener opinion search records from supplemental trial orders. Supplemental records use stable local numeric IDs in `cluster_id` and retain their document URLs and docket identifiers.
- Use `challenge_coverage.csv` to report unknown challenge status alongside documented challenges and documented absence of objections. A pretrial order can establish authorization or exclusion, while actual presentation to the factfinder may remain unknown.
- Use the included dashboard to browse coded categories, filter results, and open evidence passages and source documents.

## Changes and unresolved sources

This release applies 25 reviewed technology-field corrections, assigns the new automated license plate recognition category to 109 items, and links the two copies of the March 2018 Morgan district order. The distinct 2022 Morgan appeal remains in the analysis.

Bullard and Pena are available as audit records. Their orders describe rulings on ShotSpotter evidence and leave its role in linking the defendants to the shootings unestablished. The Pena trial transcript or proffer remains a source lead. The Oldman order and the Johnson and Gibbs merits records remain open in the accompanying source audit. Unresolved project conventions remain documented in the repository audit.

The archive includes the verified analysis files, source-correction logs, and standalone dashboard. The manifest lists the files and their SHA-256 checksums.

## Public edition

This repository edition omits annotation-run identifiers and generalizes the names of two tools in audit records. Ellipses indicate omissions in the affected passages. The analysis sample, counts, scope decisions, and links to source documents are preserved. The manifest records checksums for this edition.
