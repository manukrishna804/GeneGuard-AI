from typing import Dict, Tuple

from .model_registry import PRS_MODELS, get_prs_dev_limit
from .pgs_model import load_pgs_model


_MODEL_CACHE: Dict[Tuple[str, object], dict] = {}


def get_prs_model(disease: str) -> dict:
    """
    Return a cached PGS model for a disease.

    The model files are static, so they are loaded once and
    reused across requests.

    By default the full model is loaded (no development cap).
    An optional cap can be enabled only with PRS_DEV_LIMIT.
    """

    if disease not in PRS_MODELS:
        raise KeyError(
            f"No PRS model configured for disease: {disease}"
        )

    config = PRS_MODELS[disease]
    dev_limit = get_prs_dev_limit()
    cache_key = (disease, dev_limit)

    if cache_key not in _MODEL_CACHE:

        model = load_pgs_model(
            str(config["path"]),
            max_variants=dev_limit,
        )

        model["model_truncated"] = dev_limit is not None

        _MODEL_CACHE[cache_key] = model

    return _MODEL_CACHE[cache_key]


def clear_model_cache() -> None:
    """
    Clear the in-memory model cache.

    Useful for development/testing when a PGS file changes.
    """

    _MODEL_CACHE.clear()
