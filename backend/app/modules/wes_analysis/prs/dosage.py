from typing import Optional, Tuple


def parse_genotype(
    genotype: Optional[str],
    effect_allele_index: int = 1,
) -> Tuple[Optional[int], Optional[str]]:
    """
    Parse a diploid VCF genotype into effect-allele dosage.

    Returns (dosage, exclusion):
    - dosage is an int when valid, otherwise None.
    - exclusion is "MISSING" for ./. style genotypes, "INVALID" for
      haploid/unparseable genotypes, or None when valid.
    """

    if genotype is None:
        return None, "MISSING"

    genotype = str(genotype).strip()

    if not genotype or genotype in {".", "./.", ".|."}:
        return None, "MISSING"

    if "/" in genotype:
        separator = "/"
    elif "|" in genotype:
        separator = "|"
    else:
        return None, "INVALID"

    alleles = genotype.split(separator)

    if len(alleles) != 2:
        return None, "INVALID"

    cleaned = [allele.strip() for allele in alleles]

    if any(allele == "." for allele in cleaned):
        if all(
            allele == "." or allele.isdigit()
            for allele in cleaned
        ):
            return None, "MISSING"

        return None, "INVALID"

    if any(not allele.isdigit() for allele in cleaned):
        return None, "INVALID"

    dosage = sum(
        1
        for allele in cleaned
        if int(allele) == effect_allele_index
    )

    return dosage, None


def genotype_to_dosage(
    genotype: Optional[str],
    effect_allele_index: int = 1,
) -> Optional[int]:
    """
    Convert a diploid VCF genotype to effect-allele dosage.

    0/0 -> 0
    0/1 -> 1
    1/0 -> 1
    1/1 -> 2

    Multi-allelic genotypes are supported by passing the matching
    ALT index (for example 2 for ALT="A,G").

    Missing or unsupported genotypes return None instead of raising.
    """

    dosage, _ = parse_genotype(
        genotype,
        effect_allele_index,
    )

    return dosage


if __name__ == "__main__":

    test_genotypes = [
        "0/0",
        "0/1",
        "1/0",
        "1/1",
    ]

    print("\nGenotype dosage:")

    for genotype in test_genotypes:

        dosage = genotype_to_dosage(
            genotype
        )

        print(
            f"{genotype} -> {dosage}"
        )