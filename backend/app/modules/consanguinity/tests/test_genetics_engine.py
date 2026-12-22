from __future__ import annotations

import pytest

from app.modules.consanguinity.genetics_engine import (
    CarrierStatus,
    InheritanceMode,
    ParentGenotype,
    calculate_offspring_risk,
    punnett_square,
)


@pytest.mark.parametrize(
    ("parent1_status", "parent2_status", "expected"),
    [
        (
            CarrierStatus.CARRIER,
            CarrierStatus.CARRIER,
            {"affected": 0.25, "carrier": 0.50, "unaffected": 0.25},
        ),
        (
            CarrierStatus.CARRIER,
            CarrierStatus.UNAFFECTED,
            {"affected": 0.00, "carrier": 0.50, "unaffected": 0.50},
        ),
        (
            CarrierStatus.AFFECTED,
            CarrierStatus.CARRIER,
            {"affected": 0.50, "carrier": 0.50, "unaffected": 0.00},
        ),
        (
            CarrierStatus.AFFECTED,
            CarrierStatus.UNAFFECTED,
            {"affected": 0.00, "carrier": 1.00, "unaffected": 0.00},
        ),
        (
            CarrierStatus.UNAFFECTED,
            CarrierStatus.UNAFFECTED,
            {"affected": 0.00, "carrier": 0.00, "unaffected": 1.00},
        ),
    ],
)
def test_autosomal_recessive_punnett_square_golden(
    parent1_status: CarrierStatus,
    parent2_status: CarrierStatus,
    expected: dict[str, float],
) -> None:
    result = punnett_square(
        parent1_status,
        parent2_status,
        InheritanceMode.AUTOSOMAL_RECESSIVE,
    )

    assert result["affected"] == pytest.approx(expected["affected"])
    assert result["carrier"] == pytest.approx(expected["carrier"])
    assert result["unaffected"] == pytest.approx(expected["unaffected"])


def test_x_linked_recessive_does_not_use_uniform_fallback() -> None:
    result = calculate_offspring_risk(
        InheritanceMode.X_LINKED_RECESSIVE,
        ParentGenotype.HET,
        ParentGenotype.HEMI_REF,
    )

    assert result.calculable is True
    assert result.affected_probability == pytest.approx(0.25)
    assert result.carrier_probability == pytest.approx(0.25)
    assert result.unaffected_probability == pytest.approx(0.50)
    assert result.to_dict() != {
        "affected": 0.33,
        "carrier": 0.34,
        "unaffected": 0.33,
    }


def test_ar_carrier_unknown_reports_not_calculable() -> None:
    result = calculate_offspring_risk(
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        ParentGenotype.HET,
        ParentGenotype.UNKNOWN,
    )

    assert result.calculable is False
    assert result.reason
    assert result.affected_probability is None
    assert result.carrier_probability is None
    assert result.unaffected_probability is None

    with pytest.raises(ValueError):
        punnett_square(
            CarrierStatus.CARRIER,
            CarrierStatus.UNKNOWN,
            InheritanceMode.AUTOSOMAL_RECESSIVE,
        )


def test_ar_unknown_unknown_reports_not_calculable() -> None:
    result = calculate_offspring_risk(
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        ParentGenotype.UNKNOWN,
        ParentGenotype.UNKNOWN,
    )

    assert result.calculable is False
    assert result.reason
    assert result.affected_probability is None
    assert result.carrier_probability is None
    assert result.unaffected_probability is None


def test_autosomal_dominant_homozygous_affected_parent_x_unaffected() -> None:
    result = calculate_offspring_risk(
        InheritanceMode.AUTOSOMAL_DOMINANT,
        ParentGenotype.HOM_ALT,
        ParentGenotype.HOM_REF,
    )

    assert result.calculable is True
    assert result.affected_probability == pytest.approx(1.0)
    assert result.unaffected_probability == pytest.approx(0.0)
    assert result.genotype_probabilities["het"] == pytest.approx(1.0)
