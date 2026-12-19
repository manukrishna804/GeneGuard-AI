from __future__ import annotations

import json
import logging

import pytest

from app.modules.consanguinity.request_parsing import (
    DEFAULT_MAX_VCF_MB,
    MAX_AFFECTED_RELATIVES,
    MAX_FAMILY_HISTORY_BYTES,
    MAX_NEGATIVE_GENES,
    MAX_PREVIOUS_CHILDREN,
    RequestFieldError,
    parse_assessment_form,
    parse_consanguinity_relationship,
    parse_family_history,
    parse_optional_bool,
    parse_optional_nonnegative_int,
    parse_optional_sample,
    parse_parent_sex,
    parse_penetrance,
    parse_previous_children,
    parse_relationship_notes,
    parse_tested_negative_genes,
    parse_user_inbreeding_coefficient,
    read_max_vcf_mb,
    upload_suffix_for_filename,
)
from app.modules.consanguinity.schemas import (
    ConsanguinityType,
    FamilyOfParent,
    FamilySide,
    ParentSex,
    PreviousChildOutcome,
    PreviousChildStatus,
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


def test_parse_family_history_extended_fields_and_normalized_enums() -> None:
    entries = parse_family_history(
        json.dumps(
            [
                {
                    "relationship": "maternal_grandparent",
                    "health_status": "affected",
                    "condition": "Cystic fibrosis",
                    "gene": "cftr",
                    "variant": "c.1521_1523del",
                    "genetically_confirmed": True,
                    "side": "maternal",
                    "of_parent": "parent1",
                    "notes": "Self-reported.",
                }
            ]
        )
    )
    entry = entries[0]
    assert entry.side == FamilySide.MATERNAL
    assert entry.of_parent == FamilyOfParent.PARENT1
    assert entry.gene == "cftr"
    assert entry.variant == "c.1521_1523del"
    assert entry.genetically_confirmed is True


@pytest.mark.parametrize(
    ("item", "field_name"),
    [
        ({"relationship": "sibling", "side": "bogus"}, "side"),
        ({"relationship": "sibling", "of_parent": "parent9"}, "of_parent"),
        (
            {"relationship": "sibling", "health_status": "bogus"},
            "health_status",
        ),
    ],
)
def test_parse_family_history_invalid_enum_names_field(
    item: dict,
    field_name: str,
) -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_family_history(json.dumps([item]))
    assert error.value.field == "family_history"
    assert field_name in str(error.value)
    assert "pydantic" not in str(error.value).lower()


def test_parse_family_history_entry_cap_and_text_limit() -> None:
    too_many = [
        {"relationship": "sibling", "condition": f"Condition {index}"}
        for index in range(MAX_AFFECTED_RELATIVES + 1)
    ]
    with pytest.raises(RequestFieldError) as error:
        parse_family_history(json.dumps(too_many))
    assert str(MAX_AFFECTED_RELATIVES) in str(error.value)

    too_long = [
        {"relationship": "sibling", "condition": "x" * 201},
    ]
    with pytest.raises(RequestFieldError) as error:
        parse_family_history(json.dumps(too_long))
    assert "condition" in str(error.value)
    assert "200" in str(error.value)


def test_parse_previous_children_valid_and_legacy_shape() -> None:
    entries = parse_previous_children(
        json.dumps(
            [
                {
                    "status": "affected",
                    "outcome": "stillbirth",
                    "sex": "female",
                    "condition": "Cystic fibrosis",
                    "gene": "CFTR",
                    "variant": "c.1521_1523del",
                    "genetically_confirmed": False,
                },
                {
                    "affected": True,
                    "condition": "Cystic fibrosis",
                },
            ]
        )
    )
    assert entries[0].status == PreviousChildStatus.AFFECTED
    assert entries[0].outcome == PreviousChildOutcome.STILLBIRTH
    assert entries[0].sex == ParentSex.FEMALE
    assert entries[0].genetically_confirmed is False
    assert entries[1].affected is True
    assert entries[1].status == PreviousChildStatus.UNKNOWN


def test_parse_previous_children_rejects_invalid_values_safely() -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_previous_children('{"not": "a list"}')
    assert error.value.field == "previous_children"
    assert set(str(error.value)) != set()
    assert "Traceback" not in str(error.value)

    with pytest.raises(RequestFieldError) as error:
        parse_previous_children(json.dumps([{"status": "deceased"}]))
    assert "status" in str(error.value)

    with pytest.raises(RequestFieldError) as error:
        parse_previous_children(
            json.dumps([{"status": "affected", "outcome": "lost"}])
        )
    assert "outcome" in str(error.value)

    with pytest.raises(RequestFieldError) as error:
        parse_previous_children(
            json.dumps(
                [{"status": "affected", "condition": "x" * 201}]
            )
        )
    assert "condition" in str(error.value)
    assert "200" in str(error.value)

    with pytest.raises(RequestFieldError) as error:
        parse_previous_children("{bad")
    assert "previous_children" in str(error.value)

    with pytest.raises(RequestFieldError) as error:
        parse_previous_children("[" + " " * MAX_FAMILY_HISTORY_BYTES + "]")
    assert "100 KB" in str(error.value)


def test_parse_previous_children_entry_cap() -> None:
    too_many = [
        {"status": "unaffected", "condition": f"Condition {index}"}
        for index in range(MAX_PREVIOUS_CHILDREN + 1)
    ]
    with pytest.raises(RequestFieldError) as error:
        parse_previous_children(json.dumps(too_many))
    assert str(MAX_PREVIOUS_CHILDREN) in str(error.value)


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
        previous_children=json.dumps(
            [{"status": "unaffected", "condition": "Cystic fibrosis"}]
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
    assert len(form.previous_children) == 1
    assert form.previous_children[0].condition == "Cystic fibrosis"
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
    "raw",
    [
        None,
        "",
        "  ",
        "0",
        "0.5",
        "0.125",
        0.25,
    ],
)
def test_parse_user_inbreeding_coefficient_valid(raw) -> None:
    expected = None if raw in (None, "", "  ") else float(raw)
    assert parse_user_inbreeding_coefficient(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["-0.1", "0.51", "abc", "nan", "inf", True],
)
def test_parse_user_inbreeding_coefficient_invalid(raw) -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_user_inbreeding_coefficient(raw)
    assert error.value.field == "user_inbreeding_coefficient"
    assert "0.5" in str(error.value)
    assert "Traceback" not in str(error.value)


def test_parse_relationship_notes_trim_bound_and_errors() -> None:
    assert parse_relationship_notes(None) is None
    assert parse_relationship_notes("   ") is None
    assert parse_relationship_notes("  Family-reported.  ") == (
        "Family-reported."
    )
    assert parse_relationship_notes("x" * 200) == "x" * 200
    with pytest.raises(RequestFieldError) as error:
        parse_relationship_notes("x" * 201)
    assert error.value.field == "relationship_notes"
    assert "200" in str(error.value)


def test_parse_assessment_form_step8_fields_and_new_relationship() -> None:
    form = parse_assessment_form(
        relationship="double_first_cousin",
        user_inbreeding_coefficient="0.125",
        relationship_notes="Family-reported.",
    )
    assert form.relationship == ConsanguinityType.DOUBLE_FIRST_COUSIN
    assert form.user_inbreeding_coefficient == 0.125
    assert form.relationship_notes == "Family-reported."

    with pytest.raises(RequestFieldError) as error:
        parse_assessment_form(user_inbreeding_coefficient="0.6")
    assert error.value.field == "user_inbreeding_coefficient"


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


# ---------------------------------------------------------------------------
# Step 11: ROH form fields
# ---------------------------------------------------------------------------


def test_parse_assessment_form_roh_defaults_and_custom_values() -> None:
    defaults = parse_assessment_form()
    assert defaults.compute_roh is True
    assert defaults.roh_min_length_mb == 1.0
    assert defaults.roh_min_sites == 25

    custom = parse_assessment_form(
        compute_roh="false",
        roh_min_length_mb="2.5",
        roh_min_sites="100",
    )
    assert custom.compute_roh is False
    assert custom.roh_min_length_mb == 2.5
    assert custom.roh_min_sites == 100

    enabled = parse_assessment_form(
        compute_roh="true",
        roh_min_length_mb=0.5,
        roh_min_sites=5,
    )
    assert enabled.compute_roh is True
    assert enabled.roh_min_length_mb == 0.5
    assert enabled.roh_min_sites == 5


@pytest.mark.parametrize(
    "raw",
    ["0.4", "10.1", "abc", "nan", "inf", "-1", True],
)
def test_parse_assessment_form_roh_min_length_invalid(raw) -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_assessment_form(roh_min_length_mb=raw)
    assert error.value.field == "roh_min_length_mb"
    assert "0.5" in str(error.value)
    assert "10" in str(error.value)
    assert "Traceback" not in str(error.value)


@pytest.mark.parametrize(
    "raw",
    ["4", "1001", "abc", "1.5", "-5", True],
)
def test_parse_assessment_form_roh_min_sites_invalid(raw) -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_assessment_form(roh_min_sites=raw)
    assert error.value.field == "roh_min_sites"
    assert "5" in str(error.value)
    assert "1000" in str(error.value)
    assert "Traceback" not in str(error.value)


def test_parse_assessment_form_compute_roh_invalid() -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_assessment_form(compute_roh="maybe")
    assert error.value.field == "compute_roh"
    assert "Traceback" not in str(error.value)


# ---------------------------------------------------------------------------
# Step 10: population form field
# ---------------------------------------------------------------------------


def test_parse_assessment_form_population_defaults_and_valid() -> None:
    defaults = parse_assessment_form()
    assert defaults.population is None
    assert parse_assessment_form(population="   ").population is None

    form = parse_assessment_form(
        population="  Admixed American  ",
    )
    assert form.population == "Admixed American"
    assert parse_assessment_form(
        population="A" * 50,
    ).population == "A" * 50
    assert parse_assessment_form(
        population="pop_1-West 2",
    ).population == "pop_1-West 2"


@pytest.mark.parametrize(
    "raw",
    [
        "A" * 51,
        "European;drop",
        "A/B",
        "A.B",
        "A,B",
        "Europe\u00e9en",
        "pop\tulation",
        123,
    ],
)
def test_parse_assessment_form_population_invalid(raw) -> None:
    with pytest.raises(RequestFieldError) as error:
        parse_assessment_form(population=raw)
    assert error.value.field == "population"
    assert "Traceback" not in str(error.value)
    assert str(error.value)
