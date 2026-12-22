from __future__ import annotations

import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Sequence

import pytest

from app.modules.consanguinity.report_builder import (
    BAYESIAN_SECTION_HEADING,
    BAYESIAN_SECTION_SENTENCE,
    DATA_SOURCES_ATTRIBUTION_PREFIX,
    DATA_SOURCES_VERIFICATION_SENTENCE,
    FIXED_LIMITATIONS,
    NO_DISCUSSION_TOPICS_SENTENCE,
    RECOMMENDATION_DISCUSSION_SENTENCE,
    REPORT_DISCLAIMER,
    VUS_EXCLUSION_STATEMENT,
    WHAT_WOULD_HELP,
    build_data_sources_attribution,
    escape_text,
    format_probability,
    format_variant_id,
    humanize_text,
    humanize_token,
    render_report_html,
)
from app.modules.consanguinity.schemas import (
    AnnotationSummary,
    BayesianEstimateModel,
    BayesianEstimateSummary,
    ConsanguinityContext,
    EligibilityReason,
    FamilyContextItem,
    FamilyContextMatchBasis,
    FamilyContextSource,
    FamilyOfParent,
    FindingCalculation,
    FindingEligibility,
    FindingType,
    FindingVariant,
    InterventionAssessment,
    InterventionRecommendation,
    OffspringRiskAssessmentResponse,
    OffspringRiskResult,
    RiskFinding,
    RohCandidateModel,
    RohRunModel,
    RohSummaryModel,
    VariantClassification,
    VcfParseSummary,
    Zygosity,
)


class _DocumentParser(HTMLParser):
    """Minimal HTML parser used to verify structure and collect content."""

    VOID_TAGS = {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.errors: list[str] = []
        self.tags: list[str] = []
        self.attributes: list[tuple[str, dict[str, str | None]]] = []
        self.ids: list[str] = []
        self.rows: list[list[str]] = []
        self.text_parts: list[str] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._in_style = False

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        self.tags.append(tag)
        self.attributes.append((tag, dict(attrs)))
        if tag == "style":
            self._in_style = True
        for name, value in attrs:
            if name == "id":
                self.ids.append(value or "")
        if tag not in self.VOID_TAGS:
            self.stack.append(tag)
        if tag == "tr":
            self._row = []
        if tag in {"td", "th"} and self._row is not None:
            self._cell = []

    def handle_startendtag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        self.tags.append(tag)
        self.attributes.append((tag, dict(attrs)))
        for name, value in attrs:
            if name == "id":
                self.ids.append(value or "")

    def handle_endtag(self, tag: str) -> None:
        if tag == "style":
            self._in_style = False
        if (
            tag in {"td", "th"}
            and self._cell is not None
            and self._row is not None
        ):
            self._row.append("".join(self._cell).strip())
            self._cell = None
        if tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None
        if tag in self.VOID_TAGS:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unexpected closing tag: {tag}")
        else:
            self.stack.pop()

    def handle_data(self, data: str) -> None:
        if self._in_style:
            return
        self.text_parts.append(data)
        if self._cell is not None:
            self._cell.append(data)

    @property
    def text(self) -> str:
        return "".join(self.text_parts)


def _parse(markup: str) -> _DocumentParser:
    parser = _DocumentParser()
    parser.feed(markup)
    parser.close()
    return parser


def _variant(
    *,
    variant_id: str = "var-1",
    gene: str = "CFTR",
    name: str = "NM_000492.4:c.1521_1523del",
    condition: str = "Cystic fibrosis",
    inheritance: str = "autosomal_recessive",
) -> FindingVariant:
    return FindingVariant(
        variant_id=variant_id,
        gene=gene,
        variant_name=name,
        classification=VariantClassification.PATHOGENIC,
        zygosity=Zygosity.HETEROZYGOUS,
        genotype="0/1",
        condition=condition,
        inheritance=inheritance,
        evidence_sources=["ClinVar", "OMIM"],
        quality=99.0,
        filter_status="PASS",
        read_depth=50,
        original_representation="chr7:117199644 G>A",
    )


def _full_response() -> OffspringRiskAssessmentResponse:
    cftr_calculation = FindingCalculation(
        parent1_genotype="carrier",
        parent2_genotype="carrier",
        affected_probability=0.25,
        carrier_probability=0.5,
        unaffected_probability=0.25,
        clinical_affected_probability=0.25,
        transmission_probability=0.5,
        assumptions=["Calculation assumption alpha."],
        trace=[
            "Calculation trace step one.",
            "Calculation trace step two.",
        ],
    )
    mito_calculation = FindingCalculation(
        parent1_genotype="heteroplasmic",
        parent2_genotype="unaffected",
        affected_probability=None,
        carrier_probability=None,
        unaffected_probability=None,
        clinical_affected_probability=None,
        transmission_probability=1.0,
        assumptions=["Mitochondrial assumption."],
        trace=["Transmission-only trace."],
    )
    cftr_models = [
        BayesianEstimateModel(
            scenario="population_prior",
            label="Population carrier prior",
            prior_carrier_probability=0.04,
            posterior_or_used_carrier_probability=0.04,
            affected_probability=0.01,
            carrier_probability=0.5,
            unaffected_probability=0.49,
            inputs={
                "c": 0.04,
                "population": "European",
                "scenario": "population_prior",
            },
            source={
                "file": "carrier_frequencies.csv",
                "version": "2026.1",
            },
            assumptions=["Bayesian assumption population."],
            trace=["Bayesian trace population."],
        ),
        BayesianEstimateModel(
            scenario="relationship_prior",
            label="Relationship-based approximation",
            prior_carrier_probability=0.04,
            posterior_or_used_carrier_probability=0.16,
            affected_probability=0.04,
            carrier_probability=0.48,
            unaffected_probability=0.48,
            inputs={
                "r": 0.125,
                "c": 0.04,
                "scenario": "relationship_prior",
            },
            source={
                "file": "carrier_frequencies.csv",
                "version": "2026.1",
            },
            assumptions=["Bayesian assumption relationship."],
            trace=["Bayesian trace relationship."],
        ),
    ]
    eligible_finding = RiskFinding(
        finding_id="finding-eligible",
        finding_type=FindingType.SHARED_VARIANT,
        gene="CFTR",
        condition="Cystic fibrosis",
        inheritance="autosomal_recessive",
        inheritance_source="variant_annotation",
        parent1_status="carrier",
        parent2_status="carrier",
        parent1_variants=[
            _variant(
                variant_id="var-parent1",
                name="NM_000492.4:c.1521_1523del",
            )
        ],
        parent2_variants=[
            _variant(
                variant_id="var-parent2",
                name="NM_000492.4:c.1521_1523del",
            )
        ],
        eligibility=FindingEligibility.ELIGIBLE,
        reason_code=EligibilityReason.CALCULATED,
        reason="Both parents carry a qualifying pathogenic variant.",
        calculation=cftr_calculation,
        caveats=["Finding caveat text."],
        missing_evidence=["Finding missing evidence text."],
        family_context=[
            FamilyContextItem(
                source=FamilyContextSource.AFFECTED_RELATIVE,
                description="Affected sibling with cystic fibrosis.",
                gene="CFTR",
                condition="Cystic fibrosis",
                relationship="sibling",
                of_parent=FamilyOfParent.PARENT1,
                genetically_confirmed=True,
                match_basis=FamilyContextMatchBasis.GENE_AND_CONDITION,
            )
        ],
        family_history_supports=True,
        consanguinity_context=["Finding consanguinity context text."],
        roh_context=["Finding ROH context text."],
        bayesian_estimates=cftr_models,
    )
    mito_finding = RiskFinding(
        finding_id="finding-mito",
        finding_type=FindingType.SHARED_VARIANT,
        gene="MT-TL1",
        condition="Mitochondrial encephalopathy",
        inheritance="mitochondrial",
        inheritance_source="condition_annotation",
        parent1_status="affected",
        parent2_status="unaffected",
        parent1_variants=[
            _variant(
                variant_id="var-mito",
                gene="MT-TL1",
                name="m.3243A>G",
                condition="Mitochondrial encephalopathy",
                inheritance="mitochondrial",
            )
        ],
        eligibility=FindingEligibility.ELIGIBLE,
        reason_code=EligibilityReason.CALCULATED_TRANSMISSION_ONLY,
        reason="Mitochondrial transmission is modeled separately.",
        calculation=mito_calculation,
        caveats=["Mitochondrial caveat text."],
    )
    not_calculated_specs = [
        (
            "nc-other-parent",
            FindingType.PARENT_ONLY,
            "GENE_OTHER",
            EligibilityReason.OTHER_PARENT_STATUS_UNKNOWN,
            "Other parent status unknown reason text.",
            ["Missing evidence item for other parent"],
        ),
        (
            "nc-inheritance",
            FindingType.PARENT_ONLY,
            "GENE_INH",
            EligibilityReason.INHERITANCE_UNKNOWN,
            "Inheritance unknown reason text.",
            ["Missing inheritance evidence"],
        ),
        (
            "nc-genotype",
            FindingType.PARENT_ONLY,
            "GENE_GENO",
            EligibilityReason.PARENT_GENOTYPE_UNKNOWN,
            "Parent genotype unknown reason text.",
            ["Missing genotype evidence"],
        ),
        (
            "nc-phase",
            FindingType.SAME_GENE_DIFFERENT_VARIANT,
            "GENE_PHASE",
            EligibilityReason.PHASE_UNRESOLVED,
            "Phase unresolved reason text.",
            ["Missing phase evidence"],
        ),
        (
            "nc-compound-mismatch",
            FindingType.SAME_GENE_DIFFERENT_VARIANT,
            "GENE_COMP_MISMATCH",
            EligibilityReason.COMPOUND_HET_CONDITION_MISMATCH,
            "Compound het condition mismatch reason text.",
            ["Missing matching condition evidence"],
        ),
        (
            "nc-compound-missing",
            FindingType.SAME_GENE_DIFFERENT_VARIANT,
            "GENE_COMP_MISSING",
            EligibilityReason.COMPOUND_HET_EVIDENCE_MISSING,
            "Compound het evidence missing reason text.",
            ["Missing condition annotation evidence"],
        ),
        (
            "nc-other-vus",
            FindingType.PARENT_ONLY,
            "GENE_OTHER_VUS",
            EligibilityReason.OTHER_PARENT_UNCERTAIN_VARIANT,
            "Other parent uncertain variant reason text.",
            ["Other parent uncertain variant evidence"],
        ),
        (
            "nc-unmapped",
            FindingType.UNASSIGNED_VARIANT,
            "GENE_UNMAPPED",
            EligibilityReason.ENGINE_NOT_CALCULABLE,
            "Unmapped engine reason text.",
            ["Only reported missing evidence for unmapped"],
        ),
    ]
    not_calculated = [
        RiskFinding(
            finding_id=finding_id,
            finding_type=finding_type,
            gene=gene,
            condition="Condition not calculated",
            inheritance="autosomal_recessive",
            eligibility=FindingEligibility.NOT_CALCULABLE,
            reason_code=reason_code,
            reason=reason,
            missing_evidence=list(missing),
        )
        for (
            finding_id,
            finding_type,
            gene,
            reason_code,
            reason,
            missing,
        ) in not_calculated_specs
    ]
    excluded_unassigned = RiskFinding(
        finding_id="excluded-unassigned",
        finding_type=FindingType.UNASSIGNED_VARIANT,
        gene="GENE_EXCLUDED",
        condition="Excluded condition",
        eligibility=FindingEligibility.EXCLUDED,
        reason_code=EligibilityReason.NO_GENE_ASSIGNED,
        reason="Excluded finding reason text.",
    )
    pending_compound = RiskFinding(
        finding_id="pending-compound",
        finding_type=FindingType.SAME_GENE_DIFFERENT_VARIANT,
        gene="GENE_PENDING",
        condition="Pending condition",
        inheritance="autosomal_recessive",
        eligibility=FindingEligibility.PENDING_EVALUATION,
        reason_code=EligibilityReason.PENDING_COMPOUND_HET_EVALUATION,
        reason="Pending compound het reason text.",
        missing_evidence=["Pending evidence text"],
    )
    vus_finding = RiskFinding(
        finding_id="vus-finding",
        finding_type=FindingType.UNCERTAIN_VARIANT,
        gene="GENE_VUS",
        condition="VUS condition",
        inheritance="autosomal_recessive",
        parent1_status="carrier",
        parent2_status="variant of uncertain significance",
        parent1_variants=[
            FindingVariant(
                variant_id="var-vus",
                gene="GENE_VUS",
                variant_name="VUS variant name",
                classification=VariantClassification.VUS,
                zygosity=Zygosity.HETEROZYGOUS,
                condition="VUS condition",
                inheritance="autosomal_recessive",
                evidence_sources=["VUSSource"],
            )
        ],
        eligibility=FindingEligibility.EXCLUDED,
        reason_code=EligibilityReason.UNCERTAIN_CLASSIFICATION,
        reason="Uncertain classification reason text.",
    )
    response = OffspringRiskAssessmentResponse(
        assessment_id="assessment-123",
        status="completed",
        risks=[
            OffspringRiskResult(
                gene="CFTR",
                condition="Cystic fibrosis",
                inheritance="autosomal_recessive",
                parent1_status="carrier",
                parent2_status="carrier",
                affected_probability=0.25,
                carrier_probability=0.5,
                unaffected_probability=0.25,
                evidence_sources=["ClinVar", "OMIM", "RiskEvidenceSource"],
                explanation="Risk explanation text.",
                finding_id="finding-eligible",
            ),
            OffspringRiskResult(
                gene="LEGACY_GENE",
                condition="Legacy condition",
                inheritance="autosomal_dominant",
                parent1_status="affected",
                parent2_status="unaffected",
                affected_probability=0.125,
                carrier_probability=0.0,
                unaffected_probability=0.875,
                evidence_sources=["LegacySource"],
                explanation="Legacy explanation text.",
                finding_id=None,
            ),
        ],
        interventions=[
            InterventionAssessment(
                condition="Cystic fibrosis",
                inheritance="autosomal_recessive",
                classification="pathogenic",
                recommendations=[
                    InterventionRecommendation(
                        option="Genetic counselling option",
                        reason="Genetic counselling reason",
                    ),
                    InterventionRecommendation(
                        option="Carrier testing option",
                        reason="Carrier testing reason",
                    ),
                ],
                disclaimer="Intervention disclaimer text.",
            )
        ],
        shared_risk_count=2,
        uncertain_variant_count=1,
        compound_heterozygous_candidates=[
            "candidate pair A",
            "candidate pair B",
        ],
        consanguinity_context="Reported relationship context text.",
        consanguinity_summary=ConsanguinityContext(
            relationship="first_cousin",
            label="First cousins",
            basis="relationship_expectation",
            expected_parental_relatedness_text=(
                "Expected relatedness text."
            ),
            expected_offspring_inbreeding_coefficient_text=(
                "Expected offspring inbreeding text."
            ),
            interpretation=["Consanguinity interpretation text."],
            caveats=["Consanguinity caveat text."],
        ),
        roh_summaries=[
            RohSummaryModel(
                parent="parent1",
                sample_name="SAMPLE1",
                genome_build="GRCh38",
                genome_build_evidence="##reference=GRCh38",
                length_source="reference_table",
                autosome_length_bp=2881033286,
                parameters={"min_sites": 500, "max_het": 2},
                runs=[
                    RohRunModel(
                        chromosome="7",
                        start=5_000_000,
                        end=9_000_000,
                        length_bp=4_000_000,
                        n_sites=201,
                        n_het_tolerated=1,
                    )
                ],
                total_roh_bp=4_000_000,
                n_runs=1,
                longest_run_bp=4_000_000,
                size_class_counts={"4_to_5_mb": 1},
                totals={"candidate_runs": 1},
                f_roh=0.0014,
                f_roh_text="0.0014 (approx.)",
                data_sufficient=True,
                sites_kept=500,
                skipped_counts={"no_call": 2},
                candidates=[
                    RohCandidateModel(
                        gene="CFTR",
                        variant_id="var-roh-1",
                        condition="Cystic fibrosis",
                        run_chromosome="7",
                        run_start=5_000_000,
                        run_end=9_000_000,
                        run_length_bp=4_000_000,
                        note="ROH candidate note text.",
                    )
                ],
                caveats=["ROH caveat text."],
                warnings=["ROH parent warning text."],
            ),
            RohSummaryModel(
                parent="parent2",
                sample_name="SAMPLE2",
                genome_build="GRCh38",
                length_source="reference_table",
                autosome_length_bp=2881033286,
                f_roh=None,
                f_roh_text=None,
                f_roh_unavailable_reason="not enough informative sites",
                data_sufficient=False,
                sites_kept=10,
                skipped_counts={"no_call": 100},
                caveats=["Insufficient ROH caveat."],
            ),
        ],
        roh_computed=True,
        estimated_risks=[
            BayesianEstimateSummary(
                finding_id="finding-eligible",
                gene="CFTR",
                condition="Cystic fibrosis",
                scenario="population_prior",
                affected_probability=0.01,
                carrier_probability=0.5,
                unaffected_probability=0.49,
                prior_text="Population prior text c=0.04",
                source_text="carrier_frequencies.csv (version 2026.1)",
                headline_caveat="Model-based approximation caveat one.",
            ),
            BayesianEstimateSummary(
                finding_id="finding-eligible",
                gene="CFTR",
                condition="Cystic fibrosis",
                scenario="relationship_prior",
                affected_probability=0.04,
                carrier_probability=0.48,
                unaffected_probability=0.48,
                prior_text="Relationship prior text r=0.125",
                source_text="carrier_frequencies.csv (version 2026.1)",
                headline_caveat="Model-based approximation caveat two.",
            ),
        ],
        bayesian_estimates_computed=True,
        carrier_frequency_source="carrier_frequencies.csv (version 2026.1)",
        family_history_context=["Matched family history note text."],
        unmatched_family_history=[
            FamilyContextItem(
                source=FamilyContextSource.PREVIOUS_CHILD,
                description="Unmatched previous child description text.",
                gene="HBB",
                condition="Sickle cell disease",
                relationship="child",
                of_parent=FamilyOfParent.PARENT2,
                genetically_confirmed=False,
            )
        ],
        limitations=[
            "Response limitation one text.",
            "Response limitation two text.",
        ],
        findings=[
            eligible_finding,
            mito_finding,
            *not_calculated,
            excluded_unassigned,
            pending_compound,
            vus_finding,
        ],
        parsing_summaries=[
            VcfParseSummary(
                parent="parent1",
                sample_name="SAMPLE1",
                genome_build="GRCh38",
                genome_build_evidence="##reference=GRCh38",
                records_read=10,
                variants_returned=3,
                reference_genotype_records=2,
                skipped_counts={"filter_failed": 2, "no_call": 1},
                warnings=["VCF warning parent1."],
            ),
            VcfParseSummary(
                parent="parent2",
                sample_name="SAMPLE2",
                genome_build="GRCh37",
                genome_build_evidence="##contig length evidence",
                records_read=5,
                variants_returned=2,
                reference_genotype_records=1,
                skipped_counts={},
                warnings=[],
            ),
        ],
        annotation_summaries=[
            AnnotationSummary(
                parent="parent1",
                variants_total=3,
                annotated=2,
                not_found=1,
                failed=0,
                annotation_source="offline_index",
                assembly="GRCh38",
            ),
            AnnotationSummary(
                parent="parent2",
                variants_total=2,
                annotated=1,
                not_found=0,
                failed=1,
                annotation_source="live_clinvar",
                assembly="GRCh37",
            ),
        ],
        warnings=[
            "Top-level warning alpha.",
            "Top-level warning beta.",
        ],
        unclassified_variant_count=3,
        parent_comparison_counts={"shared_variants": 1},
    )
    return response


def _rows_matching(
    rows: Sequence[Sequence[str]],
    first_cell: str,
) -> list[list[str]]:
    return [list(row) for row in rows if row and row[0] == first_cell]


def test_render_report_full_response_includes_sections_and_values() -> None:
    response = _full_response()
    generated_at = datetime(2031, 2, 3, 4, 5, 6, tzinfo=timezone.utc)
    document = render_report_html(
        response,
        generated_at=generated_at,
    )
    parser = _parse(document)
    text = parser.text

    assert document.startswith("<!DOCTYPE html>\n<html lang=\"en\">")
    assert '<meta charset="utf-8">' in document
    assert parser.errors == []
    assert parser.stack == []

    expected_ids = [
        "report-header",
        "summary",
        "calculated-results",
        "findings-not-calculated",
        "uncertain-variants",
        "model-based-estimates",
        "family-history-context",
        "consanguinity-context",
        "runs-of-homozygosity",
        "data-quality",
        "counselling-next-steps",
        "assumptions-limitations",
        "report-footer",
    ]
    assert [item for item in parser.ids if item in expected_ids] == (
        expected_ids
    )

    assert REPORT_DISCLAIMER in text
    assert "Generated at:" in text
    assert "2031-02-03T04:05:06+00:00" in text
    assert "assessment-123" in text
    assert "completed" in text

    summary_expected = {
        "Calculated findings": "2",
        "Not-calculable findings": "8",
        "Pending findings": "1",
        "Excluded or uncertain findings": "2",
        "Unclassified variants": "3",
        "Compound-heterozygous candidate pairs": "2",
        "Warnings": "2",
    }
    for label, value in summary_expected.items():
        assert any(
            row == [label, value] for row in parser.rows
        ), f"missing summary row {label}: {value}"

    assert "Calculated results" in text
    assert "CFTR" in text
    assert "Cystic fibrosis" in text
    assert "autosomal recessive" in text
    assert "variant annotation" in text
    assert "carrier" in text
    assert "Clinical affected probability" in text
    assert "Transmission probability" in text
    assert "Why was this identified?" in text
    assert "NM_000492.4:c.1521_1523del" in text
    assert "classification: pathogenic" in text
    assert "Both parents carry a qualifying pathogenic variant." in text
    assert "Calculation trace step one." in text
    assert "Calculation assumption alpha." in text
    assert "Finding caveat text." in text
    assert "Finding missing evidence text." in text
    assert "Affected sibling with cystic fibrosis." in text
    assert "Finding consanguinity context text." in text
    assert "Finding ROH context text." in text
    assert "RiskEvidenceSource" in text
    assert "Risk explanation text." in text
    assert "LEGACY_GENE" in text
    assert "Legacy explanation text." in text
    assert "Transmission-only note" in text

    assert any(
        row == ["Affected probability", "25%"] for row in parser.rows
    )
    assert any(
        row == ["Carrier probability", "50%"] for row in parser.rows
    )
    assert any(
        row == ["Unaffected probability", "25%"] for row in parser.rows
    )
    assert any(
        row == ["Clinical affected probability", "25%"]
        for row in parser.rows
    )
    assert any(
        row == ["Transmission probability", "50%"]
        for row in parser.rows
    )
    assert any(
        row == ["Affected probability", "not calculated"]
        for row in parser.rows
    )
    assert any(
        row == ["Transmission probability", "100%"]
        for row in parser.rows
    )
    assert any(
        row == ["Affected probability", "12.5%"]
        for row in parser.rows
    )
    assert any(
        row == ["Carrier probability", "0%"] for row in parser.rows
    )
    assert any(
        row == ["Unaffected probability", "87.5%"]
        for row in parser.rows
    )

    assert "Findings not calculated" in text
    other_rows = _rows_matching(parser.rows, "GENE_OTHER")
    assert len(other_rows) == 1
    assert other_rows[0][1] == "parent only"
    assert other_rows[0][2] == "not calculable"
    assert other_rows[0][3] == "Other parent status unknown reason text."
    assert "Missing evidence item for other parent" in other_rows[0][4]
    assert (
        "An explicit negative result for this gene in the other parent"
        in other_rows[0][4]
    )
    assert _rows_matching(parser.rows, "GENE_EXCLUDED")
    assert _rows_matching(parser.rows, "GENE_PENDING")
    assert not _rows_matching(parser.rows, "GENE_VUS")

    assert "Uncertain variants" in text
    assert VUS_EXCLUSION_STATEMENT in text
    assert "Uncertain variant count: 1" in text
    assert "GENE_VUS" in text
    assert "VUS variant name" in text
    assert "classification: variant of uncertain significance" in text
    assert "Uncertain classification reason text." in text

    assert BAYESIAN_SECTION_HEADING in text
    assert BAYESIAN_SECTION_SENTENCE in text
    assert "population prior" in text
    assert "relationship prior" in text
    assert "Population prior text c=0.04" in text
    assert "Relationship prior text r=0.125" in text
    assert "carrier_frequencies.csv (version 2026.1)" in text
    assert "Bayesian assumption population." in text
    assert "Bayesian assumption relationship." in text
    assert "Model-based approximation caveat one." in text
    assert "Model-based approximation caveat two." in text
    assert any(
        row == ["Affected probability", "1%"] for row in parser.rows
    )
    assert any(
        row == ["Unaffected probability", "49%"]
        for row in parser.rows
    )

    assert "Family history context" in text
    assert "Matched family history note text." in text
    assert "Unmatched previous child description text." in text
    assert "source: previous child" in text
    assert "relationship: child" in text
    assert "of parent: parent2" in text
    assert "genetically confirmed: no" in text

    assert "Reported relationship context text." in text
    assert "First cousins" in text
    assert "relationship expectation" in text
    assert "Expected relatedness text." in text
    assert "Expected offspring inbreeding text." in text
    assert "Consanguinity interpretation text." in text
    assert "Consanguinity caveat text." in text

    assert "Runs of homozygosity" in text
    assert "0.0014 (approx.)" in text
    assert "length source: reference table" in text
    assert "autosome length bp: 2881033286" in text
    assert "ROH caveat text." in text
    assert "ROH candidate note text." in text
    assert "not available: not enough informative sites" in text
    assert "Insufficient ROH caveat." in text

    assert "Data quality" in text
    assert "##reference=GRCh38" in text
    assert "Record" in text or "Records read" in text
    assert "filter failed: 2" in text
    assert "no call: 1" in text
    assert "offline index" in text
    assert "live ClinVar" in text
    assert "VCF warning parent1." in text
    assert "Top-level warning alpha." in text
    assert "Top-level warning beta." in text

    assert "Topics to discuss with a clinical geneticist" in text
    assert RECOMMENDATION_DISCUSSION_SENTENCE in text
    assert "Intervention disclaimer text." in text
    assert "Genetic counselling option" in text
    assert "Genetic counselling reason" in text
    assert "Carrier testing option" in text

    assert "Response limitation one text." in text
    assert "Response limitation two text." in text
    for limitation in FIXED_LIMITATIONS:
        assert limitation in text

    assert "Tool version:" in text
    assert "annotation source: offline index, GRCh38" in text
    assert "carrier frequency source: carrier_frequencies.csv (version 2026.1)" in text
    assert "Report generated by software; verify against source reports." in text


def test_render_report_minimal_response_omits_optional_sections() -> None:
    response = OffspringRiskAssessmentResponse(status="completed")
    generated_at = datetime(2030, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    document = render_report_html(
        response,
        generated_at=generated_at,
    )
    parser = _parse(document)
    text = parser.text

    assert parser.errors == []
    assert parser.stack == []
    for section_id in (
        "report-header",
        "summary",
        "counselling-next-steps",
        "assumptions-limitations",
        "report-footer",
    ):
        assert section_id in parser.ids
    for absent_id in (
        "calculated-results",
        "findings-not-calculated",
        "uncertain-variants",
        "model-based-estimates",
        "family-history-context",
        "consanguinity-context",
        "runs-of-homozygosity",
        "data-quality",
    ):
        assert absent_id not in parser.ids

    assert REPORT_DISCLAIMER in text
    assert "Assessment ID" not in text
    assert any(
        row == ["Calculated findings", "0"] for row in parser.rows
    )
    assert any(
        row == ["Warnings", "0"] for row in parser.rows
    )
    assert RECOMMENDATION_DISCUSSION_SENTENCE in text
    assert NO_DISCUSSION_TOPICS_SENTENCE in text
    for limitation in FIXED_LIMITATIONS:
        assert limitation in text
    assert "No data sources or versions were reported" in text
    assert "Report generated by software; verify against source reports." in text
    for optional_heading in (
        "Calculated results",
        "Findings not calculated",
        "Uncertain variants",
        BAYESIAN_SECTION_HEADING,
        "Family history context",
        "Consanguinity context",
        "Runs of homozygosity",
        "Data quality",
    ):
        assert optional_heading not in text


def test_render_report_escapes_untrusted_text_and_blocks_active_content() -> None:
    response = _full_response()
    payload_tag = '"><script>alert("x")</script>'
    payload_attr = "<img src=x onerror=alert(1)>"
    payload_url = "https://evil.example/payload.png"
    payload_js = "javascript:alert(2)"
    payload_upper = "HTTP://EXAMPLE.COM"

    response.assessment_id = payload_tag
    response.status = payload_attr
    response.consanguinity_context = payload_attr
    response.carrier_frequency_source = payload_url
    assert response.consanguinity_summary is not None
    response.consanguinity_summary.label = payload_tag
    response.consanguinity_summary.relationship = payload_url
    response.consanguinity_summary.expected_parental_relatedness_text = (
        payload_js
    )
    response.consanguinity_summary.expected_offspring_inbreeding_coefficient_text = (
        payload_tag
    )
    response.consanguinity_summary.interpretation = [payload_tag]
    response.consanguinity_summary.caveats = [payload_attr]

    eligible = response.findings[0]
    eligible.gene = payload_js
    eligible.condition = payload_tag
    eligible.inheritance = payload_url
    eligible.inheritance_source = payload_attr
    eligible.parent1_status = payload_tag
    eligible.parent2_status = payload_url
    eligible.reason = payload_attr
    assert eligible.calculation is not None
    eligible.calculation.trace = [payload_tag]
    eligible.calculation.assumptions = [payload_url]
    variant = eligible.parent1_variants[0]
    variant.variant_id = payload_tag
    variant.gene = payload_attr
    variant.variant_name = payload_url
    variant.condition = payload_js
    variant.inheritance = payload_upper
    variant.evidence_sources = [payload_url, payload_js]
    eligible.caveats = [payload_url]
    eligible.missing_evidence = [payload_js]
    eligible.family_context[0].description = payload_tag
    eligible.family_context[0].relationship = payload_attr
    eligible.family_context[0].gene = payload_url
    eligible.consanguinity_context = [payload_upper]
    eligible.roh_context = [payload_url]
    assert eligible.bayesian_estimates
    eligible.bayesian_estimates[0].label = payload_tag
    eligible.bayesian_estimates[0].assumptions = [payload_attr]
    eligible.bayesian_estimates[0].inputs = {"payload": payload_url}

    not_calculated = response.findings[2]
    not_calculated.gene = payload_js
    not_calculated.reason = payload_tag
    not_calculated.missing_evidence = [payload_url]

    vus = [f for f in response.findings if f.gene == "GENE_VUS"][0]
    vus.gene = payload_url
    vus.reason = payload_js
    vus.parent1_variants[0].variant_name = payload_tag
    vus.parent1_variants[0].gene = payload_attr

    response.risks[0].gene = payload_js
    response.risks[0].explanation = payload_attr
    response.risks[0].evidence_sources = [payload_url]
    response.risks[1].gene = payload_upper
    response.risks[1].condition = payload_tag
    response.risks[1].explanation = payload_url

    response.interventions[0].condition = payload_tag
    response.interventions[0].inheritance = payload_attr
    response.interventions[0].classification = payload_url
    response.interventions[0].disclaimer = payload_js
    response.interventions[0].recommendations[0].option = payload_tag
    response.interventions[0].recommendations[0].reason = payload_url

    roh = response.roh_summaries[0]
    roh.sample_name = payload_tag
    roh.genome_build_evidence = payload_url
    roh.caveats = [payload_tag]
    roh.warnings = [payload_attr]
    roh.candidates[0].note = payload_js
    roh.candidates[0].gene = payload_tag
    roh.candidates[0].variant_id = payload_url
    roh.parameters = {"payload": payload_url}
    roh.totals = {"payload": payload_tag}

    response.parsing_summaries[0].sample_name = payload_tag
    response.parsing_summaries[0].genome_build_evidence = payload_url
    response.parsing_summaries[0].warnings = [payload_attr]
    response.annotation_summaries[0].annotation_source = payload_tag
    response.annotation_summaries[0].assembly = payload_url
    response.family_history_context = [payload_url]
    response.unmatched_family_history[0].description = payload_tag
    response.unmatched_family_history[0].relationship = payload_attr
    response.limitations = [payload_tag + payload_url]
    response.warnings = [payload_attr, payload_upper]

    estimate = response.estimated_risks[0]
    estimate.gene = payload_js
    estimate.condition = payload_tag
    estimate.prior_text = payload_url
    estimate.source_text = payload_attr
    estimate.headline_caveat = payload_js

    title = "Title <script>alert(9)</script>"
    document = render_report_html(
        response,
        generated_at=datetime(2032, 4, 5, 6, 7, 8, tzinfo=timezone.utc),
        title=title,
    )
    lowered = document.lower()
    for forbidden in (
        "<script",
        "</script",
        "<img",
        "<svg",
        "onerror=",
        "onload=",
        "onclick=",
        "javascript:",
        "http://",
        "https://",
    ):
        assert forbidden not in lowered
    assert "&lt;script&gt;" in document
    assert "javascript&#58;" in document
    assert "https&#58;//" in document
    assert "HTTP&#58;//EXAMPLE.COM" in document

    parser = _parse(document)
    assert parser.errors == []
    assert parser.stack == []
    assert "script" not in parser.tags
    assert "img" not in parser.tags
    assert "svg" not in parser.tags
    for tag, attrs in parser.attributes:
        for name, value in attrs.items():
            assert not name.lower().startswith("on")
            if name in {"src", "href"}:
                assert value is not None and value.startswith("#")
    assert payload_tag in parser.text
    assert payload_attr in parser.text
    assert payload_url in parser.text
    assert payload_js in parser.text
    assert payload_upper in parser.text
    assert title in parser.text


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "not calculated"),
        (0.0, "0%"),
        (1.0, "100%"),
        (0.25, "25%"),
        (0.125, "12.5%"),
        (0.001, "0.1%"),
        (0.0001, "0.01%"),
        (0.00001, "<0.01%"),
        (1e-12, "<0.01%"),
        (0.3333, "33.33%"),
        (float("nan"), "not calculated"),
        (float("inf"), "not calculated"),
    ],
)
def test_format_probability(value: float | None, expected: str) -> None:
    assert format_probability(value) == expected


def test_escape_text_uses_html_escape_and_preserves_visible_text() -> None:
    payload = 'A & B <tag attr="x" onerror=alert(1)> javascript:alert(2) https://e.test'
    escaped = escape_text(payload)
    assert "&amp;" in escaped
    assert "&lt;tag" in escaped
    assert "&quot;" in escaped
    assert "onerror=" not in escaped
    assert "javascript:" not in escaped
    assert "https://" not in escaped
    parsed = _parse(f"<p>{escaped}</p>")
    assert parsed.text == payload


def test_render_report_probability_consistency_with_response() -> None:
    response = OffspringRiskAssessmentResponse(
        status="completed",
        findings=[
            RiskFinding(
                finding_id="f1",
                finding_type=FindingType.PARENT_ONLY,
                gene="CFTR",
                condition="Cystic fibrosis",
                inheritance="autosomal_recessive",
                inheritance_source="variant_annotation",
                eligibility=FindingEligibility.ELIGIBLE,
                reason_code=EligibilityReason.CALCULATED,
                reason="Calculated.",
                calculation=FindingCalculation(
                    affected_probability=0.00001,
                    carrier_probability=0.0001,
                    unaffected_probability=0.99989,
                    clinical_affected_probability=1.0,
                    transmission_probability=0.5,
                ),
                bayesian_estimates=[
                    BayesianEstimateModel(
                        scenario="population_prior",
                        prior_carrier_probability=0.04,
                        posterior_or_used_carrier_probability=0.04,
                        affected_probability=0.3333,
                        carrier_probability=0.3333,
                        unaffected_probability=0.3334,
                        inputs={},
                        source={},
                        assumptions=[],
                        trace=[],
                    )
                ],
            )
        ],
        risks=[
            OffspringRiskResult(
                gene="LEGACY",
                condition="Legacy",
                inheritance="autosomal_dominant",
                parent1_status="affected",
                parent2_status="unaffected",
                affected_probability=0.125,
                carrier_probability=0.0,
                unaffected_probability=0.875,
                evidence_sources=["Legacy"],
                explanation="Legacy explanation.",
            )
        ],
        estimated_risks=[
            BayesianEstimateSummary(
                finding_id="f1",
                gene="CFTR",
                condition="Cystic fibrosis",
                scenario="population_prior",
                affected_probability=0.3333,
                carrier_probability=0.3333,
                unaffected_probability=0.3334,
                prior_text="Prior text",
                source_text="Source text",
                headline_caveat="Caveat text",
            )
        ],
    )
    document = render_report_html(
        response,
        generated_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
    )
    parser = _parse(document)
    rows = parser.rows
    assert ["Affected probability", "<0.01%"] in rows
    assert ["Carrier probability", "0.01%"] in rows
    assert ["Unaffected probability", "99.99%"] in rows
    assert ["Clinical affected probability", "100%"] in rows
    assert ["Transmission probability", "50%"] in rows
    assert ["Affected probability", "33.33%"] in rows
    assert ["Carrier probability", "33.33%"] in rows
    assert ["Unaffected probability", "33.34%"] in rows
    assert ["Affected probability", "12.5%"] in rows
    assert ["Carrier probability", "0%"] in rows
    assert ["Unaffected probability", "87.5%"] in rows


def test_render_report_deterministic_with_fixed_generated_at() -> None:
    response = _full_response()
    generated_at = datetime(2030, 5, 6, 7, 8, 9, tzinfo=timezone.utc)
    first = render_report_html(response, generated_at=generated_at)
    second = render_report_html(response, generated_at=generated_at)
    assert first == second
    assert "2030-05-06T07:08:09+00:00" in first

    automatic = render_report_html(response)
    match = re.search(r'<time datetime="([^"]+)">', automatic)
    assert match is not None
    parsed = datetime.fromisoformat(match.group(1))
    assert parsed.tzinfo is not None
    assert parsed.utcoffset().total_seconds() == 0


def test_render_report_does_not_mutate_response() -> None:
    response = _full_response()
    before = response.model_dump()
    render_report_html(
        response,
        generated_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
    )
    assert response.model_dump() == before


def test_render_report_is_well_formed_html_via_html_parser() -> None:
    document = render_report_html(
        _full_response(),
        generated_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
    )
    parser = _parse(document)
    assert parser.errors == []
    assert parser.stack == []
    assert parser.tags.count("html") == 1
    assert parser.tags.count("head") == 1
    assert parser.tags.count("body") == 1
    assert parser.tags.count("main") == 1
    assert parser.tags.count("header") == 1
    assert parser.tags.count("footer") == 1
    assert "style" in parser.tags
    assert "script" not in parser.tags
    assert "link" not in parser.tags
    assert "img" not in parser.tags
    for tag, attrs in parser.attributes:
        for name, value in attrs.items():
            if name in {"src", "href"}:
                assert tag == "a"
                assert value is not None and value.startswith("#")
            assert not name.lower().startswith("on")


def test_what_would_help_mapping_and_unmapped_codes() -> None:
    assert WHAT_WOULD_HELP == {
        EligibilityReason.OTHER_PARENT_STATUS_UNKNOWN.value: (
            "An explicit negative result for this gene in the other parent"
        ),
        EligibilityReason.INHERITANCE_UNKNOWN.value: (
            "A confirmed inheritance model for the condition"
        ),
        EligibilityReason.PARENT_GENOTYPE_UNKNOWN.value: (
            "Parental sex or a clear genotype call"
        ),
        EligibilityReason.PHASE_UNRESOLVED.value: (
            "Phase information or testing of additional family members"
        ),
        EligibilityReason.COMPOUND_HET_CONDITION_MISMATCH.value: (
            "A shared condition annotation for both variants in the same gene"
        ),
        EligibilityReason.COMPOUND_HET_EVIDENCE_MISSING.value: (
            "Condition annotation for both variants in the same gene"
        ),
        EligibilityReason.OTHER_PARENT_UNCERTAIN_VARIANT.value: (
            "Clinical review of the uncertain variant"
        ),
    }
    reasons = [
        EligibilityReason.OTHER_PARENT_STATUS_UNKNOWN,
        EligibilityReason.INHERITANCE_UNKNOWN,
        EligibilityReason.PARENT_GENOTYPE_UNKNOWN,
        EligibilityReason.PHASE_UNRESOLVED,
        EligibilityReason.COMPOUND_HET_CONDITION_MISMATCH,
        EligibilityReason.COMPOUND_HET_EVIDENCE_MISSING,
        EligibilityReason.OTHER_PARENT_UNCERTAIN_VARIANT,
        EligibilityReason.ENGINE_NOT_CALCULABLE,
    ]
    findings = [
        RiskFinding(
            finding_id=f"finding-{index}",
            finding_type=FindingType.PARENT_ONLY,
            gene=f"GENE_{index}",
            eligibility=FindingEligibility.NOT_CALCULABLE,
            reason_code=reason,
            reason=f"Reason {reason.value}",
            missing_evidence=[f"Missing evidence {reason.value}"],
        )
        for index, reason in enumerate(reasons)
    ]
    response = OffspringRiskAssessmentResponse(
        status="completed",
        findings=findings,
    )
    document = render_report_html(
        response,
        generated_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
    )
    parser = _parse(document)
    rows_by_gene = {
        row[0]: row
        for row in parser.rows
        if len(row) == 5 and row[0].startswith("GENE_")
    }
    for index, reason in enumerate(reasons):
        row = rows_by_gene[f"GENE_{index}"]
        missing_text = humanize_text(f"Missing evidence {reason.value}")
        assert missing_text in row[4]
        expected = WHAT_WOULD_HELP.get(reason.value)
        if expected is not None:
            assert expected in row[4]
        else:
            assert row[4] == missing_text
            for known in WHAT_WOULD_HELP.values():
                assert known not in row[4]

@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("autosomal_recessive", "autosomal recessive"),
        ("autosomal_dominant", "autosomal dominant"),
        ("x_linked_recessive", "X-linked recessive"),
        ("x_linked_dominant", "X-linked dominant"),
        ("mitochondrial", "mitochondrial"),
        ("tested_negative", "tested negative"),
        ("not_detected", "not detected in the supplied data"),
        ("uncertain_variant_only", "only an uncertain variant detected"),
        ("likely_pathogenic", "likely pathogenic"),
        ("pathogenic", "pathogenic"),
        ("vus", "variant of uncertain significance"),
    ],
)
def test_humanize_token_and_text_map_required_tokens(
    raw: str,
    expected: str,
) -> None:
    assert humanize_token(raw) == expected
    assert humanize_text(raw) == expected
    assert humanize_token(expected) == expected
    assert humanize_text(expected) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("13:20189344:g:t", "13:20189344 G>T"),
        ("13:20189344:G:T", "13:20189344 G>T"),
        ("CHR13:20189344:g:t", "CHR13:20189344 G>T"),
        ("id 13:20189344:g:t end", "id 13:20189344 G>T end"),
        ("var-vus", "var-vus"),
        ("NM_000492.4:c.1521_1523del", "NM_000492.4:c.1521_1523del"),
    ],
)
def test_format_variant_id_and_embedded_formatting(
    raw: str,
    expected: str,
) -> None:
    assert format_variant_id(raw) == expected
    assert humanize_text(raw) == expected
    assert humanize_text(expected) == expected


def test_humanize_text_is_idempotent_and_preserves_unknown_tokens() -> None:
    mixed = (
        "autosomal_recessive / x_linked_dominant / uncertain_variant_only / "
        "vus / 13:20189344:g:t / carrier_frequencies.csv / "
        "https://example.test/some_path/file_name.csv"
    )
    once = humanize_text(mixed)
    assert "autosomal recessive" in once
    assert "X-linked dominant" in once
    assert "only an uncertain variant detected" in once
    assert "variant of uncertain significance" in once
    assert "13:20189344 G>T" in once
    assert "carrier_frequencies.csv" in once
    assert "https://example.test/some_path/file_name.csv" in once
    assert humanize_text(once) == once


def test_build_data_sources_attribution_fixed_text_and_optional_date() -> None:
    without_date = build_data_sources_attribution()
    assert without_date == (
        f"{DATA_SOURCES_ATTRIBUTION_PREFIX} "
        "Data are taken from a local index. "
        f"{DATA_SOURCES_VERIFICATION_SENTENCE}"
    )
    with_date = build_data_sources_attribution(
        "2026-12-22T10:11:12+00:00"
    )
    assert with_date == (
        f"{DATA_SOURCES_ATTRIBUTION_PREFIX} "
        "Data are taken from a local index built on 2026-12-22. "
        f"{DATA_SOURCES_VERIFICATION_SENTENCE}"
    )
    assert "built on 2026-12-22" in with_date
    assert "Data are taken from a local index." not in with_date
    assert build_data_sources_attribution("unknown") == without_date


def test_render_report_footer_includes_text_only_attribution() -> None:
    response = _full_response()
    generated_at = datetime(2031, 2, 3, 4, 5, 6, tzinfo=timezone.utc)

    without_date_document = render_report_html(
        response,
        generated_at=generated_at,
    )
    without_date_parser = _parse(without_date_document)
    assert (
        "Data are taken from a local index."
        in without_date_parser.text
    )
    assert (
        build_data_sources_attribution() in without_date_parser.text
    )

    dated_document = render_report_html(
        response,
        generated_at=generated_at,
        indexed_at="2026-12-22T10:11:12+00:00",
    )
    dated_parser = _parse(dated_document)
    attribution = build_data_sources_attribution(
        "2026-12-22T10:11:12+00:00"
    )
    assert attribution in dated_parser.text
    assert (
        "Data are taken from a local index built on 2026-12-22."
        in dated_parser.text
    )
    assert "https://www.ncbi.nlm.nih.gov/clinvar/" in dated_parser.text
    assert "https://www.orphadata.com" in dated_parser.text

    for document in (without_date_document, dated_document):
        lowered = document.lower()
        assert "http://" not in lowered
        assert "https://" not in lowered
        assert "https&#58;//www.ncbi.nlm.nih.gov/clinvar/" in document
        assert "https&#58;//www.orphadata.com" in document
        parsed = _parse(document)
        for tag, attrs in parsed.attributes:
            if "href" in attrs:
                assert tag == "a"
                assert attrs["href"] is not None
                assert attrs["href"].startswith("#")
