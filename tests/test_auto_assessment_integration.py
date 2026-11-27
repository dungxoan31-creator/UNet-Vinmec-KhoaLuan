"""Test suite for Auto Assessment and Patient Context Integration (Phase 2)."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    AuditLogModel,
    Base,
    FacilityModel,
    ImageModel,
    PatientModel,
    PredictionModel,
    ReviewModel,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
    lay_db,
)
from backend.services.auto_assessment_service import generate_auto_assessment


@pytest.fixture
def assessment_env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-secret-at-least-32-chars-long-12345")
    db_path = tmp_path / "assessment_test.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        fac = FacilityModel(
            id="FAC-ASSESS-1",
            name="Vinmec Hospital",
            facility_code="VC-ASSESS",
            is_active=True,
        )
        doctor = UserModel(
            id="doc-assess-1",
            full_name="Dr. Assessment",
            role="DOCTOR",
            facility_id="FAC-ASSESS-1",
            is_active=True,
        )
        role_grant = UserRoleGrantModel(
            user_id="doc-assess-1",
            role="DOCTOR",
        )
        pat_dir = PatientModel(
            id="pat-dir-assess-1",
            facility_id="FAC-ASSESS-1",
            display_name="Pham Thi Huong",
            birth_date="1990-01-01",
            gender="female",
            is_active=True,
            version=1,
        )
        pat = PatientModel(
            id="pat-assess-1",
            facility_id="FAC-ASSESS-1",
            display_name="anon-pid-assess-1", patient_code="anon-pid-assess-1",
        )
        study = StudyModel(
            id="STU-ASSESS-1",
            patient_id="pat-dir-assess-1",
            facility_id="FAC-ASSESS-1",
            assignee_id="doc-assess-1",
            study_date="2026-11-15",
            ovary_side="BOTH",
            contralateral_status="UNKNOWN",
            status="PENDING",
            menopausal_status="PRE",
            patient_age="34",
        )
        image = ImageModel(
            id="IMG-ASSESS-1",
            study_id="STU-ASSESS-1",
            filename="cyst_scan.png",
            laterality="R",
            raw_path="uploads/cyst_scan.png",
            width=800,
            height=600,
            pixel_spacing_mm=0.1,
            calibration_source="MANUAL",
        )
        prediction = PredictionModel(
            id="PRED-ASSESS-1",
            image_id="IMG-ASSESS-1",
            confidence_score=0.92,
            raw_mask_rle={"counts": [100, 200], "shape": [512, 512], "first_val": 0},
            measurements={
                "max_diameter_mm": 25.0,
                "ortho_diameter_mm": 20.0,
                "calibrated": True,
                "calibration_source": "MANUAL",
                "pixel_spacing_mm": 0.1,
            },
            provenance_json={"calibration_source": "MANUAL", "pixel_spacing_mm": 0.1},
            response_extras_json={
                "ai_diagnosis": {
                    "status": "PREDICTED",
                    "suggested_label": "simple_cyst",
                    "probabilities": {"simple_cyst": 0.88},
                }
            },
        )
        db.add_all([fac, doctor, role_grant, pat_dir, pat])
        db.flush()
        db.add_all([study, image, prediction])
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    client = TestClient(app)
    token = create_access_token(
        {
            "sub": "doc-assess-1",
            "uid": "doc-assess-1",
            "role": "DOCTOR",
            "roles": ["DOCTOR"],
            "facility_id": "FAC-ASSESS-1",
        }
    )
    headers = {"Authorization": f"Bearer {token}"}

    yield {
        "engine": engine,
        "client": client,
        "study_id": "STU-ASSESS-1",
        "image_id": "IMG-ASSESS-1",
        "headers": headers,
    }

    app.dependency_overrides.pop(lay_db, None)


def test_generate_auto_assessment_simple_cyst_premenopausal():
    # ACR v2022: Simple cyst <= 30 mm in premenopausal is O-RADS 1 (physiologic)
    ai_diag = {
        "status": "PREDICTED",
        "suggested_label": "simple_cyst",
        "probabilities": {"simple_cyst": 0.95},
    }
    meas = {"max_diameter_mm": 28.0, "ortho_diameter_mm": 22.0, "calibrated": True}
    res_pre = generate_auto_assessment(ai_diag, meas, {"menopausal_status": "PRE"})
    assert res_pre is not None
    assert res_pre["suggested_orads"] == "O-RADS 1"
    assert "Nang đơn giản" in res_pre["suggested_notes"]

    # Also test via boolean is_premenopausal: True
    res_bool = generate_auto_assessment(ai_diag, meas, {"is_premenopausal": True})
    assert res_bool is not None
    assert res_bool["suggested_orads"] == "O-RADS 1"


@pytest.mark.parametrize(
    ("method", "endpoint"),
    [("POST", "ovarian-volume"), ("GET", "assessment-suggestions"), ("POST", "assessment-suggestions")],
)
def test_assessment_requires_case_access(assessment_env, method, endpoint):
    env = assessment_env
    with Session(env["engine"]) as db:
        study = db.get(StudyModel, env["study_id"])
        study.assignee_id = None
        db.commit()
    response = env["client"].request(
        method, f"/api/cases/{env['study_id']}/{endpoint}", headers=env["headers"], json={}
    )
    assert response.status_code == 404
    with Session(env["engine"]) as db:
        assert (
            db.query(AuditLogModel)
            .filter_by(entity_id=env["study_id"], action_type="CLINICAL_CASE_ACCESS_DENIED")
            .one()
            .details["outcome"]
            == "DENIED"
        )


def test_generate_auto_assessment_simple_cyst_postmenopausal():
    # ACR v2022: Simple cyst <= 30 mm in postmenopausal is O-RADS 2 (almost certainly benign)
    ai_diag = {
        "status": "PREDICTED",
        "suggested_label": "simple_cyst",
        "probabilities": {"simple_cyst": 0.95},
    }
    meas = {"max_diameter_mm": 28.0, "ortho_diameter_mm": 22.0, "calibrated": True}
    res_post = generate_auto_assessment(ai_diag, meas, {"menopausal_status": "POST"})
    assert res_post is not None
    assert res_post["suggested_orads"] == "O-RADS 2"

    # Also test via boolean is_premenopausal: False
    res_bool_post = generate_auto_assessment(ai_diag, meas, {"is_premenopausal": False})
    assert res_bool_post is not None
    assert res_bool_post["suggested_orads"] == "O-RADS 2"


def test_generate_auto_assessment_simple_cyst_missing_menopausal_status():
    ai_diag = {
        "status": "PREDICTED",
        "suggested_label": "simple_cyst",
        "probabilities": {"simple_cyst": 0.95},
    }
    meas = {"max_diameter_mm": 28.0, "ortho_diameter_mm": 22.0, "calibrated": True}
    res = generate_auto_assessment(ai_diag, meas, None)
    assert res is not None
    assert res["suggested_orads"] is None
    assert "cần ghi nhận tình trạng mãn kinh" in res["suggested_notes"]


def test_generate_auto_assessment_high_grade_critical_alert():
    ai_diag = {
        "status": "PREDICTED",
        "suggested_label": "high_grade_serous_cystadenocarcinoma",
        "probabilities": {"high_grade_serous_cystadenocarcinoma": 0.85},
    }
    meas = {"max_diameter_mm": 60.0, "ortho_diameter_mm": 50.0, "calibrated": True}
    res = generate_auto_assessment(ai_diag, meas, {"menopausal_status": "POST"})
    assert res is not None
    assert res["suggested_orads"] == "O-RADS 5"
    assert res["critical_alert"] is True
    assert res["alert_code"] == "CRITICAL_ALERT"


def test_generate_auto_assessment_abstain_returns_none():
    ai_diag = {
        "status": "ABSTAIN",
        "suggested_label": None,
        "probabilities": {},
    }
    meas = {"max_diameter_mm": 40.0, "calibrated": True}
    res = generate_auto_assessment(ai_diag, meas, None)
    assert res is None


def test_get_assessment_suggestions_endpoint(assessment_env):
    client = assessment_env["client"]
    study_id = assessment_env["study_id"]
    headers = assessment_env["headers"]

    resp = client.get(f"/api/cases/{study_id}/assessment-suggestions", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["study_id"] == study_id
    assert data["patient_context"]["menopausal_status"] == "PRE"
    assert data["patient_context"]["is_premenopausal"] is True
    assert data["count"] == 1

    sug = data["suggestions"][0]
    assert sug["label"] == "simple_cyst"
    assert sug["suggested_orads"] == "O-RADS 1"
    assert sug["requires_clinician_confirmation"] is True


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


def test_post_assessment_suggestion_endpoint_override(assessment_env):
    client = assessment_env["client"]
    study_id = assessment_env["study_id"]
    headers = assessment_env["headers"]

    # Doctor overrides menopausal status to POST and sets D1 = 120 mm (>=100 mm -> O-RADS 3)
    before_writes = _write_snapshot(assessment_env["engine"], study_id)
    resp = client.post(
        f"/api/cases/{study_id}/assessment-suggestions",
        json={
            "ai_diagnosis": {
                "status": "PREDICTED",
                "suggested_label": "simple_cyst",
                "probabilities": {"simple_cyst": 0.90},
            },
            "measurements": {
                "max_diameter_mm": 120.0,
                "ortho_diameter_mm": 90.0,
                "calibrated": True,
            },
            "patient_context": {
                "menopausal_status": "POST",
            },
        },
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["patient_context"]["menopausal_status"] == "POST"
    sug = data["suggestion"]
    assert sug["suggested_orads"] == "O-RADS 3"
    # Stateless endpoint: nothing may be persisted.
    assert _write_snapshot(assessment_env["engine"], study_id) == before_writes


@pytest.mark.parametrize("version", ["", "/v1"])
def test_assessment_uses_review_creation_time_not_uuid(assessment_env, version):
    env = assessment_env
    with Session(env["engine"]) as db:
        for review_id, created, diameter in (
            ("zz-older-review", datetime(2026, 11, 13), 25.0),
            ("aa-newer-review", datetime(2026, 11, 14), 120.0),
        ):
            db.add(ReviewModel(
                id=review_id, created_at=created, image_id=env["image_id"],
                doctor_id="doc-assess-1", verified_mask_rle={}, max_diameter_mm=diameter,
                hitl_feedback={"measurement_context": {"version": 1, "status": "AVAILABLE", "calibration_source": "MANUAL"}},
            ))
        db.commit()
    url = f'/api{version}/cases/{env["study_id"]}/assessment-suggestions'
    # v1 computes O-RADS from descriptors, so the physician's smooth-wall descriptor is supplied.
    response = (
        env["client"].post(url, json={"clinical_findings": {"echo_features": ["Thành mỏng, nhẵn"]}}, headers=env["headers"])
        if version else env["client"].get(url, headers=env["headers"])
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert (data["orads"]["value"] if version else data["suggestions"][0]["suggested_orads"]) == "O-RADS 3"


@pytest.mark.parametrize("provenance", [None, {"calibration_source": "MANUAL", "pixel_spacing_mm": 0.2}])
def test_assessment_does_not_take_mm_from_unverified_saved_results(assessment_env, provenance):
    env = assessment_env
    with Session(env["engine"]) as db:
        db.get(PredictionModel, "PRED-ASSESS-1").provenance_json = provenance
        db.add(ReviewModel(
            id="unverified-review", image_id=env["image_id"], doctor_id="doc-assess-1",
            verified_mask_rle={}, max_diameter_mm=120.0,
        ))
        db.commit()
    for version in ("", "/v1"):
        response = env["client"].get(
            f'/api{version}/cases/{env["study_id"]}/assessment-suggestions', headers=env["headers"],
        )
        assert response.status_code == 200, response.text
        result = response.json()
        orads = result["orads"] if version else result["suggestions"][0]["orads"]
        assert orads["value"] is None
