from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from app.core.database.base import Base
from app.core.database.session import get_db
from app.modules.family_pedigree.analysis import LIMITATION_NOTE
from app.modules.family_pedigree.router import router
from app.modules.patient.model import Patient


@pytest.fixture
def api_env(tmp_path: Path):
    db_path = tmp_path / "test_family_pedigree_api.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session_factory = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as client:
        yield client, session_factory, engine

    engine.dispose()


def _create_patient(session_factory, name: str = "Test Patient") -> int:
    with session_factory() as db:
        patient = Patient(full_name=name)
        db.add(patient)
        db.commit()
        db.refresh(patient)
        return patient.id


def _member_payload(**overrides):
    payload = {
        "name": "Test Member",
        "sex": "unknown",
        "affected_status": "unknown",
        "is_proband": False,
        "mother_id": None,
        "father_id": None,
    }
    payload.update(overrides)
    return payload


def _add_member(client, target_patient_id, **overrides):
    return client.post(
        f"/family_pedigree/patients/{target_patient_id}/members",
        json=_member_payload(**overrides),
    )


def _add_required_member(client, target_patient_id, **overrides) -> dict:
    response = _add_member(client, target_patient_id, **overrides)
    if response.status_code == 409:
        assert _put_pedigree(client, target_patient_id).status_code == 200
        response = _add_member(client, target_patient_id, **overrides)
    assert response.status_code == 200, response.text
    return response.json()


def _put_pedigree(client, patient_id, condition_name="Test Condition"):
    return client.put(
        f"/family_pedigree/patients/{patient_id}",
        json={"condition_name": condition_name},
    )


def _patient_with_pedigree(
    client,
    session_factory,
    name: str = "Test Patient",
    condition_name: str = "Test Condition",
) -> int:
    patient_id = _create_patient(session_factory, name)
    assert (
        _put_pedigree(client, patient_id, condition_name).status_code
        == 200
    )
    return patient_id


def test_foreign_keys_are_enabled(api_env) -> None:
    _, session_factory, _ = api_env
    with session_factory() as db:
        assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_put_creates_and_updates_pedigree(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)

    created = _put_pedigree(client, patient_id, "  Test Condition One  ")
    assert created.status_code == 200
    created_body = created.json()
    assert created_body["patient_id"] == patient_id
    assert created_body["condition_name"] == "Test Condition One"
    assert created_body["members"] == []

    updated = _put_pedigree(client, patient_id, "Test Condition Two")
    assert updated.status_code == 200
    updated_body = updated.json()
    assert updated_body["id"] == created_body["id"]
    assert updated_body["condition_name"] == "Test Condition Two"

    fetched = client.get(f"/family_pedigree/patients/{patient_id}")
    assert fetched.status_code == 200
    assert fetched.json()["condition_name"] == "Test Condition Two"


@pytest.mark.parametrize(
    "condition_name",
    ["", "   ", "A" * 201],
)
def test_put_pedigree_rejects_invalid_condition_name(
    api_env,
    condition_name: str,
) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)

    response = _put_pedigree(client, patient_id, condition_name)
    assert response.status_code == 422


def test_put_pedigree_requires_condition_name(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)

    response = client.put(
        f"/family_pedigree/patients/{patient_id}",
        json={},
    )
    assert response.status_code == 422


def test_get_pedigree_returns_condition_and_all_members(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    assert _put_pedigree(client, patient_id).status_code == 200

    mother = _add_required_member(
        client,
        patient_id,
        name="Test Mother",
        sex="female",
        affected_status="unaffected",
    )
    father = _add_required_member(
        client,
        patient_id,
        name="Test Father",
        sex="male",
        affected_status="unaffected",
    )
    child = _add_required_member(
        client,
        patient_id,
        name="Test Child",
        sex="unknown",
        affected_status="affected",
        is_proband=True,
        mother_id=mother["id"],
        father_id=father["id"],
    )

    response = client.get(f"/family_pedigree/patients/{patient_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["condition_name"] == "Test Condition"
    assert len(body["members"]) == 3
    by_id = {member["id"]: member for member in body["members"]}
    assert by_id[mother["id"]]["sex"] == "female"
    assert by_id[father["id"]]["sex"] == "male"
    assert by_id[child["id"]]["mother_id"] == mother["id"]
    assert by_id[child["id"]]["father_id"] == father["id"]
    assert by_id[child["id"]]["is_proband"] is True


def test_get_pedigree_returns_404_when_missing(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)

    response = client.get(f"/family_pedigree/patients/{patient_id}")
    assert response.status_code == 404


def test_unknown_patient_returns_404_for_every_endpoint(api_env) -> None:
    client, _, _ = api_env

    assert _put_pedigree(client, 999999).status_code == 404
    assert client.get("/family_pedigree/patients/999999").status_code == 404
    assert _add_member(client, 999999).status_code == 404
    assert (
        client.patch(
            "/family_pedigree/patients/999999/members/1",
            json={"name": "Test Update"},
        ).status_code
        == 404
    )
    assert (
        client.delete(
            "/family_pedigree/patients/999999/members/1"
        ).status_code
        == 404
    )


def test_member_not_in_patient_pedigree_returns_404(api_env) -> None:
    client, session_factory, _ = api_env
    patient_a = _create_patient(session_factory, "Test Patient A")
    patient_b = _create_patient(session_factory, "Test Patient B")
    member = _add_required_member(
        client,
        patient_a,
        name="Test Private Member",
    )

    patch_response = client.patch(
        f"/family_pedigree/patients/{patient_b}/members/{member['id']}",
        json={"name": "Test Renamed Member"},
    )
    assert patch_response.status_code == 404
    assert "Test Private Member" not in patch_response.text
    assert (
        client.delete(
            f"/family_pedigree/patients/{patient_b}/members/{member['id']}"
        ).status_code
        == 404
    )


def test_create_member_rejects_mismatched_patient_id_in_body(api_env) -> None:
    client, session_factory, _ = api_env
    patient_a = _create_patient(session_factory, "Test Patient A")
    patient_b = _create_patient(session_factory, "Test Patient B")

    response = _add_member(client, patient_a, patient_id=patient_b)
    assert response.status_code == 422


def test_create_member_accepts_matching_patient_id_in_body(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _patient_with_pedigree(client, session_factory)

    response = _add_member(client, patient_id, patient_id=patient_id)
    assert response.status_code == 200


def test_add_member_without_pedigree_returns_409(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)

    response = _add_member(client, patient_id)
    assert response.status_code == 409


def test_parent_must_have_expected_sex(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    male = _add_required_member(client, patient_id, sex="male")
    female = _add_required_member(client, patient_id, sex="female")

    bad_mother = _add_member(client, patient_id, mother_id=male["id"])
    assert bad_mother.status_code == 422

    bad_father = _add_member(client, patient_id, father_id=female["id"])
    assert bad_father.status_code == 422

    bad_mother_update = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{female['id']}",
        json={"mother_id": male["id"]},
    )
    assert bad_mother_update.status_code == 422

    bad_father_update = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{male['id']}",
        json={"father_id": female["id"]},
    )
    assert bad_father_update.status_code == 422


def test_parents_must_belong_to_same_patient(api_env) -> None:
    client, session_factory, _ = api_env
    patient_a = _patient_with_pedigree(
        client,
        session_factory,
        "Test Patient A",
    )
    patient_b = _patient_with_pedigree(
        client,
        session_factory,
        "Test Patient B",
    )
    female_a = _add_required_member(client, patient_a, sex="female")
    male_a = _add_required_member(client, patient_a, sex="male")

    response = _add_member(
        client,
        patient_b,
        mother_id=female_a["id"],
        father_id=male_a["id"],
    )
    assert response.status_code == 404


def test_nonexistent_parent_returns_404(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _patient_with_pedigree(client, session_factory)

    assert _add_member(client, patient_id, mother_id=999999).status_code == 404
    assert _add_member(client, patient_id, father_id=999999).status_code == 404


def test_member_cannot_be_own_parent(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    female = _add_required_member(client, patient_id, sex="female")
    male = _add_required_member(client, patient_id, sex="male")

    self_mother = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{female['id']}",
        json={"mother_id": female["id"]},
    )
    assert self_mother.status_code == 422

    self_father = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{male['id']}",
        json={"father_id": male["id"]},
    )
    assert self_father.status_code == 422


def test_member_cannot_be_own_ancestor_through_whole_chain(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)

    grandparent = _add_required_member(
        client,
        patient_id,
        name="Test Grandparent",
        sex="female",
    )
    parent = _add_required_member(
        client,
        patient_id,
        name="Test Parent",
        sex="female",
        mother_id=grandparent["id"],
    )
    child = _add_required_member(
        client,
        patient_id,
        name="Test Child",
        sex="female",
        mother_id=parent["id"],
    )

    response = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{grandparent['id']}",
        json={"mother_id": child["id"]},
    )
    assert response.status_code == 422


def test_member_cannot_be_own_ancestor_on_add_chain_validation(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    mother = _add_required_member(client, patient_id, sex="female")

    response = _add_member(
        client,
        patient_id,
        name="Test Child",
        mother_id=mother["id"],
    )
    assert response.status_code == 200


def test_changing_sex_must_not_invalidate_mother_link(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    assert _put_pedigree(client, patient_id).status_code == 200
    mother = _add_required_member(client, patient_id, sex="female")
    child = _add_required_member(
        client,
        patient_id,
        mother_id=mother["id"],
    )

    for new_sex in ("male", "unknown"):
        response = client.patch(
            f"/family_pedigree/patients/{patient_id}/members/{mother['id']}",
            json={"sex": new_sex},
        )
        assert response.status_code == 422

    fetched = client.get(f"/family_pedigree/patients/{patient_id}").json()
    by_id = {member["id"]: member for member in fetched["members"]}
    assert by_id[mother["id"]]["sex"] == "female"
    assert by_id[child["id"]]["mother_id"] == mother["id"]


def test_changing_sex_must_not_invalidate_father_link(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    assert _put_pedigree(client, patient_id).status_code == 200
    father = _add_required_member(client, patient_id, sex="male")
    child = _add_required_member(
        client,
        patient_id,
        father_id=father["id"],
    )

    for new_sex in ("female", "unknown"):
        response = client.patch(
            f"/family_pedigree/patients/{patient_id}/members/{father['id']}",
            json={"sex": new_sex},
        )
        assert response.status_code == 422

    fetched = client.get(f"/family_pedigree/patients/{patient_id}").json()
    by_id = {member["id"]: member for member in fetched["members"]}
    assert by_id[father["id"]]["sex"] == "male"
    assert by_id[child["id"]]["father_id"] == father["id"]


def test_changing_sex_is_allowed_when_member_is_not_a_parent(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    member = _add_required_member(client, patient_id, sex="unknown")

    response = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{member['id']}",
        json={"sex": "female"},
    )
    assert response.status_code == 200
    assert response.json()["sex"] == "female"


def test_second_proband_returns_409_on_add_and_edit(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    proband = _add_required_member(
        client,
        patient_id,
        name="Test Proband",
        is_proband=True,
    )
    other = _add_required_member(
        client,
        patient_id,
        name="Test Relative",
        is_proband=False,
    )

    second_proband = _add_member(client, patient_id, is_proband=True)
    assert second_proband.status_code == 409

    promote_other = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{other['id']}",
        json={"is_proband": True},
    )
    assert promote_other.status_code == 409

    keep_proband = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{proband['id']}",
        json={"is_proband": True},
    )
    assert keep_proband.status_code == 200

    clear_proband = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{proband['id']}",
        json={"is_proband": False},
    )
    assert clear_proband.status_code == 200

    now_allowed = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{other['id']}",
        json={"is_proband": True},
    )
    assert now_allowed.status_code == 200


def test_other_patient_can_have_own_proband(api_env) -> None:
    client, session_factory, _ = api_env
    patient_a = _patient_with_pedigree(
        client,
        session_factory,
        "Test Patient A",
    )
    patient_b = _patient_with_pedigree(
        client,
        session_factory,
        "Test Patient B",
    )

    assert (
        _add_member(client, patient_a, is_proband=True).status_code == 200
    )
    assert (
        _add_member(client, patient_b, is_proband=True).status_code == 200
    )


def test_patch_leaves_omitted_fields_unchanged(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    mother = _add_required_member(client, patient_id, sex="female")
    father = _add_required_member(client, patient_id, sex="male")
    child = _add_required_member(
        client,
        patient_id,
        name="Test Child",
        sex="unknown",
        affected_status="affected",
        is_proband=True,
        mother_id=mother["id"],
        father_id=father["id"],
    )

    response = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{child['id']}",
        json={"affected_status": "unaffected"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["affected_status"] == "unaffected"
    assert body["name"] == "Test Child"
    assert body["sex"] == "unknown"
    assert body["is_proband"] is True
    assert body["mother_id"] == mother["id"]
    assert body["father_id"] == father["id"]


def test_patch_can_clear_parent_links_with_null(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    mother = _add_required_member(client, patient_id, sex="female")
    father = _add_required_member(client, patient_id, sex="male")
    child = _add_required_member(
        client,
        patient_id,
        mother_id=mother["id"],
        father_id=father["id"],
    )

    clear_mother = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{child['id']}",
        json={"mother_id": None},
    )
    assert clear_mother.status_code == 200
    assert clear_mother.json()["mother_id"] is None
    assert clear_mother.json()["father_id"] == father["id"]

    clear_father = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{child['id']}",
        json={"father_id": None},
    )
    assert clear_father.status_code == 200
    assert clear_father.json()["father_id"] is None
    assert clear_father.json()["mother_id"] is None


@pytest.mark.parametrize(
    "field",
    ["name", "sex", "affected_status", "is_proband"],
)
def test_patch_rejects_null_for_required_fields(api_env, field: str) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    member = _add_required_member(client, patient_id)

    response = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{member['id']}",
        json={field: None},
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {"name": ""},
        {"name": "   "},
        {"name": "A" * 101},
        {"sex": "other"},
        {"affected_status": "carrier"},
        {"unknown_field": "value"},
    ],
)
def test_other_invalid_member_data_returns_422(api_env, payload: dict) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    member = _add_required_member(client, patient_id)

    update_response = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{member['id']}",
        json=payload,
    )
    assert update_response.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        _member_payload(name=""),
        _member_payload(name="   "),
        _member_payload(name="A" * 101),
        _member_payload(sex="other"),
        _member_payload(affected_status="carrier"),
    ],
)
def test_other_invalid_member_data_returns_422_on_create(
    api_env,
    payload: dict,
) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)

    response = client.post(
        f"/family_pedigree/patients/{patient_id}/members",
        json=payload,
    )
    assert response.status_code == 422


def test_patch_empty_body_leaves_member_unchanged(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    member = _add_required_member(
        client,
        patient_id,
        name="Test Unchanged",
        sex="female",
    )

    response = client.patch(
        f"/family_pedigree/patients/{patient_id}/members/{member['id']}",
        json={},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Test Unchanged"
    assert body["sex"] == "female"


def test_delete_member_clears_links_from_children(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    assert _put_pedigree(client, patient_id).status_code == 200
    mother = _add_required_member(client, patient_id, sex="female")
    father = _add_required_member(client, patient_id, sex="male")
    child = _add_required_member(
        client,
        patient_id,
        name="Test Child",
        mother_id=mother["id"],
        father_id=father["id"],
    )

    delete_mother = client.delete(
        f"/family_pedigree/patients/{patient_id}/members/{mother['id']}"
    )
    assert delete_mother.status_code == 200

    after_mother = client.get(f"/family_pedigree/patients/{patient_id}").json()
    by_id = {member["id"]: member for member in after_mother["members"]}
    assert mother["id"] not in by_id
    assert by_id[child["id"]]["mother_id"] is None
    assert by_id[child["id"]]["father_id"] == father["id"]

    delete_father = client.delete(
        f"/family_pedigree/patients/{patient_id}/members/{father['id']}"
    )
    assert delete_father.status_code == 200

    after_father = client.get(f"/family_pedigree/patients/{patient_id}").json()
    by_id = {member["id"]: member for member in after_father["members"]}
    assert father["id"] not in by_id
    assert by_id[child["id"]]["mother_id"] is None
    assert by_id[child["id"]]["father_id"] is None


def test_delete_removes_member(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)
    assert _put_pedigree(client, patient_id).status_code == 200
    member = _add_required_member(client, patient_id)

    response = client.delete(
        f"/family_pedigree/patients/{patient_id}/members/{member['id']}"
    )
    assert response.status_code == 200

    fetched = client.get(f"/family_pedigree/patients/{patient_id}")
    assert fetched.status_code == 200
    assert fetched.json()["members"] == []
    assert (
        client.delete(
            f"/family_pedigree/patients/{patient_id}/members/{member['id']}"
        ).status_code
        == 404
    )


def test_analysis_returns_404_for_unknown_patient(api_env) -> None:
    client, _, _ = api_env

    response = client.get("/family_pedigree/patients/999999/analysis")
    assert response.status_code == 404


def test_analysis_returns_404_when_pedigree_is_missing(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _create_patient(session_factory)

    response = client.get(
        f"/family_pedigree/patients/{patient_id}/analysis"
    )
    assert response.status_code == 404


def test_analysis_empty_pedigree(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _patient_with_pedigree(
        client,
        session_factory,
        condition_name="Test Empty Condition",
    )

    response = client.get(
        f"/family_pedigree/patients/{patient_id}/analysis"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["condition_name"] == "Test Empty Condition"
    assert body["member_count"] == 0
    assert body["limitation_note"] == LIMITATION_NOTE
    assert set(body["patterns"]) == {
        "autosomal_dominant",
        "autosomal_recessive",
        "x_linked_recessive",
        "x_linked_dominant",
    }
    for pattern in body["patterns"].values():
        assert pattern == {
            "result": "insufficient_information",
            "supporting_observations": [],
            "opposing_observations": [],
        }


def test_analysis_endpoint_returns_observations_without_names(api_env) -> None:
    client, session_factory, _ = api_env
    patient_id = _patient_with_pedigree(
        client,
        session_factory,
        condition_name="Test Condition",
    )
    mother = _add_required_member(
        client,
        patient_id,
        name="Test Mother Name",
        sex="female",
        affected_status="unaffected",
    )
    father = _add_required_member(
        client,
        patient_id,
        name="Test Father Name",
        sex="male",
        affected_status="affected",
    )
    child = _add_required_member(
        client,
        patient_id,
        name="Test Child Name",
        sex="male",
        affected_status="affected",
        is_proband=True,
        mother_id=mother["id"],
        father_id=father["id"],
    )

    response = client.get(
        f"/family_pedigree/patients/{patient_id}/analysis"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["condition_name"] == "Test Condition"
    assert body["member_count"] == 3
    assert body["limitation_note"] == LIMITATION_NOTE
    assert body["patterns"]["autosomal_dominant"]["result"] == "possible"
    assert (
        body["patterns"]["autosomal_dominant"]["supporting_observations"][0][
            "member_ids"
        ]
        == [child["id"], father["id"]]
    )
    assert body["patterns"]["x_linked_dominant"]["result"] == "unlikely"
    assert "Test Mother Name" not in response.text
    assert "Test Father Name" not in response.text
    assert "Test Child Name" not in response.text
    assert "confidence" not in response.text.lower()
    assert "percent" not in response.text.lower()
