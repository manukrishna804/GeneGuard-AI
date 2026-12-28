"""
PART N: generate synthetic demo VCFs for real PRS models.

Run from PowerShell (repo root or backend):
    python scripts\\make_demo_vcf.py

Optional Type 2 diabetes / PGS005336 5,000-site demo file:
    python scripts\\make_demo_vcf.py --include-pgs005336

Safety / data notes:
  - No database or network access.
  - Writes only to an output folder outside the repository.
  - Every VCF contains the header comment:
        SYNTHETIC DEMO DATA, NOT A REAL PATIENT
  - Site building reuses scripts/prs_real_model_check.py builders:
    real hm_chr/hm_pos coordinates, seeded genotypes, missing
    genotypes, and reversed REF/ALT sites.
"""

import argparse
import sys
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
CALLER_CWD = Path.cwd()

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import prs_real_model_check as oracle


DEMO_HEADER_COMMENT = "SYNTHETIC DEMO DATA, NOT A REAL PATIENT"
DEMO_SAMPLE_ID = "DEMO_SAMPLE"
DEFAULT_OUTPUT_DIR = Path(r"D:\GeneGuard-demo-data")

SMALL_MODEL_SPECS = [
    {
        "pgs_id": "PGS003020",
        "builder": "synthetic",
        "row_mode": "mapped_valid",
        "seed": oracle.SEED + sum(ord(char) for char in "PGS003020"),
        "filename": "demo_PGS003020.vcf.gz",
    },
    {
        "pgs_id": "PGS000025",
        "builder": "synthetic",
        "row_mode": "mapped_valid",
        "seed": oracle.SEED + sum(ord(char) for char in "PGS000025"),
        "filename": "demo_PGS000025.vcf.gz",
    },
    {
        "pgs_id": "PGS000004",
        "builder": "pgs000004",
        "row_mode": "mapped",
        "seed": oracle.SEED + 41,
        "filename": "demo_PGS000004.vcf.gz",
    },
    {
        "pgs_id": "PGS000019",
        "builder": "pgs000019",
        "row_mode": "mapped",
        "seed": oracle.SEED + 53,
        "filename": "demo_PGS000019.vcf.gz",
    },
]


def ensure_output_outside_repo(output_dir: Path) -> None:
    resolved_repo = REPO_ROOT.resolve()
    resolved_output = output_dir.resolve()

    try:
        resolved_output.relative_to(resolved_repo)
    except ValueError:
        return

    raise SystemExit(
        "Refusing to write demo VCFs inside the repository: "
        f"{resolved_output}. Choose an output folder outside {resolved_repo}."
    )


def select_rows(spec, rows):
    if spec["row_mode"] == "mapped_valid":
        return [row for row in rows if oracle.is_mapped_valid_row(row)]
    if spec["row_mode"] == "mapped":
        return [row for row in rows if oracle.is_mapped_row(row)]
    raise ValueError(f"Unsupported row mode: {spec['row_mode']}")


def build_small_spec(base_spec):
    spec = dict(base_spec)
    pgs_id = spec["pgs_id"]
    model_path = oracle.MODELS_DIR / f"{pgs_id}.txt.gz"
    match_type, disease = oracle.registry_match_type(pgs_id)

    rows = list(oracle.iter_oracle_rows(model_path))
    selected_rows = select_rows(spec, rows)

    if spec["builder"] == "synthetic":
        records = oracle.make_synthetic_vcf(
            None,
            selected_rows,
            spec["seed"],
        )
    elif spec["builder"] == "pgs000004":
        records = oracle.make_pgs000004_vcf(
            None,
            selected_rows,
            spec["seed"],
        )
    elif spec["builder"] == "pgs000019":
        records = oracle.make_pgs000019_vcf(
            None,
            selected_rows,
            spec["seed"],
        )
    else:
        raise ValueError(f"Unsupported builder: {spec['builder']}")

    spec.update(
        {
            "model_path": model_path,
            "match_type": match_type,
            "disease": disease,
            "total_rows": len(rows),
            "selected_rows": len(selected_rows),
            "unmapped_rows": len(rows) - len(selected_rows),
            "records": records,
        }
    )
    return spec


def build_large_t2d_spec():
    pgs_id = "PGS005336"
    model_path = oracle.MODELS_DIR / f"{pgs_id}.txt.gz"
    match_type, disease = oracle.registry_match_type(pgs_id)

    sample_data = oracle.sample_large_model_rows(
        model_path=model_path,
        sample_size=oracle.LARGE_SAMPLE_SIZE,
        seed=oracle.SEED + 17,
    )
    selected_rows = sample_data["selected_rows"]
    records = oracle.make_synthetic_vcf(
        None,
        selected_rows,
        oracle.SEED + 23,
    )

    return {
        "pgs_id": pgs_id,
        "model_path": model_path,
        "match_type": match_type,
        "disease": disease,
        "total_rows": sample_data["total_rows"],
        "selected_rows": len(selected_rows),
        "unmapped_rows": sample_data["unmapped_count"],
        "records": records,
        "filename": "demo_PGS005336_5000.vcf.gz",
    }


def combine_small_model_records(small_specs):
    """
    Merge all four small-model record sets into one VCF.

    Positions are keyed by normalized chromosome + integer position.
    The first record seen (in SMALL_MODEL_SPECS order) is kept; later
    records at the same position are skipped and reported.
    """

    kept_records = []
    seen_positions = {}
    duplicates = []

    for spec in small_specs:
        pgs_id = spec["pgs_id"]
        for record in spec["records"]:
            key = (
                oracle.normalize_chromosome(record["chrom"]),
                int(record["pos"]),
            )

            if key in seen_positions:
                kept_model, kept_record = seen_positions[key]
                allele_conflict = (
                    kept_record["ref"].upper() != record["ref"].upper()
                    or kept_record["alt"].upper() != record["alt"].upper()
                )
                duplicates.append(
                    {
                        "chrom": key[0],
                        "pos": key[1],
                        "kept_model": kept_model,
                        "kept_ref": kept_record["ref"],
                        "kept_alt": kept_record["alt"],
                        "kept_rsid": kept_record["rsid"],
                        "skipped_model": pgs_id,
                        "skipped_ref": record["ref"],
                        "skipped_alt": record["alt"],
                        "skipped_rsid": record["rsid"],
                        "allele_conflict": allele_conflict,
                    }
                )
                continue

            seen_positions[key] = (pgs_id, record)
            kept_records.append(record)

    return kept_records, duplicates


def validate_vcf(vcf_path: Path, spec) -> dict:
    from app.modules.wes_analysis.prs.prs_pipeline import run_prs_pipeline

    result = run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path=str(spec["model_path"]),
        disease=spec["disease"],
        sample_id=DEMO_SAMPLE_ID,
        match_type=spec["match_type"],
    )
    qc = result.get("qc") or {}

    return {
        "file": vcf_path.name,
        "pgs_id": spec["pgs_id"],
        "disease": spec["disease"],
        "status": result.get("status"),
        "raw_prs": result.get("prs"),
        "n_scored": qc.get("n_scored"),
        "coverage": qc.get("coverage"),
        "weight_fraction": qc.get("weight_fraction"),
    }


def print_validation_table(rows):
    print("\nPIPELINE VALIDATION")
    header = (
        "file | pgs_id | disease | status | raw_prs | "
        "n_scored | coverage | weight_fraction"
    )
    print(header)
    for row in rows:
        print(
            f"{row['file']} | {row['pgs_id']} | {row['disease']} | "
            f"{row['status']} | {row['raw_prs']!r} | "
            f"{row['n_scored']!r} | {row['coverage']!r} | "
            f"{row['weight_fraction']!r}"
        )


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Generate synthetic GRCh38 demo VCFs for GeneGuard PRS models "
            "outside the repository."
        )
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help=(
            "Folder outside the repository for generated VCFs "
            f"(default: {DEFAULT_OUTPUT_DIR})"
        ),
    )
    parser.add_argument(
        "--include-pgs005336",
        action="store_true",
        help=(
            "Also generate demo_PGS005336_5000.vcf.gz using 5,000 "
            "random mapped PGS005336 sites."
        ),
    )
    parser.add_argument(
        "--no-validate",
        action="store_true",
        help="Generate VCFs without running the real PRS pipeline afterward.",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = CALLER_CWD / output_dir
    output_dir = output_dir.resolve()
    ensure_output_outside_repo(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    small_specs = [
        build_small_spec(base_spec)
        for base_spec in SMALL_MODEL_SPECS
    ]

    validation_targets = []

    print(f"Output directory: {output_dir}")
    print(f"Every VCF header comment: {DEMO_HEADER_COMMENT}")

    print("\nGENERATED PER-MODEL VCF FILES")
    for spec in small_specs:
        path = output_dir / spec["filename"]
        oracle.write_vcf_records(
            path,
            spec["records"],
            sample_id=DEMO_SAMPLE_ID,
            header_comment=DEMO_HEADER_COMMENT,
        )
        print(f"  {path}")
        print(
            f"    {spec['pgs_id']} / {spec['disease']} / "
            f"{spec['match_type']}: model_rows={spec['total_rows']} "
            f"vcf_variants={len(spec['records'])} "
            f"unmapped_rows={spec['unmapped_rows']}"
        )
        if spec["unmapped_rows"]:
            print(
                "    note: unmapped model rows have no real hm_chr/hm_pos "
                "site and are not written to the VCF."
            )
        validation_targets.append((path, [spec]))

    combined_records, duplicates = combine_small_model_records(small_specs)
    combined_path = output_dir / "demo_all_small_models.vcf.gz"
    oracle.write_vcf_records(
        combined_path,
        combined_records,
        sample_id=DEMO_SAMPLE_ID,
        header_comment=DEMO_HEADER_COMMENT,
    )

    print("\nGENERATED COMBINED VCF")
    print(f"  {combined_path}")
    print(
        f"    models={','.join(spec['pgs_id'] for spec in small_specs)} "
        f"sites={len(combined_records)} "
        f"duplicate_positions_skipped={len(duplicates)}"
    )
    if duplicates:
        print("    duplicate position report (first kept):")
        for duplicate in duplicates:
            print(
                f"      {duplicate['chrom']}:{duplicate['pos']} "
                f"kept {duplicate['kept_model']} "
                f"({duplicate['kept_rsid']}, "
                f"{duplicate['kept_ref']}>{duplicate['kept_alt']}) "
                f"skipped {duplicate['skipped_model']} "
                f"({duplicate['skipped_rsid']}, "
                f"{duplicate['skipped_ref']}>{duplicate['skipped_alt']}) "
                f"allele_conflict={duplicate['allele_conflict']}"
            )
    validation_targets.append((combined_path, small_specs))

    large_spec = None
    if args.include_pgs005336:
        large_spec = build_large_t2d_spec()
        large_path = output_dir / large_spec["filename"]
        oracle.write_vcf_records(
            large_path,
            large_spec["records"],
            sample_id=DEMO_SAMPLE_ID,
            header_comment=DEMO_HEADER_COMMENT,
        )
        print("\nGENERATED OPTIONAL LARGE-MODEL VCF")
        print(f"  {large_path}")
        print(
            f"    {large_spec['pgs_id']} / {large_spec['disease']} / "
            f"{large_spec['match_type']}: model_rows="
            f"{large_spec['total_rows']} vcf_variants="
            f"{len(large_spec['records'])} "
            f"unmapped_rows={large_spec['unmapped_rows']}"
        )
        validation_targets.append((large_path, [large_spec]))

    if not args.no_validate:
        validation_rows = []
        for vcf_path, specs in validation_targets:
            for spec in specs:
                validation_rows.append(validate_vcf(vcf_path, spec))
        print_validation_table(validation_rows)


if __name__ == "__main__":
    main()
