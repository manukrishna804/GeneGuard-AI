from __future__ import annotations

import pytest

from app.modules.consanguinity.genetics_engine import (
    CarrierStatus,
    InheritanceMode,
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


@pytest.mark.xfail(
    strict=True,
    reason=(
        "X-linked recessive is not implemented and currently returns "
        "the 0.33/0.34/0.33 uniform fallback."
    ),
)
def test_x_linked_recessive_does_not_use_uniform_fallback() -> None:
    result = punnett_square(
        CarrierStatus.CARRIER,
        CarrierStatus.UNAFFECTED,
        InheritanceMode.X_LINKED_RECESSIVE,
    )

    fallback = {"affected": 0.33, "carrier": 0.34, "unaffected": 0.33}
    assert result != fallback


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Autosomal-recessive carrier x unknown currently guesses a "
        "distribution (12.5% affected) instead of reporting not calculable."
    ),
)
def test_ar_carrier_unknown_does_not_assume_unknown_parent_is_carrier() -> None:
    try:
        result = punnett_square(
            CarrierStatus.CARRIER,
            CarrierStatus.UNKNOWN,
            InheritanceMode.AUTOSOMAL_RECESSIVE,
        )
    except (ValueError, NotImplementedError):
        return

    if result is None:
        return

    affected = result.get("affected")
    assert affected is None or affected != pytest.approx(0.125)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Autosomal-recessive unknown x unknown currently returns "
        "25/50/25 instead of reporting not calculable."
    ),
)
def test_ar_unknown_unknown_does_not_return_guessed_distribution() -> None:
    try:
        result = punnett_square(
            CarrierStatus.UNKNOWN,
            CarrierStatus.UNKNOWN,
            InheritanceMode.AUTOSOMAL_RECESSIVE,
        )
    except (ValueError, NotImplementedError):
        return

    if result is None:
        return

    guessed = (
        result.get("affected") == pytest.approx(0.25)
        and result.get("carrier") == pytest.approx(0.50)
        and result.get("unaffected") == pytest.approx(0.25)
    )
    assert not guessed


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Autosomal-dominant homozygous affected parent x unaffected is "
        "currently treated like heterozygous and yields 50% affected "
        "instead of 100%."
    ),
)
def test_autosomal_dominant_homozygous_affected_parent_x_unaffected() -> None:
    result = punnett_square(
        CarrierStatus.AFFECTED,
        CarrierStatus.UNAFFECTED,
        InheritanceMode.AUTOSOMAL_DOMINANT,
    )

    assert result["affected"] == pytest.approx(1.0)
    assert result["unaffected"] == pytest.approx(0.0)
