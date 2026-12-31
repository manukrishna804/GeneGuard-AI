import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.modules.lifestyle.router import CKDInput, router


def _ckd_payload(sc: float) -> dict:
    return {
        "Bp": 80,
        "Sg": 1.02,
        "Al": 0,
        "Su": 0,
        "Rbc": 0,
        "Bu": 40,
        "Sc": sc,
        "Sod": 140,
        "Pot": 4.5,
        "Hemo": 15,
        "Wbcc": 8000,
        "Rbcc": 5,
        "Htn": 0,
    }


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


@pytest.mark.parametrize("sc", [0.9, 0.1, 30])
def test_ckd_input_accepts_sc_in_range(sc):
    ckd = CKDInput(**_ckd_payload(sc))
    assert ckd.Sc == sc


@pytest.mark.parametrize("sc", [0.05, 31])
def test_ckd_input_rejects_sc_out_of_range(sc):
    with pytest.raises(ValueError):
        CKDInput(**_ckd_payload(sc))


def test_ckd_sc_0_9_endpoint_returns_risk_probability(client):
    response = client.post("/lifestyle/ckd", json=_ckd_payload(0.9))
    assert response.status_code == 200
    body = response.json()
    assert 0 <= body["risk_probability"] <= 1
