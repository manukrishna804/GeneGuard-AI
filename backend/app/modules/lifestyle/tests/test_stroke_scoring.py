import pytest
from sklearn.calibration import CalibratedClassifierCV

from app.modules.lifestyle import service


class _FixedProbabilityModel:
    def __init__(self, probability: float):
        self.probability = probability

    def predict(self, input_data):
        raise AssertionError("predict_stroke must not call model.predict")

    def predict_proba(self, input_data):
        return [[1.0 - self.probability, self.probability]]


def _stroke_payload() -> dict:
    return {
        "gender": "Male",
        "age": 52,
        "hypertension": 0,
        "heart_disease": 0,
        "ever_married": "Yes",
        "work_type": "Private",
        "Residence_type": "Urban",
        "avg_glucose_level": 110.5,
        "bmi": 26.4,
        "smoking_status": "never smoked",
    }


@pytest.mark.parametrize(
    ("probability", "expected_prediction", "expected_risk_level"),
    [
        (0.0499, 0, "Low"),
        (0.05, 1, "Moderate"),
        (0.1499, 1, "Moderate"),
        (0.15, 1, "High"),
    ],
)
def test_predict_stroke_boundaries(
    monkeypatch,
    probability,
    expected_prediction,
    expected_risk_level,
):
    monkeypatch.setattr(
        service,
        "stroke_model",
        _FixedProbabilityModel(probability),
    )

    result = service.predict_stroke(_stroke_payload())

    assert result["disease"] == "Stroke"
    assert result["prediction"] == expected_prediction
    assert result["risk_level"] == expected_risk_level
    assert result["risk_probability"] == round(probability, 4)


def test_real_stroke_model_is_calibrated_and_returns_valid_probability():
    assert isinstance(service.stroke_model, CalibratedClassifierCV)

    result = service.predict_stroke(_stroke_payload())

    assert result["disease"] == "Stroke"
    assert result["prediction"] in (0, 1)
    assert 0 <= result["risk_probability"] <= 1
    assert result["risk_level"] in {"Low", "Moderate", "High"}
