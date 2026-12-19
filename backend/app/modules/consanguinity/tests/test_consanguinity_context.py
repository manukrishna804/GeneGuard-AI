from __future__ import annotations

import re
from fractions import Fraction
from typing import Any

import pytest
from pydantic import ValidationError

from app.modules.consanguinity.assessment_builder import (
    build_assessment_response,
)
from app.modules.consanguinity.consanguinity_context import (
    apply_consanguinity_context,
    build_consanguinity_context,
    finding_consanguinity_notes,
)
from app.modules.consanguinity.schemas import (
    ConsanguinityInfo,
    ConsanguinityType,
    EligibilityReason,
    FindingEligibility,
    FindingType,
    RiskFinding,
)


EXPECTATION_TABLE = [
    (ConsanguinityType.FIRST_COUSIN, Fraction(1, 8), Fraction(1, 16)),
    (ConsanguinityType.SECOND_COUSIN, Fraction(1, 32), Fraction(1, 64)),
    (ConsanguinityType.THIRD_COUSIN, Fraction(1, 128), Fraction(1, 256)),
    (
        ConsanguinityType.FIRST_COUSIN_ONCE_REMOVED,
        Fraction(1, 16),
        Fraction(1, 32),
    ),
    (
        ConsanguinityType.SECOND_COUSIN_ONCE_REMOVED,
        Fraction(1, 64),
        Fraction(1, 128),
    ),
    (
        ConsanguinityType.DOUBLE_FIRST_COUSIN,
        Fraction(1, 4),
        Fraction(1, 8),
    ),
    (ConsanguinityType.HALF_SIBLING, Fraction(1, 4), Fraction(1, 8)),
    (ConsanguinityType.UNCLE_NIECE, Fraction(1, 4), Fraction(1, 8)),
]

_MANDATORY_SECOND = (
    "Related parents are more likely than unrelated parents to carry "
    "the same rare recessive variant inherited from a common ancestor. "
    "This is why recessive conditions deserve particular attention; it "
    "does not by itself indicate that any condition is present or add a "
    "fixed percentage to any calculated probability."
)


def _fraction_text(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def _finding(**overrides: Any) -> RiskFinding:
    values: dict[str, Any] = {
        "finding_id": "shared_variant:CFTR:7:1:G:A",
        "finding_type": FindingType.SHARED_VARIANT,
        "gene": "CFTR",
        "condition": "Cystic fibrosis",
        "inheritance": "autosomal_recessive",
        "eligibility": FindingEligibility.ELIGIBLE,
        "reason_code": EligibilityReason.CALCULATED,
        "reason": "Calculated.",
    }
    values.update(overrides)
    return RiskFinding(**values)


@pytest.mark.parametrize(
    ("relationship", "expected_r", "expected_f"),
    EXPECTATION_TABLE,
)
def test_expectation_table_exact_fractions_and_text(
    relationship: ConsanguinityType,
    expected_r: Fraction,
    expected_f: Fraction,
) -> None:
    assert expected_f == expected_r / 2
    context = build_consanguinity_context(
        ConsanguinityInfo(relationship=relationship)
    )

    assert context.relationship == relationship.value
    assert context.label
    assert context.basis == "relationship_expectation"
    assert context.expected_parental_relatedness == pytest.approx(
        float(expected_r)
    )
    assert context.expected_offspring_inbreeding_coefficient == pytest.approx(
        float(expected_f)
    )
    assert context.expected_parental_relatedness_text == (
        _fraction_text(expected_r)
    )
    assert context.expected_offspring_inbreeding_coefficient_text == (
        _fraction_text(expected_f)
    )
    assert Fraction(
        context.expected_parental_relatedness_text or ""
    ) == expected_r
    assert Fraction(
        context.expected_offspring_inbreeding_coefficient_text or ""
    ) == expected_f


@pytest.mark.parametrize(
    ("relationship", "expected_r", "expected_f"),
    EXPECTATION_TABLE,
)
def test_related_context_mandatory_wording_and_no_percent(
    relationship: ConsanguinityType,
    expected_r: Fraction,
    expected_f: Fraction,
) -> None:
    context = build_consanguinity_context(
        ConsanguinityInfo(relationship=relationship)
    )
    all_text = "\n".join(
        [*context.interpretation, *context.caveats]
    )

    assert context.interpretation[0] == (
        "Expected autozygosity from the reported relationship: on "
        f"average about {_fraction_text(expected_f)} of the child's "
        "genome is expected to be identical by descent. This is a "
        "relationship-based expectation, not a measurement from "
        "genomic data and not a disease risk."
    )
    assert context.interpretation[1] == _MANDATORY_SECOND
    assert "%" not in all_text
    assert re.search(r"increased risk", all_text, re.IGNORECASE) is None
    assert re.search(r"risk multiplier", all_text, re.IGNORECASE) is None
    assert any("average" in caveat for caveat in context.caveats)
    assert any("endogamous" in caveat for caveat in context.caveats)
    assert any(
        "runs of homozygosity" in caveat for caveat in context.caveats
    )
    assert any(
        "not used to alter calculated probabilities" in caveat
        for caveat in context.caveats
    )


def test_unrelated_context_basis_none_and_exact_interpretation() -> None:
    context = build_consanguinity_context(
        ConsanguinityInfo(relationship=ConsanguinityType.UNRELATED)
    )
    assert context.basis == "none"
    assert context.expected_parental_relatedness is None
    assert (
        context.expected_offspring_inbreeding_coefficient is None
    )
    assert context.interpretation == [
        "The parents were reported as unrelated. Consanguinity-based "
        "context was not applied. Unreported distant relatedness or "
        "shared ancestry within a community cannot be excluded, and "
        "genomic analysis (when available) can measure actual "
        "autozygosity."
    ]
    assert context.caveats == []


def test_unknown_none_and_other_without_coefficient_basis_none() -> None:
    for info in (
        None,
        ConsanguinityInfo(relationship=ConsanguinityType.UNKNOWN),
        ConsanguinityInfo(relationship=ConsanguinityType.OTHER),
        ConsanguinityInfo(
            relationship=ConsanguinityType.OTHER,
            relationship_notes="  Related through community ancestry.  ",
        ),
    ):
        context = build_consanguinity_context(info)
        assert context.basis == "none"
        assert context.expected_parental_relatedness is None
        assert context.expected_offspring_inbreeding_coefficient is None
        assert context.interpretation

    noted = build_consanguinity_context(
        ConsanguinityInfo(
            relationship=ConsanguinityType.OTHER,
            relationship_notes="  Related through community ancestry.  ",
        )
    )
    assert any(
        "community ancestry" in sentence
        for sentence in noted.interpretation
    )


def test_other_with_user_coefficient_basis_user_supplied() -> None:
    context = build_consanguinity_context(
        ConsanguinityInfo(
            relationship=ConsanguinityType.OTHER,
            user_inbreeding_coefficient=0.125,
            relationship_notes="Reported by family.",
        )
    )
    assert context.basis == "user_supplied"
    assert context.expected_offspring_inbreeding_coefficient == (
        pytest.approx(0.125)
    )
    assert context.expected_offspring_inbreeding_coefficient_text == "1/8"
    assert context.expected_parental_relatedness == pytest.approx(0.25)
    assert context.expected_parental_relatedness_text == "1/4"
    assert context.interpretation[0] == (
        "Expected autozygosity from the reported relationship: on "
        "average about 1/8 of the child's genome is expected to be "
        "identical by descent. This is a relationship-based "
        "expectation, not a measurement from genomic data and not a "
        "disease risk."
    )
    assert _MANDATORY_SECOND in context.interpretation
    assert any(
        "Reported by family." in sentence
        for sentence in context.interpretation
    )
    assert any(
        "provided by the user and is unverified" in caveat
        for caveat in context.caveats
    )
    all_text = "\n".join(
        [*context.interpretation, *context.caveats]
    )
    assert "%" not in all_text


def test_user_coefficient_and_notes_ignored_for_non_other_categories() -> None:
    context = build_consanguinity_context(
        ConsanguinityInfo(
            relationship=ConsanguinityType.FIRST_COUSIN,
            user_inbreeding_coefficient=0.3,
            relationship_notes="Should not appear.",
        )
    )
    assert context.basis == "relationship_expectation"
    assert context.expected_offspring_inbreeding_coefficient_text == "1/16"
    assert "Should not appear." not in "\n".join(
        [*context.interpretation, *context.caveats]
    )


def test_consanguinity_info_validates_coefficient_and_notes_bounds() -> None:
    ConsanguinityInfo(user_inbreeding_coefficient=0.0)
    ConsanguinityInfo(user_inbreeding_coefficient=0.5)
    for bad_coefficient in (-0.001, 0.501, 1.0, float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            ConsanguinityInfo(
                relationship=ConsanguinityType.OTHER,
                user_inbreeding_coefficient=bad_coefficient,
            )
    with pytest.raises(ValidationError):
        ConsanguinityInfo(relationship_notes="x" * 201)


@pytest.mark.parametrize(
    ("info", "expected_context"),
    [
        (
            ConsanguinityInfo(relationship=ConsanguinityType.UNRELATED),
            "No consanguineous relationship was reported.",
        ),
        (
            ConsanguinityInfo(relationship=ConsanguinityType.FIRST_COUSIN),
            "A first-cousin relationship was reported. This is "
            "considered contextual information and is not applied as a "
            "fixed multiplier to the calculated Mendelian probabilities.",
        ),
        (
            ConsanguinityInfo(relationship=ConsanguinityType.SECOND_COUSIN),
            "A second-cousin relationship was reported. This is "
            "considered contextual information and is not applied as a "
            "fixed multiplier to the calculated Mendelian probabilities.",
        ),
        (
            ConsanguinityInfo(
                relationship=ConsanguinityType.OTHER,
                description="Second cousins twice removed on father's side.",
            ),
            "Second cousins twice removed on father's side. This "
            "information is treated as contextual information rather "
            "than as a fixed risk multiplier.",
        ),
        (
            ConsanguinityInfo(relationship=ConsanguinityType.OTHER),
            "A consanguineous relationship was reported. This "
            "information is treated as contextual information rather "
            "than as a fixed risk multiplier.",
        ),
        (
            ConsanguinityInfo(relationship=ConsanguinityType.UNKNOWN),
            "The consanguinity relationship was not specified.",
        ),
    ],
)
def test_legacy_narrative_string_is_unchanged_for_existing_categories(
    info: ConsanguinityInfo,
    expected_context: str,
) -> None:
    response = build_assessment_response(
        risks=[],
        consanguinity=info,
    )
    assert response.consanguinity_context == expected_context
    assert response.consanguinity_summary is not None
    assert response.consanguinity_summary.relationship == info.relationship.value


def test_apply_context_notes_by_inheritance_does_not_mutate_and_is_deterministic() -> None:
    ar = _finding()
    ar_parent_only = _finding(
        finding_id="parent_only:CFTR",
        finding_type=FindingType.PARENT_ONLY,
        eligibility=FindingEligibility.NOT_CALCULABLE,
        reason_code=EligibilityReason.OTHER_PARENT_STATUS_UNKNOWN,
    )
    ad = _finding(
        finding_id="shared_variant:BRCA1",
        inheritance="autosomal_dominant",
    )
    xlr = _finding(finding_id="shared_variant:DMD", inheritance="X-linked recessive")
    xld = _finding(finding_id="shared_variant:FMR1", inheritance="X-linked dominant")
    mito = _finding(finding_id="shared_variant:MT", inheritance="mitochondrial")
    uncertain = _finding(
        finding_id="uncertain_variant:HBB",
        finding_type=FindingType.UNCERTAIN_VARIANT,
        inheritance=None,
        eligibility=FindingEligibility.EXCLUDED,
        reason_code=EligibilityReason.UNCERTAIN_CLASSIFICATION,
    )
    unassigned = _finding(
        finding_id="unassigned_variant:NA",
        finding_type=FindingType.UNASSIGNED_VARIANT,
        gene=None,
        inheritance=None,
        eligibility=FindingEligibility.EXCLUDED,
        reason_code=EligibilityReason.NO_GENE_ASSIGNED,
    )
    findings = [ar, ar_parent_only, ad, xlr, xld, mito, uncertain, unassigned]
    before = [finding.model_dump() for finding in findings]
    context = build_consanguinity_context(
        ConsanguinityInfo(relationship=ConsanguinityType.FIRST_COUSIN)
    )

    updated = apply_consanguinity_context(findings, context)
    again = apply_consanguinity_context(findings, context)

    assert [finding.model_dump() for finding in findings] == before
    assert [finding.model_dump() for finding in updated] == [
        finding.model_dump() for finding in again
    ]
    assert updated[0].consanguinity_context == [
        "Because the parents are related, a shared recessive variant "
        "is more plausible than for unrelated parents; this note does "
        "not change the calculated probability."
    ]
    assert updated[1].consanguinity_context == [
        "Because the parents are related, a shared recessive variant "
        "is more plausible than for unrelated parents; this note does "
        "not change the calculated probability.",
        "Because the parents are related, testing the other parent "
        "for this gene is particularly worthwhile.",
    ]
    for finding in updated[2:6]:
        assert finding.consanguinity_context == [
            "Parental relatedness is not the main factor for this "
            "inheritance model."
        ]
    assert updated[6].consanguinity_context == []
    assert updated[7].consanguinity_context == []
    assert finding_consanguinity_notes(ar, context) == (
        updated[0].consanguinity_context
    )
    assert finding_consanguinity_notes(ar, None) == []
    none_context = build_consanguinity_context(
        ConsanguinityInfo(relationship=ConsanguinityType.UNRELATED)
    )
    assert finding_consanguinity_notes(ar, none_context) == []


def test_uncertain_and_pending_with_no_known_mode_receive_no_note() -> None:
    pending = _finding(
        finding_id="shared_variant:CFTR",
        eligibility=FindingEligibility.PENDING_EVALUATION,
        reason_code=EligibilityReason.PENDING_COMPOUND_HET_EVALUATION,
        inheritance=None,
    )
    context = build_consanguinity_context(
        ConsanguinityInfo(relationship=ConsanguinityType.SECOND_COUSIN)
    )
    assert finding_consanguinity_notes(pending, context) == []
