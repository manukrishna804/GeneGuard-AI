from __future__ import annotations

from .annotation_provider import AnnotationProvider
from .assessment_builder import build_assessment_response
from .clinvar_provider import ClinVarProvider
from .finding_builder import build_findings
from .parent_comparison import compare_parents
from .schemas import (
    AnnotationSummary,
    ConsanguinityInfo,
    FamilyHistoryEntry,
    OffspringRiskAssessmentResponse,
    ParentGeneticProfile,
    ParentSex,
    VariantClassification,
    VcfParseSummary,
)
from .variant_annotation import annotate_variants_with_report
from .vcf_parser import VcfParseOptions, parse_vcf_detailed


def _validate_penetrance(
    penetrance: float | None,
) -> float | None:
    if penetrance is None:
        return None
    if isinstance(penetrance, bool):
        raise ValueError(
            "penetrance must be between 0 and 1; "
            f"got {penetrance!r}"
        )
    try:
        value = float(penetrance)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "penetrance must be a number between 0 and 1; "
            f"got {penetrance!r}"
        ) from exc
    if value != value or not (0.0 <= value <= 1.0):
        raise ValueError(
            "penetrance must be between 0 and 1; "
            f"got {penetrance!r}"
        )
    return value


def _has_negative_genes(genes: list[str] | None) -> bool:
    return any(str(gene).strip() for gene in (genes or []))


def assess_offspring_risk_from_vcfs(
    parent1_vcf: str,
    parent2_vcf: str,
    consanguinity: ConsanguinityInfo | None = None,
    family_history: list[FamilyHistoryEntry] | None = None,
    *,
    provider: AnnotationProvider | None = None,
    parent1_sex: ParentSex = ParentSex.UNKNOWN,
    parent2_sex: ParentSex = ParentSex.UNKNOWN,
    parent1_tested_negative_genes: list[str] | None = None,
    parent2_tested_negative_genes: list[str] | None = None,
    penetrance: float | None = None,
    parse_options: VcfParseOptions | None = None,
) -> OffspringRiskAssessmentResponse:
    """
    Run the complete Module 4 offspring-risk workflow using two parental
    VCF files.

    Keeps the original positional arguments (parent VCF paths, optional
    consanguinity, optional family history) and adds keyword-only optional
    inputs for annotation provider, parental sex, explicit tested-negative
    gene assertions, penetrance, and VCF parse options.
    """

    validated_penetrance = _validate_penetrance(penetrance)

    active_provider = (
        provider if provider is not None else ClinVarProvider()
    )

    # ---------------------------------------------------------
    # 1. Parse parental VCF files with diagnostics
    # ---------------------------------------------------------

    parent1_result = parse_vcf_detailed(
        parent1_vcf,
        options=parse_options,
    )
    parent2_result = parse_vcf_detailed(
        parent2_vcf,
        options=parse_options,
    )

    # ---------------------------------------------------------
    # 2. Annotate variants with failure reporting
    # ---------------------------------------------------------

    parent1_variants, parent1_annotation_report = (
        annotate_variants_with_report(
            parent1_result.variants,
            active_provider,
        )
    )
    parent2_variants, parent2_annotation_report = (
        annotate_variants_with_report(
            parent2_result.variants,
            active_provider,
        )
    )

    # ---------------------------------------------------------
    # 3. Build parent profiles
    # ---------------------------------------------------------

    parent1_profile = ParentGeneticProfile(
        parent_id="parent1",
        sex=parent1_sex,
        variants=parent1_variants,
        tested_negative_genes=list(
            parent1_tested_negative_genes or []
        ),
    )
    parent2_profile = ParentGeneticProfile(
        parent_id="parent2",
        sex=parent2_sex,
        variants=parent2_variants,
        tested_negative_genes=list(
            parent2_tested_negative_genes or []
        ),
    )

    # ---------------------------------------------------------
    # 4. Compare parents and build findings
    # ---------------------------------------------------------

    comparison = compare_parents(
        parent1_profile,
        parent2_profile,
        parent1_build=parent1_result.genome_build,
        parent2_build=parent2_result.genome_build,
    )

    findings = build_findings(
        comparison,
        parent1_profile,
        parent2_profile,
        penetrance=validated_penetrance,
    )

    # ---------------------------------------------------------
    # 5. Build diagnostics summaries
    # ---------------------------------------------------------

    parsing_summaries = [
        VcfParseSummary(
            parent="parent1",
            sample_name=parent1_result.sample_name,
            genome_build=parent1_result.genome_build,
            genome_build_evidence=(
                parent1_result.genome_build_evidence
            ),
            records_read=parent1_result.records_read,
            variants_returned=len(parent1_result.variants),
            reference_genotype_records=(
                parent1_result.reference_genotype_records
            ),
            skipped_counts=parent1_result.skipped_counts(),
            warnings=list(parent1_result.warnings),
        ),
        VcfParseSummary(
            parent="parent2",
            sample_name=parent2_result.sample_name,
            genome_build=parent2_result.genome_build,
            genome_build_evidence=(
                parent2_result.genome_build_evidence
            ),
            records_read=parent2_result.records_read,
            variants_returned=len(parent2_result.variants),
            reference_genotype_records=(
                parent2_result.reference_genotype_records
            ),
            skipped_counts=parent2_result.skipped_counts(),
            warnings=list(parent2_result.warnings),
        ),
    ]

    annotation_summaries = [
        AnnotationSummary(
            parent="parent1",
            variants_total=parent1_annotation_report.total,
            annotated=parent1_annotation_report.annotated,
            not_found=parent1_annotation_report.not_found,
            failed=parent1_annotation_report.failed,
        ),
        AnnotationSummary(
            parent="parent2",
            variants_total=parent2_annotation_report.total,
            annotated=parent2_annotation_report.annotated,
            not_found=parent2_annotation_report.not_found,
            failed=parent2_annotation_report.failed,
        ),
    ]

    extra_warnings: list[str] = []
    for parent_label, report in (
        ("parent1", parent1_annotation_report),
        ("parent2", parent2_annotation_report),
    ):
        if report.failed > 0:
            first_error = (
                report.failure_messages[0]
                if report.failure_messages
                else "unknown error"
            )
            extra_warnings.append(
                f"Annotation failed for {report.failed} variants of "
                f"{parent_label}: {first_error}"
            )

    unclassified_variant_count = sum(
        1
        for variant in (*parent1_variants, *parent2_variants)
        if variant.classification == VariantClassification.UNKNOWN
    )

    # ---------------------------------------------------------
    # 6. Build overall assessment response
    # ---------------------------------------------------------

    return build_assessment_response(
        [],
        consanguinity,
        family_history,
        parent1_variants,
        parent2_variants,
        findings=findings,
        comparison=comparison,
        parsing_summaries=parsing_summaries,
        annotation_summaries=annotation_summaries,
        unclassified_variant_count=unclassified_variant_count,
        omitted_uncertain_findings=(
            findings.omitted_uncertain_findings
        ),
        extra_warnings=extra_warnings,
        tested_negative_genes_supplied=(
            _has_negative_genes(parent1_tested_negative_genes)
            or _has_negative_genes(parent2_tested_negative_genes)
        ),
    )
