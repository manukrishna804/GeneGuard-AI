from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.modules.lifestyle import service
from app.modules.lifestyle.router import HypertensionInput, router


def _hypertension_payload() -> dict:
    return {
        "Age": 52,
        "Salt_Intake": 8.5,
        "Stress_Score": 6,
        "Sleep_Duration": 6.5,
        "BMI": 26.4,
        "Family_History": "Yes",
        "Exercise_Level": "Moderate",
        "Smoking_Status": "Non-Smoker",
    }


def test_hypertension_input_schema_excludes_removed_fields():
    assert "BP_History" not in HypertensionInput.model_fields
    assert "Medication" not in HypertensionInput.model_fields


def test_real_hypertension_model_loads_without_removed_features():
    model = service.hypertension_model
    assert model is not None
    feature_names = list(model.feature_names_in_)
    assert "BP_History" not in feature_names
    assert "Medication" not in feature_names


def test_hypertension_endpoint_returns_probability_between_zero_and_one():
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    response = client.post(
        "/lifestyle/hypertension",
        json=_hypertension_payload(),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["disease"] == "Hypertension"
    assert body["prediction"] in (0, 1)
    assert 0 <= body["risk_probability"] <= 1
    assert body["risk_level"] in {"Low", "Moderate", "High"}
