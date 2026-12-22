from __future__ import annotations

import gzip
import json
import logging
import tempfile
from pathlib import Path
from typing import Any, Callable

import pytest

pytest.importorskip("httpx")
fastapi = pytest.importorskip("fastapi")
pytest.importorskip("multipart")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.modules.consanguinity.router as router_module  # noqa: E402
import app.modules.consanguinity.service as service_module  # noqa: E402
from app.modules.consanguinity.router import router  # noqa: E402
from app.modules.consanguinity.schemas import (  # noqa: E402
    ParentSex,
    VariantClassification,
)
from app.modules.consanguinity.tests.synthetic_reference import (  # noqa: E402
    build_synthetic_index,
    clinvar_row,
)


CFTR = ("7", 117199644, "G", "A")
X_LINKED = ("X", 1000, "A", "G")


def _annotation(
    classification: VariantClassification = (
        VariantClassification.PATHOGENIC
    ),
    condition: str | None = "Cystic fibrosis",
    inheritance: str | None = "Autosomal recessive",
    evidence_sources: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "classification": classification,
        "condition": condition,
        "inheritance": inheritance,
        "evidence_sources": (
            list(evidence_sources)
            if evidence_sources is not None
            else ["ClinVar"]
        ),
    }


def _variant_line(
    *,
    chrom: str = "7",
    pos: int = 117199644,
    ref: str = "G",
    alt: str = "A",
    flt: str = "PASS",
    info: str = "GENE=CFTR",
    fmt: str = "GT",
    samples: tuple[str, ...] = ("0/1",),
) -> str:
    columns = [
        chrom,
        str(pos),
        ".",
        ref,
        alt,
        ".",
        flt,
        info,
        fmt,
        *samples,
    ]
    return "\t".join(columns)


def _vcf_text(
    rows: list[str],
    *,
    reference: str | None = "GRCh38",
    samples: tuple[str, ...] = ("SAMPLE",),
    extra_header: tuple[str, ...] = (),
) -> str:
    lines = ["##fileformat=VCFv4.2"]
    if reference is not None:
        lines.append(f"##reference={reference}")
    lines.extend(extra_header)
    header = "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT"
    if samples:
        header += "\t" + "\t".join(samples)
    lines.append(header)
    lines.extend(rows)
    return "\n".join(lines) + "\n"


def _post(
    client: TestClient,
    p1: bytes | str,
    p2: bytes | str,
    *,
    p1_name: str = "parent1.vcf",
    p2_name: str = "parent2.vcf",
    data: dict[str, str] | None = None,
):
    p1_bytes = p1.encode("utf-8") if isinstance(p1, str) else p1
    p2_bytes = p2.encode("utf-8") if isinstance(p2, str) else p2
    form: dict[str, str] = {
        "relationship": "unrelated",
        "family_history": "[]",
    }
    if data:
        form.update(data)
    return client.post(
        "/consanguinity/assess-vcf",
        files={
            "parent1_vcf": (
                p1_name,
                p1_bytes,
                "application/octet-stream",
            ),
            "parent2_vcf": (
                p2_name,
                p2_bytes,
                "application/octet-stream",
            ),
        },
        data=form,
    )


def _configure_live_provider(
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
    annotations: dict[tuple, dict[str, Any]],
) -> list:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.setenv("GENEGUARD_ALLOW_LIVE_CLINVAR", "1")
    monkeypatch.delenv("GENEGUARD_MAX_VCF_MB", raising=False)
    created: list = []

    def factory():
        provider = fake_provider_cls(annotations)
        created.append(provider)
        return provider

    monkeypatch.setattr(service_module, "ClinVarProvider", factory)
    return created


@pytest.fixture
def api_client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        yield client


def _redirect_temp_files(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    real_named_temp = tempfile.NamedTemporaryFile

    def factory(*args, **kwargs):
        kwargs["dir"] = str(tmp_path)
        return real_named_temp(*args, **kwargs)

    monkeypatch.setattr(
        router_module.tempfile,
        "NamedTemporaryFile",
        factory,
    )


# ---------------------------------------------------------------------------
# 1. Legacy request and new optional fields
# ---------------------------------------------------------------------------


def test_router_legacy_four_field_request_still_works(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    p1 = _vcf_text([_variant_line()])
    p2 = _vcf_text([_variant_line()])

    response = api_client.post(
        "/consanguinity/assess-vcf",
        files={
            "parent1_vcf": ("parent1.vcf", p1.encode(), "text/plain"),
            "parent2_vcf": ("parent2.vcf", p2.encode(), "text/plain"),
        },
        data={
            "relationship": "unrelated",
            "family_history": json.dumps([]),
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "completed"
    assert payload["shared_risk_count"] == 1
    assert payload["risks"][0]["gene"] == "CFTR"
    assert payload["risks"][0]["affected_probability"] == pytest.approx(
        0.25
    )
    assert payload["consanguinity_context"] == (
        "No consanguineous relationship was reported."
    )
    assert payload["family_history_context"] == []
    assert payload["findings"][0]["finding_type"] == "shared_variant"
    assert payload["findings"][0]["eligibility"] == "eligible"
    assert payload["parsing_summaries"][0]["parent"] == "parent1"
    assert payload["annotation_summaries"][0]["annotated"] == 1
    assert payload["annotation_summaries"][0][
        "annotation_source"
    ] == "live_clinvar"
    assert isinstance(payload["warnings"], list)
    assert payload["unclassified_variant_count"] == 0
    assert payload["parent_comparison_counts"]["shared_variants"] == 1


def test_router_parent_only_negative_genes_through_api(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    p1 = _vcf_text([_variant_line()])
    p2 = _vcf_text([])

    with_negative = _post(
        api_client,
        p1,
        p2,
        data={"parent2_tested_negative_genes": "CFTR"},
    )
    assert with_negative.status_code == 200
    payload = with_negative.json()
    assert len(payload["risks"]) == 1
    assert payload["risks"][0]["finding_id"].startswith("parent_only:")
    assert payload["risks"][0]["affected_probability"] == pytest.approx(
        0.0
    )
    assert payload["risks"][0]["carrier_probability"] == pytest.approx(
        0.5
    )
    assert payload["findings"][0]["eligibility"] == "eligible"
    assert payload["findings"][0]["reason_code"] == "calculated"

    without_negative = _post(api_client, p1, p2)
    assert without_negative.status_code == 200
    without_payload = without_negative.json()
    assert without_payload["risks"] == []
    finding = without_payload["findings"][0]
    assert finding["finding_type"] == "parent_only"
    assert finding["eligibility"] == "not_calculable"
    assert finding["reason_code"] == "other_parent_status_unknown"


def test_router_x_linked_sex_dependency_through_api(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {
            X_LINKED: _annotation(
                condition="Duchenne muscular dystrophy",
                inheritance="X-linked recessive",
            )
        },
    )
    female_row = _variant_line(
        chrom="X",
        pos=1000,
        ref="A",
        alt="G",
        info="GENE=DMD",
        samples=("0/1",),
    )
    male_row = _variant_line(
        chrom="X",
        pos=1000,
        ref="A",
        alt="G",
        info="GENE=DMD",
        samples=("1",),
    )
    p1 = _vcf_text([female_row])
    p2 = _vcf_text([male_row])

    with_sex = _post(
        api_client,
        p1,
        p2,
        data={
            "parent1_sex": "female",
            "parent2_sex": "male",
        },
    )
    assert with_sex.status_code == 200
    with_payload = with_sex.json()
    assert len(with_payload["risks"]) == 1
    assert with_payload["findings"][0]["eligibility"] == "eligible"
    assert with_payload["findings"][0]["reason_code"] == "calculated"
    assert set(
        with_payload["findings"][0]["calculation"][
            "by_offspring_sex"
        ]
    ) == {"male", "female"}

    without_sex = _post(api_client, p1, p2)
    assert without_sex.status_code == 200
    without_payload = without_sex.json()
    assert without_payload["risks"] == []
    finding = without_payload["findings"][0]
    assert finding["eligibility"] == "not_calculable"
    assert finding["reason_code"] == "parent_genotype_unknown"
    assert "requires one female and one male parent" in finding[
        "reason"
    ]


def test_router_penetrance_passthrough_and_validation(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    p1 = _vcf_text([_variant_line()])
    p2 = _vcf_text([_variant_line()])

    response = _post(
        api_client,
        p1,
        p2,
        data={"penetrance": "0.8"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["risks"][0]["affected_probability"] == pytest.approx(
        0.25
    )
    clinical = payload["findings"][0]["calculation"][
        "clinical_affected_probability"
    ]
    assert clinical == pytest.approx(0.2)

    for bad_penetrance in ("1.5", "-0.1", "abc"):
        invalid = _post(
            api_client,
            p1,
            p2,
            data={"penetrance": bad_penetrance},
        )
        assert invalid.status_code == 422
        body = invalid.json()
        assert set(body) == {"detail"}
        assert "penetrance" in body["detail"]


@pytest.mark.parametrize(
    ("field", "value", "expected_fragment"),
    [
        ("parent1_sex", "other", "parent1_sex"),
        ("parent2_sex", "other", "parent2_sex"),
        (
            "parent1_tested_negative_genes",
            "CFTR$",
            "parent1_tested_negative_genes",
        ),
        (
            "parent2_tested_negative_genes",
            '["CFTR", 4]',
            "parent2_tested_negative_genes",
        ),
        (
            "parent1_tested_negative_genes",
            ",".join(f"G{i}" for i in range(501)),
            "500",
        ),
        ("family_history", "{bad", "family_history"),
        ("family_history", "{}", "family_history"),
        ("relationship", "siblings", "relationship"),
        ("require_pass", "maybe", "require_pass"),
        ("min_depth", "-1", "min_depth"),
        ("min_genotype_quality", "abc", "min_genotype_quality"),
    ],
)
def test_router_rejects_invalid_form_fields(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: str,
    expected_fragment: str,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    response = _post(
        api_client,
        _vcf_text([_variant_line()]),
        _vcf_text([_variant_line()]),
        data={field: value},
    )
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    assert expected_fragment in body["detail"]
    assert "Traceback" not in response.text


def test_router_rejects_oversize_family_history(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    oversize = "[" + (" " * (100 * 1024)) + "]"
    response = _post(
        api_client,
        _vcf_text([]),
        _vcf_text([]),
        data={"family_history": oversize},
    )
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    assert "family_history" in body["detail"]
    assert "100 KB" in body["detail"]


# ---------------------------------------------------------------------------
# 2. Upload handling and parse errors
# ---------------------------------------------------------------------------


def test_router_rejects_wrong_extension_and_empty_upload(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    vcf = _vcf_text([_variant_line()])

    wrong_p1 = _post(
        api_client,
        vcf,
        vcf,
        p1_name="parent1.txt",
    )
    assert wrong_p1.status_code == 422
    assert set(wrong_p1.json()) == {"detail"}
    assert "parent1_vcf" in wrong_p1.json()["detail"]

    wrong_p2 = _post(
        api_client,
        vcf,
        vcf,
        p2_name="parent2.vcf.bak",
    )
    assert wrong_p2.status_code == 422
    assert "parent2_vcf" in wrong_p2.json()["detail"]

    empty_p1 = _post(api_client, b"", vcf)
    assert empty_p1.status_code == 422
    assert "parent1_vcf" in empty_p1.json()["detail"]
    assert "empty" in empty_p1.json()["detail"]

    empty_p2 = _post(api_client, vcf, b"")
    assert empty_p2.status_code == 422
    assert "parent2_vcf" in empty_p2.json()["detail"]
    assert "empty" in empty_p2.json()["detail"]


def test_router_rejects_oversize_upload_with_413(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    monkeypatch.setenv("GENEGUARD_MAX_VCF_MB", "0.001")
    small = _vcf_text([])
    oversize = _vcf_text(
        [],
        extra_header=("##padding=" + "A" * 4096,),
    )

    response_p1 = _post(api_client, oversize, small)
    assert response_p1.status_code == 413
    assert set(response_p1.json()) == {"detail"}
    assert "parent1_vcf" in response_p1.json()["detail"]

    response_p2 = _post(api_client, small, oversize)
    assert response_p2.status_code == 413
    assert "parent2_vcf" in response_p2.json()["detail"]


def test_router_invalid_max_vcf_env_falls_back_to_default(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    monkeypatch.setenv("GENEGUARD_MAX_VCF_MB", "not-a-number")
    with caplog.at_level(
        logging.WARNING,
        logger="app.modules.consanguinity.router",
    ):
        response = api_client.get(
            "/consanguinity/annotation-status"
        )
    assert response.status_code == 200
    assert response.json()["max_vcf_mb"] == pytest.approx(50.0)
    assert "GENEGUARD_MAX_VCF_MB" in caplog.text


def test_router_malformed_vcf_422_identifies_parent(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    valid = _vcf_text([_variant_line()])
    malformed = "##fileformat=VCFv4.2\n"

    p1_bad = _post(api_client, malformed, valid)
    assert p1_bad.status_code == 422
    assert p1_bad.json() == {
        "detail": "No #CHROM header line found in VCF.",
        "parent": "parent1",
    }

    p2_bad = _post(api_client, valid, malformed)
    assert p2_bad.status_code == 422
    assert p2_bad.json() == {
        "detail": "No #CHROM header line found in VCF.",
        "parent": "parent2",
    }


def test_router_gzip_and_bom_crlf_uploads_work(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    vcf = _vcf_text([_variant_line()])

    gz_response = _post(
        api_client,
        gzip.compress(vcf.encode("utf-8")),
        vcf.encode("utf-8"),
        p1_name="parent1.VCF.GZ",
        p2_name="parent2.vcf",
    )
    assert gz_response.status_code == 200
    assert len(gz_response.json()["risks"]) == 1

    bom_crlf = (
        b"\xef\xbb\xbf" + vcf.replace("\n", "\r\n").encode("utf-8")
    )
    bom_response = _post(
        api_client,
        bom_crlf,
        bom_crlf,
        p1_name="parent1.vcf",
        p2_name="PARENT2.VCF",
    )
    assert bom_response.status_code == 200
    assert len(bom_response.json()["risks"]) == 1


# ---------------------------------------------------------------------------
# 3. Error mapping and temporary file cleanup
# ---------------------------------------------------------------------------


def test_router_unexpected_exception_is_generic_500(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)

    def explode(*args, **kwargs):
        raise RuntimeError("secret-exception-text path=C:\\secret")

    monkeypatch.setattr(
        router_module,
        "assess_offspring_risk_from_vcfs",
        explode,
    )
    with caplog.at_level(
        logging.ERROR,
        logger="app.modules.consanguinity.router",
    ):
        response = _post(
            api_client,
            _vcf_text([]),
            _vcf_text([]),
        )
    assert response.status_code == 500
    assert response.json() == {
        "detail": "Assessment failed due to an internal error."
    }
    assert "secret-exception-text" not in response.text
    assert "C:\\secret" not in response.text
    assert "RuntimeError" in caplog.text


def test_router_non_validation_value_error_is_generic_500(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)

    def explode(*args, **kwargs):
        raise ValueError("internal secret value")

    monkeypatch.setattr(
        router_module,
        "assess_offspring_risk_from_vcfs",
        explode,
    )
    response = _post(
        api_client,
        _vcf_text([]),
        _vcf_text([]),
    )
    assert response.status_code == 500
    assert response.json() == {
        "detail": "Assessment failed due to an internal error."
    }
    assert "internal secret value" not in response.text


def test_router_own_validation_value_error_maps_422(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)

    def explode(*args, **kwargs):
        raise ValueError("penetrance must be between 0 and 1; got 2.0")

    monkeypatch.setattr(
        router_module,
        "assess_offspring_risk_from_vcfs",
        explode,
    )
    response = _post(
        api_client,
        _vcf_text([]),
        _vcf_text([]),
    )
    assert response.status_code == 422
    assert response.json() == {
        "detail": "penetrance must be between 0 and 1; got 2.0"
    }


def test_router_temp_files_removed_after_success_and_failures(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
    tmp_path: Path,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    _redirect_temp_files(monkeypatch, tmp_path)
    vcf = _vcf_text([_variant_line()])

    success = _post(api_client, vcf, vcf)
    assert success.status_code == 200
    assert list(tmp_path.iterdir()) == []

    malformed = _post(
        api_client,
        vcf,
        "##fileformat=VCFv4.2\n",
    )
    assert malformed.status_code == 422
    assert list(tmp_path.iterdir()) == []

    wrong_extension = _post(
        api_client,
        vcf,
        vcf,
        p2_name="parent2.txt",
    )
    assert wrong_extension.status_code == 422
    assert list(tmp_path.iterdir()) == []

    monkeypatch.setenv("GENEGUARD_MAX_VCF_MB", "0.001")
    oversize = _vcf_text(
        [],
        extra_header=("##padding=" + "A" * 4096,),
    )
    too_large = _post(api_client, vcf, oversize)
    assert too_large.status_code == 413
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------------------
# 4. Parse option fields (sample, filters)
# ---------------------------------------------------------------------------


def test_router_sample_selection_and_missing_sample(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    two_sample_vcf = _vcf_text(
        [
            _variant_line(
                samples=("0/0", "0/1"),
            )
        ],
        samples=("S1", "S2"),
    )
    p2 = _vcf_text([_variant_line()])

    selected = _post(
        api_client,
        two_sample_vcf,
        p2,
        data={"parent1_sample": "S2"},
    )
    assert selected.status_code == 200
    payload = selected.json()
    assert payload["parsing_summaries"][0]["sample_name"] == "S2"
    assert payload["parsing_summaries"][0]["variants_returned"] == 1
    assert payload["annotation_summaries"][0]["annotated"] == 1
    assert len(payload["risks"]) == 1

    reference_sample = _post(
        api_client,
        two_sample_vcf,
        p2,
        data={"parent1_sample": "S1"},
    )
    assert reference_sample.status_code == 200
    ref_payload = reference_sample.json()
    assert ref_payload["parsing_summaries"][0]["sample_name"] == "S1"
    assert ref_payload["parsing_summaries"][0]["variants_returned"] == 0
    assert ref_payload["annotation_summaries"][0]["annotated"] == 0

    missing_sample = _post(
        api_client,
        two_sample_vcf,
        p2,
        data={"parent1_sample": "NOT_THERE"},
    )
    assert missing_sample.status_code == 422
    body = missing_sample.json()
    assert body["parent"] == "parent1"
    assert "NOT_THERE" in body["detail"]


def test_router_depth_filter_quality_filter_and_require_pass(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    p2 = _vcf_text([])

    depth_vcf = _vcf_text(
        [
            _variant_line(
                fmt="GT:DP",
                samples=("0/1:5",),
            )
        ]
    )
    filtered_depth = _post(
        api_client,
        depth_vcf,
        p2,
        data={"min_depth": "10"},
    )
    assert filtered_depth.status_code == 200
    depth_payload = filtered_depth.json()
    assert depth_payload["parsing_summaries"][0]["skipped_counts"][
        "low_depth"
    ] == 1
    assert depth_payload["annotation_summaries"][0]["annotated"] == 0

    allowed_depth = _post(
        api_client,
        depth_vcf,
        p2,
        data={"min_depth": "3"},
    )
    assert allowed_depth.status_code == 200
    assert allowed_depth.json()["annotation_summaries"][0][
        "annotated"
    ] == 1

    quality_vcf = _vcf_text(
        [
            _variant_line(
                fmt="GT:GQ",
                samples=("0/1:10",),
            )
        ]
    )
    filtered_quality = _post(
        api_client,
        quality_vcf,
        p2,
        data={"min_genotype_quality": "20"},
    )
    assert filtered_quality.status_code == 200
    assert filtered_quality.json()["parsing_summaries"][0][
        "skipped_counts"
    ]["low_genotype_quality"] == 1
    assert filtered_quality.json()["annotation_summaries"][0][
        "annotated"
    ] == 0

    failed_filter_vcf = _vcf_text(
        [_variant_line(flt="q10")]
    )
    rejected_filter = _post(api_client, failed_filter_vcf, p2)
    assert rejected_filter.status_code == 200
    assert rejected_filter.json()["parsing_summaries"][0][
        "skipped_counts"
    ]["filter_failed"] == 1
    assert rejected_filter.json()["annotation_summaries"][0][
        "annotated"
    ] == 0

    allowed_filter = _post(
        api_client,
        failed_filter_vcf,
        p2,
        data={"require_pass": "false"},
    )
    assert allowed_filter.status_code == 200
    assert allowed_filter.json()["annotation_summaries"][0][
        "annotated"
    ] == 1


# ---------------------------------------------------------------------------
# 5. Annotation status endpoint
# ---------------------------------------------------------------------------


def test_annotation_status_no_source(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    monkeypatch.delenv("GENEGUARD_DEFAULT_ASSEMBLY", raising=False)
    monkeypatch.delenv("GENEGUARD_MAX_VCF_MB", raising=False)

    response = api_client.get("/consanguinity/annotation-status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["configured"] is False
    assert payload["source"] == "none"
    assert payload["index_file_name"] is None
    assert payload["indexed_at"] is None
    assert payload["row_counts"] == {}
    assert payload["source_file_names"] == []
    assert payload["error"] is None
    assert payload["default_assembly"] == "GRCh38"
    assert payload["live_clinvar_enabled"] is False
    assert payload["max_vcf_mb"] == pytest.approx(50.0)

    monkeypatch.setenv("GENEGUARD_DEFAULT_ASSEMBLY", "GRCh37")
    configured_assembly = api_client.get(
        "/consanguinity/annotation-status"
    )
    assert configured_assembly.json()["default_assembly"] == "GRCh37"


def test_annotation_status_live_clinvar(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.setenv("GENEGUARD_ALLOW_LIVE_CLINVAR", "1")
    response = api_client.get("/consanguinity/annotation-status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["configured"] is True
    assert payload["source"] == "live_clinvar"
    assert payload["live_clinvar_enabled"] is True
    assert payload["index_file_name"] is None
    assert payload["error"] is None


def test_annotation_status_offline_index_metadata(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    index = build_synthetic_index(
        tmp_path,
        [clinvar_row()],
        gene_disorders=[
            {
                "orpha_code": "558",
                "associations": [
                    {
                        "type": (
                            "Disease-causing germline mutation(s) in"
                        ),
                        "symbols": ["CFTR"],
                    }
                ],
            }
        ],
        inheritance_disorders=[
            {
                "orpha_code": "558",
                "inheritance": ["Autosomal recessive"],
            }
        ],
        index_name="status_tiny_index.sqlite",
    )
    monkeypatch.setenv(
        "GENEGUARD_REFERENCE_INDEX",
        str(index.index_path),
    )
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    monkeypatch.delenv("GENEGUARD_MAX_VCF_MB", raising=False)

    response = api_client.get("/consanguinity/annotation-status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["configured"] is True
    assert payload["source"] == "offline_index"
    assert payload["index_file_name"] == (
        "status_tiny_index.sqlite"
    )
    assert payload["indexed_at"]
    assert payload["row_counts"] == {
        "clinvar_rows_total": 1,
        "clinvar_rows_indexed": 1,
        "clinvar_rows_skipped": 0,
        "orphanet_gene_associations_indexed": 1,
        "orphanet_gene_associations_ignored": 0,
        "orphanet_inheritance_rows": 1,
    }
    assert payload["source_file_names"] == [
        "synthetic_product6_genes.xml",
        "synthetic_product9_inheritance.xml",
        "synthetic_variant_summary.tsv",
    ]
    assert payload["error"] is None
    assert payload["live_clinvar_enabled"] is False
    assert str(tmp_path) not in response.text
    assert str(index.index_path) not in response.text


def test_annotation_status_corrupted_and_missing_index(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    corrupted = tmp_path / "corrupt_status_index.sqlite"
    corrupted.write_bytes(b"this is not a sqlite database")
    monkeypatch.setenv(
        "GENEGUARD_REFERENCE_INDEX",
        str(corrupted),
    )
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)

    response = api_client.get("/consanguinity/annotation-status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["configured"] is True
    assert payload["source"] == "offline_index"
    assert payload["index_file_name"] == "corrupt_status_index.sqlite"
    assert isinstance(payload["error"], str)
    assert payload["error"]
    assert payload["row_counts"] == {}
    assert payload["indexed_at"] is None
    assert str(tmp_path) not in response.text
    assert str(corrupted) not in response.text

    missing = tmp_path / "missing_status_index.sqlite"
    monkeypatch.setenv(
        "GENEGUARD_REFERENCE_INDEX",
        str(missing),
    )
    missing_response = api_client.get(
        "/consanguinity/annotation-status"
    )
    assert missing_response.status_code == 200
    missing_payload = missing_response.json()
    assert missing_payload["configured"] is True
    assert missing_payload["source"] == "offline_index"
    assert missing_payload["index_file_name"] == (
        "missing_status_index.sqlite"
    )
    assert missing_payload["error"]
    assert str(tmp_path) not in missing_response.text


# ---------------------------------------------------------------------------
# 6. Determinism and independent sequential requests
# ---------------------------------------------------------------------------


def test_router_deterministic_and_independent_sequential_requests(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    shared = _post(
        api_client,
        _vcf_text([_variant_line()]),
        _vcf_text([_variant_line()]),
    )
    first = shared.json()
    shared_again = _post(
        api_client,
        _vcf_text([_variant_line()]),
        _vcf_text([_variant_line()]),
    )
    assert shared_again.status_code == 200
    assert shared_again.json() == first

    parent_only_unconfirmed = _post(
        api_client,
        _vcf_text([_variant_line()]),
        _vcf_text([]),
    )
    assert parent_only_unconfirmed.status_code == 200
    unconfirmed_payload = parent_only_unconfirmed.json()
    assert unconfirmed_payload["risks"] == []
    assert unconfirmed_payload["findings"][0][
        "eligibility"
    ] == "not_calculable"
    assert len(first["risks"]) == 1


# ---------------------------------------------------------------------------
# 7. Step 7: structured family history and previous children via API
# ---------------------------------------------------------------------------


def test_router_legacy_family_history_payload_still_works(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    legacy_history = [
        {
            "relationship": "sibling",
            "sex": "female",
            "health_status": "affected",
            "condition": "Cystic fibrosis",
            "known_variant": "CFTR variant",
        }
    ]
    response = _post(
        api_client,
        _vcf_text([_variant_line()]),
        _vcf_text([_variant_line()]),
        data={"family_history": json.dumps(legacy_history)},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["family_history_context"] == [
        "sibling: affected with Cystic fibrosis "
        "(known variant: CFTR variant)"
    ]
    assert payload["unmatched_family_history"] == []
    finding = payload["findings"][0]
    assert finding["family_history_supports"] is True
    assert len(finding["family_context"]) == 1
    assert finding["family_context"][0]["source"] == "affected_relative"
    assert finding["family_context"][0]["match_basis"] == "condition"
    assert "sibling" in finding["family_context"][0]["description"]
    assert payload["risks"][0]["explanation"].endswith(
        "Family history supports this finding."
    )
    probabilities = (
        payload["risks"][0]["affected_probability"],
        payload["risks"][0]["carrier_probability"],
        payload["risks"][0]["unaffected_probability"],
    )
    assert probabilities == pytest.approx((0.25, 0.5, 0.25))


def test_router_extended_family_history_and_previous_children(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    history = [
        {
            "relationship": "sibling",
            "health_status": "affected",
            "condition": "Cystic fibrosis",
            "gene": "cftr",
            "variant": "c.1521_1523del",
            "genetically_confirmed": True,
            "side": "maternal",
            "of_parent": "parent1",
            "notes": "Reported by family.",
        }
    ]
    children = [
        {
            "status": "affected",
            "outcome": "stillbirth",
            "sex": "male",
            "condition": "Cystic fibrosis",
            "gene": "CFTR",
            "variant": "c.1521_1523del",
            "genetically_confirmed": False,
        },
        {
            "status": "unaffected",
            "outcome": "live_birth",
            "condition": "Cystic fibrosis",
            "gene": "CFTR",
        },
    ]
    response = _post(
        api_client,
        _vcf_text([_variant_line()]),
        _vcf_text([_variant_line()]),
        data={
            "family_history": json.dumps(history),
            "previous_children": json.dumps(children),
        },
    )
    assert response.status_code == 200
    payload = response.json()
    finding = payload["findings"][0]
    assert finding["family_history_supports"] is True
    assert len(finding["family_context"]) == 3
    sources = {
        item["source"] for item in finding["family_context"]
    }
    assert sources == {"affected_relative", "previous_child"}
    relative = next(
        item
        for item in finding["family_context"]
        if item["source"] == "affected_relative"
    )
    assert relative["gene"] == "CFTR"
    assert relative["of_parent"] == "parent1"
    assert relative["match_basis"] == "gene_and_condition"
    assert relative["genetically_confirmed"] is True
    affected_child = next(
        item
        for item in finding["family_context"]
        if item["source"] == "previous_child"
        and "affected, stillbirth" in item["description"]
    )
    assert "Obligate-carrier inference" in affected_child["description"]
    assert "Bayesian use" in affected_child["description"]
    assert affected_child["genetically_confirmed"] is False
    assert any(
        "consistent with recessive inheritance" in warning
        for warning in payload["warnings"]
    )
    assert payload["risks"][0]["affected_probability"] == pytest.approx(0.25)
    assert payload["unmatched_family_history"] == []
    assert json.dumps(payload)


def test_router_family_history_unmatched_and_no_finding_completes(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    unmatched_history = [
        {
            "relationship": "cousin",
            "health_status": "affected",
            "condition": "No matching condition",
        }
    ]
    response = _post(
        api_client,
        _vcf_text([_variant_line()]),
        _vcf_text([_variant_line()]),
        data={"family_history": json.dumps(unmatched_history)},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["findings"][0]["family_history_supports"] is False
    assert payload["findings"][0]["family_context"] == []
    assert len(payload["unmatched_family_history"]) == 1
    assert any(
        "No matching condition" in warning
        and "no corresponding genetic finding" in warning
        for warning in payload["warnings"]
    )
    assert payload["risks"][0]["explanation"].endswith(
        "Family history does not match this finding."
    )
    assert any(
        "no matching genetic finding" in limitation
        for limitation in payload["limitations"]
    )

    no_variants = _post(
        api_client,
        _vcf_text([]),
        _vcf_text([]),
        data={"family_history": json.dumps(unmatched_history)},
    )
    assert no_variants.status_code == 200
    no_variants_payload = no_variants.json()
    assert no_variants_payload["status"] == "completed"
    assert no_variants_payload["risks"] == []
    assert len(no_variants_payload["unmatched_family_history"]) == 1


@pytest.mark.parametrize(
    ("field", "entries", "expected_fragments"),
    [
        (
            "family_history",
            [
                {
                    "relationship": "sibling",
                    "condition": "Cystic fibrosis",
                    "side": "maternal_side",
                }
            ],
            ("family_history", "side"),
        ),
        (
            "family_history",
            [
                {
                    "relationship": "sibling",
                    "condition": "Cystic fibrosis",
                    "of_parent": "parent3",
                }
            ],
            ("family_history", "of_parent"),
        ),
        (
            "family_history",
            [
                {
                    "relationship": "sibling",
                    "condition": "Cystic fibrosis",
                    "health_status": "not-a-status",
                }
            ],
            ("family_history", "health_status"),
        ),
        (
            "previous_children",
            [
                {
                    "status": "deceased",
                    "condition": "Cystic fibrosis",
                }
            ],
            ("previous_children", "status"),
        ),
        (
            "previous_children",
            [
                {
                    "status": "affected",
                    "outcome": "unknown_outcome",
                    "condition": "Cystic fibrosis",
                }
            ],
            ("previous_children", "outcome"),
        ),
        (
            "previous_children",
            [
                {
                    "status": "affected",
                    "sex": "invalid_sex",
                    "condition": "Cystic fibrosis",
                }
            ],
            ("previous_children", "sex"),
        ),
    ],
)
def test_router_rejects_invalid_step7_enums(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    entries: list[dict],
    expected_fragments: tuple[str, ...],
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    response = _post(
        api_client,
        _vcf_text([]),
        _vcf_text([]),
        data={field: json.dumps(entries)},
    )
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    for fragment in expected_fragments:
        assert fragment in body["detail"]
    assert "Traceback" not in response.text
    assert "pydantic" not in body["detail"].lower()


def test_router_rejects_step7_entry_count_and_text_limits(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    p1 = _vcf_text([])
    p2 = _vcf_text([])

    too_many_relatives = [
        {
            "relationship": "sibling",
            "condition": f"Condition {index}",
        }
        for index in range(201)
    ]
    relative_response = _post(
        api_client,
        p1,
        p2,
        data={"family_history": json.dumps(too_many_relatives)},
    )
    assert relative_response.status_code == 422
    assert "200" in relative_response.json()["detail"]
    assert "family_history" in relative_response.json()["detail"]

    too_many_children = [
        {
            "status": "unaffected",
            "condition": f"Condition {index}",
        }
        for index in range(51)
    ]
    child_response = _post(
        api_client,
        p1,
        p2,
        data={"previous_children": json.dumps(too_many_children)},
    )
    assert child_response.status_code == 422
    assert "50" in child_response.json()["detail"]
    assert "previous_children" in child_response.json()["detail"]

    long_relative = [
        {
            "relationship": "sibling",
            "condition": "C" * 201,
        }
    ]
    long_relative_response = _post(
        api_client,
        p1,
        p2,
        data={"family_history": json.dumps(long_relative)},
    )
    assert long_relative_response.status_code == 422
    assert "condition" in long_relative_response.json()["detail"]
    assert "200" in long_relative_response.json()["detail"]

    long_child = [
        {
            "status": "affected",
            "condition": "Cystic fibrosis",
            "notes": "N" * 201,
        }
    ]
    long_child_response = _post(
        api_client,
        p1,
        p2,
        data={"previous_children": json.dumps(long_child)},
    )
    assert long_child_response.status_code == 422
    assert "notes" in long_child_response.json()["detail"]
    assert "200" in long_child_response.json()["detail"]

    malformed_children = _post(
        api_client,
        p1,
        p2,
        data={"previous_children": "{not-json"},
    )
    assert malformed_children.status_code == 422
    assert "previous_children" in malformed_children.json()["detail"]
    assert set(malformed_children.json()) == {"detail"}


def test_router_step7_shuffled_family_history_output_is_deterministic(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {
            CFTR: _annotation(),
        },
    )
    history = [
        {
            "relationship": "sibling",
            "health_status": "affected",
            "condition": "Cystic fibrosis",
            "gene": "CFTR",
            "side": "maternal",
        },
        {
            "relationship": "cousin",
            "health_status": "unaffected",
            "condition": "Unmatched condition",
        },
        {
            "relationship": "mother",
            "health_status": "unaffected",
            "condition": "Cystic fibrosis",
            "gene": "CFTR",
        },
    ]
    p1 = _vcf_text([_variant_line()])
    p2 = _vcf_text([_variant_line()])

    first = _post(
        api_client,
        p1,
        p2,
        data={"family_history": json.dumps(history)},
    )
    shuffled = _post(
        api_client,
        p1,
        p2,
        data={"family_history": json.dumps(list(reversed(history)))},
    )
    assert first.status_code == 200
    assert shuffled.status_code == 200
    assert first.json() == shuffled.json()


# ---------------------------------------------------------------------------
# 8. Step 8: consanguinity context through API
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("relationship", "expected_relatedness_text", "expected_f_text"),
    [
        ("third_cousin", "1/128", "1/256"),
        ("first_cousin_once_removed", "1/16", "1/32"),
        ("second_cousin_once_removed", "1/64", "1/128"),
        ("double_first_cousin", "1/4", "1/8"),
        ("half_sibling", "1/4", "1/8"),
        ("uncle_niece", "1/4", "1/8"),
    ],
)
def test_router_accepts_new_relationship_values_and_summary(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
    relationship: str,
    expected_relatedness_text: str,
    expected_f_text: str,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    response = _post(
        api_client,
        _vcf_text([_variant_line()]),
        _vcf_text([_variant_line()]),
        data={"relationship": relationship},
    )
    assert response.status_code == 200
    payload = response.json()
    summary = payload["consanguinity_summary"]
    assert summary["relationship"] == relationship
    assert summary["basis"] == "relationship_expectation"
    assert summary["expected_parental_relatedness_text"] == (
        expected_relatedness_text
    )
    assert summary["expected_offspring_inbreeding_coefficient_text"] == (
        expected_f_text
    )
    assert summary["interpretation"]
    assert summary["caveats"]
    assert "%" not in json.dumps(summary)
    assert payload["findings"][0]["consanguinity_context"]
    assert any(
        "Consanguinity is reported as context only" in limitation
        for limitation in payload["limitations"]
    )
    assert payload["risks"][0]["affected_probability"] == pytest.approx(
        0.25
    )


def test_router_other_relationship_user_coefficient_and_notes(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    p1 = _vcf_text([_variant_line()])
    p2 = _vcf_text([_variant_line()])

    without_coefficient = _post(
        api_client,
        p1,
        p2,
        data={
            "relationship": "other",
            "relationship_notes": "Community ancestry.",
        },
    )
    assert without_coefficient.status_code == 200
    no_coefficient_summary = without_coefficient.json()[
        "consanguinity_summary"
    ]
    assert no_coefficient_summary["basis"] == "none"
    assert no_coefficient_summary["expected_parental_relatedness"] is None
    assert any(
        "Community ancestry." in sentence
        for sentence in no_coefficient_summary["interpretation"]
    )
    assert not any(
        "Consanguinity is reported as context only" in limitation
        for limitation in without_coefficient.json()["limitations"]
    )

    with_coefficient = _post(
        api_client,
        p1,
        p2,
        data={
            "relationship": "other",
            "user_inbreeding_coefficient": "0.125",
            "relationship_notes": "Family-reported.",
        },
    )
    assert with_coefficient.status_code == 200
    payload = with_coefficient.json()
    summary = payload["consanguinity_summary"]
    assert summary["basis"] == "user_supplied"
    assert summary["expected_offspring_inbreeding_coefficient"] == (
        pytest.approx(0.125)
    )
    assert summary["expected_parental_relatedness"] == pytest.approx(0.25)
    assert any(
        "provided by the user and is unverified" in caveat
        for caveat in summary["caveats"]
    )
    assert any(
        "Family-reported." in sentence
        for sentence in summary["interpretation"]
    )
    assert payload["findings"][0]["consanguinity_context"]
    assert any(
        "Consanguinity is reported as context only" in limitation
        for limitation in payload["limitations"]
    )


@pytest.mark.parametrize(
    ("field", "value", "expected_fragment"),
    [
        (
            "user_inbreeding_coefficient",
            "0.6",
            "user_inbreeding_coefficient",
        ),
        (
            "user_inbreeding_coefficient",
            "-0.1",
            "user_inbreeding_coefficient",
        ),
        (
            "user_inbreeding_coefficient",
            "abc",
            "user_inbreeding_coefficient",
        ),
        ("relationship_notes", "x" * 201, "relationship_notes"),
        ("relationship", "second_cousin_twice_removed", "relationship"),
    ],
)
def test_router_rejects_invalid_consanguinity_context_fields(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: str,
    expected_fragment: str,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    response = _post(
        api_client,
        _vcf_text([]),
        _vcf_text([]),
        data={field: value},
    )
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    assert expected_fragment in body["detail"]
    assert "Traceback" not in response.text
    assert "pydantic" not in body["detail"].lower()


# ---------------------------------------------------------------------------
# 9. Step 11: ROH fields and summaries through API
# ---------------------------------------------------------------------------


ROH_API_TARGET = ("7", 7_000_000, "G", "A")
ROH_API_NOTE = (
    "Homozygous qualifying variant located within one of this parent's "
    "runs of homozygosity; consistent with autozygosity. This is not a "
    "risk calculation."
)


def _roh_api_rows(
    *,
    start: int = 1_000_000,
    end: int = 12_000_000,
    step: int = 20_000,
    samples: tuple[str, ...] = ("SAMPLE",),
    genotypes: tuple[str, ...] | None = None,
) -> list[str]:
    """Build synthetic chr7 ROH rows for API tests."""

    rows: list[str] = []
    for index, position in enumerate(range(start, end + 1, step)):
        if genotypes is not None:
            row_genotypes = genotypes
        elif 5_000_000 <= position <= 9_000_000:
            row_genotypes = (
                "1/1" if position == ROH_API_TARGET[1] else "0/0",
            )
        elif position in {4_980_000, 4_990_000, 9_010_000, 9_020_000}:
            row_genotypes = ("0/1",)
        elif index % 4 == 0:
            row_genotypes = ("0/1",)
        else:
            row_genotypes = ("0/0",)
        rows.append(
            _variant_line(
                chrom="7",
                pos=position,
                ref="G",
                alt="A",
                samples=row_genotypes,
            )
        )
    return rows


def test_router_roh_end_to_end_with_candidate_and_side_by_side_note(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {ROH_API_TARGET: _annotation()},
    )
    rows = _roh_api_rows(
        start=1_000_000,
        end=60_000_000,
        step=10_000,
    )
    vcf = _vcf_text(rows)
    response = _post(
        api_client,
        vcf,
        vcf,
        data={"relationship": "first_cousin"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["roh_computed"] is True
    assert len(payload["roh_summaries"]) == 2
    for summary, parent in zip(
        payload["roh_summaries"],
        ("parent1", "parent2"),
    ):
        assert summary["parent"] == parent
        assert summary["sample_name"] == "SAMPLE"
        assert summary["genome_build"] == "GRCh38"
        assert summary["length_source"] == "reference_table"
        assert summary["data_sufficient"] is True
        assert summary["sites_kept"] == 5901
        assert summary["n_runs"] == 1
        assert summary["total_roh_bp"] == 4_000_001
        run = summary["runs"][0]
        assert (
            run["chromosome"],
            run["start"],
            run["end"],
            run["length_bp"],
            run["n_sites"],
            run["n_het_tolerated"],
        ) == ("7", 5_000_000, 9_000_000, 4_000_001, 401, 0)
        assert summary["totals"]["total_roh_bp"] == 4_000_001
        assert summary["f_roh"] is not None
        assert summary["f_roh_text"] == f"{summary['f_roh']:.3f}"
        assert summary["candidates"][0]["variant_id"] == (
            "7:7000000:G:A"
        )
        assert summary["caveats"]
        assert "%" not in json.dumps(summary)

    finding = payload["findings"][0]
    assert finding["roh_context"] == [ROH_API_NOTE]
    assert any(
        "Runs of homozygosity describe each parent's own "
        "autozygosity and do not change calculated probabilities."
        == limitation
        for limitation in payload["limitations"]
    )
    side_by_side = [
        warning
        for warning in payload["warnings"]
        if "runs of homozygosity are separate evidence" in warning
    ]
    assert len(side_by_side) == 1
    assert "expected offspring inbreeding coefficient is 1/16" in (
        side_by_side[0]
    )
    assert "parent1 F_ROH" in side_by_side[0]
    assert "parent2 F_ROH" in side_by_side[0]
    assert "%" not in side_by_side[0]
    assert "%" not in json.dumps(payload["roh_summaries"])
    assert payload["risks"][0]["affected_probability"] == pytest.approx(
        1.0
    )


def test_router_roh_compute_flag_and_threshold_parameters(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {ROH_API_TARGET: _annotation()},
    )
    vcf = _vcf_text(_roh_api_rows())
    enabled = _post(api_client, vcf, vcf)
    assert enabled.status_code == 200
    enabled_payload = enabled.json()
    assert enabled_payload["roh_computed"] is True
    assert len(enabled_payload["roh_summaries"]) == 2
    enabled_probability = enabled_payload["risks"][0][
        "affected_probability"
    ]

    disabled = _post(
        api_client,
        vcf,
        vcf,
        data={"compute_roh": "false"},
    )
    assert disabled.status_code == 200
    disabled_payload = disabled.json()
    assert disabled_payload["roh_computed"] is False
    assert disabled_payload["roh_summaries"] == []
    assert disabled_payload["findings"][0]["roh_context"] == []
    assert not any(
        "Runs of homozygosity" in limitation
        for limitation in disabled_payload["limitations"]
    )
    assert disabled_payload["risks"][0][
        "affected_probability"
    ] == pytest.approx(enabled_probability)

    longer_min = _post(
        api_client,
        vcf,
        vcf,
        data={
            "roh_min_length_mb": "5",
            "roh_min_sites": "150",
        },
    )
    assert longer_min.status_code == 200
    longer_payload = longer_min.json()
    assert longer_payload["roh_computed"] is True
    for summary in longer_payload["roh_summaries"]:
        assert summary["parameters"]["min_length_bp"] == 5_000_000
        assert summary["parameters"]["min_sites"] == 150
        assert summary["runs"] == []
        assert summary["candidates"] == []
    assert longer_payload["findings"][0]["roh_context"] == []
    assert longer_payload["risks"][0][
        "affected_probability"
    ] == pytest.approx(enabled_probability)

    accepted_custom = _post(
        api_client,
        vcf,
        vcf,
        data={
            "roh_min_length_mb": "4",
            "roh_min_sites": "150",
        },
    )
    assert accepted_custom.status_code == 200
    custom_payload = accepted_custom.json()
    for summary in custom_payload["roh_summaries"]:
        assert summary["parameters"]["min_length_bp"] == 4_000_000
        assert summary["parameters"]["min_sites"] == 150
        assert len(summary["runs"]) == 1
        assert summary["runs"][0]["n_sites"] == 201
    assert custom_payload["findings"][0]["roh_context"] == [
        ROH_API_NOTE
    ]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("compute_roh", "maybe"),
        ("roh_min_length_mb", "0.4"),
        ("roh_min_length_mb", "10.1"),
        ("roh_min_length_mb", "abc"),
        ("roh_min_sites", "4"),
        ("roh_min_sites", "1001"),
        ("roh_min_sites", "abc"),
    ],
)
def test_router_rejects_invalid_roh_fields(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: str,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    response = _post(
        api_client,
        _vcf_text([]),
        _vcf_text([]),
        data={field: value},
    )
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    assert field in body["detail"]
    assert "Traceback" not in response.text
    assert "pydantic" not in body["detail"].lower()


def test_router_roh_respects_per_parent_sample_selection(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {},
    )
    rows: list[str] = []
    for index, position in enumerate(
        range(1_000_000, 12_000_001, 20_000)
    ):
        if 5_000_000 <= position <= 9_000_000:
            s1_genotype = (
                "1/1" if position == ROH_API_TARGET[1] else "0/0"
            )
        elif position in {4_980_000, 9_020_000}:
            s1_genotype = "0/1"
        elif index % 4 == 0:
            s1_genotype = "0/1"
        else:
            s1_genotype = "0/0"
        s2_genotype = "0/1" if index % 4 == 0 else "0/0"
        rows.append(
            _variant_line(
                chrom="7",
                pos=position,
                ref="G",
                alt="A",
                samples=(s1_genotype, s2_genotype),
            )
        )
    vcf = _vcf_text(rows, samples=("S1", "S2"))
    response = _post(
        api_client,
        vcf,
        vcf,
        data={
            "parent1_sample": "S2",
            "parent2_sample": "S1",
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["roh_computed"] is True
    summaries = payload["roh_summaries"]
    assert [summary["sample_name"] for summary in summaries] == [
        "S2",
        "S1",
    ]
    assert [summary["parameters"]["sample"] for summary in summaries] == [
        "S2",
        "S1",
    ]
    assert summaries[0]["sites_kept"] == 551
    assert summaries[0]["runs"] == []
    assert summaries[1]["sites_kept"] == 551
    assert len(summaries[1]["runs"]) == 1
    run = summaries[1]["runs"][0]
    assert (
        run["chromosome"],
        run["start"],
        run["end"],
        run["n_sites"],
    ) == ("7", 5_000_000, 9_000_000, 201)


def test_router_roh_failure_is_non_fatal_with_warning(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {ROH_API_TARGET: _annotation()},
    )

    def exploding_read(*args, **kwargs):
        raise RuntimeError("synthetic ROH failure")

    monkeypatch.setattr(
        service_module,
        "read_roh_sites",
        exploding_read,
    )
    vcf = _vcf_text(_roh_api_rows())
    response = _post(api_client, vcf, vcf)
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "completed"
    assert payload["roh_computed"] is False
    assert payload["roh_summaries"] == []
    assert payload["findings"]
    assert any(
        "ROH analysis failed for parent1: RuntimeError: "
        "synthetic ROH failure" in warning
        for warning in payload["warnings"]
    )
    assert any(
        "ROH analysis failed for parent2: RuntimeError: "
        "synthetic ROH failure" in warning
        for warning in payload["warnings"]
    )
    assert payload["risks"][0]["affected_probability"] == pytest.approx(
        1.0
    )


# ---------------------------------------------------------------------------
# 10. Step 10: Bayesian carrier priors and frequency status via API
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "A" * 51,
        "European;drop",
        "A/B",
        "A.B",
        "Europe\u00e9en",
    ],
)
def test_router_population_invalid_returns_422(
    api_client: TestClient,
    value: str,
) -> None:
    response = _post(
        api_client,
        _vcf_text([]),
        _vcf_text([]),
        data={"population": value},
    )
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    assert "population" in body["detail"]
    assert "Traceback" not in response.text


def test_router_bayesian_estimates_are_additive_and_do_not_change_risks(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
    tmp_path: Path,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    monkeypatch.delenv("GENEGUARD_CARRIER_FREQUENCIES", raising=False)
    p1 = _vcf_text([_variant_line()])
    p2 = _vcf_text([])

    legacy = _post(api_client, p1, p2)
    assert legacy.status_code == 200
    legacy_payload = legacy.json()
    assert legacy_payload["risks"] == []
    assert legacy_payload["estimated_risks"] == []
    assert legacy_payload["bayesian_estimates_computed"] is False
    assert legacy_payload["carrier_frequency_source"] is None

    freq_dir = tmp_path / "private_freq_dir"
    freq_dir.mkdir()
    freq_path = freq_dir / "api_freqs.csv"
    freq_path.write_text(
        "gene,population,carrier_frequency,source,version,"
        "detection_rate\n"
        "CFTR,European,0.04,gnomAD,2026.1,0.9\n",
        encoding="utf-8",
    )
    monkeypatch.setenv(
        "GENEGUARD_CARRIER_FREQUENCIES",
        str(freq_path),
    )
    response = _post(
        api_client,
        p1,
        p2,
        data={"population": "European"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["risks"] == []
    assert payload["shared_risk_count"] == 0
    assert payload["interventions"] == []
    assert payload["bayesian_estimates_computed"] is True
    assert payload["carrier_frequency_source"] == (
        "api_freqs.csv (version 2026.1)"
    )
    assert len(payload["estimated_risks"]) == 1
    estimate = payload["estimated_risks"][0]
    assert estimate["finding_id"] == "parent_only:CFTR:7:117199644:G:A"
    assert estimate["scenario"] == "population_prior"
    assert estimate["affected_probability"] == pytest.approx(0.01)
    assert estimate["carrier_probability"] == pytest.approx(0.5)
    assert estimate["unaffected_probability"] == pytest.approx(0.49)
    assert estimate["headline_caveat"]
    finding = payload["findings"][0]
    assert len(finding["bayesian_estimates"]) == 1
    assert finding["eligibility"] == "not_calculable"
    assert finding["reason_code"] == "other_parent_status_unknown"
    assert payload["risks"] == []
    assert str(tmp_path) not in response.text
    assert "private_freq_dir" not in response.text

    repeated = _post(
        api_client,
        p1,
        p2,
        data={"population": "European"},
    )
    assert repeated.status_code == 200
    assert repeated.json() == payload


def test_router_annotation_status_includes_carrier_frequency_configuration(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    monkeypatch.delenv("GENEGUARD_CARRIER_FREQUENCIES", raising=False)
    unset = api_client.get("/consanguinity/annotation-status")
    assert unset.status_code == 200
    assert unset.json()["carrier_frequencies"] == {
        "configured": False,
        "file_name": None,
        "versions": [],
        "row_count": 0,
        "population_count": 0,
        "error": None,
    }

    secret_dir = tmp_path / "private_status_dir"
    secret_dir.mkdir()
    freq_path = secret_dir / "status_freqs.csv"
    freq_path.write_text(
        "gene,population,carrier_frequency,source,version\n"
        "CFTR,European,0.04,gnomAD,2026.1\n"
        "HBB,African,0.01,gnomAD,2026.1\n",
        encoding="utf-8",
    )
    monkeypatch.setenv(
        "GENEGUARD_CARRIER_FREQUENCIES",
        str(freq_path),
    )
    configured = api_client.get("/consanguinity/annotation-status")
    assert configured.status_code == 200
    payload = configured.json()
    assert payload["carrier_frequencies"] == {
        "configured": True,
        "file_name": "status_freqs.csv",
        "versions": ["2026.1"],
        "row_count": 2,
        "population_count": 2,
        "error": None,
    }
    assert str(tmp_path) not in configured.text
    assert "private_status_dir" not in configured.text

    missing = secret_dir / "missing_status_freqs.csv"
    monkeypatch.setenv(
        "GENEGUARD_CARRIER_FREQUENCIES",
        str(missing),
    )
    missing_response = api_client.get(
        "/consanguinity/annotation-status"
    )
    assert missing_response.status_code == 200
    missing_payload = missing_response.json()
    assert missing_payload["carrier_frequencies"]["configured"] is True
    assert missing_payload["carrier_frequencies"]["file_name"] == (
        "missing_status_freqs.csv"
    )
    assert missing_payload["carrier_frequencies"]["error"]
    assert str(tmp_path) not in missing_response.text
    assert "private_status_dir" not in missing_response.text


# ---------------------------------------------------------------------------
# 11. Step 12a HTML report endpoint
# ---------------------------------------------------------------------------


_REPORT_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; "
    "base-uri 'none'; form-action 'none'"
)


def test_router_report_returns_html_with_security_headers_and_download(
    api_client: TestClient,
) -> None:
    payload = {
        "status": "completed",
        "assessment_id": "assess-api-report",
        "unclassified_variant_count": 2,
        "warnings": ["API warning marker"],
    }
    response = api_client.post(
        "/consanguinity/report",
        json=payload,
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["content-security-policy"] == _REPORT_CSP
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert "content-disposition" not in response.headers
    assert response.text.startswith("<!DOCTYPE html>")
    assert "assess-api-report" in response.text
    assert "API warning marker" in response.text
    assert "Topics to discuss with a clinical geneticist" in response.text
    assert "<script" not in response.text.lower()

    download = api_client.post(
        "/consanguinity/report?download=true",
        json=payload,
    )
    assert download.status_code == 200
    assert download.headers["content-disposition"] == (
        'attachment; filename="geneguard_module4_report.html"'
    )
    assert download.headers["content-security-policy"] == _REPORT_CSP
    assert download.headers["x-content-type-options"] == "nosniff"
    assert download.headers["cache-control"] == "no-store"
    assert download.text.startswith("<!DOCTYPE html>")
    assert "assess-api-report" in download.text

    no_download = api_client.post(
        "/consanguinity/report?download=false",
        json=payload,
    )
    assert no_download.status_code == 200
    assert "content-disposition" not in no_download.headers


def test_router_report_attribution_uses_index_metadata_date(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    index = build_synthetic_index(
        tmp_path,
        [clinvar_row()],
        gene_disorders=[
            {
                "orpha_code": "558",
                "associations": [
                    {
                        "type": (
                            "Disease-causing germline mutation(s) in"
                        ),
                        "symbols": ["CFTR"],
                    }
                ],
            }
        ],
        inheritance_disorders=[
            {
                "orpha_code": "558",
                "inheritance": ["Autosomal recessive"],
            }
        ],
        index_name="report_attribution_index.sqlite",
    )
    monkeypatch.setenv(
        "GENEGUARD_REFERENCE_INDEX",
        str(index.index_path),
    )
    response = api_client.post(
        "/consanguinity/report",
        json={"status": "completed"},
    )
    assert response.status_code == 200
    expected_date = index.info.indexed_at[:10]
    assert (
        f"Data are taken from a local index built on {expected_date}."
        in response.text
    )
    assert "https://" not in response.text.lower()
    assert "https&#58;//www.ncbi.nlm.nih.gov/clinvar/" in response.text
    assert "https&#58;//www.orphadata.com" in response.text

    missing_index = tmp_path / "missing_report_attribution.sqlite"
    monkeypatch.setenv(
        "GENEGUARD_REFERENCE_INDEX",
        str(missing_index),
    )
    missing = api_client.post(
        "/consanguinity/report",
        json={"status": "completed"},
    )
    assert missing.status_code == 200
    assert "Data are taken from a local index." in missing.text
    assert f"built on {expected_date}" not in missing.text


def test_router_report_rejects_invalid_json_and_schema_safely(
    api_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    json_marker = "REPORT_JSON_SECRET_MARKER"
    invalid_json = b'{"status": "' + json_marker.encode("utf-8") + b'"'
    with caplog.at_level(
        logging.INFO,
        logger="app.modules.consanguinity.router",
    ):
        invalid_response = api_client.post(
            "/consanguinity/report",
            content=invalid_json,
            headers={"content-type": "application/json"},
        )
    assert invalid_response.status_code == 422
    assert invalid_response.json() == {
        "detail": (
            "Invalid report request: request body must be valid JSON."
        )
    }
    assert json_marker not in invalid_response.text
    assert json_marker not in caplog.text
    assert "Traceback" not in invalid_response.text

    schema_marker = "REPORT_SCHEMA_SECRET_MARKER"
    invalid_schema = api_client.post(
        "/consanguinity/report",
        json={
            "status": "completed",
            "risks": [{"gene": schema_marker}],
        },
    )
    assert invalid_schema.status_code == 422
    assert invalid_schema.json() == {
        "detail": (
            "Invalid report request: body does not match the "
            "assessment response schema."
        )
    }
    assert schema_marker not in invalid_schema.text
    assert "Traceback" not in invalid_schema.text

    scalar = api_client.post(
        "/consanguinity/report",
        json=[schema_marker],
    )
    assert scalar.status_code == 422
    assert scalar.json() == {
        "detail": "Invalid report request: JSON body must be an object."
    }
    assert schema_marker not in scalar.text

    empty = api_client.post(
        "/consanguinity/report",
        content=b"",
        headers={"content-type": "application/json"},
    )
    assert empty.status_code == 422
    assert empty.json() == {
        "detail": (
            "Invalid report request: request body must be JSON."
        )
    }

    bad_utf8 = api_client.post(
        "/consanguinity/report",
        content=b"\xff\xfe",
        headers={"content-type": "application/json"},
    )
    assert bad_utf8.status_code == 422
    assert bad_utf8.json() == {
        "detail": (
            "Invalid report request: request body must be valid JSON."
        )
    }


def test_router_report_rejects_oversize_body_with_413(
    api_client: TestClient,
) -> None:
    oversize = b'{"status":"' + (b"A" * (2 * 1024 * 1024)) + b'"}'
    response = api_client.post(
        "/consanguinity/report",
        content=oversize,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json() == {
        "detail": "Report request body exceeds the 2 MB limit."
    }


def test_router_report_leaves_temp_files_untouched_and_legacy_still_works(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_provider_cls,
    tmp_path: Path,
) -> None:
    _configure_live_provider(
        monkeypatch,
        fake_provider_cls,
        {CFTR: _annotation()},
    )
    real_named_temp = tempfile.NamedTemporaryFile
    calls: list[dict[str, Any]] = []

    def tracking_named_temp(*args, **kwargs):
        kwargs["dir"] = str(tmp_path)
        calls.append(dict(kwargs))
        return real_named_temp(*args, **kwargs)

    monkeypatch.setattr(
        router_module.tempfile,
        "NamedTemporaryFile",
        tracking_named_temp,
    )

    report = api_client.post(
        "/consanguinity/report",
        json={
            "status": "completed",
            "assessment_id": "stateless-report-marker",
        },
    )
    assert report.status_code == 200
    assert "stateless-report-marker" in report.text
    assert calls == []
    assert list(tmp_path.iterdir()) == []

    vcf = _vcf_text([_variant_line()])
    legacy = _post(api_client, vcf, vcf)
    assert legacy.status_code == 200
    assert len(legacy.json()["risks"]) == 1
    assert calls
    assert all(
        kwargs.get("dir") == str(tmp_path) for kwargs in calls
    )
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------------------
# 12. Step 12b: grounded explanation endpoint
# ---------------------------------------------------------------------------


def _explain_payload() -> dict[str, Any]:
    return {
        "status": "completed",
        "findings": [
            {
                "finding_id": "finding-explain-api",
                "finding_type": "shared_variant",
                "gene": "CFTR",
                "condition": "Cystic fibrosis",
                "inheritance": "autosomal_recessive",
                "parent1_status": "carrier",
                "parent2_status": "carrier",
                "eligibility": "eligible",
                "reason_code": "calculated",
                "reason": "Grounded reason marker for API.",
                "calculation": {
                    "affected_probability": 0.25,
                    "carrier_probability": 0.5,
                    "unaffected_probability": 0.25,
                },
            }
        ],
    }


class _RouterFakeProvider:
    def __init__(self, output: str = "", error: Exception | None = None):
        self.output = output
        self.error = error
        self.calls: list[tuple[str, str]] = []

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        if self.error is not None:
            raise self.error
        return self.output


def test_router_explain_template_when_disabled_with_security_headers(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.consanguinity import explanation as explanation_module

    monkeypatch.delenv("GENEGUARD_LLM_ENABLED", raising=False)
    monkeypatch.setattr(
        explanation_module,
        "_llm_provider",
        explanation_module.NullProvider(),
    )
    response = api_client.post(
        "/consanguinity/explain",
        json=_explain_payload(),
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["content-security-policy"] == _REPORT_CSP
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert set(body) == {
        "text",
        "method",
        "validated",
        "problems",
        "provider_error",
    }
    assert body["method"] == "template"
    assert body["validated"] is True
    assert body["provider_error"] is None
    assert "CFTR" in body["text"]
    assert "Grounded reason marker for API." in body["text"]
    assert "clinical geneticist" in body["text"]
    assert "each pregnancy" in body["text"]
    assert any(
        "disabled" in problem.lower() for problem in body["problems"]
    )

    monkeypatch.setenv("GENEGUARD_LLM_ENABLED", "1")
    still_null = api_client.post(
        "/consanguinity/explain",
        json=_explain_payload(),
    )
    assert still_null.status_code == 200
    assert still_null.json()["method"] == "template"


def test_router_explain_uses_registered_provider_when_enabled(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.consanguinity import explanation as explanation_module

    monkeypatch.setenv("GENEGUARD_LLM_ENABLED", "1")
    provider = _RouterFakeProvider(
        "CFTR was assessed with an affected probability of 25%."
    )
    monkeypatch.setattr(explanation_module, "_llm_provider", provider)
    response = api_client.post(
        "/consanguinity/explain",
        json=_explain_payload(),
    )
    assert response.status_code == 200
    assert response.headers["content-security-policy"] == _REPORT_CSP
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body == {
        "text": (
            "CFTR was assessed with an affected probability of 25%."
        ),
        "method": "llm",
        "validated": True,
        "problems": [],
        "provider_error": None,
    }
    assert len(provider.calls) == 1
    system_prompt, user_prompt = provider.calls[0]
    assert system_prompt == explanation_module.SYSTEM_PROMPT
    assert '"gene": "CFTR"' in user_prompt
    assert "Grounded reason marker for API." in user_prompt


def test_router_explain_invalid_llm_output_and_provider_error_fall_back(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.consanguinity import explanation as explanation_module

    monkeypatch.setenv("GENEGUARD_LLM_ENABLED", "1")
    bad = _RouterFakeProvider("There is a 73% chance.")
    monkeypatch.setattr(explanation_module, "_llm_provider", bad)
    bad_response = api_client.post(
        "/consanguinity/explain",
        json=_explain_payload(),
    )
    assert bad_response.status_code == 200
    bad_body = bad_response.json()
    assert bad_body["method"] == "template"
    assert bad_body["validated"] is True
    assert any("73%" in problem for problem in bad_body["problems"])
    assert "73%" not in bad_body["text"]

    secret = "ROUTER_PROVIDER_SECRET_TOKEN"
    failing = _RouterFakeProvider(error=RuntimeError(secret))
    monkeypatch.setattr(explanation_module, "_llm_provider", failing)
    error_response = api_client.post(
        "/consanguinity/explain",
        json=_explain_payload(),
    )
    assert error_response.status_code == 200
    error_body = error_response.json()
    assert error_body["method"] == "template"
    assert error_body["provider_error"] == (
        "LLM provider failed; deterministic template used."
    )
    assert secret not in error_response.text
    assert "Traceback" not in error_response.text


def test_router_explain_rejects_invalid_json_and_schema_safely(
    api_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    json_marker = "EXPLAIN_JSON_SECRET_MARKER"
    invalid_json = b'{"status": "' + json_marker.encode("utf-8") + b'"'
    with caplog.at_level(
        logging.INFO,
        logger="app.modules.consanguinity.router",
    ):
        invalid_response = api_client.post(
            "/consanguinity/explain",
            content=invalid_json,
            headers={"content-type": "application/json"},
        )
    assert invalid_response.status_code == 422
    assert invalid_response.json() == {
        "detail": (
            "Invalid explanation request: request body must be valid JSON."
        )
    }
    assert json_marker not in invalid_response.text
    assert json_marker not in caplog.text
    assert "Traceback" not in invalid_response.text

    schema_marker = "EXPLAIN_SCHEMA_SECRET_MARKER"
    invalid_schema = api_client.post(
        "/consanguinity/explain",
        json={"status": "completed", "risks": [{"gene": schema_marker}]},
    )
    assert invalid_schema.status_code == 422
    assert invalid_schema.json() == {
        "detail": (
            "Invalid explanation request: body does not match the "
            "assessment response schema."
        )
    }
    assert schema_marker not in invalid_schema.text

    scalar = api_client.post(
        "/consanguinity/explain",
        json=[schema_marker],
    )
    assert scalar.status_code == 422
    assert scalar.json() == {
        "detail": (
            "Invalid explanation request: JSON body must be an object."
        )
    }
    assert schema_marker not in scalar.text

    empty = api_client.post(
        "/consanguinity/explain",
        content=b"",
        headers={"content-type": "application/json"},
    )
    assert empty.status_code == 422
    assert empty.json() == {
        "detail": (
            "Invalid explanation request: request body must be JSON."
        )
    }

    bad_utf8 = api_client.post(
        "/consanguinity/explain",
        content=b"\xff\xfe",
        headers={"content-type": "application/json"},
    )
    assert bad_utf8.status_code == 422
    assert bad_utf8.json() == {
        "detail": (
            "Invalid explanation request: request body must be valid JSON."
        )
    }

    oversize = b'{"status":"' + (b"A" * (2 * 1024 * 1024)) + b'"}'
    too_large = api_client.post(
        "/consanguinity/explain",
        content=oversize,
        headers={"content-type": "application/json"},
    )
    assert too_large.status_code == 413
    assert too_large.json() == {
        "detail": "Explanation request body exceeds the 2 MB limit."
    }


def test_router_annotation_status_includes_llm_enabled_flag(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.consanguinity import explanation as explanation_module

    monkeypatch.delenv("GENEGUARD_REFERENCE_INDEX", raising=False)
    monkeypatch.delenv("GENEGUARD_ALLOW_LIVE_CLINVAR", raising=False)
    monkeypatch.delenv("GENEGUARD_LLM_ENABLED", raising=False)
    monkeypatch.setattr(
        explanation_module,
        "_llm_provider",
        explanation_module.NullProvider(),
    )
    disabled = api_client.get("/consanguinity/annotation-status")
    assert disabled.status_code == 200
    assert disabled.json()["llm_enabled"] is False

    monkeypatch.setenv("GENEGUARD_LLM_ENABLED", "1")
    env_only = api_client.get("/consanguinity/annotation-status")
    assert env_only.status_code == 200
    assert env_only.json()["llm_enabled"] is False

    monkeypatch.setattr(
        explanation_module,
        "_llm_provider",
        _RouterFakeProvider("CFTR is explained."),
    )
    enabled = api_client.get("/consanguinity/annotation-status")
    assert enabled.status_code == 200
    assert enabled.json()["llm_enabled"] is True

    monkeypatch.delenv("GENEGUARD_LLM_ENABLED", raising=False)
    provider_only = api_client.get("/consanguinity/annotation-status")
    assert provider_only.status_code == 200
    assert provider_only.json()["llm_enabled"] is False
