from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from app.modules.consanguinity.reference_index import (
    ASSUMED_GENE_XML_ELEMENTS,
    ASSUMED_INHERITANCE_XML_ELEMENTS,
    SCHEMA_VERSION,
    build_reference_index,
    main,
    read_index_info,
)
from app.modules.consanguinity.tests.synthetic_reference import (
    SYNTHETIC_CLINVAR_HEADER,
    build_synthetic_index,
    clinvar_row,
    write_clinvar_summary,
    write_orphadata_genes_xml,
    write_orphadata_inheritance_xml,
)


# All values in these fixtures are synthetic test data, not curated
# annotations. Coordinates and IDs are deliberately artificial.


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def test_build_reference_index_shuffled_headers_metadata_and_skips(
    tmp_path: Path,
) -> None:
    rows = [
        clinvar_row(
            Chromosome="chr7",
            PositionVCF="101",
            ReferenceAlleleVCF="GAT",
            AlternateAlleleVCF="GAC",
            GeneSymbol="CFTR;HBB",
            ClinicalSignificance="Pathogenic",
            PhenotypeList="Synthetic condition A",
            PhenotypeIDS="Orphanet:558",
            Assembly="GRCh38",
            VariationID="1001",
            ReviewStatus="practice guideline",
            LastEvaluated="2024-01-02",
        ),
        clinvar_row(
            Chromosome="11",
            PositionVCF="202",
            ReferenceAlleleVCF="A",
            AlternateAlleleVCF="G",
            GeneSymbol="HBB",
            ClinicalSignificance="Benign",
            PhenotypeList="Synthetic condition B",
            PhenotypeIDS="",
            Assembly="GRCh37",
            VariationID="1002",
            ReviewStatus="criteria provided, single submitter",
            LastEvaluated="2024-02-03",
        ),
        clinvar_row(
            Assembly="GRCh36",
            Chromosome="1",
            PositionVCF="303",
            ReferenceAlleleVCF="C",
            AlternateAlleleVCF="T",
        ),
        clinvar_row(
            Assembly="GRCh38",
            Chromosome="1",
            PositionVCF="na",
            ReferenceAlleleVCF="C",
            AlternateAlleleVCF="T",
        ),
        clinvar_row(
            Assembly="GRCh38",
            Chromosome="-",
            PositionVCF="404",
            ReferenceAlleleVCF="C",
            AlternateAlleleVCF="T",
        ),
        clinvar_row(
            Assembly="GRCh38",
            Chromosome="1",
            PositionVCF="505",
            ReferenceAlleleVCF="R",
            AlternateAlleleVCF="T",
        ),
        clinvar_row(
            Assembly="GRCh38",
            Chromosome="1",
            PositionVCF="606",
            ReferenceAlleleVCF="C",
            AlternateAlleleVCF="N",
        ),
        clinvar_row(
            Assembly="GRCh38",
            Chromosome="1",
            PositionVCF="0",
            ReferenceAlleleVCF="C",
            AlternateAlleleVCF="T",
        ),
    ]
    clinvar_path = write_clinvar_summary(
        tmp_path / "synthetic_variant_summary.tsv",
        rows,
    )
    genes_path = write_orphadata_genes_xml(
        tmp_path / "synthetic_genes.xml",
        [
            {
                "orpha_code": "558",
                "name": "Synthetic disorder",
                "associations": [
                    {
                        "type": "Disease-causing germline mutation(s) in",
                        "symbols": ["CFTR"],
                    }
                ],
            }
        ],
        namespace="http://example.test/orphadata",
    )
    inheritance_path = write_orphadata_inheritance_xml(
        tmp_path / "synthetic_inheritance.xml",
        [
            {
                "orpha_code": "558",
                "inheritance": ["Autosomal recessive"],
            }
        ],
        namespace="http://example.test/orphadata",
    )
    out_path = tmp_path / "reference.sqlite"
    progress_messages: list[str] = []

    info = build_reference_index(
        clinvar_path,
        genes_path,
        inheritance_path,
        out_path,
        progress=progress_messages.append,
    )

    assert out_path.is_file()
    assert info.index_path == str(out_path)
    assert info.schema_version == SCHEMA_VERSION
    assert info.clinvar_rows_total == 8
    assert info.clinvar_rows_indexed == 2
    assert info.clinvar_rows_skipped == 6
    assert info.clinvar_skipped == {
        "invalid_allele": 2,
        "invalid_position": 1,
        "missing_coordinate": 2,
        "unsupported_assembly": 1,
    }
    assert info.orphanet_gene_associations_indexed == 1
    assert info.orphanet_gene_associations_ignored == 0
    assert info.orphanet_inheritance_rows == 1
    assert info.source_files["clinvar"] == {
        "name": clinvar_path.name,
        "size": clinvar_path.stat().st_size,
        "sha256": _sha256(clinvar_path),
    }
    assert info.source_files["orphadata_genes"]["name"] == genes_path.name
    assert info.source_files["orphadata_genes"]["sha256"] == _sha256(
        genes_path
    )
    assert (
        info.source_files["orphadata_inheritance"]["name"]
        == inheritance_path.name
    )
    indexed_at = datetime.fromisoformat(info.indexed_at)
    assert indexed_at.tzinfo is not None
    assert indexed_at.utcoffset().total_seconds() == 0
    assert progress_messages
    assert list(tmp_path.glob(f".{out_path.name}.*.tmp")) == []

    with sqlite3.connect(out_path) as connection:
        connection.row_factory = sqlite3.Row
        stored = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM variants ORDER BY assembly"
            ).fetchall()
        ]
        metadata = {
            row["key"]: row["value"]
            for row in connection.execute(
                "SELECT key, value FROM metadata"
            ).fetchall()
        }
        gene_rows = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM gene_associations"
            ).fetchall()
        ]
        inheritance_rows = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM disorder_inheritance"
            ).fetchall()
        ]

    assert len(stored) == 2
    grch38 = next(row for row in stored if row["assembly"] == "GRCh38")
    assert (grch38["chrom"], grch38["pos"], grch38["ref"], grch38["alt"]) == (
        "7",
        103,
        "T",
        "C",
    )
    assert grch38["gene_symbol"] == "CFTR;HBB"
    assert grch38["clinical_significance"] == "Pathogenic"
    assert grch38["phenotype_list"] == "Synthetic condition A"
    assert grch38["phenotype_ids"] == "Orphanet:558"
    assert grch38["variation_id"] == "1001"
    assert grch38["review_status"] == "practice guideline"
    assert grch38["last_evaluated"] == "2024-01-02"

    grch37 = next(row for row in stored if row["assembly"] == "GRCh37")
    assert (grch37["chrom"], grch37["pos"], grch37["ref"], grch37["alt"]) == (
        "11",
        202,
        "A",
        "G",
    )

    assert metadata["schema_version"] == SCHEMA_VERSION
    assert metadata["indexed_at"] == info.indexed_at
    assert json.loads(metadata["clinvar_skipped_counts"]) == (
        info.clinvar_skipped
    )
    assert metadata["clinvar_rows_total"] == "8"
    assert metadata["clinvar_rows_indexed"] == "2"
    assert metadata["clinvar_rows_skipped"] == "6"
    assert json.loads(metadata["source_files"]) == info.source_files
    assert metadata["source_clinvar_name"] == clinvar_path.name
    assert metadata["source_clinvar_sha256"] == _sha256(clinvar_path)
    assert json.loads(metadata["assumed_gene_xml_elements"]) == list(
        ASSUMED_GENE_XML_ELEMENTS
    )
    assert json.loads(
        metadata["assumed_inheritance_xml_elements"]
    ) == list(ASSUMED_INHERITANCE_XML_ELEMENTS)
    assert gene_rows == [
        {
            "orpha_code": "558",
            "disorder_name": "Synthetic disorder",
            "gene_symbol": "CFTR",
            "association_type": (
                "Disease-causing germline mutation(s) in"
            ),
        }
    ]
    assert inheritance_rows == [
        {
            "orpha_code": "558",
            "inheritance_name": "Autosomal recessive",
        }
    ]

    assert read_index_info(out_path) == info


def test_build_reference_index_reads_gzip_clinvar_and_shuffled_rows(
    tmp_path: Path,
) -> None:
    rows = [
        clinvar_row(PositionVCF="700", VariationID="7001"),
        clinvar_row(PositionVCF="701", VariationID="7002"),
    ]
    clinvar_path = write_clinvar_summary(
        tmp_path / "synthetic_variant_summary.tsv.gz",
        rows,
    )
    assert clinvar_path.read_bytes()[:2] == b"\x1f\x8b"

    index = build_synthetic_index(
        tmp_path,
        rows,
        clinvar_filename="synthetic_variant_summary.tsv.gz",
        index_name="gzip_reference.sqlite",
    )

    assert index.info.clinvar_rows_total == 2
    assert index.info.clinvar_rows_indexed == 2
    assert index.info.clinvar_rows_skipped == 0


def test_build_reference_index_missing_required_column_error(
    tmp_path: Path,
) -> None:
    header = [
        name
        for name in SYNTHETIC_CLINVAR_HEADER
        if name.lstrip("#") != "ReviewStatus"
    ]
    clinvar_path = write_clinvar_summary(
        tmp_path / "missing_column.tsv",
        [clinvar_row()],
        header=header,
    )
    genes_path = write_orphadata_genes_xml(
        tmp_path / "genes.xml",
        [],
    )
    inheritance_path = write_orphadata_inheritance_xml(
        tmp_path / "inheritance.xml",
        [],
    )
    out_path = tmp_path / "should_not_exist.sqlite"

    with pytest.raises(ValueError) as exc_info:
        build_reference_index(
            clinvar_path,
            genes_path,
            inheritance_path,
            out_path,
        )

    message = str(exc_info.value)
    assert "missing required column(s)" in message
    assert "ReviewStatus" in message
    assert "headers found:" in message
    assert "GeneSymbol" in message
    assert not out_path.exists()
    assert list(tmp_path.glob(f".{out_path.name}.*.tmp")) == []


def test_build_reference_index_refuses_overwrite_and_force_is_atomic(
    tmp_path: Path,
) -> None:
    index = build_synthetic_index(
        tmp_path,
        [clinvar_row(PositionVCF="800", VariationID="8001")],
        index_name="atomic.sqlite",
    )
    original_bytes = index.index_path.read_bytes()

    with pytest.raises(FileExistsError, match="--force"):
        build_reference_index(
            index.clinvar_path,
            index.genes_path,
            index.inheritance_path,
            index.index_path,
        )
    assert index.index_path.read_bytes() == original_bytes

    # A forced rebuild that fails mid-build must leave the old file intact.
    bad_header = [
        name
        for name in SYNTHETIC_CLINVAR_HEADER
        if name.lstrip("#") != "GeneSymbol"
    ]
    bad_clinvar = write_clinvar_summary(
        tmp_path / "bad_force.tsv",
        [clinvar_row()],
        header=bad_header,
    )
    with pytest.raises(ValueError, match="GeneSymbol"):
        build_reference_index(
            bad_clinvar,
            index.genes_path,
            index.inheritance_path,
            index.index_path,
            force=True,
        )
    assert index.index_path.read_bytes() == original_bytes
    assert list(tmp_path.glob(f".{index.index_path.name}.*.tmp")) == []

    forced_info = build_reference_index(
        index.clinvar_path,
        index.genes_path,
        index.inheritance_path,
        index.index_path,
        force=True,
    )
    assert forced_info.clinvar_rows_indexed == 1
    assert list(tmp_path.glob(f".{index.index_path.name}.*.tmp")) == []
    assert read_index_info(index.index_path).clinvar_rows_indexed == 1


def test_reference_index_cli_build_and_info(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clinvar_path = write_clinvar_summary(
        tmp_path / "cli_variant_summary.tsv",
        [clinvar_row(PositionVCF="900", VariationID="9001")],
    )
    genes_path = write_orphadata_genes_xml(
        tmp_path / "cli_genes.xml",
        [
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
    )
    inheritance_path = write_orphadata_inheritance_xml(
        tmp_path / "cli_inheritance.xml",
        [{"orpha_code": "558", "inheritance": ["Autosomal recessive"]}],
    )
    out_path = tmp_path / "cli_index.sqlite"
    build_args = [
        "build",
        "--clinvar",
        str(clinvar_path),
        "--orphadata-genes",
        str(genes_path),
        "--orphadata-inheritance",
        str(inheritance_path),
        "--out",
        str(out_path),
    ]

    assert main(build_args) == 0
    build_payload = json.loads(capsys.readouterr().out)
    assert build_payload["clinvar_rows_indexed"] == 1
    assert build_payload["schema_version"] == SCHEMA_VERSION

    with pytest.raises(SystemExit) as exc_info:
        main(build_args)
    assert exc_info.value.code == 2
    capsys.readouterr()

    assert main([*build_args, "--force"]) == 0
    forced_payload = json.loads(capsys.readouterr().out)
    assert forced_payload["index_path"] == str(out_path)

    assert main(["info", "--index", str(out_path)]) == 0
    info_payload = json.loads(capsys.readouterr().out)
    assert info_payload["clinvar_rows_indexed"] == 1
    assert info_payload["source_files"]["clinvar"]["name"] == (
        clinvar_path.name
    )


def test_orphadata_gene_and_inheritance_parsing_filters_and_namespaces(
    tmp_path: Path,
) -> None:
    index = build_synthetic_index(
        tmp_path,
        [],
        gene_disorders=[
            {
                "orpha_code": "601",
                "name": "Synthetic disorder one",
                "associations": [
                    {
                        "type": "DISEASE-CAUSING GERMLINE MUTATION(S) IN",
                        "symbols": ["GENE1", "GENE2"],
                    },
                    {
                        "type": "Role in the phenotype of",
                        "symbols": ["IGNORED"],
                    },
                ],
            },
            {
                "orpha_code": "602",
                "name": "Synthetic disorder two",
                "associations": [
                    {
                        "type": "Disease-causing germline mutation(s) in",
                        "symbols": ["GENE1"],
                    },
                    {
                        "type": "Modifier",
                        "symbols": ["OTHER"],
                    },
                ],
            },
        ],
        inheritance_disorders=[
            {
                "orpha_code": "601",
                "inheritance": ["Autosomal recessive", "Autosomal recessive"],
            },
            {
                "orpha_code": "602",
                "inheritance": ["Autosomal dominant"],
            },
        ],
        namespace="http://example.test/ns",
        index_name="orphanet_filter.sqlite",
    )

    assert index.info.orphanet_gene_associations_indexed == 3
    assert index.info.orphanet_gene_associations_ignored == 2
    assert index.info.orphanet_inheritance_rows == 2

    with sqlite3.connect(index.index_path) as connection:
        genes = connection.execute(
            """
            SELECT orpha_code, gene_symbol
            FROM gene_associations
            ORDER BY orpha_code, gene_symbol
            """
        ).fetchall()
        inheritances = connection.execute(
            """
            SELECT orpha_code, inheritance_name
            FROM disorder_inheritance
            ORDER BY orpha_code, inheritance_name
            """
        ).fetchall()

    assert genes == [
        ("601", "GENE1"),
        ("601", "GENE2"),
        ("602", "GENE1"),
    ]
    assert inheritances == [
        ("601", "Autosomal recessive"),
        ("602", "Autosomal dominant"),
    ]
