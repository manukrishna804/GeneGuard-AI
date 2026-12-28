import pytest

from app.modules.wes_analysis.prs.allele_aligner import align_effect_allele
from app.modules.wes_analysis.prs.dosage import parse_genotype
from app.modules.wes_analysis.prs.model_registry import get_prs_dev_limit
from app.modules.wes_analysis.prs.prs_calculator import calculate_prs
from app.modules.wes_analysis.prs.prs_qc import calculate_prs_qc
from app.modules.wes_analysis.prs.variant_matcher import match_variants
from app.modules.wes_analysis.prs.vcf_parser import (
    detect_vcf_build,
    normalize_genome_build,
)


def _match(
    *,
    chrom: str = "1",
    pos: int = 100,
    rsid: str = "rsTEST",
    effect_allele: str = "G",
    other_allele: str = "A",
    ref: str = "A",
    alt: str = "G",
    genotype: str = "0/1",
    beta: float = 1.0,
) -> dict:
    return {
        "chrom": chrom,
        "pos": pos,
        "rsid": rsid,
        "status": "MATCHED",
        "matched_by": "position",
        "vcf_variant": {
            "chrom": chrom,
            "pos": pos,
            "id": rsid,
            "ref": ref,
            "alt": alt,
            "genotype": genotype,
        },
        "effect_allele": effect_allele,
        "other_allele": other_allele,
        "beta": beta,
    }


def test_reversed_variant_found_by_position_lookup():
    vcf_variants = [
        {
            "chrom": "1",
            "pos": 100,
            "id": ".",
            "ref": "A",
            "alt": "G",
            "genotype": "0/1",
        }
    ]
    pgs_variants = [
        {
            "rsid": "rsDIFFERENT",
            "chrom": "1",
            "pos": 100,
            "effect_allele": "A",
            "other_allele": "G",
            "beta": 2.0,
        }
    ]

    matches = match_variants(
        vcf_variants,
        pgs_variants,
        match_type="position",
    )

    assert matches[0]["status"] == "MATCHED"
    assert matches[0]["matched_by"] == "position"

    aligned = align_effect_allele(matches[0])
    assert aligned["alignment_status"] == "REVERSED"

    # Reversed 0/1 -> ALT dosage 1 -> effect dosage 2 - 1 = 1.
    # PRS = 1 * 2.0 = 2.0
    result = calculate_prs([aligned])
    assert result["prs"] == pytest.approx(2.0)
    assert result["contributions"][0]["dosage"] == 1


def test_chromosome_chr_prefix_is_normalized_for_position_lookup():
    vcf_variants = [
        {
            "chrom": "chr1",
            "pos": 100,
            "id": ".",
            "ref": "A",
            "alt": "G",
            "genotype": "1/1",
        }
    ]
    pgs_variants = [
        {
            "rsid": "rsTEST",
            "chrom": "1",
            "pos": 100,
            "effect_allele": "G",
            "other_allele": "A",
            "beta": 0.5,
        }
    ]

    matches = match_variants(
        vcf_variants,
        pgs_variants,
        match_type="position",
    )

    assert matches[0]["status"] == "MATCHED"
    aligned = align_effect_allele(matches[0])
    assert aligned["alignment_status"] == "ALIGNED"
    # 1/1 -> dosage 2; 2 * 0.5 = 1.0
    assert calculate_prs([aligned])["prs"] == pytest.approx(1.0)


def test_wrong_locus_rsid_is_not_scored():
    vcf_variants = [
        {
            "chrom": "1",
            "pos": 200,
            "id": "rsTEST",
            "ref": "A",
            "alt": "G",
            "genotype": "1/1",
        }
    ]
    pgs_variants = [
        {
            "rsid": "rsTEST",
            "chrom": "1",
            "pos": 100,
            "effect_allele": "G",
            "other_allele": "A",
            "beta": 3.0,
        }
    ]

    matches = match_variants(
        vcf_variants,
        pgs_variants,
        match_type="rsid",
    )

    assert matches[0]["status"] == "WRONG_LOCUS"
    assert matches[0]["vcf_variant"] is None

    aligned = align_effect_allele(matches[0])
    result = calculate_prs([aligned])
    assert result["prs"] == 0.0
    assert result["contributions"] == []


def test_rsid_only_match_is_reported_by_pipeline(monkeypatch):
    import app.modules.wes_analysis.prs.prs_pipeline as pipeline

    pgs_variant = {
        "rsid": "rsONLY",
        "chrom": "1",
        "pos": None,
        "effect_allele": "G",
        "other_allele": "",
        "beta": 1.5,
    }
    vcf_variant = {
        "chrom": "1",
        "pos": 100,
        "id": "rsONLY",
        "ref": "A",
        "alt": "G",
        "genotype": "0/1",
    }

    monkeypatch.setattr(
        pipeline,
        "get_prs_model",
        lambda disease: {
            "metadata": {
                "pgs_id": "PGS_TEST",
                "pgs_name": "test",
                "genome_build": "GRCh38",
            },
            "variants": [pgs_variant],
        },
    )
    monkeypatch.setattr(
        pipeline,
        "parse_vcf",
        lambda *args, **kwargs: [vcf_variant],
    )
    monkeypatch.setattr(pipeline, "get_reference_data", lambda: {})
    monkeypatch.setattr(pipeline, "detect_vcf_build", lambda path: "GRCh38")

    result = pipeline.run_prs_pipeline(
        vcf_path="unused.vcf.gz",
        pgs_path="unused.txt.gz",
        disease="Type 2 diabetes",
        sample_id="S1",
        match_type="rsid",
    )

    assert result["rsid_only_matches"] == 1
    assert result["prs"] == pytest.approx(1.5)


def test_build_detection_and_normalization(tmp_path):
    vcf_ref = tmp_path / "ref.vcf"
    vcf_ref.write_text(
        "##fileformat=VCFv4.2\n"
        "##reference=GRCh37\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n",
        encoding="utf-8",
    )

    vcf_len = tmp_path / "len.vcf"
    vcf_len.write_text(
        "##fileformat=VCFv4.2\n"
        "##contig=<ID=chr1,length=248956422>\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n",
        encoding="utf-8",
    )

    vcf_unknown = tmp_path / "unknown.vcf"
    vcf_unknown.write_text(
        "##fileformat=VCFv4.2\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n",
        encoding="utf-8",
    )

    assert detect_vcf_build(str(vcf_ref)) == "GRCh37"
    assert detect_vcf_build(str(vcf_len)) == "GRCh38"
    assert detect_vcf_build(str(vcf_unknown)) is None
    assert normalize_genome_build("GRCh38") == "GRCh38"
    assert normalize_genome_build("hg19") == "GRCh37"
    assert normalize_genome_build("NR") is None


def test_build_mismatch_blocks_scoring(tmp_path, monkeypatch):
    import app.modules.wes_analysis.prs.prs_pipeline as pipeline

    vcf_path = tmp_path / "grch38.vcf"
    vcf_path.write_text(
        "##fileformat=VCFv4.2\n"
        "##reference=GRCh38\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n",
        encoding="utf-8",
    )

    pgs_variant = {
        "rsid": "rsTEST",
        "chrom": "1",
        "pos": 100,
        "effect_allele": "G",
        "other_allele": "A",
        "beta": 1.0,
    }

    monkeypatch.setattr(
        pipeline,
        "get_prs_model",
        lambda disease: {
            "metadata": {
                "pgs_id": "PGS_TEST",
                "pgs_name": "test",
                "genome_build": "GRCh37",
            },
            "variants": [pgs_variant],
        },
    )

    def fail_parse(*args, **kwargs):
        raise AssertionError("parse_vcf should not run on build mismatch")

    monkeypatch.setattr(pipeline, "parse_vcf", fail_parse)

    result = pipeline.run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path="unused.txt.gz",
        disease="Type 2 diabetes",
        sample_id="S1",
        match_type="position",
    )

    assert result["status"] == "BUILD_MISMATCH"
    assert result["build_status"] == "MISMATCH"
    assert result["prs"] is None
    assert result["score_100"] is None
    assert result["score_100_status"] == "NO_VALID_REFERENCE"
    assert result["score_100_reference"] is None
    assert "raw prs" in result["score_100_message"].lower()
    assert "GRCh38" in result["message"]
    assert "GRCh37" in result["message"]


def test_insufficient_coverage_returns_null_prs_and_score(
    tmp_path,
    monkeypatch,
):
    import app.modules.wes_analysis.prs.prs_pipeline as pipeline

    vcf_path = tmp_path / "grch38.vcf"
    vcf_path.write_text(
        "##fileformat=VCFv4.2\n"
        "##reference=GRCh38\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\n",
        encoding="utf-8",
    )

    pgs_variant = {
        "rsid": "rsTEST",
        "chrom": "1",
        "pos": 100,
        "effect_allele": "G",
        "other_allele": "A",
        "beta": 1.0,
    }
    vcf_variant = {
        "chrom": "1",
        "pos": 100,
        "id": "rsTEST",
        "ref": "A",
        "alt": "G",
        "genotype": "./.",
    }

    monkeypatch.setattr(
        pipeline,
        "get_prs_model",
        lambda disease: {
            "metadata": {
                "pgs_id": "PGS_TEST",
                "pgs_name": "test",
                "genome_build": "GRCh38",
            },
            "variants": [pgs_variant],
        },
    )
    monkeypatch.setattr(
        pipeline,
        "parse_vcf",
        lambda *args, **kwargs: [vcf_variant],
    )
    monkeypatch.setattr(
        pipeline,
        "get_reference_data",
        lambda: {"Type 2 diabetes": [0.0, 1.0]},
    )

    result = pipeline.run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path="unused.txt.gz",
        disease="Type 2 diabetes",
        sample_id="S1",
        match_type="position",
    )

    assert result["status"] == "INSUFFICIENT_COVERAGE"
    assert result["qc"]["status"] == "INSUFFICIENT_COVERAGE"
    assert result["qc"]["n_scored"] == 0
    assert result["prs"] is None
    assert result["score_100"] is None
    assert result["score_100_status"] == "NO_VALID_REFERENCE"
    assert result["score_100_reference"] is None
    assert "not saved" in result["message"].lower()
    assert "earlier saved result" in result["message"].lower()


def test_zero_overlap_returns_insufficient_coverage_not_error(
    tmp_path,
    monkeypatch,
):
    import app.modules.wes_analysis.prs.prs_pipeline as pipeline

    vcf_path = tmp_path / "grch38.vcf"
    vcf_path.write_text(
        "##fileformat=VCFv4.2\n"
        "##reference=GRCh38\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\n"
        "1\t9999\trsOTHER\tA\tG\t.\tPASS\t.\tGT\t0/1\n",
        encoding="utf-8",
    )

    pgs_variant = {
        "rsid": "rsTEST",
        "chrom": "1",
        "pos": 100,
        "effect_allele": "G",
        "other_allele": "A",
        "beta": 1.0,
    }

    monkeypatch.setattr(
        pipeline,
        "get_prs_model",
        lambda disease: {
            "metadata": {
                "pgs_id": "PGS_TEST",
                "pgs_name": "test",
                "genome_build": "GRCh38",
            },
            "variants": [pgs_variant],
        },
    )
    monkeypatch.setattr(pipeline, "get_reference_data", lambda: {})

    result = pipeline.run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path="unused.txt.gz",
        disease="Type 2 diabetes",
        sample_id="S1",
        match_type="position",
    )

    assert result["status"] == "INSUFFICIENT_COVERAGE"
    assert result["build_status"] == "MATCH"
    assert result["prs"] is None
    assert result["score_100"] is None
    assert result["qc"]["status"] == "INSUFFICIENT_COVERAGE"
    assert result["qc"]["n_matched"] == 0
    assert result["qc"]["n_scored"] == 0
    assert "no model variants were found" in result["message"].lower()
    assert "insufficient coverage" in result["message"].lower()
    assert "not saved" in result["message"].lower()
    assert "earlier saved result" in result["message"].lower()


def test_unknown_build_runs_with_warning(tmp_path, monkeypatch):
    import app.modules.wes_analysis.prs.prs_pipeline as pipeline

    vcf_path = tmp_path / "unknown.vcf"
    vcf_path.write_text(
        "##fileformat=VCFv4.2\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n",
        encoding="utf-8",
    )

    pgs_variant = {
        "rsid": "rsTEST",
        "chrom": "1",
        "pos": 100,
        "effect_allele": "G",
        "other_allele": "A",
        "beta": 0.5,
    }
    vcf_variant = {
        "chrom": "1",
        "pos": 100,
        "id": "rsTEST",
        "ref": "A",
        "alt": "G",
        "genotype": "0/1",
    }

    monkeypatch.setattr(
        pipeline,
        "get_prs_model",
        lambda disease: {
            "metadata": {
                "pgs_id": "PGS_TEST",
                "pgs_name": "test",
                "genome_build": "NR",
            },
            "variants": [pgs_variant],
        },
    )
    monkeypatch.setattr(
        pipeline,
        "parse_vcf",
        lambda *args, **kwargs: [vcf_variant],
    )
    monkeypatch.setattr(pipeline, "get_reference_data", lambda: {})

    result = pipeline.run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path="unused.txt.gz",
        disease="Type 2 diabetes",
        sample_id="S1",
        match_type="position",
    )

    assert result["status"] != "BUILD_MISMATCH"
    assert result["build_status"] == "UNKNOWN"
    assert result["warning"]
    assert "not verified" in result["warning"]
    assert result["prs"] == pytest.approx(0.5)


@pytest.mark.parametrize("chrom", ["X", "chrX", "Y", "MT"])
def test_non_autosomal_variants_are_excluded(chrom: str):
    match = align_effect_allele(
        _match(
            chrom=chrom,
            effect_allele="G",
            other_allele="A",
            ref="A",
            alt="G",
            genotype="0/1",
            beta=2.0,
        )
    )

    assert match["alignment_status"] == "NON_AUTOSOMAL"
    result = calculate_prs([match])
    assert result["prs"] == 0.0
    assert result["excluded_non_autosomal"] == 1


def test_invalid_genotype_is_split_from_missing():
    assert parse_genotype("./.") == (None, "MISSING")
    assert parse_genotype("0/.") == (None, "MISSING")
    assert parse_genotype("1") == (None, "INVALID")
    assert parse_genotype("0/1/1") == (None, "INVALID")
    assert parse_genotype("A/G") == (None, "INVALID")

    matches = [
        align_effect_allele(
            _match(genotype=".", beta=1.0)
        ),
        align_effect_allele(
            _match(genotype="1", beta=1.0)
        ),
        align_effect_allele(
            _match(genotype="0/1/1", beta=1.0)
        ),
    ]

    result = calculate_prs(matches)
    assert result["prs"] == 0.0
    assert result["excluded_missing_gt"] == 1
    assert result["excluded_invalid_gt"] == 2


def test_multiallelic_scored_and_ref_effect_counts():
    matches = [
        align_effect_allele(
            _match(
                effect_allele="G",
                other_allele="",
                ref="A",
                alt="G,T",
                genotype="0/1",
                beta=1.5,
            )
        ),
        align_effect_allele(
            _match(
                effect_allele="A",
                other_allele="",
                ref="A",
                alt="C,G",
                genotype="0/1",
                beta=1.0,
            )
        ),
    ]

    result = calculate_prs(matches)
    assert matches[0]["alignment_status"] == "ALIGNED"
    assert matches[1]["alignment_status"] == "MULTIALLELIC_REF_EFFECT"
    assert result["prs"] == pytest.approx(1.5)
    assert result["scored_multiallelic"] == 1
    assert result["excluded_multiallelic_ref_effect"] == 1


def test_weight_fraction_on_three_variant_fixture():
    matches = [
        align_effect_allele(
            _match(
                effect_allele="G",
                other_allele="A",
                ref="A",
                alt="G",
                genotype="0/1",
                beta=2.0,
            )
        ),
        align_effect_allele(
            _match(
                effect_allele="A",
                other_allele="G",
                ref="A",
                alt="G",
                genotype="0/0",
                beta=-1.0,
            )
        ),
        align_effect_allele(
            {
                "chrom": "1",
                "pos": 300,
                "rsid": "rsMISSING",
                "status": "NOT_FOUND",
                "matched_by": None,
                "vcf_variant": None,
                "effect_allele": "G",
                "other_allele": "A",
                "beta": 3.0,
            }
        ),
    ]

    # total |weight| = 2.0 + 1.0 + 3.0 = 6.0
    # scored |weight| = 2.0 + 1.0 = 3.0
    # weight_fraction = 0.5
    qc = calculate_prs_qc(
        matches,
        total_model_variants=3,
        model_truncated=False,
        published_variant_count=3,
    )

    assert qc["n_total"] == 3
    assert qc["n_matched"] == 2
    assert qc["n_scored"] == 2
    assert qc["coverage"] == pytest.approx(2 / 3)
    assert qc["alignment_rate"] == pytest.approx(1.0)
    assert qc["weight_fraction"] == pytest.approx(0.5)
    assert qc["status"] == "PARTIAL_COVERAGE"
    assert qc["model_truncated"] is False


def test_truncated_model_flag_and_published_count():
    qc = calculate_prs_qc(
        [],
        total_model_variants=5,
        model_truncated=True,
        published_variant_count=100,
    )

    assert qc["model_truncated"] is True
    assert qc["published_variant_count"] == 100
    assert qc["n_total"] == 5


def test_qc_zero_denominators_return_zero_rates():
    qc_zero_total = calculate_prs_qc(
        [],
        total_model_variants=0,
    )

    assert qc_zero_total["n_total"] == 0
    assert qc_zero_total["n_matched"] == 0
    assert qc_zero_total["coverage"] == 0.0
    assert qc_zero_total["alignment_rate"] == 0.0
    assert qc_zero_total["weight_fraction"] == 0.0
    assert qc_zero_total["status"] == "INSUFFICIENT_COVERAGE"

    qc_zero_matched = calculate_prs_qc(
        [],
        total_model_variants=5,
    )

    assert qc_zero_matched["n_total"] == 5
    assert qc_zero_matched["n_matched"] == 0
    assert qc_zero_matched["coverage"] == 0.0
    assert qc_zero_matched["alignment_rate"] == 0.0
    assert qc_zero_matched["weight_fraction"] == 0.0
    assert qc_zero_matched["status"] == "INSUFFICIENT_COVERAGE"


def test_dev_limit_environment_variable(monkeypatch):
    monkeypatch.delenv("PRS_DEV_LIMIT", raising=False)
    assert get_prs_dev_limit() is None

    monkeypatch.setenv("PRS_DEV_LIMIT", "5000")
    assert get_prs_dev_limit() == 5000

    monkeypatch.setenv("PRS_DEV_LIMIT", "0")
    with pytest.raises(ValueError):
        get_prs_dev_limit()
