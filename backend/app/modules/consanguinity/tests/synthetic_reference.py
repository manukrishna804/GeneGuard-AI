from __future__ import annotations

import gzip
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable
from xml.sax.saxutils import escape

from app.modules.consanguinity.reference_index import (
    IndexInfo,
    build_reference_index,
)


# All coordinates, genes, conditions, and IDs in this helper are synthetic
# test values, not real variant annotations.

SYNTHETIC_CLINVAR_HEADER = [
    "#AlleleID",
    "ExtraColumn",
    "GeneSymbol",
    "ClinicalSignificance",
    "PhenotypeList",
    "PhenotypeIDS",
    "Assembly",
    "Chromosome",
    "PositionVCF",
    "ReferenceAlleleVCF",
    "AlternateAlleleVCF",
    "VariationID",
    "ReviewStatus",
    "LastEvaluated",
    "AnotherExtra",
]


def clinvar_row(**overrides: Any) -> dict[str, str]:
    values = {
        "AlleleID": "1",
        "ExtraColumn": "synthetic-extra",
        "GeneSymbol": "CFTR",
        "ClinicalSignificance": "Pathogenic",
        "PhenotypeList": "Synthetic condition",
        "PhenotypeIDS": "Orphanet:558",
        "Assembly": "GRCh38",
        "Chromosome": "7",
        "PositionVCF": "424242",
        "ReferenceAlleleVCF": "G",
        "AlternateAlleleVCF": "A",
        "VariationID": "1001",
        "ReviewStatus": "practice guideline",
        "LastEvaluated": "2024-01-01",
        "AnotherExtra": "synthetic-tail",
    }
    values.update({key: str(value) for key, value in overrides.items()})
    return values


def write_clinvar_summary(
    path: Path,
    rows: Iterable[dict[str, Any]],
    *,
    header: list[str] | None = None,
    delimiter: str = "\t",
) -> Path:
    active_header = list(header) if header is not None else list(
        SYNTHETIC_CLINVAR_HEADER
    )
    field_names = [name.lstrip("#") for name in active_header]
    lines = [delimiter.join(active_header)]
    for row in rows:
        if isinstance(row, dict):
            lines.append(
                delimiter.join(
                    str(row.get(name, "")) for name in field_names
                )
            )
        else:
            lines.append(delimiter.join(str(value) for value in row))

    content = "\n".join(lines) + "\n"
    if path.name.lower().endswith(".gz"):
        with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
            handle.write(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


def _namespace_attribute(namespace: str | None) -> str:
    if namespace:
        return f' xmlns="{escape(namespace)}"'
    return ""


def write_orphadata_genes_xml(
    path: Path,
    disorders: Iterable[dict[str, Any]],
    *,
    namespace: str | None = None,
) -> Path:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f"<JDBOR{_namespace_attribute(namespace)}>",
        "<DisorderList>",
    ]
    for index, disorder in enumerate(disorders, start=1):
        orpha_code = escape(str(disorder["orpha_code"]))
        name = escape(str(disorder.get("name", "Synthetic disorder")))
        lines.append(f'<Disorder id="{index}">')
        lines.append(f"<OrphaCode>{orpha_code}</OrphaCode>")
        lines.append(f"<Name>{name}</Name>")
        associations = list(disorder.get("associations", []))
        lines.append(
            f'<DisorderGeneAssociationList count="{len(associations)}">'
        )
        for assoc_index, association in enumerate(
            associations,
            start=1,
        ):
            assoc_type = escape(
                str(association.get("type", ""))
            )
            symbols = list(association.get("symbols", []))
            lines.append(
                f'<DisorderGeneAssociation id="{assoc_index}">'
            )
            lines.append(
                '<DisorderGeneAssociationType id="1">'
                f"<Name>{assoc_type}</Name>"
                "</DisorderGeneAssociationType>"
            )
            for gene_index, symbol in enumerate(symbols, start=1):
                escaped_symbol = escape(str(symbol))
                lines.append(f'<Gene id="{gene_index}">')
                lines.append(
                    f"<Symbol>{escaped_symbol}</Symbol>"
                )
                lines.append("</Gene>")
            lines.append("</DisorderGeneAssociation>")
        lines.append("</DisorderGeneAssociationList>")
        lines.append("</Disorder>")
    lines.extend(["</DisorderList>", "</JDBOR>"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_orphadata_inheritance_xml(
    path: Path,
    disorders: Iterable[dict[str, Any]],
    *,
    namespace: str | None = None,
) -> Path:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f"<JDBOR{_namespace_attribute(namespace)}>",
        "<DisorderList>",
    ]
    for index, disorder in enumerate(disorders, start=1):
        orpha_code = escape(str(disorder["orpha_code"]))
        name = escape(str(disorder.get("name", "Synthetic disorder")))
        inheritance_names = list(disorder.get("inheritance", []))
        lines.append(f'<Disorder id="{index}">')
        lines.append(f"<OrphaCode>{orpha_code}</OrphaCode>")
        lines.append(f"<Name>{name}</Name>")
        lines.append(
            f'<TypeOfInheritanceList count="{len(inheritance_names)}">'
        )
        for inheritance_index, inheritance_name in enumerate(
            inheritance_names,
            start=1,
        ):
            escaped_inheritance = escape(str(inheritance_name))
            lines.append(
                f'<TypeOfInheritance id="{inheritance_index}">'
                f"<Name>{escaped_inheritance}</Name>"
                "</TypeOfInheritance>"
            )
        lines.append("</TypeOfInheritanceList>")
        lines.append("</Disorder>")
    lines.extend(["</DisorderList>", "</JDBOR>"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@dataclass
class SyntheticIndex:
    index_path: Path
    info: IndexInfo
    clinvar_path: Path
    genes_path: Path
    inheritance_path: Path


def build_synthetic_index(
    tmp_path: Path,
    rows: Iterable[dict[str, Any]],
    *,
    gene_disorders: Iterable[dict[str, Any]] | None = None,
    inheritance_disorders: Iterable[dict[str, Any]] | None = None,
    index_name: str = "synthetic_reference.sqlite",
    clinvar_filename: str = "synthetic_variant_summary.tsv",
    genes_filename: str = "synthetic_product6_genes.xml",
    inheritance_filename: str = "synthetic_product9_inheritance.xml",
    header: list[str] | None = None,
    namespace: str | None = None,
    force: bool = False,
) -> SyntheticIndex:
    clinvar_path = write_clinvar_summary(
        tmp_path / clinvar_filename,
        rows,
        header=header,
    )
    genes_path = write_orphadata_genes_xml(
        tmp_path / genes_filename,
        list(gene_disorders or []),
        namespace=namespace,
    )
    inheritance_path = write_orphadata_inheritance_xml(
        tmp_path / inheritance_filename,
        list(inheritance_disorders or []),
        namespace=namespace,
    )
    index_path = tmp_path / index_name
    info = build_reference_index(
        clinvar_path,
        genes_path,
        inheritance_path,
        index_path,
        force=force,
    )
    return SyntheticIndex(
        index_path=index_path,
        info=info,
        clinvar_path=clinvar_path,
        genes_path=genes_path,
        inheritance_path=inheritance_path,
    )
