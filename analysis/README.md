# Analysis code: Precedent Over Proof

This folder reproduces every quantitative result in *Precedent Over Proof: How U.S. Criminal Courts Assess the Reliability of Algorithmic Evidence* (Edward Han and Stella Wu, CS283, Stanford University). It uses the corpus release frozen on December 3, 2026.

## Contents

```
analysis/
├── analysis.py              # runs every analysis in Sections 4.1–4.5 and Appendix B
├── requirements.txt
├── data/
│   ├── evidence_items.csv   # coded evidence items exported from the corpus
│   ├── direction_codes.csv  # credited / rejected / unclear label for each reliability concern
│   └── other_recodes.csv    # recoded categories for items originally coded "other"
└── outputs/                 # written by analysis.py
    ├── results_summary.txt  # every figure cited in the Results section
    ├── table_B1_mcnemar.csv # Appendix B, Table B1
    ├── table_B2_reasons.csv # Appendix B, Table B2 (with Wilson intervals)
    └── table_B3_direction.csv # Appendix B, Table B3
```

## How to run

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python analysis.py
```

The results in the paper were produced with Python 3.13.18, pandas 3.0.5, SciPy 1.18.1, and statsmodels 0.15.0.

## Definitions

- **Primary sample (R, n = 123).** Eligible items with `challenge_raised == "yes"` whose `challenge_grounds` include `reliability_daubert_rule_702`, `general_acceptance_frye`, or `outside_validated_parameters`.
- **S (deference reasons).** The court relied on at least one of `prior_judicial_acceptance`, `government_or_lab_adoption`, `expert_qualifications`, `goes_to_weight_not_admissibility`, or `cross_examination_and_contrary_evidence_adequate`.
- **D (Daubert factors other than general acceptance).** The court relied on at least one of `testability`, `developmental_or_internal_validation_studies`, `peer_reviewed_publications`, `known_or_potential_error_rate`, or `standards_controlling_operation`. A factor whose concern the court credited, meaning it found the factor unsatisfied, does not count as reliance.
- **Confirmatory test.** One-sided exact McNemar test that items relying only on S outnumber items relying only on D. The test is reported with a Newcombe (1998) paired interval for the difference in proportions and Wilson intervals for each proportion.
- **Sensitivity analyses.** The test is repeated with *People v. Hardy* (three opinions) counted once, with one item per opinion, without DNA technologies, with only items decided under a named standard, and with all 181 contested items.

## Provenance

Language models assisted with coding, as described in Section 3.1 of the paper. Claude (Anthropic) generated the first-pass direction labels in `direction_codes.csv` and the recoded categories in `other_recodes.csv`, working from the coded reasoning summaries and verified quotations; Section 3.2 describes how the authors reviewed them.
