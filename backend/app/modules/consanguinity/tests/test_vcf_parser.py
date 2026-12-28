from __future__ import annotations

import gzip
from pathlib import Path

import pytest

from app.modules.consanguinity.schemas import (
    VcfSkipReason,
    Zygosity,
)
from app.modules.consanguinity.vcf_parser import (
    ParsedGenotype,
    VcfParseError,
    VcfParseOptions,
    determine_zygosity,
    parse_genotype,
    parse_info,
    parse_vcf,
    parse_vcf_detailed,
)


# ---------------------------------------------------------------------------
# Helpers for generating small VCFs in tests
# ---------------------------------------------------------------------------

def _row(
    chrom: str = "1",
    pos: str = "100",
    id_: str = ".",
    ref: str = "A",
    alt: str = "G",
    qual: str = "50",
    flt: str = "PASS",
    info: str = ".",
    fmt: str = "GT",
    sample: str | None = "0/1",
) -> str:
    row = f"{chrom}\t{pos}\t{id_}\t{ref}\t{alt}\t{qual}\t{flt}\t{info}"
    if sample is not None:
        row += f"\t{fmt}\t{sample}"
    return row


def _build_vcf(
    rows: list[str],
    header: list[str] | tuple[str, ...] = (),
    samples: tuple[str, ...] = ("SAMPLE",),
    include_format: bool = True,
) -> str:
    lines = ["##fileformat=VCFv4.2", *header]
    columns = ["#CHROM", "POS", "ID", "REF", "ALT", "QUAL", "FILTER", "INFO"]
    if include_format:
        columns.append("FORMAT")
        columns.extend(samples)
    lines.append("\t".join(columns))
    lines.extend(rows)
    return "\n".join(lines) + "\n"


def _write_vcf(
    tmp_path: Path,
    text: str,
    name: str = "test.vcf",
) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _write_text_vcf(
    tmp_path: Path,
    rows: list[str],
    header: list[str] | tuple[str, ...] = (),
    samples: tuple[str, ...] = ("SAMPLE",),
    include_format: bool = True,
    name: str = "test.vcf",
) -> Path:
    return _write_vcf(
        tmp_path,
        _build_vcf(
            rows,
            header=header,
            samples=samples,
            include_format=include_format,
        ),
        name=name,
    )


# ---------------------------------------------------------------------------
# Existing golden behavior (updated for intentional normalization changes)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("genotype", "expected"),
    [
        ("0/1", Zygosity.HETEROZYGOUS),
        ("1|0", Zygosity.HETEROZYGOUS),
        ("1/1", Zygosity.HOMOZYGOUS),
        ("0/2", Zygosity.HETEROZYGOUS),
        ("1/2", Zygosity.HETEROZYGOUS),
        ("1", Zygosity.HEMIZYGOUS),
        ("0", Zygosity.UNKNOWN),
        (".", Zygosity.UNKNOWN),
        ("./.", Zygosity.UNKNOWN),
        ("./1", Zygosity.UNKNOWN),
        ("0/0", Zygosity.UNKNOWN),
        ("1/1/1", Zygosity.UNKNOWN),
    ],
)
def test_determine_zygosity_golden(
    genotype: str,
    expected: Zygosity,
) -> None:
    assert determine_zygosity(genotype) == expected


def test_parse_vcf_parent1_fixture_skips_reference_records(
    parent1_vcf_path: Path,
) -> None:
    variants = parse_vcf(parent1_vcf_path)

    records = [
        (
            variant.chromosome,
            variant.position,
            variant.reference,
            variant.alternate,
            variant.gene,
            variant.zygosity,
        )
        for variant in variants
    ]

    assert records == [
        ("11", 5227002, "A", "G", "UNKNOWN", Zygosity.HETEROZYGOUS),
        ("7", 117199644, "G", "A", "UNKNOWN", Zygosity.HOMOZYGOUS),
        ("1", 1234567, "G", "A", "UNKNOWN", Zygosity.HETEROZYGOUS),
    ]


def test_parse_vcf_parent2_fixture(
    parent2_vcf_path: Path,
) -> None:
    variants = parse_vcf(parent2_vcf_path)

    records = [
        (
            variant.chromosome,
            variant.position,
            variant.reference,
            variant.alternate,
            variant.gene,
            variant.zygosity,
        )
        for variant in variants
    ]

    assert records == [
        ("11", 5227002, "A", "G", "UNKNOWN", Zygosity.HETEROZYGOUS),
        ("7", 117199644, "G", "A", "UNKNOWN", Zygosity.HETEROZYGOUS),
        ("3", 178952085, "C", "T", "UNKNOWN", Zygosity.HETEROZYGOUS),
        ("1", 1234567, "G", "A", "UNKNOWN", Zygosity.HETEROZYGOUS),
    ]


def test_parse_vcf_compound_fixtures(
    parent1_compound_vcf_path: Path,
    parent2_compound_vcf_path: Path,
) -> None:
    parent1_variants = parse_vcf(parent1_compound_vcf_path)
    parent2_variants = parse_vcf(parent2_compound_vcf_path)

    assert [
        (v.chromosome, v.position, v.gene, v.zygosity)
        for v in parent1_variants
    ] == [("7", 117199644, "CFTR", Zygosity.HETEROZYGOUS)]
    assert [
        (v.chromosome, v.position, v.gene, v.zygosity)
        for v in parent2_variants
    ] == [("7", 117530975, "CFTR", Zygosity.HETEROZYGOUS)]


def test_parse_vcf_detailed_fixture_metadata(
    parent1_vcf_path: Path,
) -> None:
    result = parse_vcf_detailed(parent1_vcf_path)

    assert result.genome_build == "unknown"
    assert result.genome_build_evidence is None
    assert result.sample_name == "PARENT1"
    assert result.samples_in_file == ["PARENT1"]
    assert result.records_read == 4
    assert result.reference_genotype_records == 1
    assert len(result.variants) == 3
    assert result.skipped == []
    assert any("build" in warning.lower() for warning in result.warnings)
    assert result.variants[0].original_representation == "chr11:5227002:A:G"


def test_parse_info_flags_and_values() -> None:
    parsed = parse_info("GENE=CFTR;DB;AF=0.1")
    assert parsed == {"GENE": "CFTR", "DB": True, "AF": "0.1"}
    assert parse_info(".") == {}
    assert parse_info("") == {}


@pytest.mark.parametrize(
    ("gt", "expected"),
    [
        ("0/1", ParsedGenotype(alleles=(0, 1), phased=False)),
        ("1|0", ParsedGenotype(alleles=(1, 0), phased=True)),
        ("1", ParsedGenotype(alleles=(1,), phased=False)),
        (".", ParsedGenotype(alleles=(None,), phased=False)),
        ("./1", ParsedGenotype(alleles=(None, 1), phased=False)),
        ("0/1/1", ParsedGenotype(alleles=(0, 1, 1), phased=False)),
        ("a/b", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_genotype_helper(
    gt: str | None,
    expected: ParsedGenotype | None,
) -> None:
    assert parse_genotype(gt) == expected


# ---------------------------------------------------------------------------
# Multiallelic genotypes
# ---------------------------------------------------------------------------

def test_multiallelic_0_1_returns_only_referenced_allele(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(ref="C", alt="A,T", sample="0/1")],
    )
    result = parse_vcf_detailed(path)

    assert len(result.variants) == 1
    variant = result.variants[0]
    assert (
        variant.chromosome,
        variant.position,
        variant.reference,
        variant.alternate,
    ) == ("1", 100, "C", "A")
    assert variant.zygosity == Zygosity.HETEROZYGOUS
    assert variant.multiallelic_site is True
    assert variant.genotype == "0/1"


def test_multiallelic_1_2_returns_two_heterozygous_records(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(ref="C", alt="A,T", sample="1/2")],
    )
    result = parse_vcf_detailed(path)

    assert len(result.variants) == 2
    assert [variant.alternate for variant in result.variants] == ["A", "T"]
    for variant in result.variants:
        assert variant.zygosity == Zygosity.HETEROZYGOUS
        assert variant.multiallelic_site is True
        assert variant.genotype == "1/2"
        assert variant.position == 100


def test_multiallelic_2_2_returns_one_homozygous_record_for_allele_2(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(ref="C", alt="A,T", sample="2/2")],
    )
    result = parse_vcf_detailed(path)

    assert len(result.variants) == 1
    variant = result.variants[0]
    assert (variant.reference, variant.alternate) == ("C", "T")
    assert variant.zygosity == Zygosity.HOMOZYGOUS
    assert variant.multiallelic_site is True
    assert variant.genotype == "2/2"


# ---------------------------------------------------------------------------
# Haploid and missing genotypes
# ---------------------------------------------------------------------------

def test_haploid_alt_is_hemizygous(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(sample="1")])
    result = parse_vcf_detailed(path)

    assert len(result.variants) == 1
    variant = result.variants[0]
    assert variant.zygosity == Zygosity.HEMIZYGOUS
    assert variant.genotype == "1"
    assert variant.phased is False


def test_haploid_ref_is_counted_as_reference(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(sample="0")])
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert result.reference_genotype_records == 1
    assert result.skipped == []


def test_haploid_dot_is_no_call(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(sample=".")])
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.NO_CALL
    ]


def test_diploid_all_missing_is_no_call(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(sample="./.")])
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.NO_CALL
    ]


def test_diploid_partial_missing_is_partial_no_call(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(sample="./1")])
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.PARTIAL_NO_CALL
    ]


def test_reference_genotype_is_counted_not_returned(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(sample="0/0")])
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert result.reference_genotype_records == 1
    assert result.skipped == []


def test_triploid_genotype_is_unsupported_ploidy(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(sample="1/1/1")])
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.UNSUPPORTED_PLOIDY
    ]


def test_missing_gt_in_format_is_no_genotype_field(tmp_path: Path) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(fmt="DP", sample="10")],
    )
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.NO_GENOTYPE_FIELD
    ]


def test_sample_column_shorter_than_format_is_no_genotype_field(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(fmt="DP:GT", sample="10")],
    )
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.NO_GENOTYPE_FIELD
    ]


def test_file_without_sample_columns_skips_all_records(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(sample=None)],
        include_format=False,
    )
    result = parse_vcf_detailed(path)

    assert result.samples_in_file == []
    assert result.sample_name is None
    assert result.variants == []
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.NO_GENOTYPE_FIELD
    ]


# ---------------------------------------------------------------------------
# Invalid records
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("position", ["abc", "-5", "0"])
def test_invalid_position_skipped(
    tmp_path: Path,
    position: str,
) -> None:
    path = _write_text_vcf(tmp_path, [_row(pos=position)])
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.INVALID_POSITION
    ]


def test_too_few_columns_is_malformed_line(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, ["1\t100\t.\tA\tG"])
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.MALFORMED_LINE
    ]


def test_empty_chromosome_is_invalid_chromosome(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(chrom="")])
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.INVALID_CHROMOSOME
    ]


@pytest.mark.parametrize(
    ("ref", "alt", "expected_reason"),
    [
        ("Z", "G", VcfSkipReason.INVALID_ALLELE),
        ("C", "Z", VcfSkipReason.INVALID_ALLELE),
        ("C", "<DEL>", VcfSkipReason.SYMBOLIC_ALLELE),
        ("C", "*", VcfSkipReason.SYMBOLIC_ALLELE),
        ("A", "A", VcfSkipReason.REF_EQUALS_ALT),
        ("a", "A", VcfSkipReason.REF_EQUALS_ALT),
    ],
)
def test_invalid_or_symbolic_referenced_allele_skipped(
    tmp_path: Path,
    ref: str,
    alt: str,
    expected_reason: VcfSkipReason,
) -> None:
    path = _write_text_vcf(tmp_path, [_row(ref=ref, alt=alt, sample="0/1")])
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert [record.reason for record in result.skipped] == [
        expected_reason
    ]


def test_nonstandard_contig_kept_with_one_aggregated_warning(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [
            _row(chrom="GL000195.1", pos="100"),
            _row(chrom="GL000195.1", pos="200"),
        ],
    )
    result = parse_vcf_detailed(path)

    assert [v.chromosome for v in result.variants] == [
        "GL000195.1",
        "GL000195.1",
    ]
    assert (
        result.warnings.count("non-standard contig GL000195.1") == 1
    )


# ---------------------------------------------------------------------------
# FILTER / QUAL / depth / genotype quality
# ---------------------------------------------------------------------------

def test_filter_pass_accepted(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(flt="PASS")])
    result = parse_vcf_detailed(path)

    assert len(result.variants) == 1
    assert result.variants[0].filter_status == "PASS"


def test_filter_dot_accepted_as_not_applied(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(flt=".")])
    result = parse_vcf_detailed(path)

    assert len(result.variants) == 1
    assert result.variants[0].filter_status == "not_applied"


def test_filter_lowqual_skipped_by_default(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(flt="LowQual")])
    result = parse_vcf_detailed(path)

    assert result.variants == []
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.FILTER_FAILED
    ]


def test_filter_lowqual_accepted_when_require_pass_false(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(tmp_path, [_row(flt="LowQual")])
    result = parse_vcf_detailed(
        path,
        options=VcfParseOptions(require_pass=False),
    )

    assert len(result.variants) == 1
    assert result.variants[0].filter_status == "LowQual"


def test_min_depth_applies_only_when_dp_present(tmp_path: Path) -> None:
    path = _write_text_vcf(
        tmp_path,
        [
            _row(pos="101", fmt="GT:DP", sample="0/1:10"),
            _row(pos="102", fmt="GT:DP", sample="0/1:30"),
            _row(pos="103", fmt="GT:DP", sample="0/1:."),
        ],
    )
    result = parse_vcf_detailed(
        path,
        options=VcfParseOptions(min_depth=20),
    )

    assert [v.position for v in result.variants] == [102, 103]
    assert [v.read_depth for v in result.variants] == [30, None]
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.LOW_DEPTH
    ]


def test_min_genotype_quality_applies_only_when_gq_present(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [
            _row(pos="101", fmt="GT:GQ", sample="0/1:10"),
            _row(pos="102", fmt="GT:GQ", sample="0/1:80"),
            _row(pos="103", fmt="GT:GQ", sample="0/1:."),
        ],
    )
    result = parse_vcf_detailed(
        path,
        options=VcfParseOptions(min_genotype_quality=50),
    )

    assert [v.position for v in result.variants] == [102, 103]
    assert [v.genotype_quality for v in result.variants] == [80, None]
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.LOW_GENOTYPE_QUALITY
    ]


def test_qual_dp_gq_and_phasing_parsed(tmp_path: Path) -> None:
    path = _write_text_vcf(
        tmp_path,
        [
            _row(
                id_="rs123",
                qual="99.5",
                fmt="GT:DP:GQ",
                sample="1|0:42:38",
            )
        ],
    )
    result = parse_vcf_detailed(path)

    assert len(result.variants) == 1
    variant = result.variants[0]
    assert variant.source_id == "rs123"
    assert variant.quality == pytest.approx(99.5)
    assert variant.read_depth == 42
    assert variant.genotype_quality == 38
    assert variant.genotype == "1|0"
    assert variant.phased is True
    assert variant.filter_status == "PASS"


def test_missing_qual_dp_gq_are_none(tmp_path: Path) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(qual=".", fmt="GT:DP:GQ", sample="0/1:.:.")],
    )
    result = parse_vcf_detailed(path)

    assert len(result.variants) == 1
    variant = result.variants[0]
    assert variant.quality is None
    assert variant.read_depth is None
    assert variant.genotype_quality is None


# ---------------------------------------------------------------------------
# Gene extraction
# ---------------------------------------------------------------------------

def test_gene_from_gene_info_field(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(info="GENE=BRCA1")])
    result = parse_vcf_detailed(path)

    variant = result.variants[0]
    assert variant.gene == "BRCA1"
    assert variant.candidate_genes == ["BRCA1"]


def test_gene_priority_gene_over_geneinfo(tmp_path: Path) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(info="GENE=BRCA1;GENEINFO=CFTR:1080")],
    )
    result = parse_vcf_detailed(path)

    assert result.variants[0].gene == "BRCA1"


def test_gene_from_geneinfo_single(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row(info="GENEINFO=CFTR:1080")])
    result = parse_vcf_detailed(path)

    variant = result.variants[0]
    assert variant.gene == "CFTR"
    assert variant.candidate_genes == ["CFTR"]


def test_gene_from_geneinfo_multiple_is_unknown_with_warning(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(info="GENEINFO=CFTR:1080|HBB:3043")],
    )
    result = parse_vcf_detailed(path)

    variant = result.variants[0]
    assert variant.gene == "UNKNOWN"
    assert variant.candidate_genes == ["CFTR", "HBB"]
    assert (
        "ambiguous gene annotation at 1:100: CFTR, HBB"
        in result.warnings
    )


def test_gene_from_ann_matches_allele_on_multiallelic_site(
    tmp_path: Path,
) -> None:
    info = (
        "ANN=A|missense|HIGH|GENEA|ID1,"
        "T|stop_gained|HIGH|GENEB|ID2"
    )
    path = _write_text_vcf(
        tmp_path,
        [_row(ref="C", alt="A,T", info=info, sample="1/2")],
    )
    result = parse_vcf_detailed(path)

    by_alt = {variant.alternate: variant for variant in result.variants}
    assert by_alt["A"].gene == "GENEA"
    assert by_alt["A"].candidate_genes == ["GENEA"]
    assert by_alt["T"].gene == "GENEB"
    assert by_alt["T"].candidate_genes == ["GENEB"]


def test_gene_from_ann_matches_trimmed_allele(tmp_path: Path) -> None:
    path = _write_text_vcf(
        tmp_path,
        [
            _row(
                ref="CTG",
                alt="CAG",
                info="ANN=A|missense|HIGH|GENEX|ID1",
                sample="0/1",
            )
        ],
    )
    result = parse_vcf_detailed(path)

    variant = result.variants[0]
    assert (variant.position, variant.reference, variant.alternate) == (
        101,
        "T",
        "A",
    )
    assert variant.gene == "GENEX"


def test_gene_from_csq_uses_header_symbol_index(tmp_path: Path) -> None:
    csq_header = (
        "##INFO=<ID=CSQ,Number=.,Type=String,"
        'Description="Consequence annotations. Format: '
        'Allele|Consequence|SYMBOL|Gene">'
    )
    path = _write_text_vcf(
        tmp_path,
        [
            _row(
                ref="C",
                alt="G",
                info="CSQ=G|missense|CFTR|CFTR",
                sample="0/1",
            )
        ],
        header=[csq_header],
    )
    result = parse_vcf_detailed(path)

    variant = result.variants[0]
    assert variant.gene == "CFTR"
    assert variant.candidate_genes == ["CFTR"]


def test_csq_ignored_without_header_format(tmp_path: Path) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(ref="C", alt="G", info="CSQ=G|missense|CFTR")],
    )
    result = parse_vcf_detailed(path)

    variant = result.variants[0]
    assert variant.gene == "UNKNOWN"
    assert variant.candidate_genes == []


# ---------------------------------------------------------------------------
# Multi-sample selection
# ---------------------------------------------------------------------------

def test_multisample_defaults_to_first_with_warning(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(sample="0/1\t1/1")],
        samples=("S1", "S2"),
    )
    result = parse_vcf_detailed(path)

    assert result.samples_in_file == ["S1", "S2"]
    assert result.sample_name == "S1"
    assert len(result.variants) == 1
    assert result.variants[0].genotype == "0/1"
    assert (
        "multiple samples in file; using first: S1"
        in result.warnings
    )


def test_multisample_options_sample_selects_requested_sample(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(sample="0/1\t1/1")],
        samples=("S1", "S2"),
    )
    result = parse_vcf_detailed(
        path,
        options=VcfParseOptions(sample="S2"),
    )

    assert result.sample_name == "S2"
    assert len(result.variants) == 1
    assert result.variants[0].genotype == "1/1"
    assert result.variants[0].zygosity == Zygosity.HOMOZYGOUS
    assert not any(
        "multiple samples" in warning for warning in result.warnings
    )


def test_multisample_unknown_sample_raises_parse_error(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row(sample="0/1\t1/1")],
        samples=("S1", "S2"),
    )

    with pytest.raises(VcfParseError):
        parse_vcf_detailed(
            path,
            options=VcfParseOptions(sample="MISSING"),
        )


# ---------------------------------------------------------------------------
# Encodings, line endings, compression
# ---------------------------------------------------------------------------

def test_gzip_vcf_parses_identically_to_plain_text(
    tmp_path: Path,
) -> None:
    text = _build_vcf([_row(info="GENE=CFTR")])
    plain_path = _write_vcf(tmp_path, text, name="plain.vcf")
    gzip_path = tmp_path / "compressed.vcf.gz"
    with gzip.open(gzip_path, "wb") as handle:
        handle.write(text.encode("utf-8"))

    plain_result = parse_vcf_detailed(plain_path)
    gzip_result = parse_vcf_detailed(gzip_path)

    assert gzip_result == plain_result
    assert parse_vcf(gzip_path) == parse_vcf(plain_path)


def test_crlf_bom_blank_lines_and_trailing_whitespace(
    tmp_path: Path,
) -> None:
    text = (
        "\ufeff##fileformat=VCFv4.2\r\n"
        "##reference=GRCh38\r\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO"
        "\tFORMAT\tSAMPLE\r\n"
        "\r\n"
        "chr1\t100\t.\tA\tG\t50\tPASS\t.\tGT\t0/1   \r\n"
        "chr1\t200\t.\tC\tT\t50\tPASS\t.\tGT\t1|0\r\n"
        "chr1\t0\t.\tA\tG\t50\tPASS\t.\tGT\t0/1\r\n"
    )
    path = tmp_path / "bom_crlf.vcf"
    path.write_bytes(text.encode("utf-8"))

    result = parse_vcf_detailed(path)

    assert result.genome_build == "GRCh38"
    assert [v.position for v in result.variants] == [100, 200]
    assert result.variants[0].genotype == "0/1"
    assert result.variants[0].phased is False
    assert result.variants[1].phased is True
    assert result.records_read == 3
    assert len(result.skipped) == 1
    assert result.skipped[0].reason == VcfSkipReason.INVALID_POSITION
    assert result.skipped[0].line_number == 7


# ---------------------------------------------------------------------------
# Duplicates, build detection, line numbers, determinism
# ---------------------------------------------------------------------------

def test_duplicate_normalized_records_skip_later_line(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [
            _row(chrom="chr1", pos="100", ref="A", alt="G"),
            _row(chrom="1", pos="100", ref="A", alt="G"),
        ],
    )
    result = parse_vcf_detailed(path)

    assert len(result.variants) == 1
    assert result.variants[0].chromosome == "1"
    assert len(result.skipped) == 1
    skipped = result.skipped[0]
    assert skipped.reason == VcfSkipReason.DUPLICATE_RECORD
    assert skipped.line_number == 4
    assert "line 4" in skipped.detail
    assert "line 3" in skipped.detail


def test_duplicate_after_allele_trimming_skipped(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [
            _row(pos="100", ref="CAG", alt="CTG"),
            _row(pos="101", ref="A", alt="T"),
        ],
    )
    result = parse_vcf_detailed(path)

    assert len(result.variants) == 1
    assert (
        result.variants[0].position,
        result.variants[0].reference,
        result.variants[0].alternate,
    ) == (101, "A", "T")
    assert [record.reason for record in result.skipped] == [
        VcfSkipReason.DUPLICATE_RECORD
    ]


def test_genome_build_detected_and_surfaced(tmp_path: Path) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row()],
        header=["##reference=GRCh38"],
    )
    result = parse_vcf_detailed(path)

    assert result.genome_build == "GRCh38"
    assert result.genome_build_evidence is not None
    assert "GRCh38" in result.genome_build_evidence


def test_unknown_genome_build_adds_warning(tmp_path: Path) -> None:
    path = _write_text_vcf(tmp_path, [_row()])
    result = parse_vcf_detailed(path)

    assert result.genome_build == "unknown"
    assert result.genome_build_evidence is None
    assert any("build" in warning.lower() for warning in result.warnings)


def test_conflicting_genome_build_indicators_surface_evidence(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [_row()],
        header=["##reference=GRCh37", "##reference=GRCh38"],
    )
    result = parse_vcf_detailed(path)

    assert result.genome_build == "unknown"
    assert result.genome_build_evidence == "conflicting build indicators"


def test_skipped_line_numbers_are_one_based_including_headers(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [
            _row(pos="0"),
            _row(pos="abc"),
        ],
        header=["##source=test"],
    )
    result = parse_vcf_detailed(path)

    assert [record.line_number for record in result.skipped] == [4, 5]
    assert result.skipped_counts() == {"invalid_position": 2}


def test_parsing_same_file_twice_is_deterministic(
    tmp_path: Path,
) -> None:
    path = _write_text_vcf(
        tmp_path,
        [
            _row(pos="100", info="GENE=CFTR"),
            _row(pos="200", sample="0/0"),
            _row(pos="300", sample="./1"),
        ],
        header=["##reference=GRCh38"],
    )

    first = parse_vcf_detailed(path)
    second = parse_vcf_detailed(path)

    assert first == second
    assert first.model_dump() == second.model_dump()


# ---------------------------------------------------------------------------
# Fatal errors
# ---------------------------------------------------------------------------

def test_empty_file_raises_parse_error(tmp_path: Path) -> None:
    path = _write_vcf(tmp_path, "", name="empty.vcf")

    with pytest.raises(VcfParseError, match="empty"):
        parse_vcf_detailed(path)


def test_file_without_chrom_header_raises_parse_error(
    tmp_path: Path,
) -> None:
    path = _write_vcf(tmp_path, "##fileformat=VCFv4.2\n")

    with pytest.raises(VcfParseError, match="No #CHROM"):
        parse_vcf_detailed(path)


def test_data_before_chrom_header_raises_parse_error(
    tmp_path: Path,
) -> None:
    path = _write_vcf(
        tmp_path,
        "##fileformat=VCFv4.2\n1\t100\t.\tA\tG\t50\tPASS\t.\tGT\t0/1\n",
    )

    with pytest.raises(VcfParseError, match="No #CHROM"):
        parse_vcf_detailed(path)


def test_not_a_vcf_text_raises_parse_error(tmp_path: Path) -> None:
    path = _write_vcf(tmp_path, "hello world\n")

    with pytest.raises(VcfParseError, match="not a VCF"):
        parse_vcf_detailed(path)


def test_non_utf8_bytes_raises_parse_error(tmp_path: Path) -> None:
    path = tmp_path / "invalid_utf8.vcf"
    path.write_bytes(
        b"##fileformat=VCFv4.2\n"
        b"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
        b"\xff\xfe\n"
    )

    with pytest.raises(VcfParseError, match="not valid UTF-8"):
        parse_vcf_detailed(path)


def test_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    missing_path = tmp_path / "missing.vcf"

    with pytest.raises(FileNotFoundError):
        parse_vcf_detailed(missing_path)
