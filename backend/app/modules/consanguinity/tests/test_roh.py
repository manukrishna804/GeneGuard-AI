from __future__ import annotations

import gzip
import json
import time
from pathlib import Path
from typing import Any

import pytest

from app.modules.consanguinity.roh import (
    RohOptions,
    RohRun,
    count_het_qualifying_inside_runs,
    find_roh_runs,
    read_roh_sites,
    roh_candidate_notes,
    summarize_roh,
    to_summary_model,
)
from app.modules.consanguinity.roh_data import (
    AUTOSOME_LENGTHS,
    autosome_length,
    chromosome_length,
    parse_header_contig_lengths,
    resolve_autosome_lengths,
)
from app.modules.consanguinity.schemas import (
    GeneticVariant,
    RohSummaryModel,
    VariantClassification,
    Zygosity,
)
from app.modules.consanguinity.vcf_parser import VcfParseError


def _line(
    chrom: str,
    pos: int,
    *,
    ref: str = "G",
    alt: str = "A",
    flt: str = "PASS",
    info: str = "GENE=TEST",
    fmt: str = "GT",
    samples: tuple[str, ...] = ("1/1",),
) -> str:
    columns = [
        str(chrom),
        str(pos),
        ".",
        ref,
        alt,
        ".",
        flt,
        info,
        fmt,
        *samples,
    ]
    return "\t".join(columns)


def _write_vcf_file(
    path: Path,
    rows: list[str],
    *,
    reference: str | None = "GRCh38",
    extra_header: tuple[str, ...] = (),
    samples: tuple[str, ...] = ("SAMPLE",),
    gzip_mode: bool = False,
    bom: bool = False,
    crlf: bool = False,
) -> Path:
    lines = ["##fileformat=VCFv4.2"]
    if reference is not None:
        lines.append(f"##reference={reference}")
    lines.extend(extra_header)
    header = "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT"
    if samples:
        header += "\t" + "\t".join(samples)
    lines.append(header)
    lines.extend(rows)
    newline = "\r\n" if crlf else "\n"
    text = newline.join(lines) + newline
    data = text.encode("utf-8-sig" if bom else "utf-8")
    if gzip_mode:
        with gzip.open(path, "wb") as handle:
            handle.write(data)
    else:
        path.write_bytes(data)
    return path


def _synthetic_genome_rows(
    *,
    chroms: tuple[str, ...] = ("1", "2", "3"),
    start: int = 1_000_000,
    end: int = 20_000_000,
    step: int = 20_000,
    planted: tuple[str, int, int] = (
        "1",
        5_000_000,
        9_000_000,
    ),
    forced_hets: set[tuple[str, int]] | None = None,
) -> list[str]:
    forced = forced_hets or set()
    rows: list[str] = []
    for chrom in chroms:
        for index, pos in enumerate(range(start, end + 1, step)):
            in_planted = (
                chrom == planted[0]
                and planted[1] <= pos <= planted[2]
            )
            if in_planted:
                genotype = "1/1"
            elif (chrom, pos) in forced:
                genotype = "0/1"
            elif index % 4 == 0:
                genotype = "0/1"
            else:
                genotype = "0/0"
            rows.append(_line(chrom, pos, samples=(genotype,)))
    return rows


def _contig_header(
    lengths: dict[str, int],
) -> tuple[str, ...]:
    return tuple(
        f"##contig=<ID={chrom},length={length}>"
        for chrom, length in lengths.items()
    )


def _custom_contigs(length: int = 1_000_000) -> tuple[str, ...]:
    return _contig_header(
        {str(number): length for number in range(1, 23)}
    )


# ---------------------------------------------------------------------------
# Pure planted-run detection and parameter behavior
# ---------------------------------------------------------------------------


def test_planted_roh_run_detected_exactly(tmp_path: Path) -> None:
    rows = _synthetic_genome_rows(
        forced_hets={("1", 4_980_000), ("1", 9_020_000)}
    )
    vcf = _write_vcf_file(tmp_path / "synthetic_roh.vcf", rows)
    options = RohOptions()

    data = read_roh_sites(vcf, options)
    runs = find_roh_runs(data.sites_by_chrom, options)

    assert data.genome_build == "GRCh38"
    assert data.sample_name == "SAMPLE"
    assert data.total_sites_kept == 3 * 951
    assert data.skipped_counts == {}
    positions = [pos for pos, _ in data.sites_by_chrom["1"]]
    assert positions == sorted(positions)
    assert len(runs) == 1
    run = runs[0]
    assert run.chromosome == "1"
    assert run.start == 5_000_000
    assert run.end == 9_000_000
    assert run.length_bp == 4_000_001
    assert run.n_sites == 201
    assert run.n_het_tolerated == 0


def test_run_finding_is_deterministic_and_files_unchanged(
    tmp_path: Path,
) -> None:
    rows = _synthetic_genome_rows(
        chroms=("1",),
        start=1_000_000,
        end=8_000_000,
        forced_hets={("1", 4_980_000), ("1", 9_020_000)},
        planted=("1", 5_000_000, 7_000_000),
    )
    vcf = _write_vcf_file(tmp_path / "determinism.vcf", rows)
    before = vcf.read_bytes()
    options = RohOptions(
        min_length_bp=100_000,
        min_sites=5,
        min_total_called_sites=10,
    )

    first_data = read_roh_sites(vcf, options)
    first_runs = find_roh_runs(first_data.sites_by_chrom, options)
    first_summary = summarize_roh(
        first_runs,
        first_data,
        options,
        first_data.genome_build,
    )
    first_model = to_summary_model(first_summary, "parent1")

    second_data = read_roh_sites(vcf, options)
    second_runs = find_roh_runs(second_data.sites_by_chrom, options)
    second_summary = summarize_roh(
        second_runs,
        second_data,
        options,
        second_data.genome_build,
    )
    second_model = to_summary_model(second_summary, "parent2")

    assert vcf.read_bytes() == before
    assert first_model.model_dump() == {
        **second_model.model_dump(),
        "parent": "parent1",
    }


def test_min_length_min_sites_max_gap_and_het_tolerance() -> None:
    sites = {
        "1": [
            (100, False),
            (200, False),
            (1000, False),
        ]
    }
    split = find_roh_runs(
        sites,
        RohOptions(
            min_length_bp=1,
            min_sites=1,
            max_gap_bp=500,
        ),
    )
    assert [
        (run.start, run.end, run.length_bp, run.n_sites)
        for run in split
    ] == [
        (100, 200, 101, 2),
        (1000, 1000, 1, 1),
    ]

    joined = find_roh_runs(
        sites,
        RohOptions(
            min_length_bp=1,
            min_sites=1,
            max_gap_bp=800,
        ),
    )
    assert len(joined) == 1
    assert (
        joined[0].start,
        joined[0].end,
        joined[0].length_bp,
        joined[0].n_sites,
    ) == (100, 1000, 901, 3)

    assert find_roh_runs(
        sites,
        RohOptions(
            min_length_bp=1,
            min_sites=3,
            max_gap_bp=500,
        ),
    ) == []
    assert [
        (run.start, run.end)
        for run in find_roh_runs(
            sites,
            RohOptions(
                min_length_bp=101,
                min_sites=2,
                max_gap_bp=500,
            ),
        )
    ] == [(100, 200)]
    assert [
        run.start
        for run in find_roh_runs(
            sites,
            RohOptions(
                min_length_bp=1,
                min_sites=2,
                max_gap_bp=500,
            ),
        )
    ] == [100]

    het_internal = {
        "1": [
            (100, False),
            (150, True),
            (200, False),
        ]
    }
    tol_one = find_roh_runs(
        het_internal,
        RohOptions(
            min_length_bp=1,
            min_sites=1,
            max_gap_bp=100,
            max_het_in_run=1,
        ),
    )
    assert len(tol_one) == 1
    assert (
        tol_one[0].start,
        tol_one[0].end,
        tol_one[0].length_bp,
        tol_one[0].n_sites,
        tol_one[0].n_het_tolerated,
    ) == (100, 200, 101, 3, 1)
    strict = find_roh_runs(
        het_internal,
        RohOptions(
            min_length_bp=1,
            min_sites=1,
            max_gap_bp=100,
            max_het_in_run=0,
        ),
    )
    assert [
        (run.start, run.end, run.n_sites, run.n_het_tolerated)
        for run in strict
    ] == [(100, 100, 1, 0), (200, 200, 1, 0)]

    excess = {
        "1": [
            (100, False),
            (150, True),
            (200, False),
            (250, True),
            (300, True),
            (350, False),
        ]
    }
    excess_runs = find_roh_runs(
        excess,
        RohOptions(
            min_length_bp=1,
            min_sites=1,
            max_gap_bp=100,
            max_het_in_run=1,
        ),
    )
    assert [
        (run.start, run.end, run.n_sites, run.n_het_tolerated)
        for run in excess_runs
    ] == [(100, 200, 3, 1), (350, 350, 1, 0)]

    trailing = {
        "1": [(100, False), (150, True)]
    }
    trailing_runs = find_roh_runs(
        trailing,
        RohOptions(
            min_length_bp=1,
            min_sites=1,
            max_gap_bp=100,
            max_het_in_run=1,
        ),
    )
    assert [
        (run.start, run.end, run.n_sites, run.n_het_tolerated)
        for run in trailing_runs
    ] == [(100, 100, 1, 0)]


def test_runs_never_span_chromosomes_or_boundaries() -> None:
    sites = {
        "1": [(100, False), (200, False)],
        "2": [(100, False), (200, False)],
    }
    runs = find_roh_runs(
        sites,
        RohOptions(
            min_length_bp=1,
            min_sites=1,
            max_gap_bp=1000,
        ),
    )
    assert [
        (run.chromosome, run.start, run.end)
        for run in runs
    ] == [
        ("1", 100, 200),
        ("2", 100, 200),
    ]


# ---------------------------------------------------------------------------
# Filters, sample selection, duplicates, sorting, compression and encodings
# ---------------------------------------------------------------------------


def test_roh_site_filters_and_skip_counts(tmp_path: Path) -> None:
    rows = [
        _line(
            "1",
            100,
            fmt="GT:DP:GQ",
            samples=("0/0:30:99",),
        ),
        _line("1", 150, fmt="GT:DP:GQ", samples=("1/1:30:99",)),
        _line("1", 200, alt="A,T", samples=("0/1",)),
        _line("1", 300, ref="GA", alt="G", samples=("0/1",)),
        _line("1", 400, ref="AC", alt="GT", samples=("0/1",)),
        _line("1", 500, alt="<DEL>", samples=("0/1",)),
        _line("1", 600, samples=("./1",)),
        _line("1", 700, samples=("./.",)),
        _line("1", 750, samples=("1",)),
        _line("1", 800, samples=("0/1/1",)),
        _line("X", 900, samples=("0/1",)),
        _line("Y", 950, samples=("0/1",)),
        _line("M", 960, samples=("0/1",)),
        _line("1", 1000, ref="N", alt="A", samples=("0/0",)),
        _line("1", 1100, flt="LowQual", samples=("0/0",)),
        _line(
            "1",
            1200,
            fmt="GT:DP",
            samples=("0/0:5",),
        ),
        _line(
            "1",
            1300,
            fmt="GT:GQ",
            samples=("1/1:5",),
        ),
        _line("1", 1400, fmt=".", samples=("0/0",)),
        _line("1", 1500, fmt="DP", samples=("30",)),
        "1\tbadpos\t.\tG\tA\t.\tPASS\tGENE=X\tGT\t0/0",
        "1\t1600",
    ]
    vcf = _write_vcf_file(tmp_path / "filters.vcf", rows)
    data = read_roh_sites(
        vcf,
        RohOptions(
            require_pass=True,
            min_depth=10,
            min_genotype_quality=20,
        ),
    )

    assert data.sites_by_chrom == {
        "1": [(100, False), (150, False)]
    }
    assert data.total_sites_kept == 2
    counts = data.skipped_counts
    assert counts["multiallelic"] == 1
    assert counts["indel_or_mnp"] == 2
    assert counts["symbolic_allele"] == 1
    assert counts["partial_no_call"] == 1
    assert counts["no_call"] == 1
    assert counts["unsupported_ploidy"] == 2
    assert counts["non_autosome"] == 3
    assert counts["non_acgt_snv"] == 1
    assert counts["filter_failed"] == 1
    assert counts["low_depth"] == 1
    assert counts["low_genotype_quality"] == 1
    assert counts["no_genotype_field"] >= 1
    assert counts["invalid_position"] == 1
    assert counts["malformed_line"] == 1

    relaxed = read_roh_sites(
        vcf,
        RohOptions(
            require_pass=False,
            min_depth=None,
            min_genotype_quality=None,
        ),
    )
    assert (1100, False) in relaxed.sites_by_chrom["1"]
    assert (1200, False) in relaxed.sites_by_chrom["1"]
    assert (1300, False) in relaxed.sites_by_chrom["1"]


def test_sample_selection_duplicates_unsorted_and_gzip_bom_crlf(
    tmp_path: Path,
) -> None:
    rows = [
        _line("chr1", 300, samples=("0/0", "0/1")),
        _line("1", 100, samples=("0/0", "0/0")),
        _line("1", 100, samples=("0/0", "0/0")),
        _line("1", 200, samples=("0/0", "1/1")),
        _line("1", 200, samples=("0/0", "0/1")),
    ]
    vcf = _write_vcf_file(
        tmp_path / "multi.vcf",
        rows,
        samples=("S1", "S2"),
    )
    data = read_roh_sites(vcf, RohOptions(sample="S2"))
    assert data.sample_name == "S2"
    assert data.sites_by_chrom == {"1": [(100, False), (300, True)]}
    assert data.skipped_counts["duplicate_collapsed"] == 1
    assert data.skipped_counts["duplicate_conflict"] == 1
    assert any(
        "not sorted by position" in warning
        for warning in data.warnings
    )
    assert any(
        "Conflicting duplicate genotype" in warning
        for warning in data.warnings
    )

    with pytest.raises(VcfParseError) as sample_error:
        read_roh_sites(vcf, RohOptions(sample="MISSING"))
    assert "Requested sample 'MISSING'" in str(sample_error.value)

    simple_rows = [_line("1", 100, samples=("0/1",))]
    plain = _write_vcf_file(tmp_path / "plain.vcf", simple_rows)
    gz = _write_vcf_file(
        tmp_path / "encoded.vcf.gz",
        simple_rows,
        gzip_mode=True,
        bom=True,
        crlf=True,
    )
    plain_data = read_roh_sites(plain)
    gz_data = read_roh_sites(gz)
    assert gz_data.sites_by_chrom == plain_data.sites_by_chrom == {
        "1": [(100, True)]
    }
    assert gz_data.sample_name == plain_data.sample_name == "SAMPLE"


def test_no_sample_columns_and_invalid_files_raise_parser_errors(
    tmp_path: Path,
) -> None:
    no_samples = _write_vcf_file(
        tmp_path / "no_samples.vcf",
        rows=[],
        samples=(),
    )
    with pytest.raises(VcfParseError) as error:
        read_roh_sites(no_samples)
    assert "no genotypes" in str(error.value)

    empty = tmp_path / "empty.vcf"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(VcfParseError):
        read_roh_sites(empty)

    with pytest.raises(FileNotFoundError):
        read_roh_sites(tmp_path / "missing.vcf")


# ---------------------------------------------------------------------------
# Autosome length tables, summaries, size classes and caveats
# ---------------------------------------------------------------------------


def test_autosome_length_tables_and_helpers() -> None:
    assert set(AUTOSOME_LENGTHS) == {"GRCh37", "GRCh38"}
    for build in ("GRCh37", "GRCh38"):
        table = AUTOSOME_LENGTHS[build]
        assert set(table) == {
            str(number) for number in range(1, 23)
        }
        assert autosome_length(build) == sum(table.values())
        assert (
            chromosome_length(build, "chr1") == table["1"]
        )
        assert (
            chromosome_length(build, "7") == table["7"]
        )
        assert chromosome_length(build, "X") is None
    assert autosome_length("unknown") is None
    assert chromosome_length("unknown", "1") is None
    assert resolve_autosome_lengths("unknown", {}) == (None, None)


def test_summary_header_precedence_reference_table_unknown_and_insufficient(
    tmp_path: Path,
) -> None:
    two_hom_sites = [
        _line("1", 100, samples=("0/0",)),
        _line("1", 200, samples=("1/1",)),
    ]
    options = RohOptions(
        min_length_bp=1,
        min_sites=1,
        max_gap_bp=1000,
        min_total_called_sites=2,
    )

    header_vcf = _write_vcf_file(
        tmp_path / "header.vcf",
        two_hom_sites,
        reference="GRCh38",
        extra_header=_custom_contigs(1_000_000),
    )
    header_data = read_roh_sites(header_vcf, options)
    header_runs = find_roh_runs(header_data.sites_by_chrom, options)
    header_summary = summarize_roh(
        header_runs,
        header_data,
        options,
        header_data.genome_build,
    )
    assert header_summary.length_source == "vcf_header"
    assert header_summary.autosome_length_bp == 22_000_000
    assert header_summary.f_roh == pytest.approx(101 / 22_000_000)
    assert header_summary.f_roh_text == f"{101 / 22_000_000:.3f}"
    assert header_summary.data_sufficient is True

    ref_vcf = _write_vcf_file(
        tmp_path / "reference.vcf",
        two_hom_sites,
        reference="GRCh38",
    )
    ref_data = read_roh_sites(ref_vcf, options)
    ref_runs = find_roh_runs(ref_data.sites_by_chrom, options)
    ref_summary = summarize_roh(
        ref_runs,
        ref_data,
        options,
        ref_data.genome_build,
    )
    expected_length = autosome_length("GRCh38")
    assert expected_length is not None
    assert ref_summary.length_source == "reference_table"
    assert ref_summary.autosome_length_bp == expected_length
    assert ref_summary.f_roh == pytest.approx(101 / expected_length)

    unknown_vcf = _write_vcf_file(
        tmp_path / "unknown.vcf",
        two_hom_sites,
        reference=None,
    )
    unknown_data = read_roh_sites(unknown_vcf, options)
    unknown_runs = find_roh_runs(unknown_data.sites_by_chrom, options)
    unknown_summary = summarize_roh(
        unknown_runs,
        unknown_data,
        options,
        unknown_data.genome_build,
    )
    assert unknown_summary.length_source is None
    assert unknown_summary.autosome_length_bp is None
    assert unknown_summary.f_roh is None
    assert unknown_summary.f_roh_text is None
    assert (
        "Autosome lengths are unavailable"
        in (unknown_summary.f_roh_unavailable_reason or "")
    )
    assert any(
        "F_ROH was not computed" in warning
        for warning in unknown_summary.warnings
    )
    assert len(unknown_summary.runs) == 1

    insufficient_options = RohOptions(
        min_length_bp=1,
        min_sites=1,
        max_gap_bp=1000,
        min_total_called_sites=100,
    )
    insufficient_summary = summarize_roh(
        header_runs,
        header_data,
        insufficient_options,
        header_data.genome_build,
    )
    assert insufficient_summary.data_sufficient is False
    assert insufficient_summary.f_roh is None
    assert len(insufficient_summary.runs) == 1
    expected_warning = (
        "Too few informative genotype calls for a reliable "
        "autozygosity estimate"
    )
    assert expected_warning in insufficient_summary.warnings
    assert (
        expected_warning
        in (insufficient_summary.f_roh_unavailable_reason or "")
    )


def test_summary_totals_size_classes_caveats_and_no_percent() -> None:
    explicit_runs = [
        RohRun("1", 100, 1_500_099, 1_500_000, 50),
        RohRun("1", 2_000_000, 4_999_999, 3_000_000, 100),
        RohRun("1", 5_000_000, 9_999_999, 5_000_000, 200),
        RohRun("1", 10_000_000, 10_500_000, 500_001, 20),
    ]
    options = RohOptions(
        min_total_called_sites=5,
    )
    from app.modules.consanguinity.roh import RohSiteData

    site_data = RohSiteData(
        sites_by_chrom={"1": [(100, False)]},
        genome_build="GRCh38",
        sample_name="SAMPLE",
        total_sites_kept=5,
        skipped_counts={"non_autosome": 2},
        warnings=["sample warning"],
    )
    summary = summarize_roh(
        explicit_runs,
        site_data,
        options,
        "GRCh38",
    )
    assert summary.total_roh_bp == 1_500_000 + 3_000_000 + 5_000_000 + 500_001
    assert summary.n_runs == 4
    assert summary.longest_run_bp == 5_000_000
    assert summary.size_class_counts == {
        "1-2Mb": 1,
        "2-5Mb": 1,
        ">=5Mb": 1,
    }
    assert summary.sites_kept == 5
    assert summary.skipped_counts == {"non_autosome": 2}
    assert summary.warnings == ["sample warning"]
    assert len(summary.caveats) == 4
    caveat_text = " ".join(summary.caveats)
    assert "ancestors" in caveat_text
    assert "variant-only or exome" in caveat_text.lower()
    assert "Thresholds used" in caveat_text
    assert "shorter than 1 Mb" in caveat_text
    assert "minimum run length 1000000 bp" in caveat_text
    assert "minimum sites 25" in caveat_text
    all_text = json.dumps(
        {
            "parameters": summary.parameters,
            "runs": [
                {
                    "chromosome": run.chromosome,
                    "start": run.start,
                    "end": run.end,
                    "length_bp": run.length_bp,
                    "n_sites": run.n_sites,
                    "n_het_tolerated": run.n_het_tolerated,
                }
                for run in summary.runs
            ],
            "caveats": summary.caveats,
            "warnings": summary.warnings,
        }
    )
    assert "%" not in all_text
    assert "increased risk" not in all_text.lower()


# ---------------------------------------------------------------------------
# Candidate notes and heterozygous conflict warnings
# ---------------------------------------------------------------------------


def _variant(
    make_variant,
    *,
    chrom: str = "chr7",
    pos: int = 1500,
    classification: VariantClassification = (
        VariantClassification.PATHOGENIC
    ),
    zygosity: Zygosity = Zygosity.HOMOZYGOUS,
    gene: str = "CFTR",
) -> GeneticVariant:
    return make_variant(
        chromosome=chrom,
        position=pos,
        reference="G",
        alternate="A",
        classification=classification,
        zygosity=zygosity,
        gene=gene,
        condition="Cystic fibrosis",
    )


def test_roh_candidate_notes_and_het_conflict_warning(
    make_variant,
) -> None:
    runs = [
        RohRun("7", 1000, 2000, 1001, 50, 0),
        RohRun("13", 500, 900, 401, 20, 0),
    ]
    variants = [
        _variant(make_variant, chrom="7", pos=1500),
        _variant(
            make_variant,
            chrom="13",
            pos=600,
            classification=VariantClassification.LIKELY_PATHOGENIC,
        ),
        _variant(
            make_variant,
            chrom="chr7",
            pos=1750,
            zygosity=Zygosity.HETEROZYGOUS,
        ),
        _variant(
            make_variant,
            chrom="7",
            pos=1600,
            classification=VariantClassification.VUS,
        ),
        _variant(make_variant, chrom="7", pos=9000),
    ]
    candidates = roh_candidate_notes(variants, runs)
    assert len(candidates) == 2
    first = candidates[0]
    assert first.gene == "CFTR"
    assert first.variant_id.startswith("7:1500:G:A")
    assert first.condition == "Cystic fibrosis"
    assert (
        first.run_chromosome,
        first.run_start,
        first.run_end,
        first.run_length_bp,
    ) == ("7", 1000, 2000, 1001)
    assert first.note == (
        "Homozygous qualifying variant located within one of this "
        "parent's runs of homozygosity; consistent with autozygosity. "
        "This is not a risk calculation."
    )
    assert candidates[1].variant_id.startswith("13:600:G:A")

    assert count_het_qualifying_inside_runs(variants, runs) == 1

    from app.modules.consanguinity.roh import RohSiteData

    site_data = RohSiteData(
        sites_by_chrom={"7": [(1000, False)]},
        genome_build="GRCh38",
        sample_name="SAMPLE",
        total_sites_kept=5,
        skipped_counts={},
        warnings=[],
    )
    summary = summarize_roh(
        runs,
        site_data,
        RohOptions(min_total_called_sites=5),
        "GRCh38",
    )
    model = to_summary_model(
        summary,
        "parent2",
        candidates,
        count_het_qualifying_inside_runs(variants, runs),
    )
    assert isinstance(model, RohSummaryModel)
    assert model.parent == "parent2"
    assert len(model.candidates) == 2
    assert any(
        "1 heterozygous qualifying variants fall inside called runs; "
        "check for genotype errors" == warning
        for warning in model.warnings
    )
    serialized = model.model_dump(mode="json")
    assert "%" not in json.dumps(serialized)
    assert "increased risk" not in json.dumps(serialized).lower()


def test_parse_header_contig_lengths_ignores_non_autosomes() -> None:
    header = [
        "##contig=<ID=chr1,length=100>",
        '##contig=<ID=2,length="200">',
        "##contig=<ID=X,length=300>",
        "##contig=<ID=MT,length=400>",
        "##contig=<ID=3,length=bad>",
    ]
    assert parse_header_contig_lengths(header) == {
        "1": 100,
        "2": 200,
    }


def test_read_roh_sites_handles_200k_synthetic_sites_quickly(
    tmp_path: Path,
) -> None:
    # Synthetic contiguous homozygous SNV sites for a performance sanity check.
    vcf = tmp_path / "perf_200k.vcf"
    with vcf.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write("##fileformat=VCFv4.2\n")
        handle.write("##reference=GRCh38\n")
        handle.write(
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\t"
            "FORMAT\tSAMPLE\n"
        )
        for position in range(1, 200_001):
            handle.write(
                f"1\t{position}\t.\tG\tA\t.\tPASS\t"
                "GENE=TEST\tGT\t0/0\n"
            )
    started = time.perf_counter()
    data = read_roh_sites(vcf, RohOptions())
    elapsed = time.perf_counter() - started
    assert data.total_sites_kept == 200_000
    assert data.sites_by_chrom["1"][0] == (1, False)
    assert data.sites_by_chrom["1"][-1] == (200_000, False)
    assert elapsed < 10.0
