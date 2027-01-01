from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

LIMITATION_NOTE = (
    "Rules assume one condition and do not account for reduced penetrance, "
    "new mutations, variable onset or recording errors; this is decision "
    "support, not a diagnosis."
)

PATTERN_KEYS = (
    "autosomal_dominant",
    "autosomal_recessive",
    "x_linked_recessive",
    "x_linked_dominant",
)


@dataclass(frozen=True)
class _MemberView:
    id: Any
    sex: str | None
    affected_status: str | None
    mother_id: Any
    father_id: Any


def _field(member: Any, name: str) -> Any:
    if isinstance(member, Mapping):
        return member.get(name)
    return getattr(member, name, None)


def _normalize_members(members: Iterable[Any]) -> list[_MemberView]:
    views = [
        _MemberView(
            id=_field(member, "id"),
            sex=_field(member, "sex"),
            affected_status=_field(member, "affected_status"),
            mother_id=_field(member, "mother_id"),
            father_id=_field(member, "father_id"),
        )
        for member in members
    ]
    return sorted(views, key=lambda view: view.id)


def _is_affected(member: _MemberView | None) -> bool:
    return member is not None and member.affected_status == "affected"


def _is_unaffected(member: _MemberView | None) -> bool:
    return member is not None and member.affected_status == "unaffected"


def _is_female(member: _MemberView | None) -> bool:
    return member is not None and member.sex == "female"


def _is_male(member: _MemberView | None) -> bool:
    return member is not None and member.sex == "male"


def _observation(rule: str, *members: _MemberView) -> dict[str, Any]:
    return {
        "rule": rule,
        "member_ids": [member.id for member in members],
    }


def _result(
    supporting: list[dict[str, Any]],
    opposing: list[dict[str, Any]],
) -> dict[str, Any]:
    if opposing:
        result = "unlikely"
    elif supporting:
        result = "possible"
    else:
        result = "insufficient_information"
    return {
        "result": result,
        "supporting_observations": supporting,
        "opposing_observations": opposing,
    }


def _parents(
    child: _MemberView,
    members_by_id: dict[Any, _MemberView],
) -> tuple[_MemberView | None, _MemberView | None]:
    mother = (
        members_by_id.get(child.mother_id)
        if child.mother_id is not None
        else None
    )
    father = (
        members_by_id.get(child.father_id)
        if child.father_id is not None
        else None
    )
    return mother, father


def _analyze_autosomal_dominant(
    members: list[_MemberView],
    members_by_id: dict[Any, _MemberView],
) -> dict[str, Any]:
    supporting: list[dict[str, Any]] = []
    opposing: list[dict[str, Any]] = []

    for child in members:
        if not _is_affected(child):
            continue

        mother, father = _parents(child, members_by_id)
        if (
            _is_unaffected(mother)
            and _is_unaffected(father)
        ):
            opposing.append(
                _observation(
                    "Affected child, both parents unaffected",
                    child,
                    mother,
                    father,
                )
            )

        affected_parents = [
            parent
            for parent in (mother, father)
            if _is_affected(parent)
        ]
        if affected_parents:
            supporting.append(
                _observation(
                    "Affected child with at least one affected parent",
                    child,
                    *affected_parents,
                )
            )

    return _result(supporting, opposing)


def _analyze_autosomal_recessive(
    members: list[_MemberView],
    members_by_id: dict[Any, _MemberView],
) -> dict[str, Any]:
    supporting: list[dict[str, Any]] = []
    opposing: list[dict[str, Any]] = []

    for child in members:
        mother, father = _parents(child, members_by_id)

        if (
            _is_unaffected(child)
            and _is_affected(mother)
            and _is_affected(father)
        ):
            opposing.append(
                _observation(
                    "Both parents affected, child unaffected",
                    child,
                    mother,
                    father,
                )
            )

        if (
            _is_affected(child)
            and _is_unaffected(mother)
            and _is_unaffected(father)
        ):
            supporting.append(
                _observation(
                    "Affected child, both parents unaffected",
                    child,
                    mother,
                    father,
                )
            )

    return _result(supporting, opposing)


def _analyze_x_linked_recessive(
    members: list[_MemberView],
    members_by_id: dict[Any, _MemberView],
) -> dict[str, Any]:
    supporting: list[dict[str, Any]] = []
    opposing: list[dict[str, Any]] = []

    for child in members:
        mother, father = _parents(child, members_by_id)

        if (
            _is_female(child)
            and _is_affected(child)
            and _is_male(father)
            and _is_unaffected(father)
        ):
            opposing.append(
                _observation(
                    "Affected daughter with unaffected father",
                    child,
                    father,
                )
            )

        if (
            _is_male(child)
            and _is_unaffected(child)
            and _is_female(mother)
            and _is_affected(mother)
        ):
            opposing.append(
                _observation(
                    "Unaffected son of affected mother",
                    child,
                    mother,
                )
            )

        if (
            _is_male(child)
            and _is_affected(child)
            and _is_female(mother)
            and _is_unaffected(mother)
            and _is_male(father)
            and _is_unaffected(father)
        ):
            supporting.append(
                _observation(
                    "Affected son with both parents unaffected",
                    child,
                    mother,
                    father,
                )
            )

        if (
            _is_male(child)
            and _is_affected(child)
            and _is_female(mother)
            and _is_affected(mother)
        ):
            supporting.append(
                _observation(
                    "Affected son of affected mother",
                    child,
                    mother,
                )
            )

    return _result(supporting, opposing)


def _analyze_x_linked_dominant(
    members: list[_MemberView],
    members_by_id: dict[Any, _MemberView],
) -> dict[str, Any]:
    supporting: list[dict[str, Any]] = []
    opposing: list[dict[str, Any]] = []

    for child in members:
        mother, father = _parents(child, members_by_id)

        if (
            _is_female(child)
            and _is_unaffected(child)
            and _is_male(father)
            and _is_affected(father)
        ):
            opposing.append(
                _observation(
                    "Affected father with unaffected daughter",
                    child,
                    father,
                )
            )

        if (
            _is_male(child)
            and _is_affected(child)
            and _is_female(mother)
            and _is_unaffected(mother)
        ):
            opposing.append(
                _observation(
                    "Affected son with unaffected mother",
                    child,
                    mother,
                )
            )

        if (
            _is_female(child)
            and _is_affected(child)
            and _is_female(mother)
            and _is_unaffected(mother)
            and _is_male(father)
            and _is_unaffected(father)
        ):
            opposing.append(
                _observation(
                    "Affected daughter, both parents unaffected",
                    child,
                    mother,
                    father,
                )
            )

        if (
            _is_female(child)
            and _is_affected(child)
            and _is_male(father)
            and _is_affected(father)
        ):
            supporting.append(
                _observation(
                    "Affected daughter of affected father",
                    child,
                    father,
                )
            )

        if (
            _is_affected(child)
            and _is_female(mother)
            and _is_affected(mother)
        ):
            supporting.append(
                _observation(
                    "Affected child of affected mother",
                    child,
                    mother,
                )
            )

    return _result(supporting, opposing)


def _analyze_members(
    members: Iterable[Any],
    analyzer,
) -> dict[str, Any]:
    views = _normalize_members(members)
    members_by_id = {member.id: member for member in views}
    return analyzer(views, members_by_id)


def analyze_autosomal_dominant(members: Iterable[Any]) -> dict[str, Any]:
    return _analyze_members(members, _analyze_autosomal_dominant)


def analyze_autosomal_recessive(members: Iterable[Any]) -> dict[str, Any]:
    return _analyze_members(members, _analyze_autosomal_recessive)


def analyze_x_linked_recessive(members: Iterable[Any]) -> dict[str, Any]:
    return _analyze_members(members, _analyze_x_linked_recessive)


def analyze_x_linked_dominant(members: Iterable[Any]) -> dict[str, Any]:
    return _analyze_members(members, _analyze_x_linked_dominant)


def analyze_inheritance(
    members: Iterable[Any],
) -> dict[str, dict[str, Any]]:
    views = _normalize_members(members)
    members_by_id = {member.id: member for member in views}
    return {
        "autosomal_dominant": _analyze_autosomal_dominant(
            views,
            members_by_id,
        ),
        "autosomal_recessive": _analyze_autosomal_recessive(
            views,
            members_by_id,
        ),
        "x_linked_recessive": _analyze_x_linked_recessive(
            views,
            members_by_id,
        ),
        "x_linked_dominant": _analyze_x_linked_dominant(
            views,
            members_by_id,
        ),
    }
