from __future__ import annotations

import pytest

from app.modules.consanguinity.bayesian_priors import (
    BAYESIAN_HEADLINE_CAVEAT,
    RELATIONSHIP_PRIOR_LABEL,
    apply_bayesian_estimates,
    build_estimate_summaries,
    carrier_frequency_source_from_findings,
    consanguinity_adjusted_prior,
    estimate_unknown_partner,
    posterior_after_negative_test,
)
from app.modules.consanguinity.carrier_frequencies import (
    CarrierFrequencyRecord,
    CarrierFrequencyTable,
)
from app.modules.consanguinity.genetics_engine import ParentGenotype
from app.modules.consanguinity.schemas import (
    EligibilityReason,
    FindingEligibility,
    FindingType,
    FindingVariant,
    RiskFinding,
    VariantClassification,
    Zygosity,
)


def _record(
    gene: str = "CFTR",
    population: str = "European",
    carrier_frequency: float = 0.04,
    detection_rate: float | None = None,
    source: str = "gnomAD",
    version: str = "2026.1",
) -> CarrierFrequencyRecord:
    return CarrierFrequencyRecord(
        gene=gene,
        population=population,
        carrier_frequency=carrier_frequency,
        source=source,
        version=version,
        detection_rate=detection_rate,
    )


def _table(*records: CarrierFrequencyRecord) -> CarrierFrequencyTable:
    return CarrierFrequencyTable(
        records or (_record(),),
        file_name="freqs.csv",
        sha256="abc",
    )


def _finding(
    *,
    finding_id: str = "parent_only:CFTR:7:1:G:A",
    gene: str = "CFTR",
    inheritance: str = "autosomal_recessive",
    finding_type: FindingType = FindingType.PARENT_ONLY,
    carrier: str = "parent1",
    zygosity: Zygosity = Zygosity.HETEROZYGOUS,
    classification: VariantClassification = (
        VariantClassification.PATHOGENIC
    ),
    other_status: str = "not_detected",
) -> RiskFinding:
    variant = FindingVariant(
        variant_id="7:1:G:A",
        gene=gene,
        classification=classification,
        zygosity=zygosity,
    )
    parent1_variants = [variant] if carrier == "parent1" else []
    parent2_variants = [variant] if carrier == "parent2" else []
    parent1_status = (
        "carrier" if carrier == "parent1" else other_status
    )
    parent2_status = (
        "carrier" if carrier == "parent2" else other_status
    )
    return RiskFinding(
        finding_id=finding_id,
        finding_type=finding_type,
        gene=gene,
        condition="Cystic fibrosis",
        inheritance=inheritance,
        parent1_status=parent1_status,
        parent2_status=parent2_status,
        parent1_variants=parent1_variants,
        parent2_variants=parent2_variants,
        eligibility=FindingEligibility.NOT_CALCULABLE,
        reason_code=EligibilityReason.OTHER_PARENT_STATUS_UNKNOWN,
        reason="Other parent status unknown.",
    )


def test_estimate_unknown_partner_exact_het_and_hom_alt() -> None:
    het = estimate_unknown_partner(0.04, ParentGenotype.HET)
    assert het.scenario == "population_prior"
    assert het.prior_carrier_probability == pytest.approx(0.04)
    assert het.posterior_or_used_carrier_probability == pytest.approx(
        0.04
    )
    assert het.affected_probability == pytest.approx(0.01)
    assert het.carrier_probability == pytest.approx(0.50)
    assert het.unaffected_probability == pytest.approx(0.49)
    assert (
        het.affected_probability
        + het.carrier_probability
        + het.unaffected_probability
        == pytest.approx(1.0)
    )
    assert any("calculate_offspring_risk" in line for line in het.trace)
    assert any(
        "other parent" in text.lower() and "affected" in text.lower()
        for text in het.assumptions
    )

    hom_alt = estimate_unknown_partner(0.04, "hom_alt")
    assert hom_alt.affected_probability == pytest.approx(0.02)
    assert hom_alt.carrier_probability == pytest.approx(0.98)
    assert hom_alt.unaffected_probability == pytest.approx(0.0)
    assert (
        hom_alt.affected_probability
        + hom_alt.carrier_probability
        + hom_alt.unaffected_probability
        == pytest.approx(1.0)
    )


def test_posterior_after_negative_test_exact() -> None:
    estimate = posterior_after_negative_test(0.04, 0.9)
    posterior = 0.004 / 0.964
    assert estimate.scenario == "residual_after_negative_test"
    assert estimate.prior_carrier_probability == pytest.approx(0.04)
    assert estimate.posterior_or_used_carrier_probability == pytest.approx(
        posterior
    )
    assert estimate.posterior_or_used_carrier_probability == pytest.approx(
        1 / 241
    )
    assert estimate.affected_probability == pytest.approx(
        posterior * 0.25
    )
    assert estimate.affected_probability == pytest.approx(1 / 964)
    assert estimate.carrier_probability == pytest.approx(0.5)
    assert estimate.unaffected_probability == pytest.approx(
        1.0 - posterior * 0.25 - 0.5
    )
    assert estimate.inputs["d"] == pytest.approx(0.9)
    assert any("c(1-d)" in line for line in estimate.trace)


def test_consanguinity_adjusted_prior_exact_and_labelled() -> None:
    estimate = consanguinity_adjusted_prior(0.04, 0.125)
    assert estimate.scenario == "relationship_prior"
    assert estimate.label == RELATIONSHIP_PRIOR_LABEL
    assert "approximation" in estimate.label
    assert "not a measurement" in estimate.label
    assert estimate.prior_carrier_probability == pytest.approx(0.04)
    assert estimate.posterior_or_used_carrier_probability == pytest.approx(
        0.16
    )
    assert estimate.affected_probability == pytest.approx(0.04)
    assert estimate.carrier_probability == pytest.approx(0.5)
    assert estimate.unaffected_probability == pytest.approx(0.46)
    assert any(RELATIONSHIP_PRIOR_LABEL in item for item in estimate.assumptions)
    assert any(RELATIONSHIP_PRIOR_LABEL in line for line in estimate.trace)


def test_monotonic_in_c_and_small_c_boundary() -> None:
    values = [1e-6, 0.001, 0.01, 0.04, 0.2, 0.5, 0.9]
    for genotype in (ParentGenotype.HET, ParentGenotype.HOM_ALT):
        affected = [
            estimate_unknown_partner(c, genotype).affected_probability
            for c in values
        ]
        assert all(
            later > earlier for earlier, later in zip(affected, affected[1:])
        )
    tiny = estimate_unknown_partner(1e-12, ParentGenotype.HET)
    assert tiny.affected_probability < 1e-12
    assert tiny.affected_probability >= 0.0


def test_posterior_detection_rate_properties() -> None:
    c = 0.04
    no_detection = posterior_after_negative_test(c, 0.0)
    assert no_detection.posterior_or_used_carrier_probability == (
        pytest.approx(c)
    )
    perfect = posterior_after_negative_test(c, 1.0)
    assert perfect.posterior_or_used_carrier_probability == 0.0
    assert perfect.affected_probability == 0.0
    nearly_perfect = posterior_after_negative_test(c, 0.999999)
    assert nearly_perfect.posterior_or_used_carrier_probability > 0.0
    assert nearly_perfect.posterior_or_used_carrier_probability < 1e-4


def test_relationship_prior_at_zero_equals_population_prior() -> None:
    population = estimate_unknown_partner(0.04, ParentGenotype.HET)
    at_zero = consanguinity_adjusted_prior(0.04, 0.0)
    assert at_zero.posterior_or_used_carrier_probability == (
        pytest.approx(population.posterior_or_used_carrier_probability)
    )
    assert at_zero.affected_probability == pytest.approx(
        population.affected_probability
    )
    assert at_zero.carrier_probability == pytest.approx(
        population.carrier_probability
    )
    assert at_zero.unaffected_probability == pytest.approx(
        population.unaffected_probability
    )


@pytest.mark.parametrize("c", [0.001, 0.04, 0.25, 0.8])
@pytest.mark.parametrize("d", [0.0, 0.5, 0.9, 1.0])
@pytest.mark.parametrize("r", [0.0, 0.0625, 0.125, 0.5])
def test_probability_sums_are_one(
    c: float,
    d: float,
    r: float,
) -> None:
    for estimate in (
        estimate_unknown_partner(c, ParentGenotype.HET),
        posterior_after_negative_test(c, d),
        consanguinity_adjusted_prior(c, r),
    ):
        total = (
            estimate.affected_probability
            + estimate.carrier_probability
            + estimate.unaffected_probability
        )
        assert total == pytest.approx(1.0)
        assert 0.0 <= estimate.affected_probability <= 1.0
        assert 0.0 <= estimate.carrier_probability <= 1.0
        assert 0.0 <= estimate.unaffected_probability <= 1.0


@pytest.mark.parametrize("c", [0.0, 1.0, -0.1, 1.1, "bad", float("nan"), True])
def test_invalid_c_raises_value_error(c) -> None:
    with pytest.raises(ValueError):
        estimate_unknown_partner(c, ParentGenotype.HET)


@pytest.mark.parametrize("genotype", [
    ParentGenotype.UNKNOWN,
    ParentGenotype.HOM_REF,
    ParentGenotype.HEMI_ALT,
    "unknown",
    "hom_ref",
    "bad",
])
def test_invalid_known_parent_genotype_raises_value_error(genotype) -> None:
    with pytest.raises(ValueError):
        estimate_unknown_partner(0.04, genotype)


@pytest.mark.parametrize("d", [None, -0.1, 1.1, "bad", float("nan"), True])
def test_invalid_detection_rate_raises_value_error(d) -> None:
    with pytest.raises(ValueError):
        posterior_after_negative_test(0.04, d)


@pytest.mark.parametrize("r", [-0.1, 0.51, "bad", float("nan"), True])
def test_invalid_relatedness_raises_value_error(r) -> None:
    with pytest.raises(ValueError):
        consanguinity_adjusted_prior(0.04, r)


def test_apply_population_prior_and_relationship_prior() -> None:
    finding = _finding()
    warnings: list[str] = []

    updated = apply_bayesian_estimates(
        [finding],
        _table(),
        " European ",
        None,
        warnings=warnings,
    )
    assert warnings == []
    assert finding.bayesian_estimates == []
    assert len(updated) == 1
    assert updated[0] is not finding
    assert len(updated[0].bayesian_estimates) == 1
    population = updated[0].bayesian_estimates[0]
    assert population.scenario == "population_prior"
    assert population.affected_probability == pytest.approx(0.01)
    assert population.source["file_name"] == "freqs.csv"
    assert population.source["version"] == "2026.1"

    combined = apply_bayesian_estimates(
        [finding],
        _table(),
        "European",
        0.125,
        warnings=[],
    )[0]
    assert [estimate.scenario for estimate in combined.bayesian_estimates] == [
        "population_prior",
        "relationship_prior",
    ]
    relationship = combined.bayesian_estimates[1]
    assert relationship.label == RELATIONSHIP_PRIOR_LABEL
    assert relationship.posterior_or_used_carrier_probability == (
        pytest.approx(0.16)
    )
    assert relationship.affected_probability == pytest.approx(0.04)


def test_apply_uncertain_variant_only_keeps_prior_and_notes_it() -> None:
    finding = _finding(other_status="uncertain_variant_only")
    updated = apply_bayesian_estimates(
        [finding],
        _table(),
        "European",
        0.125,
        warnings=[],
    )[0]
    assert [estimate.scenario for estimate in updated.bayesian_estimates] == [
        "population_prior",
        "relationship_prior",
    ]
    for estimate in updated.bayesian_estimates:
        expected = (
            0.04 if estimate.scenario == "relationship_prior" else 0.01
        )
        assert estimate.affected_probability == pytest.approx(expected)
        assert any(
            "uncertain variant does not change the carrier prior" in text
            for text in estimate.assumptions
        )


def test_apply_tested_negative_requires_detection_rate() -> None:
    finding = _finding(other_status="tested_negative")
    without_rate_table = _table(_record(detection_rate=None))
    warnings: list[str] = []
    unchanged = apply_bayesian_estimates(
        [finding],
        without_rate_table,
        "European",
        0.125,
        warnings=warnings,
    )
    assert unchanged[0] is finding
    assert unchanged[0].bayesian_estimates == []
    assert len(warnings) == 1
    assert "detection_rate" in warnings[0]

    with_rate_table = _table(_record(detection_rate=0.9))
    updated = apply_bayesian_estimates(
        [finding],
        with_rate_table,
        "European",
        0.125,
        warnings=[],
    )[0]
    assert [estimate.scenario for estimate in updated.bayesian_estimates] == [
        "residual_after_negative_test"
    ]
    residual = updated.bayesian_estimates[0]
    assert residual.posterior_or_used_carrier_probability == (
        pytest.approx(1 / 241)
    )
    assert residual.affected_probability == pytest.approx(1 / 964)


def test_apply_does_not_auto_select_population_and_warns() -> None:
    finding = _finding()
    warnings: list[str] = []
    result = apply_bayesian_estimates(
        [finding],
        _table(),
        None,
        None,
        warnings=warnings,
    )
    assert result == [finding]
    assert result[0].bayesian_estimates == []
    assert any("population not specified" in warning for warning in warnings)

    warnings.clear()
    result = apply_bayesian_estimates(
        [finding],
        _table(),
        "East Asian",
        None,
        warnings=warnings,
    )
    assert result[0].bayesian_estimates == []
    assert any("not present" in warning for warning in warnings)


def test_apply_missing_gene_warns_once_per_gene() -> None:
    first = _finding(
        finding_id="parent_only:FXN:7:1:G:A",
        gene="FXN",
    )
    second = first.model_copy(
        update={"finding_id": "parent_only:FXN:7:2:G:A"}
    )
    warnings: list[str] = []
    result = apply_bayesian_estimates(
        [first, second],
        _table(),
        "European",
        None,
        warnings=warnings,
    )
    assert all(not item.bayesian_estimates for item in result)
    missing_gene_warnings = [
        warning
        for warning in warnings
        if "Bayesian estimate for FXN skipped: gene is missing" in warning
    ]
    assert len(missing_gene_warnings) == 1


def test_apply_hom_alt_and_parent2_carrier() -> None:
    table = _table()
    hom_alt = apply_bayesian_estimates(
        [_finding(carrier="parent1", zygosity=Zygosity.HOMOZYGOUS)],
        table,
        "European",
        None,
        warnings=[],
    )[0]
    assert hom_alt.bayesian_estimates[0].affected_probability == (
        pytest.approx(0.02)
    )

    parent2 = apply_bayesian_estimates(
        [
            _finding(
                carrier="parent2",
                other_status="tested_negative",
            )
        ],
        _table(_record(detection_rate=0.9)),
        "European",
        None,
        warnings=[],
    )[0]
    assert parent2.bayesian_estimates[0].scenario == (
        "residual_after_negative_test"
    )
    assert parent2.bayesian_estimates[0].affected_probability == (
        pytest.approx(1 / 964)
    )


def test_apply_excludes_shared_compound_xlinked_dominant_mito_and_nonqualifying() -> None:
    table = _table()
    excluded = [
        _finding(
            finding_id="shared",
            finding_type=FindingType.SHARED_VARIANT,
        ),
        _finding(
            finding_id="compound",
            finding_type=FindingType.SAME_GENE_DIFFERENT_VARIANT,
        ),
        _finding(finding_id="xlinked", inheritance="x_linked_recessive"),
        _finding(finding_id="dominant", inheritance="autosomal_dominant"),
        _finding(finding_id="mito", inheritance="mitochondrial"),
        _finding(finding_id="unknown", inheritance="unknown"),
        _finding(finding_id="unknown-gt", zygosity=Zygosity.UNKNOWN),
        _finding(
            finding_id="vus",
            classification=VariantClassification.VUS,
        ),
    ]
    two_variants = _finding(finding_id="two-variants")
    two_variants = two_variants.model_copy(
        update={
            "parent1_variants": two_variants.parent1_variants * 2,
        }
    )
    excluded.append(two_variants)

    warnings: list[str] = []
    result = apply_bayesian_estimates(
        excluded,
        table,
        "European",
        None,
        warnings=warnings,
    )
    assert all(not item.bayesian_estimates for item in result)
    assert warnings == []


def test_apply_empty_or_missing_table_is_noop() -> None:
    finding = _finding()
    empty_table = CarrierFrequencyTable(file_name="freqs.csv")
    warnings: list[str] = []
    assert apply_bayesian_estimates(
        [finding],
        empty_table,
        "European",
        None,
        warnings=warnings,
    ) == [finding]
    assert apply_bayesian_estimates(
        [finding],
        None,
        "European",
        None,
        warnings=warnings,
    ) == [finding]
    assert warnings == []


def test_apply_is_deterministic_and_does_not_mutate_input() -> None:
    verifying = _finding(other_status="uncertain_variant_only")
    table = _table()
    first = apply_bayesian_estimates(
        [verifying],
        table,
        "European",
        0.125,
        warnings=[],
    )
    second = apply_bayesian_estimates(
        [verifying],
        table,
        "European",
        0.125,
        warnings=[],
    )
    assert verifying.bayesian_estimates == []
    assert first[0].model_dump() == second[0].model_dump()
    assert len(first[0].bayesian_estimates) == 2


def test_build_estimate_summaries_sorted_with_caveat() -> None:
    later = _finding(
        finding_id="parent_only:CFTR:z",
        gene="CFTR",
        other_status="uncertain_variant_only",
    )
    earlier = _finding(
        finding_id="parent_only:CFTR:a",
        gene="CFTR",
        other_status="tested_negative",
    )
    table = _table(_record(detection_rate=0.9))
    with_estimates = apply_bayesian_estimates(
        [later, earlier],
        table,
        "European",
        0.125,
        warnings=[],
    )
    estimates = build_estimate_summaries(with_estimates)
    assert [item.finding_id for item in estimates] == [
        "parent_only:CFTR:a",
        "parent_only:CFTR:z",
        "parent_only:CFTR:z",
    ]
    assert [item.scenario for item in estimates] == [
        "residual_after_negative_test",
        "population_prior",
        "relationship_prior",
    ]
    assert {item.scenario for item in estimates} == {
        "population_prior",
        "residual_after_negative_test",
        "relationship_prior",
    }
    assert all(
        item.headline_caveat == BAYESIAN_HEADLINE_CAVEAT
        for item in estimates
    )
    assert all(item.gene == "CFTR" for item in estimates)
    assert all(item.condition == "Cystic fibrosis" for item in estimates)
    assert all(
        item.source_text.startswith("freqs.csv (version 2026.1")
        for item in estimates
    )
    assert build_estimate_summaries(None) == []
    assert carrier_frequency_source_from_findings(with_estimates) == (
        "freqs.csv (version 2026.1)"
    )
    assert carrier_frequency_source_from_findings([_finding()]) is None


def test_estimate_summary_prior_text_describes_scenario() -> None:
    table = _table(_record(detection_rate=0.9))
    finding = _finding(other_status="tested_negative")
    updated = apply_bayesian_estimates(
        [finding],
        table,
        "European",
        None,
        warnings=[],
    )
    summary = build_estimate_summaries(updated)[0]
    assert "c=0.04" in summary.prior_text
    assert "d=0.9" in summary.prior_text
    assert "posterior carrier probability" in summary.prior_text
