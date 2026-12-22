from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from contextlib import suppress
from typing import Any

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from .reference_index import read_index_info
from .carrier_frequencies import (
    CarrierFrequencyError,
    load_carrier_frequencies,
)
from .explanation import (
    explain,
    get_llm_provider,
    is_llm_enabled,
)
from .report_builder import render_report_html
from .request_parsing import (
    MAX_VCF_CHUNK_SIZE,
    RequestFieldError,
    parse_assessment_form,
    read_max_vcf_mb,
    upload_suffix_for_filename,
)
from .roh import RohOptions
from .schemas import (
    AnnotationStatusResponse,
    CarrierFrequencyStatus,
    ConsanguinityInfo,
    Explanation,
    OffspringRiskAssessmentResponse,
)
from .service import assess_offspring_risk_from_vcfs
from .vcf_parser import VcfParseError, VcfParseOptions


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/consanguinity",
    tags=["consanguinity"],
)

_GENERIC_ERROR_DETAIL = "Assessment failed due to an internal error."
_REPORT_MAX_BODY_BYTES = 2 * 1024 * 1024
_EXPLAIN_MAX_BODY_BYTES = 2 * 1024 * 1024
_REPORT_DOWNLOAD_FILENAME = "geneguard_module4_report.html"
_REPORT_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; "
        "base-uri 'none'; form-action 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


def _error_response(
    status_code: int,
    detail: str,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"detail": detail},
    )


def _remove_file(path: str | None) -> None:
    if not path:
        return
    with suppress(OSError):
        if os.path.exists(path):
            os.remove(path)


async def _read_report_body(
    request: Request,
    max_bytes: int,
) -> tuple[bytes, bool]:
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > max_bytes:
                return b"", True
        except ValueError:
            pass
    buffer = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            return b"", True
    return bytes(buffer), False


def _basename_only(path_value: str) -> str | None:
    parts = [
        part
        for part in re.split(r"[\\/]", path_value.strip())
        if part
    ]
    return parts[-1] if parts else None


def _is_own_service_validation_error(exc: ValueError) -> bool:
    message = str(exc)
    return message.startswith("penetrance must be")


async def _stream_upload_to_tempfile(
    upload: UploadFile,
    field_name: str,
    *,
    max_bytes: int,
    max_vcf_mb: float,
    temp_paths: list[str],
) -> str:
    suffix = upload_suffix_for_filename(upload.filename, field_name)
    temp_file = tempfile.NamedTemporaryFile(
        mode="wb",
        suffix=suffix,
        delete=False,
    )
    temp_path = temp_file.name
    temp_paths.append(temp_path)

    total_bytes = 0
    with temp_file as handle:
        while True:
            remaining = max_bytes - total_bytes
            read_size = max(
                1,
                min(MAX_VCF_CHUNK_SIZE, remaining + 1),
            )
            chunk = await upload.read(read_size)
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=(
                        f"{field_name} exceeds the maximum upload size "
                        f"of {max_vcf_mb:g} MB."
                    ),
                )
            handle.write(chunk)

    if total_bytes == 0:
        raise RequestFieldError(
            field_name,
            f"{field_name} upload is empty.",
        )

    logger.info(
        "Upload received: field=%s bytes=%d",
        field_name,
        total_bytes,
    )
    return temp_path


def _build_carrier_frequency_status() -> CarrierFrequencyStatus:
    """
    Summarize optional carrier-frequency configuration without paths.
    """

    path_value = os.environ.get(
        "GENEGUARD_CARRIER_FREQUENCIES",
        "",
    ).strip()
    if not path_value:
        return CarrierFrequencyStatus()

    file_name = _basename_only(path_value)
    try:
        table = load_carrier_frequencies()
    except CarrierFrequencyError as exc:
        message = str(exc).replace("\r", " ").replace("\n", " ").strip()
        return CarrierFrequencyStatus(
            configured=True,
            file_name=file_name,
            error=message or "Carrier frequency file could not be loaded.",
        )
    except Exception:  # noqa: BLE001 - status endpoint must not fail
        logger.warning(
            "Carrier frequency metadata could not be read."
        )
        return CarrierFrequencyStatus(
            configured=True,
            file_name=file_name,
            error="Carrier frequency file could not be loaded.",
        )

    return CarrierFrequencyStatus(
        configured=True,
        file_name=table.file_name or file_name,
        versions=table.versions,
        row_count=table.row_count,
        population_count=table.population_count(),
    )


def _build_annotation_status() -> AnnotationStatusResponse:
    reference_index_path = os.environ.get(
        "GENEGUARD_REFERENCE_INDEX",
        "",
    ).strip()
    live_clinvar_enabled = (
        os.environ.get("GENEGUARD_ALLOW_LIVE_CLINVAR", "").strip()
        == "1"
    )
    default_assembly = (
        os.environ.get("GENEGUARD_DEFAULT_ASSEMBLY", "").strip()
        or "GRCh38"
    )
    max_vcf_mb = read_max_vcf_mb(logger=logger)
    carrier_frequencies = _build_carrier_frequency_status()
    llm_enabled = is_llm_enabled()

    if reference_index_path:
        index_file_name = _basename_only(reference_index_path)
        indexed_at: str | None = None
        row_counts: dict[str, int] = {}
        source_file_names: list[str] = []
        error: str | None = None
        try:
            info = read_index_info(reference_index_path)
        except FileNotFoundError:
            error = "Reference index file was not found."
        except ValueError:
            error = "Reference index is invalid or unreadable."
        except Exception:
            logger.warning(
                "Reference index metadata could not be read."
            )
            error = "Reference index metadata could not be read."
        else:
            indexed_at = info.indexed_at or None
            row_counts = {
                "clinvar_rows_total": info.clinvar_rows_total,
                "clinvar_rows_indexed": info.clinvar_rows_indexed,
                "clinvar_rows_skipped": info.clinvar_rows_skipped,
                "orphanet_gene_associations_indexed": (
                    info.orphanet_gene_associations_indexed
                ),
                "orphanet_gene_associations_ignored": (
                    info.orphanet_gene_associations_ignored
                ),
                "orphanet_inheritance_rows": (
                    info.orphanet_inheritance_rows
                ),
            }
            source_file_names = sorted(
                str(details["name"])
                for details in info.source_files.values()
                if isinstance(details, dict) and details.get("name")
            )
        return AnnotationStatusResponse(
            configured=True,
            source="offline_index",
            index_file_name=index_file_name,
            indexed_at=indexed_at,
            row_counts=row_counts,
            source_file_names=source_file_names,
            error=error,
            default_assembly=default_assembly,
            live_clinvar_enabled=live_clinvar_enabled,
            max_vcf_mb=max_vcf_mb,
            carrier_frequencies=carrier_frequencies,
            llm_enabled=llm_enabled,
        )

    if live_clinvar_enabled:
        return AnnotationStatusResponse(
            configured=True,
            source="live_clinvar",
            default_assembly=default_assembly,
            live_clinvar_enabled=True,
            max_vcf_mb=max_vcf_mb,
            carrier_frequencies=carrier_frequencies,
            llm_enabled=llm_enabled,
        )

    return AnnotationStatusResponse(
        configured=False,
        source="none",
        default_assembly=default_assembly,
        live_clinvar_enabled=False,
        max_vcf_mb=max_vcf_mb,
        carrier_frequencies=carrier_frequencies,
        llm_enabled=llm_enabled,
    )


@router.post("/assess-vcf", response_model=None)
async def assess_vcf(
    parent1_vcf: UploadFile = File(...),
    parent2_vcf: UploadFile = File(...),
    relationship: str = Form("unknown"),
    user_inbreeding_coefficient: str | None = Form(None),
    relationship_notes: str | None = Form(None),
    family_history: str = Form("[]"),
    previous_children: str = Form("[]"),
    parent1_sex: str | None = Form(None),
    parent2_sex: str | None = Form(None),
    parent1_tested_negative_genes: str | None = Form(None),
    parent2_tested_negative_genes: str | None = Form(None),
    penetrance: str | None = Form(None),
    parent1_sample: str | None = Form(None),
    parent2_sample: str | None = Form(None),
    require_pass: str | None = Form(None),
    min_depth: str | None = Form(None),
    min_genotype_quality: str | None = Form(None),
    compute_roh: str | None = Form(None),
    roh_min_length_mb: str | None = Form(None),
    roh_min_sites: str | None = Form(None),
    population: str | None = Form(None),
) -> OffspringRiskAssessmentResponse | JSONResponse:
    """
    Assess offspring genetic risk using two uploaded parental VCF files.

    The original four-field request (parent1_vcf, parent2_vcf, relationship,
    family_history) remains supported. Optional fields add parental sex,
    explicit tested-negative gene assertions, penetrance, sample selection,
    and VCF parse filters.
    """

    temp_paths: list[str] = []
    try:
        try:
            form = parse_assessment_form(
                relationship=relationship,
                user_inbreeding_coefficient=(
                    user_inbreeding_coefficient
                ),
                relationship_notes=relationship_notes,
                family_history=family_history,
                previous_children=previous_children,
                parent1_sex=parent1_sex,
                parent2_sex=parent2_sex,
                parent1_tested_negative_genes=(
                    parent1_tested_negative_genes
                ),
                parent2_tested_negative_genes=(
                    parent2_tested_negative_genes
                ),
                penetrance=penetrance,
                parent1_sample=parent1_sample,
                parent2_sample=parent2_sample,
                require_pass=require_pass,
                min_depth=min_depth,
                min_genotype_quality=min_genotype_quality,
                compute_roh=compute_roh,
                roh_min_length_mb=roh_min_length_mb,
                roh_min_sites=roh_min_sites,
                population=population,
            )
            max_vcf_mb = read_max_vcf_mb(logger=logger)
            max_vcf_bytes = int(max_vcf_mb * 1024 * 1024)
            parent1_temp_path = await _stream_upload_to_tempfile(
                parent1_vcf,
                "parent1_vcf",
                max_bytes=max_vcf_bytes,
                max_vcf_mb=max_vcf_mb,
                temp_paths=temp_paths,
            )
            parent2_temp_path = await _stream_upload_to_tempfile(
                parent2_vcf,
                "parent2_vcf",
                max_bytes=max_vcf_bytes,
                max_vcf_mb=max_vcf_mb,
                temp_paths=temp_paths,
            )
        except RequestFieldError as exc:
            return _error_response(422, str(exc))
        except HTTPException as exc:
            return _error_response(
                exc.status_code,
                str(exc.detail),
            )

        parent1_options = VcfParseOptions(
            sample=form.parent1_sample,
            require_pass=form.require_pass,
            min_depth=form.min_depth,
            min_genotype_quality=form.min_genotype_quality,
        )
        parent2_options = VcfParseOptions(
            sample=form.parent2_sample,
            require_pass=form.require_pass,
            min_depth=form.min_depth,
            min_genotype_quality=form.min_genotype_quality,
        )
        consanguinity = ConsanguinityInfo(
            relationship=form.relationship,
            user_inbreeding_coefficient=(
                form.user_inbreeding_coefficient
            ),
            relationship_notes=form.relationship_notes,
        )
        roh_options = RohOptions(
            require_pass=form.require_pass,
            min_depth=form.min_depth,
            min_genotype_quality=form.min_genotype_quality,
            min_length_bp=int(
                round(form.roh_min_length_mb * 1_000_000)
            ),
            min_sites=form.roh_min_sites,
        )

        try:
            result = await run_in_threadpool(
                assess_offspring_risk_from_vcfs,
                parent1_temp_path,
                parent2_temp_path,
                consanguinity,
                form.family_history,
                previous_children=form.previous_children,
                parent1_sex=form.parent1_sex,
                parent2_sex=form.parent2_sex,
                parent1_tested_negative_genes=(
                    form.parent1_tested_negative_genes
                ),
                parent2_tested_negative_genes=(
                    form.parent2_tested_negative_genes
                ),
                penetrance=form.penetrance,
                parent1_parse_options=parent1_options,
                parent2_parse_options=parent2_options,
                compute_roh=form.compute_roh,
                roh_options=roh_options,
                population=form.population,
            )
        except VcfParseError as exc:
            logger.info("Assessment rejected: VCF parse error")
            content: dict[str, Any] = {"detail": str(exc)}
            parent = getattr(exc, "parent", None)
            if parent in {"parent1", "parent2"}:
                content["parent"] = parent
            return JSONResponse(status_code=422, content=content)
        except ValueError as exc:
            if _is_own_service_validation_error(exc):
                return _error_response(422, str(exc))
            raise

        logger.info(
            "Assessment completed: risks=%d findings=%d",
            len(result.risks),
            len(result.findings),
        )
        return result

    except RequestFieldError as exc:
        return _error_response(422, str(exc))
    except HTTPException as exc:
        return _error_response(exc.status_code, str(exc.detail))
    except Exception:
        logger.exception(
            "Unexpected error during assessment request"
        )
        return _error_response(500, _GENERIC_ERROR_DETAIL)
    finally:
        for temp_path in temp_paths:
            _remove_file(temp_path)
        for upload in (parent1_vcf, parent2_vcf):
            with suppress(Exception):
                await upload.close()


def _current_indexed_at() -> str | None:
    """Return local reference-index metadata date when available."""

    reference_index_path = os.environ.get(
        "GENEGUARD_REFERENCE_INDEX",
        "",
    ).strip()
    if not reference_index_path:
        return None
    try:
        info = read_index_info(reference_index_path)
    except Exception:  # noqa: BLE001 - attribution date is optional
        return None
    return info.indexed_at or None


@router.get(
    "/annotation-status",
    response_model=AnnotationStatusResponse,
)
async def annotation_status() -> AnnotationStatusResponse:
    """
    Return read-only annotation source configuration and upload limits.
    """

    return _build_annotation_status()


@router.post(
    "/report",
    response_class=HTMLResponse,
    response_model=None,
)
async def report(
    request: Request,
    download: bool = False,
) -> HTMLResponse | JSONResponse:
    """
    Render a standalone HTML report for an existing assessment response.

    The request body is a JSON OffspringRiskAssessmentResponse. Nothing is
    stored, and the request body is never logged.
    """

    body, too_large = await _read_report_body(
        request,
        _REPORT_MAX_BODY_BYTES,
    )
    if too_large:
        return _error_response(
            413,
            "Report request body exceeds the 2 MB limit.",
        )
    if not body:
        return _error_response(
            422,
            "Invalid report request: request body must be JSON.",
        )
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _error_response(
            422,
            "Invalid report request: request body must be valid JSON.",
        )
    if not isinstance(payload, dict):
        return _error_response(
            422,
            "Invalid report request: JSON body must be an object.",
        )
    try:
        assessment = OffspringRiskAssessmentResponse.model_validate(
            payload
        )
    except ValidationError:
        return _error_response(
            422,
            "Invalid report request: body does not match the "
            "assessment response schema.",
        )
    try:
        html_content = render_report_html(
            assessment,
            indexed_at=_current_indexed_at(),
        )
    except Exception:
        logger.exception("Unexpected error while rendering report")
        return _error_response(500, "Report could not be rendered.")
    headers = dict(_REPORT_SECURITY_HEADERS)
    if download:
        headers["Content-Disposition"] = (
            f'attachment; filename="{_REPORT_DOWNLOAD_FILENAME}"'
        )
    return HTMLResponse(
        content=html_content,
        media_type="text/html",
        headers=headers,
    )


@router.post("/explain", response_model=Explanation)
async def explain_assessment(
    request: Request,
    response: Response,
) -> Explanation | JSONResponse:
    """
    Return a grounded plain-language explanation for an assessment response.

    The request body is a JSON OffspringRiskAssessmentResponse. LLM output
    is used only when explicitly enabled and a provider is registered and
    passes validation; otherwise a deterministic template is returned.
    Nothing is stored, and the request body is never logged.
    """

    body, too_large = await _read_report_body(
        request,
        _EXPLAIN_MAX_BODY_BYTES,
    )
    if too_large:
        return _error_response(
            413,
            "Explanation request body exceeds the 2 MB limit.",
        )
    if not body:
        return _error_response(
            422,
            "Invalid explanation request: request body must be JSON.",
        )
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _error_response(
            422,
            "Invalid explanation request: request body must be valid JSON.",
        )
    if not isinstance(payload, dict):
        return _error_response(
            422,
            "Invalid explanation request: JSON body must be an object.",
        )
    try:
        assessment = OffspringRiskAssessmentResponse.model_validate(
            payload
        )
    except ValidationError:
        return _error_response(
            422,
            "Invalid explanation request: body does not match the "
            "assessment response schema.",
        )
    provider = get_llm_provider()
    enabled = is_llm_enabled(provider)
    try:
        result = await run_in_threadpool(
            explain,
            assessment,
            provider,
            enabled,
        )
    except Exception:
        logger.info("Explanation generation failed unexpectedly")
        return _error_response(
            500,
            "Explanation could not be generated.",
        )
    for header, value in _REPORT_SECURITY_HEADERS.items():
        response.headers[header] = value
    return result
