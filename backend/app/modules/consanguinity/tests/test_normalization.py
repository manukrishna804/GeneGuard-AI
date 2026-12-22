from __future__ import annotations

from typing import Callable

import pytest

from app.modules.consanguinity.compound_heterozygous import (
    find_same_gene_different_variants,
)
from app.modules.consanguinity.normalization import (
    GenomeBuild,
    NormalizedCoordinates,
    check_build_compatibility,
    detect_genome_build,
    is_standard_chromosome,
    is_symbolic_allele,
    is_valid_sequence_allele,
    normalize_chromosome,
    normalize_variant_coordinates,
    trim_alleles,
)
from app.modules.consanguinity.schemas import GeneticVariant
from app.modules.consanguinity.variant_comparator import variant_key


# ---------------------------------------------------------------------------
# Chromosome normalization
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("chr1", "1"),
        ("Chr1", "1"),
        ("CHR1", "1"),
        ("1", "1"),
        ("01", "1"),
        ("chr01", "1"),
        ("chrX", "X"),
        ("x", "X"),
        ("CHRX", "X"),
        ("chrY", "Y"),
        ("y", "Y"),
        ("M", "MT"),
        ("m", "MT"),
        ("MT", "MT"),
        ("chrM", "MT"),
        ("chrMT", "MT"),
        ("  chr7  ", "7"),
        ("22", "22"),
    ],
)
def test_normalize_chromosome_standard_variants(
    raw: str,
    expected: str,
) -> None:
    normalized = normalize_chromosome(raw)
    assert normalized == expected
    assert is_standard_chromosome(normalized) is True


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "chr", "chr   ", None],
)
def test_normalize_chromosome_empty_returns_none(raw: str | None) -> None:
    assert normalize_chromosome(raw) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("GL000195.1", "GL000195.1"),
        ("chrGL000195.1", "GL000195.1"),
        ("HLA-A*01:01", "HLA-A*01:01"),
        ("chrUn_gl000220", "Un_gl000220"),
        ("23", "23"),
    ],
)
def test_normalize_chromosome_nonstandard_kept_after_chr_strip(
    raw: str,
    expected: str,
) -> None:
    normalized = normalize_chromosome(raw)
    assert normalized == expected
    assert is_standard_chromosome(normalized) is False


def test_is_standard_chromosome_rejects_empty_and_other_contigs() -> None:
    assert is_standard_chromosome("1") is True
    assert is_standard_chromosome("22") is True
    assert is_standard_chromosome("X") is True
    assert is_standard_chromosome("Y") is True
    assert is_standard_chromosome("MT") is True
    assert is_standard_chromosome("23") is False
    assert is_standard_chromosome("0") is False
    assert is_standard_chromosome("") is False
    assert is_standard_chromosome("chr1") is False
    assert is_standard_chromosome("GL000195.1") is False


# ---------------------------------------------------------------------------
# Allele predicates
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "allele",
    [
        "<DEL>",
        "<INS:ME:ALU>",
        "*",
        ".",
        "",
        "G]17:198982]",
        "G[17:198982[",
        "]17:198982]A",
        "A[chr1:123[",
    ],
)
def test_is_symbolic_allele_true(allele: str) -> None:
    assert is_symbolic_allele(allele) is True


@pytest.mark.parametrize("allele", ["A", "acgt", "N", "ACGTN"])
def test_is_symbolic_allele_false_for_sequences(allele: str) -> None:
    assert is_symbolic_allele(allele) is False


@pytest.mark.parametrize(
    ("allele", "expected"),
    [
        ("A", True),
        ("a", True),
        ("ACGTN", True),
        ("n", True),
        ("", False),
        ("Z", False),
        ("ACGTZ", False),
        ("A B", False),
        ("<DEL>", False),
        (".", False),
    ],
)
def test_is_valid_sequence_allele(
    allele: str,
    expected: bool,
) -> None:
    assert is_valid_sequence_allele(allele) is expected


# ---------------------------------------------------------------------------
# Allele trimming and coordinate normalization
# ---------------------------------------------------------------------------

def test_trim_alleles_mnp_shared_suffix_and_prefix() -> None:
    assert trim_alleles(100, "CAG", "CTG") == (101, "A", "T")


def test_trim_alleles_deletion_preserves_anchor_base() -> None:
    assert trim_alleles(100, "GAT", "GA") == (101, "AT", "A")


def test_trim_alleles_snv_unchanged() -> None:
    assert trim_alleles(100, "A", "G") == (100, "A", "G")


def test_trim_alleles_identical_single_base_unchanged() -> None:
    assert trim_alleles(100, "A", "A") == (100, "A", "A")


def test_trim_alleles_uppercases_lowercase_input() -> None:
    assert trim_alleles(100, "cag", "ctg") == (101, "A", "T")


def test_trim_alleles_suffix_only_trim() -> None:
    assert trim_alleles(100, "ACGT", "TTGT") == (100, "AC", "TT")


def test_trim_alleles_is_idempotent() -> None:
    first = trim_alleles(100, "CAG", "CTG")
    second = trim_alleles(*first)
    assert second == first


def test_normalize_variant_coordinates_valid_and_idempotent() -> None:
    first = normalize_variant_coordinates("chr11", 100, "cag", "ctg")
    assert first == NormalizedCoordinates(
        chromosome="11",
        position=101,
        reference="A",
        alternate="T",
    )
    assert first is not None
    second = normalize_variant_coordinates(
        first.chromosome,
        first.position,
        first.reference,
        first.alternate,
    )
    assert second == first


@pytest.mark.parametrize(
    ("chrom", "pos", "ref", "alt"),
    [
        ("chr1", 100, "A", "A"),
        ("chr1", 100, "a", "A"),
        ("chr1", 100, "CAG", "CAG"),
    ],
)
def test_normalize_variant_coordinates_ref_equals_alt_returns_none(
    chrom: str,
    pos: int,
    ref: str,
    alt: str,
) -> None:
    assert normalize_variant_coordinates(chrom, pos, ref, alt) is None


@pytest.mark.parametrize(
    ("chrom", "pos", "ref", "alt"),
    [
        ("", 100, "A", "G"),
        ("chr", 100, "A", "G"),
        ("chr1", 100, "Z", "G"),
        ("chr1", 100, "A", "Z"),
        ("chr1", 100, "<DEL>", "G"),
        ("chr1", 100, "A", "G]17:198982]"),
        ("chr1", 100, "", "G"),
    ],
)
def test_normalize_variant_coordinates_invalid_inputs_return_none(
    chrom: str,
    pos: int,
    ref: str,
    alt: str,
) -> None:
    assert normalize_variant_coordinates(chrom, pos, ref, alt) is None


# ---------------------------------------------------------------------------
# Genome build detection
# ---------------------------------------------------------------------------

def test_detect_genome_build_reference_grch38() -> None:
    build, evidence = detect_genome_build(
        [
            "##fileformat=VCFv4.2",
            "##reference=GRCh38",
        ]
    )
    assert build == GenomeBuild.GRCH38
    assert evidence is not None
    assert "GRCh38" in evidence


def test_detect_genome_build_reference_hg19() -> None:
    build, evidence = detect_genome_build(["##reference=hg19"])
    assert build == GenomeBuild.GRCH37
    assert evidence is not None


def test_detect_genome_build_reference_b37() -> None:
    build, evidence = detect_genome_build(["##reference=b37"])
    assert build == GenomeBuild.GRCH37
    assert evidence is not None
    assert "b37" in evidence


def test_detect_genome_build_reference_hs37d5() -> None:
    build, evidence = detect_genome_build(
        ["##reference=file:///ref/hs37d5.fa"]
    )
    assert build == GenomeBuild.GRCH37
    assert evidence is not None
    assert "hs37d5" in evidence


def test_detect_genome_build_assembly_hg38() -> None:
    build, evidence = detect_genome_build(["##assembly=hg38"])
    assert build == GenomeBuild.GRCH38
    assert evidence is not None


def test_detect_genome_build_contig1_length_grch38() -> None:
    build, evidence = detect_genome_build(
        ["##contig=<ID=1,length=248956422>"]
    )
    assert build == GenomeBuild.GRCH38
    assert evidence is not None
    assert "248956422" in evidence


def test_detect_genome_build_contig1_length_grch37_with_chr_id() -> None:
    build, evidence = detect_genome_build(
        ["##contig=<ID=chr1,length=249250621>"]
    )
    assert build == GenomeBuild.GRCH37
    assert evidence is not None
    assert "249250621" in evidence


def test_detect_genome_build_contig_assembly_attribute() -> None:
    build, evidence = detect_genome_build(
        ["##contig=<ID=2,length=12345,assembly=GRCh37>"]
    )
    assert build == GenomeBuild.GRCH37
    assert evidence is not None


def test_detect_genome_build_conflicting_reference_lines() -> None:
    build, evidence = detect_genome_build(
        [
            "##reference=GRCh37",
            "##reference=GRCh38",
        ]
    )
    assert build == GenomeBuild.UNKNOWN
    assert evidence == "conflicting build indicators"


def test_detect_genome_build_conflicting_reference_and_contig() -> None:
    build, evidence = detect_genome_build(
        [
            "##reference=GRCh38",
            "##contig=<ID=1,length=249250621>",
        ]
    )
    assert build == GenomeBuild.UNKNOWN
    assert evidence == "conflicting build indicators"


def test_detect_genome_build_no_evidence_is_unknown() -> None:
    build, evidence = detect_genome_build(
        ["##fileformat=VCFv4.2", "##source=test"]
    )
    assert build == GenomeBuild.UNKNOWN
    assert evidence is None


@pytest.mark.parametrize(
    ("build1", "build2", "expect_warning"),
    [
        (GenomeBuild.GRCH37, GenomeBuild.GRCH37, False),
        (GenomeBuild.GRCH38, GenomeBuild.GRCH38, False),
        (GenomeBuild.GRCH37, GenomeBuild.GRCH38, True),
        (GenomeBuild.GRCH38, GenomeBuild.GRCH37, True),
        (GenomeBuild.GRCH37, GenomeBuild.UNKNOWN, True),
        (GenomeBuild.UNKNOWN, GenomeBuild.GRCH38, True),
        (GenomeBuild.UNKNOWN, GenomeBuild.UNKNOWN, True),
    ],
)
def test_check_build_compatibility(
    build1: GenomeBuild,
    build2: GenomeBuild,
    expect_warning: bool,
) -> None:
    warning = check_build_compatibility(build1, build2)
    if expect_warning:
        assert warning
    else:
        assert warning is None


# ---------------------------------------------------------------------------
# Variant comparison integration
# ---------------------------------------------------------------------------

def test_variant_key_trimmed_allele_equivalence(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant_a = make_variant(
        chromosome="chr11",
        position=100,
        reference="CAG",
        alternate="CTG",
    )
    variant_b = make_variant(
        chromosome="11",
        position=101,
        reference="A",
        alternate="T",
    )

    assert variant_key(variant_a) == ("11", 101, "A", "T")
    assert variant_key(variant_a) == variant_key(variant_b)


def test_variant_key_normalizes_chromosome_prefix(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    variant_a = make_variant(chromosome="chr11")
    variant_b = make_variant(chromosome="11")

    assert variant_key(variant_a) == variant_key(variant_b)


def test_compound_het_same_variant_ignores_chr_prefix_difference(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant = make_variant(chromosome="chr7", gene="CFTR")
    parent2_variant = make_variant(chromosome="7", gene="CFTR")

    candidates = find_same_gene_different_variants(
        [parent1_variant],
        [parent2_variant],
    )

    assert candidates == []


def test_compound_het_distinct_variants_still_detected(
    make_variant: Callable[..., GeneticVariant],
) -> None:
    parent1_variant = make_variant(
        chromosome="chr7",
        position=117199644,
        gene="CFTR",
    )
    parent2_variant = make_variant(
        chromosome="7",
        position=117530975,
        gene="CFTR",
    )

    candidates = find_same_gene_different_variants(
        [parent1_variant],
        [parent2_variant],
    )

    assert len(candidates) == 1
