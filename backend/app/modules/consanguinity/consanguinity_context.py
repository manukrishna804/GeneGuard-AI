from __future__ import annotations

from fractions import Fraction
from typing import Iterable

from .inheritance import parse_inheritance_text
from .genetics_engine import InheritanceMode
from .schemas import (
    ConsanguinityContext,
    ConsanguinityInfo,
    ConsanguinityType,
    EligibilityReason,
    FindingType,
    RiskFinding,
)


# Parental relatedness (r) and expected offspring inbreeding coefficient
# (F = r / 2) for single-union relationship categories.
_EXPECTATIONS: dict[
    ConsanguinityType,
    tuple[str, Fraction, Fraction],
] = {
    ConsanguinityType.FIRST_COUSIN: (
        "first cousin",
        Fraction(1, 8),
        Fraction(1, 16),
    ),
    ConsanguinityType.SECOND_COUSIN: (
        "second cousin",
        Fraction(1, 32),
        Fraction(1, 64),
    ),
    ConsanguinityType.THIRD_COUSIN: (
        "third cousin",
        Fraction(1, 128),
        Fraction(1, 256),
    ),
    ConsanguinityType.FIRST_COUSIN_ONCE_REMOVED: (
        "first cousin once removed",
        Fraction(1, 16),
        Fraction(1, 32),
    ),
    ConsanguinityType.SECOND_COUSIN_ONCE_REMOVED: (
        "second cousin once removed",
        Fraction(1, 64),
        Fraction(1, 128),
    ),
    ConsanguinityType.DOUBLE_FIRST_COUSIN: (
        "double first cousin",
        Fraction(1, 4),
        Fraction(1, 8),
    ),
    ConsanguinityType.HALF_SIBLING: (
        "half-sibling",
        Fraction(1, 4),
        Fraction(1, 8),
    ),
    ConsanguinityType.UNCLE_NIECE: (
        "uncle-niece / aunt-nephew",
        Fraction(1, 4),
        Fraction(1, 8),
    ),
}

_RELATED_CAVEATS = [
    (
        "The expected autozygosity is an average; individual genomes "
        "vary."
    ),
    (
        "Repeated consanguinity across generations or within endogamous "
        "communities can make actual autozygosity higher than a "
        "single-union estimate."
    ),
    (
        "Relationship-based values are not used to alter calculated "
        "probabilities in this version."
    ),
    (
        "Measured runs of homozygosity (when available) give genomic "
        "evidence that should be preferred."
    ),
]

_UNRELATED_INTERPRETATION = (
    "The parents were reported as unrelated. Consanguinity-based "
    "context was not applied. Unreported distant relatedness or shared "
    "ancestry within a community cannot be excluded, and genomic "
    "analysis (when available) can measure actual autozygosity."
)

_RECESSIVE_NOTE = (
    "Because the parents are related, a shared recessive variant is "
    "more plausible than for unrelated parents; this note does not "
    "change the calculated probability."
)

_PARENT_ONLY_TEST_NOTE = (
    "Because the parents are related, testing the other parent for "
    "this gene is particularly worthwhile."
)

_NON_MAIN_FACTOR_NOTE = (
    "Parental relatedness is not the main factor for this inheritance "
    "model."
)

_NON_MAIN_FACTOR_MODES = {
    InheritanceMode.AUTOSOMAL_DOMINANT,
    InheritanceMode.X_LINKED_RECESSIVE,
    InheritanceMode.X_LINKED_DOMINANT,
    InheritanceMode.MITOCHONDRIAL,
}


def _fraction_text(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def _related_interpretation(f_text: str) -> list[str]:
    return [
        (
            "Expected autozygosity from the reported relationship: on "
            f"average about {f_text} of the child's genome is expected "
            "to be identical by descent. This is a relationship-based "
            "expectation, not a measurement from genomic data and not "
            "a disease risk."
        ),
        (
            "Related parents are more likely than unrelated parents to "
            "carry the same rare recessive variant inherited from a "
            "common ancestor. This is why recessive conditions deserve "
            "particular attention; it does not by itself indicate that "
            "any condition is present or add a fixed percentage to any "
            "calculated probability."
        ),
    ]


def _notes_entry(notes: str | None) -> str | None:
    if notes is None:
        return None
    cleaned = str(notes).strip()
    if not cleaned:
        return None
    return f"Relationship notes: {cleaned}"


def build_consanguinity_context(
    info: ConsanguinityInfo | None,
) -> ConsanguinityContext:
    """
    Build a deterministic, context-only consanguinity summary.

    A summary is always returned, including for missing or unknown
    relationship information. Values are derived from a single-union
    relationship table or from a user-supplied coefficient for the
    ``other`` category only, and are never used to alter probabilities.
    """

    if info is None:
        return ConsanguinityContext(
            relationship=ConsanguinityType.UNKNOWN.value,
            label="unknown",
            basis="none",
            interpretation=[
                (
                    "The consanguinity relationship was not specified; "
                    "no relationship-based expectation was applied."
                )
            ],
        )

    relationship = info.relationship

    if relationship == ConsanguinityType.UNRELATED:
        return ConsanguinityContext(
            relationship=relationship.value,
            label="unrelated",
            basis="none",
            interpretation=[_UNRELATED_INTERPRETATION],
        )

    if relationship == ConsanguinityType.UNKNOWN:
        return ConsanguinityContext(
            relationship=relationship.value,
            label="unknown",
            basis="none",
            interpretation=[
                (
                    "The consanguinity relationship was not specified; "
                    "no relationship-based expectation was applied."
                )
            ],
        )

    if relationship == ConsanguinityType.OTHER:
        relationship_notes = _notes_entry(info.relationship_notes)
        if info.user_inbreeding_coefficient is None:
            interpretation = [
                (
                    "The reported relationship is 'other' and the "
                    "degree of relatedness was not specified; no "
                    "relationship-based expectation can be given."
                )
            ]
            if relationship_notes is not None:
                interpretation.append(relationship_notes)
            return ConsanguinityContext(
                relationship=relationship.value,
                label="other",
                basis="none",
                interpretation=interpretation,
            )

        supplied_f = Fraction(str(info.user_inbreeding_coefficient))
        supplied_r = supplied_f * 2
        f_text = _fraction_text(supplied_f)
        interpretation = _related_interpretation(f_text)
        if relationship_notes is not None:
            interpretation.append(relationship_notes)
        caveats = list(_RELATED_CAVEATS)
        caveats.append(
            "The inbreeding coefficient was provided by the user and is "
            "unverified."
        )
        return ConsanguinityContext(
            relationship=relationship.value,
            label="other",
            basis="user_supplied",
            expected_parental_relatedness=float(supplied_r),
            expected_parental_relatedness_text=_fraction_text(
                supplied_r
            ),
            expected_offspring_inbreeding_coefficient=float(
                supplied_f
            ),
            expected_offspring_inbreeding_coefficient_text=f_text,
            interpretation=interpretation,
            caveats=caveats,
        )

    expectation = _EXPECTATIONS.get(relationship)
    if expectation is None:
        return ConsanguinityContext(
            relationship=relationship.value,
            label=relationship.value,
            basis="none",
            interpretation=[
                (
                    "No relationship-based expectation is available for "
                    "the reported consanguinity category."
                )
            ],
        )

    label, relatedness, inbreeding = expectation
    return ConsanguinityContext(
        relationship=relationship.value,
        label=label,
        basis="relationship_expectation",
        expected_parental_relatedness=float(relatedness),
        expected_parental_relatedness_text=_fraction_text(relatedness),
        expected_offspring_inbreeding_coefficient=float(inbreeding),
        expected_offspring_inbreeding_coefficient_text=_fraction_text(
            inbreeding
        ),
        interpretation=_related_interpretation(
            _fraction_text(inbreeding)
        ),
        caveats=list(_RELATED_CAVEATS),
    )


def finding_consanguinity_notes(
    finding: RiskFinding,
    context: ConsanguinityContext | None,
) -> list[str]:
    """
    Return context-only notes for one finding.

    Notes are emitted only when a relatedness expectation or
    user-supplied coefficient is present (basis is not ``none``). They
    never alter eligibility, probabilities, or calculations.
    """

    if context is None or context.basis == "none":
        return []
    if finding.finding_type in {
        FindingType.UNCERTAIN_VARIANT,
        FindingType.UNASSIGNED_VARIANT,
    }:
        return []

    notes: list[str] = []
    mode = parse_inheritance_text(finding.inheritance)

    if mode == InheritanceMode.AUTOSOMAL_RECESSIVE:
        notes.append(_RECESSIVE_NOTE)
    if (
        finding.finding_type == FindingType.PARENT_ONLY
        and finding.reason_code
        == EligibilityReason.OTHER_PARENT_STATUS_UNKNOWN
    ):
        notes.append(_PARENT_ONLY_TEST_NOTE)
    if mode in _NON_MAIN_FACTOR_MODES:
        notes.append(_NON_MAIN_FACTOR_NOTE)
    return notes


def apply_consanguinity_context(
    findings: Iterable[RiskFinding],
    context: ConsanguinityContext | None,
) -> list[RiskFinding]:
    """
    Return copies of findings with additive consanguinity notes.

    The input findings are never mutated. Output order matches input.
    """

    return [
        finding.model_copy(
            update={
                "consanguinity_context": finding_consanguinity_notes(
                    finding,
                    context,
                )
            }
        )
        for finding in findings
    ]
