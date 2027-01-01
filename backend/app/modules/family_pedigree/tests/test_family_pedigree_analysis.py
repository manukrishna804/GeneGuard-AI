from __future__ import annotations

import pytest

from app.modules.family_pedigree.analysis import (
    LIMITATION_NOTE,
    PATTERN_KEYS,
    analyze_autosomal_dominant,
    analyze_autosomal_recessive,
    analyze_inheritance,
    analyze_x_linked_dominant,
    analyze_x_linked_recessive,
)


def _m(
    member_id: int,
    sex: str = "unknown",
    status: str = "unknown",
    mother: int | None = None,
    father: int | None = None,
) -> dict:
    return {
        "id": member_id,
        "sex": sex,
        "affected_status": status,
        "mother_id": mother,
        "father_id": father,
    }


def _assert_result(analysis: dict, expected: str) -> None:
    assert analysis["result"] == expected


def test_autosomal_dominant_possible() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(2, "male", "affected"),
        _m(3, "unknown", "affected", mother=1, father=2),
    ]
    result = analyze_autosomal_dominant(members)
    _assert_result(result, "possible")
    assert len(result["supporting_observations"]) == 1
    assert result["opposing_observations"] == []
    assert result["supporting_observations"][0]["member_ids"] == [3, 2]


def test_autosomal_dominant_unlikely() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(2, "male", "unaffected"),
        _m(3, "unknown", "affected", mother=1, father=2),
    ]
    result = analyze_autosomal_dominant(members)
    _assert_result(result, "unlikely")
    assert result["supporting_observations"] == []
    assert len(result["opposing_observations"]) == 1
    assert result["opposing_observations"][0]["member_ids"] == [3, 1, 2]


def test_autosomal_dominant_insufficient_information() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(3, "unknown", "affected", mother=1),
    ]
    result = analyze_autosomal_dominant(members)
    _assert_result(result, "insufficient_information")
    assert result["supporting_observations"] == []
    assert result["opposing_observations"] == []


def test_autosomal_recessive_possible() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(2, "male", "unaffected"),
        _m(3, "unknown", "affected", mother=1, father=2),
    ]
    result = analyze_autosomal_recessive(members)
    _assert_result(result, "possible")
    assert len(result["supporting_observations"]) == 1
    assert result["opposing_observations"] == []


def test_autosomal_recessive_unlikely() -> None:
    members = [
        _m(1, "female", "affected"),
        _m(2, "male", "affected"),
        _m(3, "unknown", "unaffected", mother=1, father=2),
    ]
    result = analyze_autosomal_recessive(members)
    _assert_result(result, "unlikely")
    assert result["supporting_observations"] == []
    assert len(result["opposing_observations"]) == 1


def test_autosomal_recessive_insufficient_information() -> None:
    members = [
        _m(1, "female", "affected"),
        _m(2, "male", "unaffected"),
        _m(3, "unknown", "affected", mother=1, father=2),
    ]
    result = analyze_autosomal_recessive(members)
    _assert_result(result, "insufficient_information")
    assert result["supporting_observations"] == []
    assert result["opposing_observations"] == []


def test_x_linked_recessive_possible() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(2, "male", "unaffected"),
        _m(3, "male", "affected", mother=1, father=2),
    ]
    result = analyze_x_linked_recessive(members)
    _assert_result(result, "possible")
    assert len(result["supporting_observations"]) == 1
    assert result["opposing_observations"] == []


def test_x_linked_recessive_unlikely() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(2, "male", "unaffected"),
        _m(3, "female", "affected", mother=1, father=2),
    ]
    result = analyze_x_linked_recessive(members)
    _assert_result(result, "unlikely")
    assert result["supporting_observations"] == []
    assert len(result["opposing_observations"]) == 1


def test_x_linked_recessive_insufficient_information() -> None:
    members = [
        _m(1, "female", "unknown"),
        _m(2, "male", "unaffected"),
        _m(3, "male", "affected", mother=1, father=2),
    ]
    result = analyze_x_linked_recessive(members)
    _assert_result(result, "insufficient_information")
    assert result["supporting_observations"] == []
    assert result["opposing_observations"] == []


def test_x_linked_dominant_possible() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(2, "male", "affected"),
        _m(3, "female", "affected", mother=1, father=2),
    ]
    result = analyze_x_linked_dominant(members)
    _assert_result(result, "possible")
    assert len(result["supporting_observations"]) == 1
    assert result["opposing_observations"] == []


def test_x_linked_dominant_unlikely() -> None:
    members = [
        _m(1, "female", "affected"),
        _m(2, "male", "affected"),
        _m(3, "female", "unaffected", mother=1, father=2),
    ]
    result = analyze_x_linked_dominant(members)
    _assert_result(result, "unlikely")
    assert result["supporting_observations"] == []
    assert len(result["opposing_observations"]) == 1


def test_x_linked_dominant_affected_daughter_both_parents_unaffected_unlikely() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(2, "male", "unaffected"),
        _m(3, "female", "affected", mother=1, father=2),
    ]
    result = analyze_x_linked_dominant(members)
    _assert_result(result, "unlikely")
    assert result["supporting_observations"] == []
    assert result["opposing_observations"] == [
        {
            "rule": "Affected daughter, both parents unaffected",
            "member_ids": [3, 1, 2],
        }
    ]


@pytest.mark.parametrize(
    ("mother_status", "father_status"),
    [("unknown", "unaffected"), ("unaffected", "unknown")],
)
def test_x_linked_dominant_both_parents_unaffected_requires_known_statuses(
    mother_status: str,
    father_status: str,
) -> None:
    members = [
        _m(1, "female", mother_status),
        _m(2, "male", father_status),
        _m(3, "female", "affected", mother=1, father=2),
    ]
    result = analyze_x_linked_dominant(members)
    _assert_result(result, "insufficient_information")
    assert result["supporting_observations"] == []
    assert result["opposing_observations"] == []


def test_x_linked_dominant_insufficient_information() -> None:
    members = [
        _m(1, "female", "unknown"),
        _m(3, "female", "affected", mother=1),
    ]
    result = analyze_x_linked_dominant(members)
    _assert_result(result, "insufficient_information")
    assert result["supporting_observations"] == []
    assert result["opposing_observations"] == []


def test_against_observation_overrides_support() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(2, "male", "affected"),
        _m(3, "unknown", "affected", mother=1, father=2),
        _m(4, "female", "unaffected"),
        _m(5, "male", "unaffected"),
        _m(6, "unknown", "affected", mother=4, father=5),
    ]
    result = analyze_autosomal_dominant(members)
    _assert_result(result, "unlikely")
    assert len(result["supporting_observations"]) == 1
    assert len(result["opposing_observations"]) == 1


def test_unknown_status_never_counts_for_dominant_rules() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(2, "male", "unknown"),
        _m(3, "unknown", "affected", mother=1, father=2),
    ]
    result = analyze_autosomal_dominant(members)
    _assert_result(result, "insufficient_information")
    assert result["supporting_observations"] == []
    assert result["opposing_observations"] == []


def test_unknown_status_never_counts_for_recessive_rules() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(2, "male", "unknown"),
        _m(3, "unknown", "affected", mother=1, father=2),
    ]
    result = analyze_autosomal_recessive(members)
    _assert_result(result, "insufficient_information")
    assert result["supporting_observations"] == []
    assert result["opposing_observations"] == []


def test_unknown_child_sex_never_counts_for_x_linked_recessive() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(2, "male", "unaffected"),
        _m(3, "unknown", "affected", mother=1, father=2),
    ]
    result = analyze_x_linked_recessive(members)
    _assert_result(result, "insufficient_information")
    assert result["supporting_observations"] == []
    assert result["opposing_observations"] == []


def test_unknown_parent_sex_never_counts_for_x_linked_recessive() -> None:
    members = [
        _m(1, "unknown", "affected"),
        _m(3, "male", "affected", mother=1),
    ]
    result = analyze_x_linked_recessive(members)
    _assert_result(result, "insufficient_information")
    assert result["supporting_observations"] == []
    assert result["opposing_observations"] == []


def test_unknown_status_never_counts_for_x_linked_dominant() -> None:
    members = [
        _m(2, "male", "affected"),
        _m(3, "female", "unknown", father=2),
    ]
    result = analyze_x_linked_dominant(members)
    _assert_result(result, "insufficient_information")
    assert result["supporting_observations"] == []
    assert result["opposing_observations"] == []


def test_unknown_child_sex_never_counts_for_x_linked_dominant() -> None:
    members = [
        _m(1, "female", "unaffected"),
        _m(2, "male", "affected"),
        _m(3, "unknown", "affected", mother=1, father=2),
    ]
    result = analyze_x_linked_dominant(members)
    _assert_result(result, "insufficient_information")
    assert result["supporting_observations"] == []
    assert result["opposing_observations"] == []


def test_empty_pedigree_returns_all_patterns_insufficient() -> None:
    result = analyze_inheritance([])
    assert tuple(result.keys()) == PATTERN_KEYS
    for pattern in PATTERN_KEYS:
        assert result[pattern] == {
            "result": "insufficient_information",
            "supporting_observations": [],
            "opposing_observations": [],
        }


def test_limitation_note_and_no_names_in_observations() -> None:
    assert "not a diagnosis" in LIMITATION_NOTE
    assert "reduced penetrance" in LIMITATION_NOTE
    members = [
        {"id": 1, "name": "Test Mother", "sex": "female",
         "affected_status": "unaffected", "mother_id": None, "father_id": None},
        {"id": 2, "name": "Test Father", "sex": "male",
         "affected_status": "affected", "mother_id": None, "father_id": None},
        {"id": 3, "name": "Test Child", "sex": "unknown",
         "affected_status": "affected", "mother_id": 1, "father_id": 2},
    ]
    result = analyze_inheritance(members)
    for pattern in result.values():
        for observation in (
            pattern["supporting_observations"]
            + pattern["opposing_observations"]
        ):
            assert set(observation.keys()) == {"rule", "member_ids"}
            assert "Test" not in observation["rule"]
