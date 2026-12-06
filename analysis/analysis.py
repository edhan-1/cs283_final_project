"""Reproduces every quantitative result reported in
"Precedent Over Proof: How U.S. Criminal Courts Assess the Reliability of Algorithmic Evidence"
(Han & Wu, CS283, Stanford). Corpus release frozen December 3, 2026.

Inputs (in data/):
    evidence_items.csv   coded evidence items exported from the corpus
    direction_codes.csv  credited / rejected / unclear label for each reliability concern
    other_recodes.csv    recoded categories for items coded "other"

Usage:
    pip install -r requirements.txt
    python analysis.py

Outputs (in outputs/):
    results_summary.txt        every figure cited in Sections 4.1-4.5
    table_B1_mcnemar.csv       Appendix B, Table B1
    table_B2_reasons.csv       Appendix B, Table B2 (with Wilson intervals)
    table_B3_direction.csv     Appendix B, Table B3
"""
import math
from pathlib import Path

import pandas as pd
from scipy.stats import binomtest
from statsmodels.stats.proportion import proportion_confint

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)

# ---------------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------------
df = pd.read_csv(DATA / "evidence_items.csv")
e = df[df.analysis_eligible == True].copy()  # noqa: E712  (column holds booleans)
e["key"] = e.cluster_id.astype(str) + "/" + e.item_no.astype(str)
e["toks"] = e.reasoning_factors.fillna("").apply(
    lambda x: {t.strip() for t in x.split(";") if t.strip()})

dirc = pd.read_csv(DATA / "direction_codes.csv", dtype=str)
dirc["key"] = dirc.cluster_id + "/" + dirc.item_no
rec = pd.read_csv(DATA / "other_recodes.csv", dtype=str)
rec["key"] = rec.cluster_id + "/" + rec.item_no

credited = dirc[dirc.direction == "credited"].groupby("key").code.apply(set).to_dict()
newcodes = rec.groupby("key").new_code.apply(set).to_dict()
e["credited"] = e.key.map(credited).apply(lambda v: v if isinstance(v, set) else set())
e["new"] = e.key.map(newcodes).apply(lambda v: v if isinstance(v, set) else set())
# Replace the residual "other" code with the recoded categories (Section 3.2).
e["toks2"] = e.apply(lambda r: (r.toks - {"other"}) | r.new if "other" in r.toks else r.toks, axis=1)

# ---------------------------------------------------------------------------
# Indicators (Section 3.2)
# ---------------------------------------------------------------------------
S_CODES = {"prior_judicial_acceptance", "government_or_lab_adoption", "expert_qualifications",
           "goes_to_weight_not_admissibility", "cross_examination_and_contrary_evidence_adequate"}
D_CODES = {"testability", "developmental_or_internal_validation_studies", "peer_reviewed_publications",
           "known_or_potential_error_rate", "standards_controlling_operation"}

e["S"] = e.toks2.apply(lambda s: bool(s & S_CODES))
# A Daubert factor the court found unsatisfied (a credited concern) is not reliance on it.
e["D"] = e.apply(lambda r: bool((r.toks2 & D_CODES) - r.credited), axis=1)
# Naive coding: every mention counts as reliance (Section 4.2 comparison).
e["D_naive"] = e.toks2.apply(lambda s: bool(s & D_CODES))

# ---------------------------------------------------------------------------
# Samples
# ---------------------------------------------------------------------------
con = e[e.challenge_raised == "yes"]
REL = "reliability_daubert_rule_702|general_acceptance_frye|outside_validated_parameters"
R = con[con.challenge_grounds.fillna("").str.contains(REL)].copy()

is_trial = R.court_level == "trial"
is_fed = R.jurisdiction_system == "federal"
FRYE = {"frye", "frye_plus_or_hybrid"}
DAUBERT = {"daubert_fre_702", "state_daubert_equivalent"}
NAMED = FRYE | DAUBERT | {"other_state_test"}

# People v. Hardy (2021): three successive opinions in one appeal; keep the first.
hardy_keys = R[R.caseName.fillna("").str.contains("Hardy") & (R.technology_group == "gunshot_detection")] \
    .sort_values("dateFiled").key.tolist()
R_hardy1 = R[~R.key.isin(hardy_keys[1:])]


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------
def wilson(k, n):
    lo, hi = proportion_confint(k, n, method="wilson")
    return k / n, lo, hi


def fmt(k, n):
    p, lo, hi = wilson(k, n)
    return f"{p:.0%} [{lo * 100:.0f}, {hi * 100:.0f}]"


def newcombe_paired(a, b, c, d):
    """Newcombe (1998) method 10 interval for p1 - p2 with paired data.
    p1 = (a + b) / n is the share with S; p2 = (a + c) / n is the share with D."""
    n = a + b + c + d
    p1, p2 = (a + b) / n, (a + c) / n
    l1, u1 = proportion_confint(a + b, n, method="wilson")
    l2, u2 = proportion_confint(a + c, n, method="wilson")
    margins = (a + b) * (c + d) * (a + c) * (b + d)
    num = a * d - b * c
    phi = 0.0 if margins == 0 else (max(num - n / 2, 0) if num > 0 else num) / math.sqrt(margins)
    dlt = p1 - p2
    lower = dlt - math.sqrt((p1 - l1) ** 2 - 2 * phi * (p1 - l1) * (u2 - p2) + (u2 - p2) ** 2)
    upper = dlt + math.sqrt((u1 - p1) ** 2 - 2 * phi * (u1 - p1) * (p2 - l2) + (p2 - l2) ** 2)
    return dlt, lower, upper


def mcnemar(sub, name, dcol="D"):
    """One-sided exact McNemar test that S-only items outnumber D-only items."""
    S, D = sub.S, sub[dcol]
    n = len(sub)
    a, b = int((S & D).sum()), int((S & ~D).sum())
    c, d = int((~S & D).sum()), int((~S & ~D).sum())
    p = binomtest(b, b + c, 0.5, alternative="greater").pvalue if b + c else float("nan")
    dlt, lo, hi = newcombe_paired(a, b, c, d)
    return {"sample": name, "n": n, "S": fmt(a + b, n), "D": fmt(a + c, n),
            "S_only": b, "D_only": c, "both": a, "neither": d,
            "p_one_sided": "< .001" if p < .001 else f"{p:.2f}",
            "S_minus_D_pp": f"{dlt * 100:+.0f} [{lo * 100:+.0f}, {hi * 100:+.0f}]"}


# ---------------------------------------------------------------------------
# Table B1: confirmatory test and sensitivity analyses (Sections 4.2-4.3)
# ---------------------------------------------------------------------------
b1 = pd.DataFrame([
    mcnemar(R, "Reliability challenges"),
    mcnemar(R_hardy1, "Hardy counted once"),
    mcnemar(R[~is_trial & ~is_fed], "State appellate"),
    mcnemar(R[~is_trial & is_fed], "Federal appellate"),
    mcnemar(R[is_trial], "Trial"),
    mcnemar(R.drop_duplicates("canonical_cluster_id"), "One item per opinion"),
    mcnemar(R[R.technology_group != "dna"], "Excluding DNA"),
    mcnemar(R[R.admissibility_standard.isin(NAMED)], "Named standard applied"),
    mcnemar(con, "All contested items"),
])
b1.to_csv(OUT / "table_B1_mcnemar.csv", index=False)

app = R[~is_trial]
by_standard = pd.DataFrame([
    mcnemar(app[app.admissibility_standard.isin(FRYE)], "Appellate, Frye or hybrid"),
    mcnemar(app[app.admissibility_standard.isin(DAUBERT)], "Appellate, Daubert-type"),
    mcnemar(app[~app.admissibility_standard.isin(FRYE | DAUBERT)], "Appellate, other or none"),
])
naive = mcnemar(R, "Naive coding (every mention = reliance)", dcol="D_naive")

# ---------------------------------------------------------------------------
# Table B2: reasons by court level
# ---------------------------------------------------------------------------
B2_ORDER = ["developmental_or_internal_validation_studies", "general_acceptance", "peer_reviewed_publications",
            "known_or_potential_error_rate", "testability", "standards_controlling_operation",
            "prior_judicial_acceptance", "government_or_lab_adoption", "expert_qualifications",
            "goes_to_weight_not_admissibility", "cross_examination_and_contrary_evidence_adequate",
            "fit_to_facts_of_case", "harmless_given_other_evidence", "outside_validated_conditions",
            "pcast_or_nrc_reports"]
codes_present = sorted(set().union(*R.toks2))
order = [c for c in B2_ORDER if c in codes_present] + [c for c in codes_present if c not in B2_ORDER]
b2 = []
for code in order:
    row = {"code": code}
    for label, sub in [("appellate", R[~is_trial]), ("trial", R[is_trial]), ("all", R)]:
        k = int(sub.toks2.apply(lambda s: code in s).sum())
        row[f"{label}_n"] = k
        row[label] = fmt(k, len(sub))
    b2.append(row)
pd.DataFrame(b2).to_csv(OUT / "table_B2_reasons.csv", index=False)

# ---------------------------------------------------------------------------
# Table B3 and Section 4.4: direction of reliability concerns
# ---------------------------------------------------------------------------
dirc_c = dirc[dirc.key.isin(con.key)]
b3 = pd.crosstab(dirc_c.code, dirc_c.direction, margins=True, margins_name="Total")
b3.to_csv(OUT / "table_B3_direction.csv")

hardy_all = e[e.caseName.fillna("").str.contains("Hardy") & (e.technology_group == "gunshot_detection")] \
    .sort_values("dateFiled").key.tolist()
dirc_h1 = dirc_c[~dirc_c.key.isin(hardy_all[1:])]

ADVERSE = {"excluded", "excluded_in_part", "admission_error_harmless", "admission_error_reversible",
           "remanded_for_admissibility_hearing", "exclusion_affirmed_on_appeal"}
UPHELD = {"admitted_after_challenge", "admitted_with_limitations", "admission_affirmed_on_appeal",
          "admitted_unchallenged"}
items = dirc_h1.merge(e[["key", "caseName", "outcome", "toks2", "D"]], on="key")
per_item = items.groupby("key").agg(any_credited=("direction", lambda s: (s == "credited").any()),
                                    outcome=("outcome", "first"), case=("caseName", "first"),
                                    toks2=("toks2", "first"), D=("D", "first"))
cred = per_item[per_item.any_credited]
cred_adverse = cred[cred.outcome.isin(ADVERSE)]
# Items with at least one rejected concern and none credited (Section 4.4).
has_rejected = per_item.index.isin(dirc_h1[dirc_h1.direction == "rejected"].key)
rej = per_item[~per_item.any_credited & has_rejected]

# ---------------------------------------------------------------------------
# Section 4.5: admission without reliability review
# ---------------------------------------------------------------------------
ROUTE = {"machine_output_not_hearsay_or_testimonial", "lay_or_authentication_foundation"}
# Contested items outside the primary sample whose objection was resolved on these grounds.
route = con[~con.key.isin(R.key) & con.toks2.apply(lambda s: bool(s & ROUTE))]
route_noreview = route[~route.D & route.outcome.isin(UPHELD)]
NEWC = ["machine_output_not_hearsay_or_testimonial", "lay_or_authentication_foundation", "procedural_bar",
        "hearing_or_expert_required", "statutory_admissibility", "operational_or_commercial_use",
        "unrelated_evidence_rule", "other"]

# ---------------------------------------------------------------------------
# Write summary
# ---------------------------------------------------------------------------
with open(OUT / "results_summary.txt", "w") as f:
    p = lambda *a: print(*a, file=f)  # noqa: E731
    p("== 4.1 Composition ==")
    p(f"Eligible items: {len(e)} | rulings: {e.canonical_cluster_id.nunique()} | contested: {len(con)} | "
      f"reliability challenges (R): {len(R)} from {R.canonical_cluster_id.nunique()} opinions")
    p(f"R filed {int(R.year.min())}-{int(R.year.max())}, median {int(R.year.median())}")
    p("Court level x jurisdiction:\n", pd.crosstab(R.court_level == "trial", R.jurisdiction_system).to_string())
    p("Technology:", R.technology_group.value_counts().to_dict())
    p("Offered by:", R.offered_by.value_counts().to_dict())
    p("Standard:", R.admissibility_standard.value_counts().to_dict())
    p("Trial outcomes:", R[is_trial].outcome.value_counts().to_dict())
    p("Appellate outcomes:", R[~is_trial].outcome.value_counts().to_dict())
    p("Hardy items in R:", hardy_keys)

    p("\n== 4.2 Confirmatory test and sensitivity analyses (Table B1) ==")
    p(b1.to_string(index=False))
    p("\nNaive coding:\n", pd.DataFrame([naive]).to_string(index=False))

    p("\n== 4.3 Appellate items by standard ==")
    p(by_standard.to_string(index=False))
    p("Prior judicial acceptance among appellate Frye items:",
      int(app[app.admissibility_standard.isin(FRYE)].toks2.apply(lambda s: "prior_judicial_acceptance" in s).sum()))
    p("\nTable B2:\n", pd.DataFrame(b2)[["code", "appellate", "trial"]].to_string(index=False))

    p("\n== 4.4 Direction of reliability concerns (Table B3) ==")
    p(f"Contested items with a concern: {dirc_c.key.nunique()} | labels: {len(dirc_c)}")
    p(b3.to_string())
    p("Counting Hardy once:", dirc_h1.direction.value_counts().to_dict())
    k, n = len(cred_adverse), len(cred)
    p(f"\nItems with a credited concern (Hardy once): {n}; excluded / error / remanded: {k} ({fmt(k, n)})")
    p("Credited-concern items and outcomes:\n", cred[["case", "outcome"]].to_string())
    p(f"\nItems with a rejected concern and none credited: {len(rej)}")
    p("  cite prior judicial acceptance:", int(rej.toks2.apply(lambda s: "prior_judicial_acceptance" in s).sum()))
    p("  cite weight or cross-examination:", int(rej.toks2.apply(
        lambda s: bool(s & {"goes_to_weight_not_admissibility",
                            "cross_examination_and_contrary_evidence_adequate"})).sum()))
    p("  also rely on a Daubert factor:", int(rej.D.sum()))

    p("\n== 4.5 / 3.2 Recoded 'other' and admission without reliability review ==")
    p(f"Recoded categories (all contested, n={len(con)}):",
      {c: int(con.toks2.apply(lambda s: c in s).sum()) for c in NEWC})
    p(f"Admitted via hearsay / confrontation / authentication / lay route with no Daubert-factor reliance: "
      f"{len(route_noreview)} items in {route_noreview.canonical_cluster_id.nunique()} rulings "
      f"(Weeden appears at two court levels, so 9 cases)")
    p(route_noreview[["caseName", "technology_category", "outcome"]].to_string(index=False))
    p("'other' remaining in primary sample:", int(R.toks2.apply(lambda s: "other" in s).sum()), "of", len(R))

print((OUT / "results_summary.txt").read_text())
