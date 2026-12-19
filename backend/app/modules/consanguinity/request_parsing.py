from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from typing import Any, Mapping

from pydantic import ValidationError

from .schemas import (
    ConsanguinityType,
    FamilyHistoryEntry,
    ParentSex,
)


MAX_NEGATIVE_GENES = 500
MAX_GENE_SYMBOL_LENGTH = 30
MAX_FAMILY_HISTORY_BYTES = 100 * 1024
DEFAULT_MAX_VCF_MB = 50.0
MAX_VCF_CHUNK_SIZE = 1024 * 1024

_GENE_SYMBOL_PATTERN = re.compile(r"^[A-Z0-9._-]+$")
_GENE_DELIMITER_PATTERN = re.compile(r"[,;\s]+")


class RequestFieldError(ValueError):
    """
    Safe validation error for a request form field.

    Messages are written for direct return to API clients and never include
    internal exception representations or paths.
    """

    def __init__(self, field: str, detail: str) -> None:
        self.field = field
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class ParsedAssessmentForm:
    relationship: ConsanguinityType
    family_history: list[FamilyHistoryEntry]
    parent1_sex: ParentSex
    parent2_sex: ParentSex
    parent1_tested_negative_genes: list[str]
    parent2_tested_negative_genes: list[str]
    penetrance: float | None
    parent1_sample: str | None
    parent2_sample: str | None
    require_pass: bool
    min_depth: int | None
    min_genotype_quality: int | None


def _normalize_token(raw: str) -> str:
    return raw.strip().lower()


def parse_consanguinity_relationship(
    raw: str | None,
) -> ConsanguinityType:
    if raw is None:
        return ConsanguinityType.UNKNOWN
    if isinstance(raw, ConsanguinityType):
        return raw
    token = _normalize_token(str(raw))
    if not token:
        return ConsanguinityType.UNKNOWN
    try:
        return ConsanguinityType(token)
    except ValueError as exc:
        allowed = ", ".join(item.value for item in ConsanguinityType)
        raise RequestFieldError(
            "relationship",
            f"relationship must be one of: {allowed}.",
        ) from exc


def parse_parent_sex(
    raw: str | None,
    field_name: str,
) -> ParentSex:
    if raw is None:
        return ParentSex.UNKNOWN
    if isinstance(raw, ParentSex):
        return raw
    token = _normalize_token(str(raw))
    if not token:
        return ParentSex.UNKNOWN
    try:
        return ParentSex(token)
    except ValueError as exc:
        allowed = ", ".join(item.value for item in ParentSex)
        raise RequestFieldError(
            field_name,
            f"{field_name} must be one of: {allowed}.",
        ) from exc


def parse_optional_bool(
    raw: str | bool | None,
    field_name: str,
    *,
    default: bool,
) -> bool:
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    token = str(raw).strip().lower()
    if token in {"true", "1", "yes", "on"}:
        return True
    if token in {"false", "0", "no", "off"}:
        return False
    raise RequestFieldError(
        field_name,
        f"{field_name} must be a boolean (true or false).",
    )


def parse_optional_nonnegative_int(
    raw: str | int | None,
    field_name: str,
) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise RequestFieldError(
            field_name,
            f"{field_name} must be a non-negative integer.",
        )
    if isinstance(raw, int):
        if raw < 0:
            raise RequestFieldError(
                field_name,
                f"{field_name} must be a non-negative integer.",
            )
        return raw
    token = str(raw).strip()
    if not token:
        return None
    if not re.fullmatch(r"[+-]?\d+", token):
        raise RequestFieldError(
            field_name,
            f"{field_name} must be a non-negative integer.",
        )
    value = int(token)
    if value < 0:
        raise RequestFieldError(
            field_name,
            f"{field_name} must be a non-negative integer.",
        )
    return value


def parse_optional_sample(
    raw: str | None,
    field_name: str,
) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise RequestFieldError(
            field_name,
            f"{field_name} must be a string.",
        )
    token = raw.strip()
    if not token:
        return None
    return token


def parse_penetrance(
    raw: str | float | int | None,
) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise RequestFieldError(
            "penetrance",
            "penetrance must be between 0 and 1.",
        )
    if isinstance(raw, str):
        token = raw.strip()
        if not token:
            return None
        source: Any = token
    else:
        source = raw
    try:
        value = float(source)
    except (TypeError, ValueError) as exc:
        raise RequestFieldError(
            "penetrance",
            "penetrance must be a number between 0 and 1.",
        ) from exc
    if not math.isfinite(value) or not (0.0 <= value <= 1.0):
        raise RequestFieldError(
            "penetrance",
            f"penetrance must be between 0 and 1; got {value!r}.",
        )
    return value


def _validate_gene_symbol(
    symbol: str,
    field_name: str,
) -> str:
    if len(symbol) > MAX_GENE_SYMBOL_LENGTH:
        raise RequestFieldError(
            field_name,
            f"{field_name} contains a gene symbol longer than "
            f"{MAX_GENE_SYMBOL_LENGTH} characters.",
        )
    if not _GENE_SYMBOL_PATTERN.fullmatch(symbol):
        raise RequestFieldError(
            field_name,
            f"{field_name} contains an invalid gene symbol.",
        )
    return symbol


def _parse_negative_gene_items(
    raw: Any,
    field_name: str,
) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise RequestFieldError(
                    field_name,
                    f"{field_name} must be a JSON list of gene symbols "
                    "or a delimited list of symbols.",
                ) from exc
            if not isinstance(parsed, list):
                raise RequestFieldError(
                    field_name,
                    f"{field_name} must be a JSON list of gene symbols "
                    "or a delimited list of symbols.",
                )
            raw_items: list[Any] = parsed
        else:
            raw_items = _GENE_DELIMITER_PATTERN.split(stripped)
    elif isinstance(raw, (list, tuple)):
        raw_items = list(raw)
    else:
        raise RequestFieldError(
            field_name,
            f"{field_name} must be a JSON list of gene symbols or a "
            "delimited list of symbols.",
        )

    normalized: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        if not isinstance(item, str):
            raise RequestFieldError(
                field_name,
                f"{field_name} must contain only gene symbol strings.",
            )
        symbol = item.strip().upper()
        if not symbol:
            continue
        _validate_gene_symbol(symbol, field_name)
        if symbol in seen:
            continue
        seen.add(symbol)
        normalized.append(symbol)
        if len(normalized) > MAX_NEGATIVE_GENES:
            raise RequestFieldError(
                field_name,
                f"{field_name} supports at most "
                f"{MAX_NEGATIVE_GENES} genes.",
            )
    return normalized


def parse_tested_negative_genes(
    raw: str | list[str] | None,
    field_name: str,
) -> list[str]:
    """
    Parse an explicit tested-negative gene list.

    Accepts a JSON list (``["CFTR", "HBB"]``) or comma/semicolon/whitespace
    delimited symbols. Symbols are uppercased, de-duplicated in input order,
    and validated. Empty items are ignored.
    """

    return _parse_negative_gene_items(raw, field_name)


def parse_family_history(
    raw: str | None,
) -> list[FamilyHistoryEntry]:
    if raw is None:
        return []
    if not isinstance(raw, str):
        raise RequestFieldError(
            "family_history",
            "family_history must be a JSON list.",
        )
    if len(raw.encode("utf-8")) > MAX_FAMILY_HISTORY_BYTES:
        raise RequestFieldError(
            "family_history",
            "family_history must not exceed 100 KB.",
        )
    if not raw.strip():
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RequestFieldError(
            "family_history",
            "family_history must be valid JSON.",
        ) from exc
    if not isinstance(parsed, list):
        raise RequestFieldError(
            "family_history",
            "family_history must be a JSON list.",
        )
    entries: list[FamilyHistoryEntry] = []
    for item in parsed:
        if not isinstance(item, dict):
            raise RequestFieldError(
                "family_history",
                "family_history contains an invalid entry.",
            )
        try:
            entries.append(FamilyHistoryEntry.model_validate(item))
        except ValidationError as exc:
            raise RequestFieldError(
                "family_history",
                "family_history contains an invalid entry.",
            ) from exc
    return entries


def parse_assessment_form(
    *,
    relationship: str | None = None,
    family_history: str | None = "[]",
    parent1_sex: str | None = None,
    parent2_sex: str | None = None,
    parent1_tested_negative_genes: str | None = None,
    parent2_tested_negative_genes: str | None = None,
    penetrance: str | None = None,
    parent1_sample: str | None = None,
    parent2_sample: str | None = None,
    require_pass: str | None = None,
    min_depth: str | None = None,
    min_genotype_quality: str | None = None,
) -> ParsedAssessmentForm:
    return ParsedAssessmentForm(
        relationship=parse_consanguinity_relationship(relationship),
        family_history=parse_family_history(family_history),
        parent1_sex=parse_parent_sex(parent1_sex, "parent1_sex"),
        parent2_sex=parse_parent_sex(parent2_sex, "parent2_sex"),
        parent1_tested_negative_genes=parse_tested_negative_genes(
            parent1_tested_negative_genes,
            "parent1_tested_negative_genes",
        ),
        parent2_tested_negative_genes=parse_tested_negative_genes(
            parent2_tested_negative_genes,
            "parent2_tested_negative_genes",
        ),
        penetrance=parse_penetrance(penetrance),
        parent1_sample=parse_optional_sample(
            parent1_sample,
            "parent1_sample",
        ),
        parent2_sample=parse_optional_sample(
            parent2_sample,
            "parent2_sample",
        ),
        require_pass=parse_optional_bool(
            require_pass,
            "require_pass",
            default=True,
        ),
        min_depth=parse_optional_nonnegative_int(
            min_depth,
            "min_depth",
        ),
        min_genotype_quality=parse_optional_nonnegative_int(
            min_genotype_quality,
            "min_genotype_quality",
        ),
    )


def upload_suffix_for_filename(
    filename: str | None,
    field_name: str,
) -> str:
    """
    Validate an upload filename suffix without using the name as a path.
    """

    if not filename or not isinstance(filename, str):
        raise RequestFieldError(
            field_name,
            f"{field_name} must have a .vcf or .vcf.gz filename.",
        )
    lowered = filename.strip().lower()
    if lowered.endswith(".vcf.gz"):
        return ".vcf.gz"
    if lowered.endswith(".vcf"):
        return ".vcf"
    raise RequestFieldError(
        field_name,
        f"{field_name} must have a .vcf or .vcf.gz filename.",
    )


def read_max_vcf_mb(
    environ: Mapping[str, str] | None = None,
    *,
    logger: Any = None,
) -> float:
    env = os.environ if environ is None else environ
    raw = env.get("GENEGUARD_MAX_VCF_MB")
    if raw is None or not str(raw).strip():
        return DEFAULT_MAX_VCF_MB
    try:
        value = float(str(raw).strip())
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        if logger is not None:
            logger.warning(
                "Invalid GENEGUARD_MAX_VCF_MB value; using default "
                "%.1f MB limit.",
                DEFAULT_MAX_VCF_MB,
            )
        return DEFAULT_MAX_VCF_MB
    return value
