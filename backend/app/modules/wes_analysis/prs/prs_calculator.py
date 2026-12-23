from typing import Dict, List, Optional, Tuple

from .dosage import parse_genotype


def resolve_match_dosage(
    match: Dict,
) -> Tuple[Optional[int], Optional[str]]:
    """
    Resolve the effect-allele dosage for a match.

    Returns (dosage, exclusion). dosage is None when the variant does
    not contribute to the PRS. exclusion explains why: one of
    AMBIGUOUS, UNSUPPORTED, NON_AUTOSOMAL, MULTIALLELIC_REF_EFFECT,
    MISSING, INVALID, or NOT_SCORED.
    """

    if match.get("status") != "MATCHED":
        return None, "NOT_SCORED"

    alignment_status = match.get("alignment_status")

    if alignment_status == "AMBIGUOUS":
        return None, "AMBIGUOUS"

    if alignment_status == "UNSUPPORTED":
        return None, "UNSUPPORTED"

    if alignment_status == "NON_AUTOSOMAL":
        return None, "NON_AUTOSOMAL"

    if alignment_status == "MULTIALLELIC_REF_EFFECT":
        return None, "MULTIALLELIC_REF_EFFECT"

    if alignment_status not in {"ALIGNED", "REVERSED"}:
        return None, "NOT_SCORED"

    vcf_variant = match["vcf_variant"]
    genotype = vcf_variant["genotype"]

    if alignment_status == "REVERSED":

        alt_dosage, genotype_status = parse_genotype(
            genotype,
            effect_allele_index=1,
        )

        if alt_dosage is None:
            return None, genotype_status

        return 2 - alt_dosage, None

    allele_index = match.get("effect_allele_index")

    if allele_index is None:
        allele_index = 1

    dosage, genotype_status = parse_genotype(
        genotype,
        effect_allele_index=allele_index,
    )

    if dosage is None:
        return None, genotype_status

    return dosage, None


def calculate_prs(matches: List[Dict]) -> Dict:
    """
    Calculate:

        PRS = sum(dosage * beta)

    Only MATCHED variants with a valid alignment and genotype are
    included. REVERSED variants use dosage = 2 - ALT_dosage.
    Excluded variants are counted for transparency.
    """

    contributions = []
    total_score = 0.0

    excluded_ambiguous = 0
    excluded_missing_gt = 0
    excluded_unsupported = 0
    excluded_non_autosomal = 0
    excluded_invalid_gt = 0
    excluded_multiallelic_ref_effect = 0
    scored_multiallelic = 0

    for match in matches:

        if match.get("status") != "MATCHED":
            continue

        alignment_status = match.get("alignment_status")

        if alignment_status == "AMBIGUOUS":
            excluded_ambiguous += 1
            continue

        if alignment_status == "UNSUPPORTED":
            excluded_unsupported += 1
            continue

        if alignment_status == "NON_AUTOSOMAL":
            excluded_non_autosomal += 1
            continue

        if alignment_status == "MULTIALLELIC_REF_EFFECT":
            excluded_multiallelic_ref_effect += 1
            continue

        if alignment_status not in {"ALIGNED", "REVERSED"}:
            continue

        dosage, exclusion = resolve_match_dosage(match)

        if dosage is None:

            if exclusion == "MISSING":
                excluded_missing_gt += 1

            elif exclusion == "INVALID":
                excluded_invalid_gt += 1

            continue

        if match.get("is_multiallelic"):
            scored_multiallelic += 1

        beta = match["beta"]

        contribution = dosage * beta

        total_score += contribution

        contributions.append({
            "chrom": match["chrom"],
            "pos": match["pos"],
            "genotype": match["vcf_variant"]["genotype"],
            "dosage": dosage,
            "effect_allele": match["effect_allele"],
            "beta": beta,
            "contribution": contribution,
        })

    return {
        "prs": total_score,
        "contributions": contributions,
        "excluded_ambiguous": excluded_ambiguous,
        "excluded_missing_gt": excluded_missing_gt,
        "excluded_unsupported": excluded_unsupported,
        "excluded_non_autosomal": excluded_non_autosomal,
        "excluded_invalid_gt": excluded_invalid_gt,
        "scored_multiallelic": scored_multiallelic,
        "excluded_multiallelic_ref_effect": (
            excluded_multiallelic_ref_effect
        ),
    }
