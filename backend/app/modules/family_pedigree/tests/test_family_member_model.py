from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.database.base import Base
from app.modules.family_pedigree.model import FamilyMember
from app.modules.family_pedigree.schemas import (
    FamilyMemberCreate,
    FamilyMemberResponse,
)
from app.modules.patient.model import Patient


@pytest.fixture
def db(tmp_path: Path):
    """Use a throwaway SQLite database for every test."""
    db_path = tmp_path / "test_family_pedigree.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _patient(db: Session, name: str = "Test Patient One") -> Patient:
    patient = Patient(full_name=name)
    db.add(patient)
    db.flush()
    return patient


def test_create_three_person_family(db: Session) -> None:
    patient = _patient(db)

    mother = FamilyMember(
        patient_id=patient.id,
        name="Test Mother",
        sex="female",
        affected_status="unaffected",
    )
    father = FamilyMember(
        patient_id=patient.id,
        name="Test Father",
        sex="male",
        affected_status="unaffected",
    )
    db.add_all([mother, father])
    db.flush()

    child = FamilyMember(
        patient_id=patient.id,
        name="Test Child",
        sex="unknown",
        affected_status="affected",
        is_proband=True,
        mother_id=mother.id,
        father_id=father.id,
    )
    db.add(child)
    db.commit()

    members = (
        db.query(FamilyMember)
        .filter(FamilyMember.patient_id == patient.id)
        .order_by(FamilyMember.id)
        .all()
    )
    assert len(members) == 3

    saved_mother, saved_father, saved_child = members
    assert saved_mother.mother_id is None
    assert saved_mother.father_id is None
    assert saved_child.mother_id == saved_mother.id
    assert saved_child.father_id == saved_father.id
    assert saved_child.is_proband is True
    assert saved_child.affected_status == "affected"


def test_defaults_apply(db: Session) -> None:
    patient = _patient(db)
    member = FamilyMember(
        patient_id=patient.id,
        name="Test Defaults",
        sex="male",
    )
    db.add(member)
    db.commit()
    db.refresh(member)

    assert member.affected_status == "unknown"
    assert member.is_proband is False
    assert member.mother_id is None
    assert member.father_id is None


@pytest.mark.parametrize("sex", ["other", "MALE", ""])
def test_invalid_sex_is_rejected(db: Session, sex: str) -> None:
    patient = _patient(db)
    db.add(
        FamilyMember(
            patient_id=patient.id,
            name="Test Invalid Sex",
            sex=sex,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


@pytest.mark.parametrize(
    "affected_status",
    ["carrier", "AFFECTED", ""],
)
def test_invalid_affected_status_is_rejected(
    db: Session,
    affected_status: str,
) -> None:
    patient = _patient(db)
    db.add(
        FamilyMember(
            patient_id=patient.id,
            name="Test Invalid Status",
            sex="female",
            affected_status=affected_status,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_member_cannot_be_own_mother(db: Session) -> None:
    patient = _patient(db)
    member = FamilyMember(
        patient_id=patient.id,
        name="Test Self Mother",
        sex="female",
    )
    db.add(member)
    db.flush()

    member.mother_id = member.id
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_member_cannot_be_own_father(db: Session) -> None:
    patient = _patient(db)
    member = FamilyMember(
        patient_id=patient.id,
        name="Test Self Father",
        sex="male",
    )
    db.add(member)
    db.flush()

    member.father_id = member.id
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_second_proband_for_same_patient_is_rejected(db: Session) -> None:
    patient = _patient(db)
    db.add(
        FamilyMember(
            patient_id=patient.id,
            name="Test First Proband",
            sex="female",
            affected_status="affected",
            is_proband=True,
        )
    )
    db.commit()

    db.add(
        FamilyMember(
            patient_id=patient.id,
            name="Test Second Proband",
            sex="male",
            affected_status="affected",
            is_proband=True,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_multiple_non_probands_for_same_patient_are_allowed(
    db: Session,
) -> None:
    patient = _patient(db)
    db.add_all(
        [
            FamilyMember(
                patient_id=patient.id,
                name="Test Relative One",
                sex="female",
            ),
            FamilyMember(
                patient_id=patient.id,
                name="Test Relative Two",
                sex="male",
            ),
        ]
    )
    db.commit()

    count = (
        db.query(FamilyMember)
        .filter(FamilyMember.patient_id == patient.id)
        .count()
    )
    assert count == 2


def test_schemas_defaults_and_response_from_attributes(db: Session) -> None:
    create_data = FamilyMemberCreate.model_validate(
        {
            "patient_id": 1,
            "name": "Test Schema Member",
            "sex": "unknown",
        }
    )
    assert create_data.affected_status == "unknown"
    assert create_data.is_proband is False

    patient = _patient(db)
    member = FamilyMember(
        patient_id=patient.id,
        name="Test Schema Member",
        sex="unknown",
    )
    db.add(member)
    db.commit()
    db.refresh(member)

    response = FamilyMemberResponse.model_validate(member)
    assert response.id == member.id
    assert response.name == "Test Schema Member"
    assert response.affected_status == "unknown"
    assert response.is_proband is False
