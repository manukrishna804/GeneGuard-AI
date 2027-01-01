from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship

from app.core.database.base import Base


class FamilyHistory(Base):
    __tablename__ = "family_histories"

    id = Column(Integer, primary_key=True)

    patient_id = Column(
        Integer,
        ForeignKey("patients.id"),
        nullable=False
    )

    history = Column(Text)

    patient = relationship("Patient")


class Pedigree(Base):
    __tablename__ = "pedigrees"
    __table_args__ = (
        UniqueConstraint("patient_id", name="uq_pedigrees_patient_id"),
        CheckConstraint(
            "length(trim(condition_name)) > 0",
            name="ck_pedigrees_condition_name_non_blank",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    patient_id = Column(
        Integer,
        ForeignKey("patients.id"),
        nullable=False,
    )

    condition_name = Column(String(200), nullable=False)

    patient = relationship("Patient")


class FamilyMember(Base):
    __tablename__ = "family_members"
    __table_args__ = (
        CheckConstraint(
            "sex IN ('male', 'female', 'unknown')",
            name="ck_family_members_sex",
        ),
        CheckConstraint(
            "affected_status IN ('affected', 'unaffected', 'unknown')",
            name="ck_family_members_affected_status",
        ),
        CheckConstraint(
            "mother_id IS NULL OR mother_id <> id",
            name="ck_family_members_not_own_mother",
        ),
        CheckConstraint(
            "father_id IS NULL OR father_id <> id",
            name="ck_family_members_not_own_father",
        ),
        Index(
            "uq_family_members_one_proband_per_patient",
            "patient_id",
            unique=True,
            sqlite_where=text("is_proband = 1"),
            postgresql_where=text("is_proband = true"),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    patient_id = Column(
        Integer,
        ForeignKey("patients.id"),
        nullable=False,
        index=True,
    )

    name = Column(String(100), nullable=False)

    sex = Column(String(10), nullable=False)

    affected_status = Column(
        String(10),
        nullable=False,
        default="unknown",
        server_default=text("'unknown'"),
    )

    is_proband = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    mother_id = Column(
        Integer,
        ForeignKey("family_members.id", ondelete="SET NULL"),
        nullable=True,
    )

    father_id = Column(
        Integer,
        ForeignKey("family_members.id", ondelete="SET NULL"),
        nullable=True,
    )

    patient = relationship("Patient")
