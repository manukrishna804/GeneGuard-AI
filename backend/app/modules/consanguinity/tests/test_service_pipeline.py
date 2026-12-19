from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import pytest

from app.modules.consanguinity.assessment_builder import (
    build_assessment_response,
)
from app.modules.consanguinity.inheritance import (
    INHERITANCE_SOURCE_CONDITION_MAPPING,
    INHERITANCE_SOURCE_VARIANT,
)
from app.modules.consanguinity.schemas import (
    ConsanguinityInfo,
    ConsanguinityType,
    EligibilityReason,
    FamilyHistoryEntry,
    FindingEligibility,
    FindingType,
    GeneticVariant,
    ParentSex,
    VariantClassification,
    VariantRiskResult,
)
import app.modules.consanguinity.service as service_module
from app.modules.consanguinity.service import (
    assess_offspring_risk_from_vcfs,
)

CFTR = ("7", 117199644, "G", "A")
CFTR_2 = ("7", 117199700, "C", "T")
HBB = ("11", 5227002, "A", "G")
X_LINKED = ("X", 1000, "A", "G")
MT_VARIANT = ("MT", 100, "A", "G")
VUS_KEY = ("7", 117199800, "G", "A")


def _row(
    chrom: str = "7",
    pos: int = 117199644,
    ref: str = "G",
    alt: str = "A",
    gt: str = "0/1",
    info: str = "GENE=CFTR",
) -> str:
    return "\t".join(
        [
            chrom,
            str(pos),
            ".",
            ref,
            alt,
            ".",
            "PASS",
            info,
            "GT",
            gt,
        ]
    )


def _annotation(
    classification: VariantClassification = (
        VariantClassification.PATHOGENIC
    ),
    condition: str | None = "Cystic fibrosis",
    inheritance: str | None = "Autosomal recessive",
    evidence_sources: list[str] | None = None,
) -> dict:
    fields: dict = {
        "classification": classification,
        "condition": condition,
        "inheritance": inheritance,
        "evidence_sources": (
            list(evidence_sources)
            if evidence_sources is not None
            else ["ClinVar"]
        ),
    }
    return fields


def _cftr_annotations() -> dict:
    return {
        CFTR: _annotation(),
        CFTR_2: _annotation(),
        HBB: _annotation(condition="Sickle cell disease"),
    }


# ---------------------------------------------------------------------------
# 1. Shared heterozygous pathogenic variant -> eligible risk
# ---------------------------------------------------------------------------


def test_service_shared_heterozygous_pathogenic_calculates_risk(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])
    provider = fake_provider_cls(
        {
            CFTR: _annotation(
                evidence_sources=["ClinVar", "FakeProviderDB"],
            )
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.status == "completed"
    assert response.shared_risk_count == 1
    assert len(response.risks) == 1
    risk = response.risks[0]
    assert risk.finding_id == "shared_variant:CFTR:7:117199644:G:A"
    assert risk.gene == "CFTR"
    assert risk.condition == "Cystic fibrosis"
    assert risk.inheritance == "autosomal_recessive"
    assert risk.parent1_status == "carrier"
    assert risk.parent2_status == "carrier"
    assert risk.affected_probability == pytest.approx(0.25)
    assert risk.carrier_probability == pytest.approx(0.50)
    assert risk.unaffected_probability == pytest.approx(0.25)
    assert risk.evidence_sources == ["ClinVar", "FakeProviderDB"]
    assert "Cystic fibrosis" in risk.explanation

    assert len(response.findings) == 1
    finding = response.findings[0]
    assert finding.finding_id == risk.finding_id
    assert finding.finding_type == FindingType.SHARED_VARIANT
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert finding.reason_code == EligibilityReason.CALCULATED
    assert finding.calculation is not None
    assert finding.calculation.affected_probability == pytest.approx(0.25)
    assert finding.inheritance_source == INHERITANCE_SOURCE_VARIANT

    assert response.interventions
    assert response.parsing_summaries[0].genome_build == "GRCh38"
    assert response.parsing_summaries[1].variants_returned == 1
    assert response.annotation_summaries[0].annotated == 1
    assert response.annotation_summaries[1].annotated == 1
    assert "shared_variants" in response.parent_comparison_counts
    assert response.parent_comparison_counts["shared_variants"] == 1
    assert response.uncertain_variant_count == 0
    assert response.unclassified_variant_count == 0


# ---------------------------------------------------------------------------
# 2. Parent-only carrier +/- explicit tested-negative assertion
# ---------------------------------------------------------------------------


def test_service_parent_only_requires_tested_negative_assertion(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1 = write_vcf(tmp_path / "p1.vcf", [_row()])
    p2 = write_vcf(tmp_path / "p2.vcf", [])
    provider = fake_provider_cls({CFTR: _annotation()})

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.risks == []
    assert response.shared_risk_count == 0
    assert response.interventions == []
    assert len(response.findings) == 1
    finding = response.findings[0]
    assert finding.finding_type == FindingType.PARENT_ONLY
    assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
    assert (
        finding.reason_code
        == EligibilityReason.OTHER_PARENT_STATUS_UNKNOWN
    )
    assert finding.reason == (
        "The other parent's status for this gene is not established: no "
        "qualifying variant was detected in the supplied data, but absence "
        "from a VCF is not evidence of non-carrier status unless the gene "
        "was tested and covered. Provide an explicit negative result to "
        "enable calculation."
    )
    assert any(
        "absence from a VCF is not evidence of non-carrier status"
        in limitation
        for limitation in response.limitations
    )


def test_service_parent_only_tested_negative_eligible_zero_affected_and_no_intervention(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1 = write_vcf(tmp_path / "p1.vcf", [_row()])
    p2 = write_vcf(tmp_path / "p2.vcf", [])
    provider = fake_provider_cls({CFTR: _annotation()})

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        parent2_tested_negative_genes=["CFTR"],
    )

    assert len(response.risks) == 1
    risk = response.risks[0]
    assert risk.finding_id == "parent_only:CFTR:7:117199644:G:A"
    assert risk.parent1_status == "carrier"
    assert risk.parent2_status == "tested_negative"
    assert risk.affected_probability == pytest.approx(0.0)
    assert risk.carrier_probability == pytest.approx(0.5)
    assert risk.unaffected_probability == pytest.approx(0.5)
    residual_text = (
        "Based on an explicit negative-test assertion for this gene. "
        "Residual risk from untested variants, test sensitivity limits "
        "and de novo variants is not modeled."
    )
    assert residual_text in risk.explanation
    assert response.shared_risk_count == 1
    assert response.interventions == []
    assert any(
        "negative results do not exclude residual risk"
        in limitation
        for limitation in response.limitations
    )


# ---------------------------------------------------------------------------
# 3. Carrier + other parent VUS
# ---------------------------------------------------------------------------


def test_service_carrier_plus_other_parent_vus_not_calculable(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1 = write_vcf(tmp_path / "p1.vcf", [_row()])
    p2 = write_vcf(
        tmp_path / "p2.vcf",
        [_row(pos=CFTR_2[1], ref=CFTR_2[2], alt=CFTR_2[3])],
    )
    provider = fake_provider_cls(
        {
            CFTR: _annotation(),
            CFTR_2: _annotation(
                classification=VariantClassification.VUS,
            ),
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    parent_only = [
        finding
        for finding in response.findings
        if finding.finding_type == FindingType.PARENT_ONLY
    ]
    assert len(parent_only) == 1
    finding = parent_only[0]
    assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
    assert (
        finding.reason_code
        == EligibilityReason.OTHER_PARENT_UNCERTAIN_VARIANT
    )
    assert finding.parent2_status == "uncertain_variant_only"
    assert response.risks == []
    assert response.interventions == []
    assert response.uncertain_variant_count == 1
    assert any(
        variant.classification == VariantClassification.VUS
        for variant in finding.parent2_variants
    )


# ---------------------------------------------------------------------------
# 4. VUS in both parents with the same key
# ---------------------------------------------------------------------------


def test_service_vus_both_parents_excluded_and_counted(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    row = _row(pos=VUS_KEY[1], ref=VUS_KEY[2], alt=VUS_KEY[3])
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])
    provider = fake_provider_cls(
        {
            VUS_KEY: _annotation(
                classification=VariantClassification.VUS,
            )
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    uncertain = [
        finding
        for finding in response.findings
        if finding.finding_type == FindingType.UNCERTAIN_VARIANT
    ]
    assert len(uncertain) == 2
    for finding in uncertain:
        assert finding.eligibility == FindingEligibility.EXCLUDED
        assert (
            finding.reason_code
            == EligibilityReason.UNCERTAIN_CLASSIFICATION
        )
    ids = [finding.finding_id for finding in uncertain]
    assert len(set(ids)) == 2
    assert response.uncertain_variant_count == 2
    assert response.risks == []


# ---------------------------------------------------------------------------
# 5. UNKNOWN classification counted, no finding
# ---------------------------------------------------------------------------


def test_service_unknown_classification_counted_no_finding(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    row = _row(pos=VUS_KEY[1], ref=VUS_KEY[2], alt=VUS_KEY[3])
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [])
    provider = fake_provider_cls({})

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.unclassified_variant_count == 1
    assert response.uncertain_variant_count == 0
    assert response.findings == []
    assert response.risks == []
    assert response.annotation_summaries[0].not_found == 1
    assert any(
        "Unannotated or unclassified variants" in limitation
        for limitation in response.limitations
    )


# ---------------------------------------------------------------------------
# 6. Two independent shared conditions
# ---------------------------------------------------------------------------


def test_service_two_independent_shared_conditions_two_risks(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    rows = [
        _row(),
        _row(chrom="11", pos=5227002, ref="A", alt="G", info="GENE=HBB"),
    ]
    p1 = write_vcf(tmp_path / "p1.vcf", rows)
    p2 = write_vcf(tmp_path / "p2.vcf", rows)
    provider = fake_provider_cls(_cftr_annotations())

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.shared_risk_count == 2
    assert len(response.risks) == 2
    assert {risk.gene for risk in response.risks} == {"CFTR", "HBB"}
    for risk in response.risks:
        assert risk.affected_probability == pytest.approx(0.25)
    assert len(response.findings) == 2
    assert all(
        finding.finding_type == FindingType.SHARED_VARIANT
        for finding in response.findings
    )


# ---------------------------------------------------------------------------
# 7. Inheritance resolution paths
# ---------------------------------------------------------------------------


def test_service_inheritance_unknown_not_calculable(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])
    provider = fake_provider_cls(
        {
            CFTR: _annotation(
                condition="Beta thalassemia",
                inheritance=None,
            )
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.risks == []
    finding = response.findings[0]
    assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
    assert (
        finding.reason_code == EligibilityReason.INHERITANCE_UNKNOWN
    )


def test_service_inheritance_from_provider_and_development_mapping_caveat(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])

    provider_annotation = fake_provider_cls(
        {
            CFTR: _annotation(
                condition="Unmapped condition",
                inheritance="Autosomal recessive",
            )
        }
    )
    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider_annotation,
    )
    finding = response.findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert finding.inheritance_source == INHERITANCE_SOURCE_VARIANT
    assert not any(
        "development condition mapping" in caveat
        for caveat in finding.caveats
    )

    provider_dev_mapping = fake_provider_cls(
        {
            CFTR: _annotation(
                condition="Cystic fibrosis",
                inheritance=None,
            )
        }
    )
    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider_dev_mapping,
    )
    finding = response.findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert (
        finding.inheritance_source
        == INHERITANCE_SOURCE_CONDITION_MAPPING
    )
    assert any(
        "development condition mapping" in caveat
        and "not authoritative" in caveat
        for caveat in finding.caveats
    )
    assert any(
        "development condition mapping" in limitation
        and "not authoritative" in limitation
        for limitation in response.limitations
    )


def test_service_unparseable_inheritance_text_with_dev_mapping_caveat(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])
    provider = fake_provider_cls(
        {
            CFTR: _annotation(
                condition="Cystic fibrosis",
                inheritance="Digenic",
            )
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    finding = response.findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert (
        finding.inheritance_source
        == INHERITANCE_SOURCE_CONDITION_MAPPING
    )
    assert any(
        "Digenic" in caveat
        and "could not be interpreted" in caveat
        for caveat in finding.caveats
    )


# ---------------------------------------------------------------------------
# 8. X-linked requiring parental sex
# ---------------------------------------------------------------------------


def test_service_x_linked_sex_dependency(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    female_row = _row(
        chrom="X",
        pos=1000,
        ref="A",
        alt="G",
        gt="0/1",
        info="GENE=DMD",
    )
    male_row = _row(
        chrom="X",
        pos=1000,
        ref="A",
        alt="G",
        gt="1",
        info="GENE=DMD",
    )
    p1 = write_vcf(tmp_path / "p1.vcf", [female_row])
    p2 = write_vcf(tmp_path / "p2.vcf", [male_row])
    provider = fake_provider_cls(
        {
            X_LINKED: _annotation(
                condition="Duchenne muscular dystrophy",
                inheritance="X-linked recessive",
            )
        }
    )

    without_sex = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )
    finding = without_sex.findings[0]
    assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
    assert (
        finding.reason_code
        == EligibilityReason.PARENT_GENOTYPE_UNKNOWN
    )
    assert without_sex.risks == []
    assert any(
        "X-linked or mitochondrial finding" in limitation
        for limitation in without_sex.limitations
    )

    with_sex = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        parent1_sex=ParentSex.FEMALE,
        parent2_sex=ParentSex.MALE,
    )
    finding = with_sex.findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert finding.reason_code == EligibilityReason.CALCULATED
    assert finding.calculation is not None
    assert set(finding.calculation.by_offspring_sex) == {
        "male",
        "female",
    }
    assert len(with_sex.risks) == 1
    risk = with_sex.risks[0]
    assert risk.parent1_status == "carrier"
    assert risk.parent2_status == "affected"


# ---------------------------------------------------------------------------
# 9. Mitochondrial transmission-only
# ---------------------------------------------------------------------------


def test_service_mitochondrial_shared_transmission_only_no_risk_entry(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    row = _row(
        chrom="MT",
        pos=100,
        ref="A",
        alt="G",
        gt="0/1",
        info="GENE=MT-TL1",
    )
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])
    provider = fake_provider_cls(
        {
            MT_VARIANT: _annotation(
                condition="Mitochondrial condition",
                inheritance="Mitochondrial",
            )
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        parent1_sex=ParentSex.FEMALE,
        parent2_sex=ParentSex.MALE,
    )

    finding = response.findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert (
        finding.reason_code
        == EligibilityReason.CALCULATED_TRANSMISSION_ONLY
    )
    assert finding.calculation is not None
    assert finding.calculation.affected_probability is None
    assert finding.calculation.transmission_probability is not None
    assert finding.calculation.transmission_probability > 0
    assert response.risks == []
    assert response.shared_risk_count == 0
    assert response.interventions


# ---------------------------------------------------------------------------
# 10. Same gene, different variants
# ---------------------------------------------------------------------------


def test_service_same_gene_different_variants_pending_and_candidate_string(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1 = write_vcf(tmp_path / "p1.vcf", [_row()])
    p2 = write_vcf(
        tmp_path / "p2.vcf",
        [_row(pos=CFTR_2[1], ref=CFTR_2[2], alt=CFTR_2[3])],
    )
    provider = fake_provider_cls(
        {
            CFTR: _annotation(),
            CFTR_2: _annotation(
                classification=VariantClassification.LIKELY_PATHOGENIC,
            ),
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.risks == []
    findings = [
        finding
        for finding in response.findings
        if finding.finding_type
        == FindingType.SAME_GENE_DIFFERENT_VARIANT
    ]
    assert len(findings) == 1
    finding = findings[0]
    assert finding.eligibility == FindingEligibility.PENDING_EVALUATION
    assert (
        finding.reason_code
        == EligibilityReason.PENDING_COMPOUND_HET_EVALUATION
    )
    assert finding.calculation is None
    assert len(response.compound_heterozygous_candidates) == 1
    assert (
        "Potential compound-heterozygous candidate; phase and clinical "
        "evidence require further evaluation."
        in response.compound_heterozygous_candidates[0]
    )


def test_service_benign_or_vus_does_not_create_compound_candidate(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1 = write_vcf(tmp_path / "p1.vcf", [_row()])
    p2 = write_vcf(
        tmp_path / "p2.vcf",
        [
            _row(pos=CFTR_2[1], ref=CFTR_2[2], alt=CFTR_2[3]),
            _row(pos=VUS_KEY[1], ref=VUS_KEY[2], alt=VUS_KEY[3]),
        ],
    )
    provider = fake_provider_cls(
        {
            CFTR: _annotation(),
            CFTR_2: _annotation(
                classification=VariantClassification.BENIGN,
            ),
            VUS_KEY: _annotation(
                classification=VariantClassification.VUS,
            ),
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.compound_heterozygous_candidates == []
    assert not any(
        finding.finding_type
        == FindingType.SAME_GENE_DIFFERENT_VARIANT
        for finding in response.findings
    )


# ---------------------------------------------------------------------------
# 11. Shared variant plus other qualifying variant in same gene (1/2)
# ---------------------------------------------------------------------------


def test_service_multiallelic_shared_variant_other_qualifying_gene_caveat(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    parent1_row = _row(
        pos=100,
        ref="G",
        alt="A,C",
        gt="1/2",
        info="GENE=CFTR",
    )
    parent2_row = _row(
        pos=100,
        ref="G",
        alt="A",
        gt="0/1",
        info="GENE=CFTR",
    )
    p1 = write_vcf(tmp_path / "p1.vcf", [parent1_row])
    p2 = write_vcf(tmp_path / "p2.vcf", [parent2_row])
    provider = fake_provider_cls(
        {
            ("7", 100, "G", "A"): _annotation(),
            ("7", 100, "G", "C"): _annotation(),
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    shared = [
        finding
        for finding in response.findings
        if finding.finding_type == FindingType.SHARED_VARIANT
    ]
    assert len(shared) == 1
    finding = shared[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    expected = (
        "Parent 1 carries other qualifying variants in this gene; "
        "per-variant genotype may not represent gene-level status and "
        "phase is not resolved (see compound-heterozygous evaluation)."
    )
    assert expected in finding.caveats


# ---------------------------------------------------------------------------
# 12. Provider errors handled per variant
# ---------------------------------------------------------------------------


def test_service_provider_error_completes_with_failure_report(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1 = write_vcf(tmp_path / "p1.vcf", [_row()])
    p2 = write_vcf(tmp_path / "p2.vcf", [])
    provider = fake_provider_cls(
        annotations={},
        fail_keys={CFTR},
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.status == "completed"
    assert response.annotation_summaries[0].failed == 1
    assert response.annotation_summaries[0].annotated == 0
    assert response.unclassified_variant_count == 1
    assert response.risks == []
    assert response.findings == []
    assert any(
        warning.startswith("Annotation failed for 1 variants of parent1:")
        for warning in response.warnings
    )
    assert any(
        "Annotation failed for one or more variants" in limitation
        for limitation in response.limitations
    )


def test_service_default_provider_is_constructed_and_monkeypatchable(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])
    created: list = []

    def _factory():
        provider = fake_provider_cls({CFTR: _annotation()})
        created.append(provider)
        return provider

    monkeypatch.setattr(
        service_module,
        "ClinVarProvider",
        _factory,
    )

    response = assess_offspring_risk_from_vcfs(str(p1), str(p2))

    assert response.shared_risk_count == 1
    assert created and created[0].calls == 2


# ---------------------------------------------------------------------------
# 13. Genome build mismatch and unknown build
# ---------------------------------------------------------------------------


def test_service_build_mismatch_skips_variant_level_comparison(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row], reference="GRCh38")
    p2 = write_vcf(tmp_path / "p2.vcf", [row], reference="GRCh37")
    provider = fake_provider_cls({CFTR: _annotation()})

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert not any(
        finding.finding_type == FindingType.SHARED_VARIANT
        for finding in response.findings
    )
    assert any(
        "Variant-level comparison was skipped" in warning
        for warning in response.warnings
    )
    assert any(
        "different genome builds" in limitation
        for limitation in response.limitations
    )


def test_service_unknown_build_warns_and_adds_limitation(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row], reference=None)
    p2 = write_vcf(tmp_path / "p2.vcf", [row], reference=None)
    provider = fake_provider_cls({CFTR: _annotation()})

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert any(
        "Genome build could not be determined from VCF header."
        in warning
        for warning in response.warnings
    )
    assert any(
        "Genome build is unknown or unverified" in limitation
        for limitation in response.limitations
    )


# ---------------------------------------------------------------------------
# 14. Parse diagnostics surfaced
# ---------------------------------------------------------------------------


def test_service_parsing_summaries_include_skipped_counts_and_warnings(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    valid_row = _row(
        chrom="7",
        pos=100,
        ref="G",
        alt="A",
        gt="0/1",
        info="GENE=CFTR",
    )
    malformed_row = "\t".join(
        [
            "7",
            "not-an-int",
            ".",
            "G",
            "A",
            ".",
            "PASS",
            "GENE=CFTR",
            "GT",
            "0/1",
        ]
    )
    p1 = write_vcf(
        tmp_path / "p1.vcf",
        [valid_row, malformed_row],
        reference="GRCh38",
        samples=("S1", "S2"),
    )
    p2 = write_vcf(tmp_path / "p2.vcf", [], reference="GRCh37")
    provider = fake_provider_cls(
        {
            ("7", 100, "G", "A"): _annotation(),
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    summary1 = response.parsing_summaries[0]
    assert summary1.parent == "parent1"
    assert summary1.genome_build == "GRCh38"
    assert summary1.sample_name == "S1"
    assert summary1.records_read == 2
    assert summary1.variants_returned == 1
    assert summary1.skipped_counts.get("invalid_position") == 1
    assert (
        "multiple samples in file; using first: S1"
        in summary1.warnings
    )
    assert any(
        "multiple samples in file; using first: S1"
        in warning
        for warning in response.warnings
    )
    summary2 = response.parsing_summaries[1]
    assert summary2.parent == "parent2"
    assert summary2.genome_build == "GRCh37"


# ---------------------------------------------------------------------------
# 15. Uncertain finding cap in service
# ---------------------------------------------------------------------------


def test_service_vus_findings_capped_warning_but_total_count_kept(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    base_position = 1000
    total = 205
    rows = [
        _row(
            chrom="7",
            pos=base_position + index,
            ref="A",
            alt="G",
            gt="0/1",
            info="GENE=CFTR",
        )
        for index in range(total)
    ]
    annotations = {
        ("7", base_position + index, "A", "G"): _annotation(
            classification=VariantClassification.VUS,
            condition="Cystic fibrosis",
            inheritance="Autosomal recessive",
        )
        for index in range(total)
    }
    p1 = write_vcf(tmp_path / "p1.vcf", rows)
    p2 = write_vcf(tmp_path / "p2.vcf", [])
    provider = fake_provider_cls(annotations)

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    uncertain = [
        finding
        for finding in response.findings
        if finding.finding_type == FindingType.UNCERTAIN_VARIANT
    ]
    assert len(uncertain) == 200
    assert response.uncertain_variant_count == total
    assert any(
        "VUS finding(s) were omitted" in warning
        and "5" in warning
        for warning in response.warnings
    )


# ---------------------------------------------------------------------------
# 16. Determinism and stable ordering
# ---------------------------------------------------------------------------


def test_service_response_is_deterministic_and_finding_ids_unique(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    rows1 = [
        _row(pos=100, info="GENE=CFTR"),
        _row(pos=200, ref="C", alt="T", info="GENE=CFTR"),
        _row(
            chrom="11",
            pos=5227002,
            ref="A",
            alt="G",
            info="GENE=HBB",
        ),
        _row(
            pos=VUS_KEY[1],
            ref=VUS_KEY[2],
            alt=VUS_KEY[3],
            info="GENE=CFTR",
        ),
        _row(chrom="X", pos=3000, ref="A", alt="G", info="GENE=DMD"),
    ]
    rows2 = [
        _row(pos=100, info="GENE=CFTR"),
        _row(
            chrom="11",
            pos=5227002,
            ref="A",
            alt="G",
            gt="0/1",
            info="GENE=HBB",
        ),
        _row(pos=200, ref="C", alt="T", info="GENE=CFTR"),
        _row(
            chrom="1",
            pos=4000,
            ref="A",
            alt="T",
            gt="0/1",
            info="GENE=OTHER",
        ),
    ]
    p1 = write_vcf(tmp_path / "p1.vcf", rows1)
    p2 = write_vcf(tmp_path / "p2.vcf", rows2)
    annotations = {
        ("7", 100, "G", "A"): _annotation(),
        ("7", 200, "C", "T"): _annotation(
            classification=VariantClassification.LIKELY_PATHOGENIC,
        ),
        HBB: _annotation(condition="Sickle cell disease"),
        VUS_KEY: _annotation(classification=VariantClassification.VUS),
        ("X", 3000, "A", "G"): _annotation(
            condition="Duchenne muscular dystrophy",
            inheritance="X-linked recessive",
        ),
        ("1", 4000, "A", "T"): _annotation(
            condition="Cystic fibrosis",
            inheritance="Autosomal recessive",
        ),
    }
    provider = fake_provider_cls(annotations)

    first = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )
    second = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert first.model_dump() == second.model_dump()
    assert first.model_dump_json() == second.model_dump_json()

    ids = [finding.finding_id for finding in first.findings]
    assert len(ids) == len(set(ids))
    type_order = {
        FindingType.SHARED_VARIANT: 0,
        FindingType.PARENT_ONLY: 1,
        FindingType.SAME_GENE_DIFFERENT_VARIANT: 2,
        FindingType.UNCERTAIN_VARIANT: 3,
        FindingType.UNASSIGNED_VARIANT: 4,
    }
    positions = [
        type_order[finding.finding_type]
        for finding in first.findings
    ]
    assert positions == sorted(positions)


# ---------------------------------------------------------------------------
# 17. Intervention gating
# ---------------------------------------------------------------------------


def test_service_interventions_gated_by_positive_affected_probability(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])
    provider = fake_provider_cls({CFTR: _annotation()})

    affected_25 = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )
    assert affected_25.interventions
    assert len(affected_25.interventions) == 1

    p2_empty = write_vcf(tmp_path / "p2_empty.vcf", [])
    affected_0 = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2_empty),
        provider=provider,
        parent2_tested_negative_genes=["CFTR"],
    )
    assert affected_0.risks[0].affected_probability == pytest.approx(0.0)
    assert affected_0.interventions == []


# ---------------------------------------------------------------------------
# 18. Legacy call signatures preserved
# ---------------------------------------------------------------------------


def test_service_legacy_four_positional_arguments_still_work(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])
    monkeypatch.setattr(
        service_module,
        "ClinVarProvider",
        lambda: fake_provider_cls({CFTR: _annotation()}),
    )
    consanguinity = ConsanguinityInfo(
        relationship=ConsanguinityType.FIRST_COUSIN,
    )
    family_history = [
        FamilyHistoryEntry(
            relationship="sibling",
            condition="Cystic fibrosis",
        )
    ]

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        consanguinity,
        family_history,
    )

    assert response.status == "completed"
    assert response.shared_risk_count == 1
    assert response.consanguinity_context is not None
    assert "first-cousin" in response.consanguinity_context.lower()
    assert response.family_history_context
    assert "Cystic fibrosis" in response.family_history_context[0]
    assert response.findings


def test_legacy_build_assessment_response_still_works() -> None:
    risk = VariantRiskResult(
        gene="CFTR",
        condition="Cystic fibrosis",
        inheritance="autosomal_recessive",
        classification=VariantClassification.PATHOGENIC,
        parent1_status="carrier",
        parent2_status="carrier",
        affected_probability=0.25,
        carrier_probability=0.5,
        unaffected_probability=0.25,
        evidence_sources=["ClinVar"],
        explanation="Legacy explanation.",
    )

    response = build_assessment_response(
        [risk],
        ConsanguinityInfo(
            relationship=ConsanguinityType.UNRELATED,
        ),
        [],
    )

    assert response.status == "completed"
    assert response.shared_risk_count == 1
    assert len(response.risks) == 1
    assert response.risks[0].gene == "CFTR"
    assert response.risks[0].finding_id is None
    assert response.interventions
    assert response.findings == []
    assert response.parsing_summaries == []
    assert response.annotation_summaries == []
    assert response.warnings == []
    assert response.unclassified_variant_count == 0
    assert response.parent_comparison_counts == {}
    assert any(
        "De novo variants, incomplete penetrance and variable "
        "expressivity are not modeled" in limitation
        for limitation in response.limitations
    )


def test_service_rejects_invalid_penetrance(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
) -> None:
    p1 = write_vcf(tmp_path / "p1.vcf", [])
    p2 = write_vcf(tmp_path / "p2.vcf", [])

    with pytest.raises(ValueError):
        assess_offspring_risk_from_vcfs(
            str(p1),
            str(p2),
            provider=None,
            penetrance=1.5,
        )
    with pytest.raises(ValueError):
        assess_offspring_risk_from_vcfs(
            str(p1),
            str(p2),
            provider=None,
            penetrance=-0.1,
        )


# ---------------------------------------------------------------------------
# 19. Minimal FastAPI API smoke test (router only)
# ---------------------------------------------------------------------------


def test_api_smoke_assess_vcf_router_only(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("httpx")
    fastapi = pytest.importorskip("fastapi")
    testclient = pytest.importorskip("fastapi.testclient")

    from app.modules.consanguinity.router import router

    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])
    monkeypatch.setattr(
        service_module,
        "ClinVarProvider",
        lambda: fake_provider_cls({CFTR: _annotation()}),
    )

    app = fastapi.FastAPI()
    app.include_router(router)
    client = testclient.TestClient(app)

    with p1.open("rb") as f1, p2.open("rb") as f2:
        response = client.post(
            "/consanguinity/assess-vcf",
            files={
                "parent1_vcf": ("parent1.vcf", f1, "text/plain"),
                "parent2_vcf": ("parent2.vcf", f2, "text/plain"),
            },
            data={
                "relationship": "unrelated",
                "family_history": json.dumps([]),
            },
        )

    assert response.status_code == 200
    payload = response.json()

    # Existing response fields
    assert payload["status"] == "completed"
    assert payload["shared_risk_count"] == 1
    assert len(payload["risks"]) == 1
    assert payload["risks"][0]["gene"] == "CFTR"
    assert payload["risks"][0]["affected_probability"] == pytest.approx(
        0.25
    )
    assert payload["interventions"]
    assert payload["consanguinity_context"] == (
        "No consanguineous relationship was reported."
    )
    assert payload["family_history_context"] == []
    assert payload["limitations"]
    assert payload["uncertain_variant_count"] == 0
    assert payload["compound_heterozygous_candidates"] == []

    # New additive response fields
    assert len(payload["findings"]) == 1
    assert payload["findings"][0]["finding_type"] == "shared_variant"
    assert payload["findings"][0]["finding_id"] == (
        payload["risks"][0]["finding_id"]
    )
    assert len(payload["parsing_summaries"]) == 2
    assert payload["parsing_summaries"][0]["parent"] == "parent1"
    assert len(payload["annotation_summaries"]) == 2
    assert payload["annotation_summaries"][0]["annotated"] == 1
    assert isinstance(payload["warnings"], list)
    assert payload["unclassified_variant_count"] == 0
    assert payload["parent_comparison_counts"]["shared_variants"] == 1
