# Algorithmic evidence in U.S. criminal trials

This project studies how courts treat software-generated inferences offered at criminal trials to identify a defendant or establish or contest a link to the alleged offense. The corpus covers published and unpublished rulings located through CourtListener opinion searches and a targeted review of publicly available trial orders.

## Dataset

The [December 3, 2026 corpus archive](data/releases/2026-12-03/algorithmic-evidence-corpus-2026-12-03-public.zip) contains ruling and evidence-item tables, a codebook, source audit tables, and a standalone dashboard. The analysis contains 258 distinct rulings and 270 eligible evidence items. The [release notes](data/releases/2026-12-03/README.md) describe the sampling and filters. The [manifest](data/releases/2026-12-03/manifest.json) gives the release counts and file checksums.

Open the extracted `dashboard/index.html` or the repository copy at `dashboard-site/dist/index.html` in a browser. Use **View evidence** to see supporting passages and original court links.

## Collection and annotation

The scripts use Python 3. Install the dependencies in a virtual environment. Copy `.env.example` to `.env` and supply your CourtListener token before making requests.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python search.py --dry-run
.venv/bin/python status.py
```

Run `search.py` to collect candidates and `fetch.py` to download the opinions. Use `fallback.py` or `add_text.py` to recover missing text. The scripts save local state under `data/` and cache CourtListener responses.

Use `next_batch.py` to prepare decisions for annotation. The [annotation protocol](ANNOTATION.md) and [schema](schema.py) describe the scope and fields. Validate and save individual codings with `save_coding.py`. Run `export.py` to regenerate the analysis tables from the working opinions and annotations. Use `dedupe.py` to inspect proposed duplicate groupings.
