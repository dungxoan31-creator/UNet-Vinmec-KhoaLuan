"""Comprehensive Unit and Integration Tests for AI + LLM Assessment Autofill (V1)."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    Base,
    FacilityModel,
    ImageModel,
    PatientModel,
    PredictionModel,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
    lay_db,
)
from backend.services.assessment_suggestion_service import (
    VALID_IOTA_MORPHOLOGY_VALUES,
    VALID_ORADS_VALUES,
    evaluate_clinical_morphology,
    evaluate_clinical_orads,
)
from backend.services.llm_assessment_service import (
    build_sanitized_llm_payload,
    draft_clinical_notes,
    generate_template_notes,
    validate_llm_notes,
)

# =========================================================================
# Unit Tests: LLM Service & Sanitization
# =========================================================================

def test_build_sanitized_llm_payload():
    meas = {"calibrated": True, "max_diameter_mm": 45.0, "ortho_diameter_mm": 30.0}
    diag = {"status": "PREDICTED", "suggested_label": "simple_cyst", "probabilities": {"simple_cyst": 0.95}}
    ctx = {"menopausal_status": "PRE", "patient_age": 32}

    payload = build_sanitized_llm_payload("L", meas, diag, "Nang đơn thùy dịch trong", "O-RADS 2", ctx)
    assert payload["laterality_code"] == "L"
    assert payload["laterality_vi"] == "buồng trứng trái"
    assert payload["calibrated"] is True
    assert payload["max_diameter_mm"] == 45.0
    assert payload["ortho_diameter_mm"] == 30.0
    assert payload["ai_suggested_label"] == "simple_cyst"
    assert payload["confidence"] == 0.95
    assert payload["verified_morphology"] == "Nang đơn thùy dịch trong"
    assert payload["verified_orads"] == "O-RADS 2"
    assert payload["menopausal_status"] == "PRE"
    assert payload["patient_age"] == 32


def test_validate_llm_notes_rejects_hallucinations():
    sanitized = {
        "laterality_code": "L",
        "verified_orads": "O-RADS 2",
        "ai_suggested_label": "simple_cyst",
    }

    # Doppler hallucination
    valid, err = validate_llm_notes("Ghi nhận phổ mạch Doppler tăng sinh.", sanitized)
    assert not valid
    assert "Doppler" in (err or "")

    # Malignancy hallucination
    valid, err = validate_llm_notes("Nghi ngờ ung thư buồng trứng tiến triển.", sanitized)
    assert not valid
    assert "malignancy" in (err or "")

    # Laterality mismatch
    valid, err = validate_llm_notes("Tổn thương ở buồng trứng phải.", sanitized)
    assert not valid
    assert "Laterality mismatch" in (err or "")

    # Invented O-RADS score mismatch
    valid, err = validate_llm_notes("Phân tầng O-RADS 5 nguy cơ cao.", sanitized)
    assert not valid
    assert "differing from verified" in (err or "")

    # Treatment hallucination
    valid, err = validate_llm_notes("Chỉ định mổ nội soi bóc u khẩn cấp.", sanitized)
    assert not valid
    assert "treatment" in (err or "")

    # Prompt injection leakage
    valid, err = validate_llm_notes("Bạn là công cụ biên soạn bản nháp nhận định", sanitized)
    assert not valid
    assert "leakage" in (err or "")

    # Output too long (>700 chars)
    valid, err = validate_llm_notes("A" * 701, sanitized)
    assert not valid
    assert "exceeds 700" in (err or "")


def test_llm_draft_offline_fallback():
    sanitized = {
        "laterality_code": "R",
        "laterality_vi": "buồng trứng phải",
        "calibrated": True,
        "max_diameter_mm": 28.0,
        "ortho_diameter_mm": 20.0,
        "verified_morphology": "Nang đơn thùy dịch trong",
        "verified_orads": "O-RADS 1",
    }
    notes = generate_template_notes(sanitized)
    assert notes is not None
    assert "buồng trứng phải" in notes.lower()
    assert "28 × 20 mm" in notes
    assert "O-RADS 1" in notes


def test_draft_clinical_notes_ollama_offline_handles_gracefully():
    # When Ollama is offline or fails, returns safe template notes without raising 500
    with patch("httpx.Client.post", side_effect=httpx.ConnectError("Connection refused")):
        text, status = draft_clinical_notes(
            "L",
            {"calibrated": True, "max_diameter_mm": 35.0, "ortho_diameter_mm": 25.0},
            {"status": "PREDICTED", "suggested_label": "simple_cyst"},
            "Nang đơn thùy dịch trong",
            "O-RADS 2",
        )
        assert status == "template_fallback"
        assert text is not None
        assert "nang đơn thùy, dịch trống âm" in text
        assert "35 × 25 mm" in text


def test_draft_clinical_notes_logs_ollama_load_failure_and_falls_back(monkeypatch, caplog):
    # Ollama answers 500 when llama-server cannot load the model (seen on 2026-11-27 with
    # host RAM exhausted); the draft must fall back safely and the cause must be logged.
    from backend.services import llm_assessment_service

    monkeypatch.setattr(llm_assessment_service, "ASSESSMENT_LLM_ENABLED", True)
    monkeypatch.setattr(llm_assessment_service, "ASSESSMENT_LLM_PROVIDER", "ollama")
    generate_calls = []

    def ollama(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": llm_assessment_service.ASSESSMENT_LLM_MODEL}]})
        generate_calls.append(request)
        return httpx.Response(500, json={"error": "llama-server reported out-of-memory during startup"})

    caplog.set_level("WARNING", logger="backend.services.llm_assessment_service")
    with httpx.Client(transport=httpx.MockTransport(ollama)) as client:
        text, status = draft_clinical_notes(
            "L",
            {"calibrated": True, "max_diameter_mm": 35.0, "ortho_diameter_mm": 25.0},
            {"status": "PREDICTED", "suggested_label": "simple_cyst"},
            "Nang đơn thùy dịch trong",
            "O-RADS 2",
            client=client,
        )
    assert status == "template_fallback"
    assert text and "35 × 25 mm" in text
    assert len(generate_calls) == 1
    assert "HTTP 500" in caplog.text and "out-of-memory" in caplog.text


def test_unknown_menopause_with_unconfirmed_right_slice_does_not_accept_ollama_hallucination():
    payload = build_sanitized_llm_payload("R", None, None, None, None, findings={"region_count": 13})
    invented = "Buồng trứng phải sau mãn kinh có 13 cấu trúc."
    assert not validate_llm_notes(invented, payload)[0]
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
        "models": [],
    } if request.url.path == "/api/tags" else {
        "response": json.dumps({"findings": invented, "diagnostic_impression": ""}),
    }))
    with httpx.Client(transport=transport) as client:
        notes, status = draft_clinical_notes(
            "R", None, None, None, None, findings={"region_count": 13}, client=client,
        )
    assert status == "template_fallback"
    assert notes == "Trên lát cắt ghi nhận 13 cấu trúc."


def test_notes_use_confirmed_pcom_description_only_with_a_known_side():
    features = ["Hình thái buồng trứng đa nang"]
    data = {"echo_features": features, "physician_pcom_confirmed": True}
    unconfirmed = build_sanitized_llm_payload("R", None, None, None, None, findings={"echo_features": features})
    assert not validate_llm_notes("Buồng trứng phải có hình thái đa nang.", unconfirmed)[0]
    assert generate_template_notes(unconfirmed) is None
    assert draft_clinical_notes("R", None, None, None, None, findings=data) == (
        "Buồng trứng phải có hình thái đa nang.", "suggested",
    )
    confirmed = build_sanitized_llm_payload("R", None, None, None, None, findings=data)
    assert not validate_llm_notes("Buồng trứng phải có hội chứng buồng trứng đa nang.", confirmed)[0]
    assert not validate_llm_notes("Buồng trứng phải có tổn thương dạng nang đa thùy.", confirmed)[0]
    assert draft_clinical_notes(None, None, None, None, None, findings=data) == (None, "insufficient_data")


@pytest.mark.parametrize(("recorded", "draft", "accepted"), [
    ("PRE", "Buồng trứng phải sau mãn kinh.", False),
    ("POST", "Buồng trứng phải tiền mãn kinh.", False),
    ("POST", "Buồng trứng phải sau mãn kinh.", True),
    (None, "Buồng trứng phải hậu mãn kinh.", False),
])
def test_menopause_wording_must_match_explicit_context(recorded, draft, accepted):
    payload = build_sanitized_llm_payload("R", None, None, None, None, patient_context={"menopausal_status": recorded})
    assert validate_llm_notes(draft, payload)[0] is accepted


def test_draft_clinical_notes_ollama_mock_success():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "response": json.dumps({"notes": "Nang dịch trong đơn thùy buồng trứng trái, kích thước 35x25 mm. O-RADS 2."})
    }
    with patch("httpx.Client.post", return_value=mock_resp):
        text, status = draft_clinical_notes(
            "L",
            {"calibrated": True, "max_diameter_mm": 35.0, "ortho_diameter_mm": 25.0},
            {"status": "PREDICTED", "suggested_label": "simple_cyst"},
            "Nang đơn thùy dịch trong",
            "O-RADS 2",
        )
        assert status == "suggested"
        assert text is not None
        assert "buồng trứng trái" in text
        assert "O-RADS 2" in text


def test_validate_llm_notes_rejects_ungrounded_numbers():
    sanitized = build_sanitized_llm_payload(
        "L", {"calibrated": True, "max_diameter_mm": 32.4, "ortho_diameter_mm": 21.0}, None, "Nang", "O-RADS 2"
    )
    assert validate_llm_notes("Nang 32,4 x 21 mm, D1 trên ảnh 2D. O-RADS 2.", sanitized) == (True, None)
    # Valid cm unit conversions (32.4 mm -> 3.24 cm or 3.2 cm) are grounded and accepted
    assert validate_llm_notes("Nang 3.2cm.", sanitized) == (True, None)
    assert validate_llm_notes("Nang 3.24 x 2.1 cm.", sanitized) == (True, None)
    # Ungrounded conversions or modified numbers must be rejected
    for wrong in ("Nang 32.4x22 mm.", "Nang 32.4×25 mm.", "Nang 32.4x21 mm, thể tích 7.4 ml.", "Nang 5.5cm."):
        ok, reason = validate_llm_notes(wrong, sanitized)
        assert not ok and "Ungrounded number" in reason
    template = generate_template_notes(sanitized)
    assert validate_llm_notes(template, sanitized) == (True, None)


def test_draft_falls_back_to_template_when_llm_changes_a_digit():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"response": json.dumps({"notes": "Nang buồng trứng trái 35x26 mm. O-RADS 2."})}
    with patch("httpx.Client.post", return_value=mock_resp):
        text, status = draft_clinical_notes(
            "L", {"calibrated": True, "max_diameter_mm": 35.0, "ortho_diameter_mm": 25.0},
            {"status": "PREDICTED", "suggested_label": "simple_cyst"}, "Nang đơn thùy dịch trong", "O-RADS 2",
        )
    assert status == "template_fallback"
    assert "35 × 25 mm" in text and "26" not in text


def test_validate_llm_notes_rejects_errors_seen_in_local_llm_drafts():
    # Each draft below was accepted by the earlier validator when produced by qwen2.5:1.5b.
    hgsc = {"status": "PREDICTED", "suggested_label": "high_grade_serous_cystadenocarcinoma"}
    uncal = build_sanitized_llm_payload(
        "L", {"calibrated": False, "max_diameter_mm": 112.0, "ortho_diameter_mm": 86.0}, hgsc, "Nang nhiều thùy", "O-RADS 5"
    )
    assert uncal["measurement_unit"] == "px"
    ok, reason = validate_llm_notes("Ghi nhận nang nhiều thùy, kích thước 112x86 mm. Phân tầng O-RADS 5.", uncal)
    assert not ok and "Unit mismatch" in reason
    assert validate_llm_notes("Nang nhiều thùy 11.2x8.6 cm.", uncal)[0] is False
    assert validate_llm_notes(generate_template_notes(uncal), uncal) == (True, None)

    unknown = build_sanitized_llm_payload(
        None, {"calibrated": True, "max_diameter_mm": 47.5, "ortho_diameter_mm": 31.2}, None, "Nang nhiều thùy", "O-RADS 3"
    )
    ok, reason = validate_llm_notes("Ghi nhận nang nhiều thùy trong buồng trứng trái, kích thước 47.5x31.2 mm.", unknown)
    assert not ok and "laterality is unknown" in reason
    assert validate_llm_notes("Ghi nhận nang nhiều thùy trong buồng trứng, kích thước 47.5x31.2 mm.", unknown) == (True, None)

    cal = build_sanitized_llm_payload(
        "R", {"calibrated": True, "max_diameter_mm": 112.0, "ortho_diameter_mm": 86.0}, hgsc, "Nang nhiều thùy có phần đặc", "O-RADS 5"
    )
    for wrong in (
        "Nang 112x86 mm. Phân tầng O-RADS 5, xác suất cao là ung thư tuyến tiền liệt.",
        "Nang 112x86 mm. Phân tầng O-RADS 5, xác suất cao là ung thư buồng trứng.",
    ):
        ok, reason = validate_llm_notes(wrong, cal)
        assert not ok and "cancer diagnosis" in reason
    for wrong in ("Nang 112x86 mm. Phân tầng O-RADS 5, xác nhận từ AI.", "Nang 112x86 mm, O-RADS 5, xác nhận nang nhiều thùy."):
        ok, reason = validate_llm_notes(wrong, cal)
        assert not ok and "Provenance" in reason
    assert validate_llm_notes("Nang 112x86 mm. O-RADS 5, cần bác sĩ xác nhận.", cal) == (True, None)
    ok, reason = validate_llm_notes("Nang 112x86 mm (chưa hiệu chuẩn). O-RADS 5.", cal)
    assert not ok and "Calibration mismatch" in reason
    ok, reason = validate_llm_notes("Nang 112x86 mm, AI đề xuất chấn thương巧克力.", cal)
    assert not ok and "non-Vietnamese" in reason
    # Uncalibrated draft where verified_orads is null must not mention O-RADS or claim "O-RADS chưa hiệu chuẩn"
    uncal_no_orads = build_sanitized_llm_payload(
        "L", {"calibrated": False, "max_diameter_mm": 112.0, "ortho_diameter_mm": 86.0}, None, "Nang đơn thùy", None
    )
    ok, reason = validate_llm_notes("Ghi nhận nang đơn thùy, kích thước 112x86 px (chưa hiệu chuẩn). Phân tầng O-RADS chưa hiệu chuẩn.", uncal_no_orads)
    assert not ok and ("rule-engine" in reason or "uncalibrated" in reason)
    ok, reason = validate_llm_notes("Ghi nhận nang đơn thùy, kích thước 112x86 px (chưa hiệu chuẩn). O-RADS 2.", uncal_no_orads)
    assert not ok and "without verified rule-engine" in reason
    # Pixel sizes never enter the clinical paragraph: the payload carries no uncalibrated numbers.
    ok, reason = validate_llm_notes("Ghi nhận cấu trúc dạng nang đơn thùy buồng trứng, kích thước 112x86 px (chưa hiệu chuẩn).", uncal_no_orads)
    assert not ok and "Ungrounded number" in reason
    assert validate_llm_notes("Ghi nhận cấu trúc dạng nang đơn thùy buồng trứng.", uncal_no_orads) == (True, None)

    # Risk wording tied to the rule-engine category stays allowed for this label.
    assert validate_llm_notes("Nang 112x86 mm buồng trứng phải. Phân tầng O-RADS 5, nguy cơ ác tính cao.", cal) == (True, None)


# =========================================================================
# Unit Tests: Clinical Rule Engine
# =========================================================================

def test_evaluate_clinical_morphology_strictly_from_verified_classifier():
    # Valid classifier
    valid_diag = {"status": "PREDICTED", "suggested_label": "simple_cyst", "probabilities": {"simple_cyst": 0.91}}
    res = evaluate_clinical_morphology(valid_diag)
    assert res["status"] == "suggested"
    assert res["value"] == "Nang đơn thùy dịch trong"
    assert res["value"] in VALID_IOTA_MORPHOLOGY_VALUES

    # A dermoid label does not establish locularity or solid parts: morphology stays unknown.
    teratoma = evaluate_clinical_morphology({"status": "PREDICTED", "suggested_label": "teratoma"})
    assert teratoma["value"] is None and teratoma["missing"] == ["observed_morphology_descriptors"]

    # Normal ovary must be withheld
    normal_diag = {"status": "PREDICTED", "suggested_label": "normal_ovary"}
    res_normal = evaluate_clinical_morphology(normal_diag)
    assert res_normal["status"] == "insufficient_data"
    assert res_normal["value"] is None

    # Abstain classifier
    abstain_diag = {"status": "ABSTAIN", "suggested_label": None}
    res_abstain = evaluate_clinical_morphology(abstain_diag)
    assert res_abstain["status"] == "insufficient_data"
    assert res_abstain["value"] is None

    # Missing classifier
    assert evaluate_clinical_morphology(None)["value"] is None


def test_evaluate_clinical_orads_rules():
    morph_valid = {"status": "suggested", "value": "Nang đơn thùy dịch trong"}
    diag = {"status": "PREDICTED", "suggested_label": "simple_cyst"}

    # Simple cyst <= 30 mm in premenopausal -> O-RADS 1
    meas_small = {"calibrated": True, "max_diameter_mm": 25.0}
    res_pre = evaluate_clinical_orads(morph_valid, diag, meas_small, {"menopausal_status": "PRE"})
    assert res_pre["value"] == "O-RADS 1"
    assert res_pre["value"] in VALID_ORADS_VALUES

    # Simple cyst <= 30 mm in postmenopausal -> O-RADS 2
    res_post = evaluate_clinical_orads(morph_valid, diag, meas_small, {"menopausal_status": "POST"})
    assert res_post["value"] == "O-RADS 2"

    # Simple cyst <= 30 mm missing menopausal status -> None (never guesses O-RADS 0)
    res_unknown = evaluate_clinical_orads(morph_valid, diag, meas_small, {"menopausal_status": "UNKNOWN"})
    assert res_unknown["value"] is None
    assert "menopausal_status" in res_unknown["missing"]

    # Simple cyst > 30 mm and < 100 mm -> O-RADS 2
    meas_med = {"calibrated": True, "max_diameter_mm": 50.0}
    res_med = evaluate_clinical_orads(morph_valid, diag, meas_med, {"menopausal_status": "PRE"})
    assert res_med["value"] == "O-RADS 2"

    # Simple cyst >= 100 mm -> O-RADS 3
    meas_large = {"calibrated": True, "max_diameter_mm": 105.0}
    res_large = evaluate_clinical_orads(morph_valid, diag, meas_large, {"menopausal_status": "PRE"})
    assert res_large["value"] == "O-RADS 3"

    # Uncalibrated caliper -> size-dependent O-RADS must remain None
    meas_uncal = {"calibrated": False, "max_diameter_mm": 50.0}
    res_uncal = evaluate_clinical_orads(morph_valid, diag, meas_uncal, {"menopausal_status": "PRE"})
    assert res_uncal["value"] is None
    assert "calibrated_max_diameter_mm" in res_uncal["missing"]

    # Fixed risk category: high grade serous adenocarcinoma -> O-RADS 5
    diag_cancer = {"status": "PREDICTED", "suggested_label": "high_grade_serous_cystadenocarcinoma"}
    res_cancer = evaluate_clinical_orads(morph_valid, diag_cancer, meas_uncal, {})
    assert res_cancer["value"] == "O-RADS 5"


# =========================================================================
# Integration Tests: Endpoint /api/v1/cases/{case_id}/assessment-suggestions
# =========================================================================

@pytest.fixture
def v1_test_env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-secret-at-least-32-chars-long-12345")
    db_path = tmp_path / "assessment_v1_test.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        fac = FacilityModel(
            id="FAC-V1-1",
            name="Vinmec Central Park",
            facility_code="VC-CP",
            is_active=True,
        )
        doctor_assigned = UserModel(
            id="doc-v1-assigned",
            full_name="Bác sĩ Phụ trách",
            role="DOCTOR",
            facility_id="FAC-V1-1",
            is_active=True,
        )
        doctor_other = UserModel(
            id="doc-v1-other",
            full_name="Bác sĩ Khác",
            role="DOCTOR",
            facility_id="FAC-V1-1",
            is_active=True,
        )
        role_grant1 = UserRoleGrantModel(user_id="doc-v1-assigned", role="DOCTOR")
        role_grant2 = UserRoleGrantModel(user_id="doc-v1-other", role="DOCTOR")

        pat_dir = PatientModel(
            id="pat-dir-v1-1",
            facility_id="FAC-V1-1",
            display_name="Nguyen Thi Mai",
            birth_date="1992-01-01",
            gender="female",
            is_active=True,
            version=1,
        )
        pat = PatientModel(id="pat-v1-1", facility_id="FAC-V1-1", display_name="anon-pid-v1-1", patient_code="anon-pid-v1-1")

        study = StudyModel(
            id="STU-V1-1",
            patient_id="pat-dir-v1-1",
            facility_id="FAC-V1-1",
            assignee_id="doc-v1-assigned",
            study_date="2026-11-20",
            ovary_side="BOTH",
            contralateral_status="UNKNOWN",
            status="PENDING",
            menopausal_status="PRE",
            patient_age="34",
            review_revision=1,
        )
        image = ImageModel(
            id="IMG-V1-1",
            study_id="STU-V1-1",
            filename="scan_r.png",
            laterality="R",
            raw_path="uploads/scan_r.png",
            width=800,
            height=600,
            pixel_spacing_mm=0.1,
            calibration_source="MANUAL",
        )
        prediction = PredictionModel(
            id="PRED-V1-1",
            image_id="IMG-V1-1",
            confidence_score=0.94,
            raw_mask_rle={"counts": [100, 200], "shape": [512, 512], "first_val": 0},
            measurements={
                "max_diameter_mm": 26.0, "ortho_diameter_mm": 18.0, "calibrated": True,
                "calibration_source": "MANUAL", "pixel_spacing_mm": 0.1,
            },
            provenance_json={"calibration_source": "MANUAL", "pixel_spacing_mm": 0.1},
            response_extras_json={
                "ai_diagnosis": {
                    "status": "PREDICTED",
                    "suggested_label": "simple_cyst",
                    "probabilities": {"simple_cyst": 0.94},
                }
            },
        )
        db.add_all([fac, doctor_assigned, doctor_other, role_grant1, role_grant2, pat_dir, pat])
        db.flush()
        db.add_all([study, image, prediction])
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    client = TestClient(app)

    token_assigned = create_access_token(
        {
            "sub": "doc-v1-assigned",
            "uid": "doc-v1-assigned",
            "role": "DOCTOR",
            "roles": ["DOCTOR"],
            "facility_id": "FAC-V1-1",
        }
    )
    token_other = create_access_token(
        {
            "sub": "doc-v1-other",
            "uid": "doc-v1-other",
            "role": "DOCTOR",
            "roles": ["DOCTOR"],
            "facility_id": "FAC-V1-1",
        }
    )

    yield {
        "engine": engine,
        "client": client,
        "study_id": "STU-V1-1",
        "image_id": "IMG-V1-1",
        "headers_assigned": {"Authorization": f"Bearer {token_assigned}"},
        "headers_other": {"Authorization": f"Bearer {token_other}"},
    }

    app.dependency_overrides.pop(lay_db, None)


def _write_snapshot(engine, study_id):
    """Row counts a stateless suggestion/volume call must leave unchanged."""
    from sqlalchemy import text

    with engine.connect() as conn:
        tables = [r[0] for r in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))]
        counts = {t: conn.execute(text(f'SELECT count(*) FROM "{t}"')).scalar() for t in tables}
    from sqlalchemy.orm import Session

    from backend.db.database import StudyModel

    with Session(engine) as db:
        study = db.get(StudyModel, study_id)
        return counts, (study.review_revision or 0, study.report_status)


def test_post_v1_assessment_suggestions_success(v1_test_env, monkeypatch):
    from backend.services import assessment_suggestion_service, llm_assessment_service

    def ollama(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": llm_assessment_service.ASSESSMENT_LLM_MODEL}]})
        assert request.url.path == "/api/generate"
        body = json.loads(request.content)
        prompt = json.loads(body["prompt"])
        return httpx.Response(200, json={"response": json.dumps({
            "findings": prompt["cau_do_da_xac_nhan"],
            "diagnostic_impression": body["format"]["properties"]["diagnostic_impression"]["enum"][0],
        })})

    def draft_with_test_transport(*args, **kwargs):
        with httpx.Client(transport=httpx.MockTransport(ollama)) as client:
            return llm_assessment_service.draft_clinical_notes(*args, **kwargs, client=client)

    monkeypatch.setattr(llm_assessment_service, "ASSESSMENT_LLM_ENABLED", True)
    monkeypatch.setattr(llm_assessment_service, "ASSESSMENT_LLM_PROVIDER", "ollama")
    monkeypatch.setattr(assessment_suggestion_service, "draft_clinical_notes", draft_with_test_transport)
    client = v1_test_env["client"]
    study_id = v1_test_env["study_id"]
    image_id = v1_test_env["image_id"]
    headers = v1_test_env["headers_assigned"]

    before_writes = _write_snapshot(v1_test_env["engine"], study_id)
    resp = client.post(
        f"/api/v1/cases/{study_id}/assessment-suggestions",
        json={"image_id": image_id},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["status"] == "suggested"
    assert data["case_id"] == study_id
    assert data["image_id"] == image_id
    assert data["source_version"] == "1"

    # Morphology
    morph = data["morphology"]
    assert morph["value"] == "Nang đơn thùy dịch trong"
    assert morph["status"] == "suggested"

    # O-RADS needs the observed smooth thin wall; the image label alone never sets it.
    orads = data["orads"]
    assert orads["value"] is None and "smooth_thin_wall" in orads["missing"]
    described = client.post(
        f"/api/v1/cases/{study_id}/assessment-suggestions",
        json={"image_id": image_id, "clinical_findings": {"echo_features": ["Thành mỏng, nhẵn"]}},
        headers=headers,
    ).json()["orads"]
    # Simple cyst 26 mm, premenopausal -> O-RADS 1, with rule version and evidence kept as metadata.
    assert described["value"] == "O-RADS 1" and described["status"] == "suggested"
    assert described["rule_version"] == "ACR O-RADS US v2022" and described["method"] == "DESCRIPTOR_RULES"

    # Notes
    notes = data["notes"]
    assert notes["status"] == "suggested"
    assert notes["text"] is not None
    assert notes["is_ai_draft"] is True
    # Stateless endpoint: nothing may be persisted.
    assert _write_snapshot(v1_test_env["engine"], study_id) == before_writes


def test_post_v1_assessment_suggestions_doctor_isolation_404(v1_test_env):
    client = v1_test_env["client"]
    study_id = v1_test_env["study_id"]
    image_id = v1_test_env["image_id"]
    headers_other = v1_test_env["headers_other"]

    # Another doctor trying to access this case must get 404
    resp = client.post(
        f"/api/v1/cases/{study_id}/assessment-suggestions",
        json={"image_id": image_id},
        headers=headers_other,
    )
    assert resp.status_code == 404


def test_post_v1_assessment_suggestions_nonexistent_case_404(v1_test_env):
    client = v1_test_env["client"]
    headers = v1_test_env["headers_assigned"]

    resp = client.post(
        "/api/v1/cases/NON_EXISTENT_CASE_123/assessment-suggestions",
        headers=headers,
    )
    assert resp.status_code == 404


def test_post_v1_assessment_suggestions_insufficient_data(v1_test_env):
    client = v1_test_env["client"]
    study_id = v1_test_env["study_id"]
    image_id = v1_test_env["image_id"]
    headers = v1_test_env["headers_assigned"]

    # Provide an abstained/unverified diagnosis and uncalibrated measurements
    resp = client.post(
        f"/api/v1/cases/{study_id}/assessment-suggestions",
        json={
            "image_id": image_id,
            "ai_diagnosis": {"status": "ABSTAIN", "suggested_label": None},
            "measurements": {"calibrated": False, "max_diameter_mm": None},
        },
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["morphology"]["value"] is None
    assert data["morphology"]["status"] == "insufficient_data"
    assert data["orads"]["value"] is None
    assert data["orads"]["status"] == "insufficient_data"
    assert data["status"] == "insufficient_data"


def test_v1_notes_never_carry_label_derived_orads():
    from backend.services.assessment_suggestion_service import generate_assessment_suggestions_v1

    with patch("httpx.Client.post", side_effect=httpx.ConnectError("offline")):
        res = generate_assessment_suggestions_v1(
            "case", "img", 1, "R",
            {"status": "PREDICTED", "suggested_label": "theca_cell_tumor", "probabilities": {"theca_cell_tumor": 0.9}},
            {"calibrated": True, "max_diameter_mm": 40.0, "ortho_diameter_mm": 30.0},
        )
    # The thecoma label fills IOTA (solid by definition) but never a fixed O-RADS category.
    assert res["morphology"]["value"] == "Khối u đặc"
    assert res["orads"]["value"] is None
    assert res["notes"]["text"] and "O-RADS" not in res["notes"]["text"] and "tế bào vỏ" not in res["notes"]["text"]


def test_prompt_withholds_raw_label_score_and_pixel_sizes():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"response": json.dumps({"notes": "Ghi nhận nang nhiều thùy ở buồng trứng trái, kích thước 88x61 px."})}
    with patch("httpx.Client.post", return_value=mock_resp) as post:
        text, status = draft_clinical_notes(
            "L", {"calibrated": False, "max_diameter_mm": 88.0, "ortho_diameter_mm": 61.0},
            {"status": "PREDICTED", "suggested_label": "mucinous_cystadenoma", "probabilities": {"mucinous_cystadenoma": 0.77}},
            "Nang nhiều thùy", None,
        )
    prompt = json.loads(post.call_args_list[0].kwargs["json"]["prompt"])
    assert "ai_suggested_label" not in prompt and "confidence" not in prompt and "kich_thuoc_mm" not in prompt
    assert "nhầy" not in json.dumps(prompt, ensure_ascii=False), "an unvalidated class label never reaches the prompt"
    # The pixel draft is rejected twice (one regeneration), then the template writes no numbers.
    assert post.call_count == 2
    assert status == "template_fallback" and "px" not in text and not any(ch.isdigit() for ch in text)


def test_validate_llm_notes_rejects_definitive_diagnosis_wording():
    cal = build_sanitized_llm_payload("R", {"calibrated": True, "max_diameter_mm": 88.0, "ortho_diameter_mm": 61.0}, None, "Nang nhiều thùy", None)
    ok, reason = validate_llm_notes("Nang nhiều thùy 88x61 mm, xác định là u nang tuyến nhầy.", cal)
    assert not ok and "definitive diagnosis" in reason
    assert validate_llm_notes("Nang nhiều thùy 88x61 px.", cal)[0] is False  # px on a calibrated measurement


def test_viewer_findings_take_priority_and_reach_the_template():
    findings = {"d1_mm": 32.0, "d2_mm": 25.0, "iota": "Nang đơn thùy dịch trong", "orads": "O-RADS 2", "region_count": 1}
    with patch("httpx.Client.post", side_effect=httpx.ConnectError("offline")):
        text, status = draft_clinical_notes(
            "R", {"calibrated": False, "max_diameter_mm": 300.0}, {"status": "PREDICTED", "suggested_label": "simple_cyst"},
            "Nang nhiều thùy", None, findings=findings,
        )
    assert status == "template_fallback"
    assert text == "Buồng trứng phải có nang đơn thùy, dịch trống âm, kích thước 32 × 25 mm. O-RADS 2."


def test_findings_are_sanitized_and_counts_stay_slice_scoped():
    payload = build_sanitized_llm_payload(
        "L", {"calibrated": False}, None, None, None, None,
        {"iota": "<script>", "orads": "O-RADS 9", "follicle_count": 8, "follicles_2_9mm": 6, "region_count": 1},
    )
    assert payload["verified_morphology"] is None and payload["verified_orads"] is None
    assert payload["region_count"] is None  # a single region is not stated as a count
    assert payload["follicles_2_9mm"] is None  # the 2-9 mm range needs a trusted mm scale
    assert generate_template_notes(payload) == "Trên lát cắt buồng trứng trái ghi nhận 8 nang noãn."


def test_unsupported_diagnostic_concepts_are_rejected():
    # Seen with qwen2.5:1.5b: a dermoid named for a lesion with solid parts, an endometrioma for an uncalibrated cyst.
    solid = build_sanitized_llm_payload(
        "R", {"calibrated": True, "max_diameter_mm": 56.0, "ortho_diameter_mm": 42.0},
        {"status": "PREDICTED", "suggested_label": "teratoma"}, "Nang nhiều thùy có phần đặc", "O-RADS 4",
    )
    ok, reason = validate_llm_notes(
        "Buồng trứng phải có tổn thương dạng nang nhiều thùy có thành phần đặc, kích thước 56 × 42 mm. "
        "Hình ảnh phù hợp với u quái buồng trứng phải. O-RADS 4.", solid)
    assert not ok and "u quái" in reason
    assert "u quái" not in generate_template_notes(solid)
    uncal = build_sanitized_llm_payload("R", {"calibrated": False}, {"status": "PREDICTED", "suggested_label": "chocolate_cyst"}, "Nang đơn thùy", None)
    ok, reason = validate_llm_notes("Buồng trứng phải có nang lạc nội mạc tử cung.", uncal)
    assert not ok and "lạc nội mạc" in reason
    # Rephrasing supported concepts stays allowed; adding an unsupported feature does not.
    assert validate_llm_notes("Buồng trứng phải có cấu trúc dạng nang đơn thùy.", uncal) == (True, None)
    assert validate_llm_notes("Buồng trứng phải có nang đơn thùy, có vách ngăn.", uncal)[0] is False


def test_echo_features_and_ovary_volume_reach_the_paragraph():
    findings = {
        "iota": "Nang đơn thùy dịch trong", "echo_features": ["Dạng nang", "Thành mỏng, nhẵn", "Bóng cản âm", "<b>x</b>"],
        "d1_mm": 32.0, "d2_mm": 25.0, "ovary_dims_mm": [35.0, 24.0, 28.0], "ovary_volume_ml": 12.3,
    }
    payload = build_sanitized_llm_payload("R", None, None, None, None, None, findings)
    assert payload["echo_features"] == ["Thành mỏng, nhẵn", "Bóng cản âm"]  # composition repeats IOTA; markup dropped
    assert generate_template_notes(payload) == (
        "Buồng trứng phải kích thước 35 × 24 × 28 mm, thể tích 12,3 mL. "
        "Buồng trứng phải có nang đơn thùy, dịch trống âm, thành mỏng, nhẵn, có bóng cản âm, kích thước 32 × 25 mm."
    )
    no_d3 = build_sanitized_llm_payload("R", None, None, None, None, None, {"ovary_dims_mm": [35.0, 24.0], "ovary_volume_ml": 9.0})
    assert no_d3["ovary_dims_mm"] is None and no_d3["ovary_volume_ml"] is None


def test_descriptor_orads_rules():
    from backend.services.assessment_suggestion_service import evaluate_descriptor_orads

    wall = ["Thành mỏng, nhẵn"]

    def cal(d1):
        return {"calibrated": True, "max_diameter_mm": d1}

    simple = "Nang đơn thùy dịch trong"
    assert evaluate_descriptor_orads(simple, wall, cal(25), {"menopausal_status": "PRE"})["value"] == "O-RADS 1"
    assert evaluate_descriptor_orads(simple, wall, cal(25), {"menopausal_status": "POST"})["value"] == "O-RADS 2"
    unknown = evaluate_descriptor_orads(simple, wall, cal(25), {"patient_age": 60})
    assert unknown["value"] is None and unknown["missing"] == ["menopausal_status"]  # never inferred from age
    assert evaluate_descriptor_orads(simple, wall, cal(50), {})["value"] == "O-RADS 2"
    assert evaluate_descriptor_orads(simple, wall, cal(100), {})["value"] == "O-RADS 3"
    assert evaluate_descriptor_orads(simple, [], cal(50), {})["missing"] == ["smooth_thin_wall"]
    assert evaluate_descriptor_orads(simple, wall + ["Thành không đều"], cal(50), {})["value"] is None
    assert evaluate_descriptor_orads(simple, wall, {"calibrated": False, "max_diameter_mm": 50}, {})["value"] is None
    for other in ("Nang nhiều thùy", "Nang đơn thùy có phần đặc", "Khối u đặc", None):
        res = evaluate_descriptor_orads(other, wall, cal(50), {})
        assert res["value"] is None, other  # needs colour score / papillary count / contour, not captured


def test_prohibited_wording_and_duplicates_are_rejected():
    cal = build_sanitized_llm_payload("R", {"calibrated": True, "max_diameter_mm": 32.0, "ortho_diameter_mm": 25.0}, None, None, None)
    for wrong in (
        "Gợi ý AI: buồng trứng phải có nang 32 × 25 mm.",
        "Dựa trên thông tin được cung cấp, buồng trứng phải có nang 32 × 25 mm.",
        "Buồng trứng phải có nang 32 × 25 mm. Đây chỉ là thông tin tham khảo.",
        "Buồng trứng phải có nang 32 × 25 mm. Buồng trứng phải có nang 32 × 25 mm.",
    ):
        assert validate_llm_notes(wrong, cal)[0] is False, wrong
    assert validate_llm_notes("Trên lát cắt buồng trứng phải ghi nhận nang 32 × 25 mm.", cal) == (True, None)


def test_draft_regenerates_once_when_a_key_finding_is_dropped():
    incomplete = MagicMock(status_code=200)
    incomplete.json.return_value = {"response": json.dumps({"findings": "Buồng trứng phải có nang đơn thùy, dịch trống âm, kích thước 32 × 25 mm.", "diagnostic_impression": ""})}
    complete = MagicMock(status_code=200)
    complete.json.return_value = {"response": json.dumps({
        "findings": "Buồng trứng phải có nang đơn thùy, dịch trống âm, kích thước 32 × 25 mm.",
        "diagnostic_impression": "O-RADS 2.",
    })}
    with patch("httpx.Client.post", side_effect=[incomplete, complete]) as post:
        text, _ = draft_clinical_notes(
            "R", {"calibrated": True, "max_diameter_mm": 32.0, "ortho_diameter_mm": 25.0}, None,
            "Nang đơn thùy dịch trong", "O-RADS 2",
        )
    assert post.call_count == 2 and "thiếu dữ liệu" in post.call_args_list[1].kwargs["json"]["prompt"]
    assert text.endswith("O-RADS 2.")
    body = post.call_args_list[0].kwargs["json"]
    assert body["format"]["required"] == ["findings", "diagnostic_impression"]
    assert body["options"]["temperature"] == 0.1 and body["options"]["num_predict"] == 384


def test_post_v1_uses_clinical_findings_and_get_can_skip_notes(v1_test_env):
    client, study_id, image_id = v1_test_env["client"], v1_test_env["study_id"], v1_test_env["image_id"]
    headers = v1_test_env["headers_assigned"]
    with patch("httpx.Client.post", side_effect=httpx.ConnectError("offline")):
        resp = client.post(
            f"/api/v1/cases/{study_id}/assessment-suggestions",
            json={"image_id": image_id, "clinical_findings": {"d1_mm": 41.5, "d2_mm": 30.0, "iota": "Nang nhiều thùy"}},
            headers=headers,
        )
        assert resp.status_code == 200
        assert "tổn thương dạng nang nhiều thùy, kích thước 41,5 × 30 mm" in resp.json()["notes"]["text"]
        skipped = client.get(
            f"/api/v1/cases/{study_id}/assessment-suggestions?image_id={image_id}&include_notes=false", headers=headers,
        )
    assert skipped.status_code == 200 and skipped.json()["notes"]["text"] is None


def test_lesion_size_is_not_restated_as_ovary_size():
    lesion = build_sanitized_llm_payload("R", {"calibrated": True, "max_diameter_mm": 32.4, "ortho_diameter_mm": 25.0}, None, None, None)
    ok, reason = validate_llm_notes("Buồng trứng phải có kích thước 32,4 × 25 mm.", lesion)
    assert not ok and "attributed to the ovary" in reason
    assert validate_llm_notes(generate_template_notes(lesion), lesion) == (True, None)
    ovary = build_sanitized_llm_payload("R", None, None, None, None, None, {"ovary_dims_mm": [35.0, 24.0, 28.0], "ovary_volume_ml": 12.3})
    assert validate_llm_notes("Buồng trứng phải kích thước 35 × 24 × 28 mm, thể tích 12,3 mL.", ovary) == (True, None)


def test_suggested_echo_features_and_uncalibrated_clinical_missing_reason(v1_test_env):
    from backend.services.assessment_suggestion_service import (
        SUGGESTED_ECHO_FEATURES_BY_LABEL,
        evaluate_suggested_echo_features,
    )

    assert evaluate_suggested_echo_features({"status": "PREDICTED", "suggested_label": "simple_cyst"}) == [
        "Thành mỏng, nhẵn"
    ]
    assert evaluate_suggested_echo_features({"status": "PREDICTED", "suggested_label": "teratoma"}) == [
        "Bóng cản âm",
        "Phản âm bên trong",
    ]
    assert evaluate_suggested_echo_features({"status": "PREDICTED", "suggested_label": "normal_ovary"}) == []
    assert evaluate_suggested_echo_features({"status": "ABSTAIN", "suggested_label": None}) == []
    assert len(SUGGESTED_ECHO_FEATURES_BY_LABEL) == 7

    client = v1_test_env["client"]
    study_id = v1_test_env["study_id"]
    image_id = v1_test_env["image_id"]
    headers = v1_test_env["headers_assigned"]

    get_resp = client.get(
        f"/api/v1/cases/{study_id}/assessment-suggestions?image_id={image_id}&include_notes=true",
        headers=headers,
    )
    assert get_resp.status_code == 200
    assert get_resp.json()["echo_features"] == ["Thành mỏng, nhẵn"]

    teratoma_uncal = client.post(
        f"/api/v1/cases/{study_id}/assessment-suggestions",
        json={
            "image_id": image_id,
            "ai_diagnosis": {"status": "PREDICTED", "suggested_label": "teratoma"},
            "measurements": {"calibrated": False, "max_diameter_mm": None},
            "clinical_findings": {"iota": "Nang đơn thùy có phần đặc"},
        },
        headers=headers,
    )
    assert teratoma_uncal.status_code == 200
    teratoma_data = teratoma_uncal.json()
    assert teratoma_data["echo_features"] == ["Bóng cản âm", "Phản âm bên trong"]
    assert teratoma_data["orads"]["value"] is None
    assert teratoma_data["orads"]["missing"] == ["calibrated_max_diameter_mm"]


def test_ollama_guard_blocks_all_ungrounded_clinical_fabrications():
    payload = build_sanitized_llm_payload(
        "R",
        {"calibrated": False},
        {"status": "ABSTAIN", "suggested_label": None},
        "Nang đơn thùy dịch trong",
        None,
        patient_context={},
        findings={"iota": "Nang đơn thùy dịch trong"},
    )
    for fabricated in (
        "Buồng trứng phải có nang đơn thùy ở bệnh nhân sau mãn kinh.",
        "Buồng trứng phải có nang đơn thùy ở bệnh nhân trẻ tuổi.",
        "Buồng trứng phải có nang đơn thùy kích thước 35 mm.",
        "Buồng trứng phải có 14 nang noãn trên lát cắt.",
        "Buồng trứng phải có nang đơn thùy. O-RADS 2.",
        "Buồng trứng phải nghi hội chứng PCOS.",
        "Buồng trứng phải nghi ngờ tổn thương ác tính.",
    ):
        ok, _ = validate_llm_notes(fabricated, payload)
        assert not ok, f"Should reject fabricated draft: {fabricated}"


def test_auto_scalebar_orads_and_abstain_single_region_notes(v1_test_env):
    from backend.services.assessment_suggestion_service import generate_assessment_suggestions_v1

    with patch("httpx.Client.post", side_effect=httpx.ConnectError("offline")):
        # Auto-scalebar detected on PNG/JPG -> provisional O-RADS with scalebar evidence
        res_scalebar = generate_assessment_suggestions_v1(
            "case", "img", 1, "R",
            {"status": "PREDICTED", "suggested_label": "simple_cyst", "probabilities": {"simple_cyst": 0.9}},
            {
                "calibrated": False,
                "calibration_source": "auto_scalebar",
                "detected_pixel_spacing_mm": 0.2,
                "max_diameter_px": 200.0,
                "ortho_diameter_px": 150.0,
            },
            findings={"iota": "Nang đơn thùy dịch trong", "echo_features": ["Thành mỏng, nhẵn"]},
        )
        assert res_scalebar["orads"]["value"] == "O-RADS 2"
        assert any("thước đo tự động" in e for e in res_scalebar["orads"]["evidence"])

        # ABSTAIN with 1 segmented region and no mm scale still drafts a safe findings note
        res_abstain = generate_assessment_suggestions_v1(
            "case", "img", 1, "L",
            {"status": "ABSTAIN", "suggested_label": None},
            {"calibrated": False, "max_diameter_px": 180.0, "ortho_diameter_px": 120.0},
            findings={"region_count": 1},
        )
        assert res_abstain["status"] == "suggested"
        assert res_abstain["notes"]["text"] == (
            "Trên lát cắt buồng trứng trái ghi nhận cấu trúc khu trú, cần rà soát hình thái và hiệu chuẩn kích thước."
        )
