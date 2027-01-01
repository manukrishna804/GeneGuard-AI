from typing import Annotated, Literal, Optional

from pydantic import (
    BaseModel,
    ConfigDict,
    StringConstraints,
    field_validator,
)

Sex = Literal["male", "female", "unknown"]
AffectedStatus = Literal["affected", "unaffected", "unknown"]

MemberName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
]
ConditionName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
]


class FamilyMemberBase(BaseModel):
    patient_id: int
    name: MemberName
    sex: Sex
    affected_status: AffectedStatus = "unknown"
    is_proband: bool = False
    mother_id: Optional[int] = None
    father_id: Optional[int] = None


class FamilyMemberCreate(FamilyMemberBase):
    pass


class FamilyMemberCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patient_id: Optional[int] = None
    name: MemberName
    sex: Sex
    affected_status: AffectedStatus = "unknown"
    is_proband: bool = False
    mother_id: Optional[int] = None
    father_id: Optional[int] = None


class FamilyMemberUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[MemberName] = None
    sex: Optional[Sex] = None
    affected_status: Optional[AffectedStatus] = None
    is_proband: Optional[bool] = None
    mother_id: Optional[int] = None
    father_id: Optional[int] = None

    @field_validator(
        "name",
        "sex",
        "affected_status",
        "is_proband",
        mode="before",
    )
    @classmethod
    def reject_null_required_fields(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value


class FamilyMemberResponse(FamilyMemberBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class PedigreeConditionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    condition_name: ConditionName


class PedigreeResponse(BaseModel):
    id: int
    patient_id: int
    condition_name: ConditionName
    members: list[FamilyMemberResponse] = []

    model_config = ConfigDict(from_attributes=True)


PatternName = Literal[
    "autosomal_dominant",
    "autosomal_recessive",
    "x_linked_recessive",
    "x_linked_dominant",
]
PatternResult = Literal[
    "unlikely",
    "possible",
    "insufficient_information",
]


class AnalysisObservation(BaseModel):
    rule: str
    member_ids: list[int]


class PatternAnalysis(BaseModel):
    result: PatternResult
    supporting_observations: list[AnalysisObservation]
    opposing_observations: list[AnalysisObservation]


class PedigreeAnalysisResponse(BaseModel):
    condition_name: ConditionName
    member_count: int
    patterns: dict[PatternName, PatternAnalysis]
    limitation_note: str
