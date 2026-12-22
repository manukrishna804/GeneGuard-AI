from __future__ import annotations

import logging
from typing import Callable

import pytest

from app.modules.consanguinity.genetics_engine import (
    InheritanceMode,
    ParentGenotype,
    Sex,
)
from app.modules.consanguinity.inheritance import (
    INHERITANCE_SOURCE_CONDITION_MAPPING,
    INHERITANCE_SOURCE_VARIANT,
    parse_inheritance_text,
    resolve_inheritance,
    resolve_inheritance_detailed,
)
from app.modules.consanguinity.finding_builder import (
    build_findings,
    build_findings_with_report,
    reference_genotype,
)
from app.modules.consanguinity.parent_comparison import compare_parents
from app.modules.consanguinity.schemas import (
    EligibilityReason,
    FindingEligibility,
    FindingType,
    GeneticVariant,
    ParentGeneticProfile,
    ParentSex,
    VariantClassification,
    Zygosity,
)
from app.modules.consanguinity.variant_annotation import (
    annotate_variants_with_report,
)


def _profile(
    parent_id: str,
    variants: list[GeneticVariant] | None = None,
    *,
    sex: ParentSex = ParentSex.UNKNOWN,
    tested_negative_genes: list[str] | None = None,
) -> ParentGeneticProfile:
    return ParentGeneticProfile(
        parent_id=parent_id,
        sex=sex,
        variants=list(variants or []),
        tested_negative_genes=list(tested_negative_genes or []),
    )


def _build(
    parent1: ParentGeneticProfile,
    parent2: ParentGeneticProfile,
    *,
    parent1_build: str = "GRCh38",
    parent2_build: str = "GRCh38",
    penetrance: float | None = None,
    max_uncertain_findings: int = 200,
):
    comparison = compare_parents(
        parent1,
        parent2,
        parent1_build=parent1_build,
        parent2_build=parent2_build,
    )
    findings = build_findings(
        comparison,
        parent1,
        parent2,
        penetrance=penetrance,
        max_uncertain_findings=max_uncertain_findings,
    )
    return comparison, findings


# ---------------------------------------------------------------------------
# Inheritance parsing / resolution
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("autosomal recessive", InheritanceMode.AUTOSOMAL_RECESSIVE),
        ("Autosomal Recessive", InheritanceMode.AUTOSOMAL_RECESSIVE),
        ("autosomal-recessive", InheritanceMode.AUTOSOMAL_RECESSIVE),
        ("autosomal_recessive", InheritanceMode.AUTOSOMAL_RECESSIVE),
        ("  AUTOSOMAL   RECESSIVE ", InheritanceMode.AUTOSOMAL_RECESSIVE),
        ("AR", InheritanceMode.AUTOSOMAL_RECESSIVE),
        ("ar", InheritanceMode.AUTOSOMAL_RECESSIVE),
        ("autosomal dominant", InheritanceMode.AUTOSOMAL_DOMINANT),
        ("AD", InheritanceMode.AUTOSOMAL_DOMINANT),
        ("autosomal_dominant", InheritanceMode.AUTOSOMAL_DOMINANT),
        ("x-linked recessive", InheritanceMode.X_LINKED_RECESSIVE),
        ("X-linked recessive", InheritanceMode.X_LINKED_RECESSIVE),
        ("X linked recessive", InheritanceMode.X_LINKED_RECESSIVE),
        ("x_linked_recessive", InheritanceMode.X_LINKED_RECESSIVE),
        ("XLR", InheritanceMode.X_LINKED_RECESSIVE),
        ("x-linked dominant", InheritanceMode.X_LINKED_DOMINANT),
        ("XLD", InheritanceMode.X_LINKED_DOMINANT),
        ("x_linked_dominant", InheritanceMode.X_LINKED_DOMINANT),
        ("x-linked", InheritanceMode.UNKNOWN),
        ("x linked", InheritanceMode.UNKNOWN),
        ("mitochondrial", InheritanceMode.MITOCHONDRIAL),
        ("Mitochondrial Inheritance", InheritanceMode.MITOCHONDRIAL),
        ("mitochondrial myopathy", InheritanceMode.UNKNOWN),
        ("maternal", InheritanceMode.UNKNOWN),
        ("maternal inheritance", InheritanceMode.UNKNOWN),
        ("digenic", InheritanceMode.UNKNOWN),
        ("multifactorial", InheritanceMode.UNKNOWN),
        ("not provided", InheritanceMode.UNKNOWN),
        ("something unknown", InheritanceMode.UNKNOWN),
        ("", InheritanceMode.UNKNOWN),
        ("   ", InheritanceMode.UNKNOWN),
        (None, InheritanceMode.UNKNOWN),
    ],
)
def test_parse_inheritance_text_table(
    text: str | None,
    expected: InheritanceMode,
) -> None:
    assert parse_inheritance_text(text) == expected


def test_resolve_inheritance_variant_annotation(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = make_variant(inheritance="Autosomal recessive")

    assert resolve_inheritance(variant) == (
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        INHERITANCE_SOURCE_VARIANT,
    )
    details = resolve_inheritance_detailed(variant)
    assert details.unparsed_inheritance_text is None


def test_resolve_inheritance_dev_mapping_fallback(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = make_variant(
        condition="Cystic fibrosis",
        inheritance=None,
    )

    assert resolve_inheritance(variant) == (
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        INHERITANCE_SOURCE_CONDITION_MAPPING,
    )
    details = resolve_inheritance_detailed(variant)
    assert details.unparsed_inheritance_text is None


def test_resolve_inheritance_unknown(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = make_variant(
        condition="Beta thalassemia",
        inheritance=None,
    )

    assert resolve_inheritance(variant) == (
        InheritanceMode.UNKNOWN,
        None,
    )


def test_resolve_inheritance_unparseable_text_with_dev_mapping_conflict(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = make_variant(
        condition="Cystic fibrosis",
        inheritance="Digenic",
    )

    mode, source = resolve_inheritance(variant)
    assert mode == InheritanceMode.AUTOSOMAL_RECESSIVE
    assert source == INHERITANCE_SOURCE_CONDITION_MAPPING

    details = resolve_inheritance_detailed(variant)
    assert details.unparsed_inheritance_text == "Digenic"


@pytest.mark.parametrize(
    ("mode", "sex", "expected"),
    [
        (
            InheritanceMode.AUTOSOMAL_RECESSIVE,
            Sex.UNKNOWN,
            ParentGenotype.HOM_REF,
        ),
        (
            InheritanceMode.AUTOSOMAL_DOMINANT,
            Sex.UNKNOWN,
            ParentGenotype.HOM_REF,
        ),
        (
            InheritanceMode.X_LINKED_RECESSIVE,
            Sex.FEMALE,
            ParentGenotype.HOM_REF,
        ),
        (
            InheritanceMode.X_LINKED_RECESSIVE,
            Sex.MALE,
            ParentGenotype.HEMI_REF,
        ),
        (
            InheritanceMode.X_LINKED_DOMINANT,
            Sex.FEMALE,
            ParentGenotype.HOM_REF,
        ),
        (
            InheritanceMode.X_LINKED_DOMINANT,
            Sex.MALE,
            ParentGenotype.HEMI_REF,
        ),
        (
            InheritanceMode.X_LINKED_RECESSIVE,
            Sex.UNKNOWN,
            ParentGenotype.UNKNOWN,
        ),
        (
            InheritanceMode.X_LINKED_DOMINANT,
            Sex.UNKNOWN,
            ParentGenotype.UNKNOWN,
        ),
        (
            InheritanceMode.MITOCHONDRIAL,
            Sex.UNKNOWN,
            ParentGenotype.HOM_REF,
        ),
        (
            InheritanceMode.UNKNOWN,
            Sex.FEMALE,
            ParentGenotype.UNKNOWN,
        ),
    ],
)
def test_reference_genotype_table(
    mode: InheritanceMode,
    sex: Sex,
    expected: ParentGenotype,
) -> None:
    assert reference_genotype(mode, sex) == expected


# ---------------------------------------------------------------------------
# Shared-variant findings
# ---------------------------------------------------------------------------

def test_shared_variant_eligible_calculation_and_variant_summary(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant1 = make_variant(
        chromosome="chr7",
        position=117199644,
        reference="G",
        alternate="A",
        genotype="0/1",
        quality=99.0,
        filter_status="PASS",
        read_depth=42,
        original_representation="chr7:117199644:G:A",
        evidence_sources=["ClinVar", "ExtraSource"],
    )
    variant2 = make_variant(
        chromosome="7",
        position=117199644,
        reference="G",
        alternate="A",
        genotype="0/1",
        evidence_sources=["ClinVar"],
    )

    _, findings = _build(
        _profile("parent1", [variant1]),
        _profile("parent2", [variant2]),
    )

    assert len(findings) == 1
    finding = findings[0]
    assert finding.finding_type == FindingType.SHARED_VARIANT
    assert finding.finding_id == (
        "shared_variant:CFTR:7:117199644:G:A"
    )
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert finding.reason_code == EligibilityReason.CALCULATED
    assert finding.gene == "CFTR"
    assert finding.condition == "Cystic fibrosis"
    assert finding.inheritance == "autosomal_recessive"
    assert (
        finding.inheritance_source
        == INHERITANCE_SOURCE_VARIANT
    )
    assert finding.parent1_status == "carrier"
    assert finding.parent2_status == "carrier"
    assert finding.calculation is not None
    calc = finding.calculation
    assert calc.parent1_genotype == "het"
    assert calc.parent2_genotype == "het"
    assert calc.affected_probability == pytest.approx(0.25)
    assert calc.carrier_probability == pytest.approx(0.5)
    assert calc.unaffected_probability == pytest.approx(0.25)
    assert calc.genotype_probabilities["hom_alt"] == pytest.approx(0.25)
    assert calc.by_offspring_sex["male"]["het"] == pytest.approx(0.5)
    assert calc.assumptions
    assert calc.trace

    p1_summary = finding.parent1_variants[0]
    assert p1_summary.variant_id == "7:117199644:G:A"
    assert p1_summary.gene == "CFTR"
    assert p1_summary.classification == VariantClassification.PATHOGENIC
    assert p1_summary.zygosity == Zygosity.HETEROZYGOUS
    assert p1_summary.genotype == "0/1"
    assert p1_summary.evidence_sources == ["ClinVar", "ExtraSource"]
    assert p1_summary.quality == 99.0
    assert p1_summary.filter_status == "PASS"
    assert p1_summary.read_depth == 42
    assert (
        p1_summary.original_representation
        == "chr7:117199644:G:A"
    )
    assert finding.parent2_variants[0].evidence_sources == ["ClinVar"]


def test_shared_variant_classification_disagreement_caveat(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    _, findings = _build(
        _profile(
            "parent1",
            [
                make_variant(
                    classification=VariantClassification.PATHOGENIC
                )
            ],
        ),
        _profile(
            "parent2",
            [
                make_variant(
                    classification=(
                        VariantClassification.LIKELY_PATHOGENIC
                    )
                )
            ],
        ),
    )

    finding = findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert any(
        "classifications differ" in caveat.lower()
        and "pathogenic" in caveat.lower()
        and "likely_pathogenic" in caveat.lower()
        for caveat in finding.caveats
    )


def test_shared_variant_inheritance_unknown_not_calculable(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = make_variant(
        condition="Beta thalassemia",
        inheritance=None,
    )
    _, findings = _build(
        _profile("parent1", [variant]),
        _profile("parent2", [variant]),
    )

    finding = findings[0]
    assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
    assert (
        finding.reason_code
        == EligibilityReason.INHERITANCE_UNKNOWN
    )
    assert finding.reason == (
        "The inheritance model for this condition could not be "
        "determined from the available annotation; no probability was "
        "calculated."
    )
    assert finding.calculation is None
    assert finding.inheritance is None
    assert finding.inheritance_source is None


def test_shared_variant_dev_mapping_only_adds_not_authoritative_caveat(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = make_variant(
        condition="Cystic fibrosis",
        inheritance=None,
    )
    _, findings = _build(
        _profile("parent1", [variant]),
        _profile("parent2", [variant]),
    )

    finding = findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert (
        finding.inheritance_source
        == INHERITANCE_SOURCE_CONDITION_MAPPING
    )
    assert any(
        "development condition mapping" in caveat
        and "not authoritative" in caveat
        for caveat in finding.caveats
    )


def test_shared_variant_gene_level_evidence_adds_caveat_only_when_present(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    expected_caveat = (
        "Inheritance model was inferred at gene level (all Orphadata "
        "disorders linked to this gene agree), not from this variant's "
        "specific condition."
    )
    gene_level_variant = make_variant(
        condition="Cystic fibrosis",
        inheritance="autosomal_recessive",
        evidence_sources=[
            "ClinVar",
            "Orphadata inheritance via gene-level "
            "(all linked disorders agree)",
        ],
    )
    direct_variant = make_variant(
        condition="Cystic fibrosis",
        inheritance="autosomal_recessive",
        evidence_sources=[
            "ClinVar",
            "Orphadata inheritance via Orphanet ID 1080 for condition "
            "'Cystic fibrosis'",
        ],
    )
    named_no_link_variant = make_variant(
        condition="Cystic fibrosis",
        inheritance="autosomal_recessive",
        evidence_sources=[
            "ClinVar",
            "No Orphadata inheritance found for condition "
            "'Cystic fibrosis'; gene-level inference not applied to a "
            "named condition.",
        ],
    )

    _, gene_level_findings = _build(
        _profile("parent1", [gene_level_variant]),
        _profile("parent2", [gene_level_variant]),
    )
    _, direct_findings = _build(
        _profile("parent1", [direct_variant]),
        _profile("parent2", [direct_variant]),
    )
    _, named_no_link_findings = _build(
        _profile("parent1", [named_no_link_variant]),
        _profile("parent2", [named_no_link_variant]),
    )

    gene_level_finding = gene_level_findings[0]
    direct_finding = direct_findings[0]
    named_no_link_finding = named_no_link_findings[0]
    assert gene_level_finding.eligibility == FindingEligibility.ELIGIBLE
    assert gene_level_finding.reason_code == EligibilityReason.CALCULATED
    assert gene_level_finding.caveats.count(expected_caveat) == 1
    assert direct_finding.eligibility == FindingEligibility.ELIGIBLE
    assert direct_finding.reason_code == EligibilityReason.CALCULATED
    assert expected_caveat not in direct_finding.caveats
    assert not any(
        "gene level" in caveat for caveat in direct_finding.caveats
    )
    assert named_no_link_finding.eligibility == FindingEligibility.ELIGIBLE
    assert named_no_link_finding.reason_code == EligibilityReason.CALCULATED
    assert expected_caveat not in named_no_link_finding.caveats


def test_shared_variant_unparseable_inheritance_names_raw_text(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = make_variant(
        condition="Cystic fibrosis",
        inheritance="Digenic",
    )
    _, findings = _build(
        _profile("parent1", [variant]),
        _profile("parent2", [variant]),
    )

    finding = findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert (
        finding.inheritance_source
        == INHERITANCE_SOURCE_CONDITION_MAPPING
    )
    assert any(
        "Digenic" in caveat
        and "could not be interpreted" in caveat
        for caveat in finding.caveats
    )


def test_shared_variant_x_linked_requires_parental_sex(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    female_variant = make_variant(
        chromosome="X",
        position=100,
        reference="A",
        alternate="G",
        zygosity=Zygosity.HETEROZYGOUS,
        condition="X-linked condition",
        inheritance="X-linked recessive",
    )
    male_variant = make_variant(
        chromosome="X",
        position=100,
        reference="A",
        alternate="G",
        zygosity=Zygosity.HEMIZYGOUS,
        condition="X-linked condition",
        inheritance="X-linked recessive",
    )

    _, findings_without_sex = _build(
        _profile("parent1", [female_variant]),
        _profile("parent2", [male_variant]),
    )
    missing = findings_without_sex[0]
    assert missing.eligibility == FindingEligibility.NOT_CALCULABLE
    assert (
        missing.reason_code
        == EligibilityReason.PARENT_GENOTYPE_UNKNOWN
    )
    assert "sex" in missing.reason.lower()
    assert missing.calculation is None

    _, findings_with_sex = _build(
        _profile(
            "parent1",
            [female_variant],
            sex=ParentSex.FEMALE,
        ),
        _profile(
            "parent2",
            [male_variant],
            sex=ParentSex.MALE,
        ),
    )
    eligible = findings_with_sex[0]
    assert eligible.eligibility == FindingEligibility.ELIGIBLE
    assert eligible.reason_code == EligibilityReason.CALCULATED
    assert eligible.parent1_status == "carrier"
    assert eligible.parent2_status == "affected"
    assert eligible.calculation is not None
    assert set(eligible.calculation.by_offspring_sex) == {
        "male",
        "female",
    }
    assert (
        eligible.calculation.affected_probability
        == pytest.approx(0.5)
    )


def test_shared_variant_mitochondrial_transmission_only(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = make_variant(
        chromosome="MT",
        position=100,
        reference="A",
        alternate="G",
        condition="Mitochondrial condition",
        inheritance="Mitochondrial",
    )
    _, findings = _build(
        _profile(
            "parent1",
            [variant],
            sex=ParentSex.FEMALE,
        ),
        _profile(
            "parent2",
            [variant],
            sex=ParentSex.MALE,
        ),
    )

    finding = findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert (
        finding.reason_code
        == EligibilityReason.CALCULATED_TRANSMISSION_ONLY
    )
    assert finding.calculation is not None
    calc = finding.calculation
    assert calc.affected_probability is None
    assert calc.carrier_probability is None
    assert calc.unaffected_probability is None
    assert calc.transmission_probability == pytest.approx(1.0)


def test_shared_variant_other_qualifying_gene_variant_caveat(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    shared1 = make_variant(position=100)
    shared2 = make_variant(position=100)
    extra_parent1 = make_variant(position=200)
    extra_parent2 = make_variant(
        position=300,
        classification=VariantClassification.VUS,
    )
    _, findings = _build(
        _profile("parent1", [shared1, extra_parent1]),
        _profile("parent2", [shared2, extra_parent2]),
    )

    shared_findings = [
        finding
        for finding in findings
        if finding.finding_type == FindingType.SHARED_VARIANT
    ]
    assert len(shared_findings) == 1
    finding = shared_findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    expected = (
        "Parent 1 carries other qualifying variants in this gene; "
        "per-variant genotype may not represent gene-level status and "
        "phase is not resolved (see compound-heterozygous evaluation)."
    )
    assert expected in finding.caveats
    assert not any(
        "Parent 2 carries other qualifying" in caveat
        for caveat in finding.caveats
    )


# ---------------------------------------------------------------------------
# Parent-only findings
# ---------------------------------------------------------------------------

def test_parent_only_tested_negative_eligible_zero_affected(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = make_variant()
    _, findings = _build(
        _profile("parent1", [variant]),
        _profile("parent2", tested_negative_genes=["CFTR"]),
    )

    assert len(findings) == 1
    finding = findings[0]
    assert finding.finding_type == FindingType.PARENT_ONLY
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert finding.reason_code == EligibilityReason.CALCULATED
    assert finding.parent1_status == "carrier"
    assert finding.parent2_status == "tested_negative"
    assert finding.calculation is not None
    calc = finding.calculation
    assert calc.affected_probability == pytest.approx(0.0)
    assert calc.carrier_probability == pytest.approx(0.5)
    assert calc.unaffected_probability == pytest.approx(0.5)
    residual_text = (
        "Based on an explicit negative-test assertion for this gene. "
        "Residual risk from untested variants, test sensitivity limits "
        "and de novo variants is not modeled."
    )
    assert residual_text in finding.caveats
    assert residual_text in calc.assumptions


def test_parent_only_other_parent_not_detected_not_calculable(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = make_variant()
    _, findings = _build(
        _profile("parent1", [variant]),
        _profile("parent2"),
    )

    finding = findings[0]
    assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
    assert (
        finding.reason_code
        == EligibilityReason.OTHER_PARENT_STATUS_UNKNOWN
    )
    assert finding.reason == (
        "The other parent's status for this gene is not established: "
        "no qualifying variant was detected in the supplied data, but "
        "absence from a VCF is not evidence of non-carrier status unless "
        "the gene was tested and covered. Provide an explicit negative "
        "result to enable calculation."
    )
    assert finding.parent1_status == "carrier"
    assert finding.parent2_status == "not_detected"
    assert finding.calculation is None


def test_parent_only_other_parent_vus_not_calculable_and_lists_variant(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    qualifying = make_variant(position=100)
    vus_variant = make_variant(
        position=200,
        classification=VariantClassification.VUS,
    )
    _, findings = _build(
        _profile("parent1", [qualifying]),
        _profile("parent2", [vus_variant]),
    )

    parent_only = [
        f for f in findings if f.finding_type == FindingType.PARENT_ONLY
    ]
    assert len(parent_only) == 1
    finding = parent_only[0]
    assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
    assert (
        finding.reason_code
        == EligibilityReason.OTHER_PARENT_UNCERTAIN_VARIANT
    )
    assert finding.parent2_status == "uncertain_variant_only"
    assert len(finding.parent2_variants) == 1
    assert (
        finding.parent2_variants[0].variant_id
        == "7:200:G:A"
    )
    assert finding.calculation is None

    uncertain = [
        f
        for f in findings
        if f.finding_type == FindingType.UNCERTAIN_VARIANT
    ]
    assert len(uncertain) == 1
    assert uncertain[0].eligibility == FindingEligibility.EXCLUDED
    assert (
        uncertain[0].reason_code
        == EligibilityReason.UNCERTAIN_CLASSIFICATION
    )


def test_parent_only_inheritance_unknown_takes_precedence(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant = make_variant(
        condition="Beta thalassemia",
        inheritance=None,
    )
    _, findings = _build(
        _profile("parent1", [variant]),
        _profile("parent2"),
    )

    finding = findings[0]
    assert finding.finding_type == FindingType.PARENT_ONLY
    assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
    assert (
        finding.reason_code
        == EligibilityReason.INHERITANCE_UNKNOWN
    )
    assert finding.parent2_status == "not_detected"


def test_parent_only_carrier_variants_inheritance_disagreement_caveat(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant1 = make_variant(
        position=100,
        inheritance="Autosomal recessive",
    )
    variant2 = make_variant(
        position=200,
        inheritance="Autosomal dominant",
    )
    _, findings = _build(
        _profile("parent1", [variant1, variant2]),
        _profile("parent2", tested_negative_genes=["CFTR"]),
    )

    finding = [
        f for f in findings if f.finding_type == FindingType.PARENT_ONLY
    ][0]
    assert finding.inheritance == "autosomal_recessive"
    assert any(
        "conflicting inheritance" in caveat
        and "first variant" in caveat
        for caveat in finding.caveats
    )


# ---------------------------------------------------------------------------
# Same-gene / different-variant findings
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    (
        "condition1",
        "condition2",
        "expected_eligibility",
        "expected_reason_code",
        "expected_fragment",
        "expects_missing_condition",
    ),
    [
        (
            "Cystic fibrosis",
            "Cystic fibrosis",
            FindingEligibility.ELIGIBLE,
            EligibilityReason.CALCULATED,
            "compatible conditions",
            False,
        ),
        (
            "Cystic fibrosis",
            "Hearing loss",
            FindingEligibility.NOT_CALCULABLE,
            EligibilityReason.COMPOUND_HET_CONDITION_MISMATCH,
            "different conditions",
            False,
        ),
        (
            None,
            "Cystic fibrosis",
            FindingEligibility.PENDING_EVALUATION,
            EligibilityReason.COMPOUND_HET_EVIDENCE_MISSING,
            "condition annotation is missing",
            True,
        ),
    ],
)
def test_same_gene_different_variant_condition_evaluation(
    make_variant: Callable[..., GeneticVariant],
    condition1: str | None,
    condition2: str | None,
    expected_eligibility: FindingEligibility,
    expected_reason_code: EligibilityReason,
    expected_fragment: str,
    expects_missing_condition: bool,
) -> None:
    parent1_variant = make_variant(
        position=100,
        condition=condition1,
    )
    parent2_variant = make_variant(
        position=200,
        condition=condition2,
    )
    _, findings = _build(
        _profile("parent1", [parent1_variant]),
        _profile("parent2", [parent2_variant]),
    )

    assert len(findings) == 1
    finding = findings[0]
    assert (
        finding.finding_type
        == FindingType.SAME_GENE_DIFFERENT_VARIANT
    )
    assert finding.eligibility == expected_eligibility
    assert finding.reason_code == expected_reason_code
    assert any(
        expected_fragment in caveat for caveat in finding.caveats
    )
    if expected_eligibility == FindingEligibility.ELIGIBLE:
        assert finding.calculation is not None
        assert finding.inheritance == "autosomal_recessive"
        assert (
            finding.calculation.affected_probability
            == pytest.approx(0.25)
        )
        assert (
            finding.calculation.carrier_probability
            == pytest.approx(0.50)
        )
        assert (
            finding.calculation.unaffected_probability
            == pytest.approx(0.25)
        )
        assert finding.calculation.transmission_probability is None
        assert (
            finding.missing_evidence
            == [
                "transcript/MANE-consistent annotation of both variants "
                "not verified",
                "confirmation of both variants (and ideally testing a "
                "clinically affected relative or the other parent) "
                "recommended",
            ]
        )
        assert finding.parent1_status.startswith("carrier of ")
        assert finding.parent2_status.startswith("carrier of ")
    else:
        assert finding.calculation is None
        if expects_missing_condition:
            assert finding.missing_evidence == [
                "condition/disease association for one or both variants"
            ]
        else:
            assert finding.missing_evidence == []


def test_same_gene_homozygous_x_heterozygous_calculation(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant = make_variant(
        position=100,
        zygosity=Zygosity.HOMOZYGOUS,
    )
    parent2_variant = make_variant(
        position=200,
        zygosity=Zygosity.HETEROZYGOUS,
    )
    _, findings = _build(
        _profile("parent1", [parent1_variant]),
        _profile("parent2", [parent2_variant]),
    )

    assert len(findings) == 1
    finding = findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert finding.reason_code == EligibilityReason.CALCULATED
    calculation = finding.calculation
    assert calculation is not None
    assert calculation.affected_probability == pytest.approx(0.50)
    assert calculation.carrier_probability == pytest.approx(0.50)
    assert calculation.unaffected_probability == pytest.approx(0.0)
    assert calculation.clinical_affected_probability is None
    assert calculation.transmission_probability is None
    assert any(
        "Parent 1 transmission probability for variant A: 1.0"
        in line
        for line in calculation.trace
    )
    assert any(
        "Parent 2 transmission probability for variant B: 0.5"
        in line
        for line in calculation.trace
    )


def test_same_gene_penetrance_scales_clinical_affected_probability(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant = make_variant(position=100)
    parent2_variant = make_variant(position=200)
    _, findings = _build(
        _profile("parent1", [parent1_variant]),
        _profile("parent2", [parent2_variant]),
        penetrance=0.8,
    )

    assert len(findings) == 1
    calculation = findings[0].calculation
    assert calculation is not None
    assert calculation.affected_probability == pytest.approx(0.25)
    assert calculation.clinical_affected_probability == pytest.approx(
        0.25 * 0.8
    )
    assert calculation.carrier_probability == pytest.approx(0.50)
    assert calculation.unaffected_probability == pytest.approx(0.25)


@pytest.mark.parametrize(
    ("inheritance1", "inheritance2", "condition", "expected_code", "fragment"),
    [
        (
            "Autosomal dominant",
            "Autosomal dominant",
            "Cystic fibrosis",
            EligibilityReason.ENGINE_NOT_CALCULABLE,
            "implemented for autosomal recessive conditions only",
        ),
        (
            "Autosomal recessive",
            "Autosomal dominant",
            "Cystic fibrosis",
            EligibilityReason.ENGINE_NOT_CALCULABLE,
            "different inheritance models",
        ),
        (
            None,
            None,
            None,
            EligibilityReason.INHERITANCE_UNKNOWN,
            "could not be determined",
        ),
    ],
)
def test_same_gene_non_autosomal_recessive_or_unknown_not_calculable(
    make_variant: Callable[..., GeneticVariant],
    inheritance1: str | None,
    inheritance2: str | None,
    condition: str | None,
    expected_code: EligibilityReason,
    fragment: str,
) -> None:
    parent1_variant = make_variant(
        position=100,
        inheritance=inheritance1,
        condition=condition,
    )
    parent2_variant = make_variant(
        position=200,
        inheritance=inheritance2,
        condition=condition,
    )
    _, findings = _build(
        _profile("parent1", [parent1_variant]),
        _profile("parent2", [parent2_variant]),
    )

    assert len(findings) == 1
    finding = findings[0]
    assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
    assert finding.reason_code == expected_code
    assert fragment in finding.reason.lower()
    assert finding.calculation is None
    if inheritance1 == "Autosomal recessive":
        assert any(
            "different inheritance models" in caveat
            for caveat in finding.caveats
        )


def test_same_gene_invalid_parent_zygosity_not_calculable(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant = make_variant(
        position=100,
        zygosity=Zygosity.HEMIZYGOUS,
    )
    parent2_variant = make_variant(position=200)
    _, findings = _build(
        _profile("parent1", [parent1_variant]),
        _profile("parent2", [parent2_variant]),
    )

    assert len(findings) == 1
    finding = findings[0]
    assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
    assert (
        finding.reason_code
        == EligibilityReason.PARENT_GENOTYPE_UNKNOWN
    )
    assert "hemizygous" in finding.reason
    assert finding.calculation is None


def test_same_gene_pathogenic_plus_likely_pathogenic_eligible(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant = make_variant(
        position=100,
        classification=VariantClassification.PATHOGENIC,
    )
    parent2_variant = make_variant(
        position=200,
        classification=VariantClassification.LIKELY_PATHOGENIC,
    )
    _, findings = _build(
        _profile("parent1", [parent1_variant]),
        _profile("parent2", [parent2_variant]),
    )

    same_gene = [
        finding
        for finding in findings
        if finding.finding_type
        == FindingType.SAME_GENE_DIFFERENT_VARIANT
    ]
    assert len(same_gene) == 1
    assert same_gene[0].eligibility == FindingEligibility.ELIGIBLE
    assert same_gene[0].calculation is not None


@pytest.mark.parametrize(
    "classification",
    [
        VariantClassification.VUS,
        VariantClassification.LIKELY_BENIGN,
        VariantClassification.BENIGN,
    ],
)
def test_same_gene_vus_or_benign_never_creates_pair(
    make_variant: Callable[..., GeneticVariant],
    classification: VariantClassification,
) -> None:
    parent1_variant = make_variant(position=100)
    parent2_variant = make_variant(
        position=200,
        classification=classification,
    )
    _, findings = _build(
        _profile("parent1", [parent1_variant]),
        _profile("parent2", [parent2_variant]),
    )

    assert not any(
        finding.finding_type
        == FindingType.SAME_GENE_DIFFERENT_VARIANT
        for finding in findings
    )


def test_same_gene_known_trans_multiallelic_parent_phase_unresolved(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant_a = make_variant(
        position=100,
        reference="G",
        alternate="A",
        genotype="1/2",
        multiallelic_site=True,
    )
    parent1_variant_b = make_variant(
        position=100,
        reference="G",
        alternate="C",
        genotype="1/2",
        multiallelic_site=True,
    )
    parent2_variant = make_variant(position=200)
    _, findings = _build(
        _profile(
            "parent1",
            [parent1_variant_a, parent1_variant_b],
        ),
        _profile("parent2", [parent2_variant]),
    )

    same_gene = [
        finding
        for finding in findings
        if finding.finding_type
        == FindingType.SAME_GENE_DIFFERENT_VARIANT
    ]
    assert len(same_gene) == 2
    for finding in same_gene:
        assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
        assert finding.reason_code == EligibilityReason.PHASE_UNRESOLVED
        assert "may be affected or compound heterozygous" in finding.reason
        assert "clinical review" in finding.reason
        assert finding.calculation is None
        assert finding.missing_evidence == []


def test_same_gene_multiple_separate_variants_parent_phase_unresolved(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant_a = make_variant(position=100)
    parent1_variant_b = make_variant(position=150)
    parent2_variant = make_variant(position=200)
    _, findings = _build(
        _profile(
            "parent1",
            [parent1_variant_a, parent1_variant_b],
        ),
        _profile("parent2", [parent2_variant]),
    )

    same_gene = [
        finding
        for finding in findings
        if finding.finding_type
        == FindingType.SAME_GENE_DIFFERENT_VARIANT
    ]
    assert len(same_gene) == 2
    for finding in same_gene:
        assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
        assert finding.reason_code == EligibilityReason.PHASE_UNRESOLVED
        assert "phase (cis versus trans) is unresolved" in finding.reason
        assert finding.calculation is None
        assert finding.missing_evidence == [
            "phase of the parent's variants in this gene "
            "(cis vs trans)"
        ]
        assert any(
            "phase across the two parents is not required"
            in caveat
            for caveat in finding.caveats
        )


# ---------------------------------------------------------------------------
# Uncertain / unassigned / cap
# ---------------------------------------------------------------------------

def test_uncertain_variant_only_vus_creates_excluded_findings(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    vus1 = make_variant(
        position=100,
        classification=VariantClassification.VUS,
    )
    vus2 = make_variant(
        position=100,
        classification=VariantClassification.VUS,
    )
    unknown = make_variant(
        gene="GJB2",
        chromosome="13",
        position=300,
        classification=VariantClassification.UNKNOWN,
    )
    comparison, findings = _build(
        _profile("parent1", [vus1, unknown]),
        _profile("parent2", [vus2]),
    )

    assert len(comparison.uncertain_findings) == 3
    uncertain_findings = [
        finding
        for finding in findings
        if finding.finding_type == FindingType.UNCERTAIN_VARIANT
    ]
    assert len(uncertain_findings) == 2
    for finding in uncertain_findings:
        assert finding.eligibility == FindingEligibility.EXCLUDED
        assert (
            finding.reason_code
            == EligibilityReason.UNCERTAIN_CLASSIFICATION
        )
        assert finding.reason == (
            "Variant of uncertain significance; excluded from "
            "definitive risk calculation."
        )
        assert finding.calculation is None
    assert all(
        finding.gene == "CFTR" for finding in uncertain_findings
    )
    # Same key in both parents produces unique deterministic ids.
    ids = [finding.finding_id for finding in uncertain_findings]
    assert len(set(ids)) == 2
    assert ids == sorted(ids) or len(set(ids)) == 2


def test_unassigned_qualifying_variants_excluded_but_shared_not_duplicated(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    unassigned_shared_1 = make_variant(gene="", position=100)
    unassigned_shared_2 = make_variant(gene="UNKNOWN", position=100)
    unassigned_only = make_variant(gene="", position=200)
    _, findings = _build(
        _profile(
            "parent1",
            [unassigned_shared_1, unassigned_only],
        ),
        _profile("parent2", [unassigned_shared_2]),
    )

    unassigned_findings = [
        finding
        for finding in findings
        if finding.finding_type == FindingType.UNASSIGNED_VARIANT
    ]
    assert len(unassigned_findings) == 1
    finding = unassigned_findings[0]
    assert (
        finding.finding_id
        == "unassigned_variant:NA:7:200:G:A"
    )
    assert finding.gene is None
    assert finding.eligibility == FindingEligibility.EXCLUDED
    assert (
        finding.reason_code
        == EligibilityReason.NO_GENE_ASSIGNED
    )
    assert finding.calculation is None
    assert any(
        f.finding_type == FindingType.SHARED_VARIANT
        and f.parent1_variants[0].variant_id == "7:100:G:A"
        for f in findings
    )


def test_uncertain_findings_capped_and_omitted_count_reported(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variants = [
        make_variant(
            position=100 + index,
            classification=VariantClassification.VUS,
        )
        for index in range(3)
    ]
    comparison = compare_parents(
        _profile("parent1", variants),
        _profile("parent2"),
        parent1_build="GRCh38",
        parent2_build="GRCh38",
    )
    parent1 = _profile("parent1", variants)
    parent2 = _profile("parent2")

    findings = build_findings(
        comparison,
        parent1,
        parent2,
        max_uncertain_findings=2,
    )
    assert isinstance(findings, list)
    assert findings.omitted_uncertain_findings == 1
    assert findings.omitted_vus_findings == 1
    uncertain = [
        finding
        for finding in findings
        if finding.finding_type == FindingType.UNCERTAIN_VARIANT
    ]
    assert len(uncertain) == 2

    report = build_findings_with_report(
        comparison,
        parent1,
        parent2,
        max_uncertain_findings=2,
    )
    assert report.omitted_uncertain_findings == 1
    assert len(report.findings) == 2


def test_findings_are_sorted_by_type_gene_and_variant_id(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    shared_1 = make_variant(
        gene="GJB2",
        chromosome="13",
        position=100,
    )
    shared_2 = make_variant(
        gene="GJB2",
        chromosome="13",
        position=100,
    )
    parent1_only = make_variant(position=300)
    parent2_only = make_variant(
        gene="HBB",
        chromosome="11",
        position=200,
    )
    same_gene = make_variant(position=500)
    vus = make_variant(
        position=400,
        classification=VariantClassification.VUS,
    )
    pair2 = make_variant(
        gene="HBB",
        chromosome="11",
        position=600,
    )
    unassigned = make_variant(gene="", position=700)
    _, findings = _build(
        _profile(
            "parent1",
            [parent1_only, shared_1, vus, same_gene, unassigned],
        ),
        _profile(
            "parent2",
            [parent2_only, shared_2, pair2],
        ),
    )

    type_sequence = [finding.finding_type for finding in findings]
    expected_order = [
        FindingType.SHARED_VARIANT,
        FindingType.PARENT_ONLY,
        FindingType.SAME_GENE_DIFFERENT_VARIANT,
        FindingType.UNCERTAIN_VARIANT,
        FindingType.UNASSIGNED_VARIANT,
    ]
    positions = [expected_order.index(t) for t in type_sequence]
    assert positions == sorted(positions)
    for finding_type in expected_order:
        genes = [
            finding.gene
            for finding in findings
            if finding.finding_type == finding_type
        ]
        assert genes == sorted(
            genes,
            key=lambda g: (g is None, g or ""),
        )
    ids = [finding.finding_id for finding in findings]
    assert len(ids) == len(set(ids))
    assert findings == build_findings(
        compare_parents(
            _profile(
                "parent1",
                [unassigned, same_gene, vus, shared_1, parent1_only],
            ),
            _profile(
                "parent2",
                [pair2, shared_2, parent2_only],
            ),
            parent1_build="GRCh38",
            parent2_build="GRCh38",
        ),
        _profile(
            "parent1",
            [unassigned, same_gene, vus, shared_1, parent1_only],
        ),
        _profile(
            "parent2",
            [pair2, shared_2, parent2_only],
        ),
    )


# ---------------------------------------------------------------------------
# Annotation report robustness
# ---------------------------------------------------------------------------

def test_annotate_variants_with_report_handles_success_none_and_errors(
    make_variant: Callable[..., GeneticVariant],
    caplog: pytest.LogCaptureFixture,
) -> None:
    class ReportProvider:
        def __init__(self) -> None:
            self.calls = 0

        def annotate(self, variant: GeneticVariant):
            self.calls += 1
            position = variant.position
            if position == 100:
                return variant.model_copy(
                    update={
                        "classification": (
                            VariantClassification.PATHOGENIC
                        )
                    }
                )
            if position == 200:
                return None
            if position < 300:
                if position == 201:
                    raise ValueError("second distinct error")
                raise RuntimeError("boom")
            return None

    variants = [
        make_variant(position=position)
        for position in (100, 200, 201, 202, 203, 204, 205, 206)
    ]

    with caplog.at_level(logging.WARNING):
        annotated, report = annotate_variants_with_report(
            variants,
            ReportProvider(),
        )

    assert len(annotated) == len(variants)
    assert (
        annotated[0].classification
        == VariantClassification.PATHOGENIC
    )
    assert annotated[1] == variants[1]
    assert report.total == 8
    assert report.annotated == 1
    assert report.not_found == 1
    assert report.failed == 6
    assert report.failure_messages == [
        "ValueError: second distinct error",
        "RuntimeError: boom",
    ]
    assert any(
        record.levelno == logging.WARNING
        for record in caplog.records
    )
    # Log records must not contain variant coordinates.
    for record in caplog.records:
        message = record.getMessage()
        assert "chr7" not in message
        assert "117199644" not in message


def test_annotate_variants_with_report_does_not_catch_base_exception(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    class InterruptProvider:
        def annotate(self, variant: GeneticVariant):
            raise KeyboardInterrupt("stop")

    with pytest.raises(KeyboardInterrupt):
        annotate_variants_with_report(
            [make_variant()],
            InterruptProvider(),
        )
