from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends
from pathlib import Path
import tempfile
import shutil

from sqlalchemy.orm import Session

from app.core.database.session import get_db

from .models import PRSScore
from .model_registry import PRS_MODELS
from .prs_pipeline import run_prs_pipeline
from .vcf_parser import get_vcf_sample_id


router = APIRouter(
    prefix="/prs",
    tags=["PRS"],
)

PERSISTABLE_STATUSES = {"CALCULATED", "PARTIAL_COVERAGE"}

SAVE_SKIPPED_NOTICE = (
    "This result was not saved; any earlier saved result for this patient "
    "and disease is unchanged."
)


def _skip_reason(result: dict) -> str:
    status = result.get("status")

    if status == "BUILD_MISMATCH":
        return "Genome build mismatch prevented PRS calculation."

    if status == "INSUFFICIENT_COVERAGE":
        return (
            "Insufficient coverage: no matched variants had a valid, "
            "scoreable genotype."
        )

    if status == "ERROR":
        return "PRS calculation failed."

    if status not in PERSISTABLE_STATUSES:
        return f"Result status {status!r} is not eligible for saving."

    return "PRS value is missing."


def _mark_result_skipped(result: dict) -> None:
    reason = _skip_reason(result)
    result["saved"] = False
    result["save_skipped_reason"] = reason

    message = (
        result.get("message")
        or result.get("error")
        or reason
    )
    lower_message = message.lower()

    if (
        "not saved" not in lower_message
        or "earlier saved result" not in lower_message
    ):
        message = (
            f"{message.rstrip()} "
            f"{SAVE_SKIPPED_NOTICE}"
        )

    result["message"] = message


def _mark_result_saved(result: dict) -> None:
    result["saved"] = True
    result["save_skipped_reason"] = None


def _get_vcf_sample_id(vcf_path: Path) -> str:
    """
    Read the single sample ID from the VCF #CHROM header line.

    The VCF sample ID is used internally by the PRS pipeline.
    It is NOT used as the application's patient_id.
    """

    try:
        return get_vcf_sample_id(vcf_path)
    except (ValueError, OSError) as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc


@router.post("/calculate")
async def calculate_prs(
    patient_id: str = Form(...),
    vcf: UploadFile = File(...),
    vcf_index: UploadFile | None = File(None),
    db: Session = Depends(get_db),
):
    """
    Calculate PRS for all configured diseases from one patient VCF.

    patient_id:
        GeneGuard's application-level unique patient ID.

    vcf:
        Patient genotype VCF (.vcf.gz).

    vcf_index:
        Optional VCF index (.tbi). Accepted for backward compatibility
        and ignored; PRS parsing does not require an index.
    """

    # --------------------------------------------------
    # Validate VCF
    # --------------------------------------------------

    if not vcf.filename:
        raise HTTPException(
            status_code=400,
            detail="VCF file is required.",
        )

    if not vcf.filename.lower().endswith(".vcf.gz"):
        raise HTTPException(
            status_code=400,
            detail="Compressed VCF (.vcf.gz) required.",
        )

    # --------------------------------------------------
    # Validate optional VCF index
    #
    # The .tbi upload is accepted for backward compatibility
    # but ignored: the pure-Python VCF reader streams the file
    # sequentially and does not need indexing.
    # --------------------------------------------------

    if vcf_index is not None:

        if (
            not vcf_index.filename
            or not vcf_index.filename.lower().endswith(".tbi")
        ):
            raise HTTPException(
                status_code=400,
                detail="VCF index must be a .tbi file.",
            )

    # --------------------------------------------------
    # Validate GeneGuard patient ID
    # --------------------------------------------------

    if not patient_id.strip():
        raise HTTPException(
            status_code=400,
            detail="patient_id is required.",
        )

    patient_id = patient_id.strip()

    # --------------------------------------------------
    # Temporary working directory
    # --------------------------------------------------

    temp_dir = Path(
        tempfile.mkdtemp()
    )

    vcf_path = (
        temp_dir / "input.vcf.gz"
    )

    try:

        # --------------------------------------------------
        # Save uploaded VCF
        # --------------------------------------------------

        with vcf_path.open("wb") as file:
            shutil.copyfileobj(
                vcf.file,
                file,
            )

        # --------------------------------------------------
        # Discover VCF sample ID automatically
        # --------------------------------------------------

        vcf_sample_id = _get_vcf_sample_id(
            vcf_path
        )

        # --------------------------------------------------
        # Calculate all configured PRS models
        # --------------------------------------------------

        results = []

        for disease, model in PRS_MODELS.items():

            try:

                result = run_prs_pipeline(
                    vcf_path=str(
                        vcf_path
                    ),
                    pgs_path=str(
                        model["path"]
                    ),
                    disease=disease,
                    sample_id=vcf_sample_id,
                    match_type=model[
                        "match_type"
                    ],
                )

                # Override the application-facing ID.
                #
                # The calculation itself uses the
                # VCF's internal sample ID.
                result["patient_id"] = patient_id

                # Keep the biological VCF sample ID
                # visible for traceability.
                result["vcf_sample_id"] = (
                    vcf_sample_id
                )

                results.append(result)

            except Exception as exc:

                results.append(
                    {
                        "disease": disease,
                        "patient_id": patient_id,
                        "vcf_sample_id": vcf_sample_id,
                        "pgs_id": model["pgs_id"],
                        "status": "ERROR",
                        "error": str(exc),
                    }
                )

        # --------------------------------------------------
        # Save results to PostgreSQL
        # --------------------------------------------------

        try:

            for result in results:

                status = result.get("status")

                if (
                    status not in PERSISTABLE_STATUSES
                    or result.get("prs") is None
                ):
                    _mark_result_skipped(result)
                    continue

                existing_score = (
                    db.query(PRSScore)
                    .filter(
                        PRSScore.patient_id
                        == patient_id,
                        PRSScore.disease
                        == result["disease"],
                    )
                    .first()
                )

                if existing_score:

                    existing_score.raw_prs = (
                        result["prs"]
                    )

                    existing_score.score_100 = (
                        result.get("score_100")
                    )

                    existing_score.score_100_status = (
                        result.get(
                            "score_100_status",
                            "NO_VALID_REFERENCE",
                        )
                    )

                    existing_score.score_100_reference = (
                        result.get("score_100_reference")
                    )

                else:

                    db.add(
                        PRSScore(
                            patient_id=patient_id,
                            disease=result["disease"],
                            raw_prs=result["prs"],
                            score_100=result.get(
                                "score_100"
                            ),
                            score_100_status=result.get(
                                "score_100_status",
                                "NO_VALID_REFERENCE",
                            ),
                            score_100_reference=result.get(
                                "score_100_reference"
                            ),
                        )
                    )

                _mark_result_saved(result)

            db.commit()

        except Exception:
            db.rollback()
            raise

        # --------------------------------------------------
        # Return results
        # --------------------------------------------------

        return {
            "patient_id": patient_id,
            "vcf_sample_id": vcf_sample_id,
            "diseases_processed": len(results),
            "results": results,
        }

    except HTTPException:
        raise

    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail=str(exc),
        ) from exc

    finally:

        shutil.rmtree(
            temp_dir,
            ignore_errors=True,
        )