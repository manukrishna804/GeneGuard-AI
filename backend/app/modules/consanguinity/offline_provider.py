from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .annotation_provider import AnnotationProvider
from .normalization import normalize_variant_coordinates
from .reference_index import SCHEMA_VERSION
from .schemas import GeneticVariant, VariantClassification


_CLASSIFICATION_MAP = {
    "pathogenic": VariantClassification.PATHOGENIC,
    "likely pathogenic": VariantClassification.LIKELY_PATHOGENIC,
    "pathogenic/likely pathogenic": VariantClassification.LIKELY_PATHOGENIC,
    "benign": VariantClassification.BENIGN,
    "likely benign": VariantClassification.LIKELY_BENIGN,
    "benign/likely benign": VariantClassification.LIKELY_BENIGN,
    "uncertain significance": VariantClassification.VUS,
}

_ORPHANET_ID_PATTERN = re.compile(
    r"(?:orphanet|orpha)\s*:\s*(\d+)",
    re.IGNORECASE,
)

_DROPPED_PHENOTYPES = {"not provided", "not specified"}

_GENERIC_CONDITION_PATTERN = re.compile(
    r"[A-Za-z0-9-]+-related\s+(?:disorder|disease|condition|syndrome)",
    re.IGNORECASE,
)

_REQUIRED_TABLES = {
    "metadata",
    "variants",
    "gene_associations",
    "disorder_inheritance",
}

_REQUIRED_VARIANT_COLUMNS = {
    "assembly",
    "chrom",
    "pos",
    "ref",
    "alt",
    "gene_symbol",
    "clinical_significance",
    "phenotype_list",
    "phenotype_ids",
    "variation_id",
    "review_status",
    "last_evaluated",
}


def review_star_level(review_status: Optional[str]) -> int:
    """
    Map a raw ClinVar review status to the 0-4 star level.
    """

    normalized = " ".join(str(review_status or "").strip().casefold().split())
    if normalized == "practice guideline":
        return 4
    if normalized == "reviewed by expert panel":
        return 3
    if normalized == "criteria provided, multiple submitters, no conflicts":
        return 2
    if normalized in {
        "criteria provided, single submitter",
        "criteria provided, conflicting classifications",
    }:
        return 1
    return 0


def _normalize_significance_text(value: Optional[str]) -> str:
    return " ".join(str(value or "").strip().casefold().split())


def _classify_significance(
    raw_value: Optional[str],
) -> Tuple[VariantClassification, List[str]]:
    raw_text = str(raw_value or "").strip()
    normalized = _normalize_significance_text(raw_text)

    if normalized.startswith("conflicting"):
        return (
            VariantClassification.VUS,
            ["ClinVar reports conflicting classifications"],
        )

    comma_parts = [
        part.strip()
        for part in raw_text.split(",")
        if part.strip()
    ]
    if len(comma_parts) > 1:
        first_normalized = _normalize_significance_text(comma_parts[0])
        mapped = _CLASSIFICATION_MAP.get(first_normalized)
        if mapped is not None:
            return mapped, []
        return (
            VariantClassification.UNKNOWN,
            [
                "ClinVar clinical significance has multiple values: "
                f"{raw_text}"
            ],
        )

    mapped = _CLASSIFICATION_MAP.get(normalized)
    if mapped is not None:
        return mapped, []
    return (
        VariantClassification.UNKNOWN,
        [f"ClinVar clinical significance: {raw_text}"],
    )


def _unique_in_order(values: List[str]) -> List[str]:
    result: List[str] = []
    seen: set[str] = set()
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _clinvar_gene_symbols(raw_value: Optional[str]) -> List[str]:
    return _unique_in_order(
        [
            part.strip()
            for part in str(raw_value or "").split(";")
            if part.strip()
        ]
    )


def _unique_names(values: List[str]) -> List[str]:
    result: List[str] = []
    seen: set[str] = set()
    for raw_value in values:
        value = str(raw_value or "").strip()
        if not value:
            continue
        key = value.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result


def _extract_orpha_ids(value: Optional[str]) -> List[str]:
    orpha_ids: List[str] = []
    for match in _ORPHANET_ID_PATTERN.finditer(str(value or "")):
        orpha_id = match.group(1)
        if orpha_id not in orpha_ids:
            orpha_ids.append(orpha_id)
    return orpha_ids


def _is_generic_condition(condition: Optional[str]) -> bool:
    if condition is None:
        return True
    return bool(
        _GENERIC_CONDITION_PATTERN.fullmatch(condition.strip())
    )


def _paired_phenotypes(
    phenotype_list: Optional[str],
    phenotype_ids: Optional[str],
) -> Tuple[bool, List[Tuple[str, List[str]]], bool]:
    phenotype_entries = str(phenotype_list or "").split("|")
    id_entries = str(phenotype_ids or "").split("|")
    aligned = len(phenotype_entries) == len(id_entries)
    unpaired_record = False

    records: List[Tuple[str, List[str]]] = []
    index_by_key: Dict[str, int] = {}

    def add_record(name: str, ids: List[str]) -> None:
        key = name.casefold()
        if key in index_by_key:
            existing_ids = records[index_by_key[key]][1]
            for orpha_id in ids:
                if orpha_id not in existing_ids:
                    existing_ids.append(orpha_id)
            return
        index_by_key[key] = len(records)
        records.append((name, list(ids)))

    for position, raw_phenotype in enumerate(phenotype_entries):
        phenotype_parts = [
            part.strip()
            for part in str(raw_phenotype).split(";")
        ]
        if aligned:
            id_parts = [
                part.strip()
                for part in str(id_entries[position]).split(";")
            ]
            entry_aligned = len(phenotype_parts) == len(id_parts)
            if not entry_aligned:
                unpaired_record = True
            for part_index, phenotype in enumerate(phenotype_parts):
                if not phenotype:
                    continue
                if phenotype.casefold() in _DROPPED_PHENOTYPES:
                    continue
                entry_ids = (
                    _extract_orpha_ids(id_parts[part_index])
                    if entry_aligned
                    else []
                )
                add_record(phenotype, entry_ids)
        else:
            for phenotype in phenotype_parts:
                if not phenotype:
                    continue
                if phenotype.casefold() in _DROPPED_PHENOTYPES:
                    continue
                add_record(phenotype, [])

    if not aligned:
        if len(records) == 1:
            entry_ids = _extract_orpha_ids(phenotype_ids)
            if entry_ids:
                return True, [(records[0][0], entry_ids)], False
        return False, records, False

    return True, records, unpaired_record


def _variation_id_sort_key(value: Optional[str]) -> Tuple[int, Any]:
    text = str(value or "").strip()
    if text.isdigit():
        return (0, int(text))
    if not text:
        return (2, "")
    return (1, text)


def _last_evaluated_sort_key(value: Optional[str]) -> Tuple[int, str]:
    text = str(value or "").strip()
    if not text or text == "-":
        return (0, "")
    return (1, text)


class OfflineAnnotationProvider(AnnotationProvider):
    """
    Annotation provider backed by a read-only SQLite reference index built
    by ``reference_index.build_reference_index``.
    """

    def __init__(
        self,
        index_path: str | Path,
        assembly: str,
    ) -> None:
        self.index_path = Path(index_path)
        if not self.index_path.is_file():
            raise FileNotFoundError(
                f"Reference index not found: {self.index_path}"
            )
        self.assembly = str(assembly) if assembly is not None else ""
        self._connection: Optional[sqlite3.Connection] = None

        uri = self.index_path.resolve().as_uri() + "?mode=ro"
        connection: Optional[sqlite3.Connection] = None
        try:
            connection = sqlite3.connect(uri, uri=True)
            connection.row_factory = sqlite3.Row
            self._validate_and_load(connection)
        except sqlite3.DatabaseError as exc:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass
            raise ValueError(
                f"Reference index is incompatible or unreadable: "
                f"{self.index_path}: {exc}"
            ) from exc
        except Exception:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass
            raise

        self._connection = connection

    def _validate_and_load(self, connection: sqlite3.Connection) -> None:
        table_rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
        tables = {str(row["name"]) for row in table_rows}
        missing_tables = sorted(_REQUIRED_TABLES - tables)
        if missing_tables:
            raise ValueError(
                "Reference index is missing required table(s): "
                f"{', '.join(missing_tables)}"
            )

        column_rows = connection.execute(
            "PRAGMA table_info(variants)"
        ).fetchall()
        columns = {str(row["name"]) for row in column_rows}
        missing_columns = sorted(
            _REQUIRED_VARIANT_COLUMNS - columns
        )
        if missing_columns:
            raise ValueError(
                "Reference index variants table is missing required "
                f"column(s): {', '.join(missing_columns)}"
            )

        metadata = {
            str(row["key"]): str(row["value"])
            for row in connection.execute(
                "SELECT key, value FROM metadata"
            ).fetchall()
        }
        schema_version = metadata.get("schema_version")
        if schema_version != SCHEMA_VERSION:
            raise ValueError(
                "Reference index schema version mismatch: "
                f"found {schema_version!r}, expected "
                f"{SCHEMA_VERSION!r}"
            )

        clinvar_source_name = metadata.get("source_clinvar_name")
        if not clinvar_source_name:
            source_raw = metadata.get("source_files")
            if source_raw:
                try:
                    source_data = json.loads(source_raw)
                    clinvar_source_name = (
                        source_data.get("clinvar", {}).get("name")
                    )
                except (TypeError, ValueError):
                    clinvar_source_name = None
        if not clinvar_source_name:
            raise ValueError(
                "Reference index metadata is missing the ClinVar source "
                "file name"
            )
        indexed_at = metadata.get("indexed_at")
        if not indexed_at:
            raise ValueError(
                "Reference index metadata is missing indexed_at"
            )

        self._clinvar_source_name = str(clinvar_source_name)
        self._indexed_at = str(indexed_at)

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def __enter__(self) -> "OfflineAnnotationProvider":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.close()
        return False

    def _query_rows(
        self,
        assembly: str,
        chrom: str,
        pos: int,
        ref: str,
        alt: str,
    ) -> List[sqlite3.Row]:
        if self._connection is None:
            raise RuntimeError("OfflineAnnotationProvider is closed")
        return list(
            self._connection.execute(
                """
                SELECT * FROM variants
                WHERE assembly = ?
                  AND chrom = ?
                  AND pos = ?
                  AND ref = ?
                  AND alt = ?
                """,
                (assembly, chrom, pos, ref, alt),
            ).fetchall()
        )

    def _select_row(
        self,
        rows: List[sqlite3.Row],
    ) -> sqlite3.Row:
        ordered = sorted(
            rows,
            key=lambda row: _variation_id_sort_key(
                row["variation_id"]
            ),
        )
        ordered.sort(
            key=lambda row: _last_evaluated_sort_key(
                row["last_evaluated"]
            ),
            reverse=True,
        )
        ordered.sort(
            key=lambda row: review_star_level(
                row["review_status"]
            ),
            reverse=True,
        )
        return ordered[0]

    def _inheritance_by_ids(
        self,
        orpha_ids: List[str],
    ) -> List[str]:
        if self._connection is None:
            raise RuntimeError("OfflineAnnotationProvider is closed")
        if not orpha_ids:
            return []
        placeholders = ", ".join("?" for _ in orpha_ids)
        rows = self._connection.execute(
            f"""
            SELECT inheritance_name
            FROM disorder_inheritance
            WHERE orpha_code IN ({placeholders})
            ORDER BY orpha_code, inheritance_name
            """,
            tuple(orpha_ids),
        ).fetchall()
        return [str(row["inheritance_name"]) for row in rows]

    def _inheritance_by_gene(self, gene_symbol: str) -> List[str]:
        if self._connection is None:
            raise RuntimeError("OfflineAnnotationProvider is closed")
        rows = self._connection.execute(
            """
            SELECT DISTINCT di.inheritance_name
            FROM gene_associations AS ga
            JOIN disorder_inheritance AS di
              ON di.orpha_code = ga.orpha_code
            WHERE ga.gene_symbol = ? COLLATE NOCASE
            ORDER BY di.inheritance_name
            """,
            (gene_symbol,),
        ).fetchall()
        return [str(row["inheritance_name"]) for row in rows]

    def annotate(
        self,
        variant: GeneticVariant,
    ) -> Optional[GeneticVariant]:
        if (
            not variant.chromosome
            or variant.position is None
            or not variant.reference
            or not variant.alternate
        ):
            return None

        normalized = normalize_variant_coordinates(
            variant.chromosome,
            variant.position,
            variant.reference,
            variant.alternate,
        )
        if normalized is None:
            return None

        rows = self._query_rows(
            self.assembly,
            normalized.chromosome,
            normalized.position,
            normalized.reference,
            normalized.alternate,
        )
        if not rows:
            return None

        row = self._select_row(rows)

        evidence: List[str] = []

        def add_evidence(value: Optional[str]) -> None:
            if value and value not in evidence:
                evidence.append(value)

        add_evidence(
            "ClinVar variant_summary: "
            f"{self._clinvar_source_name} "
            f"(indexed {self._indexed_at})"
        )

        variation_id = str(row["variation_id"] or "").strip()
        if variation_id:
            add_evidence(f"ClinVar VariationID {variation_id}")

        raw_review = str(row["review_status"] or "").strip()
        stars = review_star_level(raw_review)
        add_evidence(
            f"ClinVar review status: {raw_review} ({stars} star)"
        )
        if stars == 0:
            add_evidence("no assertion criteria provided")

        last_evaluated = str(row["last_evaluated"] or "").strip()
        if last_evaluated and last_evaluated != "-":
            add_evidence(
                f"ClinVar last evaluated {last_evaluated}"
            )

        classification, classification_notes = _classify_significance(
            row["clinical_significance"]
        )
        for note in classification_notes:
            add_evidence(note)

        if len(rows) > 1:
            add_evidence(
                f"{len(rows) - 1} alternative ClinVar record(s) "
                "at this coordinate"
            )

        original_gene = variant.gene
        input_gene = (
            str(original_gene).strip()
            if original_gene is not None
            else ""
        )
        has_input_gene = bool(input_gene) and (
            input_gene.upper() != "UNKNOWN"
        )
        clinvar_symbols = _clinvar_gene_symbols(row["gene_symbol"])
        update: Dict[str, Any] = {}

        resolved_gene_for_lookup: Optional[str] = None
        if has_input_gene:
            resolved_gene_for_lookup = input_gene
            clinvar_symbol_keys = {
                symbol.casefold() for symbol in clinvar_symbols
            }
            if input_gene.casefold() not in clinvar_symbol_keys:
                add_evidence(
                    f"Input gene {input_gene} is not present in "
                    "ClinVar GeneSymbol: "
                    f"{';'.join(clinvar_symbols) if clinvar_symbols else '(empty)'}"
                )
        elif len(clinvar_symbols) == 1:
            resolved_gene_for_lookup = clinvar_symbols[0]
            update["gene"] = clinvar_symbols[0]
        elif clinvar_symbols:
            add_evidence(
                "ClinVar GeneSymbol has multiple candidates: "
                f"{';'.join(clinvar_symbols)}"
            )
        else:
            add_evidence(
                "ClinVar GeneSymbol is empty; gene left unassigned"
            )

        aligned, phenotype_records, unpaired_record = _paired_phenotypes(
            row["phenotype_list"],
            row["phenotype_ids"],
        )
        all_orpha_ids: List[str] = []
        for _name, orpha_ids in phenotype_records:
            for orpha_id in orpha_ids:
                if orpha_id not in all_orpha_ids:
                    all_orpha_ids.append(orpha_id)
        ids_text = ", ".join(all_orpha_ids)

        inheritance_value: Optional[str] = None
        inheritance_evidence: List[str] = []
        chosen_condition: Optional[str] = None
        other_conditions: List[str] = []

        if not aligned:
            if phenotype_records:
                chosen_condition = phenotype_records[0][0]
                other_conditions = [
                    name for name, _ids in phenotype_records[1:]
                ]
            inheritance_evidence.append(
                "PhenotypeList and PhenotypeIDS could not be paired; "
                "inheritance not assigned"
            )
        else:
            if unpaired_record:
                inheritance_evidence.append(
                    "condition/id lists could not be paired for one "
                    "ClinVar record"
                )

            candidates: List[Tuple[str, List[str], List[str]]] = []
            for name, orpha_ids in phenotype_records:
                if not orpha_ids:
                    continue
                inheritance_values = _unique_names(
                    self._inheritance_by_ids(orpha_ids)
                )
                if inheritance_values:
                    candidates.append(
                        (name, orpha_ids, inheritance_values)
                    )

            if candidates:
                chosen_condition = candidates[0][0]
                chosen_index = next(
                    index
                    for index, (name, _ids) in enumerate(
                        phenotype_records
                    )
                    if name == chosen_condition
                )
                other_conditions = [
                    name
                    for index, (name, _ids) in enumerate(
                        phenotype_records
                    )
                    if index != chosen_index
                ]
                candidates_all_single = all(
                    len(inheritance_values) == 1
                    for _name, _ids, inheritance_values in candidates
                )
                candidate_values = {
                    inheritance_values[0]
                    for _name, _ids, inheritance_values in candidates
                    if len(inheritance_values) == 1
                }
                if candidates_all_single and len(candidate_values) == 1:
                    inheritance_value = candidates[0][2][0]
                    inheritance_evidence.append(
                        "Orphadata inheritance via Orphanet ID "
                        f"{', '.join(candidates[0][1])} for condition "
                        f"'{chosen_condition}'"
                    )
                else:
                    ambiguity_details = "; ".join(
                        f"{name}: "
                        + ", ".join(
                            sorted(
                                inheritance_values,
                                key=str.casefold,
                            )
                        )
                        for name, _ids, inheritance_values in candidates
                    )
                    inheritance_evidence.append(
                        "ambiguous inheritance values across conditions: "
                        + ambiguity_details
                    )
            else:
                if phenotype_records:
                    chosen_condition = phenotype_records[0][0]
                    other_conditions = [
                        name for name, _ids in phenotype_records[1:]
                    ]

                if not _is_generic_condition(chosen_condition):
                    inheritance_evidence.append(
                        "No Orphadata inheritance found for condition "
                        f"'{chosen_condition}'; gene-level inference not "
                        "applied to a named condition."
                    )
                elif resolved_gene_for_lookup:
                    inheritance_from_gene = _unique_names(
                        self._inheritance_by_gene(
                            resolved_gene_for_lookup
                        )
                    )
                    if inheritance_from_gene:
                        if len(inheritance_from_gene) == 1:
                            inheritance_value = inheritance_from_gene[0]
                            inheritance_evidence.append(
                                "Orphadata inheritance via gene-level "
                                "(all linked disorders agree)"
                            )
                        else:
                            inheritance_evidence.append(
                                "Orphadata inheritance via gene-level: "
                                "ambiguous inheritance values: "
                                + ", ".join(
                                    sorted(
                                        inheritance_from_gene,
                                        key=str.casefold,
                                    )
                                )
                            )
                    else:
                        if all_orpha_ids:
                            inheritance_evidence.append(
                                "Orphadata inheritance: no Orphadata entry "
                                f"for Orphanet ID {ids_text} or gene "
                                f"{resolved_gene_for_lookup}"
                            )
                        else:
                            inheritance_evidence.append(
                                "Orphadata inheritance: no Orphadata entry "
                                f"for gene {resolved_gene_for_lookup}"
                            )
                else:
                    if all_orpha_ids:
                        inheritance_evidence.append(
                            "Orphadata inheritance: no Orphadata entry for "
                            f"Orphanet ID {ids_text}"
                        )
                    else:
                        inheritance_evidence.append(
                            "Orphadata inheritance: no Orphadata entry "
                            "(no resolved gene symbol)"
                        )

        if chosen_condition is not None:
            update["condition"] = chosen_condition
        if other_conditions:
            add_evidence(
                "other ClinVar conditions: "
                + ", ".join(other_conditions)
            )
        for item in inheritance_evidence:
            add_evidence(item)

        update["classification"] = classification
        update["evidence_sources"] = evidence
        update["inheritance"] = inheritance_value

        return variant.model_copy(update=update)
