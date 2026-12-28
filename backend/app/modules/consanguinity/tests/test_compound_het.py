from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from app.modules.consanguinity.compound_het import (
    CompoundHetEvaluation,
    evaluate_compound_het,
)
from app.modules.consanguinity.schemas import Zygosity


@pytest.mark.parametrize(
    (
        "zygosity1",
        "zygosity2",
        "expected_transmission1",
        "expected_transmission2",
        "expected_affected",
        "expected_carrier",
        "expected_unaffected",
    ),
    [
        (
            Zygosity.HETEROZYGOUS,
            Zygosity.HETEROZYGOUS,
            0.5,
            0.5,
            0.25,
            0.50,
            0.25,
        ),
        (
            Zygosity.HOMOZYGOUS,
            Zygosity.HETEROZYGOUS,
            1.0,
            0.5,
            0.50,
            0.50,
            0.0,
        ),
        (
            Zygosity.HETEROZYGOUS,
            Zygosity.HOMOZYGOUS,
            0.5,
            1.0,
            0.50,
            0.50,
            0.0,
        ),
        (
            Zygosity.HOMOZYGOUS,
            Zygosity.HOMOZYGOUS,
            1.0,
            1.0,
            1.0,
            0.0,
            0.0,
        ),
    ],
)
def test_evaluate_compound_het_expected_probabilities(
    zygosity1: Zygosity,
    zygosity2: Zygosity,
    expected_transmission1: float,
    expected_transmission2: float,
    expected_affected: float,
    expected_carrier: float,
    expected_unaffected: float,
) -> None:
    evaluation = evaluate_compound_het(zygosity1, zygosity2)

    assert evaluation.calculable is True
    assert evaluation.reason is None
    assert evaluation.transmission_p1 == pytest.approx(
        expected_transmission1
    )
    assert evaluation.transmission_p2 == pytest.approx(
        expected_transmission2
    )
    assert evaluation.affected == pytest.approx(expected_affected)
    assert evaluation.carrier == pytest.approx(expected_carrier)
    assert evaluation.unaffected == pytest.approx(expected_unaffected)
    assert (
        evaluation.affected
        + evaluation.carrier
        + evaluation.unaffected
        == pytest.approx(1.0)
    )
    assert evaluation.trace
    assert evaluation.assumptions
    assert any(
        "other allele" in assumption.lower()
        and "reference" in assumption.lower()
        for assumption in evaluation.assumptions
    )
    assert any(
        "independently" in assumption.lower()
        or "independent" in assumption.lower()
        for assumption in evaluation.assumptions
    )
    assert any(
        "complete penetrance" in assumption.lower()
        for assumption in evaluation.assumptions
    )
    assert any(
        "de novo" in assumption.lower()
        for assumption in evaluation.assumptions
    )


def test_evaluate_compound_het_accepts_string_zygosity_case_insensitively() -> None:
    evaluation = evaluate_compound_het(" Heterozygous ", "HOMOZYGOUS")

    assert evaluation.calculable is True
    assert evaluation.affected == pytest.approx(0.50)
    assert evaluation.carrier == pytest.approx(0.50)
    assert evaluation.unaffected == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("zygosity1", "zygosity2"),
    [
        (Zygosity.UNKNOWN, Zygosity.HETEROZYGOUS),
        (Zygosity.HETEROZYGOUS, Zygosity.UNKNOWN),
        (Zygosity.HEMIZYGOUS, Zygosity.HETEROZYGOUS),
        (Zygosity.HETEROZYGOUS, Zygosity.HEMIZYGOUS),
        (None, Zygosity.HETEROZYGOUS),
        ("unknown", "heterozygous"),
        ("", "heterozygous"),
    ],
)
def test_evaluate_compound_het_invalid_zygosity_not_calculable(
    zygosity1: object,
    zygosity2: object,
) -> None:
    evaluation = evaluate_compound_het(zygosity1, zygosity2)

    assert evaluation.calculable is False
    assert evaluation.reason
    assert (
        "heterozygous or homozygous" in evaluation.reason
        and "requires both parents" in evaluation.reason
    )
    assert evaluation.transmission_p1 is None
    assert evaluation.transmission_p2 is None
    assert evaluation.affected is None
    assert evaluation.carrier is None
    assert evaluation.unaffected is None
    assert evaluation.trace
    assert evaluation.assumptions


def test_evaluate_compound_het_is_deterministic_and_frozen() -> None:
    first = evaluate_compound_het(
        Zygosity.HETEROZYGOUS,
        Zygosity.HETEROZYGOUS,
    )
    second = evaluate_compound_het(
        Zygosity.HETEROZYGOUS,
        Zygosity.HETEROZYGOUS,
    )

    assert isinstance(first, CompoundHetEvaluation)
    assert first == second
    assert first.trace == second.trace
    assert first.assumptions == second.assumptions

    with pytest.raises(FrozenInstanceError):
        first.affected = 0.9  # type: ignore[misc]


def test_evaluate_compound_het_trace_records_fraction_steps() -> None:
    evaluation = evaluate_compound_het(
        Zygosity.HETEROZYGOUS,
        Zygosity.HETEROZYGOUS,
    )

    joined = "\n".join(evaluation.trace)
    assert "1/2" in joined
    assert "1/4" in joined
    assert "1/2 (0.5)" in joined
