from __future__ import annotations

import gzip
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from .normalization import (
    GenomeBuild,
    detect_genome_build,
    is_standard_chromosome,
    is_symbolic_allele,
    is_valid_sequence_allele,
    normalize_chromosome,
    normalize_variant_coordinates,
)
from .schemas import (
    GeneticVariant,
    SkippedVcfRecord,
    VcfParseResult,
    VcfSkipReason,
    Zygosity,
)

logger = logging.getLogger(__name__)


class VcfParseError(ValueError):
    """Fatal error that prevents parsing a VCF file."""


@dataclass
class VcfParseOptions:
    sample: str | None = None
    require_pass: bool = True
    min_depth: int | None = None
    min_genotype_quality: int | None = None


@dataclass(frozen=True)
class ParsedGenotype:
    alleles: tuple[int | None, ...]
    phased: bool


def parse_genotype(gt: str | None) -> ParsedGenotype | None:
    """
    Parse a VCF GT string into allele indices and phase flag.

    Supports haploid and diploid genotypes with ``/`` or ``|`` separators.
    ``.`` represents a missing allele. Returns None for absent, empty, or
    malformed GT values (including mixed separators).
    """

    if gt is None:
        return None
    value = gt.strip()
    if not value:
        return None
    if "|" in value and "/" in value:
        return None

    if "|" in value:
        phased = True
        raw_alleles = value.split("|")
    else:
        phased = False
        raw_alleles = value.split("/")

    if not raw_alleles:
        return None

    alleles: list[int | None] = []
    for raw_allele in raw_alleles:
        token = raw_allele.strip()
        if token == ".":
            alleles.append(None)
        elif token.isdigit():
            alleles.append(int(token))
        else:
            return None

    return ParsedGenotype(alleles=tuple(alleles), phased=phased)


def parse_info(info: str) -> dict[str, str | bool]:
    """
    Parse a VCF INFO field into key/value pairs.

    Flags without ``=`` are represented as True. ``.`` or empty input yields
    an empty dictionary.
    """

    if not info:
        return {}
    value = info.strip()
    if not value or value == ".":
        return {}

    parsed: dict[str, str | bool] = {}
    for entry in value.split(";"):
        if not entry:
            continue
        if "=" in entry:
            key, raw_value = entry.split("=", 1)
            key = key.strip()
            if key:
                parsed[key] = raw_value.strip()
        else:
            key = entry.strip()
            if key:
                parsed[key] = True
    return parsed


def _parse_csq_symbol_index(header_lines: List[str]) -> int | None:
    for line in header_lines:
        if not line.lower().startswith("##info="):
            continue
        if re.search(r"ID=CSQ(?:[,>])", line, re.IGNORECASE) is None:
            continue
        match = re.search(r'Format:\s*([^"<>]+)', line, re.IGNORECASE)
        if not match:
            continue
        fields = [field.strip() for field in match.group(1).split("|")]
        for index, field in enumerate(fields):
            if field.upper() == "SYMBOL":
                return index
    return None


def _parse_quality(value: str) -> float | None:
    if not value or value == ".":
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    if parsed != parsed or parsed in {float("inf"), float("-inf")}:
        return None
    return parsed


def _format_int(
    format_fields: List[str],
    sample_fields: List[str],
    field_name: str,
) -> int | None:
    if field_name not in format_fields:
        return None
    index = format_fields.index(field_name)
    if index >= len(sample_fields):
        return None
    raw_value = sample_fields[index].strip()
    if not raw_value or raw_value == ".":
        return None
    try:
        return int(raw_value)
    except ValueError:
        return None


def _clean_symbol(symbol: str) -> str:
    cleaned = symbol.strip()
    if cleaned in {"", ".", "-"}:
        return ""
    return cleaned


def _unique_symbols(symbols: List[str]) -> List[str]:
    unique: List[str] = []
    seen: set[str] = set()
    for raw_symbol in symbols:
        symbol = _clean_symbol(raw_symbol)
        if symbol and symbol not in seen:
            seen.add(symbol)
            unique.append(symbol)
    return unique


def _allele_matches(
    entry_allele: str,
    raw_alt: str,
    trimmed_alt: str,
) -> bool:
    candidate = entry_allele.strip().upper()
    targets = {raw_alt.strip().upper(), trimmed_alt.strip().upper()}
    return candidate in targets


def _genes_from_pipe_entries(
    value: str,
    gene_index: int,
    raw_alt: str,
    trimmed_alt: str,
    biallelic: bool,
) -> List[str]:
    entries = value.split(",")
    matched_genes: List[str] = []
    all_genes: List[str] = []

    for entry in entries:
        fields = entry.split("|")
        if len(fields) <= gene_index:
            continue
        allele_field = fields[0]
        gene_field = fields[gene_index]
        all_genes.append(gene_field)
        if _allele_matches(allele_field, raw_alt, trimmed_alt):
            matched_genes.append(gene_field)

    selected = matched_genes
    if biallelic and not matched_genes:
        selected = all_genes
    return _unique_symbols(selected)


def _extract_candidate_genes(
    info_fields: dict[str, str | bool],
    raw_alt: str,
    trimmed_alt: str,
    biallelic: bool,
    csq_symbol_index: int | None,
) -> List[str]:
    gene_value = info_fields.get("GENE")
    if isinstance(gene_value, str) and gene_value.strip():
        symbols = _unique_symbols(
            [part for part in re.split(r"[,|]", gene_value)]
        )
        if symbols:
            return symbols

    geneinfo_value = info_fields.get("GENEINFO")
    if isinstance(geneinfo_value, str) and geneinfo_value.strip():
        symbols = _unique_symbols(
            [
                entry.split(":", 1)[0]
                for entry in geneinfo_value.split("|")
            ]
        )
        if symbols:
            return symbols

    ann_value = info_fields.get("ANN")
    if isinstance(ann_value, str) and ann_value.strip():
        symbols = _genes_from_pipe_entries(
            ann_value,
            gene_index=3,
            raw_alt=raw_alt,
            trimmed_alt=trimmed_alt,
            biallelic=biallelic,
        )
        if symbols:
            return symbols

    csq_value = info_fields.get("CSQ")
    if (
        csq_symbol_index is not None
        and isinstance(csq_value, str)
        and csq_value.strip()
    ):
        symbols = _genes_from_pipe_entries(
            csq_value,
            gene_index=csq_symbol_index,
            raw_alt=raw_alt,
            trimmed_alt=trimmed_alt,
            biallelic=biallelic,
        )
        if symbols:
            return symbols

    return []


def _is_gzip_file(path: Path) -> bool:
    with path.open("rb") as probe:
        return probe.read(2) == b"\x1f\x8b"


def _open_text_stream(path: Path):
    if _is_gzip_file(path):
        return gzip.open(
            path,
            mode="rt",
            encoding="utf-8-sig",
            newline="",
        )
    return path.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    )


def parse_vcf_detailed(
    file_path: str | Path,
    options: VcfParseOptions | None = None,
) -> VcfParseResult:
    """
    Parse a VCF file line by line into normalized variants and diagnostics.

    Coordinates and alleles are normalized; reference genotypes are counted,
    and problematic records are reported in ``skipped`` rather than silently
    dropped. Genome build is detected from header evidence only and is not
    enforced.
    """

    options = options or VcfParseOptions()
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"VCF file not found: {path}")

    variants: List[GeneticVariant] = []
    skipped: List[SkippedVcfRecord] = []
    warnings: List[str] = []
    header_lines: List[str] = []

    records_read = 0
    reference_genotype_records = 0
    seen_any_nonempty = False
    seen_chrom_header = False

    samples_in_file: List[str] = []
    sample_name: str | None = None
    sample_index: int | None = None
    csq_symbol_index: int | None = None
    genome_build = GenomeBuild.UNKNOWN
    genome_build_evidence: str | None = None
    warned_nonstandard_contigs: set[str] = set()
    seen_variant_lines: Dict[tuple[str, int, str, str], int] = {}

    def add_skip(
        line_number: int,
        reason: VcfSkipReason,
        detail: str,
    ) -> None:
        skipped.append(
            SkippedVcfRecord(
                line_number=line_number,
                reason=reason,
                detail=detail,
            )
        )

    try:
        with _open_text_stream(path) as handle:
            for line_number, raw_line in enumerate(handle, start=1):
                line = raw_line.rstrip("\r\n")

                if not line.strip():
                    continue

                if not seen_any_nonempty:
                    seen_any_nonempty = True
                    if not (
                        line.startswith("##fileformat=VCF")
                        or line.startswith("#CHROM")
                    ):
                        raise VcfParseError(
                            "First non-empty line is not a VCF file "
                            "(expected ##fileformat=VCF or #CHROM)."
                        )

                if line.startswith("##"):
                    if not seen_chrom_header:
                        header_lines.append(line)
                    continue

                if line.startswith("#CHROM"):
                    if seen_chrom_header:
                        continue
                    seen_chrom_header = True
                    header_columns = line.split("\t")
                    samples_in_file = (
                        [column.strip() for column in header_columns[9:]]
                        if len(header_columns) > 9
                        else []
                    )

                    if options.sample is not None:
                        if options.sample not in samples_in_file:
                            raise VcfParseError(
                                f"Requested sample '{options.sample}' is "
                                "not present in the VCF header."
                            )
                        sample_index = 9 + samples_in_file.index(
                            options.sample
                        )
                        sample_name = options.sample
                    elif samples_in_file:
                        sample_index = 9
                        sample_name = samples_in_file[0]
                        if len(samples_in_file) > 1:
                            warning = (
                                "multiple samples in file; using first: "
                                f"{sample_name}"
                            )
                            warnings.append(warning)
                            logger.warning(warning)
                    else:
                        sample_index = None
                        sample_name = None

                    csq_symbol_index = _parse_csq_symbol_index(header_lines)
                    (
                        genome_build,
                        genome_build_evidence,
                    ) = detect_genome_build(header_lines)
                    if genome_build == GenomeBuild.UNKNOWN:
                        warning = (
                            "Genome build could not be determined from "
                            "VCF header."
                        )
                        warnings.append(warning)
                        logger.warning(warning)
                    continue

                if not seen_chrom_header:
                    raise VcfParseError(
                        "No #CHROM header line found before VCF data."
                    )

                records_read += 1
                columns = line.split("\t")

                if len(columns) < 8:
                    add_skip(
                        line_number,
                        VcfSkipReason.MALFORMED_LINE,
                        f"expected at least 8 columns, got {len(columns)}",
                    )
                    continue

                position_text = columns[1].strip()
                try:
                    position = int(position_text)
                except ValueError:
                    add_skip(
                        line_number,
                        VcfSkipReason.INVALID_POSITION,
                        "POS is not an integer",
                    )
                    continue
                if position <= 0:
                    add_skip(
                        line_number,
                        VcfSkipReason.INVALID_POSITION,
                        "POS must be positive",
                    )
                    continue

                normalized_chrom = normalize_chromosome(columns[0])
                if not normalized_chrom:
                    add_skip(
                        line_number,
                        VcfSkipReason.INVALID_CHROMOSOME,
                        "CHROM is empty or invalid",
                    )
                    continue

                if (
                    not is_standard_chromosome(normalized_chrom)
                    and normalized_chrom not in warned_nonstandard_contigs
                ):
                    warned_nonstandard_contigs.add(normalized_chrom)
                    warning = f"non-standard contig {normalized_chrom}"
                    warnings.append(warning)
                    logger.warning(warning)

                # -----------------------------------------------------
                # Genotype extraction
                # -----------------------------------------------------

                if sample_index is None or len(columns) <= sample_index:
                    add_skip(
                        line_number,
                        VcfSkipReason.NO_GENOTYPE_FIELD,
                        "no sample column available for genotype",
                    )
                    continue

                format_text = (
                    columns[8].strip() if len(columns) > 8 else ""
                )
                if not format_text or format_text == ".":
                    add_skip(
                        line_number,
                        VcfSkipReason.NO_GENOTYPE_FIELD,
                        "FORMAT column is missing or empty",
                    )
                    continue

                format_fields = format_text.split(":")
                if "GT" not in format_fields:
                    add_skip(
                        line_number,
                        VcfSkipReason.NO_GENOTYPE_FIELD,
                        "GT field not present in FORMAT",
                    )
                    continue

                gt_index = format_fields.index("GT")
                sample_text = columns[sample_index].strip()
                sample_fields = sample_text.split(":") if sample_text else []
                if gt_index >= len(sample_fields):
                    add_skip(
                        line_number,
                        VcfSkipReason.NO_GENOTYPE_FIELD,
                        "sample column is too short to contain GT",
                    )
                    continue

                gt_string = sample_fields[gt_index].strip()
                if not gt_string:
                    add_skip(
                        line_number,
                        VcfSkipReason.NO_GENOTYPE_FIELD,
                        "GT value is empty",
                    )
                    continue

                parsed_genotype = parse_genotype(gt_string)
                if parsed_genotype is None:
                    add_skip(
                        line_number,
                        VcfSkipReason.NO_GENOTYPE_FIELD,
                        "GT field is malformed",
                    )
                    continue

                alleles = parsed_genotype.alleles
                if len(alleles) > 2:
                    add_skip(
                        line_number,
                        VcfSkipReason.UNSUPPORTED_PLOIDY,
                        f"genotype ploidy {len(alleles)} is unsupported",
                    )
                    continue

                if all(allele is None for allele in alleles):
                    add_skip(
                        line_number,
                        VcfSkipReason.NO_CALL,
                        "all genotype alleles are missing",
                    )
                    continue

                if any(allele is None for allele in alleles):
                    add_skip(
                        line_number,
                        VcfSkipReason.PARTIAL_NO_CALL,
                        "some genotype alleles are missing",
                    )
                    continue

                if all(allele == 0 for allele in alleles):
                    reference_genotype_records += 1
                    continue

                # -----------------------------------------------------
                # FILTER / QUAL / FORMAT numeric fields
                # -----------------------------------------------------

                filter_text = columns[6].strip()
                if (
                    options.require_pass
                    and filter_text not in {"PASS", "."}
                ):
                    add_skip(
                        line_number,
                        VcfSkipReason.FILTER_FAILED,
                        f"FILTER={filter_text}",
                    )
                    continue

                if filter_text == "PASS":
                    filter_status = "PASS"
                elif filter_text == ".":
                    filter_status = "not_applied"
                else:
                    filter_status = filter_text

                quality = _parse_quality(columns[5].strip())
                read_depth = _format_int(
                    format_fields,
                    sample_fields,
                    "DP",
                )
                genotype_quality = _format_int(
                    format_fields,
                    sample_fields,
                    "GQ",
                )

                if (
                    options.min_depth is not None
                    and read_depth is not None
                    and read_depth < options.min_depth
                ):
                    add_skip(
                        line_number,
                        VcfSkipReason.LOW_DEPTH,
                        f"DP={read_depth} is below minimum "
                        f"{options.min_depth}",
                    )
                    continue

                if (
                    options.min_genotype_quality is not None
                    and genotype_quality is not None
                    and genotype_quality < options.min_genotype_quality
                ):
                    add_skip(
                        line_number,
                        VcfSkipReason.LOW_GENOTYPE_QUALITY,
                        f"GQ={genotype_quality} is below minimum "
                        f"{options.min_genotype_quality}",
                    )
                    continue

                # -----------------------------------------------------
                # REF / ALT validation and multiallelic expansion
                # -----------------------------------------------------

                ref_allele = columns[3].strip()
                if not is_valid_sequence_allele(ref_allele):
                    add_skip(
                        line_number,
                        VcfSkipReason.INVALID_ALLELE,
                        "REF is not a valid DNA sequence allele",
                    )
                    continue

                alt_field = columns[4].strip()
                alt_alleles = alt_field.split(",")
                multiallelic_site = len(alt_alleles) > 1
                info_fields = parse_info(columns[7].strip())

                referenced_indices = sorted(
                    {
                        allele
                        for allele in alleles
                        if allele is not None and allele != 0
                    }
                )

                source_id_text = columns[2].strip()
                source_id = (
                    None
                    if source_id_text in {"", "."}
                    else source_id_text
                )
                original_representation = (
                    f"{columns[0]}:{columns[1]}:"
                    f"{columns[3]}:{columns[4]}"
                )

                for alt_index in referenced_indices:
                    if alt_index < 1 or alt_index > len(alt_alleles):
                        add_skip(
                            line_number,
                            VcfSkipReason.INVALID_ALLELE,
                            f"genotype references ALT index {alt_index} "
                            f"but only {len(alt_alleles)} ALT allele(s) "
                            "are present",
                        )
                        continue

                    raw_alt_allele = alt_alleles[alt_index - 1].strip()

                    if is_symbolic_allele(raw_alt_allele):
                        add_skip(
                            line_number,
                            VcfSkipReason.SYMBOLIC_ALLELE,
                            f"ALT allele index {alt_index} is symbolic",
                        )
                        continue

                    if not is_valid_sequence_allele(raw_alt_allele):
                        add_skip(
                            line_number,
                            VcfSkipReason.INVALID_ALLELE,
                            f"ALT allele index {alt_index} is not a valid "
                            "DNA sequence allele",
                        )
                        continue

                    if raw_alt_allele.upper() == ref_allele.upper():
                        add_skip(
                            line_number,
                            VcfSkipReason.REF_EQUALS_ALT,
                            f"REF and ALT allele index {alt_index} are "
                            "identical",
                        )
                        continue

                    normalized = normalize_variant_coordinates(
                        normalized_chrom,
                        position,
                        ref_allele,
                        raw_alt_allele,
                    )
                    if normalized is None:
                        add_skip(
                            line_number,
                            VcfSkipReason.INVALID_ALLELE,
                            "variant coordinate normalization failed for "
                            f"ALT allele index {alt_index}",
                        )
                        continue

                    variant_key_tuple = (
                        normalized.chromosome,
                        normalized.position,
                        normalized.reference,
                        normalized.alternate,
                    )
                    if variant_key_tuple in seen_variant_lines:
                        add_skip(
                            line_number,
                            VcfSkipReason.DUPLICATE_RECORD,
                            f"duplicate variant at line {line_number}; "
                            "first seen at line "
                            f"{seen_variant_lines[variant_key_tuple]}",
                        )
                        continue
                    seen_variant_lines[variant_key_tuple] = line_number

                    if len(alleles) == 1:
                        zygosity = Zygosity.HEMIZYGOUS
                    else:
                        copies = sum(
                            1
                            for allele in alleles
                            if allele == alt_index
                        )
                        zygosity = (
                            Zygosity.HOMOZYGOUS
                            if copies == 2
                            else Zygosity.HETEROZYGOUS
                        )

                    candidate_genes = _extract_candidate_genes(
                        info_fields,
                        raw_alt=raw_alt_allele,
                        trimmed_alt=normalized.alternate,
                        biallelic=not multiallelic_site,
                        csq_symbol_index=csq_symbol_index,
                    )
                    if len(candidate_genes) == 1:
                        gene = candidate_genes[0]
                    else:
                        gene = "UNKNOWN"

                    if len(candidate_genes) > 1:
                        warning = (
                            "ambiguous gene annotation at "
                            f"{normalized.chromosome}:"
                            f"{normalized.position}: "
                            f"{', '.join(candidate_genes)}"
                        )
                        if warning not in warnings:
                            warnings.append(warning)
                            logger.warning(warning)

                    variants.append(
                        GeneticVariant(
                            gene=gene,
                            chromosome=normalized.chromosome,
                            position=normalized.position,
                            reference=normalized.reference,
                            alternate=normalized.alternate,
                            variant_name=None,
                            zygosity=zygosity,
                            source_id=source_id,
                            genotype=gt_string,
                            phased=parsed_genotype.phased,
                            quality=quality,
                            filter_status=filter_status,
                            read_depth=read_depth,
                            genotype_quality=genotype_quality,
                            multiallelic_site=multiallelic_site,
                            candidate_genes=candidate_genes,
                            original_representation=original_representation,
                        )
                    )

    except UnicodeDecodeError as exc:
        raise VcfParseError("VCF is not valid UTF-8 text") from exc

    if not seen_any_nonempty:
        raise VcfParseError("VCF file is empty.")

    if not seen_chrom_header:
        raise VcfParseError(
            "No #CHROM header line found in VCF."
        )

    result = VcfParseResult(
        variants=variants,
        genome_build=genome_build.value,
        genome_build_evidence=genome_build_evidence,
        sample_name=sample_name,
        samples_in_file=samples_in_file,
        records_read=records_read,
        reference_genotype_records=reference_genotype_records,
        skipped=skipped,
        warnings=warnings,
    )

    logger.info(
        "VCF parse summary: records_read=%d variants_returned=%d "
        "skipped=%s genome_build=%s",
        records_read,
        len(variants),
        result.skipped_counts(),
        genome_build.value,
    )

    return result


def parse_vcf(file_path: str | Path) -> List[GeneticVariant]:
    """
    Deprecated: use parse_vcf_detailed() instead.

    Backward-compatible wrapper returning only parsed variants.

    Use parse_vcf_detailed() for skip reasons, warnings, sample selection,
    and genome-build diagnostics.
    """

    return parse_vcf_detailed(file_path).variants


def determine_zygosity(genotype: str | None) -> Zygosity:
    """
    Convert a VCF genotype into a simplified zygosity classification.

    Consistent with parse_genotype: haploid alt -> HEMIZYGOUS; haploid ref
    or missing -> UNKNOWN; diploid two different alt alleles (e.g. 1/2) or
    ref+alt (e.g. 0/2) -> HETEROZYGOUS; partial no-call -> UNKNOWN; 0/0 ->
    UNKNOWN; unsupported ploidy -> UNKNOWN.
    """

    parsed = parse_genotype(genotype)
    if parsed is None:
        return Zygosity.UNKNOWN

    alleles = parsed.alleles
    if len(alleles) > 2:
        return Zygosity.UNKNOWN
    if len(alleles) == 1:
        allele = alleles[0]
        if allele is None or allele == 0:
            return Zygosity.UNKNOWN
        return Zygosity.HEMIZYGOUS
    if len(alleles) == 2:
        first, second = alleles
        if first is None or second is None:
            return Zygosity.UNKNOWN
        if first == 0 and second == 0:
            return Zygosity.UNKNOWN
        if first == second:
            return Zygosity.HOMOZYGOUS
        return Zygosity.HETEROZYGOUS
    return Zygosity.UNKNOWN
