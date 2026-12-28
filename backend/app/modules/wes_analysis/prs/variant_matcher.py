from typing import Dict, List, Optional


def normalize_chromosome(chrom) -> str:
    """
    Normalize chromosome labels so "chr1" and "1" match,
    and "chrX"/"X" match.
    """

    value = str(chrom).strip().upper()

    if value.startswith("CHR"):
        value = value[3:]

    if value == "M":
        value = "MT"

    return value


def match_variants(
    vcf_variants: List[Dict],
    pgs_variants: List[Dict],
    match_type: str = "position",
) -> List[Dict]:
    """
    Match PGS variants against patient VCF variants.

    Position-based models:
        Look up the VCF record by normalized chromosome + position
        only. Allele alignment is left to allele_aligner.

    RS-ID-based models:
        Match by rsID. If the PGS row also has a position, require
        chromosome/position consistency; otherwise mark WRONG_LOCUS.
    """

    if match_type not in {"position", "rsid"}:
        raise ValueError(f"Unsupported PRS match type: {match_type}")

    vcf_by_rsid: Dict[str, Dict] = {}

    for variant in vcf_variants:

        raw_id = str(variant.get("id", "")).strip()

        if not raw_id or raw_id == ".":
            continue

        for rsid in raw_id.split(";"):
            rsid = rsid.strip()
            if rsid:
                vcf_by_rsid[rsid] = variant

    vcf_by_position: Dict[tuple, List[Dict]] = {}

    for variant in vcf_variants:

        key = (
            normalize_chromosome(variant["chrom"]),
            int(variant["pos"]),
        )

        vcf_by_position.setdefault(key, []).append(variant)

    def lookup_position(
        chrom,
        pos,
    ) -> Optional[Dict]:

        candidates = vcf_by_position.get(
            (
                normalize_chromosome(chrom),
                int(pos),
            ),
            [],
        )

        return candidates[0] if candidates else None

    matches = []

    for pgs_variant in pgs_variants:

        rsid = str(
            pgs_variant.get("rsid", "")
        ).strip()

        pgs_chrom = pgs_variant.get("chrom")
        pgs_pos = pgs_variant.get("pos")

        patient_variant = None
        matched_by = None
        status = "NOT_FOUND"

        if pgs_variant.get("unmapped"):

            status = "UNMAPPED"

        elif match_type == "position":

            if pgs_chrom and pgs_pos is not None:
                patient_variant = lookup_position(
                    pgs_chrom,
                    pgs_pos,
                )

            if patient_variant is not None:
                status = "MATCHED"
                matched_by = "position"

        else:

            # RS-ID matching
            if rsid:
                patient_variant = vcf_by_rsid.get(rsid)

            if patient_variant is not None:

                if pgs_chrom and pgs_pos is not None:

                    position_consistent = (
                        normalize_chromosome(
                            patient_variant["chrom"]
                        )
                        == normalize_chromosome(pgs_chrom)
                        and int(patient_variant["pos"])
                        == int(pgs_pos)
                    )

                    if not position_consistent:
                        status = "WRONG_LOCUS"
                        patient_variant = None
                    else:
                        status = "MATCHED"
                        matched_by = "rsid"

                else:
                    status = "MATCHED"
                    matched_by = "rsid_only"

            elif pgs_chrom and pgs_pos is not None:

                # Position fallback for rsID models that also
                # provide coordinates.
                patient_variant = lookup_position(
                    pgs_chrom,
                    pgs_pos,
                )

                if patient_variant is not None:
                    status = "MATCHED"
                    matched_by = "position_fallback"

        matches.append(
            {
                "chrom": pgs_chrom,
                "pos": pgs_pos,
                "rsid": rsid,
                "status": status,
                "matched_by": matched_by,
                "vcf_variant": (
                    patient_variant
                    if status == "MATCHED"
                    else None
                ),
                "effect_allele": pgs_variant["effect_allele"],
                "other_allele": pgs_variant.get(
                    "other_allele",
                    "",
                ),
                "beta": pgs_variant["beta"],
            }
        )

    return matches
