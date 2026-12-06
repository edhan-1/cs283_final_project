"""Extraction schema (doubles as the codebook) and the system prompt.

The JSON schema defines structured annotations. Field descriptions guide the reader when
coding, and export.py writes them to codebook.csv.

Bump PROMPT_VERSION whenever the schema or prompt changes; the save command records
it on every row so you can re-run stale extractions selectively.
"""
from __future__ import annotations

PROMPT_VERSION = "2026-12-03.2"

# ---- schema builders ---------------------------------------------------------
def _d(o, desc):
    if desc:
        o["description"] = desc
    return o


def S(desc=""):
    return _d({"type": "string"}, desc)


def B(desc=""):
    return _d({"type": "boolean"}, desc)


def E(values, desc=""):
    return _d({"type": "string", "enum": list(values)}, desc)


def A(item, desc=""):
    return _d({"type": "array", "items": item}, desc)


def O(props: dict, desc: str = ""):
    o = {"type": "object", "properties": props, "required": list(props),
         "additionalProperties": False}
    if desc:
        o["description"] = desc
    return o


YNU = ("yes", "no", "unclear")

TECH_CATEGORIES = (
    "probabilistic_genotyping",       # TrueAllele, STRmix, FST, LRmix, EuroForMix...
    "dna_database_matching",        # CODIS and other DNA profile database searches
    "other_dna_analysis",            # DNA allele calling and DNA software with unspecified methods
    "gunshot_detection",              # ShotSpotter / SoundThinking
    "facial_recognition",
    "ai_video_image_enhancement",
    "cybercheck",
    "ballistic_imaging_3d",           # 3D topography / VCM / Evofinder / IBIS / NIBIN correlation
    "cell_site_location_modeling",    # CAST drive-test, propagation models, CellHawk
    "automated_license_plate_recognition",
    "other_biometric_recognition",    # voice/speaker, gait
    "generic_ai_ml",
    "other_algorithmic",
)
DNA_TECH_CATEGORIES = ("probabilistic_genotyping", "dna_database_matching", "other_dna_analysis")

SCOPE_CATEGORIES = (
    "in_scope",
    "out_investigative_or_suppression_only",   # used for stop/arrest/warrant/PC, never trial evidence
    "out_discovery_only",                      # decided solely on discovery/source-code access
    "out_postconviction_or_ineffective_assistance",
    "out_civil_or_noncriminal",
    "out_sentencing_or_risk_assessment",
    "out_not_algorithmic",                     # e.g., traditional DNA stats done by hand, human-only comparison
    "out_mention_only",                        # technology named in passing; no ruling or discussion
    "out_date_range",
    "out_other",
)

OUTCOMES = (
    "admitted_after_challenge",
    "admitted_with_limitations",
    "admitted_unchallenged",
    "excluded",
    "excluded_in_part",
    "admission_affirmed_on_appeal",
    "admission_error_harmless",
    "admission_error_reversible",
    "exclusion_affirmed_on_appeal",
    "exclusion_reversed_on_appeal",
    "remanded_for_admissibility_hearing",
    "issue_waived_or_unpreserved",
    "not_reached",
    "unclear",
)

CHALLENGE_GROUNDS = (
    "reliability_daubert_rule_702",
    "general_acceptance_frye",
    "confrontation_clause",
    "due_process_source_code_access",
    "trade_secret_privilege",
    "hearsay",
    "authentication",
    "rule_403_prejudice_or_confusion",
    "relevance",
    "expert_qualifications",
    "outside_validated_parameters",
    "chain_of_custody_or_input_quality",
    "other",
)

REASONING_FACTORS = (
    "general_acceptance_in_relevant_community",
    "peer_reviewed_publications",
    "developmental_or_internal_validation_studies",
    "known_or_potential_error_rate",
    "standards_controlling_operation",
    "testability",
    "prior_judicial_acceptance",
    "government_or_lab_adoption",
    "goes_to_weight_not_admissibility",
    "cross_examination_and_contrary_evidence_adequate",
    "independent_corroboration_or_human_verification",
    "lack_of_source_code_or_black_box",
    "vendor_or_developer_bias",
    "outside_validated_conditions",
    "novelty_of_technique",
    "expert_qualifications",
    "pcast_or_nrc_reports",
    "fit_to_facts_of_case",
    "harmless_given_other_evidence",
    "other",
)

QUOTE = O({
    "quote": S("VERBATIM text copied exactly from the opinion (max ~60 words). Do not paraphrase, "
               "fix typos, or join non-adjacent sentences. Use \"...\" only for omissions inside one passage."),
    "supports": E(("outcome", "reasoning", "evidence_description", "challenge", "other"),
                  "What this quote evidences."),
})

EVIDENCE_ITEM = O({
    "technology_category": E(TECH_CATEGORIES, "Category of the software system."),
    "software_product": S("Product name and version as stated, e.g. 'TrueAllele Casework v25', "
                          "'STRmix v2.3.07', 'ShotSpotter Flex'. '' if unnamed."),
    "developer_or_vendor": S("e.g. 'Cybergenetics', 'ESR / NicheVision', 'SoundThinking', 'Global "
                             "Intelligence'. '' if not stated."),
    "method_type": E(("statistical_model", "machine_learning_or_neural_network",
                      "rule_based_or_signal_processing", "proprietary_unknown", "unclear"),
                     "How the system infers its output, as described in the opinion or as is well "
                     "established for the named product (PGS = statistical_model). Relevant to "
                     "whether it fits a Rule 707 'AI' definition."),
    "input_data": S("The data the software analyzed, e.g. 'low-template 3-person DNA mixture from "
                    "gun grip', 'acoustic sensor recordings', 'surveillance still of suspect'."),
    "inferred_fact": S("The fact the output inferred, e.g. 'likelihood ratio that defendant "
                       "contributed to mixture', 'location/time of gunfire', 'candidate identity "
                       "match', 'defendant's phone near scene'."),
    "specific_output": S("The concrete result as stated, e.g. 'LR of 4.9 quintillion', 'gunshots "
                         "at 1:42 a.m. within 25 m of X', 'top-ranked candidate'. '' if not stated."),
    "link_to_defendant": E(("identity", "presence_at_location", "possession_of_object",
                            "timing_or_sequence", "corroboration_only", "exculpatory", "unclear"),
                           "How the output connected (or disconnected) the defendant to the crime."),
    "offered_by": E(("prosecution", "defense", "unclear"), "Party that offered the output."),
    "stage_used": E(("trial_evidence", "pretrial_hearing_only", "investigative_only", "unclear"),
                    "Whether the output went to the factfinder at trial, or was only used at a "
                    "suppression/pretrial hearing or as an investigative lead."),
    "reached_factfinder": E(YNU, "Was the output actually presented to the jury/judge at trial?"),
    "sponsoring_witness": S("Name and role of the witness who presented the output, e.g. 'Dr. Mark "
                            "Perlin, Cybergenetics founder'. '' if none/unknown."),
    "witness_affiliation": E(("crime_lab_analyst", "vendor_or_developer", "independent_expert",
                              "law_enforcement_officer", "none", "unclear"),
                             "Affiliation of the sponsoring witness."),
    "human_verification": E(("yes", "no", "unclear"),
                            "Did a human examiner independently confirm or review the output "
                            "before trial (e.g. analyst confirmed facial recognition lead)?"),
    "challenge_raised": E(YNU, "Did any party challenge admission of this output?"),
    "challenge_grounds": A(E(CHALLENGE_GROUNDS, ""), "Grounds raised against the evidence. [] if none."),
    "admissibility_standard": E(("daubert_fre_702", "state_daubert_equivalent", "frye",
                                 "frye_plus_or_hybrid", "other_state_test", "none_applied", "unclear"),
                                "Test the court applied."),
    "hearing_held": E(YNU, "Was a Daubert/Frye/702 evidentiary hearing held?"),
    "source_code_requested": E(YNU, "Did the defense seek the source code?"),
    "source_code_disclosed": E(("yes", "no", "partial", "unclear", "not_applicable"),
                               "Was source code disclosed to the defense?"),
    "validation_evidence_cited": A(S(""), "Validation materials the court cited, e.g. 'developmental "
                                   "validation studies', 'SWGDAM guidelines', 'PCAST 2016 report', "
                                   "'NIST FRVT', 'peer-reviewed publications'. [] if none."),
    "outcome": E(OUTCOMES, "Disposition of THIS evidence item in THIS opinion. For appellate opinions "
                 "use the appellate outcomes (affirmed/harmless/reversible...)."),
    "successfully_introduced": E(("yes", "no", "partial", "unclear"),
                                 "Bottom line: did the output come in (or stay in) as evidence?"),
    "limitations_imposed": S("Limits on how the output could be presented, e.g. 'expert barred from "
                             "saying match', 'only inclusion statistic'. '' if none."),
    "reasoning_factors": A(E(REASONING_FACTORS, ""), "Factors the court actually relied on."),
    "court_reasoning": S("3-6 sentence summary of the court's reasoning on this item, including "
                         "standard of review on appeal."),
    "key_quotes": A(QUOTE, "1-4 verbatim quotes from the opinion that best support the outcome and "
                    "reasoning for this item."),
})

EXTRACTION_SCHEMA = O({
    "in_scope": B("True only if the opinion is a criminal case ruling (2010-2026) on, or discussing "
                  "the use at trial of, algorithmic output offered to identify or link a defendant, "
                  "per the scope definition."),
    "scope_category": E(SCOPE_CATEGORIES, "Primary scope classification."),
    "scope_reasoning": S("1-3 sentences explaining the scope decision, especially for borderline cases."),
    "defendant_names": A(S(""), "Defendant name(s) as in the caption."),
    "jurisdiction_system": E(("federal", "state", "military", "tribal", "other"), "Court system."),
    "state_or_circuit": S("State name for state courts; circuit or district for federal (e.g. "
                          "'Pennsylvania', '6th Cir.', 'W.D. Mich.')."),
    "court_level": E(("trial", "intermediate_appellate", "court_of_last_resort"), "Level of the deciding court."),
    "procedural_posture": E(("pretrial_admissibility_ruling", "ruling_during_trial", "post_trial_motion",
                             "direct_appeal", "interlocutory_appeal", "collateral_review", "other"),
                            "Posture of this decision."),
    "trial_occurred": E(YNU, "Had a trial occurred by the time of this decision?"),
    "trial_type": E(("jury", "bench", "not_yet_tried", "plea", "unclear"), "Type of trial."),
    "offenses": A(S(""), "Charged/convicted offenses, e.g. 'first-degree murder', 'felon in possession'."),
    "primary_offense_category": E(("homicide", "sexual_assault", "robbery", "assault", "weapons",
                                   "burglary_theft", "drugs", "other", "unclear"), "Most serious offense category."),
    "case_disposition": E(("affirmed", "reversed", "affirmed_in_part_reversed_in_part", "vacated_remanded",
                           "motion_granted", "motion_denied", "motion_granted_in_part", "dismissed", "other",
                           "unclear"), "Overall disposition of the decision."),
    "evidence_items": A(EVIDENCE_ITEM, "One entry per distinct algorithmic system/output discussed (e.g. "
                        "TrueAllele and STRmix in the same case = 2 items). Include items even when the "
                        "decision is out of scope, so scope boundaries can be audited. [] if none."),
    "ai_specific_discussion": S("Any discussion of AI-specific evidentiary concerns (proposed/revised "
                                "Rule 707, explainability, training data, bias, black-box). '' if none."),
    "cited_algorithmic_precedents": A(S(""), "Cases cited on algorithmic evidence admissibility, "
                                      "e.g. 'People v. Wakefield, 38 N.Y.3d 367 (2022)'. [] if none."),
    "separate_opinion_on_issue": S("Summary of any concurrence/dissent addressing the algorithmic "
                                   "evidence. '' if none or not provided."),
    "extraction_confidence": E(("high", "medium", "low"), "Your confidence in this coding overall."),
    "reviewer_flags": S("What a human reviewer should double-check (ambiguities, missing facts, "
                        "truncated/OCR text). '' if nothing."),
})


SYSTEM_PROMPT = """You are a legal research assistant coding court opinions for an empirical study of algorithmic evidence in U.S. criminal trials. You read one decision at a time and fill a fixed schema. A human researcher will review your coding against the opinion, so accuracy and traceability matter more than completeness: leave a field as '', [], or 'unclear' rather than guessing, and explain uncertainty in reviewer_flags.

<scope_definition>
We examine algorithmic evidence: output from a software system that infers a fact about the case from data, offered at a criminal trial to identify or link a defendant. Such output typically reaches the jury through an expert witness, and the court decides its admissibility, often after a Daubert or Frye challenge. This follows revised Rule 707's definition of artificial intelligence as a machine-based system that makes predictions, recommendations, or decisions for human-defined objectives (Breland, 2026). The corpus covers federal and state criminal rulings from 2010 to 2026. It consists largely of probabilistic genotyping software (e.g., TrueAllele, STRmix), which relies on statistical modeling rather than machine learning but is the most-litigated form of algorithmic forensic evidence, along with ShotSpotter gunshot detection, facial recognition, AI video enhancement, Cybercheck, and 3D ballistic imaging. We exclude rulings decided solely on discovery, such as Arteaga and Miles, and investigative uses that never reached trial.
</scope_definition>

<scope_rules>
In scope (in_scope = true):
- Trial-court admissibility rulings (Daubert, Frye, Rule 702, motions in limine) on algorithmic output in a criminal prosecution.
- Appellate review of whether the trial court erred in admitting or excluding such output.
- Decisions where the output was introduced at trial without an admissibility fight but the opinion discusses it substantively (e.g., sufficiency of the evidence, Confrontation Clause, harmless error).
- Borderline technologies (cell-site location modeling software, voice/gait/license-plate recognition, generic AI/ML, older DNA statistics tools such as FST or LRmix) count if they meet the definition above. Code their technology_category accurately so they can be filtered later.
- Classify a documented CODIS or equivalent DNA database hit as dna_database_matching. Use other_dna_analysis for allele calling or case-specific software analysis of DNA when probabilistic genotyping and database matching are unspecified. An FBI-supplied program alone does not establish use of CODIS. Apply the same trial-use and reliance criteria to all DNA categories.
- Use automated_license_plate_recognition for a documented automated plate-reader system. Record what the decision establishes about the plate read, lookup, alert, or image. A family tag alone does not establish that a software-generated result was used in court.

Out of scope (in_scope = false, pick the best scope_category):
- Output used only to justify a stop, arrest, search, or warrant (Fourth Amendment suppression) or only as an investigative lead that never reached the factfinder: out_investigative_or_suppression_only.
- Decided solely on discovery or source-code access with no admissibility or trial-use ruling: out_discovery_only.
- Ineffective-assistance or other post-conviction claims (habeas, PCR) as the sole basis: out_postconviction_or_ineffective_assistance. If a collateral-review decision also directly reviews the admission itself, it is in scope.
- Civil cases, sentencing risk assessments, breath-test devices and other tools that do not identify or link a defendant to the crime.
- Keep case-specific software output offered solely to establish a scene fact, such as that a shooting occurred in a public place, as out_other if the order leaves its role in identifying or linking the defendant unestablished. Record the ruling on the tool as an audit item.
- Human-only forensic comparisons or hand-calculated statistics with no software inference: out_not_algorithmic.
- The technology is named only in passing (e.g., "police responded to a ShotSpotter alert") with no ruling or discussion of it as evidence: out_mention_only.
</scope_rules>

<coding_rules>
- Code what THIS decision says and decides. Do not import facts about the case from outside knowledge. You may use general knowledge only to fill method_type and developer_or_vendor for well-known products.
- One evidence item per distinct software system/output. If several outputs from the same product (e.g., several STRmix likelihood ratios) were treated together, use one item and describe them in specific_output.
- For appellate opinions, 'outcome' is the appellate holding on the item (e.g., admission_affirmed_on_appeal, admission_error_harmless). 'successfully_introduced' is the bottom line of whether the output came in at trial and stayed in.
- key_quotes must be copied verbatim from the provided text; they will be checked automatically by string matching. Prefer quotes stating the holding and the decisive reasoning.
- If the text appears truncated, garbled by OCR, or is only a summary order, say so in reviewer_flags and lower extraction_confidence.
</coding_rules>"""


def validate(obj, spec=None, path="$") -> list[str]:
    """Minimal validator for EXTRACTION_SCHEMA. Returns a list of error strings."""
    spec = spec or EXTRACTION_SCHEMA
    t, errs = spec["type"], []
    if t == "object":
        if not isinstance(obj, dict):
            return [f"{path}: expected object"]
        props = spec["properties"]
        errs += [f"{path}: missing '{k}'" for k in spec["required"] if k not in obj]
        errs += [f"{path}: unknown field '{k}'" for k in obj if k not in props]
        for k, v in obj.items():
            if k in props:
                errs += validate(v, props[k], f"{path}.{k}")
    elif t == "array":
        if not isinstance(obj, list):
            return [f"{path}: expected array"]
        for i, v in enumerate(obj):
            errs += validate(v, spec["items"], f"{path}[{i}]")
    elif t == "string":
        if not isinstance(obj, str):
            return [f"{path}: expected string"]
        if "enum" in spec and obj not in spec["enum"]:
            errs.append(f"{path}: '{obj}' not in {list(spec['enum'])}")
    elif t == "boolean" and not isinstance(obj, bool):
        errs.append(f"{path}: expected true/false")
    return errs


def blank_template() -> dict:
    """Skeleton showing every field (for the in-session coding workflow)."""
    def fill(spec):
        if spec["type"] == "object":
            return {k: fill(v) for k, v in spec["properties"].items()}
        if spec["type"] == "array":
            return [fill(spec["items"])] if spec["items"]["type"] == "object" else []
        if spec["type"] == "boolean":
            return False
        return spec["enum"][-1] if "enum" in spec else ""
    return fill(EXTRACTION_SCHEMA)
