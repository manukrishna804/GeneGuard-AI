from __future__ import annotations

import re
from typing import Any

import pytest

from app.modules.consanguinity.family_context import link_family_history
from app.modules.consanguinity.schemas import (
    EligibilityReason,
    FamilyContextMatchBasis,
    FamilyContextSource,
    FamilyHistoryEntry,
    FamilyOfParent,
    FamilySide,
    FindingEligibility,
    FindingType,
    HealthStatus,
    ParentSex,
    PreviousChildHistory,
    PreviousChildOutcome,
    PreviousChildStatus,
    RiskFinding,
)


def _finding(
    *,
    finding_id: str = "shared_variant:CFTR:7:1:G:A",
    finding_type: FindingType = FindingType.SHARED_VARIANT,
    gene: str | None = "CFTR",
    condition: str | None = "Cystic fibrosis",
    inheritance: str | None = "autosomal_recessive",
    eligibility: FindingEligibility = FindingEligibility.ELIGIBLE,
) -> RiskFinding:
    return RiskFinding(
        finding_id=finding_id,
        finding_type=finding_type,
        gene=gene,
        condition=condition,
        inheritance=inheritance,
        eligibility=eligibility,
        reason_code=EligibilityReason.CALCULATED,
        reason="Calculated.",
    )


def _entry(**overrides: Any) -> FamilyHistoryEntry:
    values: dict[str, Any] = {
        "relationship": "sibling",
        "health_status": HealthStatus.AFFECTED,
        "condition": "Cystic fibrosis",
        "gene": "CFTR",
    }
    values.update(overrides)
    return FamilyHistoryEntry(**values)


def _child(**overrides: Any) -> PreviousChildHistory:
    values: dict[str, Any] = {
        "status": PreviousChildStatus.AFFECTED,
        "condition": "Cystic fibrosis",
        "gene": "CFTR",
        "genetically_confirmed": True,
    }
    values.update(overrides)
    return PreviousChildHistory(**values)


def test_link_gene_condition_and_gene_plus_condition_match_basis() -> None:
    finding = _finding()

    gene_only = _entry(
        condition="Different condition",
        gene=" cftr ",
    )
    condition_only = _entry(
        relationship="mother",
        condition="  cystic   FIBROSIS ",
        gene=None,
    )
    both = _entry(
        relationship="child",
        condition="CYSTIC FIBROSIS",
        gene="Cftr",
    )
    result = link_family_history(
        [finding],
        [gene_only, condition_only, both],
    )

    updated = result.findings_updated[0]
    assert updated.family_history_supports is True
    assert result.unmatched == []
    assert not any(
        "no corresponding genetic finding" in warning
        for warning in result.warnings
    )
    bases = {item.match_basis for item in updated.family_context}
    assert bases == {
        FamilyContextMatchBasis.CONDITION,
        FamilyContextMatchBasis.GENE,
        FamilyContextMatchBasis.GENE_AND_CONDITION,
    }
    assert all(
        item.source == FamilyContextSource.AFFECTED_RELATIVE
        for item in updated.family_context
    )
    condition_item = next(
        item
        for item in updated.family_context
        if item.match_basis == FamilyContextMatchBasis.CONDITION
    )
    gene_item = next(
        item
        for item in updated.family_context
        if item.match_basis == FamilyContextMatchBasis.GENE
    )
    assert condition_item.condition == "cystic   FIBROSIS"
    assert gene_item.gene == "CFTR"


def test_link_condition_exact_string_only_no_fuzzy_or_synonym_match() -> None:
    finding = _finding(
        gene="HBB",
        condition="Beta-thalassemia major",
    )
    history = [
        _entry(
            relationship="sibling",
            gene=None,
            condition="Beta thalassemia",
        )
    ]
    result = link_family_history([finding], history)

    updated = result.findings_updated[0]
    assert updated.family_context == []
    assert updated.family_history_supports is False
    assert len(updated.family_context) == 0
    assert len(result.unmatched) == 1
    assert result.unmatched[0].match_basis is None
    assert any(
        "Beta thalassemia" in warning
        and "no corresponding genetic finding" in warning
        for warning in result.warnings
    )


def test_link_unmatched_warns_once_per_distinct_condition_or_gene() -> None:
    finding = _finding()
    history = [
        _entry(condition="Condition A", gene=None),
        _entry(condition="condition a", gene=None),
        _entry(condition="Condition B", gene=None),
        _entry(relationship="cousin", condition=None, gene=None),
    ]
    result = link_family_history([finding], history)

    updated = result.findings_updated[0]
    assert updated.family_context == []
    assert updated.family_history_supports is False
    assert len(result.unmatched) == 4
    missing_warnings = [
        warning
        for warning in result.warnings
        if "no corresponding genetic finding" in warning
    ]
    assert len(missing_warnings) == 2
    assert any(
        "neither a gene nor a condition" in warning
        for warning in result.warnings
    )
    assert all(
        "A missing or negative genetic finding does not exclude a "
        "familial condition" in warning
        for warning in missing_warnings
    )


def test_link_unmatched_to_gene_only_uses_gene_label() -> None:
    finding = _finding()
    result = link_family_history(
        [finding],
        [_entry(condition=None, gene="HBB")],
    )
    assert result.findings_updated[0].family_history_supports is False
    assert any(
        "Family history reports HBB but no corresponding genetic finding"
        in warning
        for warning in result.warnings
    )


def test_link_does_not_mutate_inputs_and_is_order_independent() -> None:
    findings = [
        _finding(),
        _finding(
            finding_id="shared_variant:HBB:11:1:A:G",
            gene="HBB",
            condition="Sickle cell disease",
        ),
        _finding(
            finding_id="unassigned_variant:NA:7:2:G:A",
            finding_type=FindingType.UNASSIGNED_VARIANT,
            gene=None,
            condition="Cystic fibrosis",
        ),
    ]
    history = [
        _entry(relationship="sibling", side=FamilySide.MATERNAL),
        _entry(
            relationship="mother",
            health_status=HealthStatus.AFFECTED,
            condition="Sickle cell disease",
            gene="HBB",
            side=FamilySide.PATERNAL,
        ),
        _entry(condition="Unmatched condition", gene=None),
        _entry(condition="Sickle cell disease", gene="HBB"),
    ]
    children = [
        _child(status=PreviousChildStatus.UNAFFECTED, outcome=(
            PreviousChildOutcome.LIVE_BIRTH
        )),
        _child(
            status=PreviousChildStatus.AFFECTED,
            outcome=PreviousChildOutcome.STILLBIRTH,
            condition="Unmatched child condition",
            gene=None,
        ),
    ]
    findings_before = [item.model_dump() for item in findings]
    history_before = [item.model_dump() for item in history]
    children_before = [item.model_dump() for item in children]

    first = link_family_history(findings, history, children)
    second = link_family_history(
        findings,
        list(reversed(history)),
        list(reversed(children)),
    )

    assert [item.model_dump() for item in findings] == findings_before
    assert [item.model_dump() for item in history] == history_before
    assert [item.model_dump() for item in children] == children_before
    assert first.findings_updated == second.findings_updated
    assert first.unmatched == second.unmatched
    assert first.warnings == second.warnings

    excluded = first.findings_updated[2]
    assert excluded.family_context == []
    assert excluded.family_history_supports is False


def test_link_no_history_leaves_supports_none_and_no_warnings() -> None:
    finding = _finding()
    result = link_family_history([finding], [], [])
    updated = result.findings_updated[0]
    assert updated.family_history_supports is None
    assert updated.family_context == []
    assert result.unmatched == []
    assert result.warnings == []


def test_link_pattern_hints_present_when_rules_match() -> None:
    ar_finding = _finding()
    ad_finding = _finding(
        finding_id="shared_variant:BRCA1:17:1:A:G",
        gene="BRCA1",
        condition="Hereditary breast cancer",
        inheritance="autosomal_dominant",
    )
    x_finding = _finding(
        finding_id="shared_variant:DMD:X:1:A:G",
        gene="DMD",
        condition="Duchenne muscular dystrophy",
        inheritance="X-linked recessive",
    )
    history = [
        _entry(
            relationship="sibling",
            health_status=HealthStatus.AFFECTED,
            condition="Cystic fibrosis",
            gene="CFTR",
            side=FamilySide.MATERNAL,
        ),
        _entry(
            relationship="maternal_grandparent",
            health_status=HealthStatus.AFFECTED,
            condition="Hereditary breast cancer",
            gene="BRCA1",
            side=FamilySide.MATERNAL,
        ),
        _entry(
            relationship="sibling",
            health_status=HealthStatus.AFFECTED,
            condition="Hereditary breast cancer",
            gene="BRCA1",
            side=FamilySide.PATERNAL,
        ),
        _entry(
            relationship="maternal_grandparent",
            health_status=HealthStatus.AFFECTED,
            sex=ParentSex.MALE,
            condition="Duchenne muscular dystrophy",
            gene="DMD",
            side=FamilySide.MATERNAL,
        ),
    ]
    result = link_family_history(
        [ar_finding, ad_finding, x_finding],
        history,
    )
    warnings = "\n".join(result.warnings)
    assert "consistent with recessive inheritance" in warnings
    assert "consistent with dominant inheritance" in warnings
    assert "consistent with X-linked inheritance" in warnings
    assert "All reported affected relatives for Cystic fibrosis (gene CFTR) are on the maternal side" in warnings
    assert "Consistency note" in warnings


def test_link_pattern_hints_single_side_by_of_parent() -> None:
    result = link_family_history(
        [_finding()],
        [
            _entry(
                side=FamilySide.UNSPECIFIED,
                of_parent=FamilyOfParent.PARENT2,
            )
        ],
    )
    assert any(
        "parent2's family side" in warning
        for warning in result.warnings
    )


def test_link_pattern_hints_absent_when_rules_do_not_hold() -> None:
    ar_finding = _finding()
    ad_finding = _finding(
        finding_id="shared_variant:BRCA1:17:1:A:G",
        gene="BRCA1",
        condition="Hereditary breast cancer",
        inheritance="autosomal_dominant",
    )
    x_finding = _finding(
        finding_id="shared_variant:DMD:X:1:A:G",
        gene="DMD",
        condition="Duchenne muscular dystrophy",
        inheritance="X-linked recessive",
    )
    history = [
        _entry(
            relationship="child",
            condition="Cystic fibrosis",
            gene="CFTR",
            side=FamilySide.UNSPECIFIED,
        ),
        _entry(
            relationship="sibling",
            condition="Hereditary breast cancer",
            gene="BRCA1",
            side=FamilySide.MATERNAL,
        ),
        _entry(
            relationship="cousin",
            condition="Hereditary breast cancer",
            gene="BRCA1",
            side=FamilySide.PATERNAL,
        ),
        _entry(
            relationship="maternal_grandparent",
            sex=ParentSex.FEMALE,
            condition="Duchenne muscular dystrophy",
            gene="DMD",
            side=FamilySide.UNSPECIFIED,
        ),
    ]
    result = link_family_history(
        [ar_finding, ad_finding, x_finding],
        history,
    )
    warnings = "\n".join(result.warnings)
    assert "consistent with recessive inheritance" not in warnings
    assert "consistent with dominant inheritance" not in warnings
    assert "consistent with X-linked inheritance" not in warnings
    assert "All reported affected relatives" not in warnings


def test_link_hints_and_context_never_change_eligibility_or_calculation() -> None:
    finding = _finding()
    result = link_family_history(
        [finding],
        [_entry(relationship="sibling", side=FamilySide.MATERNAL)],
    )
    updated = result.findings_updated[0]
    for field in (
        "finding_id",
        "finding_type",
        "gene",
        "condition",
        "inheritance",
        "inheritance_source",
        "parent1_status",
        "parent2_status",
        "eligibility",
        "reason_code",
        "reason",
        "calculation",
        "caveats",
        "missing_evidence",
    ):
        assert getattr(updated, field) == getattr(finding, field)


def test_link_previous_children_descriptions_are_neutral_and_non_numeric() -> None:
    finding = _finding()
    history = [
        _entry(
            relationship="sibling",
            side=FamilySide.MATERNAL,
            of_parent=FamilyOfParent.PARENT1,
            genetically_confirmed=False,
            variant="c.1521_1523del",
        )
    ]
    children = [
        _child(
            status=PreviousChildStatus.AFFECTED,
            outcome=PreviousChildOutcome.LIVE_BIRTH,
        ),
        _child(
            status=PreviousChildStatus.UNAFFECTED,
            outcome=PreviousChildOutcome.MISCARRIAGE,
        ),
        _child(
            status=PreviousChildStatus.CARRIER,
            outcome=PreviousChildOutcome.UNKNOWN,
        ),
        _child(
            status=PreviousChildStatus.UNKNOWN,
            outcome=PreviousChildOutcome.STILLBIRTH,
        ),
    ]
    result = link_family_history([finding], history, children)
    updated = result.findings_updated[0]
    assert updated.family_history_supports is True
    assert len(updated.family_context) == 5

    descriptions = [item.description for item in updated.family_context]
    relative_description = next(
        description
        for description in descriptions
        if "maternal-side sibling" in description
    )
    assert "parent1's family" in relative_description
    assert "not genetically confirmed" in relative_description

    affected_child = next(
        description
        for description in descriptions
        if "A previous child (affected, live birth)" in description
    )
    assert "with Cystic fibrosis" in affected_child
    assert "genetically confirmed" in affected_child
    assert "Obligate-carrier inference" in affected_child
    assert "Bayesian use" in affected_child

    unaffected_child = next(
        description
        for description in descriptions
        if "A previous child (unaffected, miscarriage)" in description
    )
    assert "does not exclude carrier status" in unaffected_child

    carrier_child = next(
        description
        for description in descriptions
        if "A previous child (carrier)" in description
    )
    assert "context only" in carrier_child

    unknown_child = next(
        description
        for description in descriptions
        if "A previous child (unknown, stillbirth)" in description
    )
    assert "affected status is unknown" in unknown_child
    assert "context only" in unknown_child

    numeric_pattern = re.compile(
        r"\d+\s*%|probability|risk of",
        re.IGNORECASE,
    )
    for description in descriptions:
        assert not numeric_pattern.search(description), description

    sources = {item.source for item in updated.family_context}
    assert sources == {
        FamilyContextSource.AFFECTED_RELATIVE,
        FamilyContextSource.PREVIOUS_CHILD,
    }
    assert any(
        item.source == FamilyContextSource.PREVIOUS_CHILD
        and item.relationship == "previous_child"
        for item in updated.family_context
    )


def test_link_legacy_previous_child_affected_flag_is_recognized() -> None:
    finding = _finding()
    result = link_family_history(
        [finding],
        [],
        [PreviousChildHistory(affected=True, condition="Cystic fibrosis")],
    )
    updated = result.findings_updated[0]
    assert updated.family_history_supports is True
    assert updated.family_context
    assert "affected" in updated.family_context[0].description
    assert "Obligate-carrier inference" in updated.family_context[0].description
    assert any(
        "consistent with recessive inheritance" in warning
        for warning in result.warnings
    )


def test_link_unmatched_previous_child_neutral_and_no_inference_note() -> None:
    finding = _finding()
    result = link_family_history(
        [finding],
        [],
        [
            _child(
                status=PreviousChildStatus.AFFECTED,
                condition="Different condition",
                gene=None,
            )
        ],
    )
    updated = result.findings_updated[0]
    assert updated.family_context == []
    assert updated.family_history_supports is False
    assert len(result.unmatched) == 1
    assert "Obligate-carrier inference" not in (
        result.unmatched[0].description
    )
    assert any(
        "Different condition" in warning
        for warning in result.warnings
    )
