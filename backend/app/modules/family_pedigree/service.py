from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.family_pedigree.analysis import (
    LIMITATION_NOTE,
    analyze_inheritance,
)
from app.modules.family_pedigree.model import FamilyMember, Pedigree
from app.modules.family_pedigree.schemas import (
    FamilyMemberCreateRequest,
    FamilyMemberResponse,
    FamilyMemberUpdate,
    PedigreeAnalysisResponse,
    PedigreeConditionUpdate,
    PedigreeResponse,
)
from app.modules.patient.model import Patient

PATIENT_NOT_FOUND = "Patient not found"
PEDIGREE_NOT_FOUND = "Pedigree not found"
PEDIGREE_REQUIRED = "Pedigree must be created before adding family members"
MEMBER_NOT_FOUND = "Family member not found"
PROBAND_CONFLICT = "A proband already exists for this patient"
ANCESTOR_CYCLE = "A member cannot be their own ancestor"
SEX_LINK_CONFLICT = "Changing sex would invalidate an existing parent link"
INVALID_MEMBER_DATA = "Invalid family member data"
INVALID_PEDIGREE_DATA = "Invalid pedigree data"


class PedigreeServiceError(Exception):
    status_code = 422

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(PedigreeServiceError):
    status_code = 404


class ConflictError(PedigreeServiceError):
    status_code = 409


class InvalidDataError(PedigreeServiceError):
    status_code = 422


def _require_patient(db: Session, patient_id: int) -> Patient:
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise NotFoundError(PATIENT_NOT_FOUND)
    return patient


def _get_member(
    db: Session,
    patient_id: int,
    member_id: int,
) -> FamilyMember:
    member = (
        db.query(FamilyMember)
        .filter(
            FamilyMember.id == member_id,
            FamilyMember.patient_id == patient_id,
        )
        .first()
    )
    if member is None:
        raise NotFoundError(MEMBER_NOT_FOUND)
    return member


def _commit(db: Session, invalid_detail: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "uq_family_members_one_proband_per_patient" in str(exc.orig):
            raise ConflictError(PROBAND_CONFLICT) from None
        raise InvalidDataError(invalid_detail) from None


def _build_pedigree_response(
    db: Session,
    pedigree: Pedigree,
) -> PedigreeResponse:
    members = (
        db.query(FamilyMember)
        .filter(FamilyMember.patient_id == pedigree.patient_id)
        .order_by(FamilyMember.id)
        .all()
    )
    return PedigreeResponse(
        id=pedigree.id,
        patient_id=pedigree.patient_id,
        condition_name=pedigree.condition_name,
        members=[
            FamilyMemberResponse.model_validate(member)
            for member in members
        ],
    )


def upsert_pedigree(
    db: Session,
    patient_id: int,
    payload: PedigreeConditionUpdate,
) -> PedigreeResponse:
    _require_patient(db, patient_id)

    pedigree = (
        db.query(Pedigree)
        .filter(Pedigree.patient_id == patient_id)
        .first()
    )
    if pedigree is None:
        pedigree = Pedigree(
            patient_id=patient_id,
            condition_name=payload.condition_name,
        )
        db.add(pedigree)
    else:
        pedigree.condition_name = payload.condition_name

    _commit(db, INVALID_PEDIGREE_DATA)
    db.refresh(pedigree)
    return _build_pedigree_response(db, pedigree)


def get_pedigree(db: Session, patient_id: int) -> PedigreeResponse:
    _require_patient(db, patient_id)

    pedigree = (
        db.query(Pedigree)
        .filter(Pedigree.patient_id == patient_id)
        .first()
    )
    if pedigree is None:
        raise NotFoundError(PEDIGREE_NOT_FOUND)

    return _build_pedigree_response(db, pedigree)


def get_pedigree_analysis(
    db: Session,
    patient_id: int,
) -> PedigreeAnalysisResponse:
    _require_patient(db, patient_id)

    pedigree = (
        db.query(Pedigree)
        .filter(Pedigree.patient_id == patient_id)
        .first()
    )
    if pedigree is None:
        raise NotFoundError(PEDIGREE_NOT_FOUND)

    members = (
        db.query(FamilyMember)
        .filter(FamilyMember.patient_id == patient_id)
        .order_by(FamilyMember.id)
        .all()
    )
    return PedigreeAnalysisResponse(
        condition_name=pedigree.condition_name,
        member_count=len(members),
        patterns=analyze_inheritance(members),
        limitation_note=LIMITATION_NOTE,
    )


def _validate_parent(
    db: Session,
    patient_id: int,
    parent_id: int | None,
    *,
    expected_sex: str,
    role_label: str,
) -> None:
    if parent_id is None:
        return

    parent = _get_member(db, patient_id, parent_id)
    if parent.sex != expected_sex:
        raise InvalidDataError(f"{role_label} must be {expected_sex}")


def _validate_no_ancestor_cycle(
    db: Session,
    patient_id: int,
    member_id: int | None,
    parent_ids: list[int | None],
) -> None:
    if member_id is None:
        return

    members = {
        member.id: member
        for member in (
            db.query(FamilyMember)
            .filter(FamilyMember.patient_id == patient_id)
            .all()
        )
    }

    for parent_id in parent_ids:
        if parent_id is None:
            continue

        visited: set[int] = set()
        stack = [parent_id]
        while stack:
            current_id = stack.pop()
            if current_id is None or current_id in visited:
                continue
            visited.add(current_id)

            if current_id == member_id:
                raise InvalidDataError(ANCESTOR_CYCLE)

            current = members.get(current_id)
            if current is None:
                continue
            if current.mother_id is not None:
                stack.append(current.mother_id)
            if current.father_id is not None:
                stack.append(current.father_id)


def _ensure_no_other_proband(
    db: Session,
    patient_id: int,
    *,
    exclude_member_id: int | None = None,
) -> None:
    query = db.query(FamilyMember.id).filter(
        FamilyMember.patient_id == patient_id,
        FamilyMember.is_proband.is_(True),
    )
    if exclude_member_id is not None:
        query = query.filter(FamilyMember.id != exclude_member_id)

    if query.first() is not None:
        raise ConflictError(PROBAND_CONFLICT)


def create_family_member(
    db: Session,
    patient_id: int,
    payload: FamilyMemberCreateRequest,
) -> FamilyMember:
    _require_patient(db, patient_id)
    if payload.patient_id is not None and payload.patient_id != patient_id:
        raise InvalidDataError(INVALID_MEMBER_DATA)

    pedigree = (
        db.query(Pedigree.id)
        .filter(Pedigree.patient_id == patient_id)
        .first()
    )
    if pedigree is None:
        raise ConflictError(PEDIGREE_REQUIRED)

    _validate_parent(
        db,
        patient_id,
        payload.mother_id,
        expected_sex="female",
        role_label="Mother",
    )
    _validate_parent(
        db,
        patient_id,
        payload.father_id,
        expected_sex="male",
        role_label="Father",
    )
    _validate_no_ancestor_cycle(
        db,
        patient_id,
        None,
        [payload.mother_id, payload.father_id],
    )
    if payload.is_proband:
        _ensure_no_other_proband(db, patient_id)

    member = FamilyMember(
        patient_id=patient_id,
        name=payload.name,
        sex=payload.sex,
        affected_status=payload.affected_status,
        is_proband=payload.is_proband,
        mother_id=payload.mother_id,
        father_id=payload.father_id,
    )
    db.add(member)
    _commit(db, INVALID_MEMBER_DATA)
    db.refresh(member)
    return member


def update_family_member(
    db: Session,
    patient_id: int,
    member_id: int,
    payload: FamilyMemberUpdate,
) -> FamilyMember:
    _require_patient(db, patient_id)
    member = _get_member(db, patient_id, member_id)

    updates = payload.model_dump(exclude_unset=True)

    if "mother_id" in updates:
        _validate_parent(
            db,
            patient_id,
            updates["mother_id"],
            expected_sex="female",
            role_label="Mother",
        )
    if "father_id" in updates:
        _validate_parent(
            db,
            patient_id,
            updates["father_id"],
            expected_sex="male",
            role_label="Father",
        )

    final_mother_id = updates.get("mother_id", member.mother_id)
    final_father_id = updates.get("father_id", member.father_id)
    _validate_no_ancestor_cycle(
        db,
        patient_id,
        member.id,
        [final_mother_id, final_father_id],
    )

    if "sex" in updates and updates["sex"] != member.sex:
        new_sex = updates["sex"]
        if new_sex != "female":
            is_mother = (
                db.query(FamilyMember.id)
                .filter(FamilyMember.mother_id == member.id)
                .first()
            )
            if is_mother is not None:
                raise InvalidDataError(SEX_LINK_CONFLICT)

        if new_sex != "male":
            is_father = (
                db.query(FamilyMember.id)
                .filter(FamilyMember.father_id == member.id)
                .first()
            )
            if is_father is not None:
                raise InvalidDataError(SEX_LINK_CONFLICT)

    if updates.get("is_proband", member.is_proband):
        _ensure_no_other_proband(
            db,
            patient_id,
            exclude_member_id=member.id,
        )

    for field, value in updates.items():
        setattr(member, field, value)

    _commit(db, INVALID_MEMBER_DATA)
    db.refresh(member)
    return member


def delete_family_member(
    db: Session,
    patient_id: int,
    member_id: int,
) -> None:
    _require_patient(db, patient_id)
    member = _get_member(db, patient_id, member_id)

    (
        db.query(FamilyMember)
        .filter(FamilyMember.mother_id == member.id)
        .update({FamilyMember.mother_id: None}, synchronize_session=False)
    )
    (
        db.query(FamilyMember)
        .filter(FamilyMember.father_id == member.id)
        .update({FamilyMember.father_id: None}, synchronize_session=False)
    )

    db.delete(member)
    _commit(db, INVALID_MEMBER_DATA)
