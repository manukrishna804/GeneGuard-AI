import pytest

import app.modules.wes_analysis.prs.prs_pipeline as pipeline
from app.modules.wes_analysis.prs.prs_score import (
    SCORE_100_STATUS_NO_VALID_REFERENCE,
    SCORE_100_STATUS_REFERENCE_PANEL,
    resolve_reference_distribution,
)


def _patch_simple_pipeline(monkeypatch, reference_data):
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
        "detect_vcf_build",
        lambda path: "GRCh38",
    )
    monkeypatch.setattr(
        pipeline,
        "get_reference_data",
        lambda: reference_data,
    )


def _run_pipeline():
    return pipeline.run_prs_pipeline(
        vcf_path="unused.vcf.gz",
        pgs_path="unused.txt.gz",
        disease="Type 2 diabetes",
        sample_id="S1",
        match_type="position",
    )


def test_synthetic_reference_returns_no_numeric_score_100(monkeypatch):
    _patch_simple_pipeline(
        monkeypatch,
        {"Type 2 diabetes": [-1.0, 0.0, 1.0]},
    )

    result = _run_pipeline()

    assert result["prs"] == pytest.approx(0.5)
    assert result["score_100"] is None
    assert result["score_100_status"] == SCORE_100_STATUS_NO_VALID_REFERENCE
    assert result["score_100_reference"] is None
    assert "raw prs" in result["score_100_message"].lower()
    assert "validated percentile" in result["score_100_message"].lower()


def test_shipped_reference_file_is_treated_as_synthetic_for_all_diseases():
    reference_data = pipeline.get_reference_data()

    assert "Type 2 diabetes" in reference_data

    for entry in reference_data.values():
        (
            scores,
            status,
            reference,
            message,
        ) = resolve_reference_distribution(entry)

        assert scores is None
        assert status == SCORE_100_STATUS_NO_VALID_REFERENCE
        assert reference is None
        assert "raw prs" in message.lower()


def test_real_reference_panel_fixture_returns_numeric_score_100(monkeypatch):
    _patch_simple_pipeline(
        monkeypatch,
        {
            "Type 2 diabetes": {
                "provenance": "REFERENCE_PANEL",
                "scores": [-1.0, 0.0, 1.0],
            }
        },
    )

    result = _run_pipeline()

    assert result["prs"] == pytest.approx(0.5)
    assert result["score_100"] == pytest.approx(66.67)
    assert result["score_100_status"] == SCORE_100_STATUS_REFERENCE_PANEL
    assert result["score_100_reference"] == SCORE_100_STATUS_REFERENCE_PANEL
    assert "reference panel" in result["score_100_message"].lower()


def test_reference_entry_without_real_provenance_is_rejected():
    (
        scores,
        status,
        reference,
        message,
    ) = resolve_reference_distribution(
        {
            "provenance": "SYNTHETIC",
            "scores": [-1.0, 0.0, 1.0],
        }
    )

    assert scores is None
    assert status == SCORE_100_STATUS_NO_VALID_REFERENCE
    assert reference is None
    assert "raw prs" in message.lower()


def test_reference_entry_with_invalid_scores_is_rejected():
    (
        scores,
        status,
        reference,
        message,
    ) = resolve_reference_distribution(
        {
            "provenance": "REFERENCE_PANEL",
            "scores": [],
        }
    )

    assert scores is None
    assert status == SCORE_100_STATUS_NO_VALID_REFERENCE
    assert reference is None
    assert "raw prs" in message.lower()
