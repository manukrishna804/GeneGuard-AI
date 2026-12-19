from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .genetics_engine import InheritanceMode
from .schemas import GeneticVariant


INHERITANCE_SOURCE_VARIANT = "variant annotation"
INHERITANCE_SOURCE_CONDITION_MAPPING = (
    "development condition mapping (not authoritative)"
)

CONDITION_INHERITANCE = {
    "Hemoglobinopathy": InheritanceMode.AUTOSOMAL_RECESSIVE,
    "Cystic fibrosis": InheritanceMode.AUTOSOMAL_RECESSIVE,
}

_INHERITANCE_TEXT_MAP = {
    "autosomal recessive": InheritanceMode.AUTOSOMAL_RECESSIVE,
    "ar": InheritanceMode.AUTOSOMAL_RECESSIVE,
    "autosomal dominant": InheritanceMode.AUTOSOMAL_DOMINANT,
    "ad": InheritanceMode.AUTOSOMAL_DOMINANT,
    "x linked recessive": InheritanceMode.X_LINKED_RECESSIVE,
    "xlr": InheritanceMode.X_LINKED_RECESSIVE,
    "x linked dominant": InheritanceMode.X_LINKED_DOMINANT,
    "xld": InheritanceMode.X_LINKED_DOMINANT,
    "mitochondrial": InheritanceMode.MITOCHONDRIAL,
    "mitochondrial inheritance": InheritanceMode.MITOCHONDRIAL,
    "maternal": InheritanceMode.MITOCHONDRIAL,
    "maternal inheritance": InheritanceMode.MITOCHONDRIAL,
}


@dataclass(frozen=True)
class InheritanceResolution:
    """
    Detailed inheritance resolution for a variant.

    ``unparsed_inheritance_text`` is the raw non-empty inheritance annotation
    when that text could not be parsed (even if a fallback resolved the
    mode). Callers record this as a caveat rather than silently ignoring it.
    """

    mode: InheritanceMode
    source: Optional[str]
    unparsed_inheritance_text: Optional[str] = None


def get_inheritance_mode(
    condition: str | None,
) -> InheritanceMode:
    """
    Determine the inheritance model for a known condition.

    This is a development mapping and should later be
    replaced or supplemented by authoritative annotation
    sources.
    """

    if not condition:
        return InheritanceMode.UNKNOWN

    return CONDITION_INHERITANCE.get(
        condition,
        InheritanceMode.UNKNOWN,
    )


def parse_inheritance_text(
    text: str | None,
) -> InheritanceMode:
    """
    Parse a free-text inheritance annotation into an InheritanceMode.

    Matching is case-insensitive and tolerant of hyphen, underscore, and
    whitespace separator differences. Ambiguous labels such as a bare
    ``"x-linked"``, and unsupported labels such as ``"digenic"`` or
    ``"multifactorial"``, return ``UNKNOWN``.
    """

    if text is None:
        return InheritanceMode.UNKNOWN

    normalized = str(text).strip().lower()
    if not normalized:
        return InheritanceMode.UNKNOWN

    normalized = (
        normalized.replace("-", " ")
        .replace("_", " ")
    )
    normalized = " ".join(normalized.split())

    return _INHERITANCE_TEXT_MAP.get(
        normalized,
        InheritanceMode.UNKNOWN,
    )


def resolve_inheritance_detailed(
    variant: GeneticVariant,
) -> InheritanceResolution:
    """
    Resolve inheritance with its source and any unparseable raw text.

    Order:
      1. ``variant.inheritance`` via ``parse_inheritance_text``
         (source ``"variant annotation"``).
      2. Fallback to ``get_inheritance_mode(variant.condition)``
         (source ``"development condition mapping (not authoritative)"``).
      3. Otherwise ``(UNKNOWN, None)``.
    """

    raw_inheritance = variant.inheritance
    raw_text = (
        str(raw_inheritance).strip()
        if raw_inheritance is not None
        else ""
    )
    has_raw_text = bool(raw_text)

    if has_raw_text:
        parsed_mode = parse_inheritance_text(raw_text)
        if parsed_mode != InheritanceMode.UNKNOWN:
            return InheritanceResolution(
                mode=parsed_mode,
                source=INHERITANCE_SOURCE_VARIANT,
                unparsed_inheritance_text=None,
            )

    condition_mode = get_inheritance_mode(variant.condition)
    if condition_mode != InheritanceMode.UNKNOWN:
        return InheritanceResolution(
            mode=condition_mode,
            source=INHERITANCE_SOURCE_CONDITION_MAPPING,
            unparsed_inheritance_text=raw_text if has_raw_text else None,
        )

    return InheritanceResolution(
        mode=InheritanceMode.UNKNOWN,
        source=None,
        unparsed_inheritance_text=raw_text if has_raw_text else None,
    )


def resolve_inheritance(
    variant: GeneticVariant,
) -> tuple[InheritanceMode, str | None]:
    """
    Resolve a variant's inheritance mode and source.

    Returns ``(InheritanceMode, source)`` where source is
    ``"variant annotation"``, ``"development condition mapping (not
    authoritative)"``, or ``None``. Use ``resolve_inheritance_detailed``
    when the raw unparseable inheritance text is also needed for caveats.
    """

    resolution = resolve_inheritance_detailed(variant)
    return resolution.mode, resolution.source
