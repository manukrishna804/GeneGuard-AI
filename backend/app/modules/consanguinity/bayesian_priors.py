from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Iterable, Mapping

from .carrier_frequencies import CarrierFrequencyTable
from .genetics_engine import (
    InheritanceMode,
    ParentGenotype,
    calculate_offspring_risk,
)
from .inheritance import parse_inheritance_text
from .schemas import (
    BayesianEstimateModel,
    BayesianEstimateSummary,
    FindingType,
    RiskFinding,
    VariantClassification,
    Zygosity,
)


RELATIONSHIP_PRIOR_LABEL = (
    "Scenario: relationship-based prior (approximation; assumes the known "
    "carrier's variant could be shared through the common ancestry; not a "
    "measurement)"
)

BAYESIAN_HEADLINE_CAVEAT = (
    "Model-based approximation using user-supplied population frequencies; "
    "not a deterministic result and not used for the risk list, "
    "calculations, or recommendations."
)

_QUALIFYING_CLASSIFICATIONS = {
    VariantClassification.PATHOGENIC,
    VariantClassification.LIKELY_PATHOGENIC,
}

_SCENARIO_ORDER = {
    "population_prior": 0,
    "residual_after_negative_test": 1,
    "relationship_prior": 2,
}

_COMMON_ASSUMPTIONS = (
    "Carrier frequency applies to this gene/population and to the "
    "couple's ancestry.",
    "Complete penetrance is assumed.",
    "No de novo variants are modeled.",
    "Only the specific condition/gene analyzed is modeled.",
    "Frequency source quality and appropriateness are the user's "
    "responsibility.",
)

_INDEPENDENCE_ASSUMPTION = (
    "Independence of the parents' carrier status is assumed; this is not "
    "valid for related parents (except the relationship_prior scenario)."
)

_HETEROZYGOUS_OTHER_ASSUMPTION = (
    "The other parent, if a carrier, is assumed heterozygous; the small "
    "probability of being affected is ignored."
)

_RELATIONSHIP_CORRELATION_ASSUMPTION = (
    "Parental carrier status is treated as correlated through the "
    "relationship-based prior for the same allele; independence is not "
    "assumed for that allele."
)


@dataclass(frozen=True)
class BayesianEstimate:
    """
    Result of one pure autosomal-recessive Bayesian carrier-prior model.

    All probabilities are floats in [0, 1] and affected + carrier +
    unaffected sum to 1. The estimate is an annotation only and is never a
    deterministic risk calculation.
    """

    scenario: str
    prior_carrier_probability: float
    posterior_or_used_carrier_probability: float
    affected_probability: float
    carrier_probability: float
    unaffected_probability: float
    inputs: dict[str, object] = field(default_factory=dict)
    source: dict[str, object] = field(default_factory=dict)
    assumptions: list[str] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)
    label: str | None = None


def _to_fraction(value: object, name: str) -> Fraction:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{name} must be a finite number.")
    if isinstance(value, Fraction):
        return value
    try:
        return Fraction(str(value).strip())
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"{name} must be a finite number.") from exc


def _validate_c(value: object) -> Fraction:
    c = _to_fraction(value, "c")
    if not (Fraction(0) < c < Fraction(1)):
        raise ValueError("c must be strictly between 0 and 1.")
    return c


def _validate_d(value: object) -> Fraction:
    if value is None:
        raise ValueError(
            "d (test detection rate) is required for "
            "posterior_after_negative_test."
        )
    d = _to_fraction(value, "d")
    if not (Fraction(0) <= d <= Fraction(1)):
        raise ValueError("d must be a number between 0 and 1.")
    return d


def _validate_r(value: object) -> Fraction:
    r = _to_fraction(value, "r")
    # The pure formula also accepts r=0, which reduces to the population
    # prior. The application layer only emits a relationship_prior scenario
    # when 0 < r <= 0.5.
    if not (Fraction(0) <= r <= Fraction(1, 2)):
        raise ValueError("r must be between 0 and 0.5 inclusive.")
    return r


def _coerce_known_genotype(value: object) -> ParentGenotype:
    if isinstance(value, ParentGenotype):
        genotype = value
    else:
        token = str(value).strip().lower()
        if token in {"het", "heterozygous"}:
            genotype = ParentGenotype.HET
        elif token in {"hom_alt", "homozygous"}:
            genotype = ParentGenotype.HOM_ALT
        else:
            genotype = ParentGenotype.UNKNOWN
    if genotype not in {ParentGenotype.HET, ParentGenotype.HOM_ALT}:
        raise ValueError(
            "known_parent_genotype must be HET or HOM_ALT for autosomal "
            "recessive estimation."
        )
    return genotype


def _normalize_source(
    source: Mapping[str, object] | str | None,
) -> dict[str, object]:
    if source is None:
        return {}
    if isinstance(source, Mapping):
        normalized: dict[str, object] = {}
        for key, value in source.items():
            key_text = str(key)
            if key_text in {"file_name", "file"} and value is not None:
                parts = [
                    part
                    for part in str(value).replace("\\", "/").split("/")
                    if part
                ]
                normalized["file_name"] = parts[-1] if parts else str(value)
            else:
                normalized[key_text] = value
        return normalized
    return {"row_source": str(source)}


def _fraction_from_result_probability(value: float | None) -> Fraction:
    if value is None:
        raise ValueError(
            "Offspring risk engine did not return a probability."
        )
    return Fraction(str(value))


def _mix_other_parent(
    known_genotype: ParentGenotype,
    other_carrier_probability: Fraction,
) -> tuple[Fraction, Fraction, Fraction, list[str]]:
    if not (
        Fraction(0) <= other_carrier_probability <= Fraction(1)
    ):
        raise ValueError(
            "Other-parent carrier probability must be between 0 and 1."
        )

    affected = Fraction(0)
    carrier = Fraction(0)
    unaffected = Fraction(0)
    trace: list[str] = [
        "Reused calculate_offspring_risk(AUTOSOMAL_RECESSIVE, ...) for "
        "each enumerated other-parent genotype branch."
    ]
    branches = (
        (ParentGenotype.HOM_REF, Fraction(1) - other_carrier_probability),
        (ParentGenotype.HET, other_carrier_probability),
    )
    for other_genotype, weight in branches:
        calculation = calculate_offspring_risk(
            InheritanceMode.AUTOSOMAL_RECESSIVE,
            mother=known_genotype,
            father=other_genotype,
        )
        if not calculation.calculable:
            raise ValueError(
                calculation.reason
                or "Offspring risk engine could not evaluate the branch."
            )
        branch_affected = _fraction_from_result_probability(
            calculation.affected_probability
        )
        branch_carrier = _fraction_from_result_probability(
            calculation.carrier_probability
        )
        branch_unaffected = _fraction_from_result_probability(
            calculation.unaffected_probability
        )
        branch_sum = (
            branch_affected + branch_carrier + branch_unaffected
        )
        if branch_sum != Fraction(1):
            raise ValueError(
                "Branch probabilities from calculate_offspring_risk did "
                f"not sum to 1 (got {branch_sum})."
            )
        affected += weight * branch_affected
        carrier += weight * branch_carrier
        unaffected += weight * branch_unaffected
        trace.append(
            "Other parent genotype "
            f"{other_genotype.value} with weight {weight} "
            f"({float(weight):.6g}): affected={branch_affected}, "
            f"carrier={branch_carrier}, unaffected={branch_unaffected}."
        )

    total = affected + carrier + unaffected
    if total != Fraction(1):
        raise ValueError(
            f"Mixture probabilities did not sum to 1 (got {total})."
        )
    trace.append(
        f"Mixture probabilities: affected={affected}, "
        f"carrier={carrier}, unaffected={unaffected}; sum={total}."
    )
    return affected, carrier, unaffected, trace


def _inputs(
    *,
    c: Fraction,
    d: Fraction | None,
    r: Fraction | None,
    population: str | None,
    gene: str | None,
    known_genotype: ParentGenotype,
) -> dict[str, object]:
    return {
        "c": float(c),
        "d": float(d) if d is not None else None,
        "r": float(r) if r is not None else None,
        "population": population,
        "gene": gene,
        "known_parent_genotype": known_genotype.value,
    }


def _assumptions(extra: Iterable[str] | None) -> list[str]:
    items = list(_COMMON_ASSUMPTIONS)
    for item in extra or []:
        if item and item not in items:
            items.append(item)
    return items


def estimate_unknown_partner(
    c: object,
    known_parent_genotype: ParentGenotype | str,
    *,
    gene: str | None = None,
    population: str | None = None,
    source: Mapping[str, object] | str | None = None,
    extra_assumptions: Iterable[str] | None = None,
) -> BayesianEstimate:
    """
    Estimate offspring probabilities for an unknown other parent.

    The other parent's prior carrier probability is ``c``, treated as
    heterozygous carrier with probability ``c`` and homozygous reference
    with probability ``1 - c``. The small probability that the other parent
    is affected (homozygous alternate) is ignored and stated in assumptions.
    Probabilities are obtained by reusing ``calculate_offspring_risk`` per
    enumerated other-parent genotype and mixing by prior weights.
    """

    c_fraction = _validate_c(c)
    genotype = _coerce_known_genotype(known_parent_genotype)
    affected, carrier, unaffected, mix_trace = _mix_other_parent(
        genotype,
        c_fraction,
    )
    assumptions = _assumptions(
        [
            *_COMMON_ASSUMPTIONS,
            _INDEPENDENCE_ASSUMPTION,
            _HETEROZYGOUS_OTHER_ASSUMPTION,
            *(extra_assumptions or []),
        ]
    )
    # _assumptions already prepends _COMMON_ASSUMPTIONS; deduplicate cleaned.
    trace = [
        "Scenario population_prior: other-parent carrier prior equals the "
        f"population carrier frequency c={c_fraction} "
        f"({float(c_fraction):.6g}).",
        *mix_trace,
    ]
    return BayesianEstimate(
        scenario="population_prior",
        prior_carrier_probability=float(c_fraction),
        posterior_or_used_carrier_probability=float(c_fraction),
        affected_probability=float(affected),
        carrier_probability=float(carrier),
        unaffected_probability=float(unaffected),
        inputs=_inputs(
            c=c_fraction,
            d=None,
            r=None,
            population=population,
            gene=gene,
            known_genotype=genotype,
        ),
        source=_normalize_source(source),
        assumptions=assumptions,
        trace=trace,
        label=None,
    )


def posterior_after_negative_test(
    c: object,
    d: object,
    known_parent_genotype: ParentGenotype | str = ParentGenotype.HET,
    *,
    gene: str | None = None,
    population: str | None = None,
    source: Mapping[str, object] | str | None = None,
    extra_assumptions: Iterable[str] | None = None,
) -> BayesianEstimate:
    """
    Estimate residual offspring risk after a negative other-parent test.

    Uses P(carrier | negative) = c(1 - d) / (c(1 - d) + (1 - c)), where d is
    the test detection rate. A missing detection rate raises ``ValueError``
    so callers must skip estimation rather than substitute a default.
    """

    c_fraction = _validate_c(c)
    d_fraction = _validate_d(d)
    genotype = _coerce_known_genotype(known_parent_genotype)
    negative_and_carrier = c_fraction * (Fraction(1) - d_fraction)
    denominator = negative_and_carrier + (Fraction(1) - c_fraction)
    if denominator <= 0:
        raise ValueError(
            "Posterior carrier probability is undefined for these inputs."
        )
    posterior = negative_and_carrier / denominator
    affected, carrier, unaffected, mix_trace = _mix_other_parent(
        genotype,
        posterior,
    )
    assumptions = _assumptions(
        [
            _INDEPENDENCE_ASSUMPTION,
            (
                "The negative test is assumed to have the supplied "
                f"detection rate d={float(d_fraction):.6g}; residual risk "
                "from untested variants, test limitations, and de novo "
                "variants is modeled only through this detection rate."
            ),
            _HETEROZYGOUS_OTHER_ASSUMPTION,
            *(extra_assumptions or []),
        ]
    )
    trace = [
        "Scenario residual_after_negative_test: prior c="
        f"{c_fraction}, detection rate d={d_fraction}; posterior = "
        f"c(1-d)/(c(1-d)+(1-c)) = {posterior} "
        f"({float(posterior):.6g}).",
        *mix_trace,
    ]
    return BayesianEstimate(
        scenario="residual_after_negative_test",
        prior_carrier_probability=float(c_fraction),
        posterior_or_used_carrier_probability=float(posterior),
        affected_probability=float(affected),
        carrier_probability=float(carrier),
        unaffected_probability=float(unaffected),
        inputs=_inputs(
            c=c_fraction,
            d=d_fraction,
            r=None,
            population=population,
            gene=gene,
            known_genotype=genotype,
        ),
        source=_normalize_source(source),
        assumptions=assumptions,
        trace=trace,
        label=None,
    )


def consanguinity_adjusted_prior(
    c: object,
    r: object,
    known_parent_genotype: ParentGenotype | str = ParentGenotype.HET,
    *,
    gene: str | None = None,
    population: str | None = None,
    source: Mapping[str, object] | str | None = None,
    extra_assumptions: Iterable[str] | None = None,
) -> BayesianEstimate:
    """
    Estimate offspring risk using a relationship-adjusted carrier prior.

    For related parents, the other parent's carrier probability for the
    SAME allele is approximated as ``r + (1 - r) * c`` where ``r`` is the
    parental relatedness coefficient from the Step 8 table or 2 * user F.
    This is a labelled approximation, not a measurement. The pure formula
    accepts r=0 (reducing to the population prior); application code emits
    this scenario only when 0 < r <= 0.5.
    """

    c_fraction = _validate_c(c)
    r_fraction = _validate_r(r)
    genotype = _coerce_known_genotype(known_parent_genotype)
    used_probability = (
        r_fraction + (Fraction(1) - r_fraction) * c_fraction
    )
    if not (Fraction(0) <= used_probability <= Fraction(1)):
        raise ValueError(
            "Relationship-adjusted carrier probability is outside [0, 1]."
        )
    affected, carrier, unaffected, mix_trace = _mix_other_parent(
        genotype,
        used_probability,
    )
    assumptions = _assumptions(
        [
            RELATIONSHIP_PRIOR_LABEL,
            _RELATIONSHIP_CORRELATION_ASSUMPTION,
            (
                "The relationship-based prior is an approximation for the "
                "same allele and is not a measurement of autozygosity or "
                "carrier status."
            ),
            _HETEROZYGOUS_OTHER_ASSUMPTION,
            *(extra_assumptions or []),
        ]
    )
    trace = [
        f"{RELATIONSHIP_PRIOR_LABEL}.",
        "Scenario relationship_prior: used carrier probability = "
        f"r + (1-r)*c = {r_fraction} + (1-{r_fraction})*{c_fraction} = "
        f"{used_probability} ({float(used_probability):.6g}).",
        *mix_trace,
    ]
    return BayesianEstimate(
        scenario="relationship_prior",
        prior_carrier_probability=float(c_fraction),
        posterior_or_used_carrier_probability=float(used_probability),
        affected_probability=float(affected),
        carrier_probability=float(carrier),
        unaffected_probability=float(unaffected),
        inputs=_inputs(
            c=c_fraction,
            d=None,
            r=r_fraction,
            population=population,
            gene=gene,
            known_genotype=genotype,
        ),
        source=_normalize_source(source),
        assumptions=assumptions,
        trace=trace,
        label=RELATIONSHIP_PRIOR_LABEL,
    )


def to_estimate_model(
    estimate: BayesianEstimate,
) -> BayesianEstimateModel:
    return BayesianEstimateModel(
        scenario=estimate.scenario,
        label=estimate.label,
        prior_carrier_probability=estimate.prior_carrier_probability,
        posterior_or_used_carrier_probability=(
            estimate.posterior_or_used_carrier_probability
        ),
        affected_probability=estimate.affected_probability,
        carrier_probability=estimate.carrier_probability,
        unaffected_probability=estimate.unaffected_probability,
        inputs=dict(estimate.inputs),
        source=dict(estimate.source),
        assumptions=list(estimate.assumptions),
        trace=list(estimate.trace),
    )


def _source_text(model: BayesianEstimateModel) -> str:
    source = model.source
    raw_file_name = source.get("file_name")
    if raw_file_name:
        parts = [
            part
            for part in str(raw_file_name).replace("\\", "/").split("/")
            if part
        ]
        file_name = parts[-1] if parts else str(raw_file_name)
    else:
        file_name = "unknown carrier-frequency file"
    version = source.get("version") or "unknown version"
    row_source = (
        source.get("row_source")
        or source.get("source")
        or "unknown row source"
    )
    return (
        f"{file_name} (version {version}; row source: {row_source})"
    )


def _format_number(value: object) -> str:
    if value is None:
        return "not provided"
    try:
        return f"{float(value):.6g}"
    except (TypeError, ValueError):
        return str(value)


def _prior_text(model: BayesianEstimateModel) -> str:
    inputs = model.inputs
    c = inputs.get("c", model.prior_carrier_probability)
    used = model.posterior_or_used_carrier_probability
    if model.scenario == "population_prior":
        population = inputs.get("population") or "not specified"
        gene = inputs.get("gene") or "unknown"
        return (
            f"Population carrier prior c={_format_number(c)} for the other "
            f"parent (population {population}, gene {gene}); carrier "
            f"probability used={_format_number(used)}."
        )
    if model.scenario == "residual_after_negative_test":
        return (
            f"Population carrier prior c={_format_number(c)} updated after "
            "a negative test with detection rate "
            f"d={_format_number(inputs.get('d'))} to posterior carrier "
            f"probability {_format_number(used)}."
        )
    label = model.label or RELATIONSHIP_PRIOR_LABEL
    return (
        f"{label}; c={_format_number(c)}, "
        f"r={_format_number(inputs.get('r'))}, "
        f"used carrier probability={_format_number(used)}."
    )


def build_estimate_summaries(
    findings: Iterable[RiskFinding] | None,
) -> list[BayesianEstimateSummary]:
    """
    Build deterministic response-level summaries from finding estimates.

    Entries are sorted by finding id, scenario, prior text and source text.
    """

    if findings is None:
        return []
    summaries: list[BayesianEstimateSummary] = []
    for finding in findings:
        for estimate in finding.bayesian_estimates:
            summaries.append(
                BayesianEstimateSummary(
                    finding_id=finding.finding_id,
                    gene=finding.gene,
                    condition=finding.condition,
                    scenario=estimate.scenario,
                    affected_probability=estimate.affected_probability,
                    carrier_probability=estimate.carrier_probability,
                    unaffected_probability=(
                        estimate.unaffected_probability
                    ),
                    prior_text=_prior_text(estimate),
                    source_text=_source_text(estimate),
                    headline_caveat=BAYESIAN_HEADLINE_CAVEAT,
                )
            )
    summaries.sort(
        key=lambda item: (
            item.finding_id,
            _SCENARIO_ORDER.get(item.scenario, 99),
            item.prior_text,
            item.source_text,
        )
    )
    return summaries


def carrier_frequency_source_from_findings(
    findings: Iterable[RiskFinding],
) -> str | None:
    """
    Derive a safe basename + version label from attached estimates.
    """

    file_names: list[str] = []
    versions: set[str] = set()
    for finding in findings:
        for estimate in finding.bayesian_estimates:
            raw_name = estimate.source.get("file_name")
            if raw_name:
                parts = [
                    part
                    for part in str(raw_name).replace("\\", "/").split("/")
                    if part
                ]
                name = parts[-1] if parts else str(raw_name)
                if name not in file_names:
                    file_names.append(name)
            version = estimate.source.get("version")
            if version is not None and str(version).strip():
                versions.add(str(version))
    if not file_names:
        return None
    file_text = file_names[0]
    if len(file_names) > 1:
        file_text = ", ".join(file_names)
    sorted_versions = sorted(versions)
    if not sorted_versions:
        return file_text
    if len(sorted_versions) == 1:
        return f"{file_text} (version {sorted_versions[0]})"
    return f"{file_text} (versions: {', '.join(sorted_versions)})"


def _append_warning_once(
    warnings: list[str] | None,
    seen: set[str],
    key: str,
    message: str,
) -> None:
    if warnings is None or key in seen:
        return
    seen.add(key)
    if message not in warnings:
        warnings.append(message)


def _carrier_side(
    finding: RiskFinding,
) -> tuple[str, object, str | None] | None:
    parent1_qualifying = [
        variant
        for variant in finding.parent1_variants
        if variant.classification in _QUALIFYING_CLASSIFICATIONS
    ]
    parent2_qualifying = [
        variant
        for variant in finding.parent2_variants
        if variant.classification in _QUALIFYING_CLASSIFICATIONS
    ]
    if len(parent1_qualifying) == 1 and not parent2_qualifying:
        return (
            "parent1",
            parent1_qualifying[0],
            finding.parent2_status,
        )
    if len(parent2_qualifying) == 1 and not parent1_qualifying:
        return (
            "parent2",
            parent2_qualifying[0],
            finding.parent1_status,
        )
    return None


def _known_genotype(variant: object) -> ParentGenotype | None:
    zygosity = getattr(variant, "zygosity", None)
    if zygosity == Zygosity.HETEROZYGOUS:
        return ParentGenotype.HET
    if zygosity == Zygosity.HOMOZYGOUS:
        return ParentGenotype.HOM_ALT
    return None


def _estimates_for_finding(
    finding: RiskFinding,
    table: CarrierFrequencyTable,
    population: str | None,
    relatedness_r: Fraction | None,
    warnings: list[str] | None,
    warned_missing_gene: set[str],
    warned_population_unspecified: set[str],
    warned_population_missing: set[str],
    warned_detection_missing: set[str],
) -> list[BayesianEstimate]:
    if finding.finding_type != FindingType.PARENT_ONLY:
        return []
    if (
        parse_inheritance_text(finding.inheritance)
        != InheritanceMode.AUTOSOMAL_RECESSIVE
    ):
        return []

    side = _carrier_side(finding)
    if side is None:
        return []
    _carrier_parent, variant, raw_other_status = side
    known_genotype = _known_genotype(variant)
    if known_genotype is None:
        return []

    gene = finding.gene or getattr(variant, "gene", None)
    gene = str(gene).strip().upper() if gene else ""
    if not gene:
        return []

    populations = table.populations_for(gene)
    if not populations:
        _append_warning_once(
            warnings,
            warned_missing_gene,
            gene,
            (
                f"Bayesian estimate for {gene} skipped: gene is missing "
                "from the carrier-frequency table."
            ),
        )
        return []

    if not population:
        _append_warning_once(
            warnings,
            warned_population_unspecified,
            gene,
            (
                f"Bayesian estimate for {gene} skipped: population not "
                "specified; no population was auto-selected."
            ),
        )
        return []

    record = table.lookup(gene, population)
    if record is None:
        _append_warning_once(
            warnings,
            warned_population_missing,
            f"{gene}\u0000{population.casefold()}",
            (
                f"Bayesian estimate for {gene} skipped: population "
                f"{population!r} is not present in the carrier-frequency "
                "table."
            ),
        )
        return []

    source = {
        "file_name": table.file_name,
        "version": record.version,
        "row_source": record.source,
    }
    other_status = (
        str(raw_other_status).strip().lower()
        if raw_other_status is not None
        else ""
    )
    estimates: list[BayesianEstimate] = []

    if other_status in {"not_detected", "uncertain_variant_only"}:
        extra_assumptions: list[str] = []
        if other_status == "uncertain_variant_only":
            extra_assumptions.append(
                "The other parent has uncertain variant(s) only; an "
                "uncertain variant does not change the carrier prior."
            )
        else:
            extra_assumptions.append(
                "No qualifying variant was detected in the other parent; "
                "because absence from a VCF alone is not evidence of "
                "non-carrier status, the population carrier prior is used."
            )
        estimates.append(
            estimate_unknown_partner(
                record.carrier_frequency,
                known_genotype,
                gene=gene,
                population=record.population,
                source=source,
                extra_assumptions=extra_assumptions,
            )
        )
        if relatedness_r is not None and (
            Fraction(0) < relatedness_r <= Fraction(1, 2)
        ):
            estimates.append(
                consanguinity_adjusted_prior(
                    record.carrier_frequency,
                    relatedness_r,
                    known_genotype,
                    gene=gene,
                    population=record.population,
                    source=source,
                    extra_assumptions=extra_assumptions,
                )
            )
    elif other_status == "tested_negative":
        if record.detection_rate is None:
            _append_warning_once(
                warnings,
                warned_detection_missing,
                gene,
                (
                    f"Bayesian residual-risk estimate for {gene} skipped: "
                    "detection_rate is missing from the carrier-frequency "
                    "row."
                ),
            )
            return []
        estimates.append(
            posterior_after_negative_test(
                record.carrier_frequency,
                record.detection_rate,
                known_genotype,
                gene=gene,
                population=record.population,
                source=source,
            )
        )
    return estimates


def apply_bayesian_estimates(
    findings: Iterable[RiskFinding],
    table: CarrierFrequencyTable | None,
    population: str | None,
    relatedness_r: object | None,
    *,
    warnings: list[str] | None = None,
) -> list[RiskFinding]:
    """
    Return copies of findings with additive Bayesian estimates attached.

    Only parent-only autosomal-recessive findings with a single qualifying
    carrier-parent variant (heterozygous or homozygous) are considered, and
    only when the population is supplied and the gene/population record
    exists in the table. Shared-variant, compound-heterozygous, uncertain,
    unassigned, X-linked, dominant and mitochondrial findings are untouched.

    The input findings are never mutated. Deterministic fields are never
    changed. ``warnings``, when provided, receives skip diagnostics once
    per gene.
    """

    finding_list = list(findings)
    if table is None or getattr(table, "is_empty", True):
        return finding_list

    normalized_population = (
        str(population).strip() if population is not None else ""
    )
    if not normalized_population:
        normalized_population = None

    relatedness_fraction: Fraction | None = None
    if relatedness_r is not None:
        try:
            candidate_r = _to_fraction(relatedness_r, "r")
        except ValueError:
            candidate_r = None
        if candidate_r is not None and (
            Fraction(0) < candidate_r <= Fraction(1, 2)
        ):
            relatedness_fraction = candidate_r

    warned_missing_gene: set[str] = set()
    warned_population_unspecified: set[str] = set()
    warned_population_missing: set[str] = set()
    warned_detection_missing: set[str] = set()
    updated: list[RiskFinding] = []

    for finding in finding_list:
        estimates = _estimates_for_finding(
            finding,
            table,
            normalized_population,
            relatedness_fraction,
            warnings,
            warned_missing_gene,
            warned_population_unspecified,
            warned_population_missing,
            warned_detection_missing,
        )
        if not estimates:
            updated.append(finding)
            continue
        existing = list(finding.bayesian_estimates)
        models = existing + [
            to_estimate_model(estimate) for estimate in estimates
        ]
        updated.append(
            finding.model_copy(update={"bayesian_estimates": models})
        )
    return updated
