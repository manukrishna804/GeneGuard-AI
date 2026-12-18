from __future__ import annotations

import logging
from typing import Callable

import pytest

from app.modules.consanguinity.genetics_engine import (
    CarrierStatus,
    InheritanceMode,
    ParentGenotype,
    Sex,
    calculate_offspring_risk,
    punnett_square,
)
from app.modules.consanguinity.risk_calculator import (
    calculate_shared_variant_risks,
)
from app.modules.consanguinity.schemas import (
    GeneticVariant,
    ParentSex,
    Zygosity,
)
from app.modules.consanguinity.status_mapper import (
    genotype_label,
    zygosity_to_ar_status,
    zygosity_to_genotype,
)

P = pytest.approx


def _assert_probabilities(
    actual: dict[str, float],
    expected: dict[str, float],
) -> None:
    assert set(actual) == set(expected)
    for key, value in expected.items():
        assert actual[key] == P(value)


def _assert_non_mito_common(result, mode: InheritanceMode) -> None:
    assert result.mode == mode
    assert result.calculable is True


# ---------------------------------------------------------------------------
# 1. Expected genotype / phenotype probabilities
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    (
        "mother",
        "father",
        "expected_genotypes",
        "affected",
        "carrier",
        "unaffected",
    ),
    [
        (
            ParentGenotype.HET,
            ParentGenotype.HET,
            {"hom_ref": 0.25, "het": 0.50, "hom_alt": 0.25},
            0.25,
            0.50,
            0.25,
        ),
        (
            ParentGenotype.HET,
            ParentGenotype.HOM_REF,
            {"hom_ref": 0.50, "het": 0.50, "hom_alt": 0.00},
            0.00,
            0.50,
            0.50,
        ),
        (
            ParentGenotype.HOM_ALT,
            ParentGenotype.HOM_REF,
            {"hom_ref": 0.00, "het": 1.00, "hom_alt": 0.00},
            0.00,
            1.00,
            0.00,
        ),
        (
            ParentGenotype.HOM_ALT,
            ParentGenotype.HET,
            {"hom_ref": 0.00, "het": 0.50, "hom_alt": 0.50},
            0.50,
            0.50,
            0.00,
        ),
        (
            ParentGenotype.HOM_ALT,
            ParentGenotype.HOM_ALT,
            {"hom_ref": 0.00, "het": 0.00, "hom_alt": 1.00},
            1.00,
            0.00,
            0.00,
        ),
        (
            ParentGenotype.HOM_REF,
            ParentGenotype.HOM_REF,
            {"hom_ref": 1.00, "het": 0.00, "hom_alt": 0.00},
            0.00,
            0.00,
            1.00,
        ),
    ],
)
def test_autosomal_recessive_expected_values(
    mother: ParentGenotype,
    father: ParentGenotype,
    expected_genotypes: dict[str, float],
    affected: float,
    carrier: float,
    unaffected: float,
) -> None:
    result = calculate_offspring_risk(
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        mother,
        father,
    )

    _assert_non_mito_common(result, InheritanceMode.AUTOSOMAL_RECESSIVE)
    _assert_probabilities(result.genotype_probabilities, expected_genotypes)
    _assert_probabilities(result.by_offspring_sex["male"], expected_genotypes)
    _assert_probabilities(result.by_offspring_sex["female"], expected_genotypes)
    assert result.affected_probability == P(affected)
    assert result.carrier_probability == P(carrier)
    assert result.unaffected_probability == P(unaffected)


@pytest.mark.parametrize(
    (
        "mother",
        "father",
        "expected_genotypes",
        "affected",
        "carrier",
        "unaffected",
    ),
    [
        (
            ParentGenotype.HET,
            ParentGenotype.HOM_REF,
            {"hom_ref": 0.50, "het": 0.50, "hom_alt": 0.00},
            0.50,
            0.00,
            0.50,
        ),
        (
            ParentGenotype.HET,
            ParentGenotype.HET,
            {"hom_ref": 0.25, "het": 0.50, "hom_alt": 0.25},
            0.75,
            0.00,
            0.25,
        ),
        (
            ParentGenotype.HOM_ALT,
            ParentGenotype.HOM_REF,
            {"hom_ref": 0.00, "het": 1.00, "hom_alt": 0.00},
            1.00,
            0.00,
            0.00,
        ),
        (
            ParentGenotype.HOM_ALT,
            ParentGenotype.HET,
            {"hom_ref": 0.00, "het": 0.50, "hom_alt": 0.50},
            1.00,
            0.00,
            0.00,
        ),
        (
            ParentGenotype.HOM_ALT,
            ParentGenotype.HOM_ALT,
            {"hom_ref": 0.00, "het": 0.00, "hom_alt": 1.00},
            1.00,
            0.00,
            0.00,
        ),
        (
            ParentGenotype.HOM_REF,
            ParentGenotype.HOM_REF,
            {"hom_ref": 1.00, "het": 0.00, "hom_alt": 0.00},
            0.00,
            0.00,
            1.00,
        ),
    ],
)
def test_autosomal_dominant_expected_values(
    mother: ParentGenotype,
    father: ParentGenotype,
    expected_genotypes: dict[str, float],
    affected: float,
    carrier: float,
    unaffected: float,
) -> None:
    result = calculate_offspring_risk(
        InheritanceMode.AUTOSOMAL_DOMINANT,
        mother,
        father,
    )

    _assert_non_mito_common(result, InheritanceMode.AUTOSOMAL_DOMINANT)
    _assert_probabilities(result.genotype_probabilities, expected_genotypes)
    _assert_probabilities(result.by_offspring_sex["male"], expected_genotypes)
    _assert_probabilities(result.by_offspring_sex["female"], expected_genotypes)
    assert result.affected_probability == P(affected)
    assert result.carrier_probability == P(carrier)
    assert result.unaffected_probability == P(unaffected)


@pytest.mark.parametrize(
    (
        "mother",
        "father",
        "expected_female",
        "expected_male",
        "affected",
        "carrier",
        "unaffected",
    ),
    [
        (
            ParentGenotype.HET,
            ParentGenotype.HEMI_REF,
            {"hom_ref": 0.50, "het": 0.50, "hom_alt": 0.00},
            {"hemi_ref": 0.50, "hemi_alt": 0.50},
            0.25,
            0.25,
            0.50,
        ),
        (
            ParentGenotype.HOM_REF,
            ParentGenotype.HEMI_ALT,
            {"hom_ref": 0.00, "het": 1.00, "hom_alt": 0.00},
            {"hemi_ref": 1.00, "hemi_alt": 0.00},
            0.00,
            0.50,
            0.50,
        ),
        (
            ParentGenotype.HOM_ALT,
            ParentGenotype.HEMI_REF,
            {"hom_ref": 0.00, "het": 1.00, "hom_alt": 0.00},
            {"hemi_ref": 0.00, "hemi_alt": 1.00},
            0.50,
            0.50,
            0.00,
        ),
        (
            ParentGenotype.HET,
            ParentGenotype.HEMI_ALT,
            {"hom_ref": 0.00, "het": 0.50, "hom_alt": 0.50},
            {"hemi_ref": 0.50, "hemi_alt": 0.50},
            0.50,
            0.25,
            0.25,
        ),
        (
            ParentGenotype.HOM_REF,
            ParentGenotype.HEMI_REF,
            {"hom_ref": 1.00, "het": 0.00, "hom_alt": 0.00},
            {"hemi_ref": 1.00, "hemi_alt": 0.00},
            0.00,
            0.00,
            1.00,
        ),
        (
            ParentGenotype.HOM_ALT,
            ParentGenotype.HEMI_ALT,
            {"hom_ref": 0.00, "het": 0.00, "hom_alt": 1.00},
            {"hemi_ref": 0.00, "hemi_alt": 1.00},
            1.00,
            0.00,
            0.00,
        ),
    ],
)
def test_x_linked_recessive_expected_values(
    mother: ParentGenotype,
    father: ParentGenotype,
    expected_female: dict[str, float],
    expected_male: dict[str, float],
    affected: float,
    carrier: float,
    unaffected: float,
) -> None:
    result = calculate_offspring_risk(
        InheritanceMode.X_LINKED_RECESSIVE,
        mother,
        father,
    )

    _assert_non_mito_common(result, InheritanceMode.X_LINKED_RECESSIVE)
    _assert_probabilities(result.by_offspring_sex["female"], expected_female)
    _assert_probabilities(result.by_offspring_sex["male"], expected_male)
    assert result.affected_probability == P(affected)
    assert result.carrier_probability == P(carrier)
    assert result.unaffected_probability == P(unaffected)
    assert sum(result.genotype_probabilities.values()) == P(1.0)


@pytest.mark.parametrize(
    (
        "mother",
        "father",
        "expected_female",
        "expected_male",
        "affected",
        "carrier",
        "unaffected",
    ),
    [
        (
            ParentGenotype.HET,
            ParentGenotype.HEMI_REF,
            {"hom_ref": 0.50, "het": 0.50, "hom_alt": 0.00},
            {"hemi_ref": 0.50, "hemi_alt": 0.50},
            0.50,
            0.00,
            0.50,
        ),
        (
            ParentGenotype.HOM_REF,
            ParentGenotype.HEMI_ALT,
            {"hom_ref": 0.00, "het": 1.00, "hom_alt": 0.00},
            {"hemi_ref": 1.00, "hemi_alt": 0.00},
            0.50,
            0.00,
            0.50,
        ),
    ],
)
def test_x_linked_dominant_expected_values(
    mother: ParentGenotype,
    father: ParentGenotype,
    expected_female: dict[str, float],
    expected_male: dict[str, float],
    affected: float,
    carrier: float,
    unaffected: float,
) -> None:
    result = calculate_offspring_risk(
        InheritanceMode.X_LINKED_DOMINANT,
        mother,
        father,
    )

    _assert_non_mito_common(result, InheritanceMode.X_LINKED_DOMINANT)
    _assert_probabilities(result.by_offspring_sex["female"], expected_female)
    _assert_probabilities(result.by_offspring_sex["male"], expected_male)
    assert result.affected_probability == P(affected)
    assert result.carrier_probability == P(carrier)
    assert result.unaffected_probability == P(unaffected)


@pytest.mark.parametrize(
    ("mother", "father", "expected"),
    [
        (ParentGenotype.HET, ParentGenotype.HOM_REF, 1.0),
        (ParentGenotype.HOM_ALT, ParentGenotype.HOM_REF, 1.0),
        (ParentGenotype.HOM_REF, ParentGenotype.HOM_REF, 0.0),
        (ParentGenotype.HOM_REF, ParentGenotype.HET, 0.0),
        (ParentGenotype.HOM_REF, ParentGenotype.HOM_ALT, 0.0),
        (ParentGenotype.HET, ParentGenotype.HOM_ALT, 1.0),
    ],
)
def test_mitochondrial_transmission(
    mother: ParentGenotype,
    father: ParentGenotype,
    expected: float,
) -> None:
    result = calculate_offspring_risk(
        InheritanceMode.MITOCHONDRIAL,
        mother,
        father,
    )

    assert result.calculable is True
    assert result.reason is not None
    assert result.transmission_probability == P(expected)
    assert result.affected_probability is None
    assert result.carrier_probability is None
    assert result.unaffected_probability is None
    assert result.clinical_affected_probability is None
    assert result.genotype_probabilities == {}
    assert result.assumptions
    assert result.trace


# ---------------------------------------------------------------------------
# 2. Property-style exhaustive valid combination checks
# ---------------------------------------------------------------------------

def test_all_valid_genotype_combinations_probability_properties() -> None:
    autosomal_genotypes = [
        ParentGenotype.HOM_REF,
        ParentGenotype.HET,
        ParentGenotype.HOM_ALT,
    ]
    male_x_genotypes = [
        ParentGenotype.HEMI_REF,
        ParentGenotype.HEMI_ALT,
    ]

    combinations: list[
        tuple[InheritanceMode, ParentGenotype, ParentGenotype]
    ] = []

    for mode in (
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        InheritanceMode.AUTOSOMAL_DOMINANT,
    ):
        for mother in autosomal_genotypes:
            for father in autosomal_genotypes:
                combinations.append((mode, mother, father))

    for mode in (
        InheritanceMode.X_LINKED_RECESSIVE,
        InheritanceMode.X_LINKED_DOMINANT,
    ):
        for mother in autosomal_genotypes:
            for father in male_x_genotypes:
                combinations.append((mode, mother, father))

    for mode, mother, father in combinations:
        result = calculate_offspring_risk(mode, mother, father)

        assert result.calculable is True
        assert set(result.by_offspring_sex) == {"male", "female"}

        assert sum(result.genotype_probabilities.values()) == P(1.0)
        assert all(
            0.0 <= value <= 1.0
            for value in result.genotype_probabilities.values()
        )

        for sex_probabilities in result.by_offspring_sex.values():
            assert sum(sex_probabilities.values()) == P(1.0)
            assert all(
                0.0 <= value <= 1.0
                for value in sex_probabilities.values()
            )

        assert result.affected_probability is not None
        assert result.carrier_probability is not None
        assert result.unaffected_probability is not None
        for value in (
            result.affected_probability,
            result.carrier_probability,
            result.unaffected_probability,
        ):
            assert 0.0 <= value <= 1.0
        assert (
            result.affected_probability
            + result.carrier_probability
            + result.unaffected_probability
        ) == P(1.0)
        assert result.clinical_affected_probability is None
        assert result.transmission_probability is None
        assert isinstance(result.assumptions, list) and result.assumptions
        assert isinstance(result.trace, list) and result.trace

        repeat = calculate_offspring_risk(mode, mother, father)
        assert repeat.to_dict() == result.to_dict()

    for mother in autosomal_genotypes:
        for father in autosomal_genotypes:
            result = calculate_offspring_risk(
                InheritanceMode.MITOCHONDRIAL,
                mother,
                father,
            )
            assert result.calculable is True
            assert result.transmission_probability in {0.0, 1.0}
            expected_transmission = (
                1.0
                if mother in {ParentGenotype.HET, ParentGenotype.HOM_ALT}
                else 0.0
            )
            assert result.transmission_probability == P(expected_transmission)
            assert result.affected_probability is None
            assert result.carrier_probability is None
            assert result.unaffected_probability is None
            assert result.genotype_probabilities == {}
            assert result.by_offspring_sex == {}
            assert isinstance(result.assumptions, list) and result.assumptions
            assert isinstance(result.trace, list) and result.trace

            repeat = calculate_offspring_risk(
                InheritanceMode.MITOCHONDRIAL,
                mother,
                father,
            )
            assert repeat.to_dict() == result.to_dict()


# ---------------------------------------------------------------------------
# 3. Not-calculable cases
# ---------------------------------------------------------------------------

_VALID_PARENT_PAIRS = [
    (
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        ParentGenotype.HET,
        ParentGenotype.HOM_REF,
    ),
    (
        InheritanceMode.AUTOSOMAL_DOMINANT,
        ParentGenotype.HET,
        ParentGenotype.HOM_REF,
    ),
    (
        InheritanceMode.X_LINKED_RECESSIVE,
        ParentGenotype.HET,
        ParentGenotype.HEMI_REF,
    ),
    (
        InheritanceMode.X_LINKED_DOMINANT,
        ParentGenotype.HET,
        ParentGenotype.HEMI_REF,
    ),
    (
        InheritanceMode.MITOCHONDRIAL,
        ParentGenotype.HET,
        ParentGenotype.HOM_REF,
    ),
]


def _assert_not_calculable(result) -> None:
    assert result.calculable is False
    assert result.reason
    assert result.genotype_probabilities == {}
    assert result.by_offspring_sex == {}
    assert result.affected_probability is None
    assert result.carrier_probability is None
    assert result.unaffected_probability is None
    assert result.clinical_affected_probability is None
    assert result.transmission_probability is None


@pytest.mark.parametrize(
    ("mode", "valid_mother", "valid_father"),
    _VALID_PARENT_PAIRS,
)
def test_unknown_mother_genotype_is_not_calculable(
    mode: InheritanceMode,
    valid_mother: ParentGenotype,
    valid_father: ParentGenotype,
) -> None:
    _assert_not_calculable(
        calculate_offspring_risk(
            mode,
            ParentGenotype.UNKNOWN,
            valid_father,
        )
    )


@pytest.mark.parametrize(
    ("mode", "valid_mother", "valid_father"),
    _VALID_PARENT_PAIRS,
)
def test_unknown_father_genotype_is_not_calculable(
    mode: InheritanceMode,
    valid_mother: ParentGenotype,
    valid_father: ParentGenotype,
) -> None:
    _assert_not_calculable(
        calculate_offspring_risk(
            mode,
            valid_mother,
            ParentGenotype.UNKNOWN,
        )
    )


def test_unknown_mode_is_not_calculable() -> None:
    result = calculate_offspring_risk(
        InheritanceMode.UNKNOWN,
        ParentGenotype.HET,
        ParentGenotype.HOM_REF,
    )
    _assert_not_calculable(result)


@pytest.mark.parametrize(
    ("mode", "mother", "father"),
    [
        (
            InheritanceMode.AUTOSOMAL_RECESSIVE,
            ParentGenotype.HEMI_REF,
            ParentGenotype.HOM_REF,
        ),
        (
            InheritanceMode.AUTOSOMAL_RECESSIVE,
            ParentGenotype.HOM_REF,
            ParentGenotype.HEMI_ALT,
        ),
        (
            InheritanceMode.AUTOSOMAL_DOMINANT,
            ParentGenotype.HEMI_ALT,
            ParentGenotype.HET,
        ),
        (
            InheritanceMode.X_LINKED_RECESSIVE,
            ParentGenotype.HEMI_REF,
            ParentGenotype.HEMI_REF,
        ),
        (
            InheritanceMode.X_LINKED_RECESSIVE,
            ParentGenotype.HOM_REF,
            ParentGenotype.HET,
        ),
        (
            InheritanceMode.X_LINKED_DOMINANT,
            ParentGenotype.HOM_REF,
            ParentGenotype.HOM_ALT,
        ),
        (
            InheritanceMode.X_LINKED_DOMINANT,
            ParentGenotype.HEMI_ALT,
            ParentGenotype.HEMI_REF,
        ),
        (
            InheritanceMode.MITOCHONDRIAL,
            ParentGenotype.HEMI_ALT,
            ParentGenotype.HOM_REF,
        ),
        (
            InheritanceMode.MITOCHONDRIAL,
            ParentGenotype.HOM_REF,
            ParentGenotype.HEMI_REF,
        ),
    ],
)
def test_invalid_genotype_for_mode_is_not_calculable(
    mode: InheritanceMode,
    mother: ParentGenotype,
    father: ParentGenotype,
) -> None:
    _assert_not_calculable(
        calculate_offspring_risk(mode, mother, father)
    )


# ---------------------------------------------------------------------------
# 4. Penetrance
# ---------------------------------------------------------------------------

def test_penetrance_supplied_computes_clinical_affected_probability() -> None:
    result = calculate_offspring_risk(
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        ParentGenotype.HET,
        ParentGenotype.HET,
        penetrance=0.8,
    )

    assert result.affected_probability == P(0.25)
    assert result.clinical_affected_probability == P(0.20)


def test_penetrance_omitted_is_none() -> None:
    result = calculate_offspring_risk(
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        ParentGenotype.HET,
        ParentGenotype.HET,
    )

    assert result.affected_probability == P(0.25)
    assert result.clinical_affected_probability is None


@pytest.mark.parametrize("penetrance", [1.5, -0.1, 1.0001])
def test_penetrance_out_of_range_raises_value_error(
    penetrance: float,
) -> None:
    with pytest.raises(ValueError):
        calculate_offspring_risk(
            InheritanceMode.AUTOSOMAL_RECESSIVE,
            ParentGenotype.HET,
            ParentGenotype.HET,
            penetrance=penetrance,
        )


@pytest.mark.parametrize("penetrance", [0.0, 1.0])
def test_penetrance_boundaries_are_accepted(
    penetrance: float,
) -> None:
    result = calculate_offspring_risk(
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        ParentGenotype.HET,
        ParentGenotype.HET,
        penetrance=penetrance,
    )
    assert result.clinical_affected_probability == P(
        0.25 * penetrance
    )


def test_mitochondrial_clinical_probability_remains_none_with_penetrance() -> None:
    result = calculate_offspring_risk(
        InheritanceMode.MITOCHONDRIAL,
        ParentGenotype.HET,
        ParentGenotype.HOM_REF,
        penetrance=0.8,
    )
    assert result.transmission_probability == P(1.0)
    assert result.clinical_affected_probability is None


# ---------------------------------------------------------------------------
# 5. Trace and assumptions
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("mode", "mother", "father"),
    [
        (
            InheritanceMode.AUTOSOMAL_RECESSIVE,
            ParentGenotype.HET,
            ParentGenotype.HET,
        ),
        (
            InheritanceMode.AUTOSOMAL_DOMINANT,
            ParentGenotype.HOM_ALT,
            ParentGenotype.HOM_REF,
        ),
        (
            InheritanceMode.X_LINKED_RECESSIVE,
            ParentGenotype.HET,
            ParentGenotype.HEMI_REF,
        ),
        (
            InheritanceMode.X_LINKED_DOMINANT,
            ParentGenotype.HOM_REF,
            ParentGenotype.HEMI_ALT,
        ),
        (
            InheritanceMode.MITOCHONDRIAL,
            ParentGenotype.HET,
            ParentGenotype.HOM_REF,
        ),
    ],
)
def test_trace_and_assumptions_non_empty_for_calculable_results(
    mode: InheritanceMode,
    mother: ParentGenotype,
    father: ParentGenotype,
) -> None:
    result = calculate_offspring_risk(mode, mother, father)

    assert result.calculable is True
    assert isinstance(result.assumptions, list)
    assert len(result.assumptions) > 0
    assert all(isinstance(item, str) and item for item in result.assumptions)
    assert isinstance(result.trace, list)
    assert len(result.trace) > 0
    assert all(isinstance(item, str) and item for item in result.trace)


# ---------------------------------------------------------------------------
# 6. Deprecated punnett_square wrapper
# ---------------------------------------------------------------------------

def test_punnett_square_affected_x_affected_is_ar_unchanged() -> None:
    result = punnett_square(
        CarrierStatus.AFFECTED,
        CarrierStatus.AFFECTED,
        InheritanceMode.AUTOSOMAL_RECESSIVE,
    )

    assert result["affected"] == P(1.0)
    assert result["carrier"] == P(0.0)
    assert result["unaffected"] == P(0.0)


@pytest.mark.parametrize(
    ("parent1_status", "parent2_status"),
    [
        (CarrierStatus.CARRIER, CarrierStatus.UNKNOWN),
        (CarrierStatus.UNKNOWN, CarrierStatus.CARRIER),
        (CarrierStatus.UNKNOWN, CarrierStatus.UNKNOWN),
    ],
)
def test_punnett_square_unknown_status_raises_value_error(
    parent1_status: CarrierStatus,
    parent2_status: CarrierStatus,
) -> None:
    with pytest.raises(ValueError):
        punnett_square(
            parent1_status,
            parent2_status,
            InheritanceMode.AUTOSOMAL_RECESSIVE,
        )


@pytest.mark.parametrize(
    "mode",
    [
        InheritanceMode.AUTOSOMAL_DOMINANT,
        InheritanceMode.X_LINKED_RECESSIVE,
        InheritanceMode.X_LINKED_DOMINANT,
        InheritanceMode.MITOCHONDRIAL,
        InheritanceMode.UNKNOWN,
    ],
)
def test_punnett_square_non_ar_mode_raises_not_implemented(
    mode: InheritanceMode,
) -> None:
    with pytest.raises(NotImplementedError, match="calculate_offspring_risk"):
        punnett_square(
            CarrierStatus.CARRIER,
            CarrierStatus.UNAFFECTED,
            mode,
        )


# ---------------------------------------------------------------------------
# 7. status_mapper
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("mode", "sex", "zygosity", "expected"),
    [
        (
            InheritanceMode.AUTOSOMAL_RECESSIVE,
            Sex.UNKNOWN,
            Zygosity.HETEROZYGOUS,
            ParentGenotype.HET,
        ),
        (
            InheritanceMode.AUTOSOMAL_DOMINANT,
            Sex.MALE,
            Zygosity.HOMOZYGOUS,
            ParentGenotype.HOM_ALT,
        ),
        (
            InheritanceMode.AUTOSOMAL_RECESSIVE,
            Sex.FEMALE,
            Zygosity.HEMIZYGOUS,
            ParentGenotype.UNKNOWN,
        ),
        (
            InheritanceMode.AUTOSOMAL_RECESSIVE,
            Sex.UNKNOWN,
            Zygosity.UNKNOWN,
            ParentGenotype.UNKNOWN,
        ),
        (
            InheritanceMode.X_LINKED_RECESSIVE,
            Sex.MALE,
            Zygosity.HEMIZYGOUS,
            ParentGenotype.HEMI_ALT,
        ),
        (
            InheritanceMode.X_LINKED_RECESSIVE,
            Sex.MALE,
            Zygosity.HOMOZYGOUS,
            ParentGenotype.HEMI_ALT,
        ),
        (
            InheritanceMode.X_LINKED_RECESSIVE,
            Sex.MALE,
            Zygosity.HETEROZYGOUS,
            ParentGenotype.UNKNOWN,
        ),
        (
            InheritanceMode.X_LINKED_DOMINANT,
            Sex.FEMALE,
            Zygosity.HETEROZYGOUS,
            ParentGenotype.HET,
        ),
        (
            InheritanceMode.X_LINKED_RECESSIVE,
            Sex.FEMALE,
            Zygosity.HOMOZYGOUS,
            ParentGenotype.HOM_ALT,
        ),
        (
            InheritanceMode.X_LINKED_RECESSIVE,
            Sex.FEMALE,
            Zygosity.HEMIZYGOUS,
            ParentGenotype.UNKNOWN,
        ),
        (
            InheritanceMode.X_LINKED_RECESSIVE,
            Sex.UNKNOWN,
            Zygosity.HETEROZYGOUS,
            ParentGenotype.UNKNOWN,
        ),
        (
            InheritanceMode.MITOCHONDRIAL,
            Sex.UNKNOWN,
            Zygosity.HETEROZYGOUS,
            ParentGenotype.HET,
        ),
        (
            InheritanceMode.MITOCHONDRIAL,
            Sex.UNKNOWN,
            Zygosity.HOMOZYGOUS,
            ParentGenotype.HET,
        ),
        (
            InheritanceMode.MITOCHONDRIAL,
            Sex.UNKNOWN,
            Zygosity.HEMIZYGOUS,
            ParentGenotype.HET,
        ),
        (
            InheritanceMode.MITOCHONDRIAL,
            Sex.UNKNOWN,
            Zygosity.UNKNOWN,
            ParentGenotype.UNKNOWN,
        ),
    ],
)
def test_zygosity_to_genotype_mappings(
    mode: InheritanceMode,
    sex: Sex,
    zygosity: Zygosity,
    expected: ParentGenotype,
) -> None:
    assert zygosity_to_genotype(zygosity, mode, sex) == expected


@pytest.mark.parametrize(
    ("genotype", "mode", "expected"),
    [
        (ParentGenotype.HOM_REF, InheritanceMode.AUTOSOMAL_RECESSIVE, "unaffected"),
        (ParentGenotype.HET, InheritanceMode.AUTOSOMAL_RECESSIVE, "carrier"),
        (ParentGenotype.HOM_ALT, InheritanceMode.AUTOSOMAL_RECESSIVE, "affected"),
        (ParentGenotype.HOM_REF, InheritanceMode.AUTOSOMAL_DOMINANT, "unaffected"),
        (ParentGenotype.HET, InheritanceMode.AUTOSOMAL_DOMINANT, "affected"),
        (ParentGenotype.HOM_ALT, InheritanceMode.AUTOSOMAL_DOMINANT, "affected"),
        (ParentGenotype.HOM_REF, InheritanceMode.X_LINKED_RECESSIVE, "unaffected"),
        (ParentGenotype.HEMI_REF, InheritanceMode.X_LINKED_RECESSIVE, "unaffected"),
        (ParentGenotype.HET, InheritanceMode.X_LINKED_RECESSIVE, "carrier"),
        (ParentGenotype.HOM_ALT, InheritanceMode.X_LINKED_RECESSIVE, "affected"),
        (ParentGenotype.HEMI_ALT, InheritanceMode.X_LINKED_RECESSIVE, "affected"),
        (ParentGenotype.HET, InheritanceMode.X_LINKED_DOMINANT, "affected"),
        (ParentGenotype.HEMI_ALT, InheritanceMode.X_LINKED_DOMINANT, "affected"),
        (ParentGenotype.HEMI_REF, InheritanceMode.X_LINKED_DOMINANT, "unaffected"),
        (ParentGenotype.UNKNOWN, InheritanceMode.AUTOSOMAL_RECESSIVE, "unknown"),
        (ParentGenotype.HOM_REF, InheritanceMode.MITOCHONDRIAL, "unaffected"),
        (ParentGenotype.HET, InheritanceMode.MITOCHONDRIAL, "variant present"),
    ],
)
def test_genotype_label_mappings(
    genotype: ParentGenotype,
    mode: InheritanceMode,
    expected: str,
) -> None:
    assert genotype_label(genotype, mode) == expected


def test_zygosity_to_ar_status_deprecated_mapping_still_works() -> None:
    assert zygosity_to_ar_status(Zygosity.HETEROZYGOUS) == CarrierStatus.CARRIER
    assert zygosity_to_ar_status(Zygosity.HOMOZYGOUS) == CarrierStatus.AFFECTED
    assert zygosity_to_ar_status(Zygosity.UNKNOWN) == CarrierStatus.UNKNOWN


# ---------------------------------------------------------------------------
# 8. risk_calculator integration
# ---------------------------------------------------------------------------

def test_risk_calculator_ar_cf_het_x_het_unchanged(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    risks = calculate_shared_variant_risks(
        [make_variant()],
        [make_variant()],
    )

    assert len(risks) == 1
    risk = risks[0]
    assert risk.inheritance == "autosomal_recessive"
    assert risk.parent1_status == "carrier"
    assert risk.parent2_status == "carrier"
    assert risk.affected_probability == P(0.25)
    assert risk.carrier_probability == P(0.50)
    assert risk.unaffected_probability == P(0.25)


def test_risk_calculator_ad_with_homozygous_parent(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant = make_variant(zygosity=Zygosity.HOMOZYGOUS)
    parent2_variant = make_variant(zygosity=Zygosity.HETEROZYGOUS)

    risks = calculate_shared_variant_risks(
        [parent1_variant],
        [parent2_variant],
        mode=InheritanceMode.AUTOSOMAL_DOMINANT,
    )

    assert len(risks) == 1
    risk = risks[0]
    assert risk.inheritance == "autosomal_dominant"
    assert risk.parent1_status == "affected"
    assert risk.parent2_status == "affected"
    assert risk.affected_probability == P(1.0)
    assert risk.carrier_probability == P(0.0)
    assert risk.unaffected_probability == P(0.0)


def test_risk_calculator_x_linked_with_sexes_supplied(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant = make_variant(
        chromosome="chrX",
        position=100,
        reference="A",
        alternate="G",
        zygosity=Zygosity.HETEROZYGOUS,
        condition="X-linked condition",
    )
    parent2_variant = make_variant(
        chromosome="chrX",
        position=100,
        reference="A",
        alternate="G",
        zygosity=Zygosity.HEMIZYGOUS,
        condition="X-linked condition",
    )

    risks = calculate_shared_variant_risks(
        [parent1_variant],
        [parent2_variant],
        mode=InheritanceMode.X_LINKED_RECESSIVE,
        parent1_sex=ParentSex.FEMALE,
        parent2_sex=ParentSex.MALE,
    )

    assert len(risks) == 1
    risk = risks[0]
    assert risk.inheritance == "x_linked_recessive"
    assert risk.parent1_status == "carrier"
    assert risk.parent2_status == "affected"
    assert risk.affected_probability == P(0.50)
    assert risk.carrier_probability == P(0.25)
    assert risk.unaffected_probability == P(0.25)


def test_risk_calculator_x_linked_reversed_parent_sexes(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    female_variant = make_variant(
        chromosome="chrX",
        position=100,
        reference="A",
        alternate="G",
        zygosity=Zygosity.HETEROZYGOUS,
        condition="X-linked condition",
    )
    male_variant = make_variant(
        chromosome="chrX",
        position=100,
        reference="A",
        alternate="G",
        zygosity=Zygosity.HEMIZYGOUS,
        condition="X-linked condition",
    )

    risks = calculate_shared_variant_risks(
        [male_variant],
        [female_variant],
        mode=InheritanceMode.X_LINKED_RECESSIVE,
        parent1_sex=ParentSex.MALE,
        parent2_sex=ParentSex.FEMALE,
    )

    assert len(risks) == 1
    risk = risks[0]
    assert risk.parent1_status == "affected"
    assert risk.parent2_status == "carrier"
    assert risk.affected_probability == P(0.50)
    assert risk.carrier_probability == P(0.25)
    assert risk.unaffected_probability == P(0.25)


def test_risk_calculator_x_linked_without_sexes_is_skipped_and_logged(
    make_variant: Callable[..., GeneticVariant],
    caplog: pytest.LogCaptureFixture,
) -> None:
    parent1_variant = make_variant(
        chromosome="chrX",
        position=100,
        reference="A",
        alternate="G",
        zygosity=Zygosity.HETEROZYGOUS,
        condition="X-linked condition",
    )
    parent2_variant = make_variant(
        chromosome="chrX",
        position=100,
        reference="A",
        alternate="G",
        zygosity=Zygosity.HEMIZYGOUS,
        condition="X-linked condition",
    )

    with caplog.at_level(logging.INFO):
        risks = calculate_shared_variant_risks(
            [parent1_variant],
            [parent2_variant],
            mode=InheritanceMode.X_LINKED_RECESSIVE,
        )

    assert risks == []
    messages = [record.getMessage() for record in caplog.records]
    assert any(
        "CFTR" in message
        and "X-linked condition" in message
        and "requires one female and one male parent" in message
        for message in messages
    )


def test_risk_calculator_unknown_inheritance_mode_is_skipped(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant = make_variant(condition="Unmapped condition")
    parent2_variant = make_variant(condition="Unmapped condition")

    risks = calculate_shared_variant_risks(
        [parent1_variant],
        [parent2_variant],
    )

    assert risks == []


def test_risk_calculator_mitochondrial_is_skipped_and_logged(
    make_variant: Callable[..., GeneticVariant],
    caplog: pytest.LogCaptureFixture,
) -> None:
    parent1_variant = make_variant(
        chromosome="chrM",
        position=100,
        reference="A",
        alternate="G",
        zygosity=Zygosity.HETEROZYGOUS,
        condition="Mitochondrial condition",
    )
    parent2_variant = make_variant(
        chromosome="chrM",
        position=100,
        reference="A",
        alternate="G",
        zygosity=Zygosity.HETEROZYGOUS,
        condition="Mitochondrial condition",
    )

    with caplog.at_level(logging.INFO):
        risks = calculate_shared_variant_risks(
            [parent1_variant],
            [parent2_variant],
            mode=InheritanceMode.MITOCHONDRIAL,
            parent1_sex=ParentSex.FEMALE,
            parent2_sex=ParentSex.MALE,
        )

    assert risks == []
    messages = [record.getMessage() for record in caplog.records]
    assert any(
        "Mitochondrial condition" in message
        and "heteroplasmy" in message
        for message in messages
    )


def test_risk_calculator_invalid_penetrance_raises_value_error(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    with pytest.raises(ValueError):
        calculate_shared_variant_risks(
            [make_variant()],
            [make_variant()],
            penetrance=1.5,
        )
