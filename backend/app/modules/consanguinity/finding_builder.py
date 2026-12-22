from __future__ import annotations

from typing import Iterable, NamedTuple, Optional

from .compound_het import evaluate_compound_het
from .genetics_engine import (
    InheritanceMode,
    ParentGenotype,
    Sex,
    calculate_offspring_risk,
)
from .inheritance import (
    INHERITANCE_SOURCE_CONDITION_MAPPING,
    INHERITANCE_SOURCE_VARIANT,
    InheritanceResolution,
    resolve_inheritance_detailed,
)
from .parent_comparison import (
    GeneEvidenceStatus,
    ParentComparisonResult,
)
from .risk_calculator import resolve_parent_roles
from .schemas import (
    EligibilityReason,
    FindingCalculation,
    FindingEligibility,
    FindingType,
    FindingVariant,
    GeneticVariant,
    ParentGeneticProfile,
    ParentSex,
    RiskFinding,
    VariantClassification,
    Zygosity,
)
from .status_mapper import genotype_label, zygosity_to_genotype
from .variant_comparator import variant_key

_QUALIFYING_CLASSIFICATIONS = {
    VariantClassification.PATHOGENIC,
    VariantClassification.LIKELY_PATHOGENIC,
}

_UNCERTAIN_REASON = (
    "Variant of uncertain significance; excluded from definitive risk "
    "calculation."
)

_INHERITANCE_UNKNOWN_REASON = (
    "The inheritance model for this condition could not be determined "
    "from the available annotation; no probability was calculated."
)

_OTHER_PARENT_STATUS_UNKNOWN_REASON = (
    "The other parent's status for this gene is not established: no "
    "qualifying variant was detected in the supplied data, but absence "
    "from a VCF is not evidence of non-carrier status unless the gene was "
    "tested and covered. Provide an explicit negative result to enable "
    "calculation."
)

_OTHER_PARENT_UNCERTAIN_REASON = (
    "The other parent has only uncertain variant(s) in this gene; a "
    "qualifying variant or an explicit negative result is required for "
    "definitive risk calculation."
)

_COMPOUND_HET_AR_ONLY_REASON = (
    "compound-heterozygous evaluation is implemented for autosomal "
    "recessive conditions only"
)

_COMPOUND_HET_CONDITION_MISMATCH_REASON = (
    "The two variants are annotated with different conditions; "
    "compound-heterozygous condition compatibility is not established."
)

_COMPOUND_HET_EVIDENCE_MISSING_REASON = (
    "Condition compatibility could not be determined because condition "
    "annotation is missing for one or both variants; compound-heterozygous "
    "evidence is incomplete."
)

_COMPOUND_HET_PHASE_UNRESOLVED_REASON = (
    "Parent {parent_number} carries multiple qualifying variants in this "
    "gene; phase (cis versus trans) is unresolved, so compound-heterozygous "
    "risk was not calculated."
)

_COMPOUND_HET_KNOWN_TRANS_REASON = (
    "Parent {parent_number} has a known trans multiallelic genotype with "
    "multiple qualifying variants in this gene; the parent may be affected "
    "or compound heterozygous and needs clinical review."
)

_COMPOUND_HET_CALCULATED_REASON = (
    "Offspring probabilities were calculated for a compound-heterozygous "
    "pair under autosomal recessive inheritance using independent "
    "parental transmission probabilities."
)

_COMPOUND_HET_MISSING_TRANSCRIPT = (
    "transcript/MANE-consistent annotation of both variants not verified"
)

_COMPOUND_HET_MISSING_CONFIRMATION = (
    "confirmation of both variants (and ideally testing a clinically "
    "affected relative or the other parent) recommended"
)

_COMPOUND_HET_MISSING_CONDITION = (
    "condition/disease association for one or both variants"
)

_COMPOUND_HET_MISSING_PHASE = (
    "phase of the parent's variants in this gene (cis vs trans)"
)

_NO_GENE_ASSIGNED_REASON = (
    "This qualifying variant has no gene symbol assigned, so gene-level "
    "interpretation and risk calculation were not performed."
)

_NEGATIVE_TEST_RESIDUAL_RISK_TEXT = (
    "Based on an explicit negative-test assertion for this gene. Residual "
    "risk from untested variants, test sensitivity limits and de novo "
    "variants is not modeled."
)

_DEVELOPMENT_MAPPING_CAVEAT = (
    "Inheritance was inferred from the development condition mapping, "
    "which is not authoritative."
)

_GENE_LEVEL_INHERITANCE_CAVEAT = (
    "Inheritance model was inferred at gene level (all Orphadata "
    "disorders linked to this gene agree), not from this variant's "
    "specific condition."
)

_ENGINE_FALLBACK_REASON = (
    "The risk engine could not calculate offspring probabilities for the "
    "resolved inheritance model and parental genotypes."
)

_ROLE_SEX_REASON_TEMPLATE = (
    "{mode} inheritance requires one female and one male parent; parental "
    "sex is missing or does not identify one female and one male parent."
)

_X_LINKED_OR_MITOCHONDRIAL = {
    InheritanceMode.X_LINKED_RECESSIVE,
    InheritanceMode.X_LINKED_DOMINANT,
    InheritanceMode.MITOCHONDRIAL,
}

_FINDING_TYPE_ORDER = {
    FindingType.SHARED_VARIANT: 0,
    FindingType.PARENT_ONLY: 1,
    FindingType.SAME_GENE_DIFFERENT_VARIANT: 2,
    FindingType.UNCERTAIN_VARIANT: 3,
    FindingType.UNASSIGNED_VARIANT: 4,
}


class FindingList(list):
    """
    List of RiskFinding objects carrying the number of VUS findings that
    were omitted because of the uncertain-finding cap.
    """

    def __init__(
        self,
        findings: Iterable[RiskFinding] = (),
        omitted_uncertain_findings: int = 0,
    ) -> None:
        super().__init__(findings)
        self.omitted_uncertain_findings = omitted_uncertain_findings

    @property
    def omitted_vus_findings(self) -> int:
        return self.omitted_uncertain_findings


class FindingBuildReport(NamedTuple):
    findings: list[RiskFinding]
    omitted_uncertain_findings: int


def _normalize_gene(gene: Optional[str]) -> Optional[str]:
    if gene is None:
        return None
    value = str(gene).strip().upper()
    if not value or value == "UNKNOWN":
        return None
    return value


def _variant_id(variant: GeneticVariant) -> Optional[str]:
    chromosome, position, reference, alternate = variant_key(variant)
    if (
        not chromosome
        or position is None
        or not reference
        or not alternate
    ):
        return None
    return f"{chromosome}:{position}:{reference}:{alternate}"


def _to_finding_variant(variant: GeneticVariant) -> FindingVariant:
    return FindingVariant(
        variant_id=_variant_id(variant),
        gene=variant.gene,
        variant_name=variant.variant_name,
        classification=variant.classification,
        zygosity=variant.zygosity,
        genotype=variant.genotype,
        condition=variant.condition,
        inheritance=variant.inheritance,
        evidence_sources=list(variant.evidence_sources),
        quality=variant.quality,
        filter_status=variant.filter_status,
        read_depth=variant.read_depth,
        original_representation=variant.original_representation,
    )


def _append_unique(items: list[str], value: Optional[str]) -> None:
    if value and value not in items:
        items.append(value)


def _sex_value(sex: Sex | ParentSex | None) -> Optional[str]:
    if sex is None:
        return None
    return getattr(sex, "value", str(sex))


def reference_genotype(
    mode: InheritanceMode,
    sex: Sex | ParentSex | None,
) -> ParentGenotype:
    """
    Reference (variant-absent) genotype for a parent of the given sex.

    Autosomal and female X-linked parents are HOM_REF, male X-linked
    parents are HEMI_REF, and mitochondrial parents are HOM_REF (variant
    absent). Unknown sex for an X-linked mode yields UNKNOWN (not
    calculable). Unknown inheritance also yields UNKNOWN.
    """

    if mode in {
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        InheritanceMode.AUTOSOMAL_DOMINANT,
    }:
        return ParentGenotype.HOM_REF

    if mode in {
        InheritanceMode.X_LINKED_RECESSIVE,
        InheritanceMode.X_LINKED_DOMINANT,
    }:
        value = _sex_value(sex)
        if value == Sex.MALE.value:
            return ParentGenotype.HEMI_REF
        if value == Sex.FEMALE.value:
            return ParentGenotype.HOM_REF
        return ParentGenotype.UNKNOWN

    if mode == InheritanceMode.MITOCHONDRIAL:
        return ParentGenotype.HOM_REF

    return ParentGenotype.UNKNOWN


def _resolve_pair_inheritance(
    parent1_variant: GeneticVariant,
    parent2_variant: GeneticVariant,
    caveats: list[str],
) -> tuple[InheritanceMode, Optional[str]]:
    resolution1 = resolve_inheritance_detailed(parent1_variant)
    resolution2 = resolve_inheritance_detailed(parent2_variant)

    for resolution in (resolution1, resolution2):
        if resolution.unparsed_inheritance_text:
            _append_unique(
                caveats,
                "Inheritance annotation "
                f"{resolution.unparsed_inheritance_text!r} could not be "
                "interpreted.",
            )

    chosen: Optional[InheritanceResolution] = None
    for resolution in (resolution1, resolution2):
        if (
            resolution.mode != InheritanceMode.UNKNOWN
            and resolution.source == INHERITANCE_SOURCE_VARIANT
        ):
            chosen = resolution
            break
    if chosen is None:
        for resolution in (resolution1, resolution2):
            if resolution.mode != InheritanceMode.UNKNOWN:
                chosen = resolution
                break
    if chosen is None:
        chosen = resolution1

    resolved_modes = {
        resolution.mode
        for resolution in (resolution1, resolution2)
        if resolution.mode != InheritanceMode.UNKNOWN
    }
    if len(resolved_modes) > 1 and chosen.mode != InheritanceMode.UNKNOWN:
        modes_text = ", ".join(
            sorted(mode.value for mode in resolved_modes)
        )
        _append_unique(
            caveats,
            "Parental variants have conflicting inheritance annotations "
            f"({modes_text}); using {chosen.mode.value}.",
        )

    if chosen.source == INHERITANCE_SOURCE_CONDITION_MAPPING:
        _append_unique(caveats, _DEVELOPMENT_MAPPING_CAVEAT)

    return chosen.mode, chosen.source


def _resolve_carrier_inheritance(
    variants: list[GeneticVariant],
    caveats: list[str],
) -> tuple[InheritanceMode, Optional[str]]:
    resolutions = [
        resolve_inheritance_detailed(variant)
        for variant in variants
    ]

    for resolution in resolutions:
        if resolution.unparsed_inheritance_text:
            _append_unique(
                caveats,
                "Inheritance annotation "
                f"{resolution.unparsed_inheritance_text!r} could not be "
                "interpreted.",
            )

    chosen = next(
        (
            resolution
            for resolution in resolutions
            if resolution.mode != InheritanceMode.UNKNOWN
        ),
        None,
    )
    if chosen is None:
        return InheritanceMode.UNKNOWN, None

    resolved_modes = {
        resolution.mode
        for resolution in resolutions
        if resolution.mode != InheritanceMode.UNKNOWN
    }
    if len(resolved_modes) > 1:
        modes_text = ", ".join(
            sorted(mode.value for mode in resolved_modes)
        )
        _append_unique(
            caveats,
            "Carrier variants have conflicting inheritance annotations "
            f"({modes_text}); using {chosen.mode.value} from the first "
            "variant that resolved.",
        )

    if chosen.source == INHERITANCE_SOURCE_CONDITION_MAPPING:
        _append_unique(caveats, _DEVELOPMENT_MAPPING_CAVEAT)

    return chosen.mode, chosen.source


def _is_transmission_only(
    mode: InheritanceMode,
    calculation,
) -> bool:
    if mode == InheritanceMode.MITOCHONDRIAL:
        return True
    return (
        calculation.affected_probability is None
        and calculation.carrier_probability is None
        and calculation.unaffected_probability is None
        and calculation.transmission_probability is not None
    )


def _make_calculation(
    parent1_genotype: ParentGenotype,
    parent2_genotype: ParentGenotype,
    calculation,
    extra_assumptions: Optional[list[str]] = None,
) -> FindingCalculation:
    assumptions = list(calculation.assumptions)
    for assumption in extra_assumptions or []:
        if assumption not in assumptions:
            assumptions.append(assumption)
    return FindingCalculation(
        parent1_genotype=parent1_genotype.value,
        parent2_genotype=parent2_genotype.value,
        genotype_probabilities=dict(
            calculation.genotype_probabilities
        ),
        by_offspring_sex={
            sex: dict(probabilities)
            for sex, probabilities in (
                calculation.by_offspring_sex.items()
            )
        },
        affected_probability=calculation.affected_probability,
        carrier_probability=calculation.carrier_probability,
        unaffected_probability=calculation.unaffected_probability,
        clinical_affected_probability=(
            calculation.clinical_affected_probability
        ),
        transmission_probability=(
            calculation.transmission_probability
        ),
        assumptions=assumptions,
        trace=list(calculation.trace),
    )


def _other_qualifying_variants_caveat(
    parent_number: int,
    gene: Optional[str],
    shared_variant: GeneticVariant,
    profile: ParentGeneticProfile,
) -> Optional[str]:
    normalized_gene = _normalize_gene(gene)
    if normalized_gene is None:
        return None

    shared_key = variant_key(shared_variant)
    has_other = any(
        variant.classification in _QUALIFYING_CLASSIFICATIONS
        and _normalize_gene(variant.gene) == normalized_gene
        and variant_key(variant) != shared_key
        for variant in profile.variants
    )
    if not has_other:
        return None

    return (
        f"Parent {parent_number} carries other qualifying variants in this "
        "gene; per-variant genotype may not represent gene-level status "
        "and phase is not resolved (see compound-heterozygous evaluation)."
    )


def _build_shared_findings(
    comparison: ParentComparisonResult,
    parent1: ParentGeneticProfile,
    parent2: ParentGeneticProfile,
    penetrance: float | None,
) -> list[RiskFinding]:
    results: list[RiskFinding] = []

    for shared in comparison.shared_variants:
        parent1_variant = shared.parent1_variant
        parent2_variant = shared.parent2_variant
        caveats: list[str] = []

        mode, source = _resolve_pair_inheritance(
            parent1_variant,
            parent2_variant,
            caveats,
        )

        if not shared.classification_agrees:
            _append_unique(
                caveats,
                "Parental classifications differ for this variant: "
                f"parent1={parent1_variant.classification.value}, "
                f"parent2={parent2_variant.classification.value}; the "
                "variant is included because both classifications are "
                "qualifying.",
            )
        for note in shared.notes:
            if note.startswith("Classification differs between parents:"):
                continue
            _append_unique(caveats, note)

        gene = _normalize_gene(shared.gene)
        if gene is None:
            gene = (
                _normalize_gene(parent1_variant.gene)
                or _normalize_gene(parent2_variant.gene)
            )
        _append_unique(
            caveats,
            _other_qualifying_variants_caveat(
                parent_number=1,
                gene=gene,
                shared_variant=parent1_variant,
                profile=parent1,
            ),
        )
        _append_unique(
            caveats,
            _other_qualifying_variants_caveat(
                parent_number=2,
                gene=gene,
                shared_variant=parent2_variant,
                profile=parent2,
            ),
        )

        parent1_id = _variant_id(parent1_variant)
        parent2_id = _variant_id(parent2_variant)
        variant_id = parent1_id or parent2_id or "NA"
        condition = (
            parent1_variant.condition
            or parent2_variant.condition
        )

        parent1_status = "unknown"
        parent2_status = "unknown"
        eligibility = FindingEligibility.NOT_CALCULABLE
        reason_code = EligibilityReason.INHERITANCE_UNKNOWN
        reason = _INHERITANCE_UNKNOWN_REASON
        calculation: Optional[FindingCalculation] = None

        if mode != InheritanceMode.UNKNOWN:
            role_assignment = resolve_parent_roles(
                mode,
                parent1.sex,
                parent2.sex,
            )
            if role_assignment is None:
                reason_code = EligibilityReason.PARENT_GENOTYPE_UNKNOWN
                reason = _ROLE_SEX_REASON_TEMPLATE.format(
                    mode=mode.value
                )
            else:
                if role_assignment.parent1_is_mother:
                    mother_variant = parent1_variant
                    father_variant = parent2_variant
                else:
                    mother_variant = parent2_variant
                    father_variant = parent1_variant

                mother_genotype = zygosity_to_genotype(
                    mother_variant.zygosity,
                    mode,
                    role_assignment.mother_sex,
                )
                father_genotype = zygosity_to_genotype(
                    father_variant.zygosity,
                    mode,
                    role_assignment.father_sex,
                )
                if role_assignment.parent1_is_mother:
                    parent1_genotype = mother_genotype
                    parent2_genotype = father_genotype
                else:
                    parent1_genotype = father_genotype
                    parent2_genotype = mother_genotype

                parent1_status = genotype_label(
                    parent1_genotype,
                    mode,
                )
                parent2_status = genotype_label(
                    parent2_genotype,
                    mode,
                )

                if (
                    mother_genotype == ParentGenotype.UNKNOWN
                    or father_genotype == ParentGenotype.UNKNOWN
                ):
                    reason_code = EligibilityReason.PARENT_GENOTYPE_UNKNOWN
                    reason = (
                        "Parent genotype could not be determined for this "
                        f"variant under {mode.value} inheritance "
                        "(parent1 zygosity="
                        f"{parent1_variant.zygosity.value}, parent2 "
                        f"zygosity={parent2_variant.zygosity.value}); no "
                        "probability was calculated."
                    )
                else:
                    engine_result = calculate_offspring_risk(
                        mode,
                        mother_genotype,
                        father_genotype,
                        penetrance=penetrance,
                    )
                    if not engine_result.calculable:
                        reason_code = (
                            EligibilityReason.ENGINE_NOT_CALCULABLE
                        )
                        reason = (
                            engine_result.reason
                            or _ENGINE_FALLBACK_REASON
                        )
                    else:
                        eligibility = FindingEligibility.ELIGIBLE
                        if _is_transmission_only(
                            mode,
                            engine_result,
                        ):
                            reason_code = (
                                EligibilityReason
                                .CALCULATED_TRANSMISSION_ONLY
                            )
                            reason = (
                                engine_result.reason
                                or "Mitochondrial transmission "
                                "probability was calculated; clinical "
                                "affected probability is not modeled "
                                "because heteroplasmy is not modeled."
                            )
                        else:
                            reason_code = EligibilityReason.CALCULATED
                            reason = (
                                "Offspring probabilities were calculated "
                                f"using the {mode.value} inheritance "
                                "model."
                            )
                        calculation = _make_calculation(
                            parent1_genotype,
                            parent2_genotype,
                            engine_result,
                        )

        results.append(
            RiskFinding(
                finding_id=(
                    f"{FindingType.SHARED_VARIANT.value}:"
                    f"{gene or 'NA'}:{variant_id}"
                ),
                finding_type=FindingType.SHARED_VARIANT,
                gene=gene,
                condition=condition,
                inheritance=(
                    mode.value
                    if mode != InheritanceMode.UNKNOWN
                    else None
                ),
                inheritance_source=source,
                parent1_status=parent1_status,
                parent2_status=parent2_status,
                parent1_variants=[
                    _to_finding_variant(parent1_variant)
                ],
                parent2_variants=[
                    _to_finding_variant(parent2_variant)
                ],
                eligibility=eligibility,
                reason_code=reason_code,
                reason=reason,
                calculation=calculation,
                caveats=list(caveats),
            )
        )

    return results


def _build_parent_only_findings(
    comparison: ParentComparisonResult,
    parent1: ParentGeneticProfile,
    parent2: ParentGeneticProfile,
    penetrance: float | None,
) -> list[RiskFinding]:
    results: list[RiskFinding] = []

    for carrier_parent, comparison_findings in (
        ("parent1", comparison.parent1_only),
        ("parent2", comparison.parent2_only),
    ):
        for parent_only in comparison_findings:
            variants = list(parent_only.variants)
            if not variants:
                continue
            primary_variant = variants[0]
            caveats: list[str] = []

            mode, source = _resolve_carrier_inheritance(
                variants,
                caveats,
            )

            carrier_status = "unknown"
            role_assignment = None
            if mode != InheritanceMode.UNKNOWN:
                role_assignment = resolve_parent_roles(
                    mode,
                    parent1.sex,
                    parent2.sex,
                )
                if role_assignment is not None:
                    if carrier_parent == "parent1":
                        carrier_is_mother = (
                            role_assignment.parent1_is_mother
                        )
                    else:
                        carrier_is_mother = (
                            not role_assignment.parent1_is_mother
                        )
                    carrier_sex = (
                        role_assignment.mother_sex
                        if carrier_is_mother
                        else role_assignment.father_sex
                    )
                    carrier_genotype = zygosity_to_genotype(
                        primary_variant.zygosity,
                        mode,
                        carrier_sex,
                    )
                    carrier_status = genotype_label(
                        carrier_genotype,
                        mode,
                    )

            other_parent_status_value = (
                parent_only.other_parent_status.value
            )
            if carrier_parent == "parent1":
                parent1_status = carrier_status
                parent2_status = other_parent_status_value
            else:
                parent1_status = other_parent_status_value
                parent2_status = carrier_status

            eligibility = FindingEligibility.NOT_CALCULABLE
            reason_code = EligibilityReason.INHERITANCE_UNKNOWN
            reason = _INHERITANCE_UNKNOWN_REASON
            calculation: Optional[FindingCalculation] = None

            if mode == InheritanceMode.UNKNOWN:
                pass
            elif (
                parent_only.other_parent_status
                == GeneEvidenceStatus.NOT_DETECTED
            ):
                reason_code = EligibilityReason.OTHER_PARENT_STATUS_UNKNOWN
                reason = _OTHER_PARENT_STATUS_UNKNOWN_REASON
            elif (
                parent_only.other_parent_status
                == GeneEvidenceStatus.UNCERTAIN_VARIANT_ONLY
            ):
                reason_code = (
                    EligibilityReason.OTHER_PARENT_UNCERTAIN_VARIANT
                )
                reason = _OTHER_PARENT_UNCERTAIN_REASON
            elif (
                parent_only.other_parent_status
                == GeneEvidenceStatus.TESTED_NEGATIVE
            ):
                role_assignment = resolve_parent_roles(
                    mode,
                    parent1.sex,
                    parent2.sex,
                )
                if role_assignment is None:
                    eligibility = FindingEligibility.NOT_CALCULABLE
                    reason_code = EligibilityReason.PARENT_GENOTYPE_UNKNOWN
                    reason = _ROLE_SEX_REASON_TEMPLATE.format(
                        mode=mode.value
                    )
                else:
                    if carrier_parent == "parent1":
                        carrier_is_mother = (
                            role_assignment.parent1_is_mother
                        )
                    else:
                        carrier_is_mother = (
                            not role_assignment.parent1_is_mother
                        )
                    carrier_sex = (
                        role_assignment.mother_sex
                        if carrier_is_mother
                        else role_assignment.father_sex
                    )
                    other_sex = (
                        role_assignment.father_sex
                        if carrier_is_mother
                        else role_assignment.mother_sex
                    )
                    carrier_genotype = zygosity_to_genotype(
                        primary_variant.zygosity,
                        mode,
                        carrier_sex,
                    )
                    other_genotype = reference_genotype(
                        mode,
                        other_sex,
                    )
                    if carrier_parent == "parent1":
                        parent1_genotype = carrier_genotype
                        parent2_genotype = other_genotype
                    else:
                        parent1_genotype = other_genotype
                        parent2_genotype = carrier_genotype

                    updated_carrier_status = genotype_label(
                        carrier_genotype,
                        mode,
                    )
                    if carrier_parent == "parent1":
                        parent1_status = updated_carrier_status
                        parent2_status = other_parent_status_value
                    else:
                        parent1_status = other_parent_status_value
                        parent2_status = updated_carrier_status

                    if (
                        carrier_genotype == ParentGenotype.UNKNOWN
                        or other_genotype == ParentGenotype.UNKNOWN
                    ):
                        eligibility = FindingEligibility.NOT_CALCULABLE
                        reason_code = (
                            EligibilityReason.PARENT_GENOTYPE_UNKNOWN
                        )
                        reason = (
                            "Parent genotype could not be determined for "
                            f"this finding under {mode.value} inheritance "
                            "(carrier zygosity="
                            f"{primary_variant.zygosity.value}); no "
                            "probability was calculated."
                        )
                    else:
                        if role_assignment.parent1_is_mother:
                            mother_genotype = parent1_genotype
                            father_genotype = parent2_genotype
                        else:
                            mother_genotype = parent2_genotype
                            father_genotype = parent1_genotype
                        engine_result = calculate_offspring_risk(
                            mode,
                            mother_genotype,
                            father_genotype,
                            penetrance=penetrance,
                        )
                        if not engine_result.calculable:
                            eligibility = FindingEligibility.NOT_CALCULABLE
                            reason_code = (
                                EligibilityReason.ENGINE_NOT_CALCULABLE
                            )
                            reason = (
                                engine_result.reason
                                or _ENGINE_FALLBACK_REASON
                            )
                        else:
                            eligibility = FindingEligibility.ELIGIBLE
                            if _is_transmission_only(
                                mode,
                                engine_result,
                            ):
                                reason_code = (
                                    EligibilityReason
                                    .CALCULATED_TRANSMISSION_ONLY
                                )
                                reason = (
                                    engine_result.reason
                                    or "Mitochondrial transmission "
                                    "probability was calculated; clinical "
                                    "affected probability is not modeled "
                                    "because heteroplasmy is not modeled."
                                )
                            else:
                                reason_code = (
                                    EligibilityReason.CALCULATED
                                )
                                reason = (
                                    "Offspring probabilities were "
                                    "calculated assuming the other parent "
                                    "is not a carrier based on an explicit "
                                    "negative-test assertion for this gene."
                                )
                            calculation = _make_calculation(
                                parent1_genotype,
                                parent2_genotype,
                                engine_result,
                                extra_assumptions=[
                                    _NEGATIVE_TEST_RESIDUAL_RISK_TEXT
                                ],
                            )
                            _append_unique(
                                caveats,
                                _NEGATIVE_TEST_RESIDUAL_RISK_TEXT,
                            )
            else:
                reason_code = EligibilityReason.OTHER_PARENT_STATUS_UNKNOWN
                reason = _OTHER_PARENT_STATUS_UNKNOWN_REASON

            if carrier_parent == "parent1":
                parent1_variant_models = [
                    _to_finding_variant(variant)
                    for variant in variants
                ]
                parent2_variant_models = [
                    _to_finding_variant(variant)
                    for variant in (
                        parent_only.other_parent_uncertain_variants
                    )
                ]
            else:
                parent1_variant_models = [
                    _to_finding_variant(variant)
                    for variant in (
                        parent_only.other_parent_uncertain_variants
                    )
                ]
                parent2_variant_models = [
                    _to_finding_variant(variant)
                    for variant in variants
                ]

            gene = _normalize_gene(parent_only.gene)
            primary_id = _variant_id(primary_variant) or "NA"
            condition = (
                primary_variant.condition
                or next(
                    (
                        variant.condition
                        for variant in variants
                        if variant.condition
                    ),
                    None,
                )
            )

            results.append(
                RiskFinding(
                    finding_id=(
                        f"{FindingType.PARENT_ONLY.value}:"
                        f"{gene or 'NA'}:{primary_id}"
                    ),
                    finding_type=FindingType.PARENT_ONLY,
                    gene=gene,
                    condition=condition,
                    inheritance=(
                        mode.value
                        if mode != InheritanceMode.UNKNOWN
                        else None
                    ),
                    inheritance_source=source,
                    parent1_status=parent1_status,
                    parent2_status=parent2_status,
                    parent1_variants=parent1_variant_models,
                    parent2_variants=parent2_variant_models,
                    eligibility=eligibility,
                    reason_code=reason_code,
                    reason=reason,
                    calculation=calculation,
                    caveats=list(caveats),
                )
            )

    return results


def _qualifying_variants_in_gene(
    profile: ParentGeneticProfile,
    gene: Optional[str],
) -> list[GeneticVariant]:
    if gene is None:
        return []
    return [
        variant
        for variant in profile.variants
        if variant.classification in _QUALIFYING_CLASSIFICATIONS
        and _normalize_gene(variant.gene) == gene
    ]


def _is_known_trans_genotype(genotype: Optional[str]) -> bool:
    if not genotype:
        return False
    text = str(genotype).strip()
    if "/" not in text and "|" not in text:
        return False
    parts = text.replace("|", "/").split("/")
    if len(parts) != 2:
        return False
    first, second = parts[0].strip(), parts[1].strip()
    if not first.isdigit() or not second.isdigit():
        return False
    first_value = int(first)
    second_value = int(second)
    return (
        first_value > 0
        and second_value > 0
        and first_value != second_value
    )


def _has_known_trans_multiallelic(
    variants: list[GeneticVariant],
) -> bool:
    by_site: dict[tuple, list[GeneticVariant]] = {}
    for variant in variants:
        key = variant_key(variant)
        by_site.setdefault((key[0], key[1]), []).append(variant)
    for group in by_site.values():
        if len(group) > 1 and any(
            _is_known_trans_genotype(variant.genotype)
            for variant in group
        ):
            return True
    return False


def _compound_het_parent_status(
    variant: GeneticVariant,
) -> str:
    name = (
        variant.variant_name
        or _variant_id(variant)
        or "unknown variant"
    )
    return f"carrier of {name}"


def _resolve_compound_het_inheritance(
    parent1_variant: GeneticVariant,
    parent2_variant: GeneticVariant,
    caveats: list[str],
) -> tuple[
    InheritanceResolution,
    InheritanceResolution,
    Optional[str],
    Optional[str],
]:
    resolution1 = resolve_inheritance_detailed(parent1_variant)
    resolution2 = resolve_inheritance_detailed(parent2_variant)

    for resolution in (resolution1, resolution2):
        if resolution.unparsed_inheritance_text:
            _append_unique(
                caveats,
                "Inheritance annotation "
                f"{resolution.unparsed_inheritance_text!r} could not be "
                "interpreted.",
            )

    if (
        resolution1.source == INHERITANCE_SOURCE_CONDITION_MAPPING
        or resolution2.source == INHERITANCE_SOURCE_CONDITION_MAPPING
    ):
        _append_unique(caveats, _DEVELOPMENT_MAPPING_CAVEAT)

    if resolution1.mode != resolution2.mode:
        _append_unique(
            caveats,
            "The two variants resolve to different inheritance models "
            f"(parent1={resolution1.mode.value}, "
            f"parent2={resolution2.mode.value}).",
        )

    if (
        resolution1.mode == resolution2.mode
        and resolution1.mode != InheritanceMode.UNKNOWN
    ):
        inheritance_value: Optional[str] = resolution1.mode.value
        sources = {resolution1.source, resolution2.source}
        if INHERITANCE_SOURCE_CONDITION_MAPPING in sources:
            source: Optional[str] = (
                INHERITANCE_SOURCE_CONDITION_MAPPING
            )
        elif INHERITANCE_SOURCE_VARIANT in sources:
            source = INHERITANCE_SOURCE_VARIANT
        else:
            source = None
    else:
        inheritance_value = None
        source = None

    return (
        resolution1,
        resolution2,
        inheritance_value,
        source,
    )


def _build_same_gene_findings(
    comparison: ParentComparisonResult,
    parent1: ParentGeneticProfile,
    parent2: ParentGeneticProfile,
    penetrance: float | None,
) -> list[RiskFinding]:
    results: list[RiskFinding] = []

    for pair in comparison.same_gene_different_variants:
        parent1_variant = pair.parent1_variant
        parent2_variant = pair.parent2_variant
        caveats: list[str] = []

        gene = _normalize_gene(pair.gene)
        (
            resolution1,
            resolution2,
            inheritance_value,
            source,
        ) = _resolve_compound_het_inheritance(
            parent1_variant,
            parent2_variant,
            caveats,
        )
        mode1 = resolution1.mode
        mode2 = resolution2.mode

        if pair.conditions_compatible is True:
            _append_unique(
                caveats,
                "The two variants are annotated with compatible "
                "conditions; transcript compatibility and clinical "
                "significance are not verified here.",
            )
        elif pair.conditions_compatible is False:
            _append_unique(
                caveats,
                "The two variants are annotated with different "
                "conditions; compound-heterozygous condition "
                "compatibility is not established.",
            )
        else:
            _append_unique(
                caveats,
                "Condition compatibility could not be determined because "
                "condition annotation is missing for one or both "
                "variants.",
            )

        for note in pair.notes:
            _append_unique(caveats, note)

        _append_unique(
            caveats,
            "The variants are carried by different parents, so phase "
            "across the two parents is not required; an offspring "
            "inheriting both would carry them in trans.",
        )
        _append_unique(
            caveats,
            "This compound-heterozygous evaluation is a probabilistic "
            "risk estimate, not a clinical diagnosis.",
        )

        known_trans_parent: Optional[int] = None
        unknown_phase_parent: Optional[int] = None
        for parent_number, profile in (
            (1, parent1),
            (2, parent2),
        ):
            qualifying = _qualifying_variants_in_gene(
                profile,
                gene,
            )
            if len(qualifying) <= 1:
                continue
            if _has_known_trans_multiallelic(qualifying):
                if known_trans_parent is None:
                    known_trans_parent = parent_number
            elif unknown_phase_parent is None:
                unknown_phase_parent = parent_number

        eligibility = FindingEligibility.NOT_CALCULABLE
        reason_code = EligibilityReason.INHERITANCE_UNKNOWN
        reason = _INHERITANCE_UNKNOWN_REASON
        calculation: Optional[FindingCalculation] = None
        missing_evidence: list[str] = []

        if (
            mode1 == InheritanceMode.UNKNOWN
            or mode2 == InheritanceMode.UNKNOWN
        ):
            eligibility = FindingEligibility.NOT_CALCULABLE
            reason_code = EligibilityReason.INHERITANCE_UNKNOWN
            reason = _INHERITANCE_UNKNOWN_REASON
        elif (
            mode1 != InheritanceMode.AUTOSOMAL_RECESSIVE
            or mode2 != InheritanceMode.AUTOSOMAL_RECESSIVE
        ):
            eligibility = FindingEligibility.NOT_CALCULABLE
            reason_code = EligibilityReason.ENGINE_NOT_CALCULABLE
            reason = _COMPOUND_HET_AR_ONLY_REASON
            if mode1 != mode2:
                reason += (
                    ". The two variants resolve to different inheritance "
                    "models "
                    f"(parent1={mode1.value}, parent2={mode2.value})."
                )
        elif known_trans_parent is not None:
            eligibility = FindingEligibility.NOT_CALCULABLE
            reason_code = EligibilityReason.PHASE_UNRESOLVED
            reason = _COMPOUND_HET_KNOWN_TRANS_REASON.format(
                parent_number=known_trans_parent,
            )
        elif unknown_phase_parent is not None:
            eligibility = FindingEligibility.NOT_CALCULABLE
            reason_code = EligibilityReason.PHASE_UNRESOLVED
            reason = _COMPOUND_HET_PHASE_UNRESOLVED_REASON.format(
                parent_number=unknown_phase_parent,
            )
            missing_evidence = [_COMPOUND_HET_MISSING_PHASE]
        elif pair.conditions_compatible is False:
            eligibility = FindingEligibility.NOT_CALCULABLE
            reason_code = (
                EligibilityReason.COMPOUND_HET_CONDITION_MISMATCH
            )
            reason = _COMPOUND_HET_CONDITION_MISMATCH_REASON
        elif pair.conditions_compatible is None:
            eligibility = FindingEligibility.PENDING_EVALUATION
            reason_code = (
                EligibilityReason.COMPOUND_HET_EVIDENCE_MISSING
            )
            reason = _COMPOUND_HET_EVIDENCE_MISSING_REASON
            missing_evidence = [_COMPOUND_HET_MISSING_CONDITION]
        elif (
            parent1_variant.zygosity
            not in {
                Zygosity.HETEROZYGOUS,
                Zygosity.HOMOZYGOUS,
            }
            or parent2_variant.zygosity
            not in {
                Zygosity.HETEROZYGOUS,
                Zygosity.HOMOZYGOUS,
            }
        ):
            eligibility = FindingEligibility.NOT_CALCULABLE
            reason_code = EligibilityReason.PARENT_GENOTYPE_UNKNOWN
            reason = (
                "Compound-heterozygous calculation requires each "
                "parental variant to be heterozygous or homozygous; got "
                f"parent1 zygosity={parent1_variant.zygosity.value}, "
                f"parent2 zygosity={parent2_variant.zygosity.value}."
            )
        else:
            evaluation = evaluate_compound_het(
                parent1_variant.zygosity,
                parent2_variant.zygosity,
            )
            if not evaluation.calculable:
                eligibility = FindingEligibility.NOT_CALCULABLE
                reason_code = EligibilityReason.ENGINE_NOT_CALCULABLE
                reason = (
                    evaluation.reason
                    or _ENGINE_FALLBACK_REASON
                )
            else:
                eligibility = FindingEligibility.ELIGIBLE
                reason_code = EligibilityReason.CALCULATED
                reason = _COMPOUND_HET_CALCULATED_REASON
                missing_evidence = [
                    _COMPOUND_HET_MISSING_TRANSCRIPT,
                    _COMPOUND_HET_MISSING_CONFIRMATION,
                ]
                clinical_affected = (
                    evaluation.affected * penetrance
                    if penetrance is not None
                    else None
                )
                trace = list(evaluation.trace)
                trace.extend(
                    [
                        "Parent 1 transmission probability for variant "
                        f"A: {evaluation.transmission_p1}",
                        "Parent 2 transmission probability for variant "
                        f"B: {evaluation.transmission_p2}",
                    ]
                )
                calculation = FindingCalculation(
                    parent1_genotype=(
                        f"variant A ({parent1_variant.zygosity.value})"
                    ),
                    parent2_genotype=(
                        f"variant B ({parent2_variant.zygosity.value})"
                    ),
                    genotype_probabilities={
                        "both_variants_inherited": (
                            evaluation.affected
                        ),
                        "exactly_one_variant_inherited": (
                            evaluation.carrier
                        ),
                        "neither_variant_inherited": (
                            evaluation.unaffected
                        ),
                    },
                    by_offspring_sex={},
                    affected_probability=evaluation.affected,
                    carrier_probability=evaluation.carrier,
                    unaffected_probability=evaluation.unaffected,
                    clinical_affected_probability=clinical_affected,
                    transmission_probability=None,
                    assumptions=list(evaluation.assumptions),
                    trace=trace,
                )

        parent1_id = _variant_id(parent1_variant) or "NA"
        parent2_id = _variant_id(parent2_variant) or "NA"

        results.append(
            RiskFinding(
                finding_id=(
                    f"{FindingType.SAME_GENE_DIFFERENT_VARIANT.value}:"
                    f"{gene or 'NA'}:{parent1_id}+{parent2_id}"
                ),
                finding_type=(
                    FindingType.SAME_GENE_DIFFERENT_VARIANT
                ),
                gene=gene,
                condition=(
                    parent1_variant.condition
                    or parent2_variant.condition
                ),
                inheritance=inheritance_value,
                inheritance_source=source,
                parent1_status=_compound_het_parent_status(
                    parent1_variant
                ),
                parent2_status=_compound_het_parent_status(
                    parent2_variant
                ),
                parent1_variants=[
                    _to_finding_variant(parent1_variant)
                ],
                parent2_variants=[
                    _to_finding_variant(parent2_variant)
                ],
                eligibility=eligibility,
                reason_code=reason_code,
                reason=reason,
                calculation=calculation,
                caveats=list(caveats),
                missing_evidence=list(missing_evidence),
            )
        )

    return results


def _build_uncertain_findings(
    comparison: ParentComparisonResult,
    max_uncertain_findings: int,
) -> tuple[list[RiskFinding], int]:
    vus_findings = [
        uncertain
        for uncertain in comparison.uncertain_findings
        if uncertain.variant.classification
        == VariantClassification.VUS
    ]
    total_vus = len(vus_findings)
    cap = max(0, max_uncertain_findings)
    kept = vus_findings[:cap]

    results: list[RiskFinding] = []
    for uncertain in kept:
        variant = uncertain.variant
        caveats: list[str] = []
        mode, source = _resolve_carrier_inheritance(
            [variant],
            caveats,
        )
        gene = _normalize_gene(variant.gene)
        finding_variant = _to_finding_variant(variant)
        if uncertain.parent == "parent1":
            parent1_variants = [finding_variant]
            parent2_variants: list[FindingVariant] = []
        else:
            parent1_variants = []
            parent2_variants = [finding_variant]

        results.append(
            RiskFinding(
                finding_id=(
                    f"{FindingType.UNCERTAIN_VARIANT.value}:"
                    f"{gene or 'NA'}:"
                    f"{_variant_id(variant) or 'NA'}"
                ),
                finding_type=FindingType.UNCERTAIN_VARIANT,
                gene=gene,
                condition=variant.condition,
                inheritance=(
                    mode.value
                    if mode != InheritanceMode.UNKNOWN
                    else None
                ),
                inheritance_source=source,
                parent1_status=None,
                parent2_status=None,
                parent1_variants=parent1_variants,
                parent2_variants=parent2_variants,
                eligibility=FindingEligibility.EXCLUDED,
                reason_code=(
                    EligibilityReason.UNCERTAIN_CLASSIFICATION
                ),
                reason=_UNCERTAIN_REASON,
                calculation=None,
                caveats=list(caveats),
            )
        )

    return results, total_vus - len(kept)


def _build_unassigned_findings(
    comparison: ParentComparisonResult,
) -> list[RiskFinding]:
    shared_keys = {
        variant_key(finding.parent1_variant)
        for finding in comparison.shared_variants
    } | {
        variant_key(finding.parent2_variant)
        for finding in comparison.shared_variants
    }

    results: list[RiskFinding] = []
    for parent_label in ("parent1", "parent2"):
        for variant in comparison.unassigned_qualifying_variants.get(
            parent_label,
            [],
        ):
            if variant_key(variant) in shared_keys:
                continue
            finding_variant = _to_finding_variant(variant)
            if parent_label == "parent1":
                parent1_variants = [finding_variant]
                parent2_variants: list[FindingVariant] = []
            else:
                parent1_variants = []
                parent2_variants = [finding_variant]

            results.append(
                RiskFinding(
                    finding_id=(
                        f"{FindingType.UNASSIGNED_VARIANT.value}:NA:"
                        f"{_variant_id(variant) or 'NA'}"
                    ),
                    finding_type=FindingType.UNASSIGNED_VARIANT,
                    gene=None,
                    condition=variant.condition,
                    inheritance=None,
                    inheritance_source=None,
                    parent1_status=None,
                    parent2_status=None,
                    parent1_variants=parent1_variants,
                    parent2_variants=parent2_variants,
                    eligibility=FindingEligibility.EXCLUDED,
                    reason_code=EligibilityReason.NO_GENE_ASSIGNED,
                    reason=_NO_GENE_ASSIGNED_REASON,
                    calculation=None,
                    caveats=[],
                )
            )

    return results


def _has_gene_level_evidence(finding: RiskFinding) -> bool:
    for variant in (
        list(finding.parent1_variants)
        + list(finding.parent2_variants)
    ):
        if any(
            "Orphadata inheritance via gene-level" in str(source)
            for source in variant.evidence_sources
        ):
            return True
    return False


def _finding_sort_key(finding: RiskFinding) -> tuple:
    variant_ids = tuple(
        variant.variant_id or ""
        for variant in finding.parent1_variants
    ) + tuple(
        variant.variant_id or ""
        for variant in finding.parent2_variants
    )
    return (
        _FINDING_TYPE_ORDER[finding.finding_type],
        (finding.gene is None, finding.gene or ""),
        variant_ids,
        finding.finding_id,
    )


def _ensure_unique_finding_ids(findings: list[RiskFinding]) -> None:
    counts: dict[str, int] = {}
    used: set[str] = set()
    for finding in findings:
        base = finding.finding_id
        if base not in used:
            used.add(base)
            counts.setdefault(base, 1)
            continue
        count = counts.get(base, 1)
        while True:
            count += 1
            candidate = f"{base}#{count}"
            if candidate not in used:
                break
        counts[base] = count
        finding.finding_id = candidate
        used.add(candidate)


def build_findings(
    comparison: ParentComparisonResult,
    parent1: ParentGeneticProfile,
    parent2: ParentGeneticProfile,
    penetrance: float | None = None,
    max_uncertain_findings: int = 200,
) -> FindingList:
    """
    Build deterministic RiskFinding objects from a parent comparison.

    Pure function: no network, database, or randomness. Findings are sorted
    by finding type (shared, parent-only, same-gene/different-variant,
    uncertain, unassigned), then gene, then variant ids. The returned
    FindingList behaves as a list and exposes
    ``omitted_uncertain_findings`` for VUS findings dropped by the cap.
    """

    findings: list[RiskFinding] = []
    findings.extend(
        _build_shared_findings(
            comparison,
            parent1,
            parent2,
            penetrance,
        )
    )
    findings.extend(
        _build_parent_only_findings(
            comparison,
            parent1,
            parent2,
            penetrance,
        )
    )
    findings.extend(
        _build_same_gene_findings(
            comparison,
            parent1,
            parent2,
            penetrance,
        )
    )

    uncertain_findings, omitted_uncertain = (
        _build_uncertain_findings(
            comparison,
            max_uncertain_findings,
        )
    )
    findings.extend(uncertain_findings)
    findings.extend(_build_unassigned_findings(comparison))

    findings.sort(key=_finding_sort_key)
    _ensure_unique_finding_ids(findings)

    for finding in findings:
        if _has_gene_level_evidence(finding):
            _append_unique(
                finding.caveats,
                _GENE_LEVEL_INHERITANCE_CAVEAT,
            )

    return FindingList(
        findings,
        omitted_uncertain_findings=omitted_uncertain,
    )


def build_findings_with_report(
    comparison: ParentComparisonResult,
    parent1: ParentGeneticProfile,
    parent2: ParentGeneticProfile,
    penetrance: float | None = None,
    max_uncertain_findings: int = 200,
) -> FindingBuildReport:
    """
    Convenience wrapper returning a plain list plus the omitted VUS count.
    """

    findings = build_findings(
        comparison,
        parent1,
        parent2,
        penetrance=penetrance,
        max_uncertain_findings=max_uncertain_findings,
    )
    return FindingBuildReport(
        findings=list(findings),
        omitted_uncertain_findings=(
            findings.omitted_uncertain_findings
        ),
    )
