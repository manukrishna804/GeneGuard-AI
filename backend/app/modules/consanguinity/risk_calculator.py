from __future__ import annotations

import logging
from typing import List

from .genetics_engine import (
    InheritanceMode,
    ParentGenotype,
    Sex,
    calculate_offspring_risk,
)
from .inheritance import get_inheritance_mode
from .risk_interpreter import interpret_variant_risk
from .schemas import GeneticVariant, ParentSex, VariantRiskResult
from .status_mapper import genotype_label, zygosity_to_genotype
from .variant_comparator import variant_key

logger = logging.getLogger(__name__)


def _to_engine_sex(sex: ParentSex | None) -> Sex:
    if sex == ParentSex.MALE:
        return Sex.MALE
    if sex == ParentSex.FEMALE:
        return Sex.FEMALE
    return Sex.UNKNOWN


def calculate_shared_variant_risks(
    parent1_variants: List[GeneticVariant],
    parent2_variants: List[GeneticVariant],
    mode: InheritanceMode | None = None,
    parent1_sex: ParentSex = ParentSex.UNKNOWN,
    parent2_sex: ParentSex = ParentSex.UNKNOWN,
    penetrance: float | None = None,
) -> List[VariantRiskResult]:
    """
    Calculate preliminary offspring risk distributions for variants
    shared by both parents.

    If an inheritance mode is explicitly supplied, it is used for
    all variants.

    Otherwise, the inheritance mode is determined from the condition
    associated with each variant.

    Parent sexes are required to resolve maternal/paternal roles for
    X-linked and mitochondrial inheritance; autosomal roles are
    interchangeable. Variants whose risk is not calculable, or whose
    inheritance model does not provide an affected probability (e.g.
    mitochondrial), are skipped and logged.
    """

    engine_sex_p1 = _to_engine_sex(parent1_sex)
    engine_sex_p2 = _to_engine_sex(parent2_sex)

    parent2_by_key = {
        variant_key(variant): variant
        for variant in parent2_variants
    }

    risks: List[VariantRiskResult] = []

    for parent1_variant in parent1_variants:

        key = variant_key(parent1_variant)

        # ---------------------------------------------------------
        # Check whether the same variant is present in parent 2
        # ---------------------------------------------------------

        if key not in parent2_by_key:
            continue

        parent2_variant = parent2_by_key[key]

        # ---------------------------------------------------------
        # Determine inheritance mode
        # ---------------------------------------------------------

        if mode is not None:
            calculation_mode = mode
        else:
            calculation_mode = get_inheritance_mode(
                parent1_variant.condition
            )

        # ---------------------------------------------------------
        # Do not calculate unsupported/unknown inheritance
        # ---------------------------------------------------------

        if calculation_mode == InheritanceMode.UNKNOWN:
            logger.info(
                "Skipping risk calculation for gene=%s condition=%s: "
                "inheritance mode is unknown",
                parent1_variant.gene,
                parent1_variant.condition,
            )
            continue

        # ---------------------------------------------------------
        # Resolve parental roles and convert zygosity to genotypes
        # ---------------------------------------------------------

        if calculation_mode in {
            InheritanceMode.X_LINKED_RECESSIVE,
            InheritanceMode.X_LINKED_DOMINANT,
            InheritanceMode.MITOCHONDRIAL,
        }:
            if (
                engine_sex_p1 == Sex.FEMALE
                and engine_sex_p2 == Sex.MALE
            ):
                mother_variant = parent1_variant
                father_variant = parent2_variant
                mother_sex = Sex.FEMALE
                father_sex = Sex.MALE
                parent1_is_mother = True
            elif (
                engine_sex_p1 == Sex.MALE
                and engine_sex_p2 == Sex.FEMALE
            ):
                mother_variant = parent2_variant
                father_variant = parent1_variant
                mother_sex = Sex.FEMALE
                father_sex = Sex.MALE
                parent1_is_mother = False
            else:
                logger.info(
                    "Skipping risk calculation for gene=%s condition=%s: "
                    "%s calculation requires one female and one male parent; "
                    "got parent1_sex=%s, parent2_sex=%s",
                    parent1_variant.gene,
                    parent1_variant.condition,
                    calculation_mode.value,
                    engine_sex_p1.value,
                    engine_sex_p2.value,
                )
                continue

            mother_genotype = zygosity_to_genotype(
                mother_variant.zygosity,
                calculation_mode,
                mother_sex,
            )
            father_genotype = zygosity_to_genotype(
                father_variant.zygosity,
                calculation_mode,
                father_sex,
            )

            if parent1_is_mother:
                parent1_genotype = mother_genotype
                parent2_genotype = father_genotype
            else:
                parent1_genotype = father_genotype
                parent2_genotype = mother_genotype
        else:
            parent1_genotype = zygosity_to_genotype(
                parent1_variant.zygosity,
                calculation_mode,
                engine_sex_p1,
            )
            parent2_genotype = zygosity_to_genotype(
                parent2_variant.zygosity,
                calculation_mode,
                engine_sex_p2,
            )
            mother_genotype = parent1_genotype
            father_genotype = parent2_genotype

        # ---------------------------------------------------------
        # Calculate offspring probabilities
        # ---------------------------------------------------------

        calculation = calculate_offspring_risk(
            calculation_mode,
            mother_genotype,
            father_genotype,
            penetrance=penetrance,
        )

        if (
            not calculation.calculable
            or calculation.affected_probability is None
            or calculation.carrier_probability is None
            or calculation.unaffected_probability is None
        ):
            reason = (
                calculation.reason
                or "affected probability is not available for this "
                "inheritance model"
            )
            logger.info(
                "Skipping risk calculation for gene=%s condition=%s: %s",
                parent1_variant.gene,
                parent1_variant.condition,
                reason,
            )
            continue

        # ---------------------------------------------------------
        # Create enriched risk result
        # ---------------------------------------------------------

        risk_result = VariantRiskResult(
            chromosome=parent1_variant.chromosome,
            position=parent1_variant.position,
            reference=parent1_variant.reference,
            alternate=parent1_variant.alternate,

            # Variant annotation
            gene=parent1_variant.gene,
            variant_name=parent1_variant.variant_name,
            condition=parent1_variant.condition,
            inheritance=(
                calculation_mode.value
                if hasattr(calculation_mode, "value")
                else str(calculation_mode)
            ),
            classification=parent1_variant.classification,
            evidence_sources=parent1_variant.evidence_sources,

            # Parent status
            parent1_status=genotype_label(
                parent1_genotype,
                calculation_mode,
            ),
            parent2_status=genotype_label(
                parent2_genotype,
                calculation_mode,
            ),

            # Offspring probability
            affected_probability=calculation.affected_probability,
            carrier_probability=calculation.carrier_probability,
            unaffected_probability=calculation.unaffected_probability,
        )

        risk_result.explanation = interpret_variant_risk(
            risk_result
        )

        risks.append(risk_result)

    return risks
