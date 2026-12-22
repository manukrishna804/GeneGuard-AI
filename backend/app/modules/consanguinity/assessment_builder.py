from __future__ import annotations

from typing import List, Optional

from .bayesian_priors import (
    apply_bayesian_estimates,
    build_estimate_summaries,
    carrier_frequency_source_from_findings,
)
from .compound_heterozygous import find_same_gene_different_variants
from .consanguinity_context import (
    apply_consanguinity_context,
    build_consanguinity_context,
)
from .family_context import FamilyLinkResult, link_family_history
from .genetics_engine import InheritanceMode
from .inheritance import INHERITANCE_SOURCE_CONDITION_MAPPING
from .intervention_engine import build_intervention_recommendations
from .parent_comparison import (
    CoordinateMatching,
    GeneEvidenceStatus,
    ParentComparisonResult,
)
from .risk_interpreter import interpret_variant_risk
from .schemas import (
    AnnotationSummary,
    ConsanguinityInfo,
    EligibilityReason,
    FamilyHistoryEntry,
    FindingEligibility,
    FindingType,
    FindingVariant,
    GeneticVariant,
    OffspringRiskAssessmentResponse,
    OffspringRiskResult,
    PreviousChildHistory,
    PreviousChildStatus,
    RiskFinding,
    RohSummaryModel,
    VariantClassification,
    VariantRiskResult,
    VcfParseSummary,
)

_X_LINKED_OR_MITOCHONDRIAL_VALUES = {
    InheritanceMode.X_LINKED_RECESSIVE.value,
    InheritanceMode.X_LINKED_DOMINANT.value,
    InheritanceMode.MITOCHONDRIAL.value,
}


def _parse_variant_id(
    variant_id: Optional[str],
) -> tuple[Optional[str], Optional[int], Optional[str], Optional[str]]:
    if not variant_id:
        return None, None, None, None
    parts = variant_id.split(":")
    if len(parts) != 4:
        return None, None, None, None
    chromosome, position_text, reference, alternate = parts
    try:
        position: Optional[int] = int(position_text)
    except ValueError:
        position = None
    return (
        chromosome or None,
        position,
        reference or None,
        alternate or None,
    )


def _primary_finding_variants(
    finding: RiskFinding,
) -> List[FindingVariant]:
    primary: List[FindingVariant] = []
    if finding.parent1_variants:
        primary.append(finding.parent1_variants[0])
    if finding.parent2_variants:
        primary.append(finding.parent2_variants[0])
    return primary


def _deduplicated_evidence_sources(
    finding: RiskFinding,
) -> List[str]:
    sources: List[str] = []
    for variant in _primary_finding_variants(finding):
        for source in variant.evidence_sources:
            if source not in sources:
                sources.append(source)
    return sources


def _primary_classification(
    finding: RiskFinding,
) -> VariantClassification:
    primary = _primary_finding_variants(finding)
    if not primary:
        return VariantClassification.UNKNOWN
    return primary[0].classification


def _finding_condition(finding: RiskFinding) -> str:
    condition = finding.condition
    if condition is None or not str(condition).strip():
        return "Unknown condition"
    return condition


def _offspring_result_from_finding(
    finding: RiskFinding,
) -> OffspringRiskResult:
    calculation = finding.calculation
    assert calculation is not None
    primary = _primary_finding_variants(finding)
    primary_variant = primary[0] if primary else None
    chromosome, position, reference, alternate = _parse_variant_id(
        primary_variant.variant_id
        if primary_variant is not None
        else None
    )
    condition = _finding_condition(finding)
    parent1_status = finding.parent1_status or "unknown"
    parent2_status = finding.parent2_status or "unknown"

    variant_risk = VariantRiskResult(
        chromosome=chromosome,
        position=position,
        reference=reference,
        alternate=alternate,
        gene=finding.gene,
        variant_name=(
            primary_variant.variant_name
            if primary_variant is not None
            else None
        ),
        condition=condition,
        inheritance=finding.inheritance,
        classification=_primary_classification(finding),
        evidence_sources=_deduplicated_evidence_sources(finding),
        parent1_status=parent1_status,
        parent2_status=parent2_status,
        affected_probability=calculation.affected_probability,
        carrier_probability=calculation.carrier_probability,
        unaffected_probability=calculation.unaffected_probability,
    )
    explanation = interpret_variant_risk(variant_risk)
    sentence_parts: List[str] = []
    for raw_part in (*finding.caveats, *finding.missing_evidence):
        part = raw_part.strip() if raw_part else ""
        if part and part not in sentence_parts:
            sentence_parts.append(part)
    if sentence_parts:
        suffix = " ".join(
            part
            if part.endswith((".", "!", "?"))
            else f"{part}."
            for part in sentence_parts
        )
        explanation = f"{explanation} {suffix}"
    if finding.family_history_supports is not None:
        if finding.family_history_supports:
            explanation = f"{explanation} Family history supports this finding."
        else:
            explanation = (
                f"{explanation} Family history does not match this finding."
            )

    return OffspringRiskResult(
        finding_id=finding.finding_id,
        gene=finding.gene,
        condition=condition,
        inheritance=finding.inheritance or "unknown",
        parent1_status=parent1_status,
        parent2_status=parent2_status,
        affected_probability=calculation.affected_probability,
        carrier_probability=calculation.carrier_probability,
        unaffected_probability=calculation.unaffected_probability,
        evidence_sources=_deduplicated_evidence_sources(finding),
        explanation=explanation,
    )


def _variant_location(variant: Optional[FindingVariant]) -> str:
    if variant is None or not variant.variant_id:
        return "unknown"
    parts = variant.variant_id.split(":")
    if len(parts) >= 2:
        return f"{parts[0]}:{parts[1]}"
    return "unknown"


def _compound_candidate_from_finding(finding: RiskFinding) -> str:
    parent1_variant = (
        finding.parent1_variants[0]
        if finding.parent1_variants
        else None
    )
    parent2_variant = (
        finding.parent2_variants[0]
        if finding.parent2_variants
        else None
    )
    parent1_name = (
        parent1_variant.variant_name
        if parent1_variant is not None
        and parent1_variant.variant_name
        else "unknown"
    )
    parent2_name = (
        parent2_variant.variant_name
        if parent2_variant is not None
        and parent2_variant.variant_name
        else "unknown"
    )
    return (
        f"{finding.gene or 'UNKNOWN'}: "
        f"Parent 1 variant {parent1_name} "
        f"at {_variant_location(parent1_variant)} and "
        f"Parent 2 variant {parent2_name} "
        f"at {_variant_location(parent2_variant)}. "
        f"Potential compound-heterozygous candidate; "
        f"phase and clinical evidence require further evaluation."
    )


def _apply_roh_finding_context(
    findings: List[RiskFinding],
    roh_summaries: List[RohSummaryModel],
) -> List[RiskFinding]:
    candidates_by_parent: dict[str, dict[str, str]] = {}
    for summary in roh_summaries:
        candidates_by_parent[summary.parent] = {
            candidate.variant_id: candidate.note
            for candidate in summary.candidates
        }

    updated: List[RiskFinding] = []
    for finding in findings:
        if finding.finding_type not in {
            FindingType.SHARED_VARIANT,
            FindingType.PARENT_ONLY,
        }:
            updated.append(finding)
            continue
        notes = list(finding.roh_context)
        for parent_label, variants in (
            ("parent1", finding.parent1_variants),
            ("parent2", finding.parent2_variants),
        ):
            if not variants:
                continue
            variant_id = variants[0].variant_id
            if not variant_id:
                continue
            note = candidates_by_parent.get(parent_label, {}).get(
                variant_id
            )
            if note and note not in notes:
                notes.append(note)
        if notes == finding.roh_context:
            updated.append(finding)
        else:
            updated.append(
                finding.model_copy(update={"roh_context": notes})
            )
    return updated


def _used_tested_negative(
    findings: Optional[List[RiskFinding]],
    comparison: Optional[ParentComparisonResult],
) -> bool:
    if findings is not None:
        if any(
            finding.parent1_status == "tested_negative"
            or finding.parent2_status == "tested_negative"
            for finding in findings
        ):
            return True
    if comparison is not None:
        for parent_only in (
            *comparison.parent1_only,
            *comparison.parent2_only,
        ):
            if (
                parent_only.other_parent_status
                == GeneEvidenceStatus.TESTED_NEGATIVE
            ):
                return True
    return False


def build_assessment_response(
    risks: List[VariantRiskResult],
    consanguinity: ConsanguinityInfo | None = None,
    family_history: List[FamilyHistoryEntry] | None = None,
    parent1_variants: List[GeneticVariant] | None = None,
    parent2_variants: List[GeneticVariant] | None = None,
    *,
    findings: List[RiskFinding] | None = None,
    comparison: ParentComparisonResult | None = None,
    parsing_summaries: List[VcfParseSummary] | None = None,
    annotation_summaries: List[AnnotationSummary] | None = None,
    previous_children: List[PreviousChildHistory] | None = None,
    unclassified_variant_count: int | None = None,
    omitted_uncertain_findings: int = 0,
    extra_warnings: List[str] | None = None,
    tested_negative_genes_supplied: bool | None = None,
    roh_summaries: List[RohSummaryModel] | None = None,
    roh_computed: bool = False,
    carrier_frequency_table: object | None = None,
    population: str | None = None,
) -> OffspringRiskAssessmentResponse:
    """
    Build the overall Module 4 offspring-risk assessment.

    Legacy behavior (no ``findings`` supplied) converts VariantRiskResult
    objects and detects compound-heterozygous candidates directly from
    parental variants. When ``findings`` is supplied (the service pipeline),
    risks, interventions, compound candidates, and dynamic diagnostics are
    derived from the structured findings.
    """

    new_pipeline = findings is not None
    previous_children_list = list(previous_children or [])
    family_history_supplied = bool(family_history) or bool(
        previous_children_list
    )
    roh_summary_list = list(roh_summaries or [])
    roh_did_run = bool(roh_computed or roh_summary_list)
    consanguinity_summary = build_consanguinity_context(consanguinity)
    link_result: FamilyLinkResult | None = None

    if findings is not None and family_history_supplied:
        link_result = link_family_history(
            findings,
            family_history,
            previous_children_list,
        )
        findings = link_result.findings_updated

    if findings is not None:
        findings = apply_consanguinity_context(
            findings,
            consanguinity_summary,
        )
        if roh_summary_list:
            findings = _apply_roh_finding_context(
                findings,
                roh_summary_list,
            )

    # ---------------------------------------------------------
    # Additive, model-based Bayesian carrier-prior estimates.
    # These never alter deterministic findings, risks,
    # interventions, or legacy fields.
    # ---------------------------------------------------------

    bayesian_warnings: List[str] = []
    if findings is not None and carrier_frequency_table is not None:
        relatedness_r = None
        if consanguinity_summary.basis in {
            "relationship_expectation",
            "user_supplied",
        }:
            relatedness_r = (
                consanguinity_summary.expected_parental_relatedness
            )
        findings = apply_bayesian_estimates(
            findings,
            carrier_frequency_table,
            population,
            relatedness_r,
            warnings=bayesian_warnings,
        )

    estimated_risks = build_estimate_summaries(findings)
    bayesian_estimates_computed = bool(estimated_risks)
    carrier_frequency_source = (
        carrier_frequency_source_from_findings(findings)
        if bayesian_estimates_computed and findings is not None
        else None
    )

    limitations = [
        "Risk calculations are based on the available variant "
        "annotations and the selected Mendelian inheritance model.",
        "Variants classified as VUS or without sufficient evidence "
        "are not used for definitive risk calculations.",
        "This computational assessment does not replace clinical "
        "genetic counseling or diagnostic evaluation.",
    ]

    all_parent_variants = list(parent1_variants or []) + list(
        parent2_variants or []
    )

    if (
        parent1_variants is None
        and parent2_variants is None
        and findings is not None
    ):
        uncertain_variant_count = sum(
            1
            for finding in findings
            if finding.finding_type
            == FindingType.UNCERTAIN_VARIANT
        )
    else:
        uncertain_variant_count = sum(
            1
            for variant in all_parent_variants
            if variant.classification == VariantClassification.VUS
        )

    computed_unclassified_count = sum(
        1
        for variant in all_parent_variants
        if variant.classification == VariantClassification.UNKNOWN
    )
    if unclassified_variant_count is None:
        final_unclassified_count = computed_unclassified_count
    else:
        final_unclassified_count = unclassified_variant_count

    # ---------------------------------------------------------
    # Convert risks -> OffspringRiskResult
    # ---------------------------------------------------------

    offspring_risks: List[OffspringRiskResult] = []

    if findings is not None:
        for finding in findings:
            if finding.eligibility != FindingEligibility.ELIGIBLE:
                continue
            if finding.calculation is None:
                continue
            calculation = finding.calculation
            if (
                calculation.affected_probability is None
                or calculation.carrier_probability is None
                or calculation.unaffected_probability is None
            ):
                continue
            offspring_risks.append(
                _offspring_result_from_finding(finding)
            )
    else:
        for risk in risks:
            offspring_risks.append(
                OffspringRiskResult(
                    gene=risk.gene,
                    condition=risk.condition or "Unknown condition",
                    inheritance=risk.inheritance or "unknown",
                    parent1_status=risk.parent1_status,
                    parent2_status=risk.parent2_status,
                    affected_probability=risk.affected_probability,
                    carrier_probability=risk.carrier_probability,
                    unaffected_probability=risk.unaffected_probability,
                    evidence_sources=risk.evidence_sources,
                    explanation=(
                        risk.explanation
                        or "No explanation available."
                    ),
                )
            )

    # ---------------------------------------------------------
    # Consanguinity context
    # ---------------------------------------------------------

    consanguinity_context = None

    if consanguinity is not None:
        if consanguinity.relationship.value == "unrelated":
            consanguinity_context = (
                "No consanguineous relationship was reported."
            )
        elif consanguinity.relationship.value == "first_cousin":
            consanguinity_context = (
                "A first-cousin relationship was reported. "
                "This is considered contextual information and "
                "is not applied as a fixed multiplier to the "
                "calculated Mendelian probabilities."
            )
        elif consanguinity.relationship.value == "second_cousin":
            consanguinity_context = (
                "A second-cousin relationship was reported. "
                "This is considered contextual information and "
                "is not applied as a fixed multiplier to the "
                "calculated Mendelian probabilities."
            )
        elif consanguinity.relationship.value in {
            "third_cousin",
            "first_cousin_once_removed",
            "second_cousin_once_removed",
            "double_first_cousin",
            "half_sibling",
            "uncle_niece",
        }:
            consanguinity_context = (
                f"A {consanguinity_summary.label} relationship was "
                "reported. This is considered contextual information "
                "and is not applied as a fixed multiplier to the "
                "calculated Mendelian probabilities."
            )
        elif consanguinity.relationship.value == "other":
            description = (
                consanguinity.description
                or "A consanguineous relationship was reported."
            )
            consanguinity_context = (
                f"{description} This information is treated as "
                "contextual information rather than as a fixed "
                "risk multiplier."
            )
        else:
            consanguinity_context = (
                "The consanguinity relationship was not specified."
            )

    # ---------------------------------------------------------
    # Detect potential compound heterozygous candidates
    # ---------------------------------------------------------

    compound_candidates: List[str] = []

    if findings is not None:
        for finding in findings:
            if (
                finding.finding_type
                != FindingType.SAME_GENE_DIFFERENT_VARIANT
            ):
                continue
            compound_candidates.append(
                _compound_candidate_from_finding(finding)
            )
    elif (
        parent1_variants is not None
        and parent2_variants is not None
    ):
        candidates = find_same_gene_different_variants(
            parent1_variants,
            parent2_variants,
        )
        for parent1_variant, parent2_variant in candidates:
            description = (
                f"{parent1_variant.gene}: "
                f"Parent 1 variant "
                f"{parent1_variant.variant_name or 'unknown'} "
                f"at {parent1_variant.chromosome}:"
                f"{parent1_variant.position} and "
                f"Parent 2 variant "
                f"{parent2_variant.variant_name or 'unknown'} "
                f"at {parent2_variant.chromosome}:"
                f"{parent2_variant.position}. "
                f"Potential compound-heterozygous candidate; "
                f"phase and clinical evidence require further evaluation."
            )
            compound_candidates.append(description)

    # ---------------------------------------------------------
    # Family history context
    # ---------------------------------------------------------

    family_history_context: List[str] = []

    if family_history:
        for entry in family_history:
            summary = entry.relationship
            if entry.health_status.value != "unknown":
                summary += f": {entry.health_status.value}"
            if entry.condition:
                summary += f" with {entry.condition}"
            if entry.known_variant:
                summary += f" (known variant: {entry.known_variant})"
            family_history_context.append(summary)
        family_history_context.sort()

    # ---------------------------------------------------------
    # Preconception intervention recommendations
    # ---------------------------------------------------------

    interventions = []

    if findings is not None:
        for finding in findings:
            if finding.eligibility != FindingEligibility.ELIGIBLE:
                continue
            calculation = finding.calculation
            if calculation is None:
                continue
            include = False
            if (
                calculation.affected_probability is not None
                and calculation.affected_probability > 0
            ):
                include = True
            elif (
                finding.inheritance
                == InheritanceMode.MITOCHONDRIAL.value
                and calculation.affected_probability is None
                and calculation.transmission_probability is not None
                and calculation.transmission_probability > 0
            ):
                include = True
            if not include:
                continue
            classification = _primary_classification(finding)
            interventions.append(
                build_intervention_recommendations(
                    condition=finding.condition,
                    inheritance=finding.inheritance,
                    classification=classification.value,
                )
            )
    else:
        for risk in risks:
            intervention = build_intervention_recommendations(
                condition=risk.condition,
                inheritance=risk.inheritance,
                classification=risk.classification.value,
            )
            interventions.append(intervention)

    # ---------------------------------------------------------
    # Warnings
    # ---------------------------------------------------------

    warnings: List[str] = []

    def add_warning(message: Optional[str]) -> None:
        if message and message not in warnings:
            warnings.append(message)

    if comparison is not None:
        for warning in comparison.warnings:
            add_warning(warning)

    summaries = list(parsing_summaries or [])
    for summary in summaries:
        for warning in summary.warnings:
            add_warning(warning)

    annotation_list = list(annotation_summaries or [])
    extra_list = list(extra_warnings or [])
    for summary in annotation_list:
        if summary.failed > 0:
            prefix = (
                f"Annotation failed for {summary.failed} variants of "
                f"{summary.parent}"
            )
            if not any(
                warning.startswith(prefix)
                for warning in (*warnings, *extra_list)
            ):
                add_warning(f"{prefix}: unknown error")

    if omitted_uncertain_findings > 0:
        add_warning(
            f"{omitted_uncertain_findings} VUS finding(s) were omitted "
            "because the maximum number of uncertain-variant findings "
            "was reached."
        )

    for warning in extra_list:
        add_warning(warning)

    for warning in bayesian_warnings:
        add_warning(warning)

    if link_result is not None:
        for warning in link_result.warnings:
            add_warning(warning)

    if (
        roh_did_run
        and consanguinity_summary.basis
        == "relationship_expectation"
    ):
        expected_text = (
            consanguinity_summary
            .expected_offspring_inbreeding_coefficient_text
        )
        if expected_text is None and (
            consanguinity_summary
            .expected_offspring_inbreeding_coefficient
            is not None
        ):
            expected_text = (
                f"{consanguinity_summary.expected_offspring_inbreeding_coefficient:g}"
            )
        measured_parts = [
            (
                f"{summary.parent} F_ROH "
                f"{summary.f_roh_text}"
            )
            for summary in roh_summary_list
            if summary.f_roh is not None
            and summary.f_roh_text is not None
        ]
        if expected_text is not None and measured_parts:
            add_warning(
                "Consanguinity relationship context and measured runs "
                "of homozygosity are separate evidence: the "
                "relationship-based expected offspring inbreeding "
                f"coefficient is {expected_text}; measured parental "
                f"{', '.join(measured_parts)}. These values measure "
                "different things and are shown side by side without "
                "a combined conclusion."
            )

    # ---------------------------------------------------------
    # Dynamic limitations
    # ---------------------------------------------------------

    if consanguinity_summary.basis != "none":
        limitations.append(
            "Consanguinity is reported as context only; it does not "
            "change calculated probabilities."
        )

    if roh_did_run:
        limitations.append(
            "Runs of homozygosity describe each parent's own "
            "autozygosity and do not change calculated probabilities."
        )

    if bayesian_estimates_computed:
        limitations.append(
            "Bayesian estimates are model-based approximations using "
            "user-supplied population frequencies; they are not "
            "deterministic results, were not used for the risk list or "
            "recommendations, and depend on assumptions listed per "
            "estimate."
        )

    if family_history_supplied:
        limitations.append(
            "Family history is used as context only and does not "
            "change calculated probabilities."
        )
        limitations.append(
            "Pedigree-level analysis is not performed; family-history "
            "entries are self-reported and are linked only by exact "
            "normalized gene or condition matching."
        )
        if link_result is not None and link_result.unmatched:
            limitations.append(
                "Family history reports conditions with no matching "
                "genetic finding; a missing or negative genetic finding "
                "does not exclude a familial condition."
            )
        if any(
            child.affected
            or child.status == PreviousChildStatus.AFFECTED
            for child in previous_children_list
        ):
            limitations.append(
                "Obligate-carrier inference and Bayesian use of "
                "previous affected children are not applied in this "
                "version."
            )

    limitations.append(
        "De novo variants, incomplete penetrance and variable "
        "expressivity are not modeled unless a penetrance value was "
        "supplied."
    )

    if new_pipeline or comparison is not None:
        if comparison is not None:
            if (
                comparison.coordinate_matching
                == CoordinateMatching.ENABLED_BUILD_UNVERIFIED
            ):
                limitations.append(
                    "Genome build is unknown or unverified for one or "
                    "both parental VCFs; coordinate-based variant "
                    "matching assumes both files use the same genome "
                    "build."
                )
            elif (
                comparison.coordinate_matching
                == CoordinateMatching.DISABLED_BUILD_MISMATCH
            ):
                limitations.append(
                    "The parental VCFs use different genome builds; "
                    "variant-level comparison was skipped and only "
                    "gene-level comparisons were performed."
                )

        used_tested_negative = _used_tested_negative(
            findings,
            comparison,
        )

        if tested_negative_genes_supplied is None:
            supplied_negative = used_tested_negative
        else:
            supplied_negative = tested_negative_genes_supplied

        if not supplied_negative:
            limitations.append(
                "No tested-negative gene assertions were supplied by "
                "either parent; absence of a variant in a VCF is not "
                "evidence of non-carrier status."
            )

        if findings is not None:
            if any(
                finding.eligibility
                == FindingEligibility.NOT_CALCULABLE
                and finding.reason_code
                == EligibilityReason.OTHER_PARENT_STATUS_UNKNOWN
                for finding in findings
            ):
                limitations.append(
                    "At least one parent-only finding could not be "
                    "calculated because the other parent's status for "
                    "that gene is not established; absence from a VCF "
                    "is not evidence of non-carrier status unless the "
                    "gene was tested and covered."
                )

            if used_tested_negative:
                limitations.append(
                    "Explicit negative-test assertions were used; "
                    "negative results do not exclude residual risk from "
                    "untested variants, test sensitivity limits, or de "
                    "novo variants."
                )

            if any(
                finding.inheritance_source
                == INHERITANCE_SOURCE_CONDITION_MAPPING
                for finding in findings
            ):
                limitations.append(
                    "Some inheritance models were inferred from the "
                    "development condition mapping, which is not "
                    "authoritative and should be confirmed from "
                    "clinical sources."
                )

            if any(
                finding.eligibility
                == FindingEligibility.NOT_CALCULABLE
                and finding.reason_code
                == EligibilityReason.PARENT_GENOTYPE_UNKNOWN
                and finding.inheritance
                in _X_LINKED_OR_MITOCHONDRIAL_VALUES
                and "sex" in (finding.reason or "").lower()
                for finding in findings
            ):
                limitations.append(
                    "At least one X-linked or mitochondrial finding "
                    "could not be calculated because parental sex was "
                    "not supplied or was insufficient to assign "
                    "maternal and paternal roles."
                )

            compound_het_findings = [
                finding
                for finding in findings
                if finding.finding_type
                == FindingType.SAME_GENE_DIFFERENT_VARIANT
            ]
            if any(
                finding.eligibility == FindingEligibility.ELIGIBLE
                for finding in compound_het_findings
            ):
                limitations.append(
                    "Compound-heterozygous risk calculations rely on "
                    "transcript/MANE-consistent annotation of both "
                    "variants, which is not verified in this assessment."
                )
            if any(
                finding.reason_code
                in {
                    EligibilityReason.PHASE_UNRESOLVED,
                    EligibilityReason.COMPOUND_HET_CONDITION_MISMATCH,
                    EligibilityReason.COMPOUND_HET_EVIDENCE_MISSING,
                    EligibilityReason.PENDING_COMPOUND_HET_EVALUATION,
                }
                for finding in compound_het_findings
            ):
                limitations.append(
                    "One or more same-gene variant pairs remain "
                    "unresolved because of missing phase information or "
                    "incompatible/missing condition annotation."
                )

        if final_unclassified_count > 0:
            limitations.append(
                "Unannotated or unclassified variants are present in "
                "the parental data; variants without a clinical "
                "classification were not used for definitive risk "
                "calculation."
            )

        if any(
            summary.failed > 0
            for summary in annotation_list
        ):
            limitations.append(
                "Annotation failed for one or more variants; those "
                "variants were treated as unclassified and not used "
                "for definitive risk calculation."
            )

    # ---------------------------------------------------------
    # Build final assessment
    # ---------------------------------------------------------

    return OffspringRiskAssessmentResponse(
        status="completed",
        risks=offspring_risks,
        interventions=interventions,
        shared_risk_count=len(offspring_risks),
        uncertain_variant_count=uncertain_variant_count,
        compound_heterozygous_candidates=compound_candidates,
        consanguinity_context=consanguinity_context,
        consanguinity_summary=consanguinity_summary,
        roh_summaries=roh_summary_list,
        roh_computed=roh_did_run,
        estimated_risks=estimated_risks,
        bayesian_estimates_computed=bayesian_estimates_computed,
        carrier_frequency_source=carrier_frequency_source,
        family_history_context=family_history_context,
        unmatched_family_history=(
            list(link_result.unmatched)
            if link_result is not None
            else []
        ),
        limitations=limitations,
        findings=list(findings) if findings is not None else [],
        parsing_summaries=summaries,
        annotation_summaries=annotation_list,
        warnings=warnings,
        unclassified_variant_count=final_unclassified_count,
        parent_comparison_counts=(
            comparison.summary_counts()
            if comparison is not None
            else {}
        ),
    )
