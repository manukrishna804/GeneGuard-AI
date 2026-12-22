from __future__ import annotations

import gzip
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .normalization import (
    GenomeBuild,
    detect_genome_build,
    normalize_chromosome,
)
from .roh_data import (
    parse_header_contig_lengths,
    resolve_autosome_lengths,
)
from .schemas import (
    GeneticVariant,
    RohCandidateModel,
    RohRunModel,
    RohSummaryModel,
    VariantClassification,
    Zygosity,
)
from .variant_comparator import variant_key
from .vcf_parser import VcfParseError, parse_genotype

logger = logging.getLogger(__name__)

_AUTOSOME_IDS = frozenset(str(number) for number in range(1, 23))
_AUTOSOME_ORDER = {str(number): number for number in range(1, 23)}
_VALID_SNV_BASES = frozenset("ACGT")
_SIZE_CLASS_KEYS = ("1-2Mb", "2-5Mb", ">=5Mb")
_CANDIDATE_NOTE = (
    "Homozygous qualifying variant located within one of this "
    "parent's runs of homozygosity; consistent with autozygosity. "
    "This is not a risk calculation."
)


@dataclass(frozen=True)
class RohOptions:
    """
    Parameters for runs-of-homozygosity site extraction and calling.

    Defaults:
      sample: None (first sample in the VCF header)
      require_pass: True (FILTER must be PASS or ".")
      min_depth: None (no depth minimum)
      min_genotype_quality: None (no GQ minimum)
      min_length_bp: 1_000_000 (minimum run length, 1 Mb)
      min_sites: 25 (minimum kept sites in a run)
      max_gap_bp: 500_000 (maximum gap between consecutive kept sites)
      max_het_in_run: 0 (maximum tolerated heterozygous sites in a run)
      min_total_called_sites: 5_000 (data-sufficiency threshold)
    """

    sample: str | None = None
    require_pass: bool = True
    min_depth: int | None = None
    min_genotype_quality: int | None = None
    min_length_bp: int = 1_000_000
    min_sites: int = 25
    max_gap_bp: int = 500_000
    max_het_in_run: int = 0
    min_total_called_sites: int = 5_000

    def __post_init__(self) -> None:
        if self.min_depth is not None and self.min_depth < 0:
            raise ValueError("min_depth must be non-negative")
        if (
            self.min_genotype_quality is not None
            and self.min_genotype_quality < 0
        ):
            raise ValueError(
                "min_genotype_quality must be non-negative"
            )
        if self.min_length_bp < 1:
            raise ValueError("min_length_bp must be at least 1")
        if self.min_sites < 1:
            raise ValueError("min_sites must be at least 1")
        if self.max_gap_bp < 0:
            raise ValueError("max_gap_bp must be non-negative")
        if self.max_het_in_run < 0:
            raise ValueError("max_het_in_run must be non-negative")
        if self.min_total_called_sites < 0:
            raise ValueError(
                "min_total_called_sites must be non-negative"
            )


@dataclass
class RohSiteData:
    sites_by_chrom: dict[str, list[tuple[int, bool]]] = field(
        default_factory=dict
    )
    genome_build: str = GenomeBuild.UNKNOWN.value
    genome_build_evidence: str | None = None
    contig_lengths: dict[str, int] = field(default_factory=dict)
    sample_name: str | None = None
    total_sites_kept: int = 0
    skipped_counts: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RohRun:
    chromosome: str
    start: int
    end: int
    length_bp: int
    n_sites: int
    n_het_tolerated: int = 0


@dataclass(frozen=True)
class RohCandidate:
    gene: str | None
    variant_id: str
    condition: str | None
    run_chromosome: str
    run_start: int
    run_end: int
    run_length_bp: int
    note: str = _CANDIDATE_NOTE


@dataclass
class RohSummary:
    sample_name: str | None
    genome_build: str
    genome_build_evidence: str | None
    length_source: str | None
    autosome_length_bp: int | None
    parameters: dict[str, int | float | bool | str | None]
    runs: list[RohRun]
    total_roh_bp: int
    n_runs: int
    longest_run_bp: int
    size_class_counts: dict[str, int]
    f_roh: float | None
    f_roh_text: str | None
    f_roh_unavailable_reason: str | None
    data_sufficient: bool
    sites_kept: int
    skipped_counts: dict[str, int]
    caveats: list[str]
    warnings: list[str]

    @property
    def totals(self) -> dict[str, object]:
        return {
            "total_roh_bp": self.total_roh_bp,
            "n_runs": self.n_runs,
            "longest_run_bp": self.longest_run_bp,
            "size_class_counts": dict(self.size_class_counts),
        }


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


def _is_symbolic_alt(alt: str) -> bool:
    value = alt.strip()
    if not value:
        return True
    if value in {"*", "."}:
        return True
    if value.startswith("<") and value.endswith(">"):
        return True
    if "[" in value or "]" in value:
        return True
    return False


def _format_int(
    format_fields: list[str],
    sample_fields: list[str],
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


def read_roh_sites(
    path: str | Path,
    options: RohOptions | None = None,
) -> RohSiteData:
    """
    Stream a VCF and return biallelic autosomal SNV genotype calls for ROH.

    The reader mirrors the main VCF parser's sample selection and safe file
    handling (gzip magic bytes, UTF-8 BOM, CRLF line endings) and reuses
    ``parse_genotype``, ``normalize_chromosome`` and ``detect_genome_build``.
    Only chromosomes 1-22 with a single-base A/C/G/T REF and single ALT and
    a complete diploid genotype are kept. Homozygous calls include 0/0 and
    1/1 reference/alternate homozygotes; heterozygous calls are 0/1 or 1/0.

    Duplicate chromosome/position records with the same genotype class are
    collapsed to one. Conflicting duplicates are dropped and counted.
    Sites are emitted sorted by position per chromosome; if input positions
    move backwards within a chromosome, a warning is recorded.
    """

    options = options or RohOptions()
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"VCF file not found: {file_path}")

    header_lines: list[str] = []
    warnings: list[str] = []
    skipped: dict[str, int] = {}
    raw_sites: dict[str, list[tuple[int, bool]]] = {}
    last_position_by_chrom: dict[str, int] = {}
    unsorted_chroms: set[str] = set()
    records_read = 0

    sample_name: str | None = None
    sample_index: int | None = None
    genome_build = GenomeBuild.UNKNOWN
    genome_build_evidence: str | None = None
    contig_lengths: dict[str, int] = {}

    seen_any_nonempty = False
    seen_chrom_header = False

    def add_skip(reason: str) -> None:
        skipped[reason] = skipped.get(reason, 0) + 1

    try:
        with _open_text_stream(file_path) as handle:
            for raw_line in handle:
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
                        [
                            column.strip()
                            for column in header_columns[9:]
                        ]
                        if len(header_columns) > 9
                        else []
                    )
                    if options.sample is not None:
                        if options.sample not in samples_in_file:
                            raise VcfParseError(
                                f"Requested sample '{options.sample}' "
                                "is not present in the VCF header."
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
                        raise VcfParseError(
                            "VCF header contains no sample columns; "
                            "no genotypes are available."
                        )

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
                    contig_lengths = parse_header_contig_lengths(
                        header_lines
                    )
                    continue

                if not seen_chrom_header:
                    raise VcfParseError(
                        "No #CHROM header line found before VCF data."
                    )

                records_read += 1
                columns = line.split("\t")
                if len(columns) < 8:
                    add_skip("malformed_line")
                    continue

                normalized_chrom = normalize_chromosome(columns[0])
                if normalized_chrom is None:
                    add_skip("invalid_chromosome")
                    continue
                if normalized_chrom not in _AUTOSOME_IDS:
                    add_skip("non_autosome")
                    continue

                position_text = columns[1].strip()
                try:
                    position = int(position_text)
                except ValueError:
                    add_skip("invalid_position")
                    continue
                if position <= 0:
                    add_skip("invalid_position")
                    continue

                filter_text = columns[6].strip()
                if (
                    options.require_pass
                    and filter_text not in {"PASS", "."}
                ):
                    add_skip("filter_failed")
                    continue

                ref_allele = columns[3].strip().upper()
                alt_field = columns[4].strip()
                alt_alleles = alt_field.split(",")
                if len(alt_alleles) != 1:
                    add_skip("multiallelic")
                    continue
                alt_allele = alt_alleles[0].strip()
                if _is_symbolic_alt(alt_allele):
                    add_skip("symbolic_allele")
                    continue
                if len(ref_allele) != 1 or len(alt_allele) != 1:
                    add_skip("indel_or_mnp")
                    continue
                if (
                    ref_allele not in _VALID_SNV_BASES
                    or alt_allele.upper() not in _VALID_SNV_BASES
                ):
                    add_skip("non_acgt_snv")
                    continue
                if ref_allele == alt_allele.upper():
                    add_skip("ref_equals_alt")
                    continue

                if (
                    sample_index is None
                    or len(columns) <= sample_index
                ):
                    add_skip("no_genotype_field")
                    continue
                if len(columns) <= 8:
                    add_skip("no_genotype_field")
                    continue
                format_text = columns[8].strip()
                if not format_text or format_text == ".":
                    add_skip("no_genotype_field")
                    continue
                format_fields = format_text.split(":")
                if "GT" not in format_fields:
                    add_skip("no_genotype_field")
                    continue
                gt_index = format_fields.index("GT")
                sample_text = columns[sample_index].strip()
                sample_fields = sample_text.split(":") if sample_text else []
                if gt_index >= len(sample_fields):
                    add_skip("no_genotype_field")
                    continue
                gt_string = sample_fields[gt_index].strip()
                if not gt_string:
                    add_skip("no_genotype_field")
                    continue
                parsed_genotype = parse_genotype(gt_string)
                if parsed_genotype is None:
                    add_skip("no_genotype_field")
                    continue
                alleles = parsed_genotype.alleles
                if all(allele is None for allele in alleles):
                    add_skip("no_call")
                    continue
                if len(alleles) != 2:
                    add_skip("unsupported_ploidy")
                    continue
                if any(allele is None for allele in alleles):
                    add_skip("partial_no_call")
                    continue
                if any(
                    allele not in (0, 1)
                    for allele in alleles
                ):
                    add_skip("invalid_allele")
                    continue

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
                    add_skip("low_depth")
                    continue
                if (
                    options.min_genotype_quality is not None
                    and genotype_quality is not None
                    and genotype_quality
                    < options.min_genotype_quality
                ):
                    add_skip("low_genotype_quality")
                    continue

                is_het = alleles[0] != alleles[1]
                raw_sites.setdefault(normalized_chrom, []).append(
                    (position, is_het)
                )
                previous_position = last_position_by_chrom.get(
                    normalized_chrom
                )
                if (
                    previous_position is not None
                    and position < previous_position
                ):
                    unsorted_chroms.add(normalized_chrom)
                last_position_by_chrom[normalized_chrom] = position

    except UnicodeDecodeError as exc:
        raise VcfParseError("VCF is not valid UTF-8 text") from exc

    if not seen_any_nonempty:
        raise VcfParseError("VCF file is empty.")
    if not seen_chrom_header:
        raise VcfParseError(
            "No #CHROM header line found in VCF."
        )

    for chrom in sorted(
        unsorted_chroms, key=lambda value: _AUTOSOME_ORDER[value]
    ):
        warnings.append(
            f"VCF records for chromosome {chrom} are not sorted by "
            "position; sites were sorted before ROH analysis."
        )

    sites_by_chrom: dict[str, list[tuple[int, bool]]] = {}
    duplicate_conflicts = 0
    duplicate_collapsed = 0
    for chrom in sorted(raw_sites, key=lambda value: _AUTOSOME_ORDER[value]):
        ordered = sorted(raw_sites[chrom], key=lambda item: item[0])
        collapsed: list[tuple[int, bool]] = []
        index = 0
        while index < len(ordered):
            position = ordered[index][0]
            group: list[bool] = []
            while (
                index < len(ordered)
                and ordered[index][0] == position
            ):
                group.append(ordered[index][1])
                index += 1
            unique_states = set(group)
            if len(unique_states) == 1:
                collapsed.append((position, group[0]))
                if len(group) > 1:
                    duplicate_collapsed += len(group) - 1
            else:
                duplicate_conflicts += 1
        if collapsed:
            sites_by_chrom[chrom] = collapsed

    if duplicate_collapsed:
        skipped["duplicate_collapsed"] = duplicate_collapsed
    if duplicate_conflicts:
        skipped["duplicate_conflict"] = duplicate_conflicts
        warnings.append(
            "Conflicting duplicate genotype records were dropped at "
            f"{duplicate_conflicts} position(s)."
        )

    total_sites_kept = sum(
        len(sites) for sites in sites_by_chrom.values()
    )
    logger.info(
        "ROH site scan: records=%d sites_kept=%d build=%s",
        records_read,
        total_sites_kept,
        genome_build.value,
    )
    return RohSiteData(
        sites_by_chrom=sites_by_chrom,
        genome_build=genome_build.value,
        genome_build_evidence=genome_build_evidence,
        contig_lengths=contig_lengths,
        sample_name=sample_name,
        total_sites_kept=total_sites_kept,
        skipped_counts=skipped,
        warnings=warnings,
    )


@dataclass
class _RunState:
    first_hom: int | None = None
    last_hom: int | None = None
    het_count: int = 0
    trailing_het: int = 0
    total_sites_since_first_hom: int = 0

    def reset(self) -> None:
        self.first_hom = None
        self.last_hom = None
        self.het_count = 0
        self.trailing_het = 0
        self.total_sites_since_first_hom = 0


def find_roh_runs(
    sites_by_chrom: dict[str, list[tuple[int, bool]]],
    options: RohOptions | None = None,
) -> list[RohRun]:
    """
    Call runs of homozygosity deterministically from sorted site lists.

    Consecutive kept sites belong to the same gap-connected segment while
    adjacent positions differ by at most ``max_gap_bp``. Within a segment,
    runs are scanned left to right and contain at most
    ``max_het_in_run`` heterozygous sites. Tolerated heterozygous sites are
    internal to a run (between its first and last homozygous sites) and
    count toward ``n_sites``. When adding another heterozygous site would
    exceed the tolerance, the current run ends at its last homozygous site
    and the excess heterozygous site is a boundary excluded from both runs.
    Leading/trailing heterozygous sites are never part of a run and are not
    counted in ``n_sites``. A run's coordinates are its first through last
    homozygous site, inclusive (``length_bp = end - start + 1``), and it is
    kept only when ``length_bp >= min_length_bp`` and
    ``n_sites >= min_sites``.
    """

    options = options or RohOptions()
    runs: list[RohRun] = []

    def finalize(state: _RunState, chrom: str) -> None:
        if state.first_hom is None or state.last_hom is None:
            return
        n_sites = (
            state.total_sites_since_first_hom
            - state.trailing_het
        )
        n_het_tolerated = state.het_count - state.trailing_het
        length_bp = state.last_hom - state.first_hom + 1
        if (
            length_bp >= options.min_length_bp
            and n_sites >= options.min_sites
        ):
            runs.append(
                RohRun(
                    chromosome=chrom,
                    start=state.first_hom,
                    end=state.last_hom,
                    length_bp=length_bp,
                    n_sites=n_sites,
                    n_het_tolerated=n_het_tolerated,
                )
            )

    ordered_chroms = sorted(
        sites_by_chrom,
        key=lambda value: (
            _AUTOSOME_ORDER.get(str(value), 99),
            str(value),
        ),
    )
    for chrom in ordered_chroms:
        sites = sites_by_chrom.get(chrom) or []
        state = _RunState()
        previous_position: int | None = None
        for position, is_het in sites:
            if (
                previous_position is not None
                and (position - previous_position) > options.max_gap_bp
            ):
                finalize(state, chrom)
                state.reset()
            previous_position = position

            if is_het:
                if state.first_hom is None:
                    continue
                if state.het_count >= options.max_het_in_run:
                    finalize(state, chrom)
                    state.reset()
                    continue
                state.het_count += 1
                state.trailing_het += 1
                state.total_sites_since_first_hom += 1
            else:
                if state.first_hom is None:
                    state.first_hom = position
                    state.last_hom = position
                    state.het_count = 0
                    state.trailing_het = 0
                    state.total_sites_since_first_hom = 1
                else:
                    state.last_hom = position
                    state.trailing_het = 0
                    state.total_sites_since_first_hom += 1
        finalize(state, chrom)

    return runs


def _size_class_counts(runs: Iterable[RohRun]) -> dict[str, int]:
    counts = {key: 0 for key in _SIZE_CLASS_KEYS}
    for run in runs:
        if 1_000_000 <= run.length_bp < 2_000_000:
            counts["1-2Mb"] += 1
        elif 2_000_000 <= run.length_bp < 5_000_000:
            counts["2-5Mb"] += 1
        elif run.length_bp >= 5_000_000:
            counts[">=5Mb"] += 1
    return counts


def _format_optional_threshold(value: int | None) -> str:
    return "not set" if value is None else str(value)


def _summary_caveats(options: RohOptions) -> list[str]:
    return [
        (
            "Runs of homozygosity in a parent reflect relatedness among "
            "that parent's ancestors; they do not measure how closely "
            "the two parents are related to each other or give the "
            "child's autozygosity."
        ),
        (
            "Variant-only or exome VCFs lack genotype calls for "
            "uncovered regions, so ROH may be under-called or "
            "over-called; SNP arrays or whole-genome sequencing are "
            "more reliable."
        ),
        (
            f"Thresholds used: minimum run length "
            f"{options.min_length_bp} bp, minimum sites "
            f"{options.min_sites}, maximum gap {options.max_gap_bp} bp, "
            f"maximum tolerated heterozygous sites per run "
            f"{options.max_het_in_run}, minimum total called sites "
            f"{options.min_total_called_sites}, require PASS filter "
            f"{options.require_pass}, minimum depth "
            f"{_format_optional_threshold(options.min_depth)}, minimum "
            "GQ "
            f"{_format_optional_threshold(options.min_genotype_quality)}."
        ),
        (
            "Runs shorter than 1 Mb are not assessed under default "
            "thresholds; custom minimum length thresholds may differ."
        ),
    ]


def summarize_roh(
    runs: list[RohRun],
    site_data: RohSiteData,
    options: RohOptions | None = None,
    build: GenomeBuild | str | None = None,
) -> RohSummary:
    """
    Compute deterministic ROH totals, size classes, caveats and F_ROH.

    F_ROH is the fraction of autosome length covered by called runs. It is
    computed only when informative genotype calls meet the data-sufficiency
    threshold and autosome lengths are available from a complete VCF header
    table (preferred) or a known reference build table. Otherwise F_ROH is
    None with a recorded reason; the build is never guessed.
    """

    options = options or RohOptions()
    run_list = list(runs)
    total_roh_bp = sum(run.length_bp for run in run_list)
    n_runs = len(run_list)
    longest_run_bp = max(
        (run.length_bp for run in run_list),
        default=0,
    )
    size_class_counts = _size_class_counts(run_list)
    caveats = _summary_caveats(options)
    warnings = list(site_data.warnings)

    build_value = (
        build.value
        if isinstance(build, GenomeBuild)
        else str(build)
        if build is not None
        else site_data.genome_build
    )
    autosome_lengths, length_source = resolve_autosome_lengths(
        build_value,
        site_data.contig_lengths,
    )
    autosome_length_bp = (
        sum(autosome_lengths.values())
        if autosome_lengths is not None
        else None
    )

    data_sufficient = (
        site_data.total_sites_kept >= options.min_total_called_sites
    )
    unavailable_reasons: list[str] = []

    if autosome_length_bp is None:
        message = (
            "Autosome lengths are unavailable for the detected genome "
            "build; F_ROH was not computed."
        )
        unavailable_reasons.append(message)
        if message not in warnings:
            warnings.append(message)

    if not data_sufficient:
        message = (
            "Too few informative genotype calls for a reliable "
            "autozygosity estimate"
        )
        unavailable_reasons.append(message)
        if message not in warnings:
            warnings.append(message)

    f_roh: float | None = None
    f_roh_text: str | None = None
    f_roh_unavailable_reason: str | None = None
    if unavailable_reasons:
        f_roh_unavailable_reason = "; ".join(unavailable_reasons)
    else:
        assert autosome_length_bp is not None
        assert autosome_length_bp > 0
        f_roh = total_roh_bp / autosome_length_bp
        f_roh_text = f"{f_roh:.3f}"

    parameters: dict[str, int | float | bool | str | None] = {
        "sample": options.sample,
        "require_pass": options.require_pass,
        "min_depth": options.min_depth,
        "min_genotype_quality": (
            options.min_genotype_quality
        ),
        "min_length_bp": options.min_length_bp,
        "min_sites": options.min_sites,
        "max_gap_bp": options.max_gap_bp,
        "max_het_in_run": options.max_het_in_run,
        "min_total_called_sites": (
            options.min_total_called_sites
        ),
    }

    return RohSummary(
        sample_name=site_data.sample_name,
        genome_build=site_data.genome_build,
        genome_build_evidence=site_data.genome_build_evidence,
        length_source=length_source,
        autosome_length_bp=autosome_length_bp,
        parameters=parameters,
        runs=run_list,
        total_roh_bp=total_roh_bp,
        n_runs=n_runs,
        longest_run_bp=longest_run_bp,
        size_class_counts=size_class_counts,
        f_roh=f_roh,
        f_roh_text=f_roh_text,
        f_roh_unavailable_reason=f_roh_unavailable_reason,
        data_sufficient=data_sufficient,
        sites_kept=site_data.total_sites_kept,
        skipped_counts=dict(site_data.skipped_counts),
        caveats=caveats,
        warnings=warnings,
    )


def _qualifying_autosomal_position(
    variant: GeneticVariant,
) -> tuple[str, int] | None:
    if variant.classification not in {
        VariantClassification.PATHOGENIC,
        VariantClassification.LIKELY_PATHOGENIC,
    }:
        return None
    if variant.zygosity not in {
        Zygosity.HOMOZYGOUS,
        Zygosity.HETEROZYGOUS,
    }:
        return None
    normalized_chrom = normalize_chromosome(variant.chromosome)
    if normalized_chrom not in _AUTOSOME_IDS:
        return None
    if variant.position is None:
        return None
    return normalized_chrom, int(variant.position)


def _matching_run(
    position: int,
    runs_by_chrom: dict[str, list[RohRun]],
    chrom: str,
) -> RohRun | None:
    for run in runs_by_chrom.get(chrom, []):
        if run.start <= position <= run.end:
            return run
    return None


def roh_candidate_notes(
    parent_variants: Iterable[GeneticVariant],
    runs: Iterable[RohRun],
) -> list[RohCandidate]:
    """
    Return neutral notes for P/LP homozygous autosomal variants inside runs.

    Only homozygous qualifying variants are candidates. Heterozygous
    qualifying variants inside runs are intentionally excluded here; callers
    can count them as possible genotype conflicts via
    ``count_het_qualifying_inside_runs``.
    """

    runs_by_chrom: dict[str, list[RohRun]] = {}
    for run in runs:
        runs_by_chrom.setdefault(run.chromosome, []).append(run)
    for chrom_runs in runs_by_chrom.values():
        chrom_runs.sort(key=lambda run: (run.start, run.end))

    candidates: list[RohCandidate] = []
    seen: set[tuple[str, str, int]] = set()
    for variant in parent_variants:
        if variant.zygosity != Zygosity.HOMOZYGOUS:
            continue
        located = _qualifying_autosomal_position(variant)
        if located is None:
            continue
        chrom, position = located
        run = _matching_run(position, runs_by_chrom, chrom)
        if run is None:
            continue
        key_parts = variant_key(variant)
        if (
            not key_parts[0]
            or key_parts[1] is None
            or not key_parts[2]
            or not key_parts[3]
        ):
            continue
        variant_id = (
            f"{key_parts[0]}:{key_parts[1]}:"
            f"{key_parts[2]}:{key_parts[3]}"
        )
        dedupe_key = (variant_id, run.chromosome, run.start)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        candidates.append(
            RohCandidate(
                gene=variant.gene,
                variant_id=variant_id,
                condition=variant.condition,
                run_chromosome=run.chromosome,
                run_start=run.start,
                run_end=run.end,
                run_length_bp=run.length_bp,
                note=_CANDIDATE_NOTE,
            )
        )

    candidates.sort(
        key=lambda candidate: (
            _AUTOSOME_ORDER.get(candidate.run_chromosome, 99),
            candidate.run_start,
            candidate.variant_id,
        )
    )
    return candidates


def count_het_qualifying_inside_runs(
    parent_variants: Iterable[GeneticVariant],
    runs: Iterable[RohRun],
) -> int:
    """
    Count heterozygous P/LP autosomal variants inside called runs.

    A qualifying heterozygous variant inside a homozygous run can indicate
    a genotype or call conflict; it is reported only as a warning count and
    never as a candidate or risk calculation.
    """

    runs_by_chrom: dict[str, list[RohRun]] = {}
    for run in runs:
        runs_by_chrom.setdefault(run.chromosome, []).append(run)
    count = 0
    for variant in parent_variants:
        if variant.zygosity != Zygosity.HETEROZYGOUS:
            continue
        located = _qualifying_autosomal_position(variant)
        if located is None:
            continue
        chrom, position = located
        if _matching_run(position, runs_by_chrom, chrom) is not None:
            count += 1
    return count


def to_summary_model(
    summary: RohSummary,
    parent: str,
    candidates: Iterable[RohCandidate] | None = None,
    het_conflict_count: int = 0,
) -> RohSummaryModel:
    """Convert pure ROH output into the additive response schema model."""

    candidate_list = list(candidates or [])
    warnings = list(summary.warnings)
    if het_conflict_count > 0:
        conflict_warning = (
            f"{het_conflict_count} heterozygous qualifying variants "
            "fall inside called runs; check for genotype errors"
        )
        if conflict_warning not in warnings:
            warnings.append(conflict_warning)
    totals = {
        "total_roh_bp": summary.total_roh_bp,
        "n_runs": summary.n_runs,
        "longest_run_bp": summary.longest_run_bp,
        "size_class_counts": dict(summary.size_class_counts),
    }
    return RohSummaryModel(
        parent=parent,  # type: ignore[arg-type]
        sample_name=summary.sample_name,
        genome_build=summary.genome_build,
        genome_build_evidence=summary.genome_build_evidence,
        length_source=summary.length_source,  # type: ignore[arg-type]
        autosome_length_bp=summary.autosome_length_bp,
        parameters=dict(summary.parameters),
        runs=[
            RohRunModel(
                chromosome=run.chromosome,
                start=run.start,
                end=run.end,
                length_bp=run.length_bp,
                n_sites=run.n_sites,
                n_het_tolerated=run.n_het_tolerated,
            )
            for run in summary.runs
        ],
        total_roh_bp=summary.total_roh_bp,
        n_runs=summary.n_runs,
        longest_run_bp=summary.longest_run_bp,
        size_class_counts=dict(summary.size_class_counts),
        totals=totals,
        f_roh=summary.f_roh,
        f_roh_text=summary.f_roh_text,
        f_roh_unavailable_reason=(
            summary.f_roh_unavailable_reason
        ),
        data_sufficient=summary.data_sufficient,
        sites_kept=summary.sites_kept,
        skipped_counts=dict(summary.skipped_counts),
        candidates=[
            RohCandidateModel(
                gene=candidate.gene,
                variant_id=candidate.variant_id,
                condition=candidate.condition,
                run_chromosome=candidate.run_chromosome,
                run_start=candidate.run_start,
                run_end=candidate.run_end,
                run_length_bp=candidate.run_length_bp,
                note=candidate.note,
            )
            for candidate in candidate_list
        ],
        caveats=list(summary.caveats),
        warnings=warnings,
    )
