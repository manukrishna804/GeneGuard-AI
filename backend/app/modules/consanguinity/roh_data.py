from __future__ import annotations

from typing import Iterable, Mapping

from .normalization import GenomeBuild, normalize_chromosome


# Autosome lengths for human chromosomes 1-22.
#
# GRCh37 values follow the GRCh37.p13 / hg19 primary assembly chromosome
# sizes (UCSC hg19 chrom.sizes and NCBI GRCh37.p13 assembly report).
# GRCh38 values follow the GRCh38.p14 / hg38 primary assembly chromosome
# sizes (UCSC hg38 chrom.sizes and NCBI GRCh38.p14 assembly report).
# Only autosomes 1-22 are included; sex chromosomes and mitochondrial
# sequence are intentionally absent.
AUTOSOME_LENGTHS: dict[str, dict[str, int]] = {
    "GRCh37": {
        "1": 249_250_621,
        "2": 243_199_373,
        "3": 198_022_430,
        "4": 191_154_276,
        "5": 180_915_260,
        "6": 171_115_067,
        "7": 159_138_663,
        "8": 146_364_022,
        "9": 141_213_431,
        "10": 135_534_747,
        "11": 135_006_516,
        "12": 133_851_895,
        "13": 115_169_878,
        "14": 107_349_540,
        "15": 102_531_392,
        "16": 90_354_753,
        "17": 81_195_210,
        "18": 78_077_248,
        "19": 59_128_983,
        "20": 63_025_520,
        "21": 48_129_895,
        "22": 51_304_566,
    },
    "GRCh38": {
        "1": 248_956_422,
        "2": 242_193_529,
        "3": 198_295_559,
        "4": 190_214_555,
        "5": 181_538_259,
        "6": 170_805_979,
        "7": 159_345_973,
        "8": 145_138_636,
        "9": 138_394_717,
        "10": 133_797_422,
        "11": 135_086_622,
        "12": 133_275_309,
        "13": 114_364_328,
        "14": 107_043_718,
        "15": 101_991_189,
        "16": 90_338_345,
        "17": 83_257_441,
        "18": 80_373_285,
        "19": 58_617_616,
        "20": 64_444_167,
        "21": 46_709_983,
        "22": 50_818_468,
    },
}

_AUTOSOME_IDS = tuple(str(number) for number in range(1, 23))


def _build_key(build: GenomeBuild | str | None) -> str | None:
    if isinstance(build, GenomeBuild):
        value = build.value
    elif build is None:
        return None
    else:
        value = str(build).strip()
    if not value:
        return None
    try:
        normalized = GenomeBuild(value)
    except ValueError:
        return None
    if normalized == GenomeBuild.UNKNOWN:
        return None
    return (
        normalized.value
        if normalized.value in AUTOSOME_LENGTHS
        else None
    )


def autosome_length(build: GenomeBuild | str | None) -> int | None:
    """Return the summed autosome length for a known build, else None."""

    key = _build_key(build)
    if key is None:
        return None
    return sum(AUTOSOME_LENGTHS[key].values())


def chromosome_length(
    build: GenomeBuild | str | None,
    chrom: str | None,
) -> int | None:
    """Return one autosome length for a known build, else None."""

    key = _build_key(build)
    if key is None:
        return None
    normalized = normalize_chromosome(chrom)
    if normalized not in _AUTOSOME_IDS:
        return None
    return AUTOSOME_LENGTHS[key].get(normalized)


def parse_header_contig_lengths(
    header_lines: Iterable[str],
) -> dict[str, int]:
    """
    Extract autosome contig lengths from ``##contig=<ID=...,length=...>``.

    Non-autosomal contigs, malformed entries and non-positive lengths are
    ignored. Only normalized autosome IDs 1-22 are returned.
    """

    lengths: dict[str, int] = {}
    for raw_line in header_lines:
        if not raw_line:
            continue
        line = str(raw_line).strip()
        if not line.lower().startswith("##contig="):
            continue
        payload = line.split("=", 1)[1].strip()
        if payload.startswith("<") and payload.endswith(">"):
            payload = payload[1:-1]
        attributes: dict[str, str] = {}
        for part in payload.split(","):
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            attributes[key.strip().lower()] = (
                value.strip().strip('"')
            )
        contig_id = attributes.get("id")
        length_text = attributes.get("length")
        if contig_id is None or length_text is None:
            continue
        normalized = normalize_chromosome(contig_id)
        if normalized not in _AUTOSOME_IDS:
            continue
        try:
            length = int(length_text.strip())
        except ValueError:
            continue
        if length <= 0:
            continue
        if normalized not in lengths:
            lengths[normalized] = length
    return lengths


def resolve_autosome_lengths(
    build: GenomeBuild | str | None,
    contig_lengths: Mapping[str, int] | None = None,
) -> tuple[dict[str, int] | None, str | None]:
    """
    Resolve autosome lengths, preferring a complete VCF header table.

    Header contig lengths for all chromosomes 1-22 take precedence and are
    recorded with source ``"vcf_header"``. Otherwise a known build uses the
    built-in reference table (``"reference_table"``). An unknown build
    without complete header lengths returns ``(None, None)``; the build is
    never guessed.
    """

    header_lengths: dict[str, int] = {}
    if contig_lengths:
        for chrom, raw_length in contig_lengths.items():
            normalized = normalize_chromosome(str(chrom))
            if normalized not in _AUTOSOME_IDS:
                continue
            if isinstance(raw_length, bool):
                continue
            try:
                length = int(raw_length)
            except (TypeError, ValueError):
                continue
            if length > 0:
                header_lengths[normalized] = length
    if all(
        chrom in header_lengths for chrom in _AUTOSOME_IDS
    ):
        return (
            {
                chrom: header_lengths[chrom]
                for chrom in _AUTOSOME_IDS
            },
            "vcf_header",
        )

    key = _build_key(build)
    if key is not None:
        return dict(AUTOSOME_LENGTHS[key]), "reference_table"
    return None, None
