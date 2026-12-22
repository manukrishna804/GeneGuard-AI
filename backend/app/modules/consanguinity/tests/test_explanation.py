from __future__ import annotations

import json

import pytest

from app.modules.consanguinity import explanation as explanation_module
from app.modules.consanguinity.explanation import (
    CLOSING_SENTENCE,
    GENE_STOPLIST,
    SYSTEM_PROMPT,
    BANNED_PHRASES,
    FactSheet,
    NullProvider,
    ValidationResult,
    build_fact_sheet,
    build_prompts,
    explain,
    is_llm_enabled,
    set_llm_provider,
    template_explanation,
    validate_explanation,
)
from app.modules.consanguinity.schemas import (
    AnnotationSummary,
    EligibilityReason,
    FamilyContextItem,
    FamilyContextSource,
    FamilyOfParent,
    FindingCalculation,
    FindingEligibility,
    FindingType,
    FindingVariant,
    OffspringRiskAssessmentResponse,
    OffspringRiskResult,
    RiskFinding,
    VariantClassification,
    VcfParseSummary,
    Zygosity,
)
from app.modules.consanguinity.tests.test_report_builder import _full_response


class _FakeProvider:
    def __init__(self, output: object = "CFTR risk is explained.", error=None):
        self.output = output
        self.error = error
        self.calls: list[tuple[str, str]] = []

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        if self.error is not None:
            raise self.error
        return self.output  # type: ignore[return-value]


@pytest.fixture(autouse=True)
def _reset_provider(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("GENEGUARD_LLM_ENABLED", raising=False)
    set_llm_provider(None)
    yield
    set_llm_provider(None)


def _base_response() -> OffspringRiskAssessmentResponse:
    return OffspringRiskAssessmentResponse(
        status="completed",
        findings=[
            RiskFinding(
                finding_id="finding-1",
                finding_type=FindingType.SHARED_VARIANT,
                gene="CFTR",
                condition="Cystic fibrosis",
                inheritance="autosomal_recessive",
                parent1_status="carrier",
                parent2_status="carrier",
                parent1_variants=[
                    FindingVariant(
                        variant_id="SECRET_VARIANT_ID",
                        gene="CFTR",
                        variant_name="chr7:117199644 G>A",
                        classification=VariantClassification.PATHOGENIC,
                        zygosity=Zygosity.HETEROZYGOUS,
                        genotype="0/1",
                        original_representation="chr7:117199644 G>A",
                        evidence_sources=["SECRET_RAW_EVIDENCE_SOURCE"],
                    )
                ],
                eligibility=FindingEligibility.ELIGIBLE,
                reason_code=EligibilityReason.CALCULATED,
                reason="Qualifying variants were reported in both parents.",
                calculation=FindingCalculation(
                    affected_probability=0.25,
                    carrier_probability=0.5,
                    unaffected_probability=0.25,
                ),
                caveats=["SECRET_CAVEAT_TEXT"],
                missing_evidence=["Proof of phase for both variants."],
                family_context=[
                    FamilyContextItem(
                        source=FamilyContextSource.AFFECTED_RELATIVE,
                        description="SECRET_FAMILY_FREE_TEXT",
                        relationship="SECRET_RELATIONSHIP",
                    )
                ],
                consanguinity_context=["SECRET_CONSANGUINITY_CONTEXT"],
                roh_context=["SECRET_ROH_CONTEXT"],
            )
        ],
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
                evidence_sources=["SECRET_RISK_EVIDENCE_SOURCE"],
                explanation="SECRET_RISK_EXPLANATION",
                finding_id="finding-1",
            )
        ],
        shared_risk_count=1,
        unclassified_variant_count=2,
        compound_heterozygous_candidates=["SECRET_CANDIDATE"],
        consanguinity_context="SECRET_TOP_CONSANGUINITY",
        family_history_context=["SECRET_FAMILY_HISTORY_TEXT"],
        unmatched_family_history=[
            FamilyContextItem(
                source=FamilyContextSource.PREVIOUS_CHILD,
                description="SECRET_UNMATCHED_FAMILY_TEXT",
                of_parent=FamilyOfParent.PARENT1,
            )
        ],
        limitations=["Response limitation one text."],
        parsing_summaries=[
            VcfParseSummary(
                parent="parent1",
                sample_name="SECRET_SAMPLE_NAME",
                genome_build="GRCh38",
                genome_build_evidence="##reference=SECRET_BUILD_EVIDENCE",
                warnings=["SECRET_VCF_WARNING"],
            )
        ],
        annotation_summaries=[
            AnnotationSummary(
                parent="parent1",
                annotation_source="SECRET_ANNOTATION_FILE.csv",
                assembly="GRCh38",
            )
        ],
        warnings=["SECRET_TOP_WARNING"],
    )


def test_build_fact_sheet_excludes_private_or_raw_fields() -> None:
    response = _base_response()
    fact_sheet = build_fact_sheet(response)
    dumped = fact_sheet.model_dump_json()
    _, user_prompt = build_prompts(fact_sheet)

    for secret in (
        "chr7:117199644",
        "SECRET_VARIANT_ID",
        "SECRET_RAW_EVIDENCE_SOURCE",
        "SECRET_RISK_EVIDENCE_SOURCE",
        "SECRET_CAVEAT_TEXT",
        "SECRET_FAMILY_FREE_TEXT",
        "SECRET_FAMILY_HISTORY_TEXT",
        "SECRET_UNMATCHED_FAMILY_TEXT",
        "SECRET_CONSANGUINITY_CONTEXT",
        "SECRET_ROH_CONTEXT",
        "SECRET_TOP_CONSANGUINITY",
        "SECRET_SAMPLE_NAME",
        "SECRET_BUILD_EVIDENCE",
        "SECRET_VCF_WARNING",
        "SECRET_ANNOTATION_FILE.csv",
        "SECRET_TOP_WARNING",
        "SECRET_RISK_EXPLANATION",
        "SECRET_CANDIDATE",
        "SECRET_RELATIONSHIP",
    ):
        assert secret not in dumped
        assert secret not in user_prompt

    assert len(fact_sheet.findings) == 1
    fact = fact_sheet.findings[0]
    assert fact.finding_id == "finding-1"
    assert fact.gene == "CFTR"
    assert fact.condition == "Cystic fibrosis"
    assert fact.inheritance == "autosomal_recessive"
    assert fact.classifications == ["pathogenic"]
    assert fact.eligibility == "eligible"
    assert fact.reason == "Qualifying variants were reported in both parents."
    assert fact.parent1_status == "carrier"
    assert fact.parent2_status == "carrier"
    assert fact.affected_probability == 0.25
    assert fact.carrier_probability == 0.5
    assert fact.unaffected_probability == 0.25
    assert fact.missing_evidence == ["Proof of phase for both variants."]

    assert fact_sheet.limitations == ["Response limitation one text."]
    assert fact_sheet.counts["findings_total"] == 1
    assert fact_sheet.counts["calculated_findings"] == 1
    assert fact_sheet.counts["risks"] == 1
    assert fact_sheet.counts["unclassified_variants"] == 2
    assert fact_sheet.counts["compound_heterozygous_candidate_pairs"] == 1
    assert fact_sheet.counts["warnings"] == 1

    assert {"0.25", "25", "25%"} <= fact_sheet.allowed_numbers
    assert {"0.5", "50", "50%"} <= fact_sheet.allowed_numbers
    assert "1" in fact_sheet.allowed_numbers
    assert "CFTR" in fact_sheet.allowed_terms
    assert "pathogenic" in fact_sheet.allowed_terms


def test_build_fact_sheet_includes_every_probability_form() -> None:
    response = OffspringRiskAssessmentResponse(
        status="completed",
        findings=[
            RiskFinding(
                finding_id="f-prob",
                finding_type=FindingType.PARENT_ONLY,
                gene="HBB",
                condition="Beta thalassemia",
                inheritance="autosomal_recessive",
                eligibility=FindingEligibility.ELIGIBLE,
                reason_code=EligibilityReason.CALCULATED,
                reason="Calculated.",
                calculation=FindingCalculation(
                    affected_probability=0.125,
                    carrier_probability=0.00001,
                    unaffected_probability=1.0,
                ),
            )
        ],
    )
    fact_sheet = build_fact_sheet(response)
    allowed = fact_sheet.allowed_numbers
    for expected in (
        "0.125",
        "12.5",
        "12.5%",
        "0.00001",
        "0.001",
        "0.001%",
        "<0.01%",
        "1.0",
        "1",
        "100",
        "100%",
    ):
        assert expected in allowed


def test_build_prompts_contains_system_prompt_and_json_fact_sheet() -> None:
    fact_sheet = build_fact_sheet(_base_response())
    system_prompt, user_prompt = build_prompts(fact_sheet)
    assert system_prompt == SYSTEM_PROMPT
    assert "ONLY" in system_prompt
    assert "clinical geneticist" in system_prompt
    parsed = json.loads(user_prompt)
    assert parsed["findings"][0]["gene"] == "CFTR"
    assert parsed["counts"]["calculated_findings"] == 1
    assert parsed["allowed_numbers"] == sorted(
        fact_sheet.allowed_numbers
    )
    assert parsed["allowed_terms"] == sorted(fact_sheet.allowed_terms)


def test_explain_valid_provider_text_returns_llm_validated() -> None:
    response = _base_response()
    provider = _FakeProvider(
        "An affected probability of 25% (0.25 or 1/4) is reported for CFTR, "
        "with a pathogenic classification. This applies separately to each "
        "pregnancy and a clinical geneticist should review the assessment."
    )
    result = explain(response, provider, True)
    assert result.method == "llm"
    assert result.validated is True
    assert result.problems == []
    assert result.provider_error is None
    assert result.text == provider.output
    assert len(provider.calls) == 1
    system_prompt, user_prompt = provider.calls[0]
    assert system_prompt == SYSTEM_PROMPT
    assert json.loads(user_prompt)["findings"][0]["gene"] == "CFTR"


@pytest.mark.parametrize(
    ("bad_text", "expected_problem"),
    [
        ("There is a 73% chance.", "73%"),
        ("FAKE1 is relevant here.", "FAKE1"),
        ("The child will be affected.", "will be affected"),
        ("", "empty"),
        ("alpha " * 700, "4000-character"),
    ],
)
def test_explain_invalid_provider_text_falls_back_with_problem(
    bad_text: str,
    expected_problem: str,
) -> None:
    response = _base_response()
    provider = _FakeProvider(bad_text)
    result = explain(response, provider, True)
    fact_sheet = build_fact_sheet(response)
    assert result.method == "template"
    assert result.text == template_explanation(fact_sheet)
    assert result.validated is True
    assert result.provider_error is None
    assert any(
        expected_problem in problem for problem in result.problems
    )
    assert any(
        "failed validation" in problem for problem in result.problems
    )
    assert (
        validate_explanation(result.text, fact_sheet).ok is True
    )


def test_explain_provider_failure_returns_safe_template() -> None:
    response = _base_response()
    provider = _FakeProvider(
        error=RuntimeError("SECRET_PROVIDER_TOKEN_123 traceback")
    )
    result = explain(response, provider, True)
    assert result.method == "template"
    assert result.text == template_explanation(
        build_fact_sheet(response)
    )
    assert result.validated is True
    assert result.problems == []
    assert result.provider_error == (
        "LLM provider failed; deterministic template used."
    )
    assert "SECRET_PROVIDER_TOKEN_123" not in result.model_dump_json()
    assert "traceback" not in result.model_dump_json().lower()
    assert len(provider.calls) == 1


def test_explain_non_string_provider_output_falls_back() -> None:
    response = _base_response()
    provider = _FakeProvider(output=None)
    result = explain(response, provider, True)
    assert result.method == "template"
    assert "Explanation must be text." in result.problems


def test_explain_disabled_does_not_call_provider() -> None:
    response = _base_response()
    provider = _FakeProvider("CFTR should not be used.")
    result = explain(response, provider, False)
    assert result.method == "template"
    assert result.validated is True
    assert result.provider_error is None
    assert result.text == template_explanation(
        build_fact_sheet(response)
    )
    assert any(
        "disabled" in problem.lower() for problem in result.problems
    )
    assert provider.calls == []


def test_null_provider_raises_safe_message() -> None:
    with pytest.raises(RuntimeError, match="not configured"):
        NullProvider().generate("system", "user")


def test_validate_explanation_number_normalization_and_fractions() -> None:
    fact_sheet = build_fact_sheet(_base_response())
    for text in (
        "The probability is 25%.",
        "The probability is 25 %.",
        "The probability is 0.25.",
        "The probability is 0.250.",
        "The probability is 1/4.",
        "The probability is 2/8.",
    ):
        assert validate_explanation(text, fact_sheet).ok is True, text

    for text in (
        "The probability is 24.9%.",
        "The probability is 0.26.",
        "The probability is 1/3.",
        "The probability is 26.",
    ):
        result = validate_explanation(text, fact_sheet)
        assert result.ok is False
        assert result.problems


def test_validate_explanation_stoplist_and_case_handling() -> None:
    assert GENE_STOPLIST >= {"DNA", "VCF", "AR", "AD", "PGT"}
    fact_sheet = build_fact_sheet(_base_response())
    stoplisted = validate_explanation(
        "DNA, VCF, AR, AD, and PGT are abbreviations used in the assessment.",
        fact_sheet,
    )
    assert stoplisted.ok is True

    lower_gene = validate_explanation(
        "The cftr gene is discussed in lowercase.", fact_sheet
    )
    assert lower_gene.ok is True

    allowed_gene = validate_explanation(
        "CFTR and the PATHOGENIC classification are reported.",
        fact_sheet,
    )
    assert allowed_gene.ok is True

    invented = validate_explanation(
        "BRCA1 is mentioned but not in the facts.", fact_sheet
    )
    assert invented.ok is False
    assert any("BRCA1" in problem for problem in invented.problems)

    mixed_case_banned = validate_explanation(
        "This is GuArAnTeE of a good outcome.", fact_sheet
    )
    assert mixed_case_banned.ok is False
    assert any("guarantee" in problem for problem in mixed_case_banned.problems)

    for phrase in (
        "you will have",
        "will be affected",
        "diagnosed with",
        "diagnosis of",
        "guarantee",
        "no risk",
        "zero risk",
        "safe to",
        "should terminate",
        "must",
        "definitely",
        "cured",
    ):
        assert phrase in BANNED_PHRASES
        result = validate_explanation(
            f"The statement says {phrase} here.",
            fact_sheet,
        )
        assert result.ok is False


def test_template_explanation_is_deterministic_and_valid() -> None:
    response = _full_response()
    fact_sheet = build_fact_sheet(response)
    first = template_explanation(fact_sheet)
    second = template_explanation(fact_sheet)
    assert first == second
    validation = validate_explanation(first, fact_sheet)
    assert validation == ValidationResult(ok=True, problems=[])
    assert CLOSING_SENTENCE in first
    assert "clinical geneticist" in first
    assert "each pregnancy" in first
    assert "CFTR" in first
    assert "25%" in first
    assert "Both parents carry a qualifying pathogenic variant." in first
    assert "Other parent status unknown reason text." in first
    assert "Uncertain classification reason text." in first
    assert "not calculated" in first


def test_template_explanation_validates_for_minimal_and_edge_responses() -> None:
    responses = [
        OffspringRiskAssessmentResponse(status="completed"),
        _base_response(),
        OffspringRiskAssessmentResponse(
            status="completed",
            findings=[
                RiskFinding(
                    finding_id="f-edge",
                    finding_type=FindingType.PARENT_ONLY,
                    gene="HBB",
                    condition="Beta thalassemia",
                    inheritance="autosomal_recessive",
                    eligibility=FindingEligibility.ELIGIBLE,
                    reason_code=EligibilityReason.CALCULATED,
                    reason=(
                        "The risk engine could not calculate offspring "
                        "probabilities for the resolved inheritance model."
                    ),
                    calculation=FindingCalculation(
                        affected_probability=0.00001,
                        carrier_probability=0.3333,
                        unaffected_probability=1.0,
                    ),
                    missing_evidence=[
                        "transcript/MANE-consistent annotation not verified"
                    ],
                ),
                RiskFinding(
                    finding_id="f-mane",
                    finding_type=FindingType.PARENT_ONLY,
                    gene="HBB",
                    condition="Beta thalassemia",
                    inheritance="autosomal_recessive",
                    eligibility=FindingEligibility.NOT_CALCULABLE,
                    reason_code=EligibilityReason.OTHER_PARENT_STATUS_UNKNOWN,
                    reason="The other parent's status is not established.",
                    missing_evidence=["explicit negative result"],
                ),
            ],
            limitations=[
                "De novo variants, incomplete penetrance and VCF coverage are "
                "not modeled."
            ],
        ),
    ]
    for response in responses:
        fact_sheet = build_fact_sheet(response)
        text = template_explanation(fact_sheet)
        result = validate_explanation(text, fact_sheet)
        assert result.ok is True, result.problems
        assert "clinical geneticist" in text


def test_explain_does_not_mutate_response_or_probabilities() -> None:
    response = _full_response()
    before = response.model_dump()
    provider = _FakeProvider(
        "The assessment describes CFTR with an affected probability of 25%."
    )
    result = explain(response, provider, True)
    assert result.method == "llm"
    assert response.model_dump() == before
    assert response.risks[0].affected_probability == 0.25
    assert response.findings[0].calculation is not None
    assert (
        response.findings[0].calculation.affected_probability == 0.25
    )


def test_provider_registry_and_enabled_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert isinstance(
        explanation_module.get_llm_provider(), NullProvider
    )
    assert is_llm_enabled() is False
    provider = _FakeProvider()
    set_llm_provider(provider)
    assert explanation_module.get_llm_provider() is provider
    assert is_llm_enabled() is False
    monkeypatch.setenv("GENEGUARD_LLM_ENABLED", "1")
    assert is_llm_enabled() is True
    set_llm_provider(None)
    assert isinstance(
        explanation_module.get_llm_provider(), NullProvider
    )
    assert is_llm_enabled() is False

def test_template_explanation_deduplicates_uncertain_variants_and_formats_ids() -> None:
    variant_id = "13:20189344:g:t"

    def uncertain_finding(
        finding_id: str,
        parent: str,
    ) -> RiskFinding:
        variant = FindingVariant(
            variant_id=variant_id,
            gene="GENE_X",
            variant_name="secret-uncertain-name",
            classification=VariantClassification.VUS,
            zygosity=Zygosity.HETEROZYGOUS,
            condition="Example condition",
            inheritance="autosomal_recessive",
        )
        return RiskFinding(
            finding_id=finding_id,
            finding_type=FindingType.UNCERTAIN_VARIANT,
            gene="GENE_X",
            condition="Example condition",
            inheritance="autosomal_recessive",
            parent1_variants=[variant] if parent == "parent1" else [],
            parent2_variants=[variant] if parent == "parent2" else [],
            eligibility=FindingEligibility.EXCLUDED,
            reason_code=EligibilityReason.UNCERTAIN_CLASSIFICATION,
            reason="Uncertain classification reason text.",
        )

    response = OffspringRiskAssessmentResponse(
        status="completed",
        findings=[
            uncertain_finding(
                "vus-parent1",
                "parent1",
            ),
            uncertain_finding(
                "vus-parent2",
                "parent2",
            ),
        ],
        uncertain_variant_count=2,
    )
    fact_sheet = build_fact_sheet(response)
    text = template_explanation(fact_sheet)

    assert text.count("13:20189344 G>T") == 1
    assert "13:20189344:g:t" not in text
    assert (
        "GENE_X (Example condition) variant 13:20189344 G>T "
        "(both parents) was not "
        "included in calculated results (excluded): "
        "Uncertain classification reason text."
    ) in text
    assert text.count("was not included in calculated results") == 1
    assert "parent1" not in text.lower()
    assert "parent2" not in text.lower()
    assert CLOSING_SENTENCE in text

    validation = validate_explanation(text, fact_sheet)
    assert validation == ValidationResult(ok=True, problems=[])

    dumped = fact_sheet.model_dump_json()
    _, user_prompt = build_prompts(fact_sheet)
    assert "13:20189344" not in dumped
    assert "13:20189344" not in user_prompt
    assert "secret-uncertain-name" not in dumped
    assert "secret-uncertain-name" not in user_prompt
    assert "GENE_X variant" not in dumped
    assert "GENE_X variant" not in user_prompt
    # Validation remains closed to terms absent from the response facts.
    invented = validate_explanation(
        "FAKE_GENE is discussed in this explanation.",
        fact_sheet,
    )
    assert invented.ok is False


def test_template_explanation_humanizes_enum_tokens() -> None:
    response = _base_response()
    fact_sheet = build_fact_sheet(response)
    text = template_explanation(fact_sheet)
    assert "under autosomal recessive inheritance" in text
    assert "reported classification: pathogenic" in text.lower()
    assert "autosomal_recessive" not in text
    assert validate_explanation(text, fact_sheet).ok is True
