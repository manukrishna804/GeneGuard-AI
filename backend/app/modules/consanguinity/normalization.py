from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Iterable


class GenomeBuild(str, Enum):
    GRCH37 = "GRCh37"
    GRCH38 = "GRCh38"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class NormalizedCoordinates:
    chromosome: str
    position: int
    reference: str
    alternate: str


_STANDARD_CHROMOSOMES = {str(number) for number in range(1, 23)} | {
    "X",
    "Y",
    "MT",
}

_BUILD_KEYWORDS: tuple[tuple[str, GenomeBuild], ...] = (
    ("grch38", GenomeBuild.GRCH38),
    ("hg38", GenomeBuild.GRCH38),
    ("grch37", GenomeBuild.GRCH37),
    ("hg19", GenomeBuild.GRCH37),
    ("b37", GenomeBuild.GRCH37),
    ("hs37d5", GenomeBuild.GRCH37),
)

_CONTIG_LENGTH_BUILDS: dict[str, GenomeBuild] = {
    "248956422": GenomeBuild.GRCH38,
    "249250621": GenomeBuild.GRCH37,
}


def normalize_chromosome(chrom: str) -> str | None:
    """
    Normalize a chromosome/contig name for comparison.

    Strips surrounding whitespace and a leading ``chr`` (case-insensitive),
    maps mitochondrial names (M/MT) to ``MT``, X/Y to uppercase, and numeric
    chromosomes 1-22 to their canonical unpadded form. Other contig names are
    returned as-is after the ``chr`` strip and are considered non-standard.
    """

    if chrom is None:
        return None

    value = str(chrom).strip()
    if not value:
        return None

    if value.lower().startswith("chr"):
        value = value[3:]

    if not value:
        return None

    upper = value.upper()
    if upper in {"M", "MT"}:
        return "MT"
    if upper == "X":
        return "X"
    if upper == "Y":
        return "Y"
    if value.isdigit():
        numeric = int(value)
        if 1 <= numeric <= 22:
            return str(numeric)
        return value

    return value


def is_standard_chromosome(norm: str) -> bool:
    """Return True for canonical chromosomes 1-22, X, Y, and MT."""
    return isinstance(norm, str) and norm in _STANDARD_CHROMOSOMES


def is_symbolic_allele(allele: str) -> bool:
    """
    Return True for symbolic or non-sequence VCF ALT representations:
    ``<...>``, ``*``, ``.``, breakends containing ``[`` or ``]``, or empty.
    """

    if allele is None:
        return True
    if not isinstance(allele, str):
        return True
    value = allele.strip()
    if not value:
        return True
    if value in {"*", "."}:
        return True
    if value.startswith("<") and value.endswith(">"):
        return True
    if "[" in value or "]" in value:
        return True
    return False


def is_valid_sequence_allele(allele: str) -> bool:
    """Return True if allele contains only A/C/G/T/N and length >= 1."""
    if not isinstance(allele, str) or not allele:
        return False
    return all(base in "ACGTN" for base in allele.upper())


def trim_alleles(pos: int, ref: str, alt: str) -> tuple[int, str, str]:
    """
    Produce a minimal VCF-style representation by trimming shared sequence
    without using a reference genome.

    Both alleles are uppercased. Shared suffix bases are trimmed first while
    both alleles have length > 1, then shared prefix bases are trimmed while
    both alleles have length > 1, incrementing ``pos`` for each prefix base
    removed. This preserves one anchor base (VCF convention).

    NOTE: True left-alignment of indels in repeat regions requires a reference
    FASTA and is NOT performed here. Equivalent indels in repeats may
    therefore still not produce equal representations.
    """

    ref_value = (ref or "").upper()
    alt_value = (alt or "").upper()

    while (
        len(ref_value) > 1
        and len(alt_value) > 1
        and ref_value[-1] == alt_value[-1]
    ):
        ref_value = ref_value[:-1]
        alt_value = alt_value[:-1]

    while (
        len(ref_value) > 1
        and len(alt_value) > 1
        and ref_value[0] == alt_value[0]
    ):
        ref_value = ref_value[1:]
        alt_value = alt_value[1:]
        pos += 1

    return pos, ref_value, alt_value


def normalize_variant_coordinates(
    chrom: str,
    pos: int,
    ref: str,
    alt: str,
) -> NormalizedCoordinates | None:
    """
    Normalize chromosome and alleles for a single sequence variant.

    Returns None if the chromosome is empty, either allele is not a valid
    sequence allele (A/C/G/T/N), or REF == ALT after uppercasing. The function
    is idempotent for valid normalized values.
    """

    normalized_chrom = normalize_chromosome(chrom)
    if normalized_chrom is None:
        return None

    if not is_valid_sequence_allele(ref) or not is_valid_sequence_allele(alt):
        return None

    ref_upper = ref.upper()
    alt_upper = alt.upper()
    if ref_upper == alt_upper:
        return None

    normalized_pos, normalized_ref, normalized_alt = trim_alleles(
        pos,
        ref_upper,
        alt_upper,
    )
    return NormalizedCoordinates(
        chromosome=normalized_chrom,
        position=normalized_pos,
        reference=normalized_ref,
        alternate=normalized_alt,
    )


def _match_build_keywords(text: str) -> tuple[set[GenomeBuild], list[str]]:
    lowered = text.lower()
    builds: set[GenomeBuild] = set()
    matched_keywords: list[str] = []
    for keyword, build in _BUILD_KEYWORDS:
        if keyword in lowered:
            builds.add(build)
            matched_keywords.append(keyword)
    return builds, matched_keywords


def _parse_contig_attributes(line: str) -> dict[str, str]:
    if "=" not in line:
        return {}
    payload = line.split("=", 1)[1].strip()
    if payload.startswith("<") and payload.endswith(">"):
        payload = payload[1:-1]
    attributes: dict[str, str] = {}
    for part in payload.split(","):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        attributes[key.strip().lower()] = value.strip().strip('"')
    return attributes


def detect_genome_build(
    header_lines: Iterable[str],
) -> tuple[GenomeBuild, str | None]:
    """
    Infer genome build from VCF header lines using explicit evidence only.

    Evidence priority:
      a. ``##reference=`` / ``##assembly=`` build keywords
      b. ``##contig=<ID=1|chr1,length=...>`` known chromosome-1 lengths
      c. ``##contig=<...,assembly=...>`` build keywords
    Conflicting indicators return UNKNOWN with "conflicting build indicators".
    Coordinates are never used to guess the build.
    """

    reference_lines: list[str] = []
    contig_lines: list[str] = []
    for raw_line in header_lines:
        if not raw_line:
            continue
        line = str(raw_line).strip()
        lowered = line.lower()
        if lowered.startswith("##reference=") or lowered.startswith("##assembly="):
            reference_lines.append(line)
        elif lowered.startswith("##contig="):
            contig_lines.append(line)

    # a. reference/assembly header lines
    reference_builds: set[GenomeBuild] = set()
    reference_keywords: list[str] = []
    for line in reference_lines:
        builds, keywords = _match_build_keywords(line)
        reference_builds.update(builds)
        reference_keywords.extend(keywords)

    parsed_contigs = [
        _parse_contig_attributes(line) for line in contig_lines
    ]

    # b. chromosome 1 contig length
    length_builds: set[GenomeBuild] = set()
    length_evidence: list[str] = []
    for attributes in parsed_contigs:
        contig_id = attributes.get("id")
        length = attributes.get("length")
        if contig_id is None or length is None:
            continue
        if normalize_chromosome(contig_id) != "1":
            continue
        build = _CONTIG_LENGTH_BUILDS.get(length)
        if build is not None:
            length_builds.add(build)
            length_evidence.append(
                f"contig 1 length {length} matches {build.value}"
            )

    # c. contig assembly attributes
    assembly_builds: set[GenomeBuild] = set()
    assembly_keywords: list[str] = []
    for attributes in parsed_contigs:
        assembly = attributes.get("assembly")
        if not assembly:
            continue
        builds, keywords = _match_build_keywords(assembly)
        assembly_builds.update(builds)
        assembly_keywords.extend(keywords)

    all_builds = reference_builds | length_builds | assembly_builds
    if len(all_builds) > 1:
        return GenomeBuild.UNKNOWN, "conflicting build indicators"
    if not all_builds:
        return GenomeBuild.UNKNOWN, None

    build = next(iter(all_builds))
    if reference_builds:
        unique_keywords = sorted(set(reference_keywords))
        return (
            build,
            f"reference/assembly header matches "
            f"{', '.join(unique_keywords)} ({build.value})",
        )
    if length_builds:
        return build, "; ".join(sorted(set(length_evidence)))
    unique_keywords = sorted(set(assembly_keywords))
    return (
        build,
        f"contig assembly attribute matches "
        f"{', '.join(unique_keywords)} ({build.value})",
    )


def check_build_compatibility(
    build1: GenomeBuild,
    build2: GenomeBuild,
) -> str | None:
    """
    Return a warning if builds differ or either is UNKNOWN; return None only
    when both are the same known genome build.
    """

    if build1 == GenomeBuild.UNKNOWN or build2 == GenomeBuild.UNKNOWN:
        return (
            "Genome build is unknown for one or both VCF files "
            f"({build1.value} vs {build2.value}); coordinates may not be "
            "directly comparable."
        )
    if build1 != build2:
        return (
            f"Genome builds differ ({build1.value} vs {build2.value}); "
            "coordinates may not be directly comparable."
        )
    return None
