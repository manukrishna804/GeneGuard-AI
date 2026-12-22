from __future__ import annotations

from pathlib import Path
from typing import Callable

import pytest

from app.modules.consanguinity.normalization import GenomeBuild
from app.modules.consanguinity.parent_comparison import (
    CoordinateMatching,
    GeneEvidenceStatus,
    ParentComparisonResult,
    compare_parents,
)
from app.modules.consanguinity.schemas import (
    GeneticVariant,
    ParentGeneticProfile,
    VariantClassification,
)
from app.modules.consanguinity.vcf_parser import parse_vcf_detailed

NOT_DETECTED_NOTE = (
    "No qualifying variant was detected in the other parent's data; this "
    "is not evidence of non-carrier status unless the gene was "
    "tested/covered."
)
VUS_REASON = (
    "Variant of uncertain significance; excluded from definitive risk "
    "calculation."
)
UNKNOWN_REASON = (
    "Variant has no clinical classification (not annotated or not found "
    "in the annotation source); excluded from definitive risk calculation."
)


def _profile(
    parent_id: str,
    variants: list[GeneticVariant] | None = None,
    tested_negative_genes: list[str] | None = None,
) -> ParentGeneticProfile:
    return ParentGeneticProfile(
        parent_id=parent_id,
        variants=list(variants or []),
        tested_negative_genes=list(tested_negative_genes or []),
    )


def _v(
    make_variant: Callable[..., GeneticVariant],
    gene: str = "CFTR",
    position: int = 100,
    *,
    chromosome: str = "1",
    reference: str = "A",
    alternate: str = "G",
    classification: VariantClassification = (
        VariantClassification.PATHOGENIC
    ),
    condition: str | None = "Test condition",
    **overrides: object,
) -> GeneticVariant:
    return make_variant(
        gene=gene,
        chromosome=chromosome,
        position=position,
        reference=reference,
        alternate=alternate,
        classification=classification,
        condition=condition,
        **overrides,
    )


def _compare(
    parent1: ParentGeneticProfile,
    parent2: ParentGeneticProfile,
    parent1_build: str | GenomeBuild | None = "GRCh38",
    parent2_build: str | GenomeBuild | None = "GRCh38",
) -> ParentComparisonResult:
    return compare_parents(
        parent1,
        parent2,
        parent1_build=parent1_build,
        parent2_build=parent2_build,
    )


# ---------------------------------------------------------------------------
# Shared variants and shared genes
# ---------------------------------------------------------------------------

def test_shared_pathogenic_variant_reported(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant1 = _v(make_variant, "GJB2", 100)
    variant2 = _v(make_variant, "GJB2", 100)

    result = _compare(
        _profile("P1", [variant1]),
        _profile("P2", [variant2]),
    )

    assert len(result.shared_variants) == 1
    finding = result.shared_variants[0]
    assert finding.gene == "GJB2"
    assert finding.variant_id == "1:100:A:G"
    assert finding.classification_agrees is True
    assert finding.notes == []
    assert result.shared_genes == ["GJB2"]
    assert result.parent1_only == []
    assert result.parent2_only == []
    assert result.same_gene_different_variants == []
    assert result.warnings == []


def test_spec_scenario_shared_and_parent_only_genes(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variants = [
        _v(make_variant, "GJB2", 100, chromosome="13"),
        _v(make_variant, "HBB", 200, chromosome="11"),
        _v(make_variant, "CFTR", 300, chromosome="7"),
    ]
    parent2_variants = [
        _v(make_variant, "GJB2", 100, chromosome="13"),
        _v(make_variant, "HBB", 200, chromosome="11"),
        _v(make_variant, "PAH", 400, chromosome="12"),
    ]

    result = _compare(
        _profile("P1", parent1_variants),
        _profile("P2", parent2_variants),
    )

    assert result.shared_genes == ["GJB2", "HBB"]
    assert [finding.gene for finding in result.shared_variants] == [
        "GJB2",
        "HBB",
    ]
    assert [finding.gene for finding in result.parent1_only] == ["CFTR"]
    assert [finding.gene for finding in result.parent2_only] == ["PAH"]
    assert result.same_gene_different_variants == []
    assert (
        result.parent1_only[0].other_parent_status
        == GeneEvidenceStatus.NOT_DETECTED
    )
    assert (
        result.parent2_only[0].other_parent_status
        == GeneEvidenceStatus.NOT_DETECTED
    )


def test_shared_variant_pathogenic_vs_likely_pathogenic_note(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant1 = _v(
        make_variant,
        "CFTR",
        100,
        classification=VariantClassification.PATHOGENIC,
    )
    variant2 = _v(
        make_variant,
        "CFTR",
        100,
        classification=VariantClassification.LIKELY_PATHOGENIC,
    )

    result = _compare(
        _profile("P1", [variant1]),
        _profile("P2", [variant2]),
    )

    assert len(result.shared_variants) == 1
    finding = result.shared_variants[0]
    assert finding.classification_agrees is False
    assert len(finding.notes) == 1
    assert "classification" in finding.notes[0].lower()
    assert "pathogenic" in finding.notes[0].lower()
    assert "likely_pathogenic" in finding.notes[0].lower()
    assert result.warnings == []


def test_chr_prefix_and_trimmed_allele_equivalents_are_shared(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant_chr = _v(
        make_variant,
        "HBB",
        200,
        chromosome="chr11",
        reference="C",
        alternate="T",
    )
    variant_plain = _v(
        make_variant,
        "HBB",
        200,
        chromosome="11",
        reference="C",
        alternate="T",
    )
    variant_trimmed_raw = _v(
        make_variant,
        "CFTR",
        100,
        chromosome="1",
        reference="CAG",
        alternate="CTG",
    )
    variant_trimmed_norm = _v(
        make_variant,
        "CFTR",
        101,
        chromosome="chr1",
        reference="A",
        alternate="T",
    )

    result = _compare(
        _profile("P1", [variant_chr, variant_trimmed_raw]),
        _profile("P2", [variant_plain, variant_trimmed_norm]),
    )

    assert result.shared_genes == ["CFTR", "HBB"]
    assert {
        finding.variant_id for finding in result.shared_variants
    } == {"1:101:A:T", "11:200:C:T"}
    assert result.parent1_only == []
    assert result.parent2_only == []


# ---------------------------------------------------------------------------
# Parent-only findings and evidence status precedence
# ---------------------------------------------------------------------------

def test_parent_only_other_parent_tested_negative(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = _v(make_variant, "CFTR", 100)

    result = _compare(
        _profile("P1", [variant]),
        _profile("P2", tested_negative_genes=[" cftr "]),
    )

    assert len(result.parent1_only) == 1
    finding = result.parent1_only[0]
    assert finding.gene == "CFTR"
    assert finding.carrier_parent == "parent1"
    assert finding.variants == [variant]
    assert (
        finding.other_parent_status
        == GeneEvidenceStatus.TESTED_NEGATIVE
    )
    assert finding.other_parent_uncertain_variants == []
    assert finding.notes == []

    reverse = _compare(
        _profile("P1", tested_negative_genes=["CFTR"]),
        _profile("P2", [variant]),
    )
    assert len(reverse.parent2_only) == 1
    assert (
        reverse.parent2_only[0].other_parent_status
        == GeneEvidenceStatus.TESTED_NEGATIVE
    )


def test_parent_only_other_parent_not_detected_has_note(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = _v(make_variant, "CFTR", 100)

    result = _compare(
        _profile("P1", [variant]),
        _profile("P2"),
    )

    finding = result.parent1_only[0]
    assert (
        finding.other_parent_status
        == GeneEvidenceStatus.NOT_DETECTED
    )
    assert finding.other_parent_uncertain_variants == []
    assert finding.notes == [NOT_DETECTED_NOTE]


def test_parent_only_other_parent_has_uncertain_variant(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    qualifying_variant = _v(make_variant, "CFTR", 100)
    uncertain_variant = _v(
        make_variant,
        "CFTR",
        200,
        classification=VariantClassification.VUS,
    )

    result = _compare(
        _profile("P1", [qualifying_variant]),
        _profile("P2", [uncertain_variant]),
    )

    assert result.shared_genes == []
    assert result.shared_variants == []
    assert len(result.parent1_only) == 1
    finding = result.parent1_only[0]
    assert (
        finding.other_parent_status
        == GeneEvidenceStatus.UNCERTAIN_VARIANT_ONLY
    )
    assert finding.other_parent_uncertain_variants == [
        uncertain_variant
    ]
    assert len(result.uncertain_findings) == 1
    uncertain = result.uncertain_findings[0]
    assert uncertain.parent == "parent2"
    assert uncertain.variant == uncertain_variant
    assert uncertain.reason == VUS_REASON
    assert result.warnings == []


def test_conflicting_negative_assertion_with_qualifying_variant(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = _v(make_variant, "CFTR", 100)

    result = _compare(
        _profile(
            "P1",
            [variant],
            tested_negative_genes=["cftr"],
        ),
        _profile("P2"),
    )

    expected_warning = (
        "conflicting input: parent 1 asserted negative for CFTR but "
        "carries a qualifying variant; the negative assertion was ignored"
    )
    assert expected_warning in result.warnings
    assert len(result.parent1_only) == 1
    assert (
        result.parent1_only[0].other_parent_status
        == GeneEvidenceStatus.NOT_DETECTED
    )


def test_inconsistent_negative_assertion_with_vus(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    qualifying_variant = _v(make_variant, "CFTR", 100)
    vus_variant = _v(
        make_variant,
        "CFTR",
        200,
        classification=VariantClassification.VUS,
    )

    result = _compare(
        _profile("P1", [qualifying_variant]),
        _profile(
            "P2",
            [vus_variant],
            tested_negative_genes=["CFTR"],
        ),
    )

    finding = result.parent1_only[0]
    assert (
        finding.other_parent_status
        == GeneEvidenceStatus.UNCERTAIN_VARIANT_ONLY
    )
    assert finding.other_parent_uncertain_variants == [vus_variant]
    assert any(
        "inconsistent input" in warning
        and "parent 2" in warning
        and "CFTR" in warning
        for warning in result.warnings
    )
    assert not any(
        "conflicting input" in warning
        for warning in result.warnings
    )


# ---------------------------------------------------------------------------
# Same-gene different-variant pairs
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("condition1", "condition2", "expected"),
    [
        ("Cystic fibrosis", " cystic FIBROSIS ", True),
        ("Cystic fibrosis", "Hearing loss", False),
        (None, "Cystic fibrosis", None),
        ("Cystic fibrosis", None, None),
        ("", "Cystic fibrosis", None),
        ("   ", "   ", None),
    ],
)
def test_same_gene_different_variant_conditions_compatible(
    make_variant: Callable[..., GeneticVariant],
    condition1: str | None,
    condition2: str | None,
    expected: bool | None,
) -> None:
    variant1 = _v(
        make_variant,
        "CFTR",
        100,
        condition=condition1,
    )
    variant2 = _v(
        make_variant,
        "CFTR",
        200,
        classification=VariantClassification.LIKELY_PATHOGENIC,
        condition=condition2,
    )

    result = _compare(
        _profile("P1", [variant1]),
        _profile("P2", [variant2]),
    )

    assert result.shared_genes == ["CFTR"]
    assert result.shared_variants == []
    assert len(result.same_gene_different_variants) == 1
    finding = result.same_gene_different_variants[0]
    assert finding.gene == "CFTR"
    assert finding.conditions_compatible is expected
    assert finding.parent1_variant == variant1
    assert finding.parent2_variant == variant2
    assert finding.notes == []


def test_nonqualifying_variants_do_not_create_same_gene_pairs(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant = _v(make_variant, "CFTR", 100)
    parent2_variants = [
        _v(make_variant, "CFTR", 100),
        _v(
            make_variant,
            "CFTR",
            200,
            classification=VariantClassification.VUS,
        ),
        _v(
            make_variant,
            "CFTR",
            300,
            classification=VariantClassification.BENIGN,
        ),
    ]

    result = _compare(
        _profile("P1", [parent1_variant]),
        _profile("P2", parent2_variants),
    )

    assert len(result.shared_variants) == 1
    assert result.same_gene_different_variants == []
    assert [finding.variant.position for finding in result.uncertain_findings] == [
        200
    ]
    assert result.benign_variant_counts == {"parent1": 0, "parent2": 1}


def test_multiple_qualifying_variants_add_phase_unresolved_note(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variants = [
        _v(make_variant, "CFTR", 100),
        _v(make_variant, "CFTR", 200),
        _v(make_variant, "GJB2", 400),
    ]
    parent2_variants = [
        _v(make_variant, "CFTR", 300),
        _v(make_variant, "GJB2", 500),
        _v(make_variant, "GJB2", 600),
    ]

    result = _compare(
        _profile("P1", parent1_variants),
        _profile("P2", parent2_variants),
    )

    assert result.shared_genes == ["CFTR", "GJB2"]
    assert len(result.same_gene_different_variants) == 4
    parent1_note = (
        "Parent 1 carries 2 qualifying variants in this gene; parental "
        "gene-level status and phase are not resolved at this stage."
    )
    parent2_note = (
        "Parent 2 carries 2 qualifying variants in this gene; parental "
        "gene-level status and phase are not resolved at this stage."
    )
    for finding in result.same_gene_different_variants:
        if finding.gene == "CFTR":
            assert parent1_note in finding.notes
        else:
            assert parent2_note in finding.notes


# ---------------------------------------------------------------------------
# Conflicting classifications for the same variant key
# ---------------------------------------------------------------------------

def test_same_key_qualifying_in_one_parent_vus_in_other_not_shared(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    qualifying_variant = _v(make_variant, "CFTR", 100)
    vus_variant = _v(
        make_variant,
        "CFTR",
        100,
        classification=VariantClassification.VUS,
    )

    result = _compare(
        _profile("P1", [qualifying_variant]),
        _profile("P2", [vus_variant]),
    )

    assert result.shared_variants == []
    assert result.shared_genes == []
    assert (
        "same variant has conflicting classifications between parents: "
        "1:100:A:G"
    ) in result.warnings
    assert len(result.parent1_only) == 1
    finding = result.parent1_only[0]
    assert (
        finding.other_parent_status
        == GeneEvidenceStatus.UNCERTAIN_VARIANT_ONLY
    )
    assert finding.other_parent_uncertain_variants == [vus_variant]
    assert len(result.uncertain_findings) == 1
    assert result.uncertain_findings[0].parent == "parent2"
    assert result.uncertain_findings[0].variant == vus_variant
    assert result.uncertain_findings[0].reason == VUS_REASON


# ---------------------------------------------------------------------------
# Gene normalization and unassigned variants
# ---------------------------------------------------------------------------

def test_gene_symbols_are_case_insensitive(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant1 = _v(make_variant, "cftr", 100)
    variant2 = _v(make_variant, " CFTR ", 200)

    result = _compare(
        _profile("P1", [variant1]),
        _profile("P2", [variant2]),
    )

    assert result.shared_genes == ["CFTR"]
    assert len(result.same_gene_different_variants) == 1
    assert result.same_gene_different_variants[0].gene == "CFTR"
    assert result.parent1_only == []
    assert result.parent2_only == []


def test_unassigned_qualifying_variants_and_shared_unassigned(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_none_gene = _v(make_variant, "", 300, alternate="C")
    parent1_none_gene = parent1_none_gene.model_copy(
        update={"gene": None}
    )
    parent1_unknown_gene = _v(
        make_variant,
        "UNKNOWN",
        100,
        alternate="G",
    )
    parent2_unknown_gene = _v(
        make_variant,
        "unknown",
        100,
        alternate="G",
    )
    parent2_empty_gene = _v(
        make_variant,
        "UNKNOWN",
        400,
        alternate="T",
    )

    result = _compare(
        _profile(
            "P1",
            [parent1_none_gene, parent1_unknown_gene],
        ),
        _profile(
            "P2",
            [parent2_empty_gene, parent2_unknown_gene],
        ),
    )

    assert result.shared_genes == []
    assert len(result.shared_variants) == 1
    shared = result.shared_variants[0]
    assert shared.gene is None
    assert shared.variant_id == "1:100:A:G"
    assert result.parent1_only == []
    assert result.parent2_only == []
    assert [
        variant.position
        for variant in result.unassigned_qualifying_variants[
            "parent1"
        ]
    ] == [100, 300]
    assert [
        variant.position
        for variant in result.unassigned_qualifying_variants[
            "parent2"
        ]
    ] == [100, 400]
    assert (
        "parent 1 has 2 unassigned qualifying variant(s) with no gene "
        "annotation"
    ) in result.warnings
    assert (
        "parent 2 has 2 unassigned qualifying variant(s) with no gene "
        "annotation"
    ) in result.warnings


# ---------------------------------------------------------------------------
# Benign variants and uncertain reasons
# ---------------------------------------------------------------------------

def test_benign_variants_counted_but_never_reported(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variants = [
        _v(
            make_variant,
            "CFTR",
            100,
            classification=VariantClassification.BENIGN,
        ),
        _v(
            make_variant,
            "GJB2",
            200,
            classification=VariantClassification.LIKELY_BENIGN,
        ),
    ]
    parent2_variants = [
        _v(
            make_variant,
            "CFTR",
            100,
            classification=VariantClassification.BENIGN,
        ),
        _v(
            make_variant,
            "HBB",
            300,
            classification=VariantClassification.LIKELY_BENIGN,
        ),
    ]

    result = _compare(
        _profile("P1", parent1_variants),
        _profile("P2", parent2_variants),
    )

    assert result.benign_variant_counts == {
        "parent1": 2,
        "parent2": 2,
    }
    assert result.shared_variants == []
    assert result.shared_genes == []
    assert result.same_gene_different_variants == []
    assert result.parent1_only == []
    assert result.parent2_only == []
    assert result.uncertain_findings == []
    assert result.unassigned_qualifying_variants == {
        "parent1": [],
        "parent2": [],
    }
    assert result.warnings == []


def test_vus_and_unknown_classification_reason_text(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    vus_variant = _v(
        make_variant,
        "CFTR",
        100,
        classification=VariantClassification.VUS,
    )
    unknown_variant = _v(
        make_variant,
        "GJB2",
        200,
        classification=VariantClassification.UNKNOWN,
    )

    result = _compare(
        _profile("P1", [vus_variant]),
        _profile("P2", [unknown_variant]),
    )

    assert len(result.uncertain_findings) == 2
    by_parent = {
        finding.parent: finding
        for finding in result.uncertain_findings
    }
    assert by_parent["parent1"].variant == vus_variant
    assert by_parent["parent1"].reason == VUS_REASON
    assert by_parent["parent2"].variant == unknown_variant
    assert by_parent["parent2"].reason == UNKNOWN_REASON


# ---------------------------------------------------------------------------
# Build handling
# ---------------------------------------------------------------------------

def test_same_known_build_enables_coordinate_matching_without_warning(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant1 = _v(make_variant, "CFTR", 100)
    variant2 = _v(make_variant, "CFTR", 100)

    result = _compare(
        _profile("P1", [variant1]),
        _profile("P2", [variant2]),
        parent1_build="GRCh38",
        parent2_build="GRCh38",
    )

    assert result.coordinate_matching == CoordinateMatching.ENABLED
    assert len(result.shared_variants) == 1
    assert result.warnings == []


def test_build_accepts_enum_and_string_values(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant1 = _v(make_variant, "CFTR", 100)
    variant2 = _v(make_variant, "CFTR", 100)

    result = compare_parents(
        _profile("P1", [variant1]),
        _profile("P2", [variant2]),
        parent1_build=GenomeBuild.GRCH38,
        parent2_build="GRCh38",
    )
    assert result.coordinate_matching == CoordinateMatching.ENABLED
    assert result.warnings == []

    result_37 = compare_parents(
        _profile("P1", [variant1]),
        _profile("P2", [variant2]),
        parent1_build="GRCh37",
        parent2_build=GenomeBuild.GRCH37,
    )
    assert result_37.coordinate_matching == CoordinateMatching.ENABLED
    assert result_37.warnings == []


def test_build_mismatch_disables_coordinate_matching_but_runs_gene_level(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variants = [
        _v(make_variant, "CFTR", 100),
        _v(make_variant, "GJB2", 200, chromosome="13"),
    ]
    parent2_variants = [
        _v(make_variant, "CFTR", 100),
        _v(make_variant, "CFTR", 150),
        _v(make_variant, "PAH", 300, chromosome="12"),
    ]

    result = _compare(
        _profile("P1", parent1_variants),
        _profile("P2", parent2_variants),
        parent1_build="GRCh37",
        parent2_build="GRCh38",
    )

    assert (
        result.coordinate_matching
        == CoordinateMatching.DISABLED_BUILD_MISMATCH
    )
    assert result.shared_variants == []
    assert result.shared_genes == ["CFTR"]
    assert len(result.same_gene_different_variants) == 2
    for finding in result.same_gene_different_variants:
        assert finding.gene == "CFTR"
        assert any(
            "variant identity could not be compared" in note.lower()
            and "different builds" in note.lower()
            for note in finding.notes
        )
        assert any(
            "Parent 2 carries 2 qualifying variants in this gene"
            in note
            for note in finding.notes
        )
    assert [finding.gene for finding in result.parent1_only] == ["GJB2"]
    assert [finding.gene for finding in result.parent2_only] == ["PAH"]
    assert (
        result.parent1_only[0].other_parent_status
        == GeneEvidenceStatus.NOT_DETECTED
    )
    assert (
        result.parent2_only[0].other_parent_status
        == GeneEvidenceStatus.NOT_DETECTED
    )
    assert any(
        "variant-level comparison was skipped" in warning.lower()
        and "different genome builds" in warning.lower()
        for warning in result.warnings
    )


@pytest.mark.parametrize(
    ("parent1_build", "parent2_build"),
    [
        (None, None),
        ("unknown", "GRCh38"),
        (GenomeBuild.UNKNOWN, "GRCh38"),
    ],
)
def test_unknown_build_enables_matching_with_warning(
    make_variant: Callable[..., GeneticVariant],
    parent1_build: str | GenomeBuild | None,
    parent2_build: str | GenomeBuild | None,
) -> None:
    variant1 = _v(make_variant, "CFTR", 100)
    variant2 = _v(make_variant, "CFTR", 100)

    result = compare_parents(
        _profile("P1", [variant1]),
        _profile("P2", [variant2]),
        parent1_build=parent1_build,
        parent2_build=parent2_build,
    )

    assert (
        result.coordinate_matching
        == CoordinateMatching.ENABLED_BUILD_UNVERIFIED
    )
    assert len(result.shared_variants) == 1
    assert any(
        "assumes both VCFs use the same build" in warning
        for warning in result.warnings
    )


# ---------------------------------------------------------------------------
# Determinism, immutability, empty cases, summary counts
# ---------------------------------------------------------------------------

def test_shuffled_inputs_produce_equal_results_and_inputs_unchanged(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variants = [
        _v(make_variant, "CFTR", 100, classification=VariantClassification.PATHOGENIC),
        _v(make_variant, "CFTR", 200, classification=VariantClassification.LIKELY_PATHOGENIC),
        _v(make_variant, "GJB2", 300, chromosome="13"),
        _v(make_variant, "HBB", 400, chromosome="11", classification=VariantClassification.VUS),
        _v(make_variant, "BRCA1", 500, chromosome="17", classification=VariantClassification.UNKNOWN),
        _v(make_variant, "UNKNOWN", 600),
        _v(make_variant, "TP53", 700, chromosome="17", classification=VariantClassification.BENIGN),
    ]
    parent2_variants = [
        _v(make_variant, "cftr", 100, classification=VariantClassification.PATHOGENIC, condition="cf"),
        _v(make_variant, "CFTR", 250, classification=VariantClassification.LIKELY_PATHOGENIC, condition="cf"),
        _v(make_variant, "HBB", 400, chromosome="11", classification=VariantClassification.PATHOGENIC),
        _v(make_variant, "BRCA1", 500, chromosome="17", classification=VariantClassification.VUS),
        _v(make_variant, "UNKNOWN", 650),
        _v(make_variant, "PAH", 800, chromosome="12"),
        _v(make_variant, "GJB2", 900, chromosome="13", classification=VariantClassification.LIKELY_BENIGN),
    ]
    parent1 = _profile(
        "P1",
        parent1_variants,
    )
    parent2 = _profile(
        "P2",
        parent2_variants,
        tested_negative_genes=["GJB2"],
    )
    before_parent1 = parent1.model_dump()
    before_parent2 = parent2.model_dump()

    first = _compare(parent1, parent2)
    second = _compare(parent1, parent2)

    assert first.model_dump() == second.model_dump()
    assert parent1.model_dump() == before_parent1
    assert parent2.model_dump() == before_parent2

    shuffled_parent1 = _profile(
        "P1",
        list(reversed(parent1_variants)),
    )
    shuffled_parent2 = _profile(
        "P2",
        list(reversed(parent2_variants)),
        tested_negative_genes=["GJB2"],
    )
    before_shuffled_parent1 = shuffled_parent1.model_dump()
    before_shuffled_parent2 = shuffled_parent2.model_dump()
    shuffled = _compare(shuffled_parent1, shuffled_parent2)

    assert shuffled.model_dump() == first.model_dump()
    assert shuffled_parent1.model_dump() == before_shuffled_parent1
    assert shuffled_parent2.model_dump() == before_shuffled_parent2
    assert first.parent1_only[0].other_parent_status == (
        GeneEvidenceStatus.TESTED_NEGATIVE
    )
    assert first.parent2_only[0].other_parent_status == (
        GeneEvidenceStatus.UNCERTAIN_VARIANT_ONLY
    )
    assert any(
        "same variant has conflicting classifications" in warning
        for warning in first.warnings
    )


def test_empty_profiles_and_summary_counts() -> None:
    result = _compare(
        _profile("P1"),
        _profile("P2"),
    )

    assert result.shared_variants == []
    assert result.shared_genes == []
    assert result.same_gene_different_variants == []
    assert result.parent1_only == []
    assert result.parent2_only == []
    assert result.uncertain_findings == []
    assert result.unassigned_qualifying_variants == {
        "parent1": [],
        "parent2": [],
    }
    assert result.benign_variant_counts == {
        "parent1": 0,
        "parent2": 0,
    }
    assert result.coordinate_matching == CoordinateMatching.ENABLED
    assert result.warnings == []
    assert result.summary_counts() == {
        "shared_variants": 0,
        "shared_genes": 0,
        "same_gene_different_variants": 0,
        "parent1_only": 0,
        "parent2_only": 0,
        "uncertain_findings": 0,
        "warnings": 0,
    }


def test_one_empty_parent_and_summary_counts(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variants = [
        _v(make_variant, "CFTR", 100),
        _v(
            make_variant,
            "GJB2",
            200,
            classification=VariantClassification.VUS,
        ),
        _v(
            make_variant,
            "HBB",
            300,
            classification=VariantClassification.BENIGN,
        ),
    ]

    result = _compare(
        _profile("P1", parent1_variants),
        _profile("P2"),
    )

    assert [finding.gene for finding in result.parent1_only] == ["CFTR"]
    assert result.parent1_only[0].notes == [NOT_DETECTED_NOTE]
    assert result.parent2_only == []
    assert len(result.uncertain_findings) == 1
    assert result.benign_variant_counts == {
        "parent1": 1,
        "parent2": 0,
    }
    assert result.summary_counts() == {
        "shared_variants": 0,
        "shared_genes": 0,
        "same_gene_different_variants": 0,
        "parent1_only": 1,
        "parent2_only": 0,
        "uncertain_findings": 1,
        "warnings": 0,
    }


def test_parent_profile_defaults_tested_negative_genes() -> None:
    profile1 = ParentGeneticProfile(parent_id="P1")
    profile2 = ParentGeneticProfile(parent_id="P2")

    assert profile1.tested_negative_genes == []
    assert profile2.tested_negative_genes == []
    assert (
        profile1.tested_negative_genes
        is not profile2.tested_negative_genes
    )


# ---------------------------------------------------------------------------
# Integration with parsed VCFs
# ---------------------------------------------------------------------------

def _write_integration_vcf(
    path: Path,
    rows: list[str],
) -> Path:
    lines = [
        "##fileformat=VCFv4.2",
        "##reference=GRCh38",
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO"
        "\tFORMAT\tSAMPLE",
        *rows,
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_comparison_integration_with_parsed_vcfs_and_multiallelic(
    tmp_path: Path,
) -> None:
    parent1_path = _write_integration_vcf(
        tmp_path / "parent1.vcf",
        [
            "1\t100\t.\tA\tG\t50\tPASS\tGENE=GJB2\tGT\t0/1",
            "11\t200\t.\tC\tT,TA\t50\tPASS\tGENE=HBB\tGT\t1/2",
        ],
    )
    parent2_path = _write_integration_vcf(
        tmp_path / "parent2.vcf",
        [
            "1\t100\t.\tA\tG\t50\tPASS\tGENE=GJB2\tGT\t0/1",
            "11\t200\t.\tC\tT\t50\tPASS\tGENE=HBB\tGT\t0/1",
            "12\t300\t.\tG\tA\t50\tPASS\tGENE=PAH\tGT\t0/1",
        ],
    )

    parsed1 = parse_vcf_detailed(parent1_path)
    parsed2 = parse_vcf_detailed(parent2_path)

    assert parsed1.genome_build == "GRCh38"
    assert parsed2.genome_build == "GRCh38"
    assert len(parsed1.variants) == 3
    parent1_hbb_records = [
        variant
        for variant in parsed1.variants
        if variant.gene == "HBB"
    ]
    assert len(parent1_hbb_records) == 2
    assert {
        variant.alternate for variant in parent1_hbb_records
    } == {"T", "TA"}
    assert all(
        variant.genotype == "1/2"
        and variant.multiallelic_site is True
        for variant in parent1_hbb_records
    )

    parent1_profile = ParentGeneticProfile(
        parent_id="P1",
        variants=[
            variant.model_copy(
                update={
                    "classification": (
                        VariantClassification.PATHOGENIC
                    )
                }
            )
            for variant in parsed1.variants
        ],
    )
    parent2_profile = ParentGeneticProfile(
        parent_id="P2",
        variants=[
            variant.model_copy(
                update={
                    "classification": (
                        VariantClassification.PATHOGENIC
                    )
                }
            )
            for variant in parsed2.variants
        ],
    )

    result = compare_parents(
        parent1_profile,
        parent2_profile,
        parent1_build=parsed1.genome_build,
        parent2_build=parsed2.genome_build,
    )

    assert result.coordinate_matching == CoordinateMatching.ENABLED
    assert result.shared_genes == ["GJB2", "HBB"]
    assert {
        finding.variant_id for finding in result.shared_variants
    } == {"1:100:A:G", "11:200:C:T"}
    assert result.parent1_only == []
    assert [finding.gene for finding in result.parent2_only] == ["PAH"]
    assert len(result.same_gene_different_variants) == 1
    pair = result.same_gene_different_variants[0]
    assert pair.gene == "HBB"
    assert pair.parent1_variant.alternate == "TA"
    assert pair.parent2_variant.alternate == "T"
    assert any(
        "Parent 1 carries 2 qualifying variants in this gene"
        in note
        for note in pair.notes
    )
    parent1_hbb_alternates = {
        finding.parent1_variant.alternate
        for finding in result.shared_variants
        if finding.gene == "HBB"
    } | {
        finding.parent1_variant.alternate
        for finding in result.same_gene_different_variants
        if finding.gene == "HBB"
    }
    assert parent1_hbb_alternates == {"T", "TA"}
    assert result.uncertain_findings == []
    assert result.benign_variant_counts == {
        "parent1": 0,
        "parent2": 0,
    }
    assert result.warnings == []
