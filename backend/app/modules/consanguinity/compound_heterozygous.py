from __future__ import annotations

from typing import List

from .schemas import GeneticVariant
from .variant_comparator import variant_key


def find_same_gene_different_variants(
    parent1_variants: List[GeneticVariant],
    parent2_variants: List[GeneticVariant],
) -> List[tuple[GeneticVariant, GeneticVariant]]:
    """
    Find candidate same-gene/different-variant pairs.

    A candidate is identified when:
      - both variants have the same known gene
      - the variants are different genomic variants

    This function only identifies candidates for possible
    compound heterozygosity. It does not establish phase
    or calculate offspring risk.
    """

    candidates: List[
        tuple[GeneticVariant, GeneticVariant]
    ] = []

    for parent1_variant in parent1_variants:

        if (
            not parent1_variant.gene
            or parent1_variant.gene == "UNKNOWN"
        ):
            continue

        for parent2_variant in parent2_variants:

            if (
                not parent2_variant.gene
                or parent2_variant.gene == "UNKNOWN"
            ):
                continue

            # Same gene
            if parent1_variant.gene != parent2_variant.gene:
                continue

            # Same exact variant (normalized) is handled separately
            if variant_key(parent1_variant) == variant_key(parent2_variant):
                continue

            candidates.append(
                (
                    parent1_variant,
                    parent2_variant,
                )
            )

    return candidates