from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import List

from .annotation import annotate_variant
from .annotation_provider import AnnotationProvider
from .schemas import GeneticVariant

logger = logging.getLogger(__name__)

_MAX_FAILURE_MESSAGES = 5


@dataclass
class AnnotationReport:
    """
    Outcome summary for annotating a list of variants.

    ``failure_messages`` contains up to the first five distinct provider
    error messages (``"<ExceptionType>: <message>"``) in encounter order.
    """

    total: int = 0
    annotated: int = 0
    not_found: int = 0
    failed: int = 0
    failure_messages: List[str] = field(default_factory=list)


def annotate_variants(
    variants: List[GeneticVariant],
    provider: AnnotationProvider,
) -> List[GeneticVariant]:
    """
    Deprecated: use annotate_variants_with_report() instead.

    Annotate a list of variants using the supplied annotation provider.

    Variants for which the provider has no annotation are kept unchanged.
    """

    annotated_variants: List[GeneticVariant] = []

    for variant in variants:
        annotated_variant = annotate_variant(
            variant,
            provider,
        )

        annotated_variants.append(
            annotated_variant
        )

    return annotated_variants


def annotate_variants_with_report(
    variants: List[GeneticVariant],
    provider: AnnotationProvider,
) -> tuple[List[GeneticVariant], AnnotationReport]:
    """
    Annotate variants while reporting annotated, not-found, and failed
    outcomes.

    Provider errors (``Exception`` subclasses) are caught per variant; the
    original variant is kept unchanged and the failure is counted and
    recorded. ``BaseException`` subclasses such as ``KeyboardInterrupt`` are
    not caught.
    """

    annotated_variants: List[GeneticVariant] = []
    report = AnnotationReport(total=len(variants))

    for variant in variants:
        try:
            annotated_variant = provider.annotate(variant)
        except Exception as exc:  # noqa: BLE001 - deliberately per-variant
            report.failed += 1
            message = f"{type(exc).__name__}: {exc}"
            if (
                message not in report.failure_messages
                and len(report.failure_messages) < _MAX_FAILURE_MESSAGES
            ):
                report.failure_messages.append(message)
            # Do not include variant coordinates in the log message.
            logger.warning(
                "Variant annotation failed (%s): %s",
                type(exc).__name__,
                exc,
            )
            annotated_variants.append(variant)
            continue

        if annotated_variant is None:
            report.not_found += 1
            annotated_variants.append(variant)
            continue

        report.annotated += 1
        annotated_variants.append(annotated_variant)

    return annotated_variants, report
