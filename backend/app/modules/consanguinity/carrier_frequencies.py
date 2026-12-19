from __future__ import annotations

import csv
import hashlib
import io
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping


ENV_CARRIER_FREQUENCIES = "GENEGUARD_CARRIER_FREQUENCIES"

REQUIRED_COLUMNS = (
    "gene",
    "population",
    "carrier_frequency",
    "source",
    "version",
)
OPTIONAL_COLUMNS = ("detection_rate", "note")
KNOWN_COLUMNS = REQUIRED_COLUMNS + OPTIONAL_COLUMNS


class CarrierFrequencyError(ValueError):
    """
    Safe, user-facing error while loading a carrier-frequency CSV file.

    Messages use only the file basename, line number and row details so an
    API warning can never leak a local filesystem path.
    """


@dataclass(frozen=True)
class CarrierFrequencyRecord:
    """
    One validated row of the user-supplied carrier-frequency table.

    ``carrier_frequency`` is the proportion of INDIVIDUALS in the stated
    population who are heterozygous carriers of a pathogenic variant in
    this gene/condition. ``detection_rate`` is the optional proportion of
    carriers detected by the negative test used for this gene.
    """

    gene: str
    population: str
    carrier_frequency: float
    source: str
    version: str
    detection_rate: float | None = None
    note: str | None = None


def _basename_only(path_value: object) -> str | None:
    text = str(path_value).strip()
    parts = [part for part in text.replace("\\", "/").split("/") if part]
    return parts[-1] if parts else None


def _normalize_gene(gene: object) -> str:
    return str(gene).strip().upper()


def _normalize_population(population: object) -> str:
    return str(population).strip().casefold()


class CarrierFrequencyTable:
    """
    Immutable lookup table of user-supplied AR carrier frequencies.

    Frequencies are never downloaded or invented. An empty table means the
    feature is off. Lookups for both gene and population are case-insensitive
    and whitespace-tolerant.
    """

    def __init__(
        self,
        records: Iterable[CarrierFrequencyRecord] = (),
        *,
        file_name: str | None = None,
        sha256: str | None = None,
    ) -> None:
        self._records = tuple(records)
        self.file_name = _basename_only(file_name) if file_name else None
        self.sha256 = sha256
        self._by_key: dict[
            tuple[str, str], CarrierFrequencyRecord
        ] = {}
        self._by_gene: dict[str, list[CarrierFrequencyRecord]] = {}

        for record in self._records:
            gene_key = _normalize_gene(record.gene)
            population_key = _normalize_population(record.population)
            key = (gene_key, population_key)
            if key in self._by_key:
                raise ValueError(
                    "Duplicate (gene, population) entry in carrier "
                    f"frequency table: ({record.gene}, "
                    f"{record.population})."
                )
            self._by_key[key] = record
            self._by_gene.setdefault(gene_key, []).append(record)

    @property
    def records(self) -> tuple[CarrierFrequencyRecord, ...]:
        return self._records

    @property
    def row_count(self) -> int:
        return len(self._records)

    @property
    def is_empty(self) -> bool:
        return not self._records

    @property
    def versions(self) -> list[str]:
        return sorted({record.version for record in self._records})

    def has_gene(self, gene: str | None) -> bool:
        if gene is None or not str(gene).strip():
            return False
        return _normalize_gene(gene) in self._by_gene

    def lookup(
        self,
        gene: str | None,
        population: str | None,
    ) -> CarrierFrequencyRecord | None:
        if gene is None or population is None:
            return None
        gene_key = _normalize_gene(gene)
        population_key = _normalize_population(population)
        if not gene_key or not population_key:
            return None
        return self._by_key.get((gene_key, population_key))

    def populations_for(self, gene: str | None) -> list[str]:
        if gene is None or not str(gene).strip():
            return []
        records = self._by_gene.get(_normalize_gene(gene), [])
        return sorted(
            {record.population for record in records},
            key=lambda value: (value.casefold(), value),
        )

    def populations(self) -> list[str]:
        deduplicated: dict[str, str] = {}
        for record in self._records:
            key = _normalize_population(record.population)
            deduplicated.setdefault(key, record.population)
        return sorted(
            deduplicated.values(),
            key=lambda value: (value.casefold(), value),
        )

    def population_count(self) -> int:
        return len(self.populations())

    def source_description(self) -> str | None:
        """
        Return a safe source label containing the basename and version(s).
        """

        if not self.file_name:
            return None
        versions = self.versions
        if not versions:
            return self.file_name
        if len(versions) == 1:
            return f"{self.file_name} (version {versions[0]})"
        return f"{self.file_name} (versions: {', '.join(versions)})"


def _read_text(
    path_value: str,
) -> tuple[str, str, str]:
    file_name = _basename_only(path_value) or "carrier_frequencies.csv"
    try:
        raw_bytes = Path(path_value).read_bytes()
    except FileNotFoundError as exc:
        raise CarrierFrequencyError(
            f"Carrier frequency file was not found: {file_name}."
        ) from exc
    except IsADirectoryError as exc:
        raise CarrierFrequencyError(
            f"Carrier frequency path is not a file: {file_name}."
        ) from exc
    except OSError as exc:
        raise CarrierFrequencyError(
            f"Carrier frequency file could not be read: {file_name}."
        ) from exc

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CarrierFrequencyError(
            f"Carrier frequency file is not valid UTF-8: {file_name}."
        ) from exc
    return text, file_name, sha256


def _parse_probability(
    raw: str,
    *,
    field: str,
    file_name: str,
    line_number: int,
    lower: float,
    upper: float,
    lower_inclusive: bool,
    upper_inclusive: bool,
) -> float:
    token = raw.strip()
    try:
        value = float(token)
    except (TypeError, ValueError) as exc:
        raise CarrierFrequencyError(
            f"Carrier frequency file {file_name} line {line_number}: "
            f"{field} must be a number."
        ) from exc
    if not math.isfinite(value):
        raise CarrierFrequencyError(
            f"Carrier frequency file {file_name} line {line_number}: "
            f"{field} must be a finite number."
        )
    lower_ok = (
        value >= lower if lower_inclusive else value > lower
    )
    upper_ok = (
        value <= upper if upper_inclusive else value < upper
    )
    if not (lower_ok and upper_ok):
        if field == "carrier_frequency":
            requirement = "strictly between 0 and 1"
        elif field == "detection_rate":
            requirement = "in [0, 1)"
        else:
            requirement = f"in the allowed range"
        raise CarrierFrequencyError(
            f"Carrier frequency file {file_name} line {line_number}: "
            f"{field} must be {requirement}; got {value!r}."
        )
    return value


def _parse_csv_records(
    text: str,
    *,
    file_name: str,
) -> list[CarrierFrequencyRecord]:
    lines = text.splitlines(keepends=True)
    header_index: int | None = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        header_index = index
        break
    if header_index is None:
        raise CarrierFrequencyError(
            f"Carrier frequency file {file_name} is empty or missing a "
            "header row."
        )

    try:
        header_rows = list(csv.reader([lines[header_index]]))
    except csv.Error as exc:
        raise CarrierFrequencyError(
            f"Carrier frequency file {file_name} has a malformed header."
        ) from exc
    if not header_rows:
        raise CarrierFrequencyError(
            f"Carrier frequency file {file_name} is missing a header row."
        )
    header = [cell.strip().lower() for cell in header_rows[0]]
    if not any(header):
        raise CarrierFrequencyError(
            f"Carrier frequency file {file_name} has an empty header row."
        )
    if len(set(header)) != len(header):
        raise CarrierFrequencyError(
            f"Carrier frequency file {file_name} header contains duplicate "
            "column names."
        )
    missing = [
        column for column in REQUIRED_COLUMNS if column not in header
    ]
    if missing:
        raise CarrierFrequencyError(
            f"Carrier frequency file {file_name} is missing required "
            f"column(s): {', '.join(missing)}."
        )
    column_index = {
        name: header.index(name)
        for name in KNOWN_COLUMNS
        if name in header
    }

    data_text = "".join(lines[header_index + 1:])
    reader = csv.reader(io.StringIO(data_text, newline=""))
    records: list[CarrierFrequencyRecord] = []
    seen: dict[tuple[str, str], int] = {}

    try:
        for row in reader:
            line_number = (header_index + 1) + reader.line_num
            if not row or all(not cell.strip() for cell in row):
                continue
            if row[0].lstrip().startswith("#"):
                continue
            if len(row) > len(header):
                raise CarrierFrequencyError(
                    f"Carrier frequency file {file_name} line "
                    f"{line_number}: expected at most {len(header)} "
                    f"columns, got {len(row)}."
                )

            def cell(column: str) -> str:
                index = column_index.get(column)
                if index is None or index >= len(row):
                    return ""
                return row[index]

            gene = cell("gene").strip().upper()
            if not gene:
                raise CarrierFrequencyError(
                    f"Carrier frequency file {file_name} line "
                    f"{line_number}: gene must not be empty."
                )
            population = cell("population").strip()
            if not population:
                raise CarrierFrequencyError(
                    f"Carrier frequency file {file_name} line "
                    f"{line_number}: population must not be empty."
                )
            carrier_frequency = _parse_probability(
                cell("carrier_frequency"),
                field="carrier_frequency",
                file_name=file_name,
                line_number=line_number,
                lower=0.0,
                upper=1.0,
                lower_inclusive=False,
                upper_inclusive=False,
            )
            detection_raw = cell("detection_rate").strip()
            if detection_raw:
                detection_rate: float | None = _parse_probability(
                    detection_raw,
                    field="detection_rate",
                    file_name=file_name,
                    line_number=line_number,
                    lower=0.0,
                    upper=1.0,
                    lower_inclusive=True,
                    upper_inclusive=False,
                )
            else:
                detection_rate = None
            source = cell("source").strip()
            if not source:
                raise CarrierFrequencyError(
                    f"Carrier frequency file {file_name} line "
                    f"{line_number}: source must not be empty."
                )
            version = cell("version").strip()
            if not version:
                raise CarrierFrequencyError(
                    f"Carrier frequency file {file_name} line "
                    f"{line_number}: version must not be empty."
                )
            note = cell("note").strip() or None

            key = (gene, _normalize_population(population))
            if key in seen:
                first_line = seen[key]
                raise CarrierFrequencyError(
                    f"Carrier frequency file {file_name} line "
                    f"{line_number}: duplicate (gene, population) entry "
                    f"({gene}, {population}); first defined on line "
                    f"{first_line}."
                )
            seen[key] = line_number
            records.append(
                CarrierFrequencyRecord(
                    gene=gene,
                    population=population,
                    carrier_frequency=carrier_frequency,
                    source=source,
                    version=version,
                    detection_rate=detection_rate,
                    note=note,
                )
            )
    except csv.Error as exc:
        raise CarrierFrequencyError(
            f"Carrier frequency file {file_name} contains malformed CSV."
        ) from exc

    return records


def load_carrier_frequencies(
    path: str | os.PathLike[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> CarrierFrequencyTable:
    """
    Load the user-supplied carrier-frequency CSV.

    When ``path`` is omitted, the path is read from
    ``GENEGUARD_CARRIER_FREQUENCIES``. An unset or blank environment variable
    returns an empty table (the feature is off) and is not an error. Missing
    files, missing columns, duplicate rows and any invalid row raise
    ``CarrierFrequencyError`` with a clear message and line number; invalid
    rows are never silently skipped.
    """

    if path is None:
        env = os.environ if environ is None else environ
        raw_path = env.get(ENV_CARRIER_FREQUENCIES, "")
        if raw_path is None or not str(raw_path).strip():
            return CarrierFrequencyTable()
        path_value = str(raw_path).strip()
    else:
        path_value = str(path).strip()
        if not path_value:
            raise CarrierFrequencyError(
                "Carrier frequency file path is empty."
            )

    text, file_name, sha256 = _read_text(path_value)
    records = _parse_csv_records(text, file_name=file_name)
    return CarrierFrequencyTable(
        records,
        file_name=file_name,
        sha256=sha256,
    )
