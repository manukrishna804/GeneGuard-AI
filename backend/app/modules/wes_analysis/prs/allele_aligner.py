from typing import Dict, List, Optional

from .variant_matcher import normalize_chromosome


_ACGT = {"A", "C", "G", "T"}
_AUTOSOMES = {str(chrom) for chrom in range(1, 23)}
_STRAND_AMBIGUOUS_PAIRS = {
    frozenset({"A", "T"}),
    frozenset({"C", "G"}),
}
_COMPLEMENT = {
    "A": "T",
    "T": "A",
    "C": "G",
    "G": "C",
}


def _is_strand_ambiguous(
    effect: str,
    other: str,
) -> bool:
    if effect not in _ACGT or other not in _ACGT:
        return False

    return (
        effect != other
        and frozenset({effect, other}) in _STRAND_AMBIGUOUS_PAIRS
    )


def _align_result(
    match: Dict,
    alignment_status: str,
    effect_allele_index: Optional[int] = None,
    is_multiallelic: bool = False,
) -> Dict:
    return {
        **match,
        "alignment_status": alignment_status,
        "effect_allele_index": effect_allele_index,
        "is_multiallelic": is_multiallelic,
    }


def align_effect_allele(match: Dict) -> Dict:
    """
    Align the PGS effect allele to the patient VCF alleles.

    Returns an alignment_status and the VCF allele index of the
    effect allele (0 = REF, 1.. = ALT index).

    Rules:
    - Non-ACGT effect or provided other alleles (for example I/D indels)
      -> UNSUPPORTED.
    - A/T or C/G pairs -> AMBIGUOUS (strand cannot be inferred safely).
    - Biallelic ALT == effect -> ALIGNED (index 1).
    - Biallelic REF == effect -> REVERSED (index 0).
    - Multi-allelic ALT list -> find effect among ALTs; if absent,
      ALLELE_MISMATCH.
    """

    vcf_variant = match.get("vcf_variant")

    if not vcf_variant:
        return _align_result(
            match,
            "NOT_FOUND",
        )

    chrom = normalize_chromosome(
        match.get("chrom")
        or vcf_variant.get("chrom", "")
    )

    if chrom not in _AUTOSOMES:
        return _align_result(
            match,
            "NON_AUTOSOMAL",
        )

    ref = str(
        vcf_variant.get("ref", "")
    ).upper()

    alt = str(
        vcf_variant.get("alt", "")
    ).upper()

    effect = str(
        match.get("effect_allele", "")
    ).upper()

    other = str(
        match.get("other_allele", "")
    ).upper()

    if effect not in _ACGT or (other and other not in _ACGT):
        return _align_result(
            match,
            "UNSUPPORTED",
        )

    alt_alleles: List[str] = [
        allele.strip()
        for allele in alt.split(",")
        if allele.strip()
    ]

    # --------------------------------------------------
    # Strand-ambiguous SNPs are excluded, never guessed.
    #
    # Use the PGS other_allele when provided. For biallelic
    # rsID-only models, infer the counterpart from REF/ALT.
    # For multi-allelic sites with no model other_allele, check
    # whether the complement of the effect allele is present in
    # REF or any ALT before matching by explicit index below.
    # --------------------------------------------------

    candidate_partners = []

    if other:
        candidate_partners.append(other)
    elif len(alt_alleles) <= 1:
        candidate_partners.extend(
            allele
            for allele in [ref, *alt_alleles]
            if allele and allele != effect
        )
    elif effect in _COMPLEMENT:
        complement = _COMPLEMENT[effect]
        if ref == complement or complement in alt_alleles:
            return _align_result(
                match,
                "AMBIGUOUS",
            )

    if any(
        _is_strand_ambiguous(effect, partner)
        for partner in candidate_partners
    ):
        return _align_result(
            match,
            "AMBIGUOUS",
        )

    if not alt_alleles:
        return _align_result(
            match,
            "ALLELE_MISMATCH",
        )

    # --------------------------------------------------
    # Multi-allelic VCF site
    # --------------------------------------------------

    if len(alt_alleles) > 1:

        if effect in alt_alleles:
            return _align_result(
                match,
                "ALIGNED",
                alt_alleles.index(effect) + 1,
                is_multiallelic=True,
            )

        if effect == ref:
            return _align_result(
                match,
                "MULTIALLELIC_REF_EFFECT",
                is_multiallelic=True,
            )

        return _align_result(
            match,
            "ALLELE_MISMATCH",
            is_multiallelic=True,
        )

    # --------------------------------------------------
    # Biallelic VCF site
    # --------------------------------------------------

    alt = alt_alleles[0]

    if other:

        if ref == other and alt == effect:
            return _align_result(
                match,
                "ALIGNED",
                1,
            )

        if ref == effect and alt == other:
            return _align_result(
                match,
                "REVERSED",
                0,
            )

        return _align_result(
            match,
            "ALLELE_MISMATCH",
        )

    if alt == effect:
        return _align_result(
            match,
            "ALIGNED",
            1,
        )

    if ref == effect:
        return _align_result(
            match,
            "REVERSED",
            0,
        )

    return _align_result(
        match,
        "ALLELE_MISMATCH",
    )