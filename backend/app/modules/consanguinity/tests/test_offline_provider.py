from __future__ import annotations

import socket
import sqlite3
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from app.modules.consanguinity.offline_provider import (
    OfflineAnnotationProvider,
    review_star_level,
)
from app.modules.consanguinity.schemas import (
    GeneticVariant,
    VariantClassification,
)
from app.modules.consanguinity.tests.synthetic_reference import (
    SyntheticIndex,
    build_synthetic_index,
    clinvar_row,
)


# All coordinates, genes, conditions, inheritance names, and IDs below are
# synthetic test values, not curated annotation data.


def _row(
    pos: int = 100,
    ref: str = "A",
    alt: str = "G",
    **overrides: Any,
) -> dict[str, str]:
    values: dict[str, Any] = {
        "PositionVCF": str(pos),
        "ReferenceAlleleVCF": ref,
        "AlternateAlleleVCF": alt,
        "ReviewStatus": "practice guideline",
        "LastEvaluated": "2024-01-01",
        "VariationID": "1001",
        "PhenotypeList": "Synthetic condition",
        "PhenotypeIDS": "",
    }
    values.update(overrides)
    return clinvar_row(**values)


def _variant(
    gene: str = "CFTR",
    chromosome: str = "7",
    position: int | None = 100,
    reference: str = "A",
    alternate: str = "G",
    **overrides: Any,
) -> GeneticVariant:
    fields: dict[str, Any] = {
        "gene": gene,
        "chromosome": chromosome,
        "position": position,
        "reference": reference,
        "alternate": alternate,
    }
    fields.update(overrides)
    return GeneticVariant(**fields)


def _build(
    tmp_path: Path,
    rows: list[dict[str, str]],
    *,
    gene_disorders: list[dict[str, Any]] | None = None,
    inheritance_disorders: list[dict[str, Any]] | None = None,
    index_name: str = "offline_test.sqlite",
) -> SyntheticIndex:
    return build_synthetic_index(
        tmp_path,
        rows,
        gene_disorders=gene_disorders,
        inheritance_disorders=inheritance_disorders,
        index_name=index_name,
        strict=bool(gene_disorders) and bool(inheritance_disorders),
    )


def test_offline_provider_exact_match_evidence_and_input_not_mutated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    index = _build(
        tmp_path,
        [
            _row(
                pos=100,
                ref="A",
                alt="G",
                GeneSymbol="CFTR",
                ClinicalSignificance="Pathogenic",
                PhenotypeList="Synthetic condition",
                PhenotypeIDS="Orphanet:558",
                VariationID="4242",
                ReviewStatus="practice guideline",
                LastEvaluated="2024-05-06",
            )
        ],
        gene_disorders=[
            {
                "orpha_code": "558",
                "associations": [
                    {
                        "type": "Disease-causing germline mutation(s) in",
                        "symbols": ["CFTR"],
                    }
                ],
            }
        ],
        inheritance_disorders=[
            {
                "orpha_code": "558",
                "inheritance": ["Autosomal recessive"],
            }
        ],
    )

    def _fail_network(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("offline provider attempted network access")

    monkeypatch.setattr(socket, "create_connection", _fail_network)
    monkeypatch.setattr(urllib.request, "urlopen", _fail_network)

    variant = _variant(
        variant_name="synthetic:variant:100",
        condition="Prior condition",
        inheritance="Prior inheritance",
        evidence_sources=["Prior evidence"],
    )
    original = variant.model_copy(deep=True)

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        result = provider.annotate(variant)

    assert result is not None
    assert result is not variant
    assert variant == original
    assert result.classification == VariantClassification.PATHOGENIC
    assert result.gene == "CFTR"
    assert result.condition == "Synthetic condition"
    assert result.inheritance == "Autosomal recessive"
    assert result.variant_name == "synthetic:variant:100"
    assert result.evidence_sources == [
        "ClinVar variant_summary: synthetic_variant_summary.tsv "
        f"(indexed {index.info.indexed_at})",
        "ClinVar VariationID 4242",
        "ClinVar review status: practice guideline (4 star)",
        "ClinVar last evaluated 2024-05-06",
        "Orphadata inheritance via Orphanet ID 558 for condition "
        "'Synthetic condition'",
    ]


def test_offline_provider_normalizes_chromosome_prefix_and_trimmed_alleles(
    tmp_path: Path,
) -> None:
    index = _build(
        tmp_path,
        [
            _row(
                pos=101,
                ref="GAT",
                alt="GAC",
                Chromosome="chr7",
                GeneSymbol="CFTR",
                ClinicalSignificance="Benign",
                PhenotypeList="Synthetic condition",
            )
        ],
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        from_prefixed_and_trimmed = provider.annotate(
            _variant(
                chromosome="chr7",
                position=101,
                reference="GAT",
                alternate="GAC",
            )
        )
        from_normalized_lowercase = provider.annotate(
            _variant(
                chromosome="7",
                position=103,
                reference="t",
                alternate="c",
            )
        )

    assert from_prefixed_and_trimmed is not None
    assert from_normalized_lowercase is not None
    assert (
        from_prefixed_and_trimmed.classification
        == VariantClassification.BENIGN
    )
    assert from_normalized_lowercase.classification == (
        VariantClassification.BENIGN
    )
    assert from_prefixed_and_trimmed.gene == "CFTR"
    assert from_normalized_lowercase.gene == "CFTR"


def test_offline_provider_exact_lookup_no_near_misses_or_wrong_assembly(
    tmp_path: Path,
) -> None:
    index = _build(
        tmp_path,
        [
            _row(
                pos=200,
                ref="A",
                alt="G",
                Assembly="GRCh38",
                Chromosome="7",
                GeneSymbol="CFTR",
            )
        ],
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as grch38_provider:
        assert (
            grch38_provider.annotate(
                _variant(position=201, reference="A", alternate="G")
            )
            is None
        )
        assert (
            grch38_provider.annotate(
                _variant(position=200, reference="T", alternate="G")
            )
            is None
        )
        assert (
            grch38_provider.annotate(
                _variant(position=200, reference="A", alternate="C")
            )
            is None
        )
        assert (
            grch38_provider.annotate(
                _variant(chromosome="", position=200)
            )
            is None
        )
        assert (
            grch38_provider.annotate(
                _variant(position=None, reference="A", alternate="G")
            )
            is None
        )
        assert (
            grch38_provider.annotate(
                _variant(position=200, reference="Z", alternate="G")
            )
            is None
        )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh37",
    ) as grch37_provider:
        assert (
            grch37_provider.annotate(
                _variant(position=200, reference="A", alternate="G")
            )
            is None
        )


@pytest.mark.parametrize(
    ("raw_significance", "expected", "expected_note"),
    [
        ("pathogenic", VariantClassification.PATHOGENIC, None),
        (
            "  likely pathogenic  ",
            VariantClassification.LIKELY_PATHOGENIC,
            None,
        ),
        (
            "pathogenic/likely pathogenic",
            VariantClassification.LIKELY_PATHOGENIC,
            None,
        ),
        ("benign", VariantClassification.BENIGN, None),
        ("Likely benign", VariantClassification.LIKELY_BENIGN, None),
        (
            "benign/likely benign",
            VariantClassification.LIKELY_BENIGN,
            None,
        ),
        ("Uncertain significance", VariantClassification.VUS, None),
        (
            "Conflicting interpretations of pathogenicity",
            VariantClassification.VUS,
            "ClinVar reports conflicting classifications",
        ),
        (
            "conflicting classifications of pathogenicity",
            VariantClassification.VUS,
            "ClinVar reports conflicting classifications",
        ),
        (
            "Pathogenic, risk factor",
            VariantClassification.PATHOGENIC,
            None,
        ),
        (
            "risk factor, Pathogenic",
            VariantClassification.UNKNOWN,
            "ClinVar clinical significance has multiple values: "
            "risk factor, Pathogenic",
        ),
        (
            "risk factor",
            VariantClassification.UNKNOWN,
            "ClinVar clinical significance: risk factor",
        ),
        (
            "not provided",
            VariantClassification.UNKNOWN,
            "ClinVar clinical significance: not provided",
        ),
    ],
)
def test_offline_provider_classification_mapping(
    tmp_path: Path,
    raw_significance: str,
    expected: VariantClassification,
    expected_note: str | None,
) -> None:
    index = _build(
        tmp_path,
        [
            _row(
                pos=1000,
                ref="A",
                alt="G",
                ClinicalSignificance=raw_significance,
                GeneSymbol="CFTR",
                PhenotypeList="Synthetic condition",
            )
        ],
        index_name="classification.sqlite",
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        result = provider.annotate(
            _variant(position=1000, reference="A", alternate="G")
        )

    assert result is not None
    assert result.classification == expected
    if expected_note is not None:
        assert expected_note in result.evidence_sources
    else:
        assert not any(
            "ClinVar reports conflicting classifications" in source
            or "ClinVar clinical significance" in source
            for source in result.evidence_sources
        )


@pytest.mark.parametrize(
    ("raw_review", "stars"),
    [
        ("practice guideline", 4),
        ("reviewed by expert panel", 3),
        (
            "criteria provided, multiple submitters, no conflicts",
            2,
        ),
        ("criteria provided, single submitter", 1),
        ("criteria provided, conflicting classifications", 1),
        ("no assertion criteria provided", 0),
        ("some other status", 0),
        ("", 0),
        (None, 0),
    ],
)
def test_review_star_level_mapping(
    raw_review: str | None,
    stars: int,
) -> None:
    assert review_star_level(raw_review) == stars


def test_offline_provider_review_evidence_and_omitted_dates(
    tmp_path: Path,
) -> None:
    rows = [
        _row(
            pos=1100,
            ReviewStatus="practice guideline",
            LastEvaluated="2024-03-04",
            VariationID="1101",
        ),
        _row(
            pos=1101,
            ReviewStatus="reviewed by expert panel",
            LastEvaluated="-",
            VariationID="",
        ),
        _row(
            pos=1102,
            ReviewStatus="criteria provided, single submitter",
            LastEvaluated="",
            VariationID="1103",
        ),
        _row(
            pos=1103,
            ReviewStatus="no assertion criteria provided",
            LastEvaluated="2024-03-05",
            VariationID="1104",
        ),
    ]
    index = _build(tmp_path, rows)

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        guideline = provider.annotate(_variant(position=1100))
        expert = provider.annotate(_variant(position=1101))
        single = provider.annotate(_variant(position=1102))
        none_provided = provider.annotate(_variant(position=1103))

    assert guideline is not None
    assert expert is not None
    assert single is not None
    assert none_provided is not None
    assert (
        "ClinVar review status: practice guideline (4 star)"
        in guideline.evidence_sources
    )
    assert (
        "ClinVar last evaluated 2024-03-04"
        in guideline.evidence_sources
    )
    assert "ClinVar VariationID 1101" in guideline.evidence_sources

    assert (
        "ClinVar review status: reviewed by expert panel (3 star)"
        in expert.evidence_sources
    )
    assert not any(
        source.startswith("ClinVar last evaluated")
        for source in expert.evidence_sources
    )
    assert not any(
        source.startswith("ClinVar VariationID")
        for source in expert.evidence_sources
    )

    assert (
        "ClinVar review status: criteria provided, single submitter "
        "(1 star)" in single.evidence_sources
    )
    assert not any(
        source.startswith("ClinVar last evaluated")
        for source in single.evidence_sources
    )

    assert (
        "ClinVar review status: no assertion criteria provided "
        "(0 star)" in none_provided.evidence_sources
    )
    assert (
        "no assertion criteria provided"
        in none_provided.evidence_sources
    )
    assert (
        "ClinVar last evaluated 2024-03-05"
        in none_provided.evidence_sources
    )


def test_offline_provider_duplicate_rows_are_chosen_deterministically(
    tmp_path: Path,
) -> None:
    rows = [
        _row(
            pos=1200,
            VariationID="300",
            ReviewStatus="criteria provided, single submitter",
            LastEvaluated="2025-01-01",
            ClinicalSignificance="Benign",
        ),
        _row(
            pos=1200,
            VariationID="100",
            ReviewStatus="reviewed by expert panel",
            LastEvaluated="2020-01-01",
            ClinicalSignificance="Pathogenic",
        ),
        _row(
            pos=1200,
            VariationID="200",
            ReviewStatus="reviewed by expert panel",
            LastEvaluated="2024-01-01",
            ClinicalSignificance="Likely pathogenic",
        ),
        _row(
            pos=1210,
            VariationID="20",
            ReviewStatus="reviewed by expert panel",
            LastEvaluated="2024-01-01",
            ClinicalSignificance="Pathogenic",
        ),
        _row(
            pos=1210,
            VariationID="3",
            ReviewStatus="reviewed by expert panel",
            LastEvaluated="2024-01-01",
            ClinicalSignificance="Benign",
        ),
        _row(
            pos=1210,
            VariationID="100",
            ReviewStatus="reviewed by expert panel",
            LastEvaluated="2024-01-01",
            ClinicalSignificance="Likely benign",
        ),
    ]
    index = _build(tmp_path, rows)

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        first = provider.annotate(_variant(position=1200))
        second = provider.annotate(_variant(position=1200))
        lowest_id = provider.annotate(_variant(position=1210))

    assert first is not None
    assert second is not None
    assert lowest_id is not None
    assert first.classification == VariantClassification.LIKELY_PATHOGENIC
    assert "ClinVar VariationID 200" in first.evidence_sources
    assert (
        "2 alternative ClinVar record(s) at this coordinate"
        in first.evidence_sources
    )
    assert first.model_dump() == second.model_dump()

    assert lowest_id.classification == VariantClassification.BENIGN
    assert "ClinVar VariationID 3" in lowest_id.evidence_sources
    assert (
        "2 alternative ClinVar record(s) at this coordinate"
        in lowest_id.evidence_sources
    )


def test_offline_provider_gene_assignment_and_evidence_notes(
    tmp_path: Path,
) -> None:
    rows = [
        _row(pos=1300, GeneSymbol="CFTR;HBB"),
        _row(pos=1310, GeneSymbol="CFTR"),
        _row(pos=1320, GeneSymbol=""),
    ]
    index = _build(tmp_path, rows)

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        keeps_known = provider.annotate(
            _variant(gene="CFTR", position=1300)
        )
        keeps_other_present_symbol = provider.annotate(
            _variant(gene="HBB", position=1300)
        )
        missing_from_multi = provider.annotate(
            _variant(gene="OTHER", position=1300)
        )
        empty_with_multi = provider.annotate(
            _variant(gene="", position=1300)
        )
        unknown_with_multi = provider.annotate(
            _variant(gene="UNKNOWN", position=1300)
        )
        keeps_input_not_in_clinvar = provider.annotate(
            _variant(gene="HBB", position=1310)
        )
        fills_empty = provider.annotate(
            _variant(gene="", position=1310)
        )
        fills_unknown = provider.annotate(
            _variant(gene="UNKNOWN", position=1310)
        )
        fills_none = provider.annotate(
            _variant(gene="CFTR", position=1310).model_copy(
                update={"gene": None}
            )
        )
        keeps_when_clinvar_empty = provider.annotate(
            _variant(gene="HBB", position=1320)
        )
        empty_when_clinvar_empty = provider.annotate(
            _variant(gene="", position=1320)
        )

    assert keeps_known is not None
    assert keeps_other_present_symbol is not None
    assert missing_from_multi is not None
    assert empty_with_multi is not None
    assert unknown_with_multi is not None
    assert keeps_input_not_in_clinvar is not None
    assert fills_empty is not None
    assert fills_unknown is not None
    assert fills_none is not None
    assert keeps_when_clinvar_empty is not None
    assert empty_when_clinvar_empty is not None

    assert keeps_known.gene == "CFTR"
    assert not any(
        "not present in ClinVar GeneSymbol"
        in source
        for source in keeps_known.evidence_sources
    )
    assert keeps_other_present_symbol.gene == "HBB"
    assert not any(
        "not present in ClinVar GeneSymbol"
        in source
        for source in keeps_other_present_symbol.evidence_sources
    )
    assert missing_from_multi.gene == "OTHER"
    assert (
        "Input gene OTHER is not present in ClinVar GeneSymbol: "
        "CFTR;HBB" in missing_from_multi.evidence_sources
    )
    assert empty_with_multi.gene == ""
    assert (
        "ClinVar GeneSymbol has multiple candidates: CFTR;HBB"
        in empty_with_multi.evidence_sources
    )
    assert unknown_with_multi.gene == "UNKNOWN"
    assert (
        "ClinVar GeneSymbol has multiple candidates: CFTR;HBB"
        in unknown_with_multi.evidence_sources
    )
    assert keeps_input_not_in_clinvar.gene == "HBB"
    assert (
        "Input gene HBB is not present in ClinVar GeneSymbol: CFTR"
        in keeps_input_not_in_clinvar.evidence_sources
    )
    assert fills_empty.gene == "CFTR"
    assert fills_unknown.gene == "CFTR"
    assert fills_none.gene == "CFTR"
    assert keeps_when_clinvar_empty.gene == "HBB"
    assert (
        "Input gene HBB is not present in ClinVar GeneSymbol: (empty)"
        in keeps_when_clinvar_empty.evidence_sources
    )
    assert empty_when_clinvar_empty.gene == ""
    assert (
        "ClinVar GeneSymbol is empty; gene left unassigned"
        in empty_when_clinvar_empty.evidence_sources
    )


def test_offline_provider_condition_selection_and_dropped_placeholders(
    tmp_path: Path,
) -> None:
    rows = [
        _row(pos=1400, PhenotypeList="Synthetic condition A"),
        _row(pos=1410, PhenotypeList="Not provided"),
        _row(
            pos=1420,
            PhenotypeList=(
                "Synthetic condition B|Not specified|"
                "Synthetic condition C|Synthetic condition C"
            ),
        ),
        _row(
            pos=1430,
            PhenotypeList="Synthetic condition D|Synthetic condition E",
        ),
        _row(
            pos=1440,
            PhenotypeList="NOT PROVIDED|Synthetic condition F",
        ),
    ]
    index = _build(tmp_path, rows)

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        single = provider.annotate(_variant(position=1400))
        placeholder_only = provider.annotate(_variant(position=1410))
        multiple = provider.annotate(_variant(position=1420))
        multiple_two = provider.annotate(_variant(position=1430))
        dropped_prefix = provider.annotate(_variant(position=1440))

    assert single is not None
    assert placeholder_only is not None
    assert multiple is not None
    assert multiple_two is not None
    assert dropped_prefix is not None

    assert single.condition == "Synthetic condition A"
    assert not any(
        "other ClinVar conditions" in source
        for source in single.evidence_sources
    )

    assert placeholder_only.condition is None
    assert not any(
        "Synthetic" in source
        for source in placeholder_only.evidence_sources
    )

    assert multiple.condition == "Synthetic condition B"
    assert "Synthetic condition C" not in multiple.condition
    assert (
        "other ClinVar conditions: Synthetic condition C"
        in multiple.evidence_sources
    )
    assert (
        "other ClinVar conditions: Synthetic condition E"
        in multiple_two.evidence_sources
    )
    assert dropped_prefix.condition == "Synthetic condition F"
    assert not any(
        "other ClinVar conditions" in source
        for source in dropped_prefix.evidence_sources
    )


def test_offline_provider_inheritance_routes_agreement_ambiguity_and_missing(
    tmp_path: Path,
) -> None:
    rows = [
        _row(pos=1500, PhenotypeIDS="Orphanet:558"),
        _row(
            pos=1510,
            PhenotypeIDS="MedGen:C1|ORPHA:558|orphanet:559",
        ),
        _row(
            pos=1520,
            PhenotypeList="CFTR-related disorder",
            PhenotypeIDS="",
        ),
        _row(
            pos=1530,
            PhenotypeList="GENE-AGREE-related disease",
            PhenotypeIDS="",
            GeneSymbol="CFTR",
        ),
        _row(
            pos=1540,
            PhenotypeList="GENE-AGREE-related syndrome",
            PhenotypeIDS="Orphanet:652",
            GeneSymbol="CFTR",
        ),
        _row(
            pos=1550,
            PhenotypeList="NOLINKEDGENE-related condition",
            PhenotypeIDS="",
            GeneSymbol="CFTR",
        ),
        _row(
            pos=1560,
            PhenotypeList="NOLINKEDGENE-related disorder",
            PhenotypeIDS="Orphanet:888",
            GeneSymbol="CFTR",
        ),
        _row(
            pos=1570,
            PhenotypeList="GENERAW-related disorder",
            PhenotypeIDS="",
            GeneSymbol="CFTR",
        ),
    ]
    index = _build(
        tmp_path,
        rows,
        gene_disorders=[
            {
                "orpha_code": "558",
                "associations": [
                    {
                        "type": "Disease-causing germline mutation(s) in",
                        "symbols": ["CFTR"],
                    }
                ],
            },
            {
                "orpha_code": "777",
                "associations": [
                    {
                        "type": "Disease-causing germline mutation(s) in",
                        "symbols": ["CFTR"],
                    }
                ],
            },
            {
                "orpha_code": "880",
                "associations": [
                    {
                        "type": "Disease-causing germline mutation(s) in",
                        "symbols": ["CFTR"],
                    }
                ],
            },
            {
                "orpha_code": "999",
                "associations": [
                    {
                        "type": "Modifier",
                        "symbols": ["CFTR", "GENE_AGREE"],
                    }
                ],
            },
            {
                "orpha_code": "650",
                "associations": [
                    {
                        "type": "Disease-causing germline mutation(s) in",
                        "symbols": ["GENE_AGREE"],
                    }
                ],
            },
            {
                "orpha_code": "651",
                "associations": [
                    {
                        "type": "Disease-causing germline mutation(s) in",
                        "symbols": ["GENE_AGREE"],
                    }
                ],
            },
            {
                "orpha_code": "700",
                "associations": [
                    {
                        "type": "Disease-causing germline mutation(s) in",
                        "symbols": ["GENE_RAW"],
                    }
                ],
            },
        ],
        inheritance_disorders=[
            {
                "orpha_code": "558",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "559",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "777",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "880",
                "inheritance": ["Autosomal dominant"],
            },
            {
                "orpha_code": "999",
                "inheritance": ["Mitochondrial"],
            },
            {
                "orpha_code": "650",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "651",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "652",
                "inheritance": [],
            },
            {
                "orpha_code": "700",
                "inheritance": ["X-linked recessive"],
            },
        ],
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        via_single_id = provider.annotate(
            _variant(gene="CFTR", position=1500)
        )
        via_multiple_ids = provider.annotate(
            _variant(gene="CFTR", position=1510)
        )
        gene_level_ambiguous = provider.annotate(
            _variant(
                gene="CFTR",
                position=1520,
                inheritance="Prior inheritance",
            )
        )
        gene_level_agree = provider.annotate(
            _variant(gene="GENE_AGREE", position=1530)
        )
        fallback_from_missing_id_to_gene = provider.annotate(
            _variant(gene="GENE_AGREE", position=1540)
        )
        no_entry_gene = provider.annotate(
            _variant(gene="NO_LINKED_GENE", position=1550)
        )
        no_entry_id_or_gene = provider.annotate(
            _variant(gene="NO_LINKED_GENE", position=1560)
        )
        raw_orphadata_name = provider.annotate(
            _variant(gene="GENE_RAW", position=1570)
        )

    assert via_single_id is not None
    assert via_multiple_ids is not None
    assert gene_level_ambiguous is not None
    assert gene_level_agree is not None
    assert fallback_from_missing_id_to_gene is not None
    assert no_entry_gene is not None
    assert no_entry_id_or_gene is not None
    assert raw_orphadata_name is not None

    assert via_single_id.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via Orphanet ID 558 for condition "
        "'Synthetic condition'"
        in via_single_id.evidence_sources
    )
    assert not any(
        "gene-level" in source
        for source in via_single_id.evidence_sources
    )

    assert via_multiple_ids.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via Orphanet ID 558, 559 for condition "
        "'Synthetic condition'"
        in via_multiple_ids.evidence_sources
    )

    assert gene_level_ambiguous.inheritance is None
    assert any(
        "Orphadata inheritance via gene-level: ambiguous inheritance "
        "values:" in source
        and "Autosomal dominant" in source
        and "Autosomal recessive" in source
        for source in gene_level_ambiguous.evidence_sources
    )
    assert not any(
        "Mitochondrial" in source
        for source in gene_level_ambiguous.evidence_sources
    )

    assert gene_level_agree.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via gene-level "
        "(all linked disorders agree)" in gene_level_agree.evidence_sources
    )

    assert (
        fallback_from_missing_id_to_gene.inheritance
        == "Autosomal recessive"
    )
    assert (
        "Orphadata inheritance via gene-level "
        "(all linked disorders agree)"
        in fallback_from_missing_id_to_gene.evidence_sources
    )

    assert no_entry_gene.inheritance is None
    assert (
        "Orphadata inheritance: no Orphadata entry for gene "
        "NO_LINKED_GENE" in no_entry_gene.evidence_sources
    )
    assert no_entry_id_or_gene.inheritance is None
    assert (
        "Orphadata inheritance: no Orphadata entry for Orphanet ID 888 "
        "or gene NO_LINKED_GENE"
        in no_entry_id_or_gene.evidence_sources
    )

    assert raw_orphadata_name.inheritance == "X-linked recessive"
    assert (
        "Orphadata inheritance via gene-level "
        "(all linked disorders agree)"
        in raw_orphadata_name.evidence_sources
    )


def test_offline_provider_real_structure_gene_level_inheritance_fallback(
    tmp_path: Path,
) -> None:
    rows = [
        _row(
            pos=1700,
            PhenotypeList="AGREE-related disorder",
            PhenotypeIDS="",
            GeneSymbol="AGREE",
        ),
        _row(
            pos=1710,
            PhenotypeList="CONFLICT-related disorder",
            PhenotypeIDS="",
            GeneSymbol="CONFLICT",
        ),
    ]
    disease_causing = "Disease-causing germline mutation(s) in"
    index = build_synthetic_index(
        tmp_path,
        rows,
        gene_disorders=[
            {
                "orpha_code": "501",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["AGREE"],
                    }
                ],
            },
            {
                "orpha_code": "502",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["AGREE"],
                    }
                ],
            },
            {
                "orpha_code": "601",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["CONFLICT"],
                    }
                ],
            },
            {
                "orpha_code": "602",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["CONFLICT"],
                    }
                ],
            },
        ],
        inheritance_disorders=[
            {
                "orpha_code": "501",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "502",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "601",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "602",
                "inheritance": ["Autosomal dominant"],
            },
        ],
        real_structure=True,
        index_name="real_structure_provider.sqlite",
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        agreeing = provider.annotate(
            _variant(gene="AGREE", position=1700)
        )
        conflicting = provider.annotate(
            _variant(gene="CONFLICT", position=1710)
        )

    assert agreeing is not None
    assert conflicting is not None
    assert agreeing.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via gene-level "
        "(all linked disorders agree)" in agreeing.evidence_sources
    )
    assert conflicting.inheritance is None
    assert any(
        "Orphadata inheritance via gene-level: ambiguous inheritance "
        "values:" in source
        and "Autosomal dominant" in source
        and "Autosomal recessive" in source
        for source in conflicting.evidence_sources
    )


def test_offline_provider_pairs_conditions_with_own_orpha_ids(
    tmp_path: Path,
) -> None:
    disease_causing = "Disease-causing germline mutation(s) in"
    rows = [
        _row(
            pos=1800,
            GeneSymbol="HPS3",
            PhenotypeList=(
                "Hepatocellular carcinoma|"
                "Hermansky-Pudlak syndrome 3"
            ),
            PhenotypeIDS=(
                "MedGen:C0,OMIM:114550|"
                "MedGen:C1,OMIM:614072,Orphanet:9002"
            ),
        ),
        _row(
            pos=1810,
            GeneSymbol="HPS3",
            PhenotypeList="Synthetic single phenotype",
            PhenotypeIDS="Orphanet:9002",
        ),
    ]
    index = _build(
        tmp_path,
        rows,
        gene_disorders=[
            {
                "orpha_code": "9002",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["HPS3"],
                    }
                ],
            }
        ],
        inheritance_disorders=[
            {
                "orpha_code": "9002",
                "inheritance": ["Autosomal recessive"],
            }
        ],
        index_name="paired_conditions.sqlite",
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        paired = provider.annotate(
            _variant(gene="HPS3", position=1800)
        )
        single = provider.annotate(
            _variant(gene="HPS3", position=1810)
        )

    assert paired is not None
    assert single is not None
    assert paired.condition == "Hermansky-Pudlak syndrome 3"
    assert paired.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via Orphanet ID 9002 for condition "
        "'Hermansky-Pudlak syndrome 3'"
        in paired.evidence_sources
    )
    assert (
        "other ClinVar conditions: Hepatocellular carcinoma"
        in paired.evidence_sources
    )
    assert not any(
        "gene-level" in source
        for source in paired.evidence_sources
    )

    assert single.condition == "Synthetic single phenotype"
    assert single.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via Orphanet ID 9002 for condition "
        "'Synthetic single phenotype'"
        in single.evidence_sources
    )
    assert not any(
        "other ClinVar conditions" in source
        for source in single.evidence_sources
    )


def test_offline_provider_aligned_conditions_agree_conflict_and_fallback(
    tmp_path: Path,
) -> None:
    disease_causing = "Disease-causing germline mutation(s) in"
    rows = [
        _row(
            pos=1820,
            GeneSymbol="GENEC",
            PhenotypeList="Condition C1|Condition C2",
            PhenotypeIDS="Orphanet:9101,MedGen:C1|Orphanet:9102",
        ),
        _row(
            pos=1830,
            GeneSymbol="GENED",
            PhenotypeList="Condition D1|Condition D2",
            PhenotypeIDS="Orphanet:9201|Orphanet:9202",
        ),
        _row(
            pos=1835,
            GeneSymbol="GENEM",
            PhenotypeList="Condition M1|Condition M2",
            PhenotypeIDS="Orphanet:9301|Orphanet:9302",
        ),
        _row(
            pos=1840,
            GeneSymbol="GENEE",
            PhenotypeList="GENEE-related disorder",
            PhenotypeIDS="MedGen:C5",
        ),
    ]
    index = _build(
        tmp_path,
        rows,
        gene_disorders=[
            {
                "orpha_code": "9101",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENEC"],
                    }
                ],
            },
            {
                "orpha_code": "9201",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENED"],
                    }
                ],
            },
            {
                "orpha_code": "9401",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENEE"],
                    }
                ],
            },
        ],
        inheritance_disorders=[
            {
                "orpha_code": "9101",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "9102",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "9201",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "9202",
                "inheritance": ["Autosomal dominant"],
            },
            {
                "orpha_code": "9301",
                "inheritance": [
                    "Autosomal dominant",
                    "Autosomal recessive",
                ],
            },
            {
                "orpha_code": "9302",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "9401",
                "inheritance": ["Autosomal recessive"],
            },
        ],
        index_name="aligned_conditions.sqlite",
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        agreeing = provider.annotate(
            _variant(gene="GENEC", position=1820)
        )
        conflicting = provider.annotate(
            _variant(gene="GENED", position=1830)
        )
        multiple_values = provider.annotate(
            _variant(gene="GENEM", position=1835)
        )
        fallback = provider.annotate(
            _variant(gene="GENEE", position=1840)
        )

    assert agreeing is not None
    assert conflicting is not None
    assert multiple_values is not None
    assert fallback is not None

    assert agreeing.condition == "Condition C1"
    assert agreeing.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via Orphanet ID 9101 for condition "
        "'Condition C1'"
        in agreeing.evidence_sources
    )
    assert (
        "other ClinVar conditions: Condition C2"
        in agreeing.evidence_sources
    )

    assert conflicting.condition == "Condition D1"
    assert conflicting.inheritance is None
    assert (
        "ambiguous inheritance values across conditions: "
        "Condition D1: Autosomal recessive; "
        "Condition D2: Autosomal dominant"
        in conflicting.evidence_sources
    )
    assert not any(
        "gene-level" in source
        for source in conflicting.evidence_sources
    )

    assert multiple_values.condition == "Condition M1"
    assert multiple_values.inheritance is None
    assert (
        "ambiguous inheritance values across conditions: "
        "Condition M1: Autosomal dominant, Autosomal recessive; "
        "Condition M2: Autosomal recessive"
        in multiple_values.evidence_sources
    )

    assert fallback.condition == "GENEE-related disorder"
    assert fallback.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via gene-level "
        "(all linked disorders agree)"
        in fallback.evidence_sources
    )


def test_offline_provider_unaligned_multiple_conditions_skip_inheritance(
    tmp_path: Path,
) -> None:
    disease_causing = "Disease-causing germline mutation(s) in"
    rows = [
        _row(
            pos=1850,
            GeneSymbol="GENEF",
            PhenotypeList="Condition F1|Condition F2",
            PhenotypeIDS="Orphanet:9501,Orphanet:9502",
        )
    ]
    index = _build(
        tmp_path,
        rows,
        gene_disorders=[
            {
                "orpha_code": "9501",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENEF"],
                    }
                ],
            }
        ],
        inheritance_disorders=[
            {
                "orpha_code": "9501",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "9502",
                "inheritance": ["Autosomal recessive"],
            },
        ],
        index_name="unaligned_conditions.sqlite",
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        result = provider.annotate(
            _variant(gene="GENEF", position=1850)
        )

    assert result is not None
    assert result.condition == "Condition F1"
    assert result.inheritance is None
    assert (
        "PhenotypeList and PhenotypeIDS could not be paired; "
        "inheritance not assigned"
        in result.evidence_sources
    )
    assert (
        "other ClinVar conditions: Condition F2"
        in result.evidence_sources
    )
    assert not any(
        "Orphadata inheritance" in source
        for source in result.evidence_sources
    )


def test_offline_provider_unaligned_single_condition_uses_ids_when_available(
    tmp_path: Path,
) -> None:
    rows = [
        _row(
            pos=1855,
            GeneSymbol="GENEF2",
            PhenotypeList="Condition F3|Not specified",
            PhenotypeIDS="Orphanet:9503|Orphanet:9504|MedGen:C8",
        )
    ]
    index = _build(
        tmp_path,
        rows,
        inheritance_disorders=[
            {
                "orpha_code": "9503",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "9504",
                "inheritance": ["Autosomal recessive"],
            },
        ],
        index_name="unaligned_single_condition.sqlite",
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        result = provider.annotate(
            _variant(gene="GENEF2", position=1855)
        )

    assert result is not None
    assert result.condition == "Condition F3"
    assert result.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via Orphanet ID 9503, 9504 for condition "
        "'Condition F3'"
        in result.evidence_sources
    )
    assert not any(
        "could not be paired" in source
        for source in result.evidence_sources
    )
    assert not any(
        "other ClinVar conditions" in source
        for source in result.evidence_sources
    )


def test_offline_provider_placeholders_dropped_with_paired_ids(
    tmp_path: Path,
) -> None:
    disease_causing = "Disease-causing germline mutation(s) in"
    rows = [
        _row(
            pos=1860,
            GeneSymbol="GENEG",
            PhenotypeList="Condition G1|Not specified|Condition G2",
            PhenotypeIDS=(
                "Orphanet:9601|Orphanet:9602|MedGen:C9"
            ),
        )
    ]
    index = _build(
        tmp_path,
        rows,
        gene_disorders=[
            {
                "orpha_code": "9601",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENEG"],
                    }
                ],
            }
        ],
        inheritance_disorders=[
            {
                "orpha_code": "9601",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "9602",
                "inheritance": ["Autosomal dominant"],
            },
        ],
        index_name="placeholder_alignment.sqlite",
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        result = provider.annotate(
            _variant(gene="GENEG", position=1860)
        )

    assert result is not None
    assert result.condition == "Condition G1"
    assert result.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via Orphanet ID 9601 for condition "
        "'Condition G1'"
        in result.evidence_sources
    )
    assert (
        "other ClinVar conditions: Condition G2"
        in result.evidence_sources
    )
    assert not any(
        "Not specified" in source
        for source in result.evidence_sources
    )
    assert not any(
        "Autosomal dominant" in source
        for source in result.evidence_sources
    )


def test_offline_provider_semicolon_grouped_conditions_pair_ids_and_dedupe(
    tmp_path: Path,
) -> None:
    disease_causing = "Disease-causing germline mutation(s) in"
    rows = [
        _row(
            pos=1900,
            GeneSymbol="GENEA",
            PhenotypeList="Condition A1;Not provided;Condition A2",
            PhenotypeIDS=(
                "MedGen:C1;MedGen:C2;Orphanet:9701"
            ),
        ),
        _row(
            pos=1910,
            GeneSymbol="GENEA",
            PhenotypeList="Condition D;Not specified|condition d",
            PhenotypeIDS=(
                "Orphanet:9701;MedGen:C3|Orphanet:9702"
            ),
        ),
    ]
    index = _build(
        tmp_path,
        rows,
        gene_disorders=[
            {
                "orpha_code": "9701",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENEA"],
                    }
                ],
            },
            {
                "orpha_code": "9702",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENEA"],
                    }
                ],
            },
        ],
        inheritance_disorders=[
            {
                "orpha_code": "9701",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "9702",
                "inheritance": ["Autosomal recessive"],
            },
        ],
        index_name="semicolon_grouped.sqlite",
    )
    variant = _variant(
        gene="GENEA",
        position=1900,
        condition="Prior condition",
        inheritance="Prior inheritance",
        evidence_sources=["Prior evidence"],
    )
    original = variant.model_copy(deep=True)

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        grouped = provider.annotate(variant)
        grouped_again = provider.annotate(variant)
        deduped = provider.annotate(
            _variant(gene="GENEA", position=1910)
        )

    assert grouped is not None
    assert grouped_again is not None
    assert deduped is not None
    assert grouped == grouped_again
    assert variant == original
    assert grouped.condition == "Condition A2"
    assert ";" not in str(grouped.condition)
    assert "|" not in str(grouped.condition)
    assert grouped.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via Orphanet ID 9701 for condition "
        "'Condition A2'"
        in grouped.evidence_sources
    )
    assert (
        "other ClinVar conditions: Condition A1"
        in grouped.evidence_sources
    )
    assert not any(
        "Not provided" in source
        for source in grouped.evidence_sources
    )

    assert deduped.condition == "Condition D"
    assert deduped.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via Orphanet ID 9701, 9702 for "
        "condition 'Condition D'"
        in deduped.evidence_sources
    )
    assert not any(
        "other ClinVar conditions" in source
        for source in deduped.evidence_sources
    )


def test_offline_provider_semicolon_grouped_conditions_conflict_is_ambiguous(
    tmp_path: Path,
) -> None:
    rows = [
        _row(
            pos=1920,
            GeneSymbol="GENEB",
            PhenotypeList="Condition B1;Condition B2",
            PhenotypeIDS="Orphanet:9711;Orphanet:9712",
        )
    ]
    index = _build(
        tmp_path,
        rows,
        inheritance_disorders=[
            {
                "orpha_code": "9711",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "9712",
                "inheritance": ["Autosomal dominant"],
            },
        ],
        index_name="semicolon_conflict.sqlite",
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        result = provider.annotate(
            _variant(gene="GENEB", position=1920)
        )

    assert result is not None
    assert result.condition == "Condition B1"
    assert result.inheritance is None
    assert (
        "ambiguous inheritance values across conditions: "
        "Condition B1: Autosomal recessive; "
        "Condition B2: Autosomal dominant"
        in result.evidence_sources
    )
    assert (
        "other ClinVar conditions: Condition B2"
        in result.evidence_sources
    )
    assert not any(
        "Orphadata inheritance via gene-level" in source
        for source in result.evidence_sources
    )


def test_offline_provider_semicolon_count_mismatch_is_unpaired(
    tmp_path: Path,
) -> None:
    disease_causing = "Disease-causing germline mutation(s) in"
    rows = [
        _row(
            pos=1930,
            GeneSymbol="GENEC",
            PhenotypeList="Named condition C1;Named condition C2",
            PhenotypeIDS="Orphanet:9721",
        )
    ]
    index = _build(
        tmp_path,
        rows,
        gene_disorders=[
            {
                "orpha_code": "9721",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENEC"],
                    }
                ],
            }
        ],
        inheritance_disorders=[
            {
                "orpha_code": "9721",
                "inheritance": ["Autosomal recessive"],
            }
        ],
        index_name="semicolon_mismatch.sqlite",
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        result = provider.annotate(
            _variant(gene="GENEC", position=1930)
        )

    assert result is not None
    assert result.condition == "Named condition C1"
    assert result.inheritance is None
    assert (
        "condition/id lists could not be paired for one ClinVar record"
        in result.evidence_sources
    )
    assert (
        "No Orphadata inheritance found for condition "
        "'Named condition C1'; gene-level inference not applied to a "
        "named condition."
        in result.evidence_sources
    )
    assert (
        "other ClinVar conditions: Named condition C2"
        in result.evidence_sources
    )
    assert not any(
        "Orphadata inheritance via gene-level" in source
        for source in result.evidence_sources
    )
    assert not any(
        "Autosomal recessive" in source
        for source in result.evidence_sources
    )


def test_offline_provider_named_condition_without_link_skips_gene_fallback(
    tmp_path: Path,
) -> None:
    disease_causing = "Disease-causing germline mutation(s) in"
    rows = [
        _row(
            pos=1940,
            GeneSymbol="HPS3",
            PhenotypeList="Hepatocellular carcinoma",
            PhenotypeIDS="MedGen:C0,OMIM:114550",
        ),
        _row(
            pos=1950,
            GeneSymbol="HPS3",
            PhenotypeList="Hepatocellular carcinoma",
            PhenotypeIDS="Orphanet:9003",
        ),
    ]
    index = _build(
        tmp_path,
        rows,
        gene_disorders=[
            {
                "orpha_code": "9002",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["HPS3"],
                    }
                ],
            },
            {
                "orpha_code": "9003",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["HPS3"],
                    }
                ],
            },
        ],
        inheritance_disorders=[
            {
                "orpha_code": "9002",
                "inheritance": ["Autosomal recessive"],
            }
        ],
        index_name="named_condition_no_link.sqlite",
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        named_without_ids = provider.annotate(
            _variant(gene="HPS3", position=1940)
        )
        named_with_unusable_id = provider.annotate(
            _variant(gene="HPS3", position=1950)
        )

    expected_evidence = (
        "No Orphadata inheritance found for condition "
        "'Hepatocellular carcinoma'; gene-level inference not applied "
        "to a named condition."
    )
    assert named_without_ids is not None
    assert named_with_unusable_id is not None
    for result in (named_without_ids, named_with_unusable_id):
        assert result.condition == "Hepatocellular carcinoma"
        assert result.inheritance is None
        assert expected_evidence in result.evidence_sources
        assert not any(
            "Orphadata inheritance via gene-level" in source
            for source in result.evidence_sources
        )
        assert not any(
            "all linked disorders agree" in source
            for source in result.evidence_sources
        )


def test_offline_provider_generic_labels_use_gene_level_fallback(
    tmp_path: Path,
) -> None:
    disease_causing = "Disease-causing germline mutation(s) in"
    rows = [
        _row(
            pos=1960,
            GeneSymbol="GENEJ",
            PhenotypeList="GENEJ-related disorder",
            PhenotypeIDS="",
        ),
        _row(
            pos=1965,
            GeneSymbol="GENEJ",
            PhenotypeList="GENEJ-related disease",
            PhenotypeIDS="Orphanet:9802",
        ),
        _row(
            pos=1970,
            GeneSymbol="GENEK",
            PhenotypeList="genek-related syndrome",
            PhenotypeIDS="",
        ),
    ]
    index = _build(
        tmp_path,
        rows,
        gene_disorders=[
            {
                "orpha_code": "9801",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENEJ"],
                    }
                ],
            },
            {
                "orpha_code": "9802",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENEJ"],
                    }
                ],
            },
            {
                "orpha_code": "9811",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENEK"],
                    }
                ],
            },
            {
                "orpha_code": "9812",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENEK"],
                    }
                ],
            },
        ],
        inheritance_disorders=[
            {
                "orpha_code": "9801",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "9811",
                "inheritance": ["Autosomal recessive"],
            },
            {
                "orpha_code": "9812",
                "inheritance": ["Autosomal dominant"],
            },
        ],
        index_name="generic_gene_level.sqlite",
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        generic_agree = provider.annotate(
            _variant(gene="GENEJ", position=1960)
        )
        generic_unusable_id = provider.annotate(
            _variant(gene="GENEJ", position=1965)
        )
        generic_ambiguous = provider.annotate(
            _variant(gene="GENEK", position=1970)
        )

    assert generic_agree is not None
    assert generic_unusable_id is not None
    assert generic_ambiguous is not None
    for result in (generic_agree, generic_unusable_id):
        assert result.inheritance == "Autosomal recessive"
        assert (
            "Orphadata inheritance via gene-level "
            "(all linked disorders agree)"
            in result.evidence_sources
        )
    assert generic_agree.condition == "GENEJ-related disorder"
    assert generic_unusable_id.condition == "GENEJ-related disease"

    assert generic_ambiguous.condition == "genek-related syndrome"
    assert generic_ambiguous.inheritance is None
    assert any(
        "Orphadata inheritance via gene-level: ambiguous inheritance "
        "values:" in source
        and "Autosomal dominant" in source
        and "Autosomal recessive" in source
        for source in generic_ambiguous.evidence_sources
    )


def test_offline_provider_placeholder_only_condition_uses_gene_fallback(
    tmp_path: Path,
) -> None:
    disease_causing = "Disease-causing germline mutation(s) in"
    rows = [
        _row(
            pos=1980,
            GeneSymbol="GENEL",
            PhenotypeList="Not provided|Not specified",
            PhenotypeIDS="MedGen:C1|MedGen:C2",
        )
    ]
    index = _build(
        tmp_path,
        rows,
        gene_disorders=[
            {
                "orpha_code": "9901",
                "associations": [
                    {
                        "type": disease_causing,
                        "symbols": ["GENEL"],
                    }
                ],
            }
        ],
        inheritance_disorders=[
            {
                "orpha_code": "9901",
                "inheritance": ["Autosomal recessive"],
            }
        ],
        index_name="placeholder_only.sqlite",
    )

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as provider:
        result = provider.annotate(
            _variant(gene="GENEL", position=1980)
        )

    assert result is not None
    assert result.condition is None
    assert result.inheritance == "Autosomal recessive"
    assert (
        "Orphadata inheritance via gene-level "
        "(all linked disorders agree)"
        in result.evidence_sources
    )
    assert not any(
        "other ClinVar conditions" in source
        for source in result.evidence_sources
    )
    assert not any(
        "Not provided" in source or "Not specified" in source
        for source in result.evidence_sources
    )


def test_offline_provider_index_validation_read_only_and_lifecycle(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "does_not_exist.sqlite"
    with pytest.raises(FileNotFoundError):
        OfflineAnnotationProvider(missing, "GRCh38")

    unrelated = tmp_path / "unrelated.sqlite"
    with sqlite3.connect(unrelated) as connection:
        connection.execute("CREATE TABLE unrelated (x TEXT)")
    with pytest.raises(ValueError, match="missing required table"):
        OfflineAnnotationProvider(unrelated, "GRCh38")

    index = _build(
        tmp_path,
        [
            _row(pos=1600, GeneSymbol="CFTR"),
            _row(pos=1610, GeneSymbol="CFTR"),
        ],
        index_name="readonly.sqlite",
    )

    with sqlite3.connect(index.index_path) as connection:
        connection.execute(
            "UPDATE metadata SET value = '999' WHERE key = 'schema_version'"
        )
    with pytest.raises(ValueError, match="schema version mismatch"):
        OfflineAnnotationProvider(index.index_path, "GRCh38")

    with sqlite3.connect(index.index_path) as connection:
        connection.execute(
            """
            UPDATE metadata
            SET value = '1'
            WHERE key = 'schema_version'
            """
        )

    provider = OfflineAnnotationProvider(index.index_path, "GRCh38")
    first = provider.annotate(_variant(position=1600))
    second = provider.annotate(_variant(position=1610))
    assert first is not None
    assert second is not None
    assert provider._connection is not None
    with pytest.raises(sqlite3.OperationalError):
        provider._connection.execute(
            "INSERT INTO metadata (key, value) VALUES ('x', 'y')"
        )
    provider.close()
    provider.close()
    assert provider._connection is None
    with pytest.raises(RuntimeError):
        provider.annotate(_variant(position=1600))

    with OfflineAnnotationProvider(
        index.index_path,
        "GRCh38",
    ) as context_provider:
        assert context_provider._connection is not None
        assert (
            context_provider.annotate(_variant(position=1600))
            is not None
        )
    assert context_provider._connection is None
