from __future__ import annotations

import logging
from enum import Enum
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

from .normalization import GenomeBuild, check_build_compatibility
from .schemas import (
    GeneticVariant,
    ParentGeneticProfile,
    VariantClassification,
)
from .variant_comparator import variant_key

logger = logging.getLogger(__name__)


class GeneEvidenceStatus(str, Enum):
    HAS_QUALIFYING_VARIANT = "has_qualifying_variant"
    TESTED_NEGATIVE = "tested_negative"
    UNCERTAIN_VARIANT_ONLY = "uncertain_variant_only"
    NOT_DETECTED = "not_detected"


class CoordinateMatching(str, Enum):
    ENABLED = "enabled"
    ENABLED_BUILD_UNVERIFIED = "enabled_build_unverified"
    DISABLED_BUILD_MISMATCH = "disabled_build_mismatch"


class SharedVariantFinding(BaseModel):
    gene: Optional[str] = None
    variant_id: str
    parent1_variant: GeneticVariant
    parent2_variant: GeneticVariant
    classification_agrees: bool
    notes: List[str] = Field(default_factory=list)


class SameGeneDifferentVariantFinding(BaseModel):
    gene: str
    parent1_variant: GeneticVariant
    parent2_variant: GeneticVariant
    conditions_compatible: Optional[bool] = None
    notes: List[str] = Field(default_factory=list)


class ParentOnlyFinding(BaseModel):
    gene: str
    carrier_parent: Literal["parent1", "parent2"]
    variants: List[GeneticVariant]
    other_parent_status: GeneEvidenceStatus
    other_parent_uncertain_variants: List[GeneticVariant] = Field(
        default_factory=list
    )
    notes: List[str] = Field(default_factory=list)


class UncertainFinding(BaseModel):
    parent: Literal["parent1", "parent2"]
    variant: GeneticVariant
    reason: str


class ParentComparisonResult(BaseModel):
    shared_variants: List[SharedVariantFinding] = Field(
        default_factory=list
    )
    shared_genes: List[str] = Field(default_factory=list)
    same_gene_different_variants: List[
        SameGeneDifferentVariantFinding
    ] = Field(default_factory=list)
    parent1_only: List[ParentOnlyFinding] = Field(default_factory=list)
    parent2_only: List[ParentOnlyFinding] = Field(default_factory=list)
    uncertain_findings: List[UncertainFinding] = Field(
        default_factory=list
    )
    unassigned_qualifying_variants: dict[
        str, List[GeneticVariant]
    ] = Field(
        default_factory=lambda: {"parent1": [], "parent2": []}
    )
    benign_variant_counts: dict[str, int] = Field(
        default_factory=lambda: {"parent1": 0, "parent2": 0}
    )
    coordinate_matching: CoordinateMatching = (
        CoordinateMatching.ENABLED
    )
    warnings: List[str] = Field(default_factory=list)

    def summary_counts(self) -> dict[str, int]:
        return {
            "shared_variants": len(self.shared_variants),
            "shared_genes": len(self.shared_genes),
            "same_gene_different_variants": len(
                self.same_gene_different_variants
            ),
            "parent1_only": len(self.parent1_only),
            "parent2_only": len(self.parent2_only),
            "uncertain_findings": len(self.uncertain_findings),
            "warnings": len(self.warnings),
        }


_QUALIFYING_CLASSIFICATIONS = {
    VariantClassification.PATHOGENIC,
    VariantClassification.LIKELY_PATHOGENIC,
}

_UNCERTAIN_CLASSIFICATIONS = {
    VariantClassification.VUS,
    VariantClassification.UNKNOWN,
}

_BENIGN_CLASSIFICATIONS = {
    VariantClassification.BENIGN,
    VariantClassification.LIKELY_BENIGN,
}

_VUS_REASON = (
    "Variant of uncertain significance; excluded from definitive risk "
    "calculation."
)

_UNKNOWN_CLASSIFICATION_REASON = (
    "Variant has no clinical classification (not annotated or not found "
    "in the annotation source); excluded from definitive risk calculation."
)

_NOT_DETECTED_NOTE = (
    "No qualifying variant was detected in the other parent's data; this "
    "is not evidence of non-carrier status unless the gene was "
    "tested/covered."
)

_IDENTITY_NOT_COMPARED_NOTE = (
    "Variant identity could not be compared because the parental VCFs "
    "use different builds."
)


class _ParentVariantBuckets:
    def __init__(
        self,
        variants: List[GeneticVariant],
    ) -> None:
        self.qualifying: List[GeneticVariant] = []
        self.uncertain: List[GeneticVariant] = []
        self.benign_count = 0
        self.qualifying_by_gene: dict[str, List[GeneticVariant]] = {}
        self.uncertain_by_gene: dict[str, List[GeneticVariant]] = {}
        self.unassigned_qualifying: List[GeneticVariant] = []

        for variant in variants:
            classification = variant.classification
            if classification in _QUALIFYING_CLASSIFICATIONS:
                self.qualifying.append(variant)
                gene = _normalize_gene(variant.gene)
                if gene is None:
                    self.unassigned_qualifying.append(variant)
                else:
                    self.qualifying_by_gene.setdefault(gene, []).append(
                        variant
                    )
            elif classification in _UNCERTAIN_CLASSIFICATIONS:
                self.uncertain.append(variant)
                gene = _normalize_gene(variant.gene)
                if gene is not None:
                    self.uncertain_by_gene.setdefault(gene, []).append(
                        variant
                    )
            elif classification in _BENIGN_CLASSIFICATIONS:
                self.benign_count += 1


def _normalize_gene(gene: Optional[str]) -> Optional[str]:
    if gene is None:
        return None
    value = str(gene).strip().upper()
    if not value or value == "UNKNOWN":
        return None
    return value


def _normalize_negative_genes(genes: List[str]) -> set[str]:
    normalized: set[str] = set()
    for gene in genes:
        value = _normalize_gene(gene)
        if value is not None:
            normalized.add(value)
    return normalized


def _coerce_build(
    value: str | GenomeBuild | None,
) -> GenomeBuild:
    if isinstance(value, GenomeBuild):
        return value
    if value is None:
        return GenomeBuild.UNKNOWN
    text = str(value).strip()
    if not text:
        return GenomeBuild.UNKNOWN
    lowered = text.lower()
    for build in GenomeBuild:
        if lowered == build.value.lower() or lowered == build.name.lower():
            return build
    return GenomeBuild.UNKNOWN


def _format_variant_id_from_key(
    key: tuple[str, int | None, str | None, str | None],
) -> str:
    chromosome, position, reference, alternate = key
    return f"{chromosome}:{position}:{reference}:{alternate}"


def _chromosome_sort_key(chromosome: str) -> tuple[int, int, str]:
    if chromosome.isdigit():
        numeric = int(chromosome)
        if 1 <= numeric <= 22:
            return (0, numeric, "")
    if chromosome == "X":
        return (1, 0, "")
    if chromosome == "Y":
        return (1, 1, "")
    if chromosome == "MT":
        return (1, 2, "")
    return (2, 0, chromosome)


def _key_sort_key(
    key: tuple[str, int | None, str | None, str | None],
) -> tuple:
    chromosome, position, reference, alternate = key
    return (
        _chromosome_sort_key(chromosome or ""),
        (0, position) if position is not None else (1, 0),
        (reference or "").upper(),
        (alternate or "").upper(),
    )


def _variant_sort_key(variant: GeneticVariant) -> tuple:
    return _key_sort_key(variant_key(variant))


def _gene_sort_key(gene: Optional[str]) -> tuple[int, str]:
    if gene is None:
        return (1, "")
    return (0, gene)


def _conditions_compatible(
    parent1_variant: GeneticVariant,
    parent2_variant: GeneticVariant,
) -> Optional[bool]:
    left = (parent1_variant.condition or "").strip()
    right = (parent2_variant.condition or "").strip()
    if not left or not right:
        return None
    return left.casefold() == right.casefold()


def _resolve_negative_assertions(
    parent_number: int,
    asserted_negative: set[str],
    qualifying_by_gene: dict[str, List[GeneticVariant]],
    uncertain_by_gene: dict[str, List[GeneticVariant]],
    warnings: set[str],
) -> set[str]:
    conflicts = asserted_negative & set(qualifying_by_gene)
    for gene in sorted(conflicts):
        warnings.add(
            f"conflicting input: parent {parent_number} asserted negative "
            f"for {gene} but carries a qualifying variant; the negative "
            "assertion was ignored"
        )

    effective_negative = asserted_negative - conflicts

    inconsistent = effective_negative & set(uncertain_by_gene)
    for gene in sorted(inconsistent):
        warnings.add(
            f"inconsistent input: parent {parent_number} asserted negative "
            f"for {gene} but has uncertain variant(s) in this gene; "
            "negative assertion not used"
        )

    return effective_negative


def _build_parent_only_findings(
    carrier_parent: Literal["parent1", "parent2"],
    carrier_qualifying_by_gene: dict[str, List[GeneticVariant]],
    other_qualifying_by_gene: dict[str, List[GeneticVariant]],
    other_uncertain_by_gene: dict[str, List[GeneticVariant]],
    other_effective_negative: set[str],
) -> List[ParentOnlyFinding]:
    findings: List[ParentOnlyFinding] = []

    for gene in sorted(carrier_qualifying_by_gene):
        if gene in other_qualifying_by_gene:
            continue

        carrier_variants = sorted(
            carrier_qualifying_by_gene[gene],
            key=_variant_sort_key,
        )
        other_uncertain = sorted(
            other_uncertain_by_gene.get(gene, []),
            key=_variant_sort_key,
        )

        if other_uncertain:
            status = GeneEvidenceStatus.UNCERTAIN_VARIANT_ONLY
            notes: List[str] = []
        elif gene in other_effective_negative:
            status = GeneEvidenceStatus.TESTED_NEGATIVE
            notes = []
        else:
            status = GeneEvidenceStatus.NOT_DETECTED
            notes = [_NOT_DETECTED_NOTE]

        findings.append(
            ParentOnlyFinding(
                gene=gene,
                carrier_parent=carrier_parent,
                variants=carrier_variants,
                other_parent_status=status,
                other_parent_uncertain_variants=other_uncertain,
                notes=sorted(notes),
            )
        )

    findings.sort(
        key=lambda finding: (
            finding.gene,
            tuple(
                _variant_sort_key(variant)
                for variant in finding.variants
            ),
        )
    )
    return findings


def compare_parents(
    parent1: ParentGeneticProfile,
    parent2: ParentGeneticProfile,
    parent1_build: str | GenomeBuild | None = None,
    parent2_build: str | GenomeBuild | None = None,
) -> ParentComparisonResult:
    """
    Compare two parent profiles and report explicit parent evidence status.

    This layer is deterministic and performs no network, database, or
    random operations. Gene symbols are compared after stripping whitespace
    and uppercasing; gene aliases and renamed symbols are NOT resolved.
    Absence of a variant is never treated as evidence of non-carrier status:
    only an explicit ``tested_negative_genes`` assertion supports a tested
    negative result. Parental phase and gene-level parent status are not
    resolved in this step, and no offspring risk is calculated here.
    Coordinate matching is disabled when the two builds are known to differ;
    when either build is unknown, matching proceeds with an explicit warning.
    """

    build1 = _coerce_build(parent1_build)
    build2 = _coerce_build(parent2_build)
    warnings: set[str] = set()

    compatibility_warning = check_build_compatibility(build1, build2)
    if build1 == GenomeBuild.UNKNOWN or build2 == GenomeBuild.UNKNOWN:
        coordinate_matching = (
            CoordinateMatching.ENABLED_BUILD_UNVERIFIED
        )
        warnings.add(
            "Coordinate-based matching assumes both VCFs use the same "
            "build; "
            f"{compatibility_warning}"
        )
    elif build1 != build2:
        coordinate_matching = (
            CoordinateMatching.DISABLED_BUILD_MISMATCH
        )
        warnings.add(
            "Variant-level comparison was skipped because the parental "
            "VCFs use different genome builds "
            f"({build1.value} vs {build2.value}). "
            f"{compatibility_warning}"
        )
    else:
        coordinate_matching = CoordinateMatching.ENABLED

    parent1_buckets = _ParentVariantBuckets(parent1.variants)
    parent2_buckets = _ParentVariantBuckets(parent2.variants)

    parent1_asserted_negative = _normalize_negative_genes(
        parent1.tested_negative_genes
    )
    parent2_asserted_negative = _normalize_negative_genes(
        parent2.tested_negative_genes
    )

    parent1_negative = _resolve_negative_assertions(
        parent_number=1,
        asserted_negative=parent1_asserted_negative,
        qualifying_by_gene=parent1_buckets.qualifying_by_gene,
        uncertain_by_gene=parent1_buckets.uncertain_by_gene,
        warnings=warnings,
    )
    parent2_negative = _resolve_negative_assertions(
        parent_number=2,
        asserted_negative=parent2_asserted_negative,
        qualifying_by_gene=parent2_buckets.qualifying_by_gene,
        uncertain_by_gene=parent2_buckets.uncertain_by_gene,
        warnings=warnings,
    )

    unassigned = {
        "parent1": sorted(
            parent1_buckets.unassigned_qualifying,
            key=_variant_sort_key,
        ),
        "parent2": sorted(
            parent2_buckets.unassigned_qualifying,
            key=_variant_sort_key,
        ),
    }
    for parent_number, label in ((1, "parent1"), (2, "parent2")):
        count = len(unassigned[label])
        if count > 0:
            warnings.add(
                f"parent {parent_number} has {count} unassigned qualifying "
                "variant(s) with no gene annotation"
            )

    shared_variants: List[SharedVariantFinding] = []

    if coordinate_matching != CoordinateMatching.DISABLED_BUILD_MISMATCH:
        parent1_qualifying_by_key: dict[tuple, List[GeneticVariant]] = {}
        parent2_qualifying_by_key: dict[tuple, List[GeneticVariant]] = {}
        for variant in parent1_buckets.qualifying:
            parent1_qualifying_by_key.setdefault(
                variant_key(variant),
                [],
            ).append(variant)
        for variant in parent2_buckets.qualifying:
            parent2_qualifying_by_key.setdefault(
                variant_key(variant),
                [],
            ).append(variant)

        parent1_all_keys = {
            variant_key(variant)
            for variant in parent1.variants
        }
        parent2_all_keys = {
            variant_key(variant)
            for variant in parent2.variants
        }

        for key in sorted(
            parent1_all_keys & parent2_all_keys,
            key=_key_sort_key,
        ):
            parent1_has_qualifying = bool(
                parent1_qualifying_by_key.get(key)
            )
            parent2_has_qualifying = bool(
                parent2_qualifying_by_key.get(key)
            )
            if parent1_has_qualifying != parent2_has_qualifying:
                warnings.add(
                    "same variant has conflicting classifications between "
                    "parents: "
                    f"{_format_variant_id_from_key(key)}"
                )

        shared_keys = (
            parent1_qualifying_by_key.keys()
            & parent2_qualifying_by_key.keys()
        )
        for key in sorted(shared_keys, key=_key_sort_key):
            parent1_matches = sorted(
                parent1_qualifying_by_key[key],
                key=_variant_sort_key,
            )
            parent2_matches = sorted(
                parent2_qualifying_by_key[key],
                key=_variant_sort_key,
            )
            for parent1_variant in parent1_matches:
                for parent2_variant in parent2_matches:
                    notes: List[str] = []
                    parent1_gene = _normalize_gene(
                        parent1_variant.gene
                    )
                    parent2_gene = _normalize_gene(
                        parent2_variant.gene
                    )
                    if parent1_gene == parent2_gene:
                        gene = parent1_gene
                    elif parent1_gene is None:
                        gene = parent2_gene
                    elif parent2_gene is None:
                        gene = parent1_gene
                    else:
                        gene = parent1_gene
                        notes.append(
                            "Gene annotation differs between parents: "
                            f"parent1={parent1_gene}, "
                            f"parent2={parent2_gene}."
                        )

                    classification_agrees = (
                        parent1_variant.classification
                        == parent2_variant.classification
                    )
                    if not classification_agrees:
                        notes.append(
                            "Classification differs between parents: "
                            f"parent1="
                            f"{parent1_variant.classification.value}, "
                            f"parent2="
                            f"{parent2_variant.classification.value}; "
                            "variant is included because both "
                            "classifications are qualifying."
                        )

                    shared_variants.append(
                        SharedVariantFinding(
                            gene=gene,
                            variant_id=_format_variant_id_from_key(
                                key
                            ),
                            parent1_variant=parent1_variant,
                            parent2_variant=parent2_variant,
                            classification_agrees=(
                                classification_agrees
                            ),
                            notes=sorted(notes),
                        )
                    )

    shared_variants.sort(
        key=lambda finding: (
            _gene_sort_key(finding.gene),
            _variant_sort_key(finding.parent1_variant),
            _variant_sort_key(finding.parent2_variant),
            finding.variant_id,
        )
    )

    shared_genes = sorted(
        set(parent1_buckets.qualifying_by_gene)
        & set(parent2_buckets.qualifying_by_gene)
    )

    same_gene_findings: List[SameGeneDifferentVariantFinding] = []
    for gene in shared_genes:
        parent1_variants = sorted(
            parent1_buckets.qualifying_by_gene[gene],
            key=_variant_sort_key,
        )
        parent2_variants = sorted(
            parent2_buckets.qualifying_by_gene[gene],
            key=_variant_sort_key,
        )

        count_notes: List[str] = []
        if len(parent1_variants) > 1:
            count_notes.append(
                f"Parent 1 carries {len(parent1_variants)} qualifying "
                "variants in this gene; parental gene-level status and "
                "phase are not resolved at this stage."
            )
        if len(parent2_variants) > 1:
            count_notes.append(
                f"Parent 2 carries {len(parent2_variants)} qualifying "
                "variants in this gene; parental gene-level status and "
                "phase are not resolved at this stage."
            )

        for parent1_variant in parent1_variants:
            for parent2_variant in parent2_variants:
                if (
                    coordinate_matching
                    == CoordinateMatching.DISABLED_BUILD_MISMATCH
                ):
                    notes = [
                        _IDENTITY_NOT_COMPARED_NOTE,
                        *count_notes,
                    ]
                else:
                    if (
                        variant_key(parent1_variant)
                        == variant_key(parent2_variant)
                    ):
                        continue
                    notes = list(count_notes)

                same_gene_findings.append(
                    SameGeneDifferentVariantFinding(
                        gene=gene,
                        parent1_variant=parent1_variant,
                        parent2_variant=parent2_variant,
                        conditions_compatible=(
                            _conditions_compatible(
                                parent1_variant,
                                parent2_variant,
                            )
                        ),
                        notes=sorted(notes),
                    )
                )

    same_gene_findings.sort(
        key=lambda finding: (
            finding.gene,
            _variant_sort_key(finding.parent1_variant),
            _variant_sort_key(finding.parent2_variant),
        )
    )

    parent1_only = _build_parent_only_findings(
        carrier_parent="parent1",
        carrier_qualifying_by_gene=(
            parent1_buckets.qualifying_by_gene
        ),
        other_qualifying_by_gene=(
            parent2_buckets.qualifying_by_gene
        ),
        other_uncertain_by_gene=(
            parent2_buckets.uncertain_by_gene
        ),
        other_effective_negative=parent2_negative,
    )
    parent2_only = _build_parent_only_findings(
        carrier_parent="parent2",
        carrier_qualifying_by_gene=(
            parent2_buckets.qualifying_by_gene
        ),
        other_qualifying_by_gene=(
            parent1_buckets.qualifying_by_gene
        ),
        other_uncertain_by_gene=(
            parent1_buckets.uncertain_by_gene
        ),
        other_effective_negative=parent1_negative,
    )

    uncertain_findings: List[UncertainFinding] = []
    for parent_label, buckets in (
        ("parent1", parent1_buckets),
        ("parent2", parent2_buckets),
    ):
        for variant in buckets.uncertain:
            if variant.classification == VariantClassification.VUS:
                reason = _VUS_REASON
            else:
                reason = _UNKNOWN_CLASSIFICATION_REASON
            uncertain_findings.append(
                UncertainFinding(
                    parent=parent_label,
                    variant=variant,
                    reason=reason,
                )
            )

    uncertain_findings.sort(
        key=lambda finding: (
            _gene_sort_key(
                _normalize_gene(finding.variant.gene)
            ),
            _variant_sort_key(finding.variant),
            finding.parent,
            finding.reason,
        )
    )

    result = ParentComparisonResult(
        shared_variants=shared_variants,
        shared_genes=shared_genes,
        same_gene_different_variants=same_gene_findings,
        parent1_only=parent1_only,
        parent2_only=parent2_only,
        uncertain_findings=uncertain_findings,
        unassigned_qualifying_variants=unassigned,
        benign_variant_counts={
            "parent1": parent1_buckets.benign_count,
            "parent2": parent2_buckets.benign_count,
        },
        coordinate_matching=coordinate_matching,
        warnings=sorted(warnings),
    )

    logger.info(
        "Parent comparison summary: %s",
        result.summary_counts(),
    )
    return result
