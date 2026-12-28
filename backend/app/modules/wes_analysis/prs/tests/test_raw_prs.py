from typing import Dict, Iterable, Optional

import pytest

from app.modules.wes_analysis.prs.allele_aligner import align_effect_allele
from app.modules.wes_analysis.prs.dosage import genotype_to_dosage
from app.modules.wes_analysis.prs.prs_calculator import calculate_prs


def _make_match(
    *,
    effect_allele: str,
    ref: str,
    alt: str,
    genotype: str,
    beta: float,
    other_allele: str = "",
) -> Dict:
    return {
        "chrom": "1",
        "pos": 100,
        "rsid": "rsTEST",
        "status": "MATCHED",
        "vcf_variant": {
            "chrom": "1",
            "pos": 100,
            "id": "rsTEST",
            "ref": ref,
            "alt": alt,
            "genotype": genotype,
        },
        "effect_allele": effect_allele,
        "other_allele": other_allele,
        "beta": beta,
    }


def _score(
    matches: Iterable[Dict],
) -> tuple[Dict, list[Dict]]:
    aligned = [align_effect_allele(match) for match in matches]
    return calculate_prs(aligned), aligned


def test_aligned_het_and_hom_prs_by_hand():
    # 0/1 * 0.5 = 0.5; 1/1 * 0.25 = 2 * 0.25 = 0.5; total = 1.0
    result, aligned = _score([
        _make_match(
            effect_allele="G",
            other_allele="A",
            ref="A",
            alt="G",
            genotype="0/1",
            beta=0.5,
        ),
        _make_match(
            effect_allele="G",
            other_allele="A",
            ref="A",
            alt="G",
            genotype="1/1",
            beta=0.25,
        ),
    ])

    assert [m["alignment_status"] for m in aligned] == [
        "ALIGNED",
        "ALIGNED",
    ]
    assert result["prs"] == pytest.approx(1.0)
    assert [c["dosage"] for c in result["contributions"]] == [1, 2]
    assert result["excluded_ambiguous"] == 0
    assert result["excluded_missing_gt"] == 0
    assert result["excluded_unsupported"] == 0


def test_reversed_het_and_hom_use_two_minus_alt_dosage():
    # VCF REF is the effect allele A; ALT is G.
    # 0/1: ALT dosage 1 -> effect allele A dosage 1 -> 1 * 2.0 = 2.0
    # 0/0: ALT dosage 0 -> dosage 2 -> 2 * 3.0 = 6.0
    # 1/1: ALT dosage 2 -> dosage 0 -> 0 * 5.0 = 0.0
    # total = 8.0
    result, aligned = _score([
        _make_match(
            effect_allele="A",
            other_allele="G",
            ref="A",
            alt="G",
            genotype="0/1",
            beta=2.0,
        ),
        _make_match(
            effect_allele="A",
            other_allele="G",
            ref="A",
            alt="G",
            genotype="0/0",
            beta=3.0,
        ),
        _make_match(
            effect_allele="A",
            other_allele="G",
            ref="A",
            alt="G",
            genotype="1/1",
            beta=5.0,
        ),
    ])

    assert [m["alignment_status"] for m in aligned] == [
        "REVERSED",
        "REVERSED",
        "REVERSED",
    ]
    assert result["prs"] == pytest.approx(8.0)
    assert [c["dosage"] for c in result["contributions"]] == [1, 2, 0]


@pytest.mark.parametrize(
    "effect,other,ref,alt",
    [
        ("A", "T", "A", "T"),
        ("T", "A", "A", "T"),
        ("C", "G", "C", "G"),
        ("G", "C", "C", "G"),
        ("A", "", "A", "T"),
    ],
)
def test_strand_ambiguous_snps_are_excluded(
    effect: str,
    other: str,
    ref: str,
    alt: str,
):
    result, aligned = _score([
        _make_match(
            effect_allele=effect,
            other_allele=other,
            ref=ref,
            alt=alt,
            genotype="0/1",
            beta=5.0,
        ),
    ])

    assert aligned[0]["alignment_status"] == "AMBIGUOUS"
    assert result["prs"] == 0.0
    assert result["contributions"] == []
    assert result["excluded_ambiguous"] == 1


@pytest.mark.parametrize(
    "genotype",
    ["./.", ".", ".|.", "0/.", "./1", ".|1", "1|."],
)
def test_genotype_to_dosage_never_raises_for_missing(genotype: str):
    assert genotype_to_dosage(genotype) is None


def test_missing_genotypes_are_excluded_and_counted():
    result, aligned = _score([
        _make_match(
            effect_allele="G",
            other_allele="A",
            ref="A",
            alt="G",
            genotype="./.",
            beta=1.0,
        ),
        _make_match(
            effect_allele="A",
            other_allele="G",
            ref="A",
            alt="G",
            genotype="0/.",
            beta=1.0,
        ),
        _make_match(
            effect_allele="G",
            other_allele="A",
            ref="A",
            alt="G",
            genotype="./1",
            beta=1.0,
        ),
    ])

    assert [m["alignment_status"] for m in aligned] == [
        "ALIGNED",
        "REVERSED",
        "ALIGNED",
    ]
    assert result["prs"] == 0.0
    assert result["contributions"] == []
    assert result["excluded_missing_gt"] == 3
    assert result["excluded_ambiguous"] == 0
    assert result["excluded_unsupported"] == 0


@pytest.mark.parametrize(
    "effect,ref,alt",
    [
        ("I", "A", "AT"),
        ("D", "AT", "A"),
        ("*", "A", "G"),
        ("", "A", "G"),
    ],
)
def test_indels_and_non_acgt_effect_alleles_are_unsupported(
    effect: str,
    ref: str,
    alt: str,
):
    result, aligned = _score([
        _make_match(
            effect_allele=effect,
            ref=ref,
            alt=alt,
            genotype="0/1",
            beta=2.0,
        ),
    ])

    assert aligned[0]["alignment_status"] == "UNSUPPORTED"
    assert result["prs"] == 0.0
    assert result["contributions"] == []
    assert result["excluded_unsupported"] == 1


@pytest.mark.parametrize(
    "effect,other,ref,alt",
    [
        ("C", "CAAA", "C", "CAAA"),
        ("T", "TC", "TC", "T"),
        ("G", "GA", "GA", "G"),
    ],
)
def test_single_base_effect_with_non_acgt_other_allele_is_unsupported(
    effect: str,
    other: str,
    ref: str,
    alt: str,
):
    result, aligned = _score([
        _make_match(
            effect_allele=effect,
            other_allele=other,
            ref=ref,
            alt=alt,
            genotype="0/1",
            beta=2.0,
        ),
    ])

    assert aligned[0]["alignment_status"] == "UNSUPPORTED"
    assert result["prs"] == 0.0
    assert result["contributions"] == []
    assert result["excluded_unsupported"] == 1


def test_multiallelic_site_uses_effect_allele_index():
    # ALT=T,G with REF=A: effect G is index 2; complement C is absent.
    # 0/2 with effect G -> dosage 1; 1 * 1.5 = 1.5
    # ALT=C,T with REF=A: effect C is index 1; complement G is absent.
    # 1/1 with effect C -> dosage 2; 2 * 2.0 = 4.0
    # total = 5.5
    result, aligned = _score([
        _make_match(
            effect_allele="G",
            ref="A",
            alt="T,G",
            genotype="0/2",
            beta=1.5,
        ),
        _make_match(
            effect_allele="C",
            ref="A",
            alt="C,T",
            genotype="1/1",
            beta=2.0,
        ),
    ])

    assert [m["alignment_status"] for m in aligned] == [
        "ALIGNED",
        "ALIGNED",
    ]
    assert [m["effect_allele_index"] for m in aligned] == [2, 1]
    assert result["prs"] == pytest.approx(5.5)
    assert [c["dosage"] for c in result["contributions"]] == [1, 2]
    assert result["excluded_ambiguous"] == 0
    assert result["excluded_missing_gt"] == 0
    assert result["excluded_unsupported"] == 0


@pytest.mark.parametrize(
    "effect,ref,alt",
    [
        ("A", "T", "A,G"),  # complement T is in REF
        ("G", "A", "C,T"),  # complement C is in ALT
    ],
)
def test_multiallelic_empty_other_with_complement_is_ambiguous(
    effect: str,
    ref: str,
    alt: str,
):
    result, aligned = _score([
        _make_match(
            effect_allele=effect,
            other_allele="",
            ref=ref,
            alt=alt,
            genotype="0/1",
            beta=2.0,
        ),
    ])

    assert aligned[0]["alignment_status"] == "AMBIGUOUS"
    assert result["prs"] == 0.0
    assert result["contributions"] == []
    assert result["excluded_ambiguous"] == 1


def test_multiallelic_empty_other_without_complement_is_aligned():
    result, aligned = _score([
        _make_match(
            effect_allele="A",
            other_allele="",
            ref="C",
            alt="A,G",
            genotype="0/1",
            beta=2.0,
        ),
    ])

    assert aligned[0]["alignment_status"] == "ALIGNED"
    assert aligned[0]["effect_allele_index"] == 1
    assert result["prs"] == pytest.approx(2.0)
    assert result["excluded_ambiguous"] == 0
    assert result["scored_multiallelic"] == 1


def test_biallelic_empty_other_behavior_unchanged():
    result, aligned = _score([
        _make_match(
            effect_allele="A",
            other_allele="",
            ref="T",
            alt="A",
            genotype="0/1",
            beta=2.0,
        ),
        _make_match(
            effect_allele="A",
            other_allele="",
            ref="C",
            alt="A",
            genotype="0/1",
            beta=2.0,
        ),
        _make_match(
            effect_allele="A",
            other_allele="",
            ref="A",
            alt="C",
            genotype="0/1",
            beta=2.0,
        ),
    ])

    assert [m["alignment_status"] for m in aligned] == [
        "AMBIGUOUS",
        "ALIGNED",
        "REVERSED",
    ]
    assert result["prs"] == pytest.approx(4.0)
    assert result["excluded_ambiguous"] == 1


def test_multiallelic_with_provided_other_allele_is_unchanged():
    # other_allele G is used for ambiguity checking; VCF REF T is ignored
    # for this purpose because the model provided other_allele.
    result, aligned = _score([
        _make_match(
            effect_allele="A",
            other_allele="G",
            ref="T",
            alt="A,G",
            genotype="0/1",
            beta=2.0,
        ),
    ])

    assert aligned[0]["alignment_status"] == "ALIGNED"
    assert aligned[0]["effect_allele_index"] == 1
    assert result["prs"] == pytest.approx(2.0)
    assert result["excluded_ambiguous"] == 0


def test_pipeline_exposes_exclusion_counts(monkeypatch):
    import app.modules.wes_analysis.prs.prs_pipeline as pipeline

    pgs_variant = {
        "rsid": "rsTEST",
        "chrom": "1",
        "pos": 100,
        "effect_allele": "A",
        "other_allele": "T",
        "beta": 1.0,
    }
    vcf_variant = {
        "chrom": "1",
        "pos": 100,
        "id": "rsTEST",
        "ref": "A",
        "alt": "T",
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
        "get_reference_data",
        lambda: {},
    )

    result = pipeline.run_prs_pipeline(
        vcf_path="unused.vcf.gz",
        pgs_path="unused.txt.gz",
        disease="Type 2 diabetes",
        sample_id="S1",
        match_type="rsid",
    )

    assert result["status"] == "INSUFFICIENT_COVERAGE"
    assert result["prs"] is None
    assert result["score_100"] is None
    assert result["excluded_ambiguous"] == 1
    assert result["excluded_missing_gt"] == 0
    assert result["excluded_unsupported"] == 0
