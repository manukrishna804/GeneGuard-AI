"""
services/genetics_engine.py
============================
Reusable genetics inference engine for GeneGuard-AI.

Provides:
  - calculate_offspring_risk()   — Mendelian / mitochondrial gamete-based risk
  - punnett_square()             — deprecated autosomal-recessive wrapper
  - detect_inheritance_pattern() — rule-based pattern detector from pedigree data

This module has NO database, network, or Pydantic dependencies — it operates
purely on in-memory data structures and Python's standard library so it can be
called from any service or test without a DB session.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from fractions import Fraction
from typing import Dict, List, Optional


# ---------------------------------------------------------------------------
# Types / Enums
# ---------------------------------------------------------------------------

class InheritanceMode(str, Enum):
    AUTOSOMAL_RECESSIVE = "autosomal_recessive"
    AUTOSOMAL_DOMINANT  = "autosomal_dominant"
    X_LINKED_RECESSIVE  = "x_linked_recessive"
    X_LINKED_DOMINANT   = "x_linked_dominant"
    MITOCHONDRIAL       = "mitochondrial"
    UNKNOWN             = "unknown"


class Sex(str, Enum):
    MALE   = "male"
    FEMALE = "female"
    UNKNOWN = "unknown"


class ParentGenotype(str, Enum):
    """
    Parent genotype relative to the alternate (variant) allele.

    Autosomal / female X: HOM_REF, HET, HOM_ALT.
    Male X: HEMI_REF, HEMI_ALT.
    Mitochondrial: HOM_REF = variant absent; HET or HOM_ALT = variant present.
    """

    HOM_REF  = "hom_ref"
    HET      = "het"
    HOM_ALT  = "hom_alt"
    HEMI_REF = "hemi_ref"
    HEMI_ALT = "hemi_alt"
    UNKNOWN  = "unknown"


class CarrierStatus(str, Enum):
    """
    Deprecated: legacy carrier/affected status used by punnett_square and
    older callers. Use ParentGenotype with calculate_offspring_risk instead.
    """

    CARRIER     = "carrier"       # heterozygous, one affected allele
    AFFECTED    = "affected"      # homozygous affected / compound het
    UNAFFECTED  = "unaffected"    # homozygous normal
    UNKNOWN     = "unknown"


@dataclass
class PedigreeNode:
    """Lightweight representation of a family member for engine calculations."""
    member_id: int
    sex: str                                       # "M", "F", "Unknown"
    health_status: str                             # "Affected", "Unaffected", "Unknown"
    carrier_status: Optional[Dict[str, bool]] = field(default_factory=dict)
    parent_id: Optional[int] = None
    relationship_label: Optional[str] = None
    diagnosed_conditions: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Offspring risk calculation result
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OffspringRiskCalculation:
    """
    Result of a genotype-based offspring risk calculation.

    ``by_offspring_sex`` contains genotype probabilities for ``"male"`` and
    ``"female"`` offspring. For autosomal models both entries are identical to
    the overall genotype probabilities. For X-linked models the overall
    genotype probabilities assume a 50:50 offspring sex ratio.
    """

    mode: InheritanceMode
    calculable: bool
    reason: Optional[str] = None
    genotype_probabilities: Dict[str, float] = field(default_factory=dict)
    by_offspring_sex: Dict[str, Dict[str, float]] = field(default_factory=dict)
    affected_probability: Optional[float] = None
    carrier_probability: Optional[float] = None
    unaffected_probability: Optional[float] = None
    clinical_affected_probability: Optional[float] = None
    transmission_probability: Optional[float] = None
    assumptions: List[str] = field(default_factory=list)
    trace: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, object]:
        mode_value = (
            self.mode.value
            if isinstance(self.mode, InheritanceMode)
            else str(self.mode)
        )
        return {
            "mode": mode_value,
            "calculable": self.calculable,
            "reason": self.reason,
            "genotype_probabilities": dict(self.genotype_probabilities),
            "by_offspring_sex": {
                sex: dict(probabilities)
                for sex, probabilities in self.by_offspring_sex.items()
            },
            "affected_probability": self.affected_probability,
            "carrier_probability": self.carrier_probability,
            "unaffected_probability": self.unaffected_probability,
            "clinical_affected_probability": self.clinical_affected_probability,
            "transmission_probability": self.transmission_probability,
            "assumptions": list(self.assumptions),
            "trace": list(self.trace),
        }


_AUTOSOMAL_MODES = {
    InheritanceMode.AUTOSOMAL_RECESSIVE,
    InheritanceMode.AUTOSOMAL_DOMINANT,
}
_X_LINKED_MODES = {
    InheritanceMode.X_LINKED_RECESSIVE,
    InheritanceMode.X_LINKED_DOMINANT,
}
_AUTOSOMAL_GENOTYPES = {
    ParentGenotype.HOM_REF,
    ParentGenotype.HET,
    ParentGenotype.HOM_ALT,
}
_MALE_X_GENOTYPES = {
    ParentGenotype.HEMI_REF,
    ParentGenotype.HEMI_ALT,
}
_MITOCHONDRIAL_GENOTYPES = {
    ParentGenotype.HOM_REF,
    ParentGenotype.HET,
    ParentGenotype.HOM_ALT,
}


def _not_calculable(
    mode: InheritanceMode,
    reason: str,
) -> OffspringRiskCalculation:
    return OffspringRiskCalculation(
        mode=mode,
        calculable=False,
        reason=reason,
        genotype_probabilities={},
        by_offspring_sex={},
        affected_probability=None,
        carrier_probability=None,
        unaffected_probability=None,
        clinical_affected_probability=None,
        transmission_probability=None,
        assumptions=[],
        trace=[f"Calculation not performed: {reason}"],
    )


def _normalize_penetrance(penetrance: float | None) -> Fraction | None:
    if penetrance is None:
        return None

    try:
        value = Fraction(str(penetrance))
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(
            f"penetrance must be a number between 0 and 1; got {penetrance!r}"
        ) from exc

    if value < 0 or value > 1:
        raise ValueError(
            f"penetrance must be between 0 and 1; got {penetrance!r}"
        )
    return value


def _gamete_alt_probability(genotype: ParentGenotype) -> Fraction:
    if genotype == ParentGenotype.HOM_REF:
        return Fraction(0)
    if genotype == ParentGenotype.HET:
        return Fraction(1, 2)
    if genotype == ParentGenotype.HOM_ALT:
        return Fraction(1)
    if genotype == ParentGenotype.HEMI_REF:
        return Fraction(0)
    if genotype == ParentGenotype.HEMI_ALT:
        return Fraction(1)
    raise ValueError(f"Cannot determine gamete probability for {genotype!r}")


def _combine_gametes(
    maternal_alt: Fraction,
    paternal_alt: Fraction,
) -> Dict[str, Fraction]:
    return {
        "hom_ref": (1 - maternal_alt) * (1 - paternal_alt),
        "het": (
            maternal_alt * (1 - paternal_alt)
            + (1 - maternal_alt) * paternal_alt
        ),
        "hom_alt": maternal_alt * paternal_alt,
    }


def _fraction_map_to_float(
    values: Dict[str, Fraction],
) -> Dict[str, float]:
    return {key: float(value) for key, value in values.items()}


def _format_fraction_map(values: Dict[str, Fraction]) -> str:
    return ", ".join(f"{key}={value}" for key, value in values.items())


def _base_assumptions(mode: InheritanceMode) -> List[str]:
    assumptions = [
        "Complete penetrance assumed for genotype-based affected probability",
        "De novo mutation not modeled",
    ]
    if mode in _X_LINKED_MODES:
        assumptions.append("Offspring sex assumed 50:50")
    if mode == InheritanceMode.AUTOSOMAL_DOMINANT:
        assumptions.append("Homozygous dominant genotype may be clinically more severe")
    return assumptions


def calculate_offspring_risk(
    mode: InheritanceMode,
    mother: ParentGenotype,
    father: ParentGenotype,
    penetrance: float | None = None,
) -> OffspringRiskCalculation:
    """
    Calculate genotype-based offspring probabilities using gamete transmission.

    For autosomal models, ``mother`` and ``father`` roles are interchangeable
    because both parents contribute one autosomal allele.

    For X-linked models, ``mother`` must be a female X genotype (HOM_REF, HET,
    HOM_ALT) and ``father`` must be a male X genotype (HEMI_REF, HEMI_ALT).
    Overall probabilities assume a 50:50 offspring sex ratio.

    For mitochondrial inheritance, only the mother's variant status determines
    transmission. Clinical probabilities are not calculated because
    heteroplasmy is not modeled.

    If the mode, parental genotypes, or genotype/role combination is
    insufficient or invalid, a not-calculable result with a reason is returned.
    No population priors or guessed distributions are substituted.
    """

    penetrance_fraction = _normalize_penetrance(penetrance)

    if mode == InheritanceMode.UNKNOWN:
        return _not_calculable(
            mode,
            "Inheritance mode is unknown; offspring risk cannot be calculated "
            "without a defined inheritance model.",
        )

    if mother == ParentGenotype.UNKNOWN or father == ParentGenotype.UNKNOWN:
        unknown_roles = []
        if mother == ParentGenotype.UNKNOWN:
            unknown_roles.append("mother")
        if father == ParentGenotype.UNKNOWN:
            unknown_roles.append("father")
        roles_text = " and ".join(unknown_roles)
        return _not_calculable(
            mode,
            f"Parent genotype is unknown for the {roles_text}; offspring "
            "probabilities cannot be calculated without parental genotype "
            "information.",
        )

    # ------------------------------------------------------------------
    # Mitochondrial inheritance
    # ------------------------------------------------------------------
    if mode == InheritanceMode.MITOCHONDRIAL:
        if (
            mother not in _MITOCHONDRIAL_GENOTYPES
            or father not in _MITOCHONDRIAL_GENOTYPES
        ):
            return _not_calculable(
                mode,
                "Invalid parental genotype for mitochondrial inheritance: "
                f"mother={mother.value}, father={father.value}. Mitochondrial "
                "genotypes must be HOM_REF, HET, or HOM_ALT.",
            )

        mother_has_variant = mother in {
            ParentGenotype.HET,
            ParentGenotype.HOM_ALT,
        }
        transmission = Fraction(1) if mother_has_variant else Fraction(0)

        reason = (
            "Mitochondrial transmission is determined by the maternal "
            "genotype; genotype-based and clinical affected probabilities are "
            "not modeled because clinical expression depends on heteroplasmy, "
            "which is not modeled."
        )
        assumptions = [
            "Mitochondrial inheritance is maternal; the father does not "
            "transmit mitochondrial DNA",
            "Clinical expression depends on heteroplasmy level and tissue "
            "distribution, which are not modeled",
            "De novo mutation not modeled",
        ]
        trace = [
            f"Inheritance mode: {mode.value}",
            f"Maternal genotype: {mother.value}; mitochondrial variant "
            f"{'present' if mother_has_variant else 'absent'}",
            f"Paternal genotype: {father.value}; paternal mitochondrial DNA "
            "is not transmitted to offspring",
            f"Offspring transmission probability = {transmission}",
        ]
        return OffspringRiskCalculation(
            mode=mode,
            calculable=True,
            reason=reason,
            genotype_probabilities={},
            by_offspring_sex={},
            affected_probability=None,
            carrier_probability=None,
            unaffected_probability=None,
            clinical_affected_probability=None,
            transmission_probability=float(transmission),
            assumptions=assumptions,
            trace=trace,
        )

    # ------------------------------------------------------------------
    # Autosomal inheritance
    # ------------------------------------------------------------------
    if mode in _AUTOSOMAL_MODES:
        if (
            mother not in _AUTOSOMAL_GENOTYPES
            or father not in _AUTOSOMAL_GENOTYPES
        ):
            return _not_calculable(
                mode,
                f"Invalid parental genotype for {mode.value}: "
                f"mother={mother.value}, father={father.value}. Autosomal "
                "models require HOM_REF, HET, or HOM_ALT.",
            )

        maternal_alt = _gamete_alt_probability(mother)
        paternal_alt = _gamete_alt_probability(father)
        overall_fractions = _combine_gametes(maternal_alt, paternal_alt)

        overall_floats = _fraction_map_to_float(overall_fractions)
        by_offspring_sex = {
            "male": dict(overall_floats),
            "female": dict(overall_floats),
        }

        if mode == InheritanceMode.AUTOSOMAL_RECESSIVE:
            affected_fraction = overall_fractions["hom_alt"]
            carrier_fraction = overall_fractions["het"]
            unaffected_fraction = overall_fractions["hom_ref"]
        else:
            affected_fraction = (
                overall_fractions["hom_alt"] + overall_fractions["het"]
            )
            carrier_fraction = Fraction(0)
            unaffected_fraction = overall_fractions["hom_ref"]

        trace = [
            f"Inheritance mode: {mode.value}",
            f"Maternal genotype: {mother.value}; probability of transmitting "
            f"the alternate allele = {maternal_alt}",
            f"Paternal genotype: {father.value}; probability of transmitting "
            f"the alternate allele = {paternal_alt}",
            "Offspring genotype probabilities from gamete combination: "
            f"{_format_fraction_map(overall_fractions)}",
        ]

    # ------------------------------------------------------------------
    # X-linked inheritance
    # ------------------------------------------------------------------
    elif mode in _X_LINKED_MODES:
        if mother not in _AUTOSOMAL_GENOTYPES:
            return _not_calculable(
                mode,
                f"Invalid maternal genotype for {mode.value}: "
                f"mother={mother.value}. X-linked models require a female "
                "genotype HOM_REF, HET, or HOM_ALT for the mother.",
            )
        if father not in _MALE_X_GENOTYPES:
            return _not_calculable(
                mode,
                f"Invalid paternal genotype for {mode.value}: "
                f"father={father.value}. X-linked models require a male "
                "genotype HEMI_REF or HEMI_ALT for the father.",
            )

        maternal_alt = _gamete_alt_probability(mother)
        paternal_alt = _gamete_alt_probability(father)

        female_fractions = _combine_gametes(maternal_alt, paternal_alt)
        male_fractions = {
            "hemi_ref": 1 - maternal_alt,
            "hemi_alt": maternal_alt,
        }

        overall_fractions = {
            "hom_ref": Fraction(1, 2) * female_fractions["hom_ref"],
            "het": Fraction(1, 2) * female_fractions["het"],
            "hom_alt": Fraction(1, 2) * female_fractions["hom_alt"],
            "hemi_ref": Fraction(1, 2) * male_fractions["hemi_ref"],
            "hemi_alt": Fraction(1, 2) * male_fractions["hemi_alt"],
        }

        overall_floats = _fraction_map_to_float(overall_fractions)
        by_offspring_sex = {
            "male": _fraction_map_to_float(male_fractions),
            "female": _fraction_map_to_float(female_fractions),
        }

        if mode == InheritanceMode.X_LINKED_RECESSIVE:
            affected_fraction = (
                overall_fractions["hom_alt"]
                + overall_fractions["hemi_alt"]
            )
            carrier_fraction = overall_fractions["het"]
            unaffected_fraction = (
                overall_fractions["hom_ref"]
                + overall_fractions["hemi_ref"]
            )
        else:
            affected_fraction = (
                overall_fractions["het"]
                + overall_fractions["hom_alt"]
                + overall_fractions["hemi_alt"]
            )
            carrier_fraction = Fraction(0)
            unaffected_fraction = (
                overall_fractions["hom_ref"]
                + overall_fractions["hemi_ref"]
            )

        trace = [
            f"Inheritance mode: {mode.value}",
            f"Maternal genotype: {mother.value}; probability of transmitting "
            f"the alternate X = {maternal_alt}",
            f"Paternal genotype: {father.value}; probability of transmitting "
            f"the alternate X to daughters = {paternal_alt}",
            "Female offspring genotype probabilities: "
            f"{_format_fraction_map(female_fractions)}",
            "Male offspring genotype probabilities: "
            f"{_format_fraction_map(male_fractions)}",
            "Overall offspring probabilities assume a 50:50 sex ratio: "
            f"{_format_fraction_map(overall_fractions)}",
        ]

    else:
        return _not_calculable(
            mode,
            f"Unsupported inheritance mode: {mode!r}.",
        )

    clinical_affected_probability: Optional[float] = None
    if penetrance_fraction is not None:
        clinical_affected_probability = float(
            affected_fraction * penetrance_fraction
        )

    return OffspringRiskCalculation(
        mode=mode,
        calculable=True,
        reason=None,
        genotype_probabilities=overall_floats,
        by_offspring_sex=by_offspring_sex,
        affected_probability=float(affected_fraction),
        carrier_probability=float(carrier_fraction),
        unaffected_probability=float(unaffected_fraction),
        clinical_affected_probability=clinical_affected_probability,
        transmission_probability=None,
        assumptions=_base_assumptions(mode),
        trace=trace,
    )


# ---------------------------------------------------------------------------
# Deprecated Punnett square wrapper
# ---------------------------------------------------------------------------

def punnett_square(
    parent1_status: CarrierStatus,
    parent2_status: CarrierStatus,
    mode: InheritanceMode = InheritanceMode.AUTOSOMAL_RECESSIVE,
) -> Dict[str, float]:
    """
    Deprecated autosomal-recessive wrapper around calculate_offspring_risk().

    Only autosomal-recessive inheritance is supported. Known CarrierStatus
    values are mapped to ParentGenotype values; UNKNOWN parental status raises
    ValueError instead of guessing a distribution. Any non-autosomal-recessive
    mode raises NotImplementedError; use calculate_offspring_risk() instead.
    """

    if mode != InheritanceMode.AUTOSOMAL_RECESSIVE:
        raise NotImplementedError(
            "punnett_square only supports autosomal_recessive inheritance; "
            "use calculate_offspring_risk() for other inheritance modes."
        )

    status_to_genotype = {
        CarrierStatus.CARRIER: ParentGenotype.HET,
        CarrierStatus.AFFECTED: ParentGenotype.HOM_ALT,
        CarrierStatus.UNAFFECTED: ParentGenotype.HOM_REF,
    }

    if (
        parent1_status not in status_to_genotype
        or parent2_status not in status_to_genotype
    ):
        raise ValueError(
            "punnett_square cannot calculate probabilities for UNKNOWN or "
            "unsupported parental status; provide known CarrierStatus values."
        )

    result = calculate_offspring_risk(
        InheritanceMode.AUTOSOMAL_RECESSIVE,
        mother=status_to_genotype[parent1_status],
        father=status_to_genotype[parent2_status],
    )

    if (
        not result.calculable
        or result.affected_probability is None
        or result.carrier_probability is None
        or result.unaffected_probability is None
    ):
        raise ValueError(
            result.reason or "Offspring risk is not calculable."
        )

    return {
        "affected": result.affected_probability,
        "carrier": result.carrier_probability,
        "unaffected": result.unaffected_probability,
    }


# ---------------------------------------------------------------------------
# Inheritance Pattern Detector
# ---------------------------------------------------------------------------

def detect_inheritance_pattern(
    members: List[PedigreeNode],
) -> Dict[str, object]:
    """
    Rule-based inheritance pattern detector, using disqualifying evidence
    rather than loose pattern-matching.

    Approach: for each affected member whose parent's health status is known,
    classify that parent-child relationship as evidence FOR or AGAINST each
    candidate pattern. A pattern is disqualified if there is direct evidence
    against it (e.g. an affected father passing to an affected son rules out
    X-linked recessive; an affected child of two unaffected parents rules out
    clean autosomal dominant). Remaining candidates are then scored by amount
    of supporting evidence, and confidence is downgraded when evidence is
    sparse or tied between competing patterns.
    """
    if not members:
        return _pattern_result(InheritanceMode.UNKNOWN.value, "low",
                                "No pedigree data provided.", 0, 0)

    id_map = {m.member_id: m for m in members}
    affected = [m for m in members if m.health_status == "Affected"]
    unaffected = [m for m in members if m.health_status == "Unaffected"]
    n_affected, n_unaffected = len(affected), len(unaffected)

    if n_affected == 0:
        return _pattern_result(InheritanceMode.UNKNOWN.value, "low",
                                "No affected members found in pedigree.",
                                0, n_unaffected)

    dominant_supporting = dominant_against = 0
    recessive_supporting = 0
    xlinked_supporting = 0
    male_to_male_transmission = False  # disqualifies X-linked recessive

    for m in members:
        if m.parent_id is None or m.parent_id not in id_map:
            continue
        parent = id_map[m.parent_id]
        if parent.health_status not in ("Affected", "Unaffected"):
            continue  # parent status unknown -> not informative

        if m.health_status == "Affected":
            if parent.health_status == "Affected":
                dominant_supporting += 1
                if parent.sex == "M" and m.sex == "M":
                    male_to_male_transmission = True
            else:  # parent unaffected, child affected -> generation skip
                dominant_against += 1
                recessive_supporting += 1
                if m.sex == "M" and parent.sex == "F":
                    xlinked_supporting += 1

    dominant_disqualified = dominant_against > 0
    xlinked_disqualified = male_to_male_transmission

    affected_males = [m for m in affected if m.sex == "M"]
    affected_females = [m for m in affected if m.sex == "F"]
    only_males_affected = bool(affected_males) and not affected_females

    candidates = []

    if not dominant_disqualified and dominant_supporting > 0:
        conf = "high" if dominant_supporting >= 2 else "moderate"
        candidates.append((
            InheritanceMode.AUTOSOMAL_DOMINANT.value, conf, dominant_supporting,
            f"{dominant_supporting} affected member(s) have an affected parent "
            "with no observed generation-skipping, consistent with autosomal "
            "dominant inheritance."
        ))

    if not xlinked_disqualified and only_males_affected and xlinked_supporting > 0:
        conf = "high" if xlinked_supporting >= 2 else "moderate"
        candidates.append((
            InheritanceMode.X_LINKED_RECESSIVE.value, conf, xlinked_supporting,
            "Only male members are affected, transmitted through unaffected "
            f"(likely carrier) mothers, with no father-to-son transmission "
            f"observed ({xlinked_supporting} informative case(s)) -- consistent "
            "with X-linked recessive inheritance."
        ))

    if recessive_supporting > 0:
        conf = "high" if recessive_supporting >= 2 else "moderate"
        candidates.append((
            InheritanceMode.AUTOSOMAL_RECESSIVE.value, conf, recessive_supporting,
            f"{recessive_supporting} affected member(s) born to two unaffected "
            "(carrier) parents, consistent with autosomal recessive inheritance."
        ))

    if not candidates:
        return _pattern_result(
            InheritanceMode.UNKNOWN.value, "low",
            "Insufficient or ambiguous pedigree data (parents' status unknown "
            "or too few informative relationships) to determine inheritance "
            "pattern confidently. Consider adding more family members or "
            "health status information.",
            n_affected, n_unaffected,
        )

    candidates.sort(key=lambda c: c[2], reverse=True)
    pattern, confidence, top_score, rationale = candidates[0]

    if len(candidates) > 1 and candidates[1][2] == top_score:
        confidence = "low"
        rationale += (" (Note: evidence is ambiguous between multiple "
                       "patterns; treat with caution.)")

    return _pattern_result(pattern, confidence, rationale, n_affected, n_unaffected)


def _pattern_result(pattern: str, confidence: str, rationale: str,
                     affected_count: int, unaffected_count: int) -> Dict[str, object]:
    return {
        "pattern": pattern,
        "confidence": confidence,
        "rationale": rationale,
        "affected_count": affected_count,
        "unaffected_count": unaffected_count,
    }


# ---------------------------------------------------------------------------
# Helper — convert DB model list to PedigreeNode list
# ---------------------------------------------------------------------------

def family_history_to_pedigree(members: list) -> List[PedigreeNode]:
    """
    Converts a list of FamilyHistory ORM objects to PedigreeNode dataclasses
    so the engine stays decoupled from SQLAlchemy models.
    """
    return [
        PedigreeNode(
            member_id=m.id,
            sex=m.sex or "Unknown",
            health_status=m.health_status or "Unknown",
            carrier_status=m.carrier_status or {},
            parent_id=m.parent_id,
            relationship_label=m.relationship_label,
            diagnosed_conditions=m.diagnosed_conditions or [],
        )
        for m in members
    ]
