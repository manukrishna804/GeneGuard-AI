from pathlib import Path
from typing import Dict, List, Optional, Iterable, Tuple
import gzip
import re
import subprocess
import tempfile

from .variant_matcher import normalize_chromosome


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


def _get_vcf_contig_map(vcf_path: Path) -> Dict[str, str]:
    contig_map: Dict[str, str] = {}

    for line in _read_vcf_header_lines(vcf_path):

        if not line.startswith("##contig="):
            continue

        attrs = _parse_contig_attrs(line)
        contig_id = attrs.get("id")

        if contig_id:
            contig_map[
                normalize_chromosome(contig_id)
            ] = contig_id

    return contig_map


def _merge_positions(
    positions: Iterable[Tuple[str, int]],
    gap: int = 100_000,
) -> Dict[str, List[Tuple[int, int, set[int]]]]:
    """
    Merge nearby requested positions into genomic ranges.
    """

    grouped: Dict[str, List[int]] = {}

    for chrom, pos in positions:
        grouped.setdefault(str(chrom), []).append(int(pos))

    merged: Dict[str, List[Tuple[int, int, set[int]]]] = {}

    for chrom, pos_list in grouped.items():

        sorted_positions = sorted(set(pos_list))

        if not sorted_positions:
            continue

        ranges = []

        start = sorted_positions[0]
        end = sorted_positions[0]
        requested = {sorted_positions[0]}

        for pos in sorted_positions[1:]:

            if pos - end <= gap:
                end = pos
                requested.add(pos)

            else:
                ranges.append(
                    (start, end, requested)
                )

                start = pos
                end = pos
                requested = {pos}

        ranges.append(
            (start, end, requested)
        )

        merged[chrom] = ranges

    return merged


def _windows_to_wsl_path(path: Path) -> str:
    """
    Convert a Windows path such as:

        C:\\Users\\User\\file.vcf.gz

    into:

        /mnt/c/Users/User/file.vcf.gz
    """

    absolute_path = str(path.absolute()).replace("\\", "/")

    drive = absolute_path[0].lower()
    remaining = absolute_path[2:]

    return f"/mnt/{drive}{remaining}"


def _run_bcftools(
    command: List[str],
) -> subprocess.CompletedProcess:
    """
    Run bcftools through WSL.
    """

    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=True,
        )

    except FileNotFoundError as exc:
        raise RuntimeError(
            "WSL or bcftools not found."
        ) from exc

    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"bcftools failed:\n{exc.stderr}"
        ) from exc


def parse_vcf(
    vcf_path: str,
    sample_id: Optional[str] = None,
    positions: Optional[Iterable[Tuple[str, int]]] = None,
    rsids: Optional[Iterable[str]] = None,
) -> List[Dict]:
    """
    Parse a VCF/VCF.GZ using bcftools through WSL.

    Supports:

    1. Position-based lookup
       chromosome + position

    2. RS-ID-based lookup
       rsID

    Only requested variants are returned.
    """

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

    requested_rsids = {
        str(rsid).strip()
        for rsid in (rsids or [])
        if str(rsid).strip()
    }

    variants: List[Dict] = []

    format_string = (
        "%CHROM\t%POS\t%ID\t%REF\t%ALT[\t%GT]\n"
    )

    vcf_wsl_path = _windows_to_wsl_path(path)

    # ---------------------------------------------------------
    # Position-based lookup
    # ---------------------------------------------------------

    if positions is not None:

        contig_map = _get_vcf_contig_map(path)

        mapped_positions = []

        for chrom, pos in positions:
            normalized = normalize_chromosome(chrom)
            mapped_positions.append(
                (
                    contig_map.get(normalized, str(chrom)),
                    int(pos),
                )
            )

        merged_ranges = _merge_positions(
            mapped_positions,
            gap=100_000,
        )

        requested_by_chrom: Dict[str, set] = {}

        for chrom, ranges in merged_ranges.items():
            requested_positions = set()
            for _, _, requested in ranges:
                requested_positions.update(requested)
            requested_by_chrom[str(chrom)] = requested_positions

        regions_file = tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            suffix=".txt",
            delete=False,
        )

        regions_path = Path(regions_file.name)

        try:

            with regions_file:
                for chrom, ranges in merged_ranges.items():
                    for start, end, _ in ranges:
                        regions_file.write(
                            f"{chrom}\t{start}\t{end}\n"
                        )

            command = [
                "wsl",
                "bcftools",
                "query",
                "-s",
                sample_id,
                "-f",
                format_string,
                "-R",
                _windows_to_wsl_path(regions_path),
                vcf_wsl_path,
            ]

            result = _run_bcftools(command)

            for line in result.stdout.splitlines():

                if not line.strip():
                    continue

                columns = line.split("\t")

                if len(columns) < 6:
                    continue

                chrom_value = columns[0]
                pos = int(columns[1])

                if (
                    pos
                    not in requested_by_chrom.get(
                        chrom_value,
                        set(),
                    )
                ):
                    continue

                variants.append(
                    {
                        "chrom": chrom_value,
                        "pos": pos,
                        "id": columns[2],
                        "ref": columns[3],
                        "alt": columns[4],
                        "genotype": columns[5],
                    }
                )

        finally:
            regions_path.unlink(missing_ok=True)

    # ---------------------------------------------------------
    # RS-ID-based lookup
    # ---------------------------------------------------------

    if requested_rsids:
        requested_rsids_list = sorted(requested_rsids)

        batch_size = 500

        for batch_start in range(
            0,
            len(requested_rsids_list),
            batch_size,
        ):
            batch = requested_rsids_list[
                batch_start:batch_start + batch_size
            ]

            expression = " || ".join(
                f'ID="{rsid}"'
                for rsid in batch
            )

            command = [
                "wsl",
                "bcftools",
                "query",
                "-s",
                sample_id,
                "-f",
                format_string,
                "-i",
                expression,
                vcf_wsl_path,
            ]

            result = _run_bcftools(command)

            for line in result.stdout.splitlines():
                fields = line.split("\t")

                if len(fields) < 6:
                    continue

                chrom = fields[0]
                pos = int(fields[1])
                variant_id = fields[2]
                ref = fields[3]
                alt = fields[4]
                genotype = fields[5]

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

    variants.sort(
        key=lambda x: (
            x["chrom"],
            x["pos"],
        )
    )

    return variants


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