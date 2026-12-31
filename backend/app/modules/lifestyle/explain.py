from app.modules.lifestyle.service import predict_ckd


# Assumed typical adult reference values for CKD features.
# These are not clinically validated.
# 1 = Normal, inferred from the CKD training data (abhia1999 dataset).
CKD_REFERENCE_VALUES = {
    "Bp": 80,
    "Sg": 1.02,
    "Al": 0,
    "Su": 0,
    "Rbc": 1,
    "Bu": 30,
    "Sc": 0.9,
    "Sod": 140,
    "Pot": 4.2,
    "Hemo": 14.5,
    "Wbcc": 7500,
    "Rbcc": 5.0,
    "Htn": 0,
}


def explain_ckd(data: dict) -> dict:
    original_probability = predict_ckd(data)["risk_probability"]

    factors = []
    for feature, reference_value in CKD_REFERENCE_VALUES.items():
        modified = {**data, feature: reference_value}
        new_probability = predict_ckd(modified)["risk_probability"]
        factors.append({
            "feature": feature,
            "value": data[feature],
            "reference_value": reference_value,
            "impact": original_probability - new_probability,
        })

    factors.sort(key=lambda factor: abs(factor["impact"]), reverse=True)

    return {
        "risk_probability": original_probability,
        "factors": factors,
    }
