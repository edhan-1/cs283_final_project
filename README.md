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

The script checks the archive’s SHA-256 checksums, applies the documented ruling and evidence-item eligibility rules, and recomputes the summaries. It checks the counts against the manifest and the challenge table against the archived comparison. Results are written to `results/reproduced/`. Use `--output-dir PATH` to choose a different directory.

| Reported result | Output or source |
| --- | --- |
| Corpus construction counts, analytic sample, and trial/appellate breakdown | `summary.json` |
| Ruling counts by filing year, court level, jurisdiction, or collection | `ruling_counts.csv` |
| Evidence counts by technology, product, admissibility standard, or outcome | `evidence_counts.csv` |
| Documented challenges, documented absence of objection, and unknown status | `challenge_coverage.csv` |
| Interactive charts, filters, and evidence passages | [Standalone dashboard](dashboard-site/dist/index.html) |
| Exact CourtListener queries and supplemental source register | `audit/opinion_search_state.json` and `audit/supplemental_sources.csv` inside the release archive |

The analysis is deterministic and uses no random seed, network access, or GPU. A standard laptop is sufficient. Allow approximately 15 MB for the uncompressed release and generated results. The offline run takes under one second on the machine used to check the submission.

This command reproduces the descriptive findings from the versioned annotations. The original search and annotation workflow required a live legal database, source retrieval, and review decisions. Search results and annotation outputs can vary on a new run. The archived data, eligibility rules, and audit tables fix those inputs for the reported analysis.

## Repository structure

| Path | Purpose |
| --- | --- |
| `scripts/reproduce.py`, `analysis_tables.py` | Offline analysis and shared tabulation logic |
| `data/releases/2026-12-03/` | Frozen corpus, source audit, and manifest |
| `dashboard-site/dist/index.html` | Interactive visualization |
| `search.py`, `queries.py`, `fetch.py`, `fallback.py` | Search configuration, retrieval, and source recovery |
| `schema.py`, `ANNOTATION.md`, `export.py` | Annotation rules, schema, and working-data export |

## Collecting and annotating new records

The scripts use Python 3. Install the dependencies in a virtual environment. Copy `.env.example` to `.env` and supply your CourtListener token before making requests.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python search.py --dry-run
.venv/bin/python status.py
```

Run `search.py` to collect candidates and `fetch.py` to download the opinions. Use `fallback.py` or `add_text.py` to recover missing text. The scripts save local state under `data/` and cache CourtListener responses.

Use `next_batch.py` to prepare decisions for annotation. The [annotation protocol](ANNOTATION.md) and [schema](schema.py) describe the scope and fields. Validate and save individual codings with `save_coding.py`. Run `export.py` to regenerate the analysis tables from the working opinions and annotations. Use `dedupe.py` to inspect proposed duplicate groupings.
