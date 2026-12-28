from typing import Dict, List, Optional

from .prs_calculator import resolve_match_dosage


def calculate_prs_qc(
    matches: List[Dict],
    total_model_variants: int,
    model_truncated: bool = False,
    published_variant_count: Optional[int] = None,
) -> Dict:

    n_total = total_model_variants

    n_matched = 0
    n_scored = 0
    unmapped_variants = 0
    total_abs_weight = 0.0
    scored_abs_weight = 0.0

    for match in matches:

        beta = float(match.get("beta") or 0.0)
        total_abs_weight += abs(beta)

        if match.get("status") == "UNMAPPED":
            unmapped_variants += 1

        if match.get("status") != "MATCHED":
            continue

        n_matched += 1

        dosage, _ = resolve_match_dosage(match)

        if dosage is None:
            continue

        n_scored += 1
        scored_abs_weight += abs(beta)

    missing = n_total - n_matched

    coverage = (
        n_scored / n_total
        if n_total
        else 0.0
    )

    alignment_rate = (
        n_scored / n_matched
        if n_matched
        else 0.0
    )

    weight_fraction = (
        scored_abs_weight / total_abs_weight
        if total_abs_weight
        else 0.0
    )

    if n_scored == 0:
        status = "INSUFFICIENT_COVERAGE"

    elif coverage < 0.80:
        status = "PARTIAL_COVERAGE"

    else:
        status = "CALCULATED"

    return {
        "total_model_variants": n_total,
        "matched_variants": n_matched,
        "aligned_variants": n_scored,
        "missing_variants": missing,
        "coverage": coverage,
        "alignment_rate": alignment_rate,
        "n_total": n_total,
        "n_matched": n_matched,
        "n_scored": n_scored,
        "unmapped_variants": unmapped_variants,
        "weight_fraction": weight_fraction,
        "model_truncated": bool(model_truncated),
        "published_variant_count": published_variant_count,
        "status": status,
    }
