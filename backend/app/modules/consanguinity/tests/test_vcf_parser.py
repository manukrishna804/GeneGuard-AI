from __future__ import annotations

from pathlib import Path

import pytest

from app.modules.consanguinity.schemas import Zygosity
from app.modules.consanguinity.vcf_parser import (
    determine_zygosity,
    parse_vcf,
)


@pytest.mark.parametrize(
    ("genotype", "expected"),
    [
        ("0/1", Zygosity.HETEROZYGOUS),
        ("1|0", Zygosity.HETEROZYGOUS),
        ("1/1", Zygosity.HOMOZYGOUS),
        ("./.", Zygosity.UNKNOWN),
        ("0/0", Zygosity.UNKNOWN),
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
        ("chr11", 5227002, "A", "G", "UNKNOWN", Zygosity.HETEROZYGOUS),
        ("chr7", 117199644, "G", "A", "UNKNOWN", Zygosity.HOMOZYGOUS),
        ("chr1", 1234567, "G", "A", "UNKNOWN", Zygosity.HETEROZYGOUS),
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
        ("chr11", 5227002, "A", "G", "UNKNOWN", Zygosity.HETEROZYGOUS),
        ("chr7", 117199644, "G", "A", "UNKNOWN", Zygosity.HETEROZYGOUS),
        ("chr3", 178952085, "C", "T", "UNKNOWN", Zygosity.HETEROZYGOUS),
        ("chr1", 1234567, "G", "A", "UNKNOWN", Zygosity.HETEROZYGOUS),
    ]
