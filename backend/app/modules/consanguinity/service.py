from __future__ import annotations

import contextlib
import logging
import os
from dataclasses import replace

from .annotation_provider import AnnotationProvider
from .assessment_builder import build_assessment_response
from .carrier_frequencies import (
    CarrierFrequencyError,
    CarrierFrequencyTable,
    load_carrier_frequencies,
)
from .clinvar_provider import ClinVarProvider
from .finding_builder import build_findings
from .offline_provider import OfflineAnnotationProvider
from .parent_comparison import compare_parents
from .roh import (
    RohOptions,
    count_het_qualifying_inside_runs,
    find_roh_runs,
    read_roh_sites,
    roh_candidate_notes,
    summarize_roh,
    to_summary_model,
)
from .schemas import (
    AnnotationSummary,
    ConsanguinityInfo,
    FamilyHistoryEntry,
    OffspringRiskAssessmentResponse,
    ParentGeneticProfile,
    ParentSex,
    PreviousChildHistory,
    VariantClassification,
    VcfParseSummary,
)
from .variant_annotation import AnnotationReport, annotate_variants_with_report
from .vcf_parser import (
    VcfParseError,
    VcfParseOptions,
    parse_vcf_detailed,
)


logger = logging.getLogger(__name__)

_UNSET = object()


def _load_carrier_frequency_table(
    extra_warnings: list[str],
) -> CarrierFrequencyTable | None:
    try:
        return load_carrier_frequencies()
    except CarrierFrequencyError as exc:
        message = str(exc).replace("\r", " ").replace("\n", " ").strip()
        if not message:
            message = "Carrier frequency file could not be loaded."
        logger.warning(
            "Carrier frequency file could not be loaded: %s",
            message,
        )
        extra_warnings.append(
            f"Carrier frequency file could not be loaded: {message}"
        )
        return None
    except Exception:  # noqa: BLE001 - non-fatal optional feature
        logger.warning(
            "Carrier frequency file could not be loaded due to an "
            "unexpected error."
        )
        extra_warnings.append(
            "Carrier frequency file could not be loaded: unexpected "
            "error."
        )
        return None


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


def _short_roh_error(exc: BaseException) -> str:
    message = str(exc).replace("\r", " ").replace("\n", " ").strip()
    if len(message) > 160:
        message = message[:160] + "..."
    if message:
        return f"{type(exc).__name__}: {message}"
    return type(exc).__name__


def _effective_roh_options(
    shared_options: RohOptions | None,
    parse_options: VcfParseOptions | None,
) -> RohOptions:
    parse_sample = (
        parse_options.sample if parse_options is not None else None
    )
    if shared_options is None:
        return RohOptions(
            sample=parse_sample,
            require_pass=(
                parse_options.require_pass
                if parse_options is not None
                else True
            ),
            min_depth=(
                parse_options.min_depth
                if parse_options is not None
                else None
            ),
            min_genotype_quality=(
                parse_options.min_genotype_quality
                if parse_options is not None
                else None
            ),
        )
    sample = (
        shared_options.sample
        if shared_options.sample is not None
        else parse_sample
    )
    return replace(shared_options, sample=sample)


def _resolve_offline_assembly(
    detected_build: str,
    parent_label: str,
    warnings: list[str],
) -> str:
    if detected_build in {"GRCh37", "GRCh38"}:
        return detected_build
    default_assembly = (
        os.environ.get("GENEGUARD_DEFAULT_ASSEMBLY", "").strip()
        or "GRCh38"
    )
    warnings.append(
        f"Genome build could not be determined for {parent_label}; "
        f"assuming assembly {default_assembly} for offline annotation."
    )
    return default_assembly


def assess_offspring_risk_from_vcfs(
    parent1_vcf: str,
    parent2_vcf: str,
    consanguinity: ConsanguinityInfo | None = None,
    family_history: list[FamilyHistoryEntry] | None = None,
    previous_children: list[PreviousChildHistory] | None = None,
    *,
    provider: AnnotationProvider | None = None,
    parent1_sex: ParentSex = ParentSex.UNKNOWN,
    parent2_sex: ParentSex = ParentSex.UNKNOWN,
    parent1_tested_negative_genes: list[str] | None = None,
    parent2_tested_negative_genes: list[str] | None = None,
    penetrance: float | None = None,
    parse_options: VcfParseOptions | None = None,
    parent1_parse_options: VcfParseOptions | None = None,
    parent2_parse_options: VcfParseOptions | None = None,
    compute_roh: bool = True,
    roh_options: RohOptions | None = None,
    population: str | None = None,
    carrier_frequency_table: object = _UNSET,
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

    # ---------------------------------------------------------
    # 1. Parse parental VCF files with diagnostics
    # ---------------------------------------------------------

    parent1_effective_options = (
        parent1_parse_options
        if parent1_parse_options is not None
        else parse_options
    )
    parent2_effective_options = (
        parent2_parse_options
        if parent2_parse_options is not None
        else parse_options
    )
    try:
        parent1_result = parse_vcf_detailed(
            parent1_vcf,
            options=parent1_effective_options,
        )
    except VcfParseError as exc:
        setattr(exc, "parent", "parent1")
        raise
    try:
        parent2_result = parse_vcf_detailed(
            parent2_vcf,
            options=parent2_effective_options,
        )
    except VcfParseError as exc:
        setattr(exc, "parent", "parent2")
        raise

    # ---------------------------------------------------------
    # 2. Resolve annotation provider and annotate variants
    # ---------------------------------------------------------

    extra_warnings: list[str] = []
    annotation_source: str
    assembly1: str | None = None
    assembly2: str | None = None

    if provider is not None:
        annotation_source = type(provider).__name__
        parent1_variants, parent1_annotation_report = (
            annotate_variants_with_report(
                parent1_result.variants,
                provider,
            )
        )
        parent2_variants, parent2_annotation_report = (
            annotate_variants_with_report(
                parent2_result.variants,
                provider,
            )
        )
    else:
        reference_index_path = os.environ.get(
            "GENEGUARD_REFERENCE_INDEX",
            "",
        ).strip()
        if reference_index_path:
            annotation_source = "offline_reference_index"
            assembly1 = _resolve_offline_assembly(
                parent1_result.genome_build,
                "parent1",
                extra_warnings,
            )
            assembly2 = _resolve_offline_assembly(
                parent2_result.genome_build,
                "parent2",
                extra_warnings,
            )
            try:
                with contextlib.ExitStack() as stack:
                    parent1_provider = stack.enter_context(
                        OfflineAnnotationProvider(
                            reference_index_path,
                            assembly1,
                        )
                    )
                    parent2_provider = stack.enter_context(
                        OfflineAnnotationProvider(
                            reference_index_path,
                            assembly2,
                        )
                    )
                    parent1_variants, parent1_annotation_report = (
                        annotate_variants_with_report(
                            parent1_result.variants,
                            parent1_provider,
                        )
                    )
                    parent2_variants, parent2_annotation_report = (
                        annotate_variants_with_report(
                            parent2_result.variants,
                            parent2_provider,
                        )
                    )
            except Exception as exc:  # noqa: BLE001 - non-fatal provider setup
                message = f"{type(exc).__name__}: {exc}"
                extra_warnings.append(
                    "Offline annotation provider could not be opened: "
                    f"{message}"
                )
                parent1_variants = list(parent1_result.variants)
                parent2_variants = list(parent2_result.variants)
                parent1_annotation_report = AnnotationReport(
                    total=len(parent1_variants),
                    failed=len(parent1_variants),
                    failure_messages=(
                        [message] if parent1_variants else []
                    ),
                )
                parent2_annotation_report = AnnotationReport(
                    total=len(parent2_variants),
                    failed=len(parent2_variants),
                    failure_messages=(
                        [message] if parent2_variants else []
                    ),
                )
        elif (
            os.environ.get(
                "GENEGUARD_ALLOW_LIVE_CLINVAR",
                "",
            ).strip()
            == "1"
        ):
            annotation_source = "live_clinvar"
            live_provider = ClinVarProvider()
            extra_warnings.append(
                "Live ClinVar lookup enabled; live lookup matching is "
                "unverified."
            )
            parent1_variants, parent1_annotation_report = (
                annotate_variants_with_report(
                    parent1_result.variants,
                    live_provider,
                )
            )
            parent2_variants, parent2_annotation_report = (
                annotate_variants_with_report(
                    parent2_result.variants,
                    live_provider,
                )
            )
        else:
            annotation_source = "none"
            parent1_variants = list(parent1_result.variants)
            parent2_variants = list(parent2_result.variants)
            parent1_annotation_report = AnnotationReport(
                total=len(parent1_variants)
            )
            parent2_annotation_report = AnnotationReport(
                total=len(parent2_variants)
            )
            extra_warnings.append(
                "No annotation source configured "
                "(set GENEGUARD_REFERENCE_INDEX); all variants are "
                "unclassified and no risk could be calculated."
            )

    # ---------------------------------------------------------
    # 2b. Runs-of-homozygosity genomic evidence (per parent)
    # ---------------------------------------------------------

    roh_summaries = []
    if compute_roh:
        roh_jobs = (
            (
                "parent1",
                parent1_vcf,
                parent1_variants,
                parent1_result,
                parent1_effective_options,
            ),
            (
                "parent2",
                parent2_vcf,
                parent2_variants,
                parent2_result,
                parent2_effective_options,
            ),
        )
        for (
            parent_label,
            vcf_path,
            annotated_variants,
            parse_result,
            parent_parse_options,
        ) in roh_jobs:
            parent_roh_options = _effective_roh_options(
                roh_options,
                parent_parse_options,
            )
            try:
                site_data = read_roh_sites(
                    vcf_path,
                    parent_roh_options,
                )
                runs = find_roh_runs(
                    site_data.sites_by_chrom,
                    parent_roh_options,
                )
                summary = summarize_roh(
                    runs,
                    site_data,
                    parent_roh_options,
                    site_data.genome_build,
                )
                candidates = roh_candidate_notes(
                    annotated_variants,
                    runs,
                )
                het_conflicts = (
                    count_het_qualifying_inside_runs(
                        annotated_variants,
                        runs,
                    )
                )
                roh_summaries.append(
                    to_summary_model(
                        summary,
                        parent_label,
                        candidates,
                        het_conflicts,
                    )
                )
            except VcfParseError as exc:
                same_sample = (
                    parent_roh_options.sample is not None
                    and parse_result.sample_name
                    == parent_roh_options.sample
                    and str(exc).startswith("Requested sample")
                )
                if same_sample:
                    setattr(exc, "parent", parent_label)
                    raise
                message = _short_roh_error(exc)
                logger.warning(
                    "ROH analysis failed for %s: %s",
                    parent_label,
                    message,
                )
                extra_warnings.append(
                    f"ROH analysis failed for {parent_label}: "
                    f"{message}"
                )
            except Exception as exc:  # noqa: BLE001 - non-fatal evidence
                message = _short_roh_error(exc)
                logger.exception(
                    "ROH analysis failed for %s",
                    parent_label,
                )
                extra_warnings.append(
                    f"ROH analysis failed for {parent_label}: "
                    f"{message}"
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
            annotation_source=annotation_source,
            assembly=assembly1,
        ),
        AnnotationSummary(
            parent="parent2",
            variants_total=parent2_annotation_report.total,
            annotated=parent2_annotation_report.annotated,
            not_found=parent2_annotation_report.not_found,
            failed=parent2_annotation_report.failed,
            annotation_source=annotation_source,
            assembly=assembly2,
        ),
    ]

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
    # 5b. Optional user-supplied carrier frequencies
    # ---------------------------------------------------------

    if carrier_frequency_table is _UNSET:
        effective_carrier_table = _load_carrier_frequency_table(
            extra_warnings
        )
    else:
        effective_carrier_table = carrier_frequency_table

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
        previous_children=previous_children,
        unclassified_variant_count=unclassified_variant_count,
        omitted_uncertain_findings=(
            findings.omitted_uncertain_findings
        ),
        extra_warnings=extra_warnings,
        tested_negative_genes_supplied=(
            _has_negative_genes(parent1_tested_negative_genes)
            or _has_negative_genes(parent2_tested_negative_genes)
        ),
        roh_summaries=roh_summaries,
        roh_computed=bool(roh_summaries),
        population=population,
        carrier_frequency_table=effective_carrier_table,
    )
