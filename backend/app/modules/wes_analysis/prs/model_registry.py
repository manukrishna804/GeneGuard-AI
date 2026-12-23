import os
from pathlib import Path
from typing import Optional


def get_prs_dev_limit() -> Optional[int]:
    """
    Optional development cap from the PRS_DEV_LIMIT environment
    variable. Default is no cap (returns None).

    Example:
        PRS_DEV_LIMIT=5000
    """

    raw_value = os.getenv("PRS_DEV_LIMIT")

    if raw_value is None or not raw_value.strip():
        return None

    try:
        limit = int(raw_value)
    except ValueError as exc:
        raise ValueError(
            "PRS_DEV_LIMIT must be a positive integer."
        ) from exc

    if limit <= 0:
        raise ValueError(
            "PRS_DEV_LIMIT must be a positive integer."
        )

    return limit


# Note: legacy "development_limit" entries below are ignored.
# Use PRS_DEV_LIMIT when a temporary development cap is needed.
PRS_MODELS = {
    "Type 2 diabetes": {
        "pgs_id": "PGS005336",
        "path": Path(
            "app/modules/wes_analysis/prs/models/"
            "PGS005336.txt.gz"
        ),
        "match_type": "position",
        "published_variant_count": 1297046,
        "development_limit": 5000,
    },

    "CAD": {
        "pgs_id": "PGS000019",
        "path": Path(
            "app/modules/wes_analysis/prs/models/"
            "PGS000019.txt.gz"
        ),
        "match_type": "rsid",
        "published_variant_count": 192,
        "development_limit": 192,
    },

    "Hypertension": {
        "pgs_id": "PGS003020",
        "path": Path(
            "app/modules/wes_analysis/prs/models/"
            "PGS003020.txt.gz"
        ),
        "match_type": "position",
        "published_variant_count": 24,
        "development_limit": 24,
    },

    "Alzheimer's disease": {
        "pgs_id": "PGS000025",
        "path": Path(
            "app/modules/wes_analysis/prs/models/"
            "PGS000025.txt.gz"
        ),
        "match_type": "rsid",
        "published_variant_count": 19,
        "development_limit": 19,
    },

    "Breast Cancer": {
        "pgs_id": "PGS000004",
        "path": Path(
            "app/modules/wes_analysis/prs/models/"
            "PGS000004.txt.gz"
        ),
        "match_type": "position",
        "published_variant_count": 313,
        "development_limit": 313,
    },
}