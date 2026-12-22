from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class PedigreeNode:
    """
    Lightweight representation of a family member for legacy pedigree helpers.

    Deprecated: use schemas.FamilyContextItem and
    family_context.link_family_history() with the structured assessment
    pipeline instead.
    """

    member_id: int
    sex: str                                       # "M", "F", "Unknown"
    health_status: str                             # "Affected", "Unaffected", "Unknown"
    carrier_status: Optional[Dict[str, bool]] = field(default_factory=dict)
    parent_id: Optional[int] = None
    relationship_label: Optional[str] = None
    diagnosed_conditions: List[str] = field(default_factory=list)


def detect_inheritance_pattern(
    members: List[PedigreeNode],
) -> Dict[str, object]:
    """
    Deprecated: use inheritance.resolve_inheritance_detailed() instead.

    Rule-based inheritance pattern detector, using disqualifying evidence
    rather than loose pattern-matching.

    Approach: for each affected member whose parent's health status is known,
    classify that parent-child relationship as evidence FOR or AGAINST each
    candidate pattern. A pattern is disqualified if there is direct evidence
    against it (e.g. an affected father passing to an affected son rules out
    X-linked recessive; an affected child of two unaffected parents rules out
    clean autosomal dominant). Remaining candidates are then scored by amount
    of supporting evidence, and confidence is downgraded when evidence is
    sparse or tied between competing patterns.
    """
    from .genetics_engine import InheritanceMode

    if not members:
        return _pattern_result(InheritanceMode.UNKNOWN.value, "low",
                                "No pedigree data provided.", 0, 0)

    id_map = {m.member_id: m for m in members}
    affected = [m for m in members if m.health_status == "Affected"]
    unaffected = [m for m in members if m.health_status == "Unaffected"]
    n_affected, n_unaffected = len(affected), len(unaffected)

    if n_affected == 0:
        return _pattern_result(InheritanceMode.UNKNOWN.value, "low",
                                "No affected members found in pedigree.",
                                0, n_unaffected)

    dominant_supporting = dominant_against = 0
    recessive_supporting = 0
    xlinked_supporting = 0
    male_to_male_transmission = False  # disqualifies X-linked recessive

    for m in members:
        if m.parent_id is None or m.parent_id not in id_map:
            continue
        parent = id_map[m.parent_id]
        if parent.health_status not in ("Affected", "Unaffected"):
            continue  # parent status unknown -> not informative

        if m.health_status == "Affected":
            if parent.health_status == "Affected":
                dominant_supporting += 1
                if parent.sex == "M" and m.sex == "M":
                    male_to_male_transmission = True
            else:  # parent unaffected, child affected -> generation skip
                dominant_against += 1
                recessive_supporting += 1
                if m.sex == "M" and parent.sex == "F":
                    xlinked_supporting += 1

    dominant_disqualified = dominant_against > 0
    xlinked_disqualified = male_to_male_transmission

    affected_males = [m for m in affected if m.sex == "M"]
    affected_females = [m for m in affected if m.sex == "F"]
    only_males_affected = bool(affected_males) and not affected_females

    candidates = []

    if not dominant_disqualified and dominant_supporting > 0:
        conf = "high" if dominant_supporting >= 2 else "moderate"
        candidates.append((
            InheritanceMode.AUTOSOMAL_DOMINANT.value, conf, dominant_supporting,
            f"{dominant_supporting} affected member(s) have an affected parent "
            "with no observed generation-skipping, consistent with autosomal "
            "dominant inheritance."
        ))

    if not xlinked_disqualified and only_males_affected and xlinked_supporting > 0:
        conf = "high" if xlinked_supporting >= 2 else "moderate"
        candidates.append((
            InheritanceMode.X_LINKED_RECESSIVE.value, conf, xlinked_supporting,
            "Only male members are affected, transmitted through unaffected "
            f"(likely carrier) mothers, with no father-to-son transmission "
            f"observed ({xlinked_supporting} informative case(s)) -- consistent "
            "with X-linked recessive inheritance."
        ))

    if recessive_supporting > 0:
        conf = "high" if recessive_supporting >= 2 else "moderate"
        candidates.append((
            InheritanceMode.AUTOSOMAL_RECESSIVE.value, conf, recessive_supporting,
            f"{recessive_supporting} affected member(s) born to two unaffected "
            "(carrier) parents, consistent with autosomal recessive inheritance."
        ))

    if not candidates:
        return _pattern_result(
            InheritanceMode.UNKNOWN.value, "low",
            "Insufficient or ambiguous pedigree data (parents' status unknown "
            "or too few informative relationships) to determine inheritance "
            "pattern confidently. Consider adding more family members or "
            "health status information.",
            n_affected, n_unaffected,
        )

    candidates.sort(key=lambda c: c[2], reverse=True)
    pattern, confidence, top_score, rationale = candidates[0]

    if len(candidates) > 1 and candidates[1][2] == top_score:
        confidence = "low"
        rationale += (" (Note: evidence is ambiguous between multiple "
                       "patterns; treat with caution.)")

    return _pattern_result(pattern, confidence, rationale, n_affected, n_unaffected)


def _pattern_result(pattern: str, confidence: str, rationale: str,
                     affected_count: int, unaffected_count: int) -> Dict[str, object]:
    return {
        "pattern": pattern,
        "confidence": confidence,
        "rationale": rationale,
        "affected_count": affected_count,
        "unaffected_count": unaffected_count,
    }


def family_history_to_pedigree(members: list) -> List[PedigreeNode]:
    """
    Deprecated: use family_context.link_family_history() instead.

    Converts a list of FamilyHistory ORM objects to PedigreeNode dataclasses
    so the engine stays decoupled from SQLAlchemy models.
    """
    return [
        PedigreeNode(
            member_id=m.id,
            sex=m.sex or "Unknown",
            health_status=m.health_status or "Unknown",
            carrier_status=m.carrier_status or {},
            parent_id=m.parent_id,
            relationship_label=m.relationship_label,
            diagnosed_conditions=m.diagnosed_conditions or [],
        )
        for m in members
    ]
