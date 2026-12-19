from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Optional


_ASSUMPTIONS = (
    "The other allele of each parent is assumed to be reference.",
    "The two variants are in the same gene and each parent transmits "
    "their variant independently.",
    "Complete penetrance is assumed unless a penetrance value was "
    "supplied.",
    "De novo variants are not modeled.",
)


@dataclass(frozen=True)
class CompoundHetEvaluation:
    """
    Pure, deterministic compound-heterozygous offspring risk evaluation.

    Probabilities are computed exactly with Fractions and converted to
    floats only for the returned fields.
    """

    calculable: bool
    reason: Optional[str]
    transmission_p1: Optional[float]
    transmission_p2: Optional[float]
    affected: Optional[float]
    carrier: Optional[float]
    unaffected: Optional[float]
    trace: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)


def _normalize_zygosity(value: Any) -> Optional[str]:
    normalized = getattr(value, "value", value)
    if not isinstance(normalized, str):
        return None
    return normalized.strip().lower()


def _transmission_probability(zygosity: Any) -> Optional[Fraction]:
    normalized = _normalize_zygosity(zygosity)
    if normalized in {"heterozygous", "het"}:
        return Fraction(1, 2)
    if normalized in {"homozygous", "hom", "hom_alt"}:
        return Fraction(1, 1)
    return None


def _not_calculable(
    reason: str,
    trace: list[str],
) -> CompoundHetEvaluation:
    return CompoundHetEvaluation(
        calculable=False,
        reason=reason,
        transmission_p1=None,
        transmission_p2=None,
        affected=None,
        carrier=None,
        unaffected=None,
        trace=trace,
        assumptions=list(_ASSUMPTIONS),
    )


def evaluate_compound_het(
    parent1_zygosity_for_variant_a: Any,
    parent2_zygosity_for_variant_b: Any,
) -> CompoundHetEvaluation:
    """
    Evaluate offspring risk when parent 1 carries variant A and parent 2
    carries variant B in the same autosomal recessive gene.

    Each parent transmits their own variant with probability 1/2 when
    heterozygous or 1 when homozygous. For transmitted probabilities t1
    and t2:

      affected = t1 * t2
      carrier = t1 * (1 - t2) + (1 - t1) * t2
      unaffected = (1 - t1) * (1 - t2)

    ``carrier`` means exactly one of the two variants is inherited.
    """

    trace: list[str] = [
        "Compound-heterozygous model: parent 1 carries variant A and "
        "parent 2 carries variant B in the same gene.",
    ]

    t1 = _transmission_probability(parent1_zygosity_for_variant_a)
    t2 = _transmission_probability(parent2_zygosity_for_variant_b)

    if t1 is None or t2 is None:
        reason = (
            "Compound-heterozygous calculation requires both parents to be "
            "heterozygous or homozygous for their respective variants; "
            f"got parent1_zygosity={parent1_zygosity_for_variant_a!r}, "
            f"parent2_zygosity={parent2_zygosity_for_variant_b!r}."
        )
        return _not_calculable(reason, trace + [reason])

    affected = t1 * t2
    carrier = t1 * (Fraction(1, 1) - t2) + (
        (Fraction(1, 1) - t1) * t2
    )
    unaffected = (Fraction(1, 1) - t1) * (
        Fraction(1, 1) - t2
    )

    trace.extend(
        [
            f"parent1_zygosity={parent1_zygosity_for_variant_a!r}; "
            f"parent1 transmits variant A with probability {t1} "
            f"({float(t1)}).",
            f"parent2_zygosity={parent2_zygosity_for_variant_b!r}; "
            f"parent2 transmits variant B with probability {t2} "
            f"({float(t2)}).",
            f"affected = t1 * t2 = {t1} * {t2} = {affected} "
            f"({float(affected)}).",
            f"carrier = t1 * (1 - t2) + (1 - t1) * t2 = {carrier} "
            f"({float(carrier)}).",
            f"unaffected = (1 - t1) * (1 - t2) = {unaffected} "
            f"({float(unaffected)}).",
        ]
    )

    return CompoundHetEvaluation(
        calculable=True,
        reason=None,
        transmission_p1=float(t1),
        transmission_p2=float(t2),
        affected=float(affected),
        carrier=float(carrier),
        unaffected=float(unaffected),
        trace=trace,
        assumptions=list(_ASSUMPTIONS),
    )
