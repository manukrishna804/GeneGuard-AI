from __future__ import annotations

import json
import logging

import pytest

from app.modules.consanguinity.request_parsing import (
    DEFAULT_MAX_VCF_MB,
    MAX_FAMILY_HISTORY_BYTES,
    MAX_NEGATIVE_GENES,
    RequestFieldError,
    parse_assessment_form,
    parse_consanguinity_relationship,
    parse_family_history,
    parse_optional_bool,
    parse_optional_nonnegative_int,
    parse_optional_sample,
    parse_parent_sex,
    parse_penetrance,
    parse_tested_negative_genes,
    read_max_vcf_mb,
    upload_suffix_for_filename,
)
from app.modules.consanguinity.schemas import (
    ConsanguinityType,
    ParentSex,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, []),
        ("", []),
        ("   ", []),
        ("CFTR", ["CFTR"]),
        ("cftr", ["CFTR"]),
        ('["CFTR", "HBB"]', ["CFTR", "HBB"]),
        ('["cftr", " HBB ", "", "Cftr"]', ["CFTR", "HBB"]),
        ("cftr, HBB", ["CFTR", "HBB"]),
        ("CFTR;HBB;cftr", ["CFTR", "HBB"]),
        ("CFTR HBB\nTP53", ["CFTR", "HBB", "TP53"]),
        ("  cftr ,, ; hbb  ", ["CFTR", "HBB"]),
        ("A-1_B.2", ["A-1_B.2"]),
        (["cftr", "HBB", "cftr"], ["CFTR", "HBB"]),
        ("[]", []),
    ],
)
def test_parse_tested_negative_genes_accepts_supported_lists(
    raw,
    expected: list[str],
) -> None:
    assert (
        parse_tested_negative_genes(raw, "parent1_tested_negative_genes")
        == expected
    )


@pytest.mark.parametrize(
    "raw",
    [
        '["CFTR"',
        '["CFTR", 3]',
        '{"gene": "CFTR"}',
        "CFTR$",
        "CFTR*",
        "CFTR+HBB",
        "A" * 31,
    ],
)
def test_parse_tested_negative_genes_rejects_invalid_values(
    raw,
) -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_tested_negative_genes(
            raw,
            "parent1_tested_negative_genes",
        )
    assert error.value.field == "parent1_tested_negative_genes"
    assert "parent1_tested_negative_genes" in str(error.value)


def test_parse_tested_negative_genes_enforces_gene_cap() -> None:
    genes = [f"G{index}" for index in range(MAX_NEGATIVE_GENES)]
    assert parse_tested_negative_genes(
        ",".join(genes),
        "parent1_tested_negative_genes",
    ) == genes

    too_many = [f"G{index}" for index in range(MAX_NEGATIVE_GENES + 1)]
    with pytest.raises(RequestFieldError) as error:
        parse_tested_negative_genes(
            ",".join(too_many),
            "parent2_tested_negative_genes",
        )
    assert error.value.field == "parent2_tested_negative_genes"
    assert "500" in str(error.value)


def test_parse_tested_negative_genes_deduplicates_before_cap() -> None:
    duplicated = ["CFTR"] * (MAX_NEGATIVE_GENES * 2)
    assert parse_tested_negative_genes(
        json.dumps(duplicated),
        "parent1_tested_negative_genes",
    ) == ["CFTR"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, ParentSex.UNKNOWN),
        ("", ParentSex.UNKNOWN),
        ("  ", ParentSex.UNKNOWN),
        ("male", ParentSex.MALE),
        ("FEMALE", ParentSex.FEMALE),
        (" unknown ", ParentSex.UNKNOWN),
        (ParentSex.MALE, ParentSex.MALE),
    ],
)
def test_parse_parent_sex_valid(raw, expected: ParentSex) -> None:
    assert parse_parent_sex(raw, "parent1_sex") == expected


def test_parse_parent_sex_invalid_names_field() -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_parent_sex("other", "parent2_sex")
    assert error.value.field == "parent2_sex"
    assert "parent2_sex" in str(error.value)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, ConsanguinityType.UNKNOWN),
        ("", ConsanguinityType.UNKNOWN),
        ("unrelated", ConsanguinityType.UNRELATED),
        ("FIRST_COUSIN", ConsanguinityType.FIRST_COUSIN),
    ],
)
def test_parse_consanguinity_relationship_valid(
    raw,
    expected: ConsanguinityType,
) -> None:
    assert parse_consanguinity_relationship(raw) == expected


def test_parse_consanguinity_relationship_invalid() -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_consanguinity_relationship("siblings")
    assert error.value.field == "relationship"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("  ", None),
        ("0", 0.0),
        ("1", 1.0),
        ("0.8", 0.8),
        (0.25, 0.25),
    ],
)
def test_parse_penetrance_valid(raw, expected) -> None:
    assert parse_penetrance(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "abc",
        "-0.1",
        "1.1",
        "nan",
        "inf",
        float("-inf"),
        True,
    ],
)
def test_parse_penetrance_rejects_out_of_range(raw) -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_penetrance(raw)
    assert error.value.field == "penetrance"
    assert "penetrance" in str(error.value)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, True),
        ("true", True),
        ("TRUE", True),
        ("1", True),
        ("yes", True),
        ("on", True),
        ("false", False),
        ("0", False),
        ("no", False),
        ("OFF", False),
    ],
)
def test_parse_optional_bool_valid(raw, expected: bool) -> None:
    assert (
        parse_optional_bool(
            raw,
            "require_pass",
            default=True,
        )
        is expected
    )


def test_parse_optional_bool_default_and_invalid() -> None:
    assert (
        parse_optional_bool(None, "require_pass", default=False)
        is False
    )
    with pytest.raises(RequestFieldError) as error:
        parse_optional_bool("maybe", "require_pass", default=True)
    assert error.value.field == "require_pass"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("  ", None),
        ("0", 0),
        ("25", 25),
        ("+7", 7),
        (0, 0),
        (12, 12),
    ],
)
def test_parse_optional_nonnegative_int_valid(raw, expected) -> None:
    assert (
        parse_optional_nonnegative_int(raw, "min_depth")
        == expected
    )


@pytest.mark.parametrize(
    "raw",
    ["-1", "1.5", "word", True, -2],
)
def test_parse_optional_nonnegative_int_invalid(raw) -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_optional_nonnegative_int(raw, "min_depth")
    assert error.value.field == "min_depth"


def test_parse_optional_sample() -> None:
    assert parse_optional_sample(None, "parent1_sample") is None
    assert parse_optional_sample("", "parent1_sample") is None
    assert (
        parse_optional_sample("  SAMPLE_A  ", "parent1_sample")
        == "SAMPLE_A"
    )
    with pytest.raises(RequestFieldError):
        parse_optional_sample(123, "parent1_sample")


def test_parse_family_history_valid() -> None:
    assert parse_family_history("[]") == []
    assert parse_family_history("") == []
    entries = parse_family_history(
        json.dumps(
            [
                {
                    "relationship": "sibling",
                    "sex": "female",
                    "health_status": "affected",
                    "condition": "Synthetic condition",
                }
            ]
        )
    )
    assert len(entries) == 1
    assert entries[0].relationship == "sibling"
    assert entries[0].sex == ParentSex.FEMALE


@pytest.mark.parametrize(
    "raw",
    [
        "{bad",
        '"not-a-list"',
        '{"relationship": "sibling"}',
        "[{}]",
        '["not-an-object"]',
        '[{"relationship": "sibling", "health_status": "invalid"}]',
    ],
)
def test_parse_family_history_invalid_is_safe(raw: str) -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_family_history(raw)
    assert error.value.field == "family_history"
    assert "Traceback" not in str(error.value)
    assert "pydantic" not in str(error.value).lower()


def test_parse_family_history_oversize_rejected() -> None:
    oversize = "[" + (" " * MAX_FAMILY_HISTORY_BYTES) + "]"
    with pytest.raises(RequestFieldError) as error:
        parse_family_history(oversize)
    assert error.value.field == "family_history"
    assert "100 KB" in str(error.value)


def test_parse_assessment_form_defaults_and_overrides() -> None:
    defaults = parse_assessment_form()
    assert defaults.relationship == ConsanguinityType.UNKNOWN
    assert defaults.family_history == []
    assert defaults.parent1_sex == ParentSex.UNKNOWN
    assert defaults.parent2_sex == ParentSex.UNKNOWN
    assert defaults.parent1_tested_negative_genes == []
    assert defaults.parent2_tested_negative_genes == []
    assert defaults.penetrance is None
    assert defaults.parent1_sample is None
    assert defaults.parent2_sample is None
    assert defaults.require_pass is True
    assert defaults.min_depth is None
    assert defaults.min_genotype_quality is None

    form = parse_assessment_form(
        relationship="first_cousin",
        family_history=json.dumps(
            [{"relationship": "sibling", "health_status": "unaffected"}]
        ),
        parent1_sex="female",
        parent2_sex="male",
        parent1_tested_negative_genes='["cftr"]',
        parent2_tested_negative_genes="HBB, cftr",
        penetrance="0.5",
        parent1_sample="S1",
        parent2_sample="S2",
        require_pass="false",
        min_depth="10",
        min_genotype_quality="20",
    )
    assert form.relationship == ConsanguinityType.FIRST_COUSIN
    assert len(form.family_history) == 1
    assert form.parent1_sex == ParentSex.FEMALE
    assert form.parent2_sex == ParentSex.MALE
    assert form.parent1_tested_negative_genes == ["CFTR"]
    assert form.parent2_tested_negative_genes == ["HBB", "CFTR"]
    assert form.penetrance == 0.5
    assert form.parent1_sample == "S1"
    assert form.parent2_sample == "S2"
    assert form.require_pass is False
    assert form.min_depth == 10
    assert form.min_genotype_quality == 20


def test_parse_assessment_form_propagates_field_error() -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_assessment_form(min_depth="-5")
    assert error.value.field == "min_depth"


@pytest.mark.parametrize(
    ("filename", "suffix"),
    [
        ("parent1.vcf", ".vcf"),
        ("PARENT1.VCF", ".vcf"),
        ("parent1.vcf.gz", ".vcf.gz"),
        ("parent1.VCF.GZ", ".vcf.gz"),
    ],
)
def test_upload_suffix_for_filename_valid(
    filename: str,
    suffix: str,
) -> None:
    assert (
        upload_suffix_for_filename(filename, "parent1_vcf")
        == suffix
    )


@pytest.mark.parametrize(
    "filename",
    [None, "", "parent1.txt", "parent1.vcf.bak", "parent1.gz"],
)
def test_upload_suffix_for_filename_invalid(filename) -> None:
    with pytest.raises(RequestFieldError) as error:
        upload_suffix_for_filename(filename, "parent2_vcf")
    assert error.value.field == "parent2_vcf"


def test_read_max_vcf_mb_default_and_valid() -> None:
    assert read_max_vcf_mb({}) == DEFAULT_MAX_VCF_MB
    assert read_max_vcf_mb({"GENEGUARD_MAX_VCF_MB": ""}) == 50.0
    assert read_max_vcf_mb({"GENEGUARD_MAX_VCF_MB": "12.5"}) == 12.5
    assert read_max_vcf_mb({"GENEGUARD_MAX_VCF_MB": "0.001"}) == 0.001


@pytest.mark.parametrize("raw", ["abc", "0", "-1", "nan", "inf"])
def test_read_max_vcf_mb_invalid_falls_back_with_warning(
    raw: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    test_logger = logging.getLogger("tests.request_parsing")
    with caplog.at_level(logging.WARNING, logger=test_logger.name):
        assert (
            read_max_vcf_mb(
                {"GENEGUARD_MAX_VCF_MB": raw},
                logger=test_logger,
            )
            == DEFAULT_MAX_VCF_MB
        )
    assert "GENEGUARD_MAX_VCF_MB" in caplog.text
