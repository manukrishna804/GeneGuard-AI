import gzip

import pytest

from app.modules.wes_analysis.prs.pgs_model import load_pgs_model
from app.modules.wes_analysis.prs.variant_matcher import match_variants


HARMONIZED_HEADER = [
    "chr_name",
    "chr_position",
    "effect_allele",
    "other_allele",
    "effect_weight",
    "hm_source",
    "hm_rsID",
    "hm_chr",
    "hm_pos",
    "hm_inferOtherAllele",
]

CAD_HEADER = [
    "rsID",
    "chr_name",
    "chr_position",
    "effect_allele",
    "effect_weight",
    "locus_name",
    "hm_source",
    "hm_rsID",
    "hm_chr",
    "hm_pos",
    "hm_inferOtherAllele",
]


def _write_model(path, metadata, header, rows):
    lines = [
        "###PGS CATALOG SCORING FILE",
        "#format_version=2.0",
        *metadata,
        "\t".join(header),
        *["\t".join(row) for row in rows],
    ]
    with gzip.open(path, "wb") as file:
        file.write(("\n".join(lines) + "\n").encode("utf-8"))
    return path


def _write_vcf(path, build, records):
    lines = [
        "##fileformat=VCFv4.2",
        f"##reference={build}",
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1",
    ]
    for chrom, pos, rsid, ref, alt, genotype in records:
        lines.append(
            f"{chrom}\t{pos}\t{rsid}\t{ref}\t{alt}\t.\tPASS\t."
            f"\tGT\t{genotype}"
        )
    with gzip.open(path, "wb") as file:
        file.write(("\n".join(lines) + "\n").encode("utf-8"))
    return path


def _patch_model(monkeypatch, model_path):
    import app.modules.wes_analysis.prs.prs_pipeline as pipeline

    monkeypatch.setattr(
        pipeline,
        "get_prs_model",
        lambda disease: load_pgs_model(str(model_path)),
    )
    monkeypatch.setattr(pipeline, "get_reference_data", lambda: {})
    return pipeline


def _harmonized_row(
    *,
    chr_position="100",
    hm_chr="1",
    hm_pos="500",
    beta="2.0",
    rsid="",
    hm_rsid="",
    effect_allele="G",
    other_allele="A",
):
    return [
        "1",
        chr_position,
        effect_allele,
        other_allele,
        beta,
        "liftover",
        hm_rsid,
        hm_chr,
        hm_pos,
        "",
    ]


def test_harmonized_model_uses_hm_positions_with_grch38_vcf(
    tmp_path,
    monkeypatch,
):
    model_path = _write_model(
        tmp_path / "model.txt.gz",
        ["#genome_build=GRCh37", "#HmPOS_build=GRCh38"],
        HARMONIZED_HEADER,
        [_harmonized_row()],
    )
    vcf_path = _write_vcf(
        tmp_path / "grch38.vcf.gz",
        "GRCh38",
        [("1", 500, "rs1", "A", "G", "0/1")],
    )
    pipeline = _patch_model(monkeypatch, model_path)

    result = pipeline.run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path=str(model_path),
        disease="test",
        sample_id="S1",
        match_type="position",
    )

    assert result["status"] == "CALCULATED"
    assert result["build_status"] == "MATCH"
    assert result["effective_model_build"] == "GRCh38"
    assert result["coordinate_source"] == "harmonized"
    assert result["genome_build"] == "GRCh37"
    assert result["pgs_genome_build"] == "GRCh37"
    assert result["unmapped_variants"] == 0
    assert result["prs"] == pytest.approx(2.0)


def test_harmonized_model_with_grch37_vcf_is_build_mismatch(
    tmp_path,
    monkeypatch,
):
    model_path = _write_model(
        tmp_path / "model.txt.gz",
        ["#genome_build=GRCh37", "#HmPOS_build=GRCh38"],
        HARMONIZED_HEADER,
        [_harmonized_row()],
    )
    vcf_path = _write_vcf(
        tmp_path / "grch37.vcf.gz",
        "GRCh37",
        [("1", 100, "rs1", "A", "G", "0/1")],
    )
    pipeline = _patch_model(monkeypatch, model_path)

    result = pipeline.run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path=str(model_path),
        disease="test",
        sample_id="S1",
        match_type="position",
    )

    assert result["status"] == "BUILD_MISMATCH"
    assert result["build_status"] == "MISMATCH"
    assert result["effective_model_build"] == "GRCh38"
    assert result["coordinate_source"] == "harmonized"
    assert result["genome_build"] == "GRCh37"
    assert result["pgs_genome_build"] == "GRCh37"
    assert result["unmapped_variants"] == 0
    assert result["prs"] is None


def test_non_harmonized_grch37_model_with_grch38_vcf_is_mismatch(
    tmp_path,
    monkeypatch,
):
    model_path = _write_model(
        tmp_path / "model.txt.gz",
        ["#genome_build=GRCh37"],
        HARMONIZED_HEADER,
        [_harmonized_row()],
    )
    vcf_path = _write_vcf(
        tmp_path / "grch38.vcf.gz",
        "GRCh38",
        [("1", 500, "rs1", "A", "G", "0/1")],
    )
    pipeline = _patch_model(monkeypatch, model_path)

    result = pipeline.run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path=str(model_path),
        disease="test",
        sample_id="S1",
        match_type="position",
    )

    assert result["status"] == "BUILD_MISMATCH"
    assert result["build_status"] == "MISMATCH"
    assert result["effective_model_build"] == "GRCh37"
    assert result["coordinate_source"] == "original"
    assert result["pgs_genome_build"] == "GRCh37"
    assert result["prs"] is None


@pytest.mark.parametrize(
    "metadata",
    [[], ["#genome_build=NR"]],
    ids=["missing-build", "nr-build"],
)
def test_model_without_known_original_build_is_unknown_and_uses_original_positions(
    tmp_path,
    monkeypatch,
    metadata,
):
    model_path = _write_model(
        tmp_path / "model.txt.gz",
        metadata,
        HARMONIZED_HEADER,
        [
            _harmonized_row(
                chr_position="100",
                hm_chr="9",
                hm_pos="999",
            )
        ],
    )
    vcf_path = _write_vcf(
        tmp_path / "grch38.vcf.gz",
        "GRCh38",
        [("1", 100, "rs1", "A", "G", "0/1")],
    )
    pipeline = _patch_model(monkeypatch, model_path)

    result = pipeline.run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path=str(model_path),
        disease="test",
        sample_id="S1",
        match_type="position",
    )

    assert result["status"] != "BUILD_MISMATCH"
    assert result["build_status"] == "UNKNOWN"
    assert result["effective_model_build"] is None
    assert result["coordinate_source"] == "original"
    assert "not verified" in result["warning"]
    assert result["prs"] == pytest.approx(2.0)


def test_empty_hm_coordinates_are_unmapped_and_counted_in_weight_fraction(
    tmp_path,
    monkeypatch,
):
    model_path = _write_model(
        tmp_path / "model.txt.gz",
        ["#genome_build=GRCh37", "#HmPOS_build=GRCh38"],
        HARMONIZED_HEADER,
        [
            _harmonized_row(beta="2.0"),
            _harmonized_row(hm_chr="", hm_pos="600", beta="3.0"),
            _harmonized_row(hm_chr="1", hm_pos="", beta="5.0"),
        ],
    )
    vcf_path = _write_vcf(
        tmp_path / "grch38.vcf.gz",
        "GRCh38",
        [("1", 500, "rs1", "A", "G", "0/1")],
    )

    loaded = load_pgs_model(str(model_path))
    assert loaded["unmapped_variants"] == 2
    assert [variant["unmapped"] for variant in loaded["variants"]] == [
        False,
        True,
        True,
    ]

    vcf_variant = {
        "chrom": "1",
        "pos": 500,
        "id": "rs1",
        "ref": "A",
        "alt": "G",
        "genotype": "0/1",
    }
    matches = match_variants(
        [vcf_variant],
        loaded["variants"],
        match_type="position",
    )
    assert [match["status"] for match in matches] == [
        "MATCHED",
        "UNMAPPED",
        "UNMAPPED",
    ]

    pipeline = _patch_model(monkeypatch, model_path)
    result = pipeline.run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path=str(model_path),
        disease="test",
        sample_id="S1",
        match_type="position",
    )

    assert result["status"] == "PARTIAL_COVERAGE"
    assert result["prs"] == pytest.approx(2.0)
    assert result["unmapped_variants"] == 2
    assert result["qc"]["n_total"] == 3
    assert result["qc"]["n_matched"] == 1
    assert result["qc"]["n_scored"] == 1
    assert result["qc"]["unmapped_variants"] == 2
    assert result["qc"]["coverage"] == pytest.approx(1 / 3)
    assert result["qc"]["weight_fraction"] == pytest.approx(2.0 / 10.0)


def test_rsid_cad_style_harmonized_file_loads_and_indels_are_unsupported(
    tmp_path,
    monkeypatch,
):
    model_path = _write_model(
        tmp_path / "model.txt.gz",
        ["#genome_build=NR", "#HmPOS_build=GRCh38"],
        CAD_HEADER,
        [
            ["rsI1", "1", "", "I", "0.5", "loc", "ENSEMBL", "rsI1", "1", "500", ""],
            ["rsD1", "2", "", "D", "0.4", "loc", "ENSEMBL", "rsD1", "2", "700", ""],
            ["", "3", "", "G", "1.0", "loc", "ENSEMBL", "rsGOOD", "3", "900", ""],
        ],
    )

    loaded = load_pgs_model(str(model_path))
    assert loaded["effective_model_build"] == "GRCh38"
    assert loaded["coordinate_source"] == "harmonized"
    assert loaded["unmapped_variants"] == 0
    assert len(loaded["variants"]) == 3
    assert [variant["rsid"] for variant in loaded["variants"]] == [
        "rsI1",
        "rsD1",
        "rsGOOD",
    ]
    assert [variant["pos"] for variant in loaded["variants"]] == [
        500,
        700,
        900,
    ]

    vcf_path = _write_vcf(
        tmp_path / "grch38.vcf.gz",
        "GRCh38",
        [
            ("1", 500, "rsI1", "A", "G", "0/1"),
            ("2", 700, "rsD1", "A", "G", "0/1"),
            ("3", 900, "rsGOOD", "A", "G", "0/1"),
        ],
    )
    pipeline = _patch_model(monkeypatch, model_path)

    result = pipeline.run_prs_pipeline(
        vcf_path=str(vcf_path),
        pgs_path=str(model_path),
        disease="CAD",
        sample_id="S1",
        match_type="rsid",
    )

    assert result["status"] == "PARTIAL_COVERAGE"
    assert result["effective_model_build"] == "GRCh38"
    assert result["coordinate_source"] == "harmonized"
    assert result["unmapped_variants"] == 0
    assert result["excluded_unsupported"] == 2
    assert result["prs"] == pytest.approx(1.0)
    assert result["qc"]["n_total"] == 3
    assert result["qc"]["n_matched"] == 3
    assert result["qc"]["n_scored"] == 1


def test_harmonized_rsid_wrong_locus_uses_hm_coordinates(tmp_path):
    model_path = _write_model(
        tmp_path / "model.txt.gz",
        ["#genome_build=GRCh37", "#HmPOS_build=GRCh38"],
        CAD_HEADER,
        [
            ["rsX", "1", "100", "G", "1.0", "loc", "ENSEMBL", "rsX", "1", "500", ""],
        ],
    )

    loaded = load_pgs_model(str(model_path))
    variant = loaded["variants"][0]

    matching_patient = {
        "chrom": "1",
        "pos": 500,
        "id": "rsX",
        "ref": "A",
        "alt": "G",
        "genotype": "0/1",
    }
    matches = match_variants(
        [matching_patient],
        [variant],
        match_type="rsid",
    )
    assert matches[0]["status"] == "MATCHED"
    assert matches[0]["matched_by"] == "rsid"
    assert matches[0]["vcf_variant"] is matching_patient

    old_position_patient = {
        "chrom": "1",
        "pos": 100,
        "id": "rsX",
        "ref": "A",
        "alt": "G",
        "genotype": "0/1",
    }
    wrong_locus = match_variants(
        [old_position_patient],
        [variant],
        match_type="rsid",
    )
    assert wrong_locus[0]["status"] == "WRONG_LOCUS"
    assert wrong_locus[0]["vcf_variant"] is None
