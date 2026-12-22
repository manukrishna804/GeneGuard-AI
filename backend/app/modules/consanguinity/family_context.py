from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from .schemas import (
    FamilyContextItem,
    FamilyContextMatchBasis,
    FamilyContextSource,
    FamilyHistoryEntry,
    FamilyOfParent,
    FamilySide,
    FindingType,
    HealthStatus,
    ParentSex,
    PreviousChildHistory,
    PreviousChildOutcome,
    PreviousChildStatus,
    RiskFinding,
)


@dataclass(frozen=True)
class FamilyLinkResult:
    findings_updated: list[RiskFinding]
    unmatched: list[FamilyContextItem]
    warnings: list[str]


_NON_TARGET_FINDING_TYPES = {
    FindingType.UNASSIGNED_VARIANT,
    FindingType.UNCERTAIN_VARIANT,
}

_SIBLING_RELATIONSHIPS = {
    "sibling",
    "half_sibling",
    "brother",
    "sister",
}

_SINGLE_SIDE_SCOPE = "this is a consistency observation only."

_RELATIONSHIP_GENERATIONS = {
    "maternal_grandparent": -2,
    "paternal_grandparent": -2,
    "mother": -1,
    "father": -1,
    "maternal_aunt_uncle": -1,
    "paternal_aunt_uncle": -1,
    "sibling": 0,
    "half_sibling": 0,
    "brother": 0,
    "sister": 0,
    "cousin": 0,
    "child": 1,
}


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _normalized_gene(value: str | None) -> str | None:
    text = _clean_text(value)
    if text is None:
        return None
    normalized = text.upper()
    if normalized == "UNKNOWN":
        return None
    return normalized


def _normalized_condition(value: str | None) -> str | None:
    text = _clean_text(value)
    if text is None:
        return None
    return re.sub(r"\s+", " ", text).casefold()


def _normalized_relationship(value: str | None) -> str:
    text = _clean_text(value)
    if text is None:
        return ""
    return re.sub(r"[\s\-]+", "_", text.casefold())


def _humanize(value: str | None) -> str | None:
    text = _clean_text(value)
    if text is None:
        return None
    return re.sub(r"[_\-]+", " ", text)


def _is_target_finding(finding: RiskFinding) -> bool:
    if finding.finding_type in _NON_TARGET_FINDING_TYPES:
        return False
    return bool(
        _normalized_gene(finding.gene)
        or _normalized_condition(finding.condition)
    )


def _match_finding(
    entry_gene: str | None,
    entry_condition: str | None,
    finding: RiskFinding,
) -> FamilyContextMatchBasis | None:
    finding_gene = _normalized_gene(finding.gene)
    finding_condition = _normalized_condition(finding.condition)
    gene_matches = bool(
        entry_gene and finding_gene and entry_gene == finding_gene
    )
    condition_matches = bool(
        entry_condition
        and finding_condition
        and entry_condition == finding_condition
    )
    if gene_matches and condition_matches:
        return FamilyContextMatchBasis.GENE_AND_CONDITION
    if gene_matches:
        return FamilyContextMatchBasis.GENE
    if condition_matches:
        return FamilyContextMatchBasis.CONDITION
    return None


def _confirmation_suffix(confirmed: bool | None) -> str:
    if confirmed is True:
        return " (genetically confirmed)."
    if confirmed is False:
        return " (diagnosis not genetically confirmed)."
    return "."


def _affected_relative_description(
    entry: FamilyHistoryEntry,
) -> str:
    relationship = _humanize(entry.relationship) or "relative"
    side_prefix = ""
    if entry.side == FamilySide.MATERNAL:
        side_prefix = "maternal-side "
    elif entry.side == FamilySide.PATERNAL:
        side_prefix = "paternal-side "
    family_suffix = ""
    if entry.of_parent == FamilyOfParent.PARENT1:
        family_suffix = " (parent1's family)"
    elif entry.of_parent == FamilyOfParent.PARENT2:
        family_suffix = " (parent2's family)"

    status = entry.health_status
    if status == HealthStatus.AFFECTED:
        lead = (
            f"A {side_prefix}{relationship}{family_suffix} was reported "
            "as affected"
        )
    elif status == HealthStatus.UNAFFECTED:
        lead = (
            f"A {side_prefix}{relationship}{family_suffix} was reported "
            "as unaffected"
        )
    else:
        lead = (
            f"A {side_prefix}{relationship}{family_suffix} was reported"
        )

    details: list[str] = []
    condition = _clean_text(entry.condition)
    gene = _normalized_gene(entry.gene)
    variant = _clean_text(entry.variant) or _clean_text(
        entry.known_variant
    )
    if condition:
        details.append(f"with {condition}")
    if gene:
        details.append(f"(gene {gene})")
    if variant:
        details.append(f"(reported variant: {variant})")
    if details:
        lead = f"{lead} {' '.join(details)}"
    return f"{lead}{_confirmation_suffix(entry.genetically_confirmed)}"


def _effective_child_status(
    child: PreviousChildHistory,
) -> PreviousChildStatus:
    if child.status != PreviousChildStatus.UNKNOWN:
        return child.status
    if child.affected:
        return PreviousChildStatus.AFFECTED
    return PreviousChildStatus.UNKNOWN


def _previous_child_description(
    child: PreviousChildHistory,
    *,
    matched: bool,
) -> str:
    status = _effective_child_status(child)
    status_label = status.value.replace("_", " ")
    outcome_label = child.outcome.value.replace("_", " ")
    parenthetical_parts = [status_label]
    if child.outcome != PreviousChildOutcome.UNKNOWN:
        parenthetical_parts.append(outcome_label)
    lead = f"A previous child ({', '.join(parenthetical_parts)}) was reported"

    details: list[str] = []
    condition = _clean_text(child.condition)
    gene = _normalized_gene(child.gene)
    variant = _clean_text(child.variant) or _clean_text(
        child.known_variant
    )
    if condition:
        details.append(f"with {condition}")
    if gene:
        details.append(f"(gene {gene})")
    if variant:
        details.append(f"(reported variant: {variant})")
    if details:
        lead = f"{lead} {' '.join(details)}"
    lead = f"{lead}{_confirmation_suffix(child.genetically_confirmed)}"

    if status == PreviousChildStatus.AFFECTED and matched:
        lead += (
            " Obligate-carrier inference and Bayesian use of this "
            "information are not applied in this version."
        )
    elif status == PreviousChildStatus.UNAFFECTED:
        lead += " An unaffected child does not exclude carrier status."
    elif status == PreviousChildStatus.CARRIER:
        lead += " A carrier child is listed as context only."
    elif status == PreviousChildStatus.UNKNOWN:
        lead += (
            " The child's affected status is unknown and is listed as "
            "context only."
        )
    return lead


def _item_sort_key(item: FamilyContextItem) -> tuple:
    return (
        item.source.value,
        item.relationship or "",
        item.of_parent.value,
        item.gene or "",
        item.condition or "",
        item.description,
        item.match_basis.value if item.match_basis else "",
        item.genetically_confirmed is True,
        item.genetically_confirmed is False,
    )


def _entry_display_and_key(
    condition: str | None,
    gene: str | None,
) -> tuple[tuple[str, str], str] | None:
    cleaned_condition = _clean_text(condition)
    normalized_condition = _normalized_condition(cleaned_condition)
    normalized_gene = _normalized_gene(gene)
    if not normalized_condition and not normalized_gene:
        return None
    key = (normalized_condition or "", normalized_gene or "")
    if cleaned_condition and normalized_gene:
        display = f"{cleaned_condition} (gene {normalized_gene})"
    elif cleaned_condition:
        display = cleaned_condition
    else:
        display = normalized_gene or ""
    return key, display


def _single_side_warning(
    entries: list[FamilyHistoryEntry],
) -> list[str]:
    affected_by_key: dict[tuple[str, str], list[FamilyHistoryEntry]] = {}
    displays_by_key: dict[tuple[str, str], set[str]] = {}
    for entry in entries:
        if entry.health_status != HealthStatus.AFFECTED:
            continue
        keyed = _entry_display_and_key(entry.condition, entry.gene)
        if keyed is None:
            continue
        key, display = keyed
        affected_by_key.setdefault(key, []).append(entry)
        displays_by_key.setdefault(key, set()).add(display)

    warnings: list[str] = []
    for key in sorted(affected_by_key):
        group = affected_by_key[key]
        display = sorted(displays_by_key[key])[0]
        side_values = {entry.side for entry in group}
        if side_values == {FamilySide.MATERNAL}:
            warnings.append(
                f"All reported affected relatives for {display} are on "
                f"the maternal side; {_SINGLE_SIDE_SCOPE}"
            )
        elif side_values == {FamilySide.PATERNAL}:
            warnings.append(
                f"All reported affected relatives for {display} are on "
                f"the paternal side; {_SINGLE_SIDE_SCOPE}"
            )
        elif all(
            entry.of_parent == FamilyOfParent.PARENT1
            for entry in group
        ):
            warnings.append(
                f"All reported affected relatives for {display} are "
                f"reported on parent1's family side; {_SINGLE_SIDE_SCOPE}"
            )
        elif all(
            entry.of_parent == FamilyOfParent.PARENT2
            for entry in group
        ):
            warnings.append(
                f"All reported affected relatives for {display} are "
                f"reported on parent2's family side; {_SINGLE_SIDE_SCOPE}"
            )
    return warnings


def _inheritance_kind(
    value: str | None,
) -> str | None:
    text = _clean_text(value)
    if text is None:
        return None
    normalized = re.sub(r"[\s_\-]+", " ", text.casefold()).strip()
    compact = normalized.replace(" ", "")
    if (
        compact in {"ar", "autosomalrecessive"}
        or ("autosomal" in normalized and "recessive" in normalized)
    ):
        return "ar"
    if (
        compact in {"ad", "autosomaldominant"}
        or ("autosomal" in normalized and "dominant" in normalized)
    ):
        return "ad"
    if (
        compact in {"xlr", "xld", "xlinked", "xlinkedrecessive",
                    "xlinkeddominant"}
        or "x linked" in normalized
    ):
        return "x_linked"
    return None


def _is_maternal_relative(entry: FamilyHistoryEntry) -> bool:
    relationship = _normalized_relationship(entry.relationship)
    return (
        entry.side == FamilySide.MATERNAL
        or relationship.startswith("maternal_")
        or relationship == "mother"
    )


def _finding_display(finding: RiskFinding) -> str:
    condition = _clean_text(finding.condition)
    gene = _normalized_gene(finding.gene)
    if condition and gene:
        return f"{condition} (gene {gene})"
    if condition:
        return condition
    return gene or finding.finding_id


def _pattern_hint_warnings(
    findings: list[RiskFinding],
    matched_sources: dict[
        int,
        list[tuple[str, FamilyHistoryEntry | PreviousChildHistory]],
    ],
    family_history: list[FamilyHistoryEntry],
) -> list[str]:
    warnings = _single_side_warning(family_history)
    for index, finding in enumerate(findings):
        sources = matched_sources.get(index)
        if not sources:
            continue
        kind = _inheritance_kind(finding.inheritance)
        display = _finding_display(finding)
        if kind == "ar":
            has_affected_sibling_or_child = False
            for source_type, raw in sources:
                if source_type == "affected":
                    entry = raw
                    assert isinstance(entry, FamilyHistoryEntry)
                    if (
                        entry.health_status == HealthStatus.AFFECTED
                        and _normalized_relationship(entry.relationship)
                        in _SIBLING_RELATIONSHIPS
                    ):
                        has_affected_sibling_or_child = True
                        break
                else:
                    child = raw
                    assert isinstance(child, PreviousChildHistory)
                    if (
                        _effective_child_status(child)
                        == PreviousChildStatus.AFFECTED
                    ):
                        has_affected_sibling_or_child = True
                        break
            if has_affected_sibling_or_child:
                warnings.append(
                    "Consistency note: an affected sibling or previous "
                    f"child reported for {display} is consistent with "
                    "recessive inheritance."
                )
        elif kind == "ad":
            generations: set[int] = set()
            for source_type, raw in sources:
                if source_type == "affected":
                    entry = raw
                    assert isinstance(entry, FamilyHistoryEntry)
                    if entry.health_status != HealthStatus.AFFECTED:
                        continue
                    generation = _RELATIONSHIP_GENERATIONS.get(
                        _normalized_relationship(entry.relationship)
                    )
                    if generation is not None:
                        generations.add(generation)
                else:
                    child = raw
                    assert isinstance(child, PreviousChildHistory)
                    if (
                        _effective_child_status(child)
                        == PreviousChildStatus.AFFECTED
                    ):
                        generations.add(1)
            if len(generations) >= 2:
                warnings.append(
                    "Consistency note: affected relatives reported for "
                    f"{display} span multiple generations and are "
                    "consistent with dominant inheritance."
                )
        elif kind == "x_linked":
            has_male_maternal_relative = False
            for source_type, raw in sources:
                if source_type != "affected":
                    continue
                entry = raw
                assert isinstance(entry, FamilyHistoryEntry)
                if (
                    entry.health_status == HealthStatus.AFFECTED
                    and entry.sex == ParentSex.MALE
                    and _is_maternal_relative(entry)
                ):
                    has_male_maternal_relative = True
                    break
            if has_male_maternal_relative:
                warnings.append(
                    "Consistency note: affected male maternal relatives "
                    f"reported for {display} are consistent with "
                    "X-linked inheritance."
                )
    return warnings


def link_family_history(
    findings: Iterable[RiskFinding],
    family_history: Iterable[FamilyHistoryEntry] | None = None,
    previous_children: Iterable[PreviousChildHistory] | None = None,
) -> FamilyLinkResult:
    """
    Link structured family-history entries to findings as additive context.

    Matching is deliberately limited to exact normalized gene-symbol
    equality or exact normalized condition-string equality. This function
    is pure and deterministic and never modifies its inputs or changes
    any finding eligibility, reason, or calculation.
    """

    copied = [
        finding.model_copy(deep=True)
        for finding in list(findings)
    ]
    history = list(family_history or [])
    children = list(previous_children or [])
    supplied = bool(history or children)

    target_indices = [
        index
        for index, finding in enumerate(copied)
        if _is_target_finding(finding)
    ]
    contexts: dict[int, list[FamilyContextItem]] = {}
    matched_sources: dict[
        int,
        list[tuple[str, FamilyHistoryEntry | PreviousChildHistory]],
    ] = {}
    unmatched: list[FamilyContextItem] = []
    unmatched_display_by_key: dict[tuple[str, str], str] = {}
    cannot_link = False

    for entry in history:
        entry_gene = _normalized_gene(entry.gene)
        entry_condition = _normalized_condition(entry.condition)
        matches: list[tuple[int, FamilyContextMatchBasis]] = []
        for index in target_indices:
            basis = _match_finding(
                entry_gene,
                entry_condition,
                copied[index],
            )
            if basis is not None:
                matches.append((index, basis))
        description = _affected_relative_description(entry)
        display_gene = entry_gene
        display_condition = _clean_text(entry.condition)
        if matches:
            for index, basis in matches:
                item = FamilyContextItem(
                    source=FamilyContextSource.AFFECTED_RELATIVE,
                    description=description,
                    gene=display_gene,
                    condition=display_condition,
                    relationship=_clean_text(entry.relationship),
                    of_parent=entry.of_parent,
                    genetically_confirmed=entry.genetically_confirmed,
                    match_basis=basis,
                )
                contexts.setdefault(index, []).append(item)
                matched_sources.setdefault(index, []).append(
                    ("affected", entry)
                )
        else:
            unmatched.append(
                FamilyContextItem(
                    source=FamilyContextSource.AFFECTED_RELATIVE,
                    description=description,
                    gene=display_gene,
                    condition=display_condition,
                    relationship=_clean_text(entry.relationship),
                    of_parent=entry.of_parent,
                    genetically_confirmed=entry.genetically_confirmed,
                    match_basis=None,
                )
            )
            keyed = _entry_display_and_key(
                entry.condition,
                entry.gene,
            )
            if keyed is None:
                cannot_link = True
            else:
                key, display = keyed
                existing_display = unmatched_display_by_key.get(key)
                if existing_display is None or display < existing_display:
                    unmatched_display_by_key[key] = display

    for child in children:
        entry_gene = _normalized_gene(child.gene)
        entry_condition = _normalized_condition(child.condition)
        matches = []
        for index in target_indices:
            basis = _match_finding(
                entry_gene,
                entry_condition,
                copied[index],
            )
            if basis is not None:
                matches.append((index, basis))
        matched = bool(matches)
        description = _previous_child_description(
            child,
            matched=matched,
        )
        display_gene = entry_gene
        display_condition = _clean_text(child.condition)
        if matches:
            for index, basis in matches:
                item = FamilyContextItem(
                    source=FamilyContextSource.PREVIOUS_CHILD,
                    description=description,
                    gene=display_gene,
                    condition=display_condition,
                    relationship="previous_child",
                    of_parent=FamilyOfParent.UNSPECIFIED,
                    genetically_confirmed=child.genetically_confirmed,
                    match_basis=basis,
                )
                contexts.setdefault(index, []).append(item)
                matched_sources.setdefault(index, []).append(
                    ("previous", child)
                )
        else:
            unmatched.append(
                FamilyContextItem(
                    source=FamilyContextSource.PREVIOUS_CHILD,
                    description=description,
                    gene=display_gene,
                    condition=display_condition,
                    relationship="previous_child",
                    of_parent=FamilyOfParent.UNSPECIFIED,
                    genetically_confirmed=child.genetically_confirmed,
                    match_basis=None,
                )
            )
            keyed = _entry_display_and_key(
                child.condition,
                child.gene,
            )
            if keyed is None:
                cannot_link = True
            else:
                key, display = keyed
                existing_display = unmatched_display_by_key.get(key)
                if existing_display is None or display < existing_display:
                    unmatched_display_by_key[key] = display

    updated_findings: list[RiskFinding] = []
    for index, finding in enumerate(copied):
        if not supplied:
            updated_findings.append(finding)
            continue
        items = sorted(
            contexts.get(index, []),
            key=_item_sort_key,
        )
        updated_findings.append(
            finding.model_copy(
                update={
                    "family_context": items,
                    "family_history_supports": bool(items),
                }
            )
        )

    warning_set: set[str] = set()
    for key in sorted(unmatched_display_by_key):
        display = unmatched_display_by_key[key]
        warning_set.add(
            f"Family history reports {display} but no corresponding "
            "genetic finding was identified in the supplied data. A "
            "missing or negative genetic finding does not exclude a "
            "familial condition; consider targeted testing or clinical "
            "genetics review."
        )
    if cannot_link:
        warning_set.add(
            "A family-history entry could not be linked because neither "
            "a gene nor a condition was reported."
        )
    warning_set.update(
        _pattern_hint_warnings(
            updated_findings,
            matched_sources,
            history,
        )
    )

    unmatched_sorted = sorted(unmatched, key=_item_sort_key)
    warnings_sorted = sorted(warning_set)
    return FamilyLinkResult(
        findings_updated=updated_findings,
        unmatched=unmatched_sorted,
        warnings=warnings_sorted,
    )
