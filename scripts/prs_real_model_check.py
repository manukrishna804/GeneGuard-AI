"""
PART J / K / L: independent oracle checks against real PGS model files.

Run from PowerShell (repo root or backend):
    python scripts\\prs_real_model_check.py

Safety:
  - No database or network access.
  - Never contacts Neon or any PostgreSQL database.
  - Writes only temporary VCF files under the OS temp directory.

Oracle rules:
  - The oracle reads the scoring file independently with gzip + csv only.
  - It does not call the production loader, matcher, aligner or calculator
    to compute expected values.
  - Expected raw PRS, n_scored, weight_fraction and excluded_* counts are
    compared with the real pipeline result using tolerance 1e-9.
"""

import csv
import gc
import gzip
import math
import os
import random
import sys
import tempfile
import time
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
MODELS_DIR = BACKEND_DIR / "app" / "modules" / "wes_analysis" / "prs" / "models"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.chdir(BACKEND_DIR)

SAMPLE_ID = "ORACLE_SAMPLE"
SEED = 20261228
TOLERANCE = 1e-9
ACGT = {"A", "C", "G", "T"}
AUTOSOMES = {str(chrom) for chrom in range(1, 23)}
AMBIGUOUS_PAIRS = {
    frozenset({"A", "T"}),
    frozenset({"C", "G"}),
}
COMPLEMENT = {
    "A": "T",
    "T": "A",
    "C": "G",
    "G": "C",
}
NON_PALINDROME_PARTNER = {
    "A": "C",
    "C": "A",
    "G": "T",
    "T": "G",
}
GENOTYPE_CHOICES = ["0/0", "0/1", "1/1", "./."]
GENOTYPE_WEIGHTS = [25, 40, 25, 10]
REQUIRED_GENOTYPES = ["0/0", "0/1", "1/1", "./."]

EXCLUDED_FIELDS = [
    "excluded_ambiguous",
    "excluded_missing_gt",
    "excluded_unsupported",
    "excluded_non_autosomal",
    "excluded_invalid_gt",
    "excluded_multiallelic_ref_effect",
]

SMALL_MODELS = [
    ("PGS003020", "Hypertension"),
    ("PGS000025", "Alzheimer's disease"),
]
LARGE_MODEL = ("PGS005336", "Type 2 diabetes")
LARGE_SAMPLE_SIZE = 5000

PGS000004 = ("PGS000004", "Breast Cancer")
PGS000019 = ("PGS000019", "CAD")


# ----------------------------------------------------------------------
# Independent oracle reader (gzip + csv only)
# ----------------------------------------------------------------------

def iter_oracle_rows(model_path: Path):
    """Yield the minimal scoring fields using only gzip + csv."""

    with gzip.open(
        model_path,
        "rt",
        encoding="utf-8",
        newline="",
    ) as file:
        lines = (
            line
            for line in file
            if line.strip() and not line.startswith("#")
        )
        reader = csv.reader(lines, delimiter="\t")

        try:
            raw_header = next(reader)
        except StopIteration:
            return

        header = [column.strip() for column in raw_header]
        index = {column: position for position, column in enumerate(header)}

        def get(row, column):
            position = index.get(column)
            if position is None or position >= len(row):
                return ""
            return row[position].strip()

        for row in reader:
            if not row or not any(cell.strip() for cell in row):
                continue

            rsid = get(row, "rsID")
            if not rsid:
                rsid = get(row, "hm_rsID")

            yield {
                "hm_chr": get(row, "hm_chr"),
                "hm_pos": get(row, "hm_pos"),
                "effect_allele": get(row, "effect_allele").upper(),
                "other_allele": get(row, "other_allele").upper(),
                "effect_weight": float(get(row, "effect_weight")),
                "rsid": rsid,
            }


def is_mapped_row(row):
    return bool(row["hm_chr"]) and row["hm_pos"].isdigit()


def is_mapped_valid_row(row):
    return (
        is_mapped_row(row)
        and row["effect_allele"] in ACGT
        and row["other_allele"] in ACGT
        and row["effect_allele"] != row["other_allele"]
    )


def normalize_chromosome(chrom):
    value = str(chrom or "").strip().upper()
    if value.startswith("CHR"):
        value = value[3:]
    if value == "M":
        value = "MT"
    return value


def chromosome_sort_key(chrom):
    value = normalize_chromosome(chrom)
    if value.isdigit():
        return (0, int(value), value)
    special_order = {"X": 1, "Y": 2, "MT": 3}
    if value in special_order:
        return (special_order[value], 0, value)
    return (4, 0, value)


def is_ambiguous_pair(effect_allele, other_allele):
    if effect_allele not in ACGT or other_allele not in ACGT:
        return False
    if effect_allele == other_allele:
        return False
    return frozenset({effect_allele, other_allele}) in AMBIGUOUS_PAIRS


def oracle_inferred_partners(effect, other, ref, alt):
    """
    Pipeline ambiguity rule (allele_aligner.py):

    - If other_allele is present, it is the only candidate partner.
    - If other_allele is empty and the VCF site is biallelic
      (len(ALT alleles) <= 1), the aligner infers candidate partner
      allele(s) from VCF REF/ALT, excluding the effect allele itself.
    - If any candidate partner forms A/T or C/G with the effect allele,
      align_effect_allele returns AMBIGUOUS (excluded, never guessed).
    - If other_allele is empty and the VCF site is multi-allelic
      (len(ALT alleles) > 1), return AMBIGUOUS if the complement of
      the effect allele is present among REF or any ALT allele;
      otherwise continue to multi-allelic matching by explicit index.
    """

    alt_alleles = [
        allele.strip()
        for allele in str(alt or "").split(",")
        if allele.strip()
    ]

    if other:
        return [other]

    if len(alt_alleles) <= 1:
        return [
            allele
            for allele in [ref, *alt_alleles]
            if allele and allele != effect
        ]

    complement = COMPLEMENT.get(effect)
    if complement and (ref == complement or complement in alt_alleles):
        return [complement]

    return []


def oracle_genotype_dosage(genotype, effect_allele_index, reversed_site):
    """
    Return (dosage, failure_status). failure_status is MISSING or INVALID
    when the genotype cannot be scored.
    """

    if genotype is None:
        return None, "MISSING"

    text = str(genotype).strip()
    if not text or text in {".", "./.", ".|."}:
        return None, "MISSING"

    if "/" in text:
        separator = "/"
    elif "|" in text:
        separator = "|"
    else:
        return None, "INVALID"

    alleles = [allele.strip() for allele in text.split(separator)]
    if len(alleles) != 2:
        return None, "INVALID"

    if any(allele == "." for allele in alleles):
        if all(
            allele == "." or allele.isdigit()
            for allele in alleles
        ):
            return None, "MISSING"
        return None, "INVALID"

    if any(not allele.isdigit() for allele in alleles):
        return None, "INVALID"

    if reversed_site:
        alt_dosage = sum(
            1
            for allele in alleles
            if int(allele) == 1
        )
        return 2 - alt_dosage, None

    dosage = sum(
        1
        for allele in alleles
        if int(allele) == effect_allele_index
    )
    return dosage, None


# ----------------------------------------------------------------------
# VCF writers
# ----------------------------------------------------------------------

def write_vcf_records(
    vcf_path: Path,
    records,
    sample_id: str = SAMPLE_ID,
    header_comment=None,
):
    records = sorted(
        records,
        key=lambda record: (
            chromosome_sort_key(record["chrom"]),
            int(record["pos"]),
        ),
    )

    with gzip.open(
        vcf_path,
        "wt",
        encoding="utf-8",
        newline="\n",
    ) as file:
        file.write("##fileformat=VCFv4.2\n")
        file.write("##reference=GRCh38\n")
        if header_comment:
            file.write(f"##comment={header_comment}\n")
        file.write(
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\t"
            f"FORMAT\t{sample_id}\n"
        )
        for record in records:
            file.write(
                f"{record['chrom']}\t{record['pos']}\t{record['rsid']}\t"
                f"{record['ref']}\t{record['alt']}\t.\tPASS\t.\tGT\t"
                f"{record['genotype']}\n"
            )


def make_synthetic_vcf(
    vcf_path,
    rows,
    seed: int,
    sample_id: str = SAMPLE_ID,
    header_comment=None,
):
    rng = random.Random(seed)

    genotypes = [
        rng.choices(GENOTYPE_CHOICES, weights=GENOTYPE_WEIGHTS)[0]
        for _ in rows
    ]
    if len(rows) >= len(REQUIRED_GENOTYPES):
        positions = rng.sample(range(len(rows)), len(REQUIRED_GENOTYPES))
        for position, genotype in zip(positions, REQUIRED_GENOTYPES):
            genotypes[position] = genotype

    reversed_flags = [rng.random() < 0.30 for _ in rows]
    if rows and not any(reversed_flags):
        reversed_flags[0] = True

    records = []
    for row, genotype, reversed_site in zip(
        rows,
        genotypes,
        reversed_flags,
    ):
        effect = row["effect_allele"]
        other = row["other_allele"]
        if reversed_site:
            ref, alt = effect, other
        else:
            ref, alt = other, effect

        records.append(
            {
                "chrom": normalize_chromosome(row["hm_chr"]),
                "pos": int(row["hm_pos"]),
                "rsid": row["rsid"] or ".",
                "ref": ref,
                "alt": alt,
                "genotype": genotype,
                "reversed": reversed_site,
            }
        )

    if vcf_path is not None:
        write_vcf_records(
            vcf_path,
            records,
            sample_id=sample_id,
            header_comment=header_comment,
        )
    return records


def make_pgs000004_vcf(
    vcf_path,
    rows,
    seed: int,
    sample_id: str = SAMPLE_ID,
    header_comment=None,
):
    """
    PGS000004 has both palindromic and non-ACGT/indel rows.

    Build a VCF at every mapped row's hm_chr/hm_pos, including rows with
    non-ACGT alleles. Palindromic rows get forced genotype variety
    (0/0, 0/1, 1/1, ./.) while other rows get valid 0/0, 0/1, 1/1
    genotypes so all non-excluded rows can be scored.
    """

    rng = random.Random(seed)
    palindromic_variety = ["0/0", "0/1", "1/1", "./."]
    scored_variety = ["0/0", "0/1", "1/1"]

    pal_index = 0
    scored_index = 0
    records = []

    for row in rows:
        effect = row["effect_allele"]
        other = row["other_allele"]
        palindromic = is_ambiguous_pair(effect, other)

        if palindromic:
            genotype = palindromic_variety[
                pal_index % len(palindromic_variety)
            ]
            pal_index += 1
        else:
            genotype = scored_variety[
                scored_index % len(scored_variety)
            ]
            scored_index += 1

        reversed_site = rng.random() < 0.30
        if reversed_site:
            ref, alt = effect, other
        else:
            ref, alt = other, effect

        records.append(
            {
                "chrom": normalize_chromosome(row["hm_chr"]),
                "pos": int(row["hm_pos"]),
                "rsid": row["rsid"] or ".",
                "ref": ref,
                "alt": alt,
                "genotype": genotype,
                "reversed": reversed_site,
                "palindromic": palindromic,
            }
        )

    if vcf_path is not None:
        write_vcf_records(
            vcf_path,
            records,
            sample_id=sample_id,
            header_comment=header_comment,
        )
    return records


def make_pgs000019_vcf(
    vcf_path,
    rows,
    seed: int,
    sample_id: str = SAMPLE_ID,
    header_comment=None,
):
    """
    PGS000019 is an rsid model with empty other_allele on every row.

    VCF alleles are chosen for each mapped site:
      - most ACGT effect alleles use a non-complementary partner;
      - effect allele is REF on some sites and ALT on others;
      - every 14th mapped ACGT-effect row uses the complementary partner,
        creating an A/T or C/G pair, with alternating REF/ALT orientation;
      - I/D effect rows use neutral A/G VCF alleles (unsupported because
        the PGS effect allele is not ACGT).
    """

    rng = random.Random(seed)

    genotypes = [
        rng.choices(GENOTYPE_CHOICES, weights=GENOTYPE_WEIGHTS)[0]
        for _ in rows
    ]
    if len(rows) >= len(REQUIRED_GENOTYPES):
        positions = rng.sample(range(len(rows)), len(REQUIRED_GENOTYPES))
        for position, genotype in zip(positions, REQUIRED_GENOTYPES):
            genotypes[position] = genotype

    records = []
    acgt_index = 0

    for row, genotype in zip(rows, genotypes):
        effect = row["effect_allele"]
        chrom = normalize_chromosome(row["hm_chr"])
        pos = int(row["hm_pos"])
        rsid = row["rsid"] or "."

        if effect not in ACGT:
            ref, alt = "A", "G"
            reversed_site = False
            forced_palindromic = False
        else:
            current_index = acgt_index
            acgt_index += 1

            if current_index % 14 == 0:
                partner = COMPLEMENT[effect]
                reversed_site = ((current_index // 14) % 2 == 1)
                forced_palindromic = True
            else:
                partner = NON_PALINDROME_PARTNER[effect]
                reversed_site = (current_index % 2 == 1)
                forced_palindromic = False

            if reversed_site:
                ref, alt = effect, partner
            else:
                ref, alt = partner, effect

        records.append(
            {
                "chrom": chrom,
                "pos": pos,
                "rsid": rsid,
                "ref": ref,
                "alt": alt,
                "genotype": genotype,
                "reversed": reversed_site,
                "forced_palindromic": forced_palindromic,
            }
        )

    if vcf_path is not None:
        write_vcf_records(
            vcf_path,
            records,
            sample_id=sample_id,
            header_comment=header_comment,
        )
    return records


# ----------------------------------------------------------------------
# Oracle expectation calculation
# ----------------------------------------------------------------------

def compute_oracle_expected(
    rows,
    records_by_position,
    total_abs_weight,
    total_rows=None,
    unmapped_variants=0,
):
    expected_prs = 0.0
    expected_n_scored = 0
    scored_abs_weight = 0.0
    per_variant = []

    excluded = {field: 0 for field in EXCLUDED_FIELDS}

    for row in rows:
        chrom = normalize_chromosome(row["hm_chr"])
        pos = int(row["hm_pos"])
        record = records_by_position[(chrom, pos)]

        effect = row["effect_allele"]
        other = row["other_allele"]
        beta = row["effect_weight"]
        ref = record["ref"]
        alt = record["alt"]

        dosage = None
        contribution = 0.0
        scored = False
        alignment_status = None

        # Non-autosomal sites are excluded before allele alignment,
        # matching allele_aligner.py.
        if chrom not in AUTOSOMES:
            status = "NON_AUTOSOMAL"
            excluded["excluded_non_autosomal"] += 1

        else:
            # Expected rule from PART L: non-ACGT/indel rows on either
            # allele are unsupported. Empty other_allele is not counted
            # as an allele here.
            present_alleles = [effect]
            if other:
                present_alleles.append(other)

            if any(allele not in ACGT for allele in present_alleles):
                status = "UNSUPPORTED"
                excluded["excluded_unsupported"] += 1
            else:
                partners = oracle_inferred_partners(
                    effect,
                    other,
                    ref,
                    alt,
                )
                if any(
                    is_ambiguous_pair(effect, partner)
                    for partner in partners
                ):
                    status = "AMBIGUOUS"
                    excluded["excluded_ambiguous"] += 1
                else:
                    alt_alleles = [
                        allele.strip()
                        for allele in str(alt or "").split(",")
                        if allele.strip()
                    ]
                    effect_index = None
                    is_multiallelic = False

                    if len(alt_alleles) > 1:
                        if effect in alt_alleles:
                            alignment_status = "ALIGNED"
                            effect_index = alt_alleles.index(effect) + 1
                            is_multiallelic = True
                        elif effect == ref:
                            alignment_status = "MULTIALLELIC_REF_EFFECT"
                            excluded[
                                "excluded_multiallelic_ref_effect"
                            ] += 1
                        else:
                            alignment_status = "ALLELE_MISMATCH"
                    elif not alt_alleles:
                        alignment_status = "ALLELE_MISMATCH"
                    else:
                        alt_single = alt_alleles[0]
                        if other:
                            if ref == other and alt_single == effect:
                                alignment_status = "ALIGNED"
                                effect_index = 1
                            elif ref == effect and alt_single == other:
                                alignment_status = "REVERSED"
                                effect_index = 0
                            else:
                                alignment_status = "ALLELE_MISMATCH"
                        else:
                            if alt_single == effect:
                                alignment_status = "ALIGNED"
                                effect_index = 1
                            elif ref == effect:
                                alignment_status = "REVERSED"
                                effect_index = 0
                            else:
                                alignment_status = "ALLELE_MISMATCH"

                    if alignment_status not in {"ALIGNED", "REVERSED"}:
                        status = alignment_status or "ALLELE_MISMATCH"
                    else:
                        dosage, failure = oracle_genotype_dosage(
                            record["genotype"],
                            effect_index,
                            alignment_status == "REVERSED",
                        )
                        if failure is not None:
                            status = failure
                            if failure == "MISSING":
                                excluded["excluded_missing_gt"] += 1
                            else:
                                excluded["excluded_invalid_gt"] += 1
                        else:
                            status = "SCORED"
                            scored = True
                            contribution = dosage * beta
                            expected_prs += contribution
                            scored_abs_weight += abs(beta)
                            expected_n_scored += 1

        per_variant.append(
            {
                "chrom": chrom,
                "pos": pos,
                "rsid": record["rsid"],
                "effect_allele": effect,
                "other_allele": other,
                "beta": beta,
                "ref": ref,
                "alt": alt,
                "genotype": record["genotype"],
                "reversed": record["reversed"],
                "alignment_status": alignment_status,
                "status": status,
                "dosage": dosage,
                "contribution": contribution,
                "scored": scored,
            }
        )

    expected_weight_fraction = (
        scored_abs_weight / total_abs_weight
        if total_abs_weight
        else 0.0
    )

    return {
        "prs": expected_prs,
        "n_scored": expected_n_scored,
        "weight_fraction": expected_weight_fraction,
        "scored_abs_weight": scored_abs_weight,
        "total_abs_weight": total_abs_weight,
        "n_total": total_rows if total_rows is not None else len(rows),
        "unmapped_variants": unmapped_variants,
        "per_variant": per_variant,
        **excluded,
    }


# ----------------------------------------------------------------------
# Real pipeline execution
# ----------------------------------------------------------------------

def run_real_pipeline(
    model_path: Path,
    disease: str,
    match_type: str,
    vcf_path: Path,
):
    from app.modules.wes_analysis.prs.prs_pipeline import run_prs_pipeline

    return run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path=str(model_path),
        disease=disease,
        sample_id=SAMPLE_ID,
        match_type=match_type,
    )


def registry_match_type(pgs_id: str):
    from app.modules.wes_analysis.prs.model_registry import PRS_MODELS

    for disease, config in PRS_MODELS.items():
        if config.get("pgs_id") == pgs_id:
            return config.get("match_type"), disease
    raise KeyError(f"PGS ID not registered: {pgs_id}")


def values_match(expected, actual):
    if expected is None or actual is None:
        return expected is None and actual is None
    if isinstance(expected, int) and isinstance(actual, int):
        return expected == actual
    return math.isclose(
        float(expected),
        float(actual),
        rel_tol=0.0,
        abs_tol=TOLERANCE,
    )


def print_per_variant_differences(oracle, actual_result):
    actual_contributions = actual_result.get("contributions") or []

    if not actual_contributions:
        print(
            "  per-variant note: pipeline result contributions list is "
            "empty; printing unscored oracle per-variant rows for diagnosis."
        )
        for variant in oracle["per_variant"]:
            if variant["scored"]:
                continue
            print(
                "    variant "
                f"{variant['chrom']}:{variant['pos']} "
                f"rsid={variant['rsid']} "
                f"effect={variant['effect_allele']} "
                f"other={variant['other_allele']} "
                f"ref={variant['ref']} alt={variant['alt']} "
                f"gt={variant['genotype']} "
                f"beta={variant['beta']!r} "
                f"status={variant['status']} "
                f"alignment={variant['alignment_status']}"
            )
        return

    actual_by_position = {}
    for contribution in actual_contributions:
        key = (
            str(contribution.get("chrom")),
            int(contribution.get("pos")),
        )
        actual_by_position[key] = contribution

    differences = 0
    for variant in oracle["per_variant"]:
        key = (variant["chrom"], variant["pos"])
        actual = actual_by_position.get(key)

        if not variant["scored"]:
            if actual is not None:
                differences += 1
                print(
                    "    DIFF "
                    f"{variant['chrom']}:{variant['pos']} "
                    f"expected unscored status={variant['status']}, "
                    f"actual={actual!r}"
                )
            continue

        if actual is None:
            differences += 1
            print(
                "    DIFF "
                f"{variant['chrom']}:{variant['pos']} "
                "expected scored, missing from actual contributions"
            )
            continue

        if not values_match(
            variant["contribution"],
            actual.get("contribution"),
        ) or variant["dosage"] != actual.get("dosage"):
            differences += 1
            print(
                "    DIFF "
                f"{variant['chrom']}:{variant['pos']} "
                f"expected dosage={variant['dosage']} "
                f"contribution={variant['contribution']!r}, "
                f"actual dosage={actual.get('dosage')} "
                f"contribution={actual.get('contribution')!r}"
            )

    expected_keys = {
        (variant["chrom"], variant["pos"])
        for variant in oracle["per_variant"]
        if variant["scored"]
    }
    for key in sorted(set(actual_by_position) - expected_keys):
        differences += 1
        print(
            "    DIFF "
            f"{key[0]}:{key[1]} unexpected actual contribution "
            f"{actual_by_position[key]!r}"
        )

    if differences == 0:
        print("  per-variant differences: none")


def report_comparison(
    model_id: str,
    label: str,
    oracle,
    actual_result,
    extra_lines=None,
):
    actual_qc = actual_result.get("qc") or {}

    expected_values = {
        "prs": oracle["prs"],
        "n_scored": oracle["n_scored"],
        "weight_fraction": oracle["weight_fraction"],
        "unmapped_variants": oracle["unmapped_variants"],
    }
    actual_values = {
        "prs": actual_result.get("prs"),
        "n_scored": actual_qc.get("n_scored"),
        "weight_fraction": actual_qc.get("weight_fraction"),
        "unmapped_variants": actual_result.get("unmapped_variants"),
    }

    for field in EXCLUDED_FIELDS:
        expected_values[field] = oracle[field]
        actual_values[field] = actual_result.get(field)

    matches = {
        field: values_match(expected_values[field], actual_values[field])
        for field in expected_values
    }
    all_match = all(matches.values())

    print(f"\n[{label}]")
    print(
        f"  status={actual_result.get('status')} "
        f"build_status={actual_result.get('build_status')} "
        f"effective_model_build={actual_result.get('effective_model_build')} "
        f"coordinate_source={actual_result.get('coordinate_source')}"
    )
    print(
        f"  expected: raw_prs={expected_values['prs']!r} "
        f"n_scored={expected_values['n_scored']} "
        f"weight_fraction={expected_values['weight_fraction']!r} "
        f"unmapped_variants={expected_values['unmapped_variants']}"
    )
    print(
        f"  actual:   raw_prs={actual_values['prs']!r} "
        f"n_scored={actual_values['n_scored']!r} "
        f"weight_fraction={actual_values['weight_fraction']!r} "
        f"unmapped_variants={actual_values['unmapped_variants']}"
    )
    print(
        "  excluded expected: "
        + " ".join(
            f"{field}={expected_values[field]}"
            for field in EXCLUDED_FIELDS
        )
    )
    print(
        "  excluded actual:   "
        + " ".join(
            f"{field}={actual_values[field]}"
            for field in EXCLUDED_FIELDS
        )
    )
    print(
        "  match: "
        + " ".join(
            f"{field}={matches[field]}"
            for field in expected_values
        )
    )

    if extra_lines:
        for line in extra_lines:
            print(line)

    if not all_match:
        print_per_variant_differences(oracle, actual_result)
    elif not (actual_result.get("contributions") or []):
        print(
            "  per-variant differences: none "
            "(pipeline contributions list is empty; aggregates match)"
        )
    else:
        print_per_variant_differences(oracle, actual_result)

    return {
        "model": model_id,
        "status": actual_result.get("status"),
        "expected": expected_values,
        "actual": actual_values,
        "matches": matches,
        "all_match": all_match,
    }


# ----------------------------------------------------------------------
# Small real models: PGS003020 and PGS000025
# ----------------------------------------------------------------------

def check_small_model(pgs_id, disease, temp_dir):
    model_path = MODELS_DIR / f"{pgs_id}.txt.gz"
    match_type, registry_disease = registry_match_type(pgs_id)
    disease = disease or registry_disease

    rows = list(iter_oracle_rows(model_path))
    total_abs_weight = 0.0
    for row in rows:
        total_abs_weight += abs(row["effect_weight"])

    unmapped_variants = sum(
        1 for row in rows if not is_mapped_row(row)
    )
    mapped_rows = [row for row in rows if is_mapped_valid_row(row)]

    seed = SEED + sum(ord(char) for char in pgs_id)
    vcf_path = temp_dir / f"{pgs_id}_oracle.vcf.gz"
    records = make_synthetic_vcf(vcf_path, mapped_rows, seed)
    records_by_position = {
        (record["chrom"], record["pos"]): record
        for record in records
    }

    oracle = compute_oracle_expected(
        mapped_rows,
        records_by_position,
        total_abs_weight,
        total_rows=len(rows),
        unmapped_variants=unmapped_variants,
    )

    actual_result = run_real_pipeline(
        model_path=model_path,
        disease=disease,
        match_type=match_type,
        vcf_path=vcf_path,
    )

    print(
        f"\n{pgs_id}: rows={len(rows)} mapped_sites={len(mapped_rows)} "
        f"ambiguous_sites="
        f"{sum(1 for v in oracle['per_variant'] if v['status'] == 'AMBIGUOUS')} "
        f"missing_genotypes="
        f"{sum(1 for v in oracle['per_variant'] if v['status'] == 'MISSING')} "
        f"reversed_sites="
        f"{sum(1 for v in oracle['per_variant'] if v['reversed'])}"
    )

    return report_comparison(
        pgs_id,
        f"{pgs_id} / {disease} / {match_type}",
        oracle,
        actual_result,
    )


# ----------------------------------------------------------------------
# PGS000004: palindromic + non-ACGT/indel rows
# ----------------------------------------------------------------------

def check_pgs000004(temp_dir):
    pgs_id, disease = PGS000004
    model_path = MODELS_DIR / f"{pgs_id}.txt.gz"
    match_type, registry_disease = registry_match_type(pgs_id)
    disease = disease or registry_disease

    rows = list(iter_oracle_rows(model_path))
    total_abs_weight = 0.0
    for row in rows:
        total_abs_weight += abs(row["effect_weight"])

    unmapped_variants = sum(
        1 for row in rows if not is_mapped_row(row)
    )
    mapped_rows = [row for row in rows if is_mapped_row(row)]

    vcf_path = temp_dir / f"{pgs_id}_oracle.vcf.gz"
    records = make_pgs000004_vcf(
        vcf_path,
        mapped_rows,
        SEED + 41,
    )
    records_by_position = {
        (record["chrom"], record["pos"]): record
        for record in records
    }

    oracle = compute_oracle_expected(
        mapped_rows,
        records_by_position,
        total_abs_weight,
        total_rows=len(rows),
        unmapped_variants=unmapped_variants,
    )

    actual_result = run_real_pipeline(
        model_path=model_path,
        disease=disease,
        match_type=match_type,
        vcf_path=vcf_path,
    )

    palindromic_rows = sum(
        1
        for record in records
        if record.get("palindromic")
    )
    print(
        f"\n{pgs_id}: rows={len(rows)} mapped_sites={len(mapped_rows)} "
        f"palindromic_sites={palindromic_rows} "
        f"non_acgt_sites="
        f"{sum(1 for v in oracle['per_variant'] if v['status'] == 'UNSUPPORTED')} "
        f"ambiguous_sites="
        f"{sum(1 for v in oracle['per_variant'] if v['status'] == 'AMBIGUOUS')} "
        f"reversed_sites="
        f"{sum(1 for v in oracle['per_variant'] if v['reversed'])}"
    )

    return report_comparison(
        pgs_id,
        f"{pgs_id} / {disease} / {match_type}",
        oracle,
        actual_result,
    )


# ----------------------------------------------------------------------
# PGS000019: rsID model with empty other_allele
# ----------------------------------------------------------------------

def check_pgs000019(temp_dir):
    pgs_id, disease = PGS000019
    model_path = MODELS_DIR / f"{pgs_id}.txt.gz"
    match_type, registry_disease = registry_match_type(pgs_id)
    disease = disease or registry_disease

    rows = list(iter_oracle_rows(model_path))
    total_abs_weight = 0.0
    for row in rows:
        total_abs_weight += abs(row["effect_weight"])

    unmapped_variants = sum(
        1 for row in rows if not is_mapped_row(row)
    )
    mapped_rows = [row for row in rows if is_mapped_row(row)]

    vcf_path = temp_dir / f"{pgs_id}_oracle.vcf.gz"
    records = make_pgs000019_vcf(
        vcf_path,
        mapped_rows,
        SEED + 53,
    )
    records_by_position = {
        (record["chrom"], record["pos"]): record
        for record in records
    }

    oracle = compute_oracle_expected(
        mapped_rows,
        records_by_position,
        total_abs_weight,
        total_rows=len(rows),
        unmapped_variants=unmapped_variants,
    )

    actual_result = run_real_pipeline(
        model_path=model_path,
        disease=disease,
        match_type=match_type,
        vcf_path=vcf_path,
    )

    print(
        f"\n{pgs_id}: rows={len(rows)} mapped_sites={len(mapped_rows)} "
        f"forced_palindromic_sites="
        f"{sum(1 for r in records if r.get('forced_palindromic'))} "
        f"ambiguous_sites="
        f"{sum(1 for v in oracle['per_variant'] if v['status'] == 'AMBIGUOUS')} "
        f"unsupported_sites="
        f"{sum(1 for v in oracle['per_variant'] if v['status'] == 'UNSUPPORTED')} "
        f"missing_genotypes="
        f"{sum(1 for v in oracle['per_variant'] if v['status'] == 'MISSING')} "
        f"reversed_sites="
        f"{sum(1 for v in oracle['per_variant'] if v['reversed'])}"
    )

    return report_comparison(
        pgs_id,
        f"{pgs_id} / {disease} / {match_type} / empty other_allele",
        oracle,
        actual_result,
    )


# ----------------------------------------------------------------------
# Large real model: PGS005336 (T2D) with 5,000 random sites
# ----------------------------------------------------------------------

def sample_large_model_rows(model_path: Path, sample_size: int, seed: int):
    total_rows = 0
    mapped_count = 0
    unmapped_count = 0
    total_abs_weight = 0.0

    for row in iter_oracle_rows(model_path):
        total_rows += 1
        total_abs_weight += abs(row["effect_weight"])
        if is_mapped_valid_row(row):
            mapped_count += 1
        if not is_mapped_row(row):
            unmapped_count += 1

    rng = random.Random(seed)
    selected_indices = sorted(
        rng.sample(range(mapped_count), min(sample_size, mapped_count))
    )
    selected_set = set(selected_indices)

    selected_rows = []
    mapped_index = 0
    for row in iter_oracle_rows(model_path):
        if not is_mapped_valid_row(row):
            continue
        if mapped_index in selected_set:
            selected_rows.append(row)
        mapped_index += 1
        if (
            selected_indices
            and mapped_index > selected_indices[-1]
        ):
            break

    return {
        "total_rows": total_rows,
        "mapped_count": mapped_count,
        "unmapped_count": unmapped_count,
        "total_abs_weight": total_abs_weight,
        "selected_rows": selected_rows,
    }


def process_memory_psutil():
    try:
        import psutil
    except ImportError:
        return None

    process = psutil.Process()
    return process.memory_info()


def check_large_model(temp_dir):
    pgs_id, disease = LARGE_MODEL
    model_path = MODELS_DIR / f"{pgs_id}.txt.gz"
    match_type, registry_disease = registry_match_type(pgs_id)
    disease = disease or registry_disease

    sample_data = sample_large_model_rows(
        model_path=model_path,
        sample_size=LARGE_SAMPLE_SIZE,
        seed=SEED + 17,
    )
    selected_rows = sample_data["selected_rows"]

    vcf_path = temp_dir / f"{pgs_id}_oracle_5000.vcf.gz"
    records = make_synthetic_vcf(vcf_path, selected_rows, SEED + 23)
    records_by_position = {
        (record["chrom"], record["pos"]): record
        for record in records
    }

    oracle = compute_oracle_expected(
        selected_rows,
        records_by_position,
        sample_data["total_abs_weight"],
        total_rows=sample_data["total_rows"],
        unmapped_variants=sample_data["unmapped_count"],
    )

    from app.modules.wes_analysis.prs import model_cache
    from app.modules.wes_analysis.prs.model_registry import get_prs_dev_limit

    model_cache.clear_model_cache()
    gc.collect()

    psutil_before = process_memory_psutil()
    if psutil_before is None:
        import tracemalloc

        tracemalloc.start()

    started = time.perf_counter()
    cached_model = model_cache.get_prs_model(disease)
    load_seconds = time.perf_counter() - started

    psutil_after = process_memory_psutil()
    if psutil_before is None:
        current_bytes, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        memory_label = "tracemalloc (Python allocations only, NOT process RSS)"
        memory_line = (
            f"  {memory_label}: current={current_bytes / (1024 * 1024):.2f} MiB "
            f"peak_after_load={peak_bytes / (1024 * 1024):.2f} MiB"
        )
    else:
        rss_mib = psutil_after.rss / (1024 * 1024)
        peak_attr = getattr(psutil_after, "peak_wset", None)
        peak_text = (
            f" peak_wset={peak_attr / (1024 * 1024):.2f} MiB"
            if peak_attr is not None
            else ""
        )
        memory_label = "psutil process memory after load"
        memory_line = (
            f"  {memory_label}: rss={rss_mib:.2f} MiB{peak_text}"
        )

    started = time.perf_counter()
    actual_result = run_real_pipeline(
        model_path=model_path,
        disease=disease,
        match_type=match_type,
        vcf_path=vcf_path,
    )
    pipeline_seconds = time.perf_counter() - started

    cached_after = model_cache.get_prs_model(disease)
    cache_key = (disease, get_prs_dev_limit())
    cache_entries = list(model_cache._MODEL_CACHE.keys())
    cache_keeps_variants = (
        cache_key in model_cache._MODEL_CACHE
        and cached_after is cached_model
        and len(cached_after.get("variants", []))
        == sample_data["total_rows"]
    )

    print(
        f"\n{pgs_id}: total_rows={sample_data['total_rows']} "
        f"mapped_sites={sample_data['mapped_count']} "
        f"sampled_sites={len(selected_rows)} "
        f"ambiguous_sites="
        f"{sum(1 for v in oracle['per_variant'] if v['status'] == 'AMBIGUOUS')} "
        f"missing_genotypes="
        f"{sum(1 for v in oracle['per_variant'] if v['status'] == 'MISSING')} "
        f"reversed_sites="
        f"{sum(1 for v in oracle['per_variant'] if v['reversed'])}"
    )

    extra_lines = [
        f"  model_load_seconds: {load_seconds:.6f}",
        memory_line,
        f"  full_pipeline_seconds: {pipeline_seconds:.6f}",
        f"  model_cache_keeps_1297046_variants: {cache_keeps_variants}",
        f"  model_cache_entries: {len(cache_entries)} keys={cache_entries}",
    ]

    return report_comparison(
        pgs_id,
        f"{pgs_id} / {disease} / {match_type} / 5000 random sites",
        oracle,
        actual_result,
        extra_lines=extra_lines,
    )


# ----------------------------------------------------------------------
# Zero-overlap VCF against a real model
# ----------------------------------------------------------------------

def check_zero_overlap(temp_dir):
    pgs_id, disease = SMALL_MODELS[0]
    model_path = MODELS_DIR / f"{pgs_id}.txt.gz"
    match_type, registry_disease = registry_match_type(pgs_id)
    disease = disease or registry_disease

    vcf_path = temp_dir / "zero_overlap.vcf.gz"
    with gzip.open(
        vcf_path,
        "wt",
        encoding="utf-8",
        newline="\n",
    ) as file:
        file.write("##fileformat=VCFv4.2\n")
        file.write("##reference=GRCh38\n")
        file.write(
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\t"
            f"FORMAT\t{SAMPLE_ID}\n"
        )
        file.write(
            f"22\t1000000\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\n"
        )
        file.write(
            f"22\t2000000\t.\tC\tT\t.\tPASS\t.\tGT\t1/1\n"
        )

    print(f"\n[ZERO-OVERLAP VCF vs {pgs_id} / {disease}]")

    try:
        result = run_real_pipeline(
            model_path=model_path,
            disease=disease,
            match_type=match_type,
            vcf_path=vcf_path,
        )
    except Exception as exc:
        print(f"  RAISED {type(exc).__name__}: {exc}")
        return False

    status = result.get("status")
    message = result.get("message")
    qc = result.get("qc") or {}
    print(f"  status={status}")
    print(f"  build_status={result.get('build_status')}")
    print(f"  prs={result.get('prs')!r}")
    print(f"  qc_status={qc.get('status')} n_scored={qc.get('n_scored')}")
    print(f"  message={message}")

    ok = (
        status == "INSUFFICIENT_COVERAGE"
        and bool(message)
        and result.get("prs") is None
    )
    print(f"  pass={ok}")
    return ok


def print_summary_table(summaries):
    print("\nFINAL SUMMARY TABLE (expected vs actual)")
    print(
        "model | status | prs exp/act | n_scored exp/act | "
        "weight_fraction exp/act | excluded_* exp/act | match"
    )

    for model_id in [
        "PGS000004",
        "PGS000019",
        "PGS000025",
        "PGS003020",
        "PGS005336",
    ]:
        summary = summaries.get(model_id)
        if summary is None:
            continue

        expected = summary["expected"]
        actual = summary["actual"]
        mismatched = [
            field
            for field, matched in summary["matches"].items()
            if not matched
        ]

        excluded_expected = {
            field: expected[field]
            for field in EXCLUDED_FIELDS
        }
        excluded_actual = {
            field: actual[field]
            for field in EXCLUDED_FIELDS
        }

        match_text = "YES" if summary["all_match"] else (
            "NO(" + ",".join(mismatched) + ")"
        )

        print(
            f"{model_id} | {summary['status']} | "
            f"{expected['prs']!r}/{actual['prs']!r} | "
            f"{expected['n_scored']}/{actual['n_scored']} | "
            f"{expected['weight_fraction']!r}/"
            f"{actual['weight_fraction']!r} | "
            f"{excluded_expected}/{excluded_actual} | "
            f"{match_text}"
        )


def main():
    temp_dir = Path(tempfile.mkdtemp(prefix="prs_real_model_check_"))
    print(f"Temporary VCF directory: {temp_dir}")

    summaries = {}

    for pgs_id, disease in SMALL_MODELS:
        summaries[pgs_id] = check_small_model(
            pgs_id,
            disease,
            temp_dir,
        )

    summaries["PGS000004"] = check_pgs000004(temp_dir)
    summaries["PGS000019"] = check_pgs000019(temp_dir)
    summaries["PGS005336"] = check_large_model(temp_dir)

    zero_overlap_ok = check_zero_overlap(temp_dir)

    print_summary_table(summaries)

    print("\nSUMMARY")
    for pgs_id in sorted(summaries):
        summary = summaries[pgs_id]
        print(
            f"  {pgs_id}: "
            f"{'PASS' if summary['all_match'] else 'FAIL'}"
        )
    print(
        f"  zero_overlap: "
        f"{'PASS' if zero_overlap_ok else 'FAIL'}"
    )

    all_models_match = all(
        summary["all_match"]
        for summary in summaries.values()
    )
    return 0 if all_models_match and zero_overlap_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
