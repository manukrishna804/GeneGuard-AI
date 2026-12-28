from typing import Dict, List, Optional
import json
from pathlib import Path

from .prs_score import (
    SCORE_100_NO_VALID_REFERENCE_MESSAGE,
    SCORE_100_STATUS_NO_VALID_REFERENCE,
    prs_to_score_100,
    resolve_reference_distribution,
)
from .vcf_parser import (
    detect_vcf_build,
    normalize_genome_build,
    parse_vcf,
)
from .model_cache import get_prs_model
from .model_registry import PRS_MODELS, get_prs_dev_limit
from .variant_matcher import (
    match_variants,
    normalize_chromosome,
)
from .allele_aligner import align_effect_allele
from .prs_calculator import calculate_prs
from .prs_qc import calculate_prs_qc


# reference_scores.json is a SYNTHETIC placeholder distribution and is
# NOT used for score_100. Only reference entries explicitly marked with
# provenance "REFERENCE_PANEL" may produce a numeric score_100.
REFERENCE_PATH = Path(
    "app/modules/wes_analysis/prs/data/reference_scores.json"
)
_REFERENCE_CACHE = None


def get_reference_data() -> dict:
    global _REFERENCE_CACHE

    if _REFERENCE_CACHE is None:
        if not REFERENCE_PATH.exists():
            raise FileNotFoundError(
                f"PRS reference file not found: {REFERENCE_PATH}"
            )

        with REFERENCE_PATH.open(
            "r",
            encoding="utf-8",
        ) as file:
            _REFERENCE_CACHE = json.load(file)

    return _REFERENCE_CACHE


def run_prs_pipeline(
    vcf_path: str,
    pgs_path: str,
    disease: str,
    sample_id: str,
    chromosomes: Optional[List[str]] = None,
    max_variants: Optional[int] = None,
    match_type: str = "position",
) -> Dict:
    """
    Run the PRS pipeline for one disease.

    The PGS model is loaded from the in-memory model cache.
    The cached model is selected using the disease name.

    chromosomes:
        Optional chromosomes to include.

    max_variants:
        Optional development/test limit.
    """

    # --------------------------------------------------
    # 1. Load cached PGS model
    # --------------------------------------------------

    pgs_result = get_prs_model(
        disease
    )

    pgs_variants = list(
        pgs_result["variants"]
    )

    if not pgs_variants:
        raise ValueError(
            f"No variants loaded for {disease} PRS model."
        )

    model_config = PRS_MODELS.get(disease, {})
    published_variant_count = model_config.get(
        "published_variant_count"
    )

    # --------------------------------------------------
    # 2. Apply optional chromosome filter
    # --------------------------------------------------

    if chromosomes is not None:

        allowed_chromosomes = {
            normalize_chromosome(chrom)
            for chrom in chromosomes
        }

        pgs_variants = [
            variant
            for variant in pgs_variants
            if normalize_chromosome(
                variant.get("chrom", "")
            ) in allowed_chromosomes
        ]

    # --------------------------------------------------
    # 3. Apply optional variant limit
    #
    # No cap by default. A cap may come from PRS_DEV_LIMIT
    # (read by model_cache) or an explicit test argument.
    # --------------------------------------------------

    dev_limit = get_prs_dev_limit()
    model_truncated = bool(
        max_variants is not None
        or dev_limit is not None
        or pgs_result.get("model_truncated")
    )

    if max_variants is not None:

        pgs_variants = pgs_variants[
            :max_variants
        ]

    elif dev_limit is not None and len(pgs_variants) > dev_limit:

        pgs_variants = pgs_variants[:dev_limit]

    if not pgs_variants:
        raise ValueError(
            f"No variants remain for {disease} "
            "after filtering."
        )

    metadata = pgs_result.get("metadata", {})

    coordinate_source = pgs_result.get("coordinate_source")
    if coordinate_source not in {"harmonized", "original"}:
        coordinate_source = (
            "harmonized"
            if "HmPOS_build" in metadata
            else "original"
        )

    if "effective_model_build" in pgs_result:
        raw_effective_build = pgs_result.get("effective_model_build")
    else:
        raw_effective_build = (
            metadata.get("HmPOS_build")
            if coordinate_source == "harmonized"
            else metadata.get("genome_build")
        )

    effective_model_build = normalize_genome_build(
        raw_effective_build
    )
    original_pgs_build = normalize_genome_build(
        metadata.get("genome_build")
    )

    unmapped_variants = sum(
        1
        for variant in pgs_variants
        if variant.get("unmapped")
        or (
            coordinate_source == "harmonized"
            and (
                not str(variant.get("chrom") or "").strip()
                or variant.get("pos") is None
            )
        )
    )

    # --------------------------------------------------
    # 4. Genome build check
    # --------------------------------------------------

    vcf_build = detect_vcf_build(vcf_path)
    pgs_build = effective_model_build

    warning = None
    build_status = "UNKNOWN"

    if vcf_build and pgs_build:

        if vcf_build != pgs_build:

            warning_message = (
                f"Cannot calculate {disease} PRS: the uploaded VCF "
                f"is {vcf_build}, but the PGS model was built for "
                f"{pgs_build}. Variant positions are not comparable "
                "across genome builds."
            )
            message = (
                f"{warning_message} This result was not saved; any earlier "
                "saved result for this patient and disease is unchanged."
            )

            return {
                "disease": disease,
                "pgs_id": metadata.get("pgs_id"),
                "model_name": metadata.get(
                    "pgs_name"
                ),
                "genome_build": metadata.get("genome_build"),
                "vcf_genome_build": vcf_build,
                "pgs_genome_build": original_pgs_build,
                "effective_model_build": effective_model_build,
                "coordinate_source": coordinate_source,
                "unmapped_variants": unmapped_variants,
                "build_status": "MISMATCH",
                "warning": warning_message,
                "message": message,
                "prs": None,
                "score_100": None,
                "score_100_status": SCORE_100_STATUS_NO_VALID_REFERENCE,
                "score_100_reference": None,
                "score_100_message": SCORE_100_NO_VALID_REFERENCE_MESSAGE,
                "excluded_ambiguous": 0,
                "excluded_missing_gt": 0,
                "excluded_unsupported": 0,
                "excluded_non_autosomal": 0,
                "excluded_invalid_gt": 0,
                "scored_multiallelic": 0,
                "excluded_multiallelic_ref_effect": 0,
                "rsid_only_matches": 0,
                "contributions": [],
                "qc": None,
                "status": "BUILD_MISMATCH",
            }

        build_status = "MATCH"

    else:

        missing_build_info = []

        if not vcf_build:
            missing_build_info.append(
                "VCF genome build could not be determined "
                "from its header"
            )

        if not pgs_build:
            missing_build_info.append(
                "PGS genome build is unknown "
                f"({raw_effective_build or 'not provided'})"
            )

        warning = (
            "Genome build not verified: "
            + "; ".join(missing_build_info)
            + ". PRS calculation ran without build confirmation."
        )

    # --------------------------------------------------
    # 5. Extract required variants from patient VCF
    # --------------------------------------------------

    if match_type == "rsid":

        rsids = [
            variant["rsid"]
            for variant in pgs_variants
            if variant.get("rsid")
        ]

        if not rsids:
            raise ValueError(
                f"{disease} model requires RS-ID matching, "
                "but no RSIDs were found."
            )

        vcf_variants = parse_vcf(
            vcf_path,
            sample_id=sample_id,
            rsids=rsids,
        )

    elif match_type == "position":

        positions = [
            (
                variant["chrom"],
                variant["pos"],
            )
            for variant in pgs_variants
            if variant.get("chrom")
            and variant.get("pos") is not None
        ]

        if not positions:
            raise ValueError(
                f"{disease} model requires position matching, "
                "but no genomic positions were found."
            )

        vcf_variants = parse_vcf(
            vcf_path,
            sample_id=sample_id,
            positions=positions,
        )

    else:

        raise ValueError(
            f"Unsupported PRS match type: {match_type}"
        )

    # --------------------------------------------------
    # 6. Match patient variants to PGS variants
    # --------------------------------------------------

    matches = match_variants(
        vcf_variants,
        pgs_variants,
        match_type=match_type,
    )

    # --------------------------------------------------
    # 7. Align effect alleles
    # --------------------------------------------------

    aligned_matches = [
        align_effect_allele(match)
        for match in matches
    ]

    rsid_only_matches = sum(
        1
        for match in aligned_matches
        if (
            match.get("status") == "MATCHED"
            and match.get("matched_by") == "rsid_only"
        )
    )

    # --------------------------------------------------
    # 8. Calculate raw PRS
    # --------------------------------------------------

    prs_result = calculate_prs(
        aligned_matches
    )

    # --------------------------------------------------
    # 9. Calculate QC
    # --------------------------------------------------

    qc_result = calculate_prs_qc(
        aligned_matches,
        total_model_variants=len(
            pgs_variants
        ),
        model_truncated=model_truncated,
        published_variant_count=published_variant_count,
    )

    status = qc_result["status"]
    message = None

    # --------------------------------------------------
    # 10. Load reference distribution
    # --------------------------------------------------

    if status == "INSUFFICIENT_COVERAGE":
        prs_value = None
        score_100 = None
        score_100_status = SCORE_100_STATUS_NO_VALID_REFERENCE
        score_100_reference = None
        score_100_message = SCORE_100_NO_VALID_REFERENCE_MESSAGE
        if qc_result["n_matched"] == 0:
            message = (
                f"PRS could not be calculated for {disease} because no "
                "model variants were found in the uploaded VCF "
                "(insufficient coverage). This result was not saved; any "
                "earlier saved result for this patient and disease is "
                "unchanged."
            )
        else:
            message = (
                f"PRS could not be calculated for {disease} because none of "
                "the matched model variants had a valid, scoreable genotype "
                "(insufficient coverage). This result was not saved; any "
                "earlier saved result for this patient and disease is "
                "unchanged."
            )
    else:
        prs_value = prs_result["prs"]
        reference_data = get_reference_data()
        reference_entry = reference_data.get(disease)
        (
            reference_scores,
            score_100_status,
            score_100_reference,
            score_100_message,
        ) = resolve_reference_distribution(reference_entry)
        score_100 = None

        if reference_scores is not None and prs_value is not None:
            score_100 = prs_to_score_100(
                prs_value,
                reference_scores,
            )

    # --------------------------------------------------
    # 11. Return result
    # --------------------------------------------------

    result = {
        "disease": disease,
        "pgs_id": metadata.get("pgs_id"),
        "model_name": metadata.get("pgs_name"),
        "genome_build": metadata.get("genome_build"),
        "vcf_genome_build": vcf_build,
        "pgs_genome_build": original_pgs_build,
        "effective_model_build": effective_model_build,
        "coordinate_source": coordinate_source,
        "unmapped_variants": unmapped_variants,
        "build_status": build_status,
        "warning": warning,
        "prs": prs_value,
        "score_100": score_100,
        "score_100_status": score_100_status,
        "score_100_reference": score_100_reference,
        "score_100_message": score_100_message,
        "excluded_ambiguous": prs_result["excluded_ambiguous"],
        "excluded_missing_gt": prs_result["excluded_missing_gt"],
        "excluded_unsupported": prs_result["excluded_unsupported"],
        "excluded_non_autosomal": prs_result[
            "excluded_non_autosomal"
        ],
        "excluded_invalid_gt": prs_result["excluded_invalid_gt"],
        "scored_multiallelic": prs_result["scored_multiallelic"],
        "excluded_multiallelic_ref_effect": prs_result[
            "excluded_multiallelic_ref_effect"
        ],
        "rsid_only_matches": rsid_only_matches,
        "contributions": [],
        "qc": qc_result,
        "status": status,
    }

    if message is not None:
        result["message"] = message

    return result


if __name__ == "__main__":

    result = run_prs_pipeline(
        vcf_path=(
            "app/modules/wes_analysis/prs/"
            "data/test/common_5_disease_test.vcf.gz"
        ),
        pgs_path=(
            "app/modules/wes_analysis/prs/models/"
            "PGS005336.txt.gz"
        ),
        disease="Type 2 diabetes",
        sample_id="HG00096",
        match_type="position",
    )

    print(
        "\nFinal PRS Pipeline Result:"
    )

    print(
        "PRS:",
        result["prs"],
    )

    print(
        "Score 100:",
        result["score_100"],
    )

    print(
        "QC:",
        result["qc"],
    )