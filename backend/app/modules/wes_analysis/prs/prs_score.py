from typing import List, Optional, Tuple
import math


SCORE_100_STATUS_NO_VALID_REFERENCE = "NO_VALID_REFERENCE"
SCORE_100_STATUS_REFERENCE_PANEL = "REFERENCE_PANEL"

SCORE_100_NO_VALID_REFERENCE_MESSAGE = (
    "Only the raw PRS is available; no validated percentile score exists yet."
)
SCORE_100_REFERENCE_PANEL_MESSAGE = (
    "Score 100 is a percentile calculated against a validated reference panel."
)


def resolve_reference_distribution(
    reference_entry,
) -> Tuple[Optional[List[float]], str, Optional[str], str]:
    """
    Resolve a disease reference entry into usable reference scores.

    Plain lists (the current synthetic reference_scores.json format) have no
    real provenance and are never used for score_100.

    A real reference entry must explicitly opt in, for example:
        {
            "provenance": "REFERENCE_PANEL",
            "scores": [-1.0, 0.0, 1.0],
        }

    Returns:
        (scores_or_none, score_100_status, score_100_reference, message)
    """

    if not isinstance(reference_entry, dict):
        return (
            None,
            SCORE_100_STATUS_NO_VALID_REFERENCE,
            None,
            SCORE_100_NO_VALID_REFERENCE_MESSAGE,
        )

    if reference_entry.get("provenance") != SCORE_100_STATUS_REFERENCE_PANEL:
        return (
            None,
            SCORE_100_STATUS_NO_VALID_REFERENCE,
            None,
            SCORE_100_NO_VALID_REFERENCE_MESSAGE,
        )

    raw_scores = reference_entry.get("scores")

    if not isinstance(raw_scores, (list, tuple)) or not raw_scores:
        return (
            None,
            SCORE_100_STATUS_NO_VALID_REFERENCE,
            None,
            SCORE_100_NO_VALID_REFERENCE_MESSAGE,
        )

    try:
        scores = [float(score) for score in raw_scores]
    except (TypeError, ValueError):
        return (
            None,
            SCORE_100_STATUS_NO_VALID_REFERENCE,
            None,
            SCORE_100_NO_VALID_REFERENCE_MESSAGE,
        )

    if not all(math.isfinite(score) for score in scores):
        return (
            None,
            SCORE_100_STATUS_NO_VALID_REFERENCE,
            None,
            SCORE_100_NO_VALID_REFERENCE_MESSAGE,
        )

    return (
        scores,
        SCORE_100_STATUS_REFERENCE_PANEL,
        SCORE_100_STATUS_REFERENCE_PANEL,
        SCORE_100_REFERENCE_PANEL_MESSAGE,
    )


def prs_to_score_100(
    raw_prs: float,
    reference_scores: List[float],
) -> float:
    """
    Convert a raw PRS to a 0-100 percentile-style score
    using a validated reference PRS distribution.

    Callers must only pass reference scores approved by
    resolve_reference_distribution().

    Returns a value from 0 to 100.
    """

    if not reference_scores:
        raise ValueError("Reference PRS scores are required.")

    reference_scores = sorted(reference_scores)

    count_below_or_equal = sum(
        score <= raw_prs
        for score in reference_scores
    )

    percentile = (
        count_below_or_equal
        / len(reference_scores)
    ) * 100

    return round(
        max(0.0, min(100.0, percentile)),
        2,
    )
