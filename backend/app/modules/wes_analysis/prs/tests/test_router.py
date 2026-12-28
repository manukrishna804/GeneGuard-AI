import copy
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database.session import get_db
import app.modules.wes_analysis.prs.router as prs_router_module
from app.modules.wes_analysis.prs.models import PRSScore
from app.modules.wes_analysis.prs.router import router as prs_router


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    PRSScore.__table__.create(engine)
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
    )
    session = TestingSessionLocal()

    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def client(db_session):
    app = FastAPI()
    app.include_router(prs_router, prefix="/api/v1")

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client


def _base_result(
    disease: str,
    status: str,
    *,
    prs,
    score_100,
    score_100_status="NO_VALID_REFERENCE",
    score_100_reference=None,
    score_100_message=(
        "Only the raw PRS is available; no validated percentile score "
        "exists yet."
    ),
    qc=None,
):
    return {
        "disease": disease,
        "pgs_id": "PGS_TEST",
        "model_name": "Test model",
        "genome_build": "GRCh38",
        "vcf_genome_build": "GRCh38",
        "pgs_genome_build": "GRCh38",
        "build_status": "MATCH",
        "warning": None,
        "prs": prs,
        "score_100": score_100,
        "score_100_status": score_100_status,
        "score_100_reference": score_100_reference,
        "score_100_message": score_100_message,
        "qc": qc,
        "status": status,
    }


def _configure_pipeline(monkeypatch, results_by_disease):
    monkeypatch.setattr(
        prs_router_module,
        "_get_vcf_sample_id",
        lambda vcf_path: "VCF_SAMPLE_1",
    )
    monkeypatch.setattr(
        prs_router_module,
        "PRS_MODELS",
        {
            disease: {
                "pgs_id": "PGS_TEST",
                "path": Path("unused.txt.gz"),
                "match_type": "position",
            }
            for disease in results_by_disease
        },
    )

    def fake_run_prs_pipeline(**kwargs):
        return copy.deepcopy(results_by_disease[kwargs["disease"]])

    monkeypatch.setattr(
        prs_router_module,
        "run_prs_pipeline",
        fake_run_prs_pipeline,
    )


def _post_prs(client, patient_id="PATIENT_1"):
    files = {
        "vcf": ("patient.vcf.gz", b"fake-vcf-bytes", "application/gzip"),
        "vcf_index": ("patient.vcf.gz.tbi", b"fake-tbi-bytes", "application/octet-stream"),
    }
    return client.post(
        "/api/v1/prs/calculate",
        data={"patient_id": patient_id},
        files=files,
    )


def test_build_mismatch_is_not_saved_and_has_clear_message(
    client,
    db_session,
    monkeypatch,
):
    warning = (
        "Cannot calculate Type 2 diabetes PRS: the uploaded VCF is GRCh38, "
        "but the PGS model was built for GRCh37."
    )
    build_mismatch = _base_result(
        "Type 2 diabetes",
        "BUILD_MISMATCH",
        prs=None,
        score_100=None,
        qc=None,
    )
    build_mismatch["message"] = warning
    build_mismatch["warning"] = warning
    _configure_pipeline(
        monkeypatch,
        {"Type 2 diabetes": build_mismatch},
    )

    response = _post_prs(client)

    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {
        "patient_id",
        "vcf_sample_id",
        "diseases_processed",
        "results",
    }
    result = body["results"][0]
    assert result["status"] == "BUILD_MISMATCH"
    assert result["saved"] is False
    assert result["save_skipped_reason"]
    assert "not saved" in result["message"].lower()
    assert "earlier saved result" in result["message"].lower()
    assert "GRCh38" in result["message"]
    assert "GRCh37" in result["message"]

    db_session.expire_all()
    assert db_session.query(PRSScore).count() == 0


def test_insufficient_coverage_is_not_saved_and_returns_null_values(
    client,
    db_session,
    monkeypatch,
):
    existing = PRSScore(
        patient_id="PATIENT_1",
        disease="Type 2 diabetes",
        raw_prs=1.25,
        score_100=50.0,
        score_100_status="DEVELOPMENT_ONLY",
        score_100_reference="synthetic",
    )
    db_session.add(existing)
    db_session.commit()

    insufficient = _base_result(
        "Type 2 diabetes",
        "INSUFFICIENT_COVERAGE",
        prs=None,
        score_100=None,
        score_100_reference=None,
        qc={"status": "INSUFFICIENT_COVERAGE", "n_scored": 0},
    )
    insufficient["message"] = (
        "PRS could not be calculated for Type 2 diabetes because no "
        "matched variants had a valid, scoreable genotype."
    )
    _configure_pipeline(
        monkeypatch,
        {"Type 2 diabetes": insufficient},
    )

    response = _post_prs(client)

    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["status"] == "INSUFFICIENT_COVERAGE"
    assert result["prs"] is None
    assert result["score_100"] is None
    assert result["saved"] is False
    assert result["save_skipped_reason"]
    assert "not saved" in result["message"].lower()
    assert "earlier saved result" in result["message"].lower()

    db_session.expire_all()
    rows = db_session.query(PRSScore).all()
    assert len(rows) == 1
    assert rows[0].raw_prs == pytest.approx(1.25)
    assert rows[0].score_100 == pytest.approx(50.0)
    assert rows[0].score_100_reference == "synthetic"


def test_calculated_with_null_score_is_saved(
    client,
    db_session,
    monkeypatch,
):
    calculated = _base_result(
        "CAD",
        "CALCULATED",
        prs=1.75,
        score_100=None,
        score_100_reference=None,
        qc={"status": "CALCULATED"},
    )
    _configure_pipeline(monkeypatch, {"CAD": calculated})

    response = _post_prs(client)

    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["status"] == "CALCULATED"
    assert result["saved"] is True
    assert result["save_skipped_reason"] is None

    db_session.expire_all()
    row = db_session.query(PRSScore).one()
    assert row.patient_id == "PATIENT_1"
    assert row.disease == "CAD"
    assert row.raw_prs == pytest.approx(1.75)
    assert row.score_100 is None
    assert row.score_100_reference is None
    assert row.score_100_status == "NO_VALID_REFERENCE"


def test_normal_calculated_result_is_saved(
    client,
    db_session,
    monkeypatch,
):
    calculated = _base_result(
        "Type 2 diabetes",
        "CALCULATED",
        prs=2.5,
        score_100=88.5,
        score_100_status="REFERENCE_PANEL",
        score_100_reference="REFERENCE_PANEL",
        score_100_message=(
            "Score 100 is a percentile calculated against a validated "
            "reference panel."
        ),
        qc={"status": "CALCULATED"},
    )
    _configure_pipeline(
        monkeypatch,
        {"Type 2 diabetes": calculated},
    )

    response = _post_prs(client)

    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["status"] == "CALCULATED"
    assert result["saved"] is True
    assert result["save_skipped_reason"] is None

    db_session.expire_all()
    row = db_session.query(PRSScore).one()
    assert row.disease == "Type 2 diabetes"
    assert row.raw_prs == pytest.approx(2.5)
    assert row.score_100 == pytest.approx(88.5)
    assert row.score_100_status == "REFERENCE_PANEL"
    assert row.score_100_reference == "REFERENCE_PANEL"


def test_mixed_request_skips_one_disease_and_commits_saved_one(
    client,
    db_session,
    monkeypatch,
):
    build_mismatch = _base_result(
        "Type 2 diabetes",
        "BUILD_MISMATCH",
        prs=None,
        score_100=None,
        qc=None,
    )
    build_mismatch["message"] = (
        "Cannot calculate Type 2 diabetes PRS: genome build mismatch."
    )
    build_mismatch["warning"] = build_mismatch["message"]

    partial = _base_result(
        "CAD",
        "PARTIAL_COVERAGE",
        prs=0.4,
        score_100=12.3,
        score_100_status="REFERENCE_PANEL",
        score_100_reference="REFERENCE_PANEL",
        score_100_message=(
            "Score 100 is a percentile calculated against a validated "
            "reference panel."
        ),
        qc={"status": "PARTIAL_COVERAGE"},
    )
    _configure_pipeline(
        monkeypatch,
        {
            "Type 2 diabetes": build_mismatch,
            "CAD": partial,
        },
    )

    response = _post_prs(client)

    assert response.status_code == 200
    body = response.json()
    assert body["diseases_processed"] == 2
    results_by_disease = {
        result["disease"]: result
        for result in body["results"]
    }

    skipped = results_by_disease["Type 2 diabetes"]
    assert skipped["saved"] is False
    assert skipped["save_skipped_reason"]
    assert "not saved" in skipped["message"].lower()
    assert "earlier saved result" in skipped["message"].lower()

    saved = results_by_disease["CAD"]
    assert saved["status"] == "PARTIAL_COVERAGE"
    assert saved["saved"] is True
    assert saved["save_skipped_reason"] is None

    db_session.expire_all()
    rows = db_session.query(PRSScore).all()
    assert len(rows) == 1
    assert rows[0].patient_id == "PATIENT_1"
    assert rows[0].disease == "CAD"
    assert rows[0].raw_prs == pytest.approx(0.4)
    assert rows[0].score_100 == pytest.approx(12.3)
