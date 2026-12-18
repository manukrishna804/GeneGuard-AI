from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

import pytest

# Ensure the backend directory is importable when pytest is run from backend/.
BACKEND_DIR = Path(__file__).resolve().parents[4]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.modules.consanguinity.schemas import (  # noqa: E402
    GeneticVariant,
    VariantClassification,
    Zygosity,
)

TESTS_DIR = Path(__file__).resolve().parent


@pytest.fixture
def parent1_vcf_path() -> Path:
    return TESTS_DIR / "parent1_test.vcf"


@pytest.fixture
def parent2_vcf_path() -> Path:
    return TESTS_DIR / "parent2_test.vcf"


@pytest.fixture
def parent1_compound_vcf_path() -> Path:
    return TESTS_DIR / "parent1_compound_test.vcf"


@pytest.fixture
def parent2_compound_vcf_path() -> Path:
    return TESTS_DIR / "parent2_compound_test.vcf"


@pytest.fixture
def make_variant() -> Callable[..., GeneticVariant]:
    """
    Build an annotated GeneticVariant directly, without network or
    database access.
    """

    def _make(**overrides: object) -> GeneticVariant:
        defaults: dict[str, object] = {
            "gene": "CFTR",
            "chromosome": "chr7",
            "position": 117199644,
            "reference": "G",
            "alternate": "A",
            "variant_name": "NM_000492.4:c.1521_1523del",
            "zygosity": Zygosity.HETEROZYGOUS,
            "classification": VariantClassification.PATHOGENIC,
            "condition": "Cystic fibrosis",
            "inheritance": "autosomal_recessive",
            "evidence_sources": ["ClinVar"],
        }
        defaults.update(overrides)
        return GeneticVariant(**defaults)

    return _make
