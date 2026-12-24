from pathlib import Path
from typing import Dict, List, Optional, Iterable, Tuple
import gzip
import re

from .variant_matcher import normalize_chromosome


NO_SAMPLE_ERROR = "No sample ID was found in the uploaded VCF."
MULTI_SAMPLE_ERROR = (
    "The uploaded VCF contains multiple samples. "
    "Please upload a VCF containing one patient sample."
)


def _open_vcf_text(path: Path):
    with path.open("rb") as raw_file:
        magic = raw_file.read(2)

    if magic == b"\x1f\x8b":
        return gzip.open(
            path,
            "rt",
            encoding="utf-8",
            errors="replace",
        )

    return path.open(
        "r",
        encoding="utf-8",
        errors="replace",
    )


def _read_vcf_header_lines(path: Path) -> List[str]:
    lines: List[str] = []

    try:
        with _open_vcf_text(path) as file:
            for line in file:
                if not line.startswith("#"):
                    break
                lines.append(line.strip())
                if line.startswith("#CHROM"):
                    break
    except OSError:
        return []

    return lines


def _parse_chrom_header(line: str) -> Tuple[List[str], str]:
    fields = line.rstrip("\r\n").split("\t")

    if len(fields) < 8 or fields[0] != "#CHROM":
        raise ValueError("VCF #CHROM header line is malformed.")

    sample_columns = fields[9:] if len(fields) > 8 else []

    if len(fields) > 8 and fields[8] != "FORMAT":
        raise ValueError("VCF #CHROM header line is malformed.")

    if not sample_columns or (
        len(sample_columns) == 1 and not sample_columns[0].strip()
    ):
        raise ValueError(NO_SAMPLE_ERROR)

    if len(sample_columns) > 1:
        raise ValueError(MULTI_SAMPLE_ERROR)

    return fields, sample_columns[0].strip()


def get_vcf_sample_id(vcf_path: str | Path) -> str:
    """Return the single sample ID from the VCF #CHROM header line."""

    path = Path(vcf_path)

    for line in _read_vcf_header_lines(path):
        if line.startswith("#CHROM"):
            _, sample_id = _parse_chrom_header(line)
            return sample_id

    raise ValueError(NO_SAMPLE_ERROR)


def normalize_genome_build(value) -> Optional[str]:
    if value is None:
        return None

    text = str(value).strip().upper()

    if not text or text in {
        "NR",
        "NA",
        "N/A",
        "UNKNOWN",
        "NONE",
        ".",
    }:
        return None

    if "GRCH38" in text or "HG38" in text or "B38" in text:
        return "GRCh38"

    if "GRCH37" in text or "HG19" in text or "B37" in text:
        return "GRCh37"

    return None


def _parse_contig_attrs(line: str) -> Dict[str, str]:
    match = re.search(r"<(.+)>", line)

    if not match:
        return {}

    attrs: Dict[str, str] = {}

    for part in match.group(1).split(","):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        attrs[key.strip().lower()] = value.strip().strip('"')

    return attrs


def detect_vcf_build(vcf_path: str) -> Optional[str]:
    path = Path(vcf_path)

    if not path.exists():
        return None

    reference_build = None
    assembly_build = None
    length_build = None

    for line in _read_vcf_header_lines(path):

        if line.startswith("##reference="):
            value = line.split("=", 1)[1]
            reference_build = (
                normalize_genome_build(value)
                or reference_build
            )

        elif line.startswith("##contig="):
            attrs = _parse_contig_attrs(line)

            if assembly_build is None:
                assembly_build = normalize_genome_build(
                    attrs.get("assembly")
                )

            contig_id = attrs.get("id")
            length = attrs.get("length")

            if (
                contig_id
                and length
                and length.isdigit()
                and normalize_chromosome(contig_id) == "1"
            ):
                if int(length) == 249250621:
                    length_build = "GRCh37"
                elif int(length) == 248956422:
                    length_build = "GRCh38"

    return assembly_build or reference_build or length_build


def _extract_gt(fields: List[str]) -> str:
    format_keys = fields[8].split(":")
    try:
        gt_index = format_keys.index("GT")
    except ValueError:
        return "."

    sample_fields = fields[9].split(":")
    if gt_index >= len(sample_fields):
        return "."

    genotype = sample_fields[gt_index]
    return genotype if genotype else "."


def _parse_vcf_stream(
    vcf_path: str,
    sample_id: Optional[str],
    positions: Optional[Iterable[Tuple[str, int]]],
    rsids: Optional[Iterable[str]],
    stats: Optional[Dict[str, int]],
) -> List[Dict]:
    path = Path(vcf_path)

    if not path.exists():
        raise FileNotFoundError(
            f"VCF file not found: {vcf_path}"
        )

    if positions is None and rsids is None:
        raise ValueError(
            "positions or rsids must be provided."
        )

    if sample_id is None:
        raise ValueError(
            "sample_id is required."
        )

    requested_sample_id = str(sample_id).strip()
    if not requested_sample_id:
        raise ValueError("sample_id is required.")

    requested_rsids = {
        str(rsid).strip()
        for rsid in (rsids or [])
        if str(rsid).strip()
    }

    requested_positions = set()
    if positions is not None:
        for chrom, pos in positions:
            requested_positions.add(
                (normalize_chromosome(chrom), int(pos))
            )

    if stats is None:
        stats = {}

    stats.setdefault("records_scanned", 0)
    stats.setdefault("malformed_lines", 0)

    variants: List[Dict] = []
    header_found = False
    expected_field_count = None

    with _open_vcf_text(path) as file:
        for raw_line in file:
            line = raw_line.rstrip("\r\n")

            if not line:
                continue

            if line.startswith("#"):
                if line.startswith("#CHROM"):
                    header_fields, header_sample_id = (
                        _parse_chrom_header(line)
                    )
                    expected_field_count = len(header_fields)
                    header_found = True

                    if header_sample_id != requested_sample_id:
                        raise ValueError(
                            f"Sample {requested_sample_id!r} was not found "
                            "in the VCF header "
                            f"(found {header_sample_id!r})."
                        )
                continue

            if not header_found:
                raise ValueError(
                    "VCF header (#CHROM line) not found."
                )

            stats["records_scanned"] += 1

            try:
                fields = line.split("\t")

                if len(fields) != expected_field_count:
                    raise ValueError("unexpected column count")

                chrom = fields[0]
                pos_text = fields[1]
                variant_id = fields[2]
                ref = fields[3]
                alt = fields[4]

                if not chrom.strip() or not ref or not alt:
                    raise ValueError("missing required field")

                pos = int(pos_text)
                if pos <= 0:
                    raise ValueError("invalid position")

                normalized_chrom = normalize_chromosome(chrom)

                position_match = (
                    bool(requested_positions)
                    and (normalized_chrom, pos) in requested_positions
                )

                rsid_match = False
                if requested_rsids:
                    id_tokens = [
                        token.strip()
                        for token in variant_id.split(";")
                        if token.strip()
                    ]
                    rsid_match = any(
                        token in requested_rsids
                        for token in id_tokens
                    )

                if not (position_match or rsid_match):
                    continue

                genotype = _extract_gt(fields)

                variants.append(
                    {
                        "chrom": chrom,
                        "pos": pos,
                        "id": variant_id,
                        "ref": ref,
                        "alt": alt,
                        "genotype": genotype,
                    }
                )

            except (ValueError, IndexError):
                stats["malformed_lines"] += 1
                continue

    if not header_found:
        raise ValueError("VCF header (#CHROM line) not found.")

    variants.sort(
        key=lambda x: (
            x["chrom"],
            x["pos"],
        )
    )

    return variants


def parse_vcf(
    vcf_path: str,
    sample_id: Optional[str] = None,
    positions: Optional[Iterable[Tuple[str, int]]] = None,
    rsids: Optional[Iterable[str]] = None,
) -> List[Dict]:
    """
    Parse a VCF/VCF.GZ using a streaming pure-Python reader.

    Supports:

    1. Position-based lookup
       chromosome + position

    2. RS-ID-based lookup
       rsID

    Only requested variants are returned.
    """

    return _parse_vcf_stream(
        vcf_path=vcf_path,
        sample_id=sample_id,
        positions=positions,
        rsids=rsids,
        stats=None,
    )


def parse_vcf_with_stats(
    vcf_path: str,
    sample_id: Optional[str] = None,
    positions: Optional[Iterable[Tuple[str, int]]] = None,
    rsids: Optional[Iterable[str]] = None,
) -> Tuple[List[Dict], Dict[str, int]]:
    """Parse a VCF and also return scan/malformed-line counters."""

    stats = {
        "records_scanned": 0,
        "malformed_lines": 0,
    }
    variants = _parse_vcf_stream(
        vcf_path=vcf_path,
        sample_id=sample_id,
        positions=positions,
        rsids=rsids,
        stats=stats,
    )
    return variants, stats


if __name__ == "__main__":

    vcf_path = (
        "app/modules/wes_analysis/prs/"
        "data/chr10_1000genomes.vcf.gz"
    )

    positions = [
        ("10", 100000625),
        ("10", 100004906),
        ("10", 100005282),
        ("10", 100007243),
        ("10", 100007626),
    ]

    variants = parse_vcf(
        vcf_path,
        sample_id="HG00096",
        positions=positions,
    )

    print(
        f"\nParsed {len(variants)} variants"
    )

    for variant in variants:
        print(variant)
