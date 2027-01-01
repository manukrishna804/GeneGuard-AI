from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database.session import get_db
from app.modules.family_pedigree.schemas import (
    FamilyMemberCreateRequest,
    FamilyMemberResponse,
    FamilyMemberUpdate,
    PedigreeAnalysisResponse,
    PedigreeConditionUpdate,
    PedigreeResponse,
)
from app.modules.family_pedigree.service import (
    PedigreeServiceError,
    create_family_member,
    delete_family_member,
    get_pedigree,
    get_pedigree_analysis,
    update_family_member,
    upsert_pedigree,
)

router = APIRouter(prefix="/family_pedigree", tags=["family_pedigree"])


def _raise_http_error(exc: PedigreeServiceError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail=exc.detail,
    ) from None


@router.put("/patients/{patient_id}", response_model=PedigreeResponse)
def put_patient_pedigree(
    patient_id: int,
    payload: PedigreeConditionUpdate,
    db: Session = Depends(get_db),
):
    try:
        return upsert_pedigree(db, patient_id, payload)
    except PedigreeServiceError as exc:
        _raise_http_error(exc)


@router.get("/patients/{patient_id}", response_model=PedigreeResponse)
def get_patient_pedigree(
    patient_id: int,
    db: Session = Depends(get_db),
):
    try:
        return get_pedigree(db, patient_id)
    except PedigreeServiceError as exc:
        _raise_http_error(exc)


@router.get(
    "/patients/{patient_id}/analysis",
    response_model=PedigreeAnalysisResponse,
)
def get_patient_pedigree_analysis(
    patient_id: int,
    db: Session = Depends(get_db),
):
    try:
        return get_pedigree_analysis(db, patient_id)
    except PedigreeServiceError as exc:
        _raise_http_error(exc)


@router.post(
    "/patients/{patient_id}/members",
    response_model=FamilyMemberResponse,
)
def add_patient_family_member(
    patient_id: int,
    payload: FamilyMemberCreateRequest,
    db: Session = Depends(get_db),
):
    try:
        return create_family_member(db, patient_id, payload)
    except PedigreeServiceError as exc:
        _raise_http_error(exc)


@router.patch(
    "/patients/{patient_id}/members/{member_id}",
    response_model=FamilyMemberResponse,
)
def patch_patient_family_member(
    patient_id: int,
    member_id: int,
    payload: FamilyMemberUpdate,
    db: Session = Depends(get_db),
):
    try:
        return update_family_member(db, patient_id, member_id, payload)
    except PedigreeServiceError as exc:
        _raise_http_error(exc)


@router.delete("/patients/{patient_id}/members/{member_id}")
def remove_patient_family_member(
    patient_id: int,
    member_id: int,
    db: Session = Depends(get_db),
):
    try:
        delete_family_member(db, patient_id, member_id)
    except PedigreeServiceError as exc:
        _raise_http_error(exc)
    return {"detail": "Family member deleted"}
