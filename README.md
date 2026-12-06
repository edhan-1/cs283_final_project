# Algorithmic evidence in U.S. criminal trials

This project studies how courts treat software-generated inferences offered at criminal trials to identify a defendant or establish or contest a link to the alleged offense. The corpus covers published and unpublished rulings located through CourtListener opinion searches and a targeted review of publicly available trial orders.

## Dataset

The [December 3, 2026 corpus archive](data/releases/2026-12-03/algorithmic-evidence-corpus-2026-12-03-public.zip) contains ruling and evidence-item tables, a codebook, source audit tables, and a standalone dashboard. The analysis contains 258 distinct rulings and 270 eligible evidence items. The [release notes](data/releases/2026-12-03/README.md) describe the sampling and filters. The [manifest](data/releases/2026-12-03/manifest.json) gives the release counts and file checksums.

The source records come from CourtListener’s opinion collection, the RECAP Archive, GovInfo’s U.S. Courts Opinions collection, and other public copies linked in the corpus. [CourtListener case-law documentation](https://wiki.free.law/c/courtlistener/help/api/rest/v4/case-law) · [RECAP documentation](https://wiki.free.law/c/courtlistener/help/api/rest/v4/pacer-data) · [GovInfo collection documentation](https://www.govinfo.gov/help/uscourts)

Judicial opinions are generally public domain. Court filings and exhibits can contain third-party material. The archive includes derived annotations and selected supporting passages. The project code and derived annotations have no separately declared reuse license. [CourtListener terms and copyright policy](https://wiki.free.law/c/terms/courtlistener/courtlistenercom-terms-of-service-and-policies) · [GovInfo public-domain and copyright notice](https://www.govinfo.gov/about/policies)

Open the extracted `dashboard/index.html` or the repository copy at `dashboard-site/dist/index.html` in a browser. Use **View evidence** to see supporting passages and original court links.

## Reproduce the results

From the repository root, run the following command with Python 3.10 or newer. It runs offline using the Python standard library.

```sh
python3 -m scripts.reproduce
```

The script checks the archive’s SHA-256 checksums, applies the documented ruling and evidence-item eligibility rules, and recomputes the summaries. It checks the counts against the manifest and the challenge table against the archived comparison. The script writes new outputs to `results/reproduced/`. The [reference results](results/reference/) are checked in for comparison. Use `--output-dir PATH` to choose a different directory.

| Reported result | Output or source |
| --- | --- |
| Corpus construction counts, analytic sample, and trial/appellate breakdown | [summary.json](results/reference/summary.json) |
| Ruling counts by filing year, court level, jurisdiction, or collection | [ruling_counts.csv](results/reference/ruling_counts.csv) |
| Evidence counts by technology, product, admissibility standard, or outcome | [evidence_counts.csv](results/reference/evidence_counts.csv) |
| Documented challenges, documented absence of objection, and unknown status | [challenge_coverage.csv](results/reference/challenge_coverage.csv) |
| Full corpus by legal standard, stage, and evidentiary disposition | [admissibility_by_standard_and_stage.csv](results/reference/admissibility_by_standard_and_stage.csv) |
| Party showings and court treatment of reliability arguments by legal standard and stage | [reliability_arguments_by_standard_and_stage.csv](results/reference/reliability_arguments_by_standard_and_stage.csv) |
| Paired reliability-argument counts under Daubert and state equivalents | [reliability_pairs.csv](results/reference/reliability_pairs.csv) |
| Court credit when only one argument is documented | [single_reliability_arguments.csv](results/reference/single_reliability_arguments.csv) |
| Out-of-range concerns and jury items with hearsay or authentication rulings | [evidentiary_rulings_audit_counts.csv](results/reference/evidentiary_rulings_audit_counts.csv) |
| Interactive charts, filters, and evidence passages | [Standalone dashboard](dashboard-site/dist/index.html) |
| Exact CourtListener queries and supplemental source register | `audit/opinion_search_state.json` and `audit/supplemental_sources.csv` inside the release archive |

The analysis is deterministic and uses no random seed, network access, or GPU. A standard laptop is sufficient. Allow approximately 15 MB for the uncompressed release and generated results. The offline run takes under one second on the machine used to check the submission.

This command reproduces the descriptive findings from the versioned annotations. The original search and annotation workflow required a live legal database, source retrieval, and review decisions. Search results and annotation outputs can vary on a new run. The archived data, eligibility rules, and audit tables fix those inputs for the reported analysis.

## Repository structure

| Path | Purpose |
| --- | --- |
| `src/` | Reusable retrieval, query construction, annotation schema, deduplication, and tabulation code |
| `scripts/` | Commands for preparing source data, saving annotations, exporting tables, and reproducing results |
| `configs/` | Frozen input selection and court-level and outcome groupings |
| `results/reference/` | Reference tables and summary generated by the reproduction command |
| `data/releases/2026-12-03/` | Frozen corpus, source audit, and manifest |
| `dashboard-site/dist/index.html` | Interactive visualization |

The project uses descriptive analysis of court rulings. The checked-in configuration specifies the corpus and reporting categories.

## General acceptance and empirical validation

The [reliability annotations](data/annotations/reliability_arguments.csv) supplement the frozen corpus. The descriptive tables include all 270 eligible items. The argument review covers the 181 items with a documented challenge. It used the complete available decision texts, one session per decision within each review pass with tools disabled, and checked the supporting passages against the working copies. The [annotation protocol](ANNOTATION.md#reliability-arguments) defines the argument-level codes and links to the review instructions.

```sh
python3 -m scripts.reproduce_reliability
```

This offline command writes the reliability and evidentiary audit tables above to `results/reproduced/`. It takes about a second with the same setup as the descriptive reproduction. The stage rows count evidence items. A case may contribute separate trial and appellate rulings. A court can credit an argument even when its opinion leaves who presented it unclear. For each argument, the table reports all court treatment and also shows the subset with documented proponent presentation.

The paired comparison covers the 54 items evaluated under federal *Daubert*/Rule 702 or a state equivalent. It yielded 7 complete trial pairs and 11 complete appellate pairs. The pooled analysis retained the earliest eligible pair per prosecution. Among those 17 pairs, courts credited both arguments in 15 and rejected both in 2. With zero discordant pairs, the table reports descriptive counts. The *Frye*, hybrid, and other state-law results are reported in their own strata.

Among the 48 challenged items in the *Frye* stratum, courts credited general acceptance in 19 and empirical validation in 12. In 6 items, the court used validation to support general acceptance, with 3 at trial and 3 on appeal. For example, the New York Court of Appeals in *Wakefield* pointed to studies that produced reproducible results on known samples. In *Rochat*, the New Jersey appellate court found the offered internal validation and subcommittee approval insufficient to establish broad acceptance. [People v. Wakefield](https://www.courtlistener.com/opinion/6462755/the-people-v-john-wakefield/) · [State v. Rochat](https://www.courtlistener.com/opinion/6246372/state-of-new-jersey-v-daniel-rochat-13-07-1002-bergen-county-and/)

The single-argument table counts items with one documented proponent argument. Its `confirmed_only` rows are the subset for which the decision expressly establishes that the proponent omitted the other argument. The percentage divides the credited count by the sum of credited and rejected items. The table also reports unresolved court responses, so readers can see how much of each sample the percentage covers. Court credit measures the court’s treatment of the argument itself. The breakdowns by standard and stage show which rulings contribute to the overall percentages.

In the [evidentiary rulings audit](data/annotations/evidentiary_rulings_audit.csv), the validation limit weighed against admission in 6 of 8 items tagged for outside-range reasoning. Among 28 items with a coded hearsay or authentication challenge, 21 had documented presentation to a jury. Of those, 10 had an operative merits ruling under one of those rules, and 2 more had an alternative merits discussion. The [audit protocol](ANNOTATION.md#evidentiary-rulings-audit) describes the screens.

## Collecting and annotating new records

The scripts use Python 3. Install the dependencies in a virtual environment. Copy `.env.example` to `.env` and supply your CourtListener token before making requests.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m scripts.search --dry-run
.venv/bin/python -m scripts.status
```

Run `python -m scripts.search` to collect candidates and `python -m scripts.fetch` to download the opinions. Use `python -m scripts.fallback` or `python -m scripts.add_text` to recover missing text. The scripts save local state under `data/` and cache CourtListener responses.

Use `python -m scripts.next_batch` to prepare decisions for annotation. The [annotation protocol](ANNOTATION.md) and [schema](src/schema.py) describe the scope and fields. Validate and save individual codings with `python -m scripts.save_coding`. Run `python -m scripts.export` to regenerate the analysis tables from the working opinions and annotations. Use `python -m src.dedupe` to inspect proposed duplicate groupings.
