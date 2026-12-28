from pathlib import Path
from typing import Dict, List, Optional
import gzip

from .vcf_parser import normalize_genome_build


def _open_text_file(path: Path):
    """
    Open either a real gzip-compressed file or a plain-text file
    that may still have a .gz filename.
    """

    with path.open("rb") as raw_file:
        magic = raw_file.read(2)

    if magic == b"\x1f\x8b":
        return gzip.open(
            path,
            "rt",
            encoding="utf-8",
        )

    return path.open(
        "r",
        encoding="utf-8",
    )


def _field(record: Dict[str, str], key: str) -> str:
    value = record.get(key, "")
    if value is None:
        return ""
    return str(value).strip()


def _parse_position(value: str) -> Optional[int]:
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


def load_pgs_model(
    pgs_path: str,
    max_variants: Optional[int] = None,
    chromosomes: Optional[List[str]] = None,
) -> Dict:
    """
    Load a PGS Catalog scoring file.

    chromosomes:
        Optional list of chromosomes to keep, e.g. ["10"].
    """

    path = Path(pgs_path)

    if not path.exists():
        raise FileNotFoundError(
            f"PGS scoring file not found: {pgs_path}"
        )

    metadata = {}
    variants = []
    unmapped_variants = 0

    if chromosomes is not None:
        chromosomes = {str(chrom) for chrom in chromosomes}

    with _open_text_file(path) as file:

        header = None
        delimiter = None
        has_hmpos_build = False
        coordinate_source = "original"
        effective_model_build = None

        for line in file:

            line = line.rstrip("\r\n")

            if not line.strip():
                continue

            # Metadata
            if line.startswith("#"):

                metadata_line = line.strip()

                if "=" in metadata_line:

                    key, value = metadata_line.lstrip("#").split(
                        "=",
                        1,
                    )

                    metadata[key.strip()] = value.strip()

                continue

            # Scoring header
            if header is None:
                delimiter = "\t" if "\t" in line else None
                if delimiter:
                    header = [
                        column.strip()
                        for column in line.split(delimiter)
                    ]
                else:
                    header = line.split()

                # Harmonized files must use hm_chr/hm_pos only.
                # Original files continue to use chr_name/chr_position.
                has_hmpos_build = "HmPOS_build" in metadata
                coordinate_source = (
                    "harmonized" if has_hmpos_build else "original"
                )
                effective_build_value = (
                    metadata.get("HmPOS_build")
                    if has_hmpos_build
                    else metadata.get("genome_build")
                )
                effective_model_build = normalize_genome_build(
                    effective_build_value
                )
                continue

            if delimiter:
                values = [
                    value.strip()
                    for value in line.split(delimiter)
                ]
            else:
                values = line.split()

            # Some PGS files, such as legacy CAD PGS000019 files,
            # omit chr_position while keeping the column in the header.
            if len(header) == 6 and len(values) == 5:
                values = [
                    values[0],  # rsID
                    values[1],  # chr_name
                    "",        # chr_position
                    values[2],  # effect_allele
                    values[3],  # effect_weight
                    values[4],  # locus_name
                ]

            record = dict(zip(header, values))

            if has_hmpos_build:
                chrom = _field(record, "hm_chr")
                pos_value = _field(record, "hm_pos")
            else:
                chrom = _field(record, "chr_name")
                pos_value = _field(record, "chr_position")

            # Chromosome filter
            if (
                chromosomes is not None
                and chrom not in chromosomes
            ):
                continue

            pos = _parse_position(pos_value)
            unmapped = has_hmpos_build and (
                not chrom or pos is None
            )

            rsid = _field(record, "rsID")
            if not rsid:
                rsid = _field(record, "hm_rsID")

            variants.append(
                {
                    "rsid": rsid,
                    "chrom": chrom,
                    "pos": pos,
                    "effect_allele": _field(
                        record,
                        "effect_allele",
                    ),
                    "other_allele": _field(
                        record,
                        "other_allele",
                    ),
                    "beta": float(
                        _field(record, "effect_weight")
                    ),
                    "unmapped": unmapped,
                }
            )

            if unmapped:
                unmapped_variants += 1

            if (
                max_variants is not None
                and len(variants) >= max_variants
            ):
                break

        return {
            "metadata": metadata,
            "variants": variants,
            "match_type": (
                "rsid"
                if all(
                    variant.get("rsid")
                    and variant.get("pos") is None
                    for variant in variants
                )
                else "position"
            ),
            "coordinate_source": coordinate_source,
            "effective_model_build": effective_model_build,
            "unmapped_variants": unmapped_variants,
        }


if __name__ == "__main__":

    pgs_path = (
        "app/modules/wes_analysis/prs/models/"
        "PGS005336.txt.gz"
    )

    result = load_pgs_model(
        pgs_path,
        chromosomes=["10"],
        max_variants=5,
    )

    print("\nPGS Metadata:")

    for key, value in result["metadata"].items():
        print(f"{key} = {value}")

    print("\nFirst PGS variants:")

    for variant in result["variants"]:
        print(variant)
