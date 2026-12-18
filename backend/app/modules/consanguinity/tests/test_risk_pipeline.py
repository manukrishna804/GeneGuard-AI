from __future__ import annotations

import re
from typing import Callable

import pytest

from app.modules.consanguinity.assessment_builder import (
    build_assessment_response,
)
from app.modules.consanguinity.risk_calculator import (
    calculate_shared_variant_risks,
)
from app.modules.consanguinity.risk_filter import (
    filter_risk_relevant_variants,
)
from app.modules.consanguinity.schemas import (
    ConsanguinityInfo,
    ConsanguinityType,
    GeneticVariant,
    VariantClassification,
)


def test_filter_risk_relevant_variants_keeps_only_p_and_lp(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variants = [
        make_variant(
            position=100 + index,
            classification=classification,
        )
        for index, classification in enumerate(
            [
                VariantClassification.PATHOGENIC,
                VariantClassification.LIKELY_PATHOGENIC,
                VariantClassification.VUS,
                VariantClassification.LIKELY_BENIGN,
                VariantClassification.BENIGN,
                VariantClassification.UNKNOWN,
            ]
        )
    ]

    filtered = filter_risk_relevant_variants(variants)

    assert [variant.position for variant in filtered] == [100, 101]
    assert [variant.classification for variant in filtered] == [
        VariantClassification.PATHOGENIC,
        VariantClassification.LIKELY_PATHOGENIC,
    ]


def test_calculate_shared_variant_risks_cystic_fibrosis_golden(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant = make_variant()
    parent2_variant = make_variant()

    risks = calculate_shared_variant_risks(
        [parent1_variant],
        [parent2_variant],
    )

    assert len(risks) == 1
    risk = risks[0]

    assert risk.gene == "CFTR"
    assert risk.condition == "Cystic fibrosis"
    assert risk.inheritance == "autosomal_recessive"
    assert risk.classification == VariantClassification.PATHOGENIC
    assert risk.parent1_status == "carrier"
    assert risk.parent2_status == "carrier"
    assert risk.affected_probability == pytest.approx(0.25)
    assert risk.carrier_probability == pytest.approx(0.50)
    assert risk.unaffected_probability == pytest.approx(0.25)
    assert risk.evidence_sources == ["ClinVar"]
    assert risk.explanation is not None
    assert "Cystic fibrosis" in risk.explanation


def test_consanguinity_context_first_cousin_has_no_numeric_risk_percentage() -> None:
    response = build_assessment_response(
        risks=[],
        consanguinity=ConsanguinityInfo(
            relationship=ConsanguinityType.FIRST_COUSIN,
        ),
    )

    context = response.consanguinity_context

    assert context is not None
    assert "first-cousin" in context.lower()
    assert "%" not in context
    assert re.search(r"\d+(?:\.\d+)?\s*%", context) is None


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Variant keys do not normalize the 'chr' prefix, so chr11 and 11 "
        "are not recognized as the same shared variant."
    ),
)
def test_same_variant_with_chr_prefix_difference_is_shared(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant = make_variant(
        chromosome="chr11",
        position=5227002,
        reference="A",
        alternate="G",
    )
    parent2_variant = make_variant(
        chromosome="11",
        position=5227002,
        reference="A",
        alternate="G",
    )

    risks = calculate_shared_variant_risks(
        [parent1_variant],
        [parent2_variant],
    )

    assert len(risks) == 1


@pytest.mark.xfail(
    strict=True,
    reason=(
        "uncertain_variant_count is hardcoded to 0 in "
        "build_assessment_response."
    ),
)
def test_uncertain_variant_count_reflects_vus_variants(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    vus_variant_1 = make_variant(
        gene="CFTR",
        chromosome="chr7",
        position=117199644,
        reference="G",
        alternate="A",
        classification=VariantClassification.VUS,
    )
    vus_variant_2 = make_variant(
        gene="HBB",
        chromosome="chr11",
        position=5227002,
        reference="A",
        alternate="G",
        classification=VariantClassification.VUS,
    )

    response = build_assessment_response(
        risks=[],
        consanguinity=ConsanguinityInfo(
            relationship=ConsanguinityType.UNRELATED,
        ),
        parent1_variants=[vus_variant_1],
        parent2_variants=[vus_variant_2],
    )

    assert response.uncertain_variant_count == 2
