from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

import pytest

# Ensure the backend directory is importable when pytest is run from backend/.
BACKEND_DIR = Path(__file__).resolve().parents[4]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.modules.consanguinity.annotation_provider import (  # noqa: E402
    AnnotationProvider,
)
from app.modules.consanguinity.schemas import (  # noqa: E402
    GeneticVariant,
    VariantClassification,
    Zygosity,
)
from app.modules.consanguinity.variant_comparator import (  # noqa: E402
    variant_key,
)

TESTS_DIR = Path(__file__).resolve().parent


class FakeProvider(AnnotationProvider):
    """
    Offline annotation provider keyed by normalized variant_key.

    ``annotations`` maps variant_key tuples to dictionaries of GeneticVariant
    fields applied via model_copy. ``fail_keys`` is a set of variant_key
    tuples for which annotate() raises a RuntimeError.
    """

    def __init__(
        self,
        annotations: dict[tuple, dict] | None = None,
        fail_keys: set[tuple] | None = None,
    ) -> None:
        self.annotations = annotations or {}
        self.fail_keys = set(fail_keys or [])
        self.calls = 0

    def annotate(self, variant: GeneticVariant):
        self.calls += 1
        key = variant_key(variant)
        if key in self.fail_keys:
            raise RuntimeError("simulated annotation failure")
        fields = self.annotations.get(key)
        if fields is None:
            return None
        return variant.model_copy(update=dict(fields))


@pytest.fixture
def fake_provider_cls():
    return FakeProvider


@pytest.fixture
def write_vcf() -> Callable[..., Path]:
    """
    Write a synthetic VCF file and return its path.
    """

    def _write(
        path: Path,
        rows: list[str],
        *,
        reference: str | None = "GRCh38",
        samples: tuple[str, ...] = ("SAMPLE",),
    ) -> Path:
        lines = ["##fileformat=VCFv4.2"]
        if reference is not None:
            lines.append(f"##reference={reference}")
        header = (
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT"
        )
        if samples:
            header += "\t" + "\t".join(samples)
        lines.append(header)
        lines.extend(rows)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    return _write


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
