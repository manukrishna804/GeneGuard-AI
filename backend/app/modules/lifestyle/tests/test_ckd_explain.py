import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.modules.lifestyle.explain import CKD_REFERENCE_VALUES
from app.modules.lifestyle.router import router


def _non_reference_payload() -> dict:
    return {
        "Bp": 120,
        "Sg": 1.01,
        "Al": 2,
        "Su": 1,
        "Rbc": 1,
        "Bu": 60,
        "Sc": 2.5,
        "Sod": 135,
        "Pot": 5.5,
        "Hemo": 10.5,
        "Wbcc": 12000,
        "Rbcc": 4.0,
        "Htn": 1,
    }


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_ckd_explain_reference_inputs_have_zero_impact(client):
    response = client.post(
        "/lifestyle/ckd/explain",
        json=CKD_REFERENCE_VALUES,
    )
    assert response.status_code == 200
    body = response.json()
    factors = body["factors"]
    assert len(factors) == 13
    for factor in factors:
        assert factor["impact"] == 0


def test_ckd_explain_returns_all_features_sorted_by_absolute_impact(client):
    payload = _non_reference_payload()
    response = client.post("/lifestyle/ckd/explain", json=payload)
    assert response.status_code == 200
    body = response.json()
    factors = body["factors"]
    assert len(factors) == 13
    assert {factor["feature"] for factor in factors} == set(
        CKD_REFERENCE_VALUES
    )
    impacts = [abs(factor["impact"]) for factor in factors]
    assert impacts == sorted(impacts, reverse=True)
    for factor in factors:
        assert set(factor) == {
            "feature",
            "value",
            "reference_value",
            "impact",
        }
        feature = factor["feature"]
        assert factor["value"] == payload[feature]
        assert factor["reference_value"] == CKD_REFERENCE_VALUES[feature]


def test_ckd_explain_risk_probability_matches_ckd_endpoint(client):
    payload = _non_reference_payload()
    explain_response = client.post("/lifestyle/ckd/explain", json=payload)
    ckd_response = client.post("/lifestyle/ckd", json=payload)
    assert explain_response.status_code == 200
    assert ckd_response.status_code == 200
    assert (
        explain_response.json()["risk_probability"]
        == ckd_response.json()["risk_probability"]
    )
