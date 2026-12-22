from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import pytest

from app.modules.consanguinity.assessment_builder import (
    build_assessment_response,
)
from app.modules.consanguinity.carrier_frequencies import (
    load_carrier_frequencies,
)
from app.modules.consanguinity.inheritance import (
    INHERITANCE_SOURCE_CONDITION_MAPPING,
    INHERITANCE_SOURCE_VARIANT,
)
from app.modules.consanguinity.schemas import (
    ConsanguinityInfo,
    ConsanguinityType,
    EligibilityReason,
    FamilyContextSource,
    FamilyHistoryEntry,
    FamilyOfParent,
    FamilySide,
    FindingEligibility,
    FindingType,
    GeneticVariant,
    HealthStatus,
    ParentSex,
    PreviousChildHistory,
    PreviousChildOutcome,
    PreviousChildStatus,
    VariantClassification,
    VariantRiskResult,
)
from app.modules.consanguinity.roh import RohOptions
import app.modules.consanguinity.service as service_module
from app.modules.consanguinity.service import (
    assess_offspring_risk_from_vcfs,
)
from app.modules.consanguinity.tests.synthetic_reference import (
    build_synthetic_index,
    clinvar_row,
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
    variant_name: str | None = None,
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
    if variant_name is not None:
        fields["variant_name"] = variant_name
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


def test_service_same_gene_different_variants_eligible_and_candidate_string(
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
            CFTR: _annotation(
                evidence_sources=["ClinVar", "FakeProviderDB"],
                variant_name="NM_000492.4:c.1521_1523del",
            ),
            CFTR_2: _annotation(
                classification=VariantClassification.LIKELY_PATHOGENIC,
                evidence_sources=["ClinVar", "LOVD"],
                variant_name="NM_000492.4:c.3456_3457insT",
            ),
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    findings = [
        finding
        for finding in response.findings
        if finding.finding_type
        == FindingType.SAME_GENE_DIFFERENT_VARIANT
    ]
    assert len(findings) == 1
    finding = findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert finding.reason_code == EligibilityReason.CALCULATED
    assert finding.inheritance == "autosomal_recessive"
    assert finding.calculation is not None
    assert finding.calculation.affected_probability == pytest.approx(0.25)
    assert finding.calculation.carrier_probability == pytest.approx(0.50)
    assert finding.calculation.unaffected_probability == pytest.approx(0.25)
    assert finding.calculation.transmission_probability is None
    assert finding.calculation.clinical_affected_probability is None
    assert finding.missing_evidence == [
        "transcript/MANE-consistent annotation of both variants not "
        "verified",
        "confirmation of both variants (and ideally testing a "
        "clinically affected relative or the other parent) recommended",
    ]
    assert any(
        "Parent 1 transmission probability" in line
        and "0.5" in line
        for line in finding.calculation.trace
    )
    assert any(
        "Parent 2 transmission probability" in line
        and "0.5" in line
        for line in finding.calculation.trace
    )

    assert response.shared_risk_count == 1
    assert len(response.risks) == 1
    risk = response.risks[0]
    assert risk.finding_id == finding.finding_id
    assert risk.finding_id.startswith(
        "same_gene_different_variant:CFTR:"
    )
    assert risk.gene == "CFTR"
    assert risk.condition == "Cystic fibrosis"
    assert risk.inheritance == "autosomal_recessive"
    assert risk.parent1_status == (
        "carrier of NM_000492.4:c.1521_1523del"
    )
    assert risk.parent2_status == (
        "carrier of NM_000492.4:c.3456_3457insT"
    )
    assert risk.affected_probability == pytest.approx(0.25)
    assert risk.carrier_probability == pytest.approx(0.50)
    assert risk.unaffected_probability == pytest.approx(0.25)
    assert risk.evidence_sources == [
        "ClinVar",
        "FakeProviderDB",
        "LOVD",
    ]
    assert (
        "transcript/MANE-consistent annotation of both variants not "
        "verified"
    ) in risk.explanation
    assert (
        "confirmation of both variants (and ideally testing a "
        "clinically affected relative or the other parent) recommended"
    ) in risk.explanation
    assert response.interventions
    assert response.interventions[0].condition == "Cystic fibrosis"

    assert len(response.compound_heterozygous_candidates) == 1
    assert (
        "Potential compound-heterozygous candidate; phase and clinical "
        "evidence require further evaluation."
    ) in response.compound_heterozygous_candidates[0]

    assert any(
        "Compound-heterozygous risk calculations rely on "
        "transcript/MANE-consistent annotation" in limitation
        for limitation in response.limitations
    )
    assert not any(
        "same-gene variant pairs remain unresolved" in limitation
        for limitation in response.limitations
    )

    # Deterministic output and unique finding ids.
    second = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )
    assert second.model_dump() == response.model_dump()
    ids = [item.finding_id for item in response.findings]
    assert len(ids) == len(set(ids))

    # Service response still serializes with legacy and additive fields.
    payload = json.loads(response.model_dump_json())
    assert payload["shared_risk_count"] == 1
    assert payload["risks"][0]["affected_probability"] == pytest.approx(0.25)
    assert payload["risks"][0]["finding_id"] == finding.finding_id
    assert payload["compound_heterozygous_candidates"]
    assert payload["findings"][0]["missing_evidence"] == (
        finding.missing_evidence
    )


def test_service_same_gene_homozygous_x_heterozygous_risk(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1 = write_vcf(
        tmp_path / "p1.vcf",
        [_row(gt="1/1", info="GENE=CFTR")],
    )
    p2 = write_vcf(
        tmp_path / "p2.vcf",
        [
            _row(
                pos=CFTR_2[1],
                ref=CFTR_2[2],
                alt=CFTR_2[3],
                info="GENE=CFTR",
            )
        ],
    )
    provider = fake_provider_cls(
        {
            CFTR: _annotation(),
            CFTR_2: _annotation(),
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert len(response.risks) == 1
    risk = response.risks[0]
    assert risk.affected_probability == pytest.approx(0.50)
    assert risk.carrier_probability == pytest.approx(0.50)
    assert risk.unaffected_probability == pytest.approx(0.0)
    assert response.interventions
    assert response.shared_risk_count == 1


def test_service_same_gene_condition_mismatch_not_calculable(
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
            CFTR_2: _annotation(condition="Hearing loss"),
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.risks == []
    assert response.shared_risk_count == 0
    assert response.interventions == []
    finding = response.findings[0]
    assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
    assert (
        finding.reason_code
        == EligibilityReason.COMPOUND_HET_CONDITION_MISMATCH
    )
    assert finding.calculation is None
    assert finding.missing_evidence == []
    assert len(response.compound_heterozygous_candidates) == 1
    assert (
        "Potential compound-heterozygous candidate; phase and clinical "
        "evidence require further evaluation."
    ) in response.compound_heterozygous_candidates[0]
    assert any(
        "same-gene variant pairs remain unresolved" in limitation
        for limitation in response.limitations
    )
    assert not any(
        "Compound-heterozygous risk calculations rely on "
        "transcript/MANE-consistent annotation" in limitation
        for limitation in response.limitations
    )


def test_service_same_gene_missing_condition_pending_evidence(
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
            CFTR_2: _annotation(condition=None),
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.risks == []
    assert response.interventions == []
    finding = response.findings[0]
    assert finding.eligibility == FindingEligibility.PENDING_EVALUATION
    assert (
        finding.reason_code
        == EligibilityReason.COMPOUND_HET_EVIDENCE_MISSING
    )
    assert finding.calculation is None
    assert finding.missing_evidence == [
        "condition/disease association for one or both variants"
    ]
    assert len(response.compound_heterozygous_candidates) == 1
    assert any(
        "same-gene variant pairs remain unresolved" in limitation
        for limitation in response.limitations
    )


def test_service_same_gene_dominant_inheritance_not_calculable(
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
            CFTR: _annotation(inheritance="Autosomal dominant"),
            CFTR_2: _annotation(inheritance="Autosomal dominant"),
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.risks == []
    assert response.interventions == []
    finding = response.findings[0]
    assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
    assert (
        finding.reason_code == EligibilityReason.ENGINE_NOT_CALCULABLE
    )
    assert "autosomal recessive conditions only" in finding.reason
    assert response.compound_heterozygous_candidates


def test_service_same_gene_known_trans_multiallelic_parent_phase(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1 = write_vcf(
        tmp_path / "p1.vcf",
        [
            _row(
                pos=100,
                ref="G",
                alt="A,C",
                gt="1/2",
                info="GENE=CFTR",
            )
        ],
    )
    p2 = write_vcf(
        tmp_path / "p2.vcf",
        [
            _row(
                pos=200,
                ref="C",
                alt="T",
                gt="0/1",
                info="GENE=CFTR",
            )
        ],
    )
    provider = fake_provider_cls(
        {
            ("7", 100, "G", "A"): _annotation(),
            ("7", 100, "G", "C"): _annotation(),
            ("7", 200, "C", "T"): _annotation(),
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    same_gene = [
        finding
        for finding in response.findings
        if finding.finding_type
        == FindingType.SAME_GENE_DIFFERENT_VARIANT
    ]
    assert len(same_gene) == 2
    for finding in same_gene:
        assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
        assert finding.reason_code == EligibilityReason.PHASE_UNRESOLVED
        assert "may be affected or compound heterozygous" in finding.reason
        assert "clinical review" in finding.reason
        assert finding.missing_evidence == []
        assert finding.calculation is None
    assert response.risks == []
    assert response.interventions == []
    assert len(response.compound_heterozygous_candidates) == 2
    assert any(
        "same-gene variant pairs remain unresolved" in limitation
        for limitation in response.limitations
    )


def test_service_same_gene_two_parental_records_phase_unresolved(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1 = write_vcf(
        tmp_path / "p1.vcf",
        [
            _row(pos=100, info="GENE=CFTR"),
            _row(pos=150, ref="G", alt="T", info="GENE=CFTR"),
        ],
    )
    p2 = write_vcf(
        tmp_path / "p2.vcf",
        [
            _row(
                pos=200,
                ref="C",
                alt="T",
                info="GENE=CFTR",
            )
        ],
    )
    provider = fake_provider_cls(
        {
            ("7", 100, "G", "A"): _annotation(),
            ("7", 150, "G", "T"): _annotation(),
            ("7", 200, "C", "T"): _annotation(),
        }
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    same_gene = [
        finding
        for finding in response.findings
        if finding.finding_type
        == FindingType.SAME_GENE_DIFFERENT_VARIANT
    ]
    assert len(same_gene) == 2
    for finding in same_gene:
        assert finding.eligibility == FindingEligibility.NOT_CALCULABLE
        assert finding.reason_code == EligibilityReason.PHASE_UNRESOLVED
        assert finding.missing_evidence == [
            "phase of the parent's variants in this gene "
            "(cis vs trans)"
        ]
        assert finding.calculation is None
    assert response.risks == []
    assert response.interventions == []
    assert len(response.compound_heterozygous_candidates) == 2
    assert any(
        "same-gene variant pairs remain unresolved" in limitation
        for limitation in response.limitations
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

    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.setenv("GENEGUARD_ALLOW_LIVE_CLINVAR", "1")
    monkeypatch.setattr(
        service_module,
        "ClinVarProvider",
        _factory,
    )

    response = assess_offspring_risk_from_vcfs(str(p1), str(p2))

    assert response.shared_risk_count == 1
    assert created and created[0].calls == 2
    assert response.annotation_summaries[0].annotation_source == (
        "live_clinvar"
    )
    assert any(
        "live lookup matching is unverified" in warning
        for warning in response.warnings
    )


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
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.setenv("GENEGUARD_ALLOW_LIVE_CLINVAR", "1")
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
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.setenv("GENEGUARD_ALLOW_LIVE_CLINVAR", "1")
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


# ---------------------------------------------------------------------------
# 20. Step 6: offline annotation reference index and provider selection
# ---------------------------------------------------------------------------

# All values below are synthetic test data, not curated annotations.
SERVICE_SYNTHETIC_POS = 424242


def _service_synthetic_row(**overrides: object) -> dict[str, str]:
    values: dict[str, object] = {
        "Chromosome": "7",
        "PositionVCF": str(SERVICE_SYNTHETIC_POS),
        "ReferenceAlleleVCF": "G",
        "AlternateAlleleVCF": "A",
        "GeneSymbol": "CFTR",
        "ClinicalSignificance": "Pathogenic",
        "PhenotypeList": "Synthetic condition",
        "PhenotypeIDS": "Orphanet:558",
        "Assembly": "GRCh38",
        "VariationID": "5001",
        "ReviewStatus": "practice guideline",
        "LastEvaluated": "2024-01-01",
    }
    values.update(overrides)
    return clinvar_row(**values)


def _build_offline_service_index(
    tmp_path: Path,
    rows: list[dict[str, str]] | None = None,
    *,
    index_name: str = "service_reference.sqlite",
    gene_disorders: list[dict] | None = None,
    inheritance_disorders: list[dict] | None = None,
    namespace: str | None = None,
):
    if gene_disorders is None:
        gene_disorders = [
            {
                "orpha_code": "558",
                "associations": [
                    {
                        "type": "Disease-causing germline mutation(s) in",
                        "symbols": ["CFTR"],
                    }
                ],
            }
        ]
    if inheritance_disorders is None:
        inheritance_disorders = [
            {
                "orpha_code": "558",
                "inheritance": ["Autosomal recessive"],
            }
        ]
    return build_synthetic_index(
        tmp_path,
        rows if rows is not None else [_service_synthetic_row()],
        gene_disorders=gene_disorders,
        inheritance_disorders=inheritance_disorders,
        index_name=index_name,
        namespace=namespace,
    )


def test_service_offline_reference_index_produces_eligible_finding(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    index = _build_offline_service_index(tmp_path)
    row = _row(
        pos=SERVICE_SYNTHETIC_POS,
        ref="G",
        alt="A",
    )
    p1 = write_vcf(tmp_path / "p1.vcf", [row], reference="GRCh38")
    p2 = write_vcf(tmp_path / "p2.vcf", [row], reference="GRCh38")
    monkeypatch.setenv(
        "GENEGUARD_REFERENCE_INDEX",
        str(index.index_path),
    )
    # Offline index selection must take precedence over live ClinVar.
    monkeypatch.setenv("GENEGUARD_ALLOW_LIVE_CLINVAR", "1")
    monkeypatch.setattr(
        service_module,
        "ClinVarProvider",
        lambda: (_ for _ in ()).throw(
            AssertionError("live ClinVar provider must not be constructed")
        ),
    )

    response = assess_offspring_risk_from_vcfs(str(p1), str(p2))

    assert response.status == "completed"
    assert response.shared_risk_count == 1
    assert len(response.risks) == 1
    risk = response.risks[0]
    assert risk.gene == "CFTR"
    assert risk.condition == "Synthetic condition"
    assert risk.inheritance == "autosomal_recessive"
    assert risk.affected_probability == pytest.approx(0.25)
    assert risk.evidence_sources
    assert risk.evidence_sources[0].startswith(
        "ClinVar variant_summary: synthetic_variant_summary.tsv "
        "(indexed "
    )
    assert any(
        "synthetic_variant_summary.tsv" in source
        for source in risk.evidence_sources
    )

    assert len(response.findings) == 1
    finding = response.findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert finding.reason_code == EligibilityReason.CALCULATED
    assert finding.inheritance_source == INHERITANCE_SOURCE_VARIANT
    assert finding.inheritance == "autosomal_recessive"

    for summary in response.annotation_summaries:
        assert summary.annotation_source == "offline_reference_index"
        assert summary.assembly == "GRCh38"
        assert summary.variants_total == 1
        assert summary.annotated == 1
        assert summary.not_found == 0
        assert summary.failed == 0
    assert not any(
        "live lookup matching is unverified" in warning
        for warning in response.warnings
    )


@pytest.mark.parametrize(
    ("default_assembly", "expected_assembly"),
    [
        (None, "GRCh38"),
        ("GRCh37", "GRCh37"),
    ],
)
def test_service_offline_index_assumes_assembly_for_unknown_build(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
    default_assembly: str | None,
    expected_assembly: str,
) -> None:
    index = _build_offline_service_index(
        tmp_path,
        [_service_synthetic_row(Assembly=expected_assembly)],
        index_name=f"unknown_build_{expected_assembly}.sqlite",
    )
    row = _row(
        pos=SERVICE_SYNTHETIC_POS,
        ref="G",
        alt="A",
    )
    p1 = write_vcf(tmp_path / "p1.vcf", [row], reference=None)
    p2 = write_vcf(tmp_path / "p2.vcf", [row], reference=None)
    monkeypatch.setenv(
        "GENEGUARD_REFERENCE_INDEX",
        str(index.index_path),
    )
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    if default_assembly is None:
        monkeypatch.delenv(
            "GENEGUARD_DEFAULT_ASSEMBLY",
            raising=False,
        )
    else:
        monkeypatch.setenv(
            "GENEGUARD_DEFAULT_ASSEMBLY",
            default_assembly,
        )

    response = assess_offspring_risk_from_vcfs(str(p1), str(p2))

    assert response.status == "completed"
    for summary in response.annotation_summaries:
        assert summary.annotation_source == "offline_reference_index"
        assert summary.assembly == expected_assembly
        assert summary.annotated == 1
        assert summary.failed == 0
    for parent_label in ("parent1", "parent2"):
        assert (
            f"Genome build could not be determined for {parent_label}; "
            f"assuming assembly {expected_assembly} for offline annotation."
            in response.warnings
        )


def test_service_no_annotation_source_leaves_variants_unclassified(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    monkeypatch.setattr(
        service_module,
        "ClinVarProvider",
        lambda: (_ for _ in ()).throw(
            AssertionError("live ClinVar provider must not be constructed")
        ),
    )

    response = assess_offspring_risk_from_vcfs(str(p1), str(p2))

    assert response.status == "completed"
    expected_warning = (
        "No annotation source configured (set "
        "GENEGUARD_REFERENCE_INDEX); all variants are unclassified and "
        "no risk could be calculated."
    )
    assert expected_warning in response.warnings
    assert response.risks == []
    assert response.shared_risk_count == 0
    assert response.unclassified_variant_count == 2
    for summary in response.annotation_summaries:
        assert summary.annotation_source == "none"
        assert summary.assembly is None
        assert summary.variants_total == 1
        assert summary.annotated == 0
        assert summary.not_found == 0
        assert summary.failed == 0


def test_service_explicit_provider_takes_precedence_over_environment(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])
    monkeypatch.setenv(
        "GENEGUARD_REFERENCE_INDEX",
        str(tmp_path / "does_not_exist.sqlite"),
    )
    monkeypatch.setenv("GENEGUARD_ALLOW_LIVE_CLINVAR", "1")
    monkeypatch.setattr(
        service_module,
        "ClinVarProvider",
        lambda: (_ for _ in ()).throw(
            AssertionError("live ClinVar provider must not be constructed")
        ),
    )
    provider = fake_provider_cls({CFTR: _annotation()})

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.status == "completed"
    assert response.shared_risk_count == 1
    assert provider.calls == 2
    for summary in response.annotation_summaries:
        assert summary.annotation_source == "FakeProvider"
        assert summary.assembly is None
        assert summary.annotated == 1
        assert summary.failed == 0
    assert not any(
        "No annotation source configured" in warning
        for warning in response.warnings
    )
    assert not any(
        "Offline annotation provider" in warning
        for warning in response.warnings
    )
    assert not any(
        "live lookup matching is unverified" in warning
        for warning in response.warnings
    )


def test_service_parents_query_their_own_detected_assembly(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    index = _build_offline_service_index(
        tmp_path,
        [_service_synthetic_row(Assembly="GRCh37")],
        index_name="assembly_query.sqlite",
    )
    row = _row(
        pos=SERVICE_SYNTHETIC_POS,
        ref="G",
        alt="A",
    )
    p1 = write_vcf(tmp_path / "p1.vcf", [row], reference="GRCh38")
    p2 = write_vcf(tmp_path / "p2.vcf", [row], reference="GRCh37")
    monkeypatch.setenv(
        "GENEGUARD_REFERENCE_INDEX",
        str(index.index_path),
    )
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)

    real_provider = service_module.OfflineAnnotationProvider
    recorded_assemblies: list[str] = []

    class RecordingProvider(real_provider):
        def __init__(self, path, assembly):
            recorded_assemblies.append(assembly)
            super().__init__(path, assembly)

    monkeypatch.setattr(
        service_module,
        "OfflineAnnotationProvider",
        RecordingProvider,
    )

    response = assess_offspring_risk_from_vcfs(str(p1), str(p2))

    assert recorded_assemblies == ["GRCh38", "GRCh37"]
    assert response.annotation_summaries[0].assembly == "GRCh38"
    assert response.annotation_summaries[0].annotated == 0
    assert response.annotation_summaries[0].not_found == 1
    assert response.annotation_summaries[1].assembly == "GRCh37"
    assert response.annotation_summaries[1].annotated == 1
    assert response.annotation_summaries[1].not_found == 0
    assert response.unclassified_variant_count == 1
    assert response.risks == []


def test_service_offline_provider_setup_failure_is_non_fatal(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "p1.vcf", [row])
    p2 = write_vcf(tmp_path / "p2.vcf", [row])
    monkeypatch.setenv(
        "GENEGUARD_REFERENCE_INDEX",
        str(tmp_path / "missing_reference.sqlite"),
    )
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)

    response = assess_offspring_risk_from_vcfs(str(p1), str(p2))

    assert response.status == "completed"
    assert any(
        warning.startswith(
            "Offline annotation provider could not be opened: "
            "FileNotFoundError:"
        )
        for warning in response.warnings
    )
    assert response.risks == []
    assert response.unclassified_variant_count == 2
    for summary in response.annotation_summaries:
        assert summary.annotation_source == "offline_reference_index"
        assert summary.variants_total == 1
        assert summary.annotated == 0
        assert summary.failed == 1
    assert any(
        "Annotation failed for one or more variants" in limitation
        for limitation in response.limitations
    )


# ---------------------------------------------------------------------------
# 19. Step 7: structured family history and previous children as context
# ---------------------------------------------------------------------------


def _shared_cftr_case(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
):
    row = _row()
    p1 = write_vcf(tmp_path / "step7_p1.vcf", [row])
    p2 = write_vcf(tmp_path / "step7_p2.vcf", [row])
    provider = fake_provider_cls({CFTR: _annotation()})
    return p1, p2, provider


def _assert_calculations_unchanged(
    baseline,
    with_history,
) -> None:
    assert with_history.shared_risk_count == baseline.shared_risk_count
    assert len(with_history.risks) == len(baseline.risks)
    for before, after in zip(baseline.risks, with_history.risks):
        assert after.affected_probability == pytest.approx(
            before.affected_probability
        )
        assert after.carrier_probability == pytest.approx(
            before.carrier_probability
        )
        assert after.unaffected_probability == pytest.approx(
            before.unaffected_probability
        )
    assert len(with_history.findings) == len(baseline.findings)
    for before, after in zip(
        baseline.findings,
        with_history.findings,
    ):
        assert after.eligibility == before.eligibility
        assert after.reason_code == before.reason_code
        assert after.reason == before.reason
        assert after.calculation == before.calculation


def test_service_family_history_is_additive_context_only(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1, p2, provider = _shared_cftr_case(
        tmp_path,
        write_vcf,
        fake_provider_cls,
    )
    baseline = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )
    history = [
        FamilyHistoryEntry(
            relationship="sibling",
            health_status=HealthStatus.AFFECTED,
            condition="Cystic fibrosis",
            known_variant="CFTR variant",
            gene="CFTR",
            variant="c.1521_1523del",
            genetically_confirmed=True,
            side=FamilySide.MATERNAL,
            of_parent=FamilyOfParent.PARENT1,
        )
    ]

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        family_history=history,
    )

    _assert_calculations_unchanged(baseline, response)
    finding = response.findings[0]
    assert finding.family_history_supports is True
    assert len(finding.family_context) == 1
    item = finding.family_context[0]
    assert item.source == FamilyContextSource.AFFECTED_RELATIVE
    assert "maternal-side sibling" in item.description
    assert "parent1's family" in item.description
    assert "Cystic fibrosis" in item.description
    assert response.risks[0].explanation.endswith(
        "Family history supports this finding."
    )
    assert response.family_history_context == [
        "sibling: affected with Cystic fibrosis "
        "(known variant: CFTR variant)"
    ]
    assert response.unmatched_family_history == []
    assert any(
        "consistent with recessive inheritance" in warning
        for warning in response.warnings
    )
    assert any(
        "context only and does not change calculated probabilities"
        in limitation
        for limitation in response.limitations
    )
    assert any(
        "Pedigree-level analysis is not performed" in limitation
        for limitation in response.limitations
    )
    assert not any(
        "no matching genetic finding" in limitation
        for limitation in response.limitations
    )
    serialized = response.model_dump(mode="json")
    assert serialized["findings"][0]["family_history_supports"] is True
    assert serialized["unmatched_family_history"] == []


def test_service_previous_affected_child_context_without_probability_change(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1, p2, provider = _shared_cftr_case(
        tmp_path,
        write_vcf,
        fake_provider_cls,
    )
    baseline = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )
    children = [
        PreviousChildHistory(
            status=PreviousChildStatus.AFFECTED,
            outcome=PreviousChildOutcome.LIVE_BIRTH,
            sex=ParentSex.FEMALE,
            condition="Cystic fibrosis",
            gene="CFTR",
            variant="c.1521_1523del",
            genetically_confirmed=True,
        ),
        PreviousChildHistory(
            status=PreviousChildStatus.UNAFFECTED,
            outcome=PreviousChildOutcome.LIVE_BIRTH,
            condition="Cystic fibrosis",
            gene="CFTR",
            genetically_confirmed=False,
        ),
        PreviousChildHistory(
            status=PreviousChildStatus.CARRIER,
            condition="Cystic fibrosis",
            gene="CFTR",
        ),
    ]

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        previous_children=children,
    )

    _assert_calculations_unchanged(baseline, response)
    finding = response.findings[0]
    assert finding.family_history_supports is True
    assert len(finding.family_context) == 3
    assert all(
        item.source == FamilyContextSource.PREVIOUS_CHILD
        for item in finding.family_context
    )
    affected = next(
        item
        for item in finding.family_context
        if "A previous child (affected, live birth)" in item.description
    )
    assert "Obligate-carrier inference" in affected.description
    assert "Bayesian use" in affected.description
    unaffected = next(
        item
        for item in finding.family_context
        if "A previous child (unaffected, live birth)" in item.description
    )
    assert "does not exclude carrier status" in unaffected.description
    assert any(
        "consistent with recessive inheritance" in warning
        for warning in response.warnings
    )
    assert any(
        "Obligate-carrier inference and Bayesian use" in limitation
        for limitation in response.limitations
    )
    assert response.family_history_context == []
    assert response.unmatched_family_history == []
    assert response.risks[0].explanation.endswith(
        "Family history supports this finding."
    )


def test_service_unmatched_family_history_without_any_finding(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1 = write_vcf(tmp_path / "empty_p1.vcf", [])
    p2 = write_vcf(tmp_path / "empty_p2.vcf", [])
    provider = fake_provider_cls({})
    history = [
        FamilyHistoryEntry(
            relationship="sibling",
            health_status=HealthStatus.AFFECTED,
            condition="Familial hypercholesterolemia",
            notes="Self-reported history.",
        )
    ]

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        family_history=history,
    )

    assert response.status == "completed"
    assert response.risks == []
    assert response.findings == []
    assert len(response.unmatched_family_history) == 1
    unmatched = response.unmatched_family_history[0]
    assert unmatched.match_basis is None
    assert "Familial hypercholesterolemia" in unmatched.description
    assert any(
        "Familial hypercholesterolemia" in warning
        and "no corresponding genetic finding" in warning
        for warning in response.warnings
    )
    assert any(
        "no matching genetic finding" in limitation
        for limitation in response.limitations
    )
    assert any(
        "context only and does not change calculated probabilities"
        in limitation
        for limitation in response.limitations
    )


def test_service_unmatched_family_history_sets_supports_false_for_finding(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1, p2, provider = _shared_cftr_case(
        tmp_path,
        write_vcf,
        fake_provider_cls,
    )
    baseline = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )
    history = [
        FamilyHistoryEntry(
            relationship="sibling",
            health_status=HealthStatus.AFFECTED,
            condition="Marfan syndrome",
            gene="FBN1",
        )
    ]
    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        family_history=history,
    )
    _assert_calculations_unchanged(baseline, response)
    finding = response.findings[0]
    assert finding.family_context == []
    assert finding.family_history_supports is False
    assert response.risks[0].explanation.endswith(
        "Family history does not match this finding."
    )
    assert len(response.unmatched_family_history) == 1
    assert any(
        "Marfan syndrome (gene FBN1) but no corresponding genetic finding"
        in warning
        for warning in response.warnings
    )


def test_service_no_family_history_adds_no_step7_context_or_warnings(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1, p2, provider = _shared_cftr_case(
        tmp_path,
        write_vcf,
        fake_provider_cls,
    )
    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )
    assert response.unmatched_family_history == []
    assert response.family_history_context == []
    for finding in response.findings:
        assert finding.family_context == []
        assert finding.family_history_supports is None
    assert not any(
        "Consistency note" in warning
        or "Family history reports" in warning
        for warning in response.warnings
    )
    assert not any(
        "Family history is used as context only" in limitation
        for limitation in response.limitations
    )
    assert not any(
        "Pedigree-level analysis" in limitation
        for limitation in response.limitations
    )


def test_service_family_history_condition_normalization_and_no_fuzzy_match(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    p1, p2, provider = _shared_cftr_case(
        tmp_path,
        write_vcf,
        fake_provider_cls,
    )
    normalized = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        family_history=[
            FamilyHistoryEntry(
                relationship="sibling",
                condition="  CYSTIC   fibrosis ",
            )
        ],
    )
    assert normalized.findings[0].family_history_supports is True
    assert len(normalized.findings[0].family_context) == 1

    near_match = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        family_history=[
            FamilyHistoryEntry(
                relationship="sibling",
                condition="Cystic fibrosis related disorder",
            )
        ],
    )
    assert near_match.findings[0].family_history_supports is False
    assert near_match.findings[0].family_context == []
    assert len(near_match.unmatched_family_history) == 1


# ---------------------------------------------------------------------------
# 20. Step 8: consanguinity context is additive context only
# ---------------------------------------------------------------------------


def test_service_consanguinity_context_never_changes_calculated_values(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "step8_p1.vcf", [row])
    p2 = write_vcf(tmp_path / "step8_p2.vcf", [row])
    provider = fake_provider_cls({CFTR: _annotation()})

    unrelated = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        ConsanguinityInfo(relationship=ConsanguinityType.UNRELATED),
        provider=provider,
    )
    first_cousin = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        ConsanguinityInfo(relationship=ConsanguinityType.FIRST_COUSIN),
        provider=provider,
    )
    second_cousin = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        ConsanguinityInfo(relationship=ConsanguinityType.SECOND_COUSIN),
        provider=provider,
    )

    assert unrelated.consanguinity_summary is not None
    assert unrelated.consanguinity_summary.basis == "none"
    assert unrelated.consanguinity_context == (
        "No consanguineous relationship was reported."
    )
    assert not any(
        "Consanguinity is reported as context only" in limitation
        for limitation in unrelated.limitations
    )
    assert unrelated.findings[0].consanguinity_context == []

    for response, relationship in (
        (first_cousin, ConsanguinityType.FIRST_COUSIN),
        (second_cousin, ConsanguinityType.SECOND_COUSIN),
    ):
        assert response.consanguinity_summary is not None
        assert response.consanguinity_summary.relationship == (
            relationship.value
        )
        assert response.consanguinity_summary.basis == (
            "relationship_expectation"
        )
        assert response.findings[0].consanguinity_context == [
            "Because the parents are related, a shared recessive "
            "variant is more plausible than for unrelated parents; "
            "this note does not change the calculated probability."
        ]
        assert any(
            "Consanguinity is reported as context only" in limitation
            for limitation in response.limitations
        )
        assert len(response.findings) == len(unrelated.findings)
        assert len(response.risks) == len(unrelated.risks)
        for before, after in zip(
            unrelated.findings,
            response.findings,
        ):
            assert after.eligibility == before.eligibility
            assert after.reason_code == before.reason_code
            assert after.reason == before.reason
            assert after.calculation == before.calculation
        for before, after in zip(unrelated.risks, response.risks):
            assert after.affected_probability == pytest.approx(
                before.affected_probability
            )
            assert after.carrier_probability == pytest.approx(
                before.carrier_probability
            )
            assert after.unaffected_probability == pytest.approx(
                before.unaffected_probability
            )
            assert after.explanation == before.explanation
        assert response.model_dump(mode="json")
        assert response.model_dump(mode="json")[
            "consanguinity_summary"
        ]["relationship"] == relationship.value


def test_service_other_with_user_coefficient_sets_summary_and_limitation(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    row = _row()
    p1 = write_vcf(tmp_path / "step8_other_p1.vcf", [row])
    p2 = write_vcf(tmp_path / "step8_other_p2.vcf", [row])
    provider = fake_provider_cls({CFTR: _annotation()})

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        ConsanguinityInfo(
            relationship=ConsanguinityType.OTHER,
            user_inbreeding_coefficient=0.125,
            relationship_notes="Family-reported.",
        ),
        provider=provider,
    )

    summary = response.consanguinity_summary
    assert summary is not None
    assert summary.basis == "user_supplied"
    assert summary.expected_offspring_inbreeding_coefficient == (
        pytest.approx(0.125)
    )
    assert summary.expected_offspring_inbreeding_coefficient_text == "1/8"
    assert summary.expected_parental_relatedness == pytest.approx(0.25)
    assert any(
        "provided by the user and is unverified" in caveat
        for caveat in summary.caveats
    )
    assert any(
        "Consanguinity is reported as context only" in limitation
        for limitation in response.limitations
    )
    assert response.findings[0].consanguinity_context
    assert response.risks[0].affected_probability == pytest.approx(0.25)


# ---------------------------------------------------------------------------
# 21. Step 11: runs of homozygosity as additive genomic evidence
# ---------------------------------------------------------------------------


ROH_TARGET = ("7", 7_000_000, "G", "A")
ROH_CANDIDATE_NOTE = (
    "Homozygous qualifying variant located within one of this parent's "
    "runs of homozygosity; consistent with autozygosity. This is not a "
    "risk calculation."
)
ROH_INSUFFICIENT_WARNING = (
    "Too few informative genotype calls for a reliable autozygosity "
    "estimate"
)


def _synthetic_roh_rows(
    *,
    start: int = 1_000_000,
    end: int = 12_000_000,
    step: int = 20_000,
) -> list[str]:
    """Synthetic GRCh38 chr7 rows with one planted 4 Mb homozygous run."""

    rows: list[str] = []
    gap_left = 4_980_000 if step == 20_000 else 4_990_000
    gap_right = 9_020_000 if step == 20_000 else 9_010_000
    for index, position in enumerate(range(start, end + 1, step)):
        if 5_000_000 <= position <= 9_000_000:
            genotype = "1/1" if position == ROH_TARGET[1] else "0/0"
        elif position in {gap_left, gap_right}:
            genotype = "0/1"
        elif index % 4 == 0:
            genotype = "0/1"
        else:
            genotype = "0/0"
        rows.append(_row(pos=position, gt=genotype))
    return rows


def _roh_annotations() -> dict:
    return {ROH_TARGET: _annotation()}


def test_service_roh_summaries_candidates_and_finding_context(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    rows = _synthetic_roh_rows()
    p1 = write_vcf(tmp_path / "step11_p1.vcf", rows)
    p2 = write_vcf(tmp_path / "step11_p2.vcf", rows)
    provider = fake_provider_cls(_roh_annotations())
    options = RohOptions(min_total_called_sites=500)

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        roh_options=options,
    )

    assert response.roh_computed is True
    assert [summary.parent for summary in response.roh_summaries] == [
        "parent1",
        "parent2",
    ]
    for summary in response.roh_summaries:
        assert summary.sample_name == "SAMPLE"
        assert summary.genome_build == "GRCh38"
        assert summary.length_source == "reference_table"
        assert summary.data_sufficient is True
        assert summary.sites_kept == 551
        assert summary.n_runs == 1
        run = summary.runs[0]
        assert run.chromosome == "7"
        assert run.start == 5_000_000
        assert run.end == 9_000_000
        assert run.length_bp == 4_000_001
        assert run.n_sites == 201
        assert run.n_het_tolerated == 0
        assert summary.total_roh_bp == 4_000_001
        assert summary.longest_run_bp == 4_000_001
        assert summary.size_class_counts == {
            "1-2Mb": 0,
            "2-5Mb": 1,
            ">=5Mb": 0,
        }
        assert summary.totals["total_roh_bp"] == 4_000_001
        assert summary.f_roh is not None
        assert summary.f_roh == pytest.approx(
            4_000_001 / summary.autosome_length_bp
        )
        assert summary.f_roh_text == f"{summary.f_roh:.3f}"
        assert len(summary.candidates) == 1
        candidate = summary.candidates[0]
        assert candidate.variant_id == "7:7000000:G:A"
        assert candidate.gene == "CFTR"
        assert candidate.condition == "Cystic fibrosis"
        assert (
            candidate.run_chromosome,
            candidate.run_start,
            candidate.run_end,
            candidate.run_length_bp,
        ) == ("7", 5_000_000, 9_000_000, 4_000_001)
        assert candidate.note == ROH_CANDIDATE_NOTE
        assert len(summary.caveats) == 4
        assert summary.warnings == []
        roh_text = json.dumps(summary.model_dump(mode="json"))
        assert "%" not in roh_text
        assert "increased risk" not in roh_text.lower()

    assert len(response.findings) == 1
    finding = response.findings[0]
    assert finding.finding_type == FindingType.SHARED_VARIANT
    assert finding.roh_context == [ROH_CANDIDATE_NOTE]
    assert any(
        "Runs of homozygosity describe each parent's own "
        "autozygosity and do not change calculated probabilities."
        == limitation
        for limitation in response.limitations
    )
    assert response.risks
    assert response.risks[0].affected_probability == pytest.approx(1.0)
    serialized = response.model_dump(mode="json")
    assert serialized["roh_computed"] is True
    assert len(serialized["roh_summaries"]) == 2
    assert (
        serialized["findings"][0]["roh_context"][0]
        == ROH_CANDIDATE_NOTE
    )


def test_service_roh_enabled_vs_disabled_is_calculation_invariant(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    rows = _synthetic_roh_rows()
    p1 = write_vcf(tmp_path / "step11_inv_p1.vcf", rows)
    p2 = write_vcf(tmp_path / "step11_inv_p2.vcf", rows)
    provider = fake_provider_cls(_roh_annotations())
    options = RohOptions(min_total_called_sites=500)

    enabled = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        roh_options=options,
        compute_roh=True,
    )
    disabled = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        compute_roh=False,
    )

    assert enabled.roh_computed is True
    assert len(enabled.roh_summaries) == 2
    assert disabled.roh_computed is False
    assert disabled.roh_summaries == []
    assert all(
        finding.roh_context == [] for finding in disabled.findings
    )
    assert not any(
        "Runs of homozygosity" in limitation
        for limitation in disabled.limitations
    )
    assert not any(
        warning.startswith("ROH analysis failed")
        for warning in disabled.warnings
    )

    assert len(enabled.findings) == len(disabled.findings)
    for with_roh, without_roh in zip(
        enabled.findings,
        disabled.findings,
    ):
        with_roh_dict = with_roh.model_dump(mode="json")
        without_roh_dict = without_roh.model_dump(mode="json")
        assert with_roh_dict["roh_context"] == [ROH_CANDIDATE_NOTE]
        assert without_roh_dict["roh_context"] == []
        with_roh_dict["roh_context"] = []
        assert with_roh_dict == without_roh_dict
        assert with_roh.eligibility == without_roh.eligibility
        assert with_roh.reason_code == without_roh.reason_code
        assert with_roh.calculation == without_roh.calculation

    assert len(enabled.risks) == len(disabled.risks)
    for with_roh_risk, without_roh_risk in zip(
        enabled.risks,
        disabled.risks,
    ):
        assert with_roh_risk.model_dump() == (
            without_roh_risk.model_dump()
        )
        assert with_roh_risk.affected_probability == pytest.approx(
            without_roh_risk.affected_probability
        )
        assert with_roh_risk.carrier_probability == pytest.approx(
            without_roh_risk.carrier_probability
        )
        assert with_roh_risk.unaffected_probability == pytest.approx(
            without_roh_risk.unaffected_probability
        )


def test_service_roh_failure_is_non_fatal_and_warns(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = _synthetic_roh_rows()
    p1 = write_vcf(tmp_path / "step11_fail_p1.vcf", rows)
    p2 = write_vcf(tmp_path / "step11_fail_p2.vcf", rows)
    provider = fake_provider_cls(_roh_annotations())

    def exploding_read(*args, **kwargs):
        raise RuntimeError("synthetic ROH failure")

    monkeypatch.setattr(
        service_module,
        "read_roh_sites",
        exploding_read,
    )
    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.status == "completed"
    assert response.roh_computed is False
    assert response.roh_summaries == []
    assert len(response.findings) == 1
    assert response.risks[0].affected_probability == pytest.approx(1.0)
    assert (
        "ROH analysis failed for parent1: RuntimeError: "
        "synthetic ROH failure"
    ) in response.warnings
    assert (
        "ROH analysis failed for parent2: RuntimeError: "
        "synthetic ROH failure"
    ) in response.warnings
    assert not any(
        "Runs of homozygosity describe each parent's own"
        in limitation
        for limitation in response.limitations
    )


def test_service_roh_and_consanguinity_side_by_side_note(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    rows = _synthetic_roh_rows()
    p1 = write_vcf(tmp_path / "step11_cons_p1.vcf", rows)
    p2 = write_vcf(tmp_path / "step11_cons_p2.vcf", rows)
    provider = fake_provider_cls(_roh_annotations())
    consanguinity = ConsanguinityInfo(
        relationship=ConsanguinityType.FIRST_COUSIN
    )

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        consanguinity,
        provider=provider,
        roh_options=RohOptions(min_total_called_sites=500),
    )
    side_by_side = [
        warning
        for warning in response.warnings
        if "runs of homozygosity are separate evidence" in warning
    ]
    assert len(side_by_side) == 1
    note = side_by_side[0]
    assert "expected offspring inbreeding coefficient is 1/16" in note
    assert "measured parental parent1 F_ROH" in note
    assert "parent2 F_ROH" in note
    assert "measure different things" in note
    assert "without a combined conclusion" in note
    assert "%" not in note
    assert "verdict" not in note.lower()
    assert "increased risk" not in note.lower()
    assert any(
        "Runs of homozygosity describe each parent's own "
        "autozygosity and do not change calculated probabilities."
        == limitation
        for limitation in response.limitations
    )

    disabled = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        consanguinity,
        provider=provider,
        compute_roh=False,
    )
    assert not any(
        "runs of homozygosity are separate evidence" in warning
        for warning in disabled.warnings
    )
    assert disabled.risks[0].affected_probability == pytest.approx(
        response.risks[0].affected_probability
    )


def test_service_default_roh_options_flags_insufficient_data(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
) -> None:
    rows = _synthetic_roh_rows()
    p1 = write_vcf(tmp_path / "step11_low_p1.vcf", rows)
    p2 = write_vcf(tmp_path / "step11_low_p2.vcf", rows)
    provider = fake_provider_cls(_roh_annotations())

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )

    assert response.roh_computed is True
    for summary in response.roh_summaries:
        assert summary.data_sufficient is False
        assert summary.f_roh is None
        assert summary.f_roh_text is None
        assert summary.f_roh_unavailable_reason is not None
        assert len(summary.runs) == 1
        assert ROH_INSUFFICIENT_WARNING in summary.warnings


# ---------------------------------------------------------------------------
# 21. Step 10: Bayesian carrier-prior estimates (additive only)
# ---------------------------------------------------------------------------


def _frequency_table_file(
    tmp_path: Path,
    rows: list[str] | None = None,
    *,
    name: str = "carrier_frequencies.csv",
) -> Path:
    path = tmp_path / name
    header = (
        "gene,population,carrier_frequency,source,version,"
        "detection_rate"
    )
    data = rows or ["CFTR,European,0.04,gnomAD,2026.1,0.9"]
    path.write_text(
        "\n".join([header, *data]) + "\n",
        encoding="utf-8",
    )
    return path


def _assert_deterministic_parts_unchanged(
    baseline,
    with_table,
) -> None:
    assert with_table.status == baseline.status
    assert with_table.risks == baseline.risks
    assert with_table.shared_risk_count == baseline.shared_risk_count
    assert with_table.interventions == baseline.interventions
    assert (
        with_table.uncertain_variant_count
        == baseline.uncertain_variant_count
    )
    assert (
        with_table.compound_heterozygous_candidates
        == baseline.compound_heterozygous_candidates
    )
    assert with_table.consanguinity_context == baseline.consanguinity_context
    assert (
        with_table.consanguinity_summary
        == baseline.consanguinity_summary
    )
    assert with_table.family_history_context == (
        baseline.family_history_context
    )
    assert with_table.unmatched_family_history == (
        baseline.unmatched_family_history
    )
    assert with_table.parsing_summaries == baseline.parsing_summaries
    assert with_table.annotation_summaries == baseline.annotation_summaries
    assert with_table.unclassified_variant_count == (
        baseline.unclassified_variant_count
    )
    assert with_table.parent_comparison_counts == (
        baseline.parent_comparison_counts
    )
    assert len(with_table.findings) == len(baseline.findings)
    for before, after in zip(baseline.findings, with_table.findings):
        assert after.model_dump(exclude={"bayesian_estimates"}) == (
            before.model_dump(exclude={"bayesian_estimates"})
        )


def test_service_parent_only_bayesian_population_prior_is_additive(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_CARRIER_FREQUENCIES", raising=False)
    p1 = write_vcf(tmp_path / "step10_p1.vcf", [_row()])
    p2 = write_vcf(tmp_path / "step10_p2.vcf", [])
    provider = fake_provider_cls({CFTR: _annotation()})
    baseline = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
    )
    assert baseline.risks == []
    assert baseline.shared_risk_count == 0
    assert baseline.estimated_risks == []
    assert baseline.bayesian_estimates_computed is False
    assert baseline.carrier_frequency_source is None
    assert not any(
        "Bayesian estimates are model-based approximations"
        in limitation
        for limitation in baseline.limitations
    )

    table = load_carrier_frequencies(
        _frequency_table_file(tmp_path)
    )
    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        population="European",
        carrier_frequency_table=table,
    )

    _assert_deterministic_parts_unchanged(baseline, response)
    assert response.risks == []
    assert response.shared_risk_count == 0
    assert response.interventions == []
    assert response.warnings == baseline.warnings
    assert response.bayesian_estimates_computed is True
    assert response.carrier_frequency_source == (
        "carrier_frequencies.csv (version 2026.1)"
    )
    assert len(response.estimated_risks) == 1
    estimate = response.estimated_risks[0]
    assert estimate.finding_id == "parent_only:CFTR:7:117199644:G:A"
    assert estimate.gene == "CFTR"
    assert estimate.condition == "Cystic fibrosis"
    assert estimate.scenario == "population_prior"
    assert estimate.affected_probability == pytest.approx(0.01)
    assert estimate.carrier_probability == pytest.approx(0.5)
    assert estimate.unaffected_probability == pytest.approx(0.49)
    assert "c=0.04" in estimate.prior_text
    assert "carrier_frequencies.csv" in estimate.source_text
    assert "2026.1" in estimate.source_text
    assert "not a deterministic result" in estimate.headline_caveat
    assert estimate.headline_caveat == (
        "Model-based approximation using user-supplied population "
        "frequencies; not a deterministic result and not used for the "
        "risk list, calculations, or recommendations."
    )
    finding = response.findings[0]
    assert len(finding.bayesian_estimates) == 1
    assert finding.bayesian_estimates[0].scenario == "population_prior"
    assert any(
        "Bayesian estimates are model-based approximations using "
        "user-supplied population frequencies; they are not "
        "deterministic results, were not used for the risk list or "
        "recommendations, and depend on assumptions listed per "
        "estimate."
        == limitation
        for limitation in response.limitations
    )
    assert baseline.limitations == [
        limitation
        for limitation in response.limitations
        if "Bayesian estimates are model-based approximations"
        not in limitation
    ]

    payload = response.model_dump(mode="json")
    assert payload["estimated_risks"][0]["scenario"] == "population_prior"
    assert payload["findings"][0]["bayesian_estimates"][0][
        "affected_probability"
    ] == pytest.approx(0.01)
    assert payload["risks"] == []
    repeated = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        population="European",
        carrier_frequency_table=table,
    )
    assert repeated.model_dump(mode="json") == payload


def test_service_bayesian_hom_alt_and_env_loading(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _frequency_table_file(tmp_path)
    monkeypatch.setenv("GENEGUARD_CARRIER_FREQUENCIES", str(path))
    p1 = write_vcf(
        tmp_path / "hom_p1.vcf",
        [_row(gt="1/1")],
    )
    p2 = write_vcf(tmp_path / "hom_p2.vcf", [])
    provider = fake_provider_cls({CFTR: _annotation()})

    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        population="european",
    )
    assert response.risks == []
    assert response.bayesian_estimates_computed is True
    assert len(response.estimated_risks) == 1
    estimate = response.estimated_risks[0]
    assert estimate.affected_probability == pytest.approx(0.02)
    assert estimate.carrier_probability == pytest.approx(0.98)
    assert estimate.unaffected_probability == pytest.approx(0.0)
    assert response.carrier_frequency_source == (
        "carrier_frequencies.csv (version 2026.1)"
    )
    assert str(tmp_path) not in response.model_dump_json()


def test_service_bayesian_tested_negative_residual_keeps_risk(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_CARRIER_FREQUENCIES", raising=False)
    p1 = write_vcf(tmp_path / "res_p1.vcf", [_row()])
    p2 = write_vcf(tmp_path / "res_p2.vcf", [])
    provider = fake_provider_cls({CFTR: _annotation()})
    baseline = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        parent2_tested_negative_genes=["CFTR"],
    )
    assert len(baseline.risks) == 1
    assert baseline.risks[0].affected_probability == pytest.approx(0.0)
    assert baseline.findings[0].eligibility == FindingEligibility.ELIGIBLE
    assert baseline.findings[0].reason_code == EligibilityReason.CALCULATED

    table = load_carrier_frequencies(
        _frequency_table_file(tmp_path)
    )
    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        parent1_tested_negative_genes=[],
        parent2_tested_negative_genes=["CFTR"],
        population="European",
        carrier_frequency_table=table,
    )
    _assert_deterministic_parts_unchanged(baseline, response)
    assert len(response.risks) == 1
    assert response.risks[0].affected_probability == pytest.approx(0.0)
    assert response.shared_risk_count == 1
    assert response.interventions == []
    assert len(response.estimated_risks) == 1
    residual = response.estimated_risks[0]
    assert residual.scenario == "residual_after_negative_test"
    assert residual.affected_probability == pytest.approx(1 / 964)
    assert "d=0.9" in residual.prior_text
    finding = response.findings[0]
    assert finding.eligibility == FindingEligibility.ELIGIBLE
    assert finding.reason_code == EligibilityReason.CALCULATED
    assert finding.calculation == baseline.findings[0].calculation
    assert finding.bayesian_estimates[0].scenario == (
        "residual_after_negative_test"
    )
    assert finding.bayesian_estimates[0].source["version"] == "2026.1"

    no_rate_path = _frequency_table_file(
        tmp_path,
        ["CFTR,European,0.04,gnomAD,2026.1,"],
        name="no_rate.csv",
    )
    no_rate = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        parent2_tested_negative_genes=["CFTR"],
        population="European",
        carrier_frequency_table=load_carrier_frequencies(no_rate_path),
    )
    _assert_deterministic_parts_unchanged(baseline, no_rate)
    assert no_rate.estimated_risks == []
    assert no_rate.bayesian_estimates_computed is False
    assert no_rate.carrier_frequency_source is None
    assert any(
        "detection_rate" in warning and "skipped" in warning
        for warning in no_rate.warnings
    )


def test_service_bayesian_relationship_prior_added_with_population_prior(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_CARRIER_FREQUENCIES", raising=False)
    p1 = write_vcf(tmp_path / "rel_p1.vcf", [_row()])
    p2 = write_vcf(tmp_path / "rel_p2.vcf", [])
    provider = fake_provider_cls({CFTR: _annotation()})
    consanguinity = ConsanguinityInfo(
        relationship=ConsanguinityType.OTHER,
        user_inbreeding_coefficient=0.0625,
    )
    baseline = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        consanguinity,
        provider=provider,
    )
    table = load_carrier_frequencies(
        _frequency_table_file(tmp_path)
    )
    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        consanguinity,
        provider=provider,
        population="European",
        carrier_frequency_table=table,
    )
    _assert_deterministic_parts_unchanged(baseline, response)
    assert [item.scenario for item in response.estimated_risks] == [
        "population_prior",
        "relationship_prior",
    ]
    assert response.estimated_risks[0].affected_probability == (
        pytest.approx(0.01)
    )
    relationship = response.estimated_risks[1]
    assert relationship.affected_probability == pytest.approx(0.04)
    assert "relationship-based prior (approximation" in relationship.prior_text
    assert "not a measurement" in relationship.prior_text
    assert "Scenario:" in relationship.prior_text
    finding_relationship = response.findings[0].bayesian_estimates[1]
    assert finding_relationship.label == (
        "Scenario: relationship-based prior (approximation; assumes the "
        "known carrier's variant could be shared through the common "
        "ancestry; not a measurement)"
    )
    assert finding_relationship.inputs["r"] == pytest.approx(0.125)
    assert finding_relationship.inputs["c"] == pytest.approx(0.04)
    assert finding_relationship.posterior_or_used_carrier_probability == (
        pytest.approx(0.16)
    )


def test_service_bayesian_skips_without_population_or_matching_entry(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_CARRIER_FREQUENCIES", raising=False)
    p1 = write_vcf(tmp_path / "skip_p1.vcf", [_row()])
    p2 = write_vcf(tmp_path / "skip_p2.vcf", [])
    provider = fake_provider_cls({CFTR: _annotation()})
    table = load_carrier_frequencies(
        _frequency_table_file(tmp_path)
    )

    no_population = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        carrier_frequency_table=table,
    )
    assert no_population.estimated_risks == []
    assert no_population.bayesian_estimates_computed is False
    assert no_population.findings[0].bayesian_estimates == []
    assert any(
        "population not specified" in warning and "CFTR" in warning
        for warning in no_population.warnings
    )

    wrong_population = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        population="East Asian",
        carrier_frequency_table=table,
    )
    assert wrong_population.estimated_risks == []
    assert any(
        "not present" in warning and "East Asian" in warning
        for warning in wrong_population.warnings
    )

    hbb_row = _row(
        chrom="11",
        pos=5227002,
        ref="A",
        alt="G",
        info="GENE=HBB",
    )
    hbb_p1 = write_vcf(tmp_path / "hbb_p1.vcf", [hbb_row])
    hbb_p2 = write_vcf(tmp_path / "hbb_p2.vcf", [])
    hbb_provider = fake_provider_cls(
        {
            HBB: _annotation(
                condition="Sickle cell disease",
            )
        }
    )
    missing_gene = assess_offspring_risk_from_vcfs(
        str(hbb_p1),
        str(hbb_p2),
        provider=hbb_provider,
        population="European",
        carrier_frequency_table=table,
    )
    assert missing_gene.estimated_risks == []
    assert any(
        "gene is missing from the carrier-frequency table" in warning
        and "HBB" in warning
        for warning in missing_gene.warnings
    )


def test_service_bayesian_bad_frequency_file_is_nonfatal_safe_warning(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p1 = write_vcf(tmp_path / "badfile_p1.vcf", [_row()])
    p2 = write_vcf(tmp_path / "badfile_p2.vcf", [])
    provider = fake_provider_cls({CFTR: _annotation()})
    monkeypatch.delenv("GENEGUARD_CARRIER_FREQUENCIES", raising=False)
    baseline = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        population="European",
    )

    bad = tmp_path / "secret_folder" / "bad_freqs.csv"
    bad.parent.mkdir()
    bad.write_text("gene,population\nCFTR,European\n", encoding="utf-8")
    monkeypatch.setenv("GENEGUARD_CARRIER_FREQUENCIES", str(bad))
    response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        population="European",
    )
    _assert_deterministic_parts_unchanged(baseline, response)
    assert response.status == "completed"
    assert response.estimated_risks == []
    assert response.bayesian_estimates_computed is False
    assert response.carrier_frequency_source is None
    assert response.findings[0].bayesian_estimates == []
    assert any(
        warning.startswith(
            "Carrier frequency file could not be loaded:"
        )
        and "bad_freqs.csv" in warning
        for warning in response.warnings
    )
    dumped = response.model_dump_json()
    assert str(tmp_path) not in dumped
    assert "secret_folder" not in dumped

    missing = tmp_path / "secret_folder" / "missing_freqs.csv"
    monkeypatch.setenv("GENEGUARD_CARRIER_FREQUENCIES", str(missing))
    missing_response = assess_offspring_risk_from_vcfs(
        str(p1),
        str(p2),
        provider=provider,
        population="European",
    )
    assert missing_response.status == "completed"
    assert missing_response.estimated_risks == []
    assert any(
        "Carrier frequency file could not be loaded:" in warning
        and "missing_freqs.csv" in warning
        for warning in missing_response.warnings
    )
    assert str(tmp_path) not in missing_response.model_dump_json()


def test_service_bayesian_excludes_shared_compound_het_and_dominant(
    tmp_path: Path,
    write_vcf: Callable[..., Path],
    fake_provider_cls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_CARRIER_FREQUENCIES", raising=False)
    table = load_carrier_frequencies(
        _frequency_table_file(tmp_path)
    )
    shared_p1 = write_vcf(tmp_path / "shared_p1.vcf", [_row()])
    shared_p2 = write_vcf(tmp_path / "shared_p2.vcf", [_row()])
    provider = fake_provider_cls({CFTR: _annotation()})
    shared = assess_offspring_risk_from_vcfs(
        str(shared_p1),
        str(shared_p2),
        provider=provider,
        population="European",
        carrier_frequency_table=table,
    )
    assert shared.risks[0].affected_probability == pytest.approx(0.25)
    assert shared.estimated_risks == []
    assert shared.bayesian_estimates_computed is False
    assert shared.findings[0].bayesian_estimates == []

    compound_p1 = write_vcf(
        tmp_path / "compound_p1.vcf",
        [_row()],
    )
    compound_p2 = write_vcf(
        tmp_path / "compound_p2.vcf",
        [
            _row(
                pos=CFTR_2[1],
                ref=CFTR_2[2],
                alt=CFTR_2[3],
            )
        ],
    )
    compound_provider = fake_provider_cls(
        {CFTR: _annotation(), CFTR_2: _annotation()}
    )
    compound = assess_offspring_risk_from_vcfs(
        str(compound_p1),
        str(compound_p2),
        provider=compound_provider,
        population="European",
        carrier_frequency_table=table,
    )
    assert any(
        finding.finding_type
        == FindingType.SAME_GENE_DIFFERENT_VARIANT
        for finding in compound.findings
    )
    assert compound.estimated_risks == []
    assert all(
        finding.bayesian_estimates == []
        for finding in compound.findings
    )

    dominant_p1 = write_vcf(
        tmp_path / "dominant_p1.vcf",
        [_row()],
    )
    dominant_p2 = write_vcf(tmp_path / "dominant_p2.vcf", [])
    dominant_provider = fake_provider_cls(
        {
            CFTR: _annotation(
                inheritance="Autosomal dominant",
            )
        }
    )
    dominant = assess_offspring_risk_from_vcfs(
        str(dominant_p1),
        str(dominant_p2),
        provider=dominant_provider,
        population="European",
        carrier_frequency_table=table,
    )
    assert dominant.estimated_risks == []
    assert dominant.findings[0].bayesian_estimates == []
