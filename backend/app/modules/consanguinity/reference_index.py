from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import sqlite3
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, Optional

from .normalization import normalize_chromosome, trim_alleles


SCHEMA_VERSION = "1"

REQUIRED_CLINVAR_COLUMNS = (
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
)

DISEASE_CAUSING_MARKER = "disease-causing germline mutation"

# Element names assumed for the Orphadata product6 and product9 XML formats.
ASSUMED_GENE_XML_ELEMENTS = (
    "NJDBOR/DisorderList/Disorder",  # Real Orphadata product6 root.
    "JDBOR/DisorderList/Disorder",  # Synthetic/legacy root.
    "Disorder/OrphaCode",
    "Disorder/Name",
    "DisorderGeneAssociationList/DisorderGeneAssociation",
    # Synthetic/legacy layout.
    "DisorderGeneAssociationType/Name",
    "Gene/Symbol",
    # Real Orphadata product6 layout.
    "DisorderGeneAssociation/Type/Name",
    "Gene/Smb",
)
ASSUMED_INHERITANCE_XML_ELEMENTS = (
    "NJDBOR/DisorderList/Disorder",  # Real Orphadata product9 root.
    "JDBOR/DisorderList/Disorder",  # Synthetic/legacy root.
    "Disorder/OrphaCode",
    # Synthetic/legacy layout.
    "TypeOfInheritanceList/TypeOfInheritance/Name",
    # Real Orphadata product9 layout.
    "DisorderTypeOfInheritanceAssociationList/"
    "DisorderTypeOfInheritanceAssociation/TypeOfInheritance/Name",
)


@dataclass(frozen=True)
class IndexInfo:
    """
    Summary metadata for a built reference index.
    """

    index_path: str
    schema_version: str
    indexed_at: str
    clinvar_rows_total: int
    clinvar_rows_indexed: int
    clinvar_rows_skipped: int
    clinvar_skipped: Dict[str, int]
    orphanet_gene_associations_indexed: int
    orphanet_gene_associations_ignored: int
    orphanet_inheritance_rows: int
    source_files: Dict[str, Dict[str, Any]]
    orphanet_gene_association_types: Dict[str, int] = field(
        default_factory=dict
    )


def _progress(progress: Optional[Callable[[str], Any]], message: str) -> None:
    if progress is not None:
        progress(message)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source_metadata(path: Path) -> Dict[str, Any]:
    resolved = Path(path)
    return {
        "name": resolved.name,
        "size": resolved.stat().st_size,
        "sha256": _sha256_file(resolved),
    }


def _open_text_input(path: Path):
    with path.open("rb") as probe:
        magic = probe.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rt", encoding="utf-8-sig", newline="")
    return path.open("r", encoding="utf-8-sig", newline="")


def _set_metadata(
    connection: sqlite3.Connection,
    key: str,
    value: Any,
) -> None:
    if isinstance(value, (dict, list)):
        text = json.dumps(value, sort_keys=True)
    else:
        text = str(value)
    connection.execute(
        "INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)",
        (key, text),
    )


def _metadata_value(
    connection: sqlite3.Connection,
    key: str,
) -> Optional[str]:
    row = connection.execute(
        "SELECT value FROM metadata WHERE key = ?",
        (key,),
    ).fetchone()
    if row is None:
        return None
    return str(row[0])


def _local_name(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _direct_child(elem: ET.Element, name: str) -> Optional[ET.Element]:
    for child in elem:
        if _local_name(child.tag) == name:
            return child
    return None


def _direct_child_text(elem: ET.Element, name: str) -> str:
    child = _direct_child(elem, name)
    if child is None:
        return ""
    return (child.text or "").strip()


def _iter_descendants(elem: ET.Element, name: str) -> Iterator[ET.Element]:
    for child in elem:
        if _local_name(child.tag) == name:
            yield child
        yield from _iter_descendants(child, name)


def _first_descendant(
    elem: ET.Element,
    name: str,
) -> Optional[ET.Element]:
    for found in _iter_descendants(elem, name):
        return found
    return None


def _is_missing_value(value: str) -> bool:
    stripped = (value or "").strip()
    if not stripped:
        return True
    return stripped.casefold() in {"na", "-"}


def _is_acgt_allele(value: str) -> bool:
    if not value:
        return False
    return all(base in "ACGT" for base in value.upper())


def _index_clinvar(
    connection: sqlite3.Connection,
    path: Path,
    skipped_counts: Dict[str, int],
) -> tuple[int, int]:
    total = 0
    indexed = 0

    with _open_text_input(path) as handle:
        reader = csv.reader(handle, delimiter="\t")
        header_row: Optional[list[str]] = None
        for row in reader:
            if row and any(cell.strip() for cell in row):
                header_row = row
                break

        if header_row is None:
            raise ValueError(
                f"ClinVar variant_summary file is empty: {path}"
            )

        headers = [
            cell.strip().lstrip("#").strip()
            for cell in header_row
        ]
        header_index: Dict[str, int] = {}
        for position, name in enumerate(headers):
            if name and name not in header_index:
                header_index[name] = position

        missing = [
            column
            for column in REQUIRED_CLINVAR_COLUMNS
            if column not in header_index
        ]
        if missing:
            raise ValueError(
                "ClinVar variant_summary is missing required column(s): "
                f"{', '.join(missing)}; headers found: "
                f"{', '.join(headers)}"
            )

        def field(row: list[str], name: str) -> str:
            position = header_index[name]
            if position >= len(row):
                return ""
            return row[position].strip()

        for row in reader:
            if not row or not any(cell.strip() for cell in row):
                continue
            total += 1

            assembly = field(row, "Assembly")
            if assembly not in {"GRCh37", "GRCh38"}:
                skipped_counts["unsupported_assembly"] = (
                    skipped_counts.get("unsupported_assembly", 0) + 1
                )
                continue

            chrom_raw = field(row, "Chromosome")
            pos_raw = field(row, "PositionVCF")
            ref_raw = field(row, "ReferenceAlleleVCF")
            alt_raw = field(row, "AlternateAlleleVCF")

            if any(
                _is_missing_value(value)
                for value in (chrom_raw, pos_raw, ref_raw, alt_raw)
            ):
                skipped_counts["missing_coordinate"] = (
                    skipped_counts.get("missing_coordinate", 0) + 1
                )
                continue

            try:
                position = int(pos_raw)
            except ValueError:
                skipped_counts["invalid_position"] = (
                    skipped_counts.get("invalid_position", 0) + 1
                )
                continue
            if position <= 0:
                skipped_counts["invalid_position"] = (
                    skipped_counts.get("invalid_position", 0) + 1
                )
                continue

            chromosome = normalize_chromosome(chrom_raw)
            if chromosome is None:
                skipped_counts["invalid_chromosome"] = (
                    skipped_counts.get("invalid_chromosome", 0) + 1
                )
                continue

            if not (
                _is_acgt_allele(ref_raw)
                and _is_acgt_allele(alt_raw)
            ):
                skipped_counts["invalid_allele"] = (
                    skipped_counts.get("invalid_allele", 0) + 1
                )
                continue

            normalized_pos, normalized_ref, normalized_alt = trim_alleles(
                position,
                ref_raw.upper(),
                alt_raw.upper(),
            )
            if normalized_ref == normalized_alt:
                skipped_counts["invalid_allele"] = (
                    skipped_counts.get("invalid_allele", 0) + 1
                )
                continue

            connection.execute(
                """
                INSERT INTO variants (
                    assembly, chrom, pos, ref, alt,
                    gene_symbol, clinical_significance,
                    phenotype_list, phenotype_ids,
                    variation_id, review_status, last_evaluated
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assembly,
                    chromosome,
                    normalized_pos,
                    normalized_ref,
                    normalized_alt,
                    field(row, "GeneSymbol"),
                    field(row, "ClinicalSignificance"),
                    field(row, "PhenotypeList"),
                    field(row, "PhenotypeIDS"),
                    field(row, "VariationID"),
                    field(row, "ReviewStatus"),
                    field(row, "LastEvaluated"),
                ),
            )
            indexed += 1

    return total, indexed


def _association_type_element(
    association: ET.Element,
) -> Optional[ET.Element]:
    for child in association:
        if _local_name(child.tag) in {
            "Type",
            "DisorderGeneAssociationType",
        }:
            return child
    for child in association:
        if (child.get("class") or "").strip() == (
            "DisorderGeneAssociationType"
        ):
            return child
    return None


def _index_orphadata_genes(
    connection: sqlite3.Connection,
    path: Path,
    type_counts: Optional[Dict[str, int]] = None,
) -> tuple[int, int]:
    indexed = 0
    ignored = 0
    if type_counts is None:
        type_counts = {}

    for _event, elem in ET.iterparse(str(path), events=("end",)):
        if _local_name(elem.tag) != "Disorder":
            continue

        orpha_code = _direct_child_text(elem, "OrphaCode")
        disorder_name = _direct_child_text(elem, "Name")

        for association in _iter_descendants(
            elem,
            "DisorderGeneAssociation",
        ):
            association_type = ""
            type_elem = _association_type_element(association)
            if type_elem is not None:
                association_type = _direct_child_text(type_elem, "Name")
                if not association_type:
                    association_type = (type_elem.text or "").strip()

            type_counts[association_type] = (
                type_counts.get(association_type, 0) + 1
            )

            is_disease_causing = (
                DISEASE_CAUSING_MARKER
                in association_type.casefold()
            )
            symbols: list[str] = []
            for gene_elem in _iter_descendants(association, "Gene"):
                symbol = _direct_child_text(gene_elem, "Smb")
                if not symbol:
                    symbol = _direct_child_text(gene_elem, "Symbol")
                if symbol:
                    symbols.append(symbol)

            if not is_disease_causing:
                ignored += 1
                continue

            if not orpha_code or not symbols:
                ignored += 1
                continue

            for symbol in symbols:
                connection.execute(
                    """
                    INSERT INTO gene_associations (
                        orpha_code, disorder_name,
                        gene_symbol, association_type
                    ) VALUES (?, ?, ?, ?)
                    """,
                    (
                        orpha_code,
                        disorder_name,
                        symbol,
                        association_type,
                    ),
                )
                indexed += 1

        elem.clear()

    return indexed, ignored


def _index_orphadata_inheritance(
    connection: sqlite3.Connection,
    path: Path,
) -> int:
    indexed = 0

    for _event, elem in ET.iterparse(str(path), events=("end",)):
        if _local_name(elem.tag) != "Disorder":
            continue

        orpha_code = _direct_child_text(elem, "OrphaCode")
        if orpha_code:
            for inheritance_elem in _iter_descendants(
                elem,
                "TypeOfInheritance",
            ):
                name = _direct_child_text(inheritance_elem, "Name")
                if not name:
                    name = (inheritance_elem.text or "").strip()
                if not name:
                    continue
                before = connection.total_changes
                connection.execute(
                    """
                    INSERT OR IGNORE INTO disorder_inheritance (
                        orpha_code, inheritance_name
                    ) VALUES (?, ?)
                    """,
                    (orpha_code, name),
                )
                if connection.total_changes > before:
                    indexed += 1

        elem.clear()

    return indexed


def _create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE metadata (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE variants (
            assembly TEXT NOT NULL,
            chrom TEXT NOT NULL,
            pos INTEGER NOT NULL,
            ref TEXT NOT NULL,
            alt TEXT NOT NULL,
            gene_symbol TEXT NOT NULL,
            clinical_significance TEXT NOT NULL,
            phenotype_list TEXT NOT NULL,
            phenotype_ids TEXT NOT NULL,
            variation_id TEXT NOT NULL,
            review_status TEXT NOT NULL,
            last_evaluated TEXT NOT NULL
        );

        CREATE INDEX idx_variants_coordinates
            ON variants (assembly, chrom, pos, ref, alt);

        CREATE TABLE gene_associations (
            orpha_code TEXT NOT NULL,
            disorder_name TEXT NOT NULL,
            gene_symbol TEXT NOT NULL,
            association_type TEXT NOT NULL
        );

        CREATE INDEX idx_gene_associations_symbol
            ON gene_associations (gene_symbol);

        CREATE TABLE disorder_inheritance (
            orpha_code TEXT NOT NULL,
            inheritance_name TEXT NOT NULL,
            UNIQUE (orpha_code, inheritance_name)
        );

        CREATE INDEX idx_disorder_inheritance_code
            ON disorder_inheritance (orpha_code);
        """
    )


def _remove_temp_files(temp_path: Path) -> None:
    for candidate in (
        temp_path,
        Path(f"{temp_path}-journal"),
        Path(f"{temp_path}-wal"),
        Path(f"{temp_path}-shm"),
    ):
        try:
            candidate.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass


def build_reference_index(
    clinvar_path: str | Path,
    orphadata_genes_path: str | Path,
    orphadata_inheritance_path: str | Path,
    out_path: str | Path,
    progress: Optional[Callable[[str], Any]] = None,
    *,
    force: bool = False,
    strict: bool = True,
) -> IndexInfo:
    """
    Build an offline SQLite reference index from ClinVar variant_summary
    and Orphadata product6/product9 XML files.

    The index is written to a temporary file in the output directory and
    atomically moved into place after the build succeeds. Existing output
    is not overwritten unless ``force`` is True. Unless ``strict`` is
    False, the build fails if any of the three indexed row counts is zero.
    """

    clinvar_file = Path(clinvar_path)
    genes_file = Path(orphadata_genes_path)
    inheritance_file = Path(orphadata_inheritance_path)
    output_file = Path(out_path)

    if output_file.exists() and not force:
        raise FileExistsError(
            f"Reference index already exists: {output_file}; "
            "use --force to overwrite"
        )

    for source_path in (
        clinvar_file,
        genes_file,
        inheritance_file,
    ):
        if not source_path.is_file():
            raise FileNotFoundError(
                f"Reference source file not found: {source_path}"
            )

    output_file.parent.mkdir(parents=True, exist_ok=True)

    indexed_at = _utc_now_iso()
    source_files = {
        "clinvar": _source_metadata(clinvar_file),
        "orphadata_genes": _source_metadata(genes_file),
        "orphadata_inheritance": _source_metadata(inheritance_file),
    }

    fd, temp_name = tempfile.mkstemp(
        prefix=f".{output_file.name}.",
        suffix=".tmp",
        dir=str(output_file.parent),
    )
    os.close(fd)
    temp_path = Path(temp_name)

    connection: Optional[sqlite3.Connection] = None
    try:
        connection = sqlite3.connect(str(temp_path))
        _create_schema(connection)
        skipped_counts: Dict[str, int] = {}

        _progress(progress, "indexing ClinVar variant_summary")
        clinvar_total, clinvar_indexed = _index_clinvar(
            connection,
            clinvar_file,
            skipped_counts,
        )

        _progress(progress, "indexing Orphadata genes")
        gene_type_counts: Dict[str, int] = {}
        gene_indexed, gene_ignored = _index_orphadata_genes(
            connection,
            genes_file,
            gene_type_counts,
        )
        gene_type_counts = dict(sorted(gene_type_counts.items()))

        _progress(progress, "indexing Orphadata inheritance")
        inheritance_rows = _index_orphadata_inheritance(
            connection,
            inheritance_file,
        )

        clinvar_skipped = int(
            clinvar_total - clinvar_indexed
        )

        if strict:
            zero_count_failures: list[str] = []
            if clinvar_indexed == 0:
                zero_count_failures.append(
                    "clinvar_rows_indexed=0 "
                    f"(ClinVar source: {clinvar_file}); check the "
                    "ClinVar TSV header and variant/allele coordinate "
                    "structure"
                )
            if gene_indexed == 0:
                zero_count_failures.append(
                    "orphanet_gene_associations_indexed=0 "
                    f"(Orphadata genes source: {genes_file}); check "
                    "product6 XML structure (Disorder/OrphaCode, "
                    "DisorderGeneAssociationType/Name or "
                    "DisorderGeneAssociation/Type/Name, and Gene/Smb or "
                    "Gene/Symbol)"
                )
            if inheritance_rows == 0:
                zero_count_failures.append(
                    "orphanet_inheritance_rows=0 "
                    "(Orphadata inheritance source: "
                    f"{inheritance_file}); check product9 XML structure "
                    "(Disorder/OrphaCode and TypeOfInheritance/Name)"
                )
            if zero_count_failures:
                raise ValueError(
                    "Reference index build sanity check failed in strict "
                    "mode; pass strict=False or --no-strict to allow "
                    "zero-count inputs: "
                    + "; ".join(zero_count_failures)
                )

        _set_metadata(connection, "schema_version", SCHEMA_VERSION)
        _set_metadata(connection, "indexed_at", indexed_at)
        _set_metadata(
            connection,
            "clinvar_rows_total",
            clinvar_total,
        )
        _set_metadata(
            connection,
            "clinvar_rows_indexed",
            clinvar_indexed,
        )
        _set_metadata(
            connection,
            "clinvar_rows_skipped",
            clinvar_skipped,
        )
        _set_metadata(
            connection,
            "clinvar_skipped_counts",
            dict(sorted(skipped_counts.items())),
        )
        for reason, count in sorted(skipped_counts.items()):
            _set_metadata(
                connection,
                f"clinvar_skipped:{reason}",
                count,
            )
        _set_metadata(
            connection,
            "orphanet_gene_associations_indexed",
            gene_indexed,
        )
        _set_metadata(
            connection,
            "orphanet_gene_associations_ignored",
            gene_ignored,
        )
        _set_metadata(
            connection,
            "orphanet_gene_association_types",
            gene_type_counts,
        )
        _set_metadata(
            connection,
            "orphanet_inheritance_rows",
            inheritance_rows,
        )
        _set_metadata(
            connection,
            "source_files",
            source_files,
        )
        for kind, details in source_files.items():
            _set_metadata(
                connection,
                f"source_{kind}_name",
                details["name"],
            )
            _set_metadata(
                connection,
                f"source_{kind}_size",
                details["size"],
            )
            _set_metadata(
                connection,
                f"source_{kind}_sha256",
                details["sha256"],
            )
        _set_metadata(
            connection,
            "assumed_gene_xml_elements",
            list(ASSUMED_GENE_XML_ELEMENTS),
        )
        _set_metadata(
            connection,
            "assumed_inheritance_xml_elements",
            list(ASSUMED_INHERITANCE_XML_ELEMENTS),
        )

        connection.commit()
        connection.close()
        connection = None

        _progress(progress, "finalizing reference index")
        os.replace(temp_path, output_file)
    except BaseException:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass
        _remove_temp_files(temp_path)
        raise

    return IndexInfo(
        index_path=str(output_file),
        schema_version=SCHEMA_VERSION,
        indexed_at=indexed_at,
        clinvar_rows_total=clinvar_total,
        clinvar_rows_indexed=clinvar_indexed,
        clinvar_rows_skipped=clinvar_skipped,
        clinvar_skipped=dict(sorted(skipped_counts.items())),
        orphanet_gene_associations_indexed=gene_indexed,
        orphanet_gene_associations_ignored=gene_ignored,
        orphanet_inheritance_rows=inheritance_rows,
        source_files=source_files,
        orphanet_gene_association_types=gene_type_counts,
    )


def read_index_info(index_path: str | Path) -> IndexInfo:
    """
    Read IndexInfo metadata from an existing reference index.
    """

    path = Path(index_path)
    if not path.is_file():
        raise FileNotFoundError(f"Reference index not found: {path}")

    connection: Optional[sqlite3.Connection] = None
    try:
        connection = sqlite3.connect(
            path.resolve().as_uri() + "?mode=ro",
            uri=True,
        )
        schema_version = _metadata_value(
            connection,
            "schema_version",
        )
        if schema_version != SCHEMA_VERSION:
            raise ValueError(
                "Reference index schema version mismatch: "
                f"found {schema_version!r}, expected "
                f"{SCHEMA_VERSION!r}"
            )

        def required_int(key: str) -> int:
            raw = _metadata_value(connection, key)
            if raw is None:
                raise ValueError(
                    f"Reference index metadata is missing {key!r}"
                )
            return int(raw)

        skipped_raw = _metadata_value(
            connection,
            "clinvar_skipped_counts",
        )
        skipped = (
            json.loads(skipped_raw)
            if skipped_raw is not None
            else {}
        )
        source_raw = _metadata_value(connection, "source_files")
        source_files = (
            json.loads(source_raw)
            if source_raw is not None
            else {}
        )
        association_types_raw = _metadata_value(
            connection,
            "orphanet_gene_association_types",
        )
        association_types_raw_value = (
            json.loads(association_types_raw)
            if association_types_raw is not None
            else {}
        )
        association_types = {
            str(key): int(value)
            for key, value in dict(association_types_raw_value).items()
        }
        indexed_at = _metadata_value(connection, "indexed_at") or ""

        return IndexInfo(
            index_path=str(path),
            schema_version=schema_version,
            indexed_at=indexed_at,
            clinvar_rows_total=required_int("clinvar_rows_total"),
            clinvar_rows_indexed=required_int("clinvar_rows_indexed"),
            clinvar_rows_skipped=required_int("clinvar_rows_skipped"),
            clinvar_skipped=dict(skipped),
            orphanet_gene_associations_indexed=required_int(
                "orphanet_gene_associations_indexed"
            ),
            orphanet_gene_associations_ignored=required_int(
                "orphanet_gene_associations_ignored"
            ),
            orphanet_inheritance_rows=required_int(
                "orphanet_inheritance_rows"
            ),
            source_files=dict(source_files),
            orphanet_gene_association_types=association_types,
        )
    except sqlite3.DatabaseError as exc:
        raise ValueError(
            f"Reference index is not a valid SQLite index: {path}: {exc}"
        ) from exc
    finally:
        if connection is not None:
            connection.close()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.modules.consanguinity.reference_index",
        description="Build or inspect the offline GeneGuard annotation index.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_parser = subparsers.add_parser(
        "build",
        help="Build a reference index from ClinVar and Orphadata inputs.",
    )
    build_parser.add_argument("--clinvar", required=True)
    build_parser.add_argument("--orphadata-genes", required=True)
    build_parser.add_argument("--orphadata-inheritance", required=True)
    build_parser.add_argument("--out", required=True)
    build_parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing output index.",
    )
    build_parser.add_argument(
        "--no-strict",
        dest="strict",
        action="store_false",
        default=True,
        help=(
            "Allow a build when ClinVar rows indexed, Orphadata gene "
            "associations indexed, or Orphadata inheritance rows is zero."
        ),
    )

    info_parser = subparsers.add_parser(
        "info",
        help="Print metadata for an existing reference index.",
    )
    info_parser.add_argument("--index", required=True)
    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(
        list(argv) if argv is not None else None
    )

    try:
        if args.command == "build":
            info = build_reference_index(
                args.clinvar,
                args.orphadata_genes,
                args.orphadata_inheritance,
                args.out,
                force=args.force,
                strict=args.strict,
            )
        else:
            info = read_index_info(args.index)
    except (FileExistsError, FileNotFoundError, ValueError) as exc:
        parser.exit(2, f"error: {exc}\n")

    print(json.dumps(asdict(info), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
