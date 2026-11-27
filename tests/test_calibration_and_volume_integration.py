"""Test suite for Calibration and Ovarian Volume Service Integration (Phase 1)."""

import numpy as np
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
    StudyModel,
    UserModel,
    UserRoleGrantModel,
    lay_db,
)
from backend.services.calibration_service import (
    calibrate_by_two_point_caliper,
    get_automatic_calibration,
)
from backend.services.morphology_extractor import (
    separate_and_count_follicles,
    separate_and_count_follicles_gradient,
)
from backend.services.ovarian_volume_service import (
    calculate_prolate_ellipsoid_volume_ml,
)


@pytest.fixture
def clinical_env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-secret-at-least-32-chars-long-12345")
    db_path = tmp_path / "calib_vol_test.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        fac = FacilityModel(
            id="FAC-TEST-1",
            name="Vinmec Central",
            facility_code="VC-TEST",
            is_active=True,
        )
        doctor = UserModel(
            id="doc-test-1",
            full_name="Dr. Dung MD",
            role="DOCTOR",
            facility_id="FAC-TEST-1",
            is_active=True,
        )
        role_grant = UserRoleGrantModel(
            user_id="doc-test-1",
            role="DOCTOR",
        )
        pat_dir = PatientModel(
            id="pat-dir-test-1",
            facility_id="FAC-TEST-1",
            display_name="Nguyen Thi Test",
            birth_date="1995-01-01",
            phone="0901234567",
            gender="female",
            is_active=True,
            version=1,
        )
        pat = PatientModel(
            id="pat-test-1",
            facility_id="FAC-TEST-1",
            display_name="anon-pid-test-1", patient_code="anon-pid-test-1",
        )
        study = StudyModel(
            id="STU-TEST-1",
            patient_id="pat-dir-test-1",
            facility_id="FAC-TEST-1",
            assignee_id="doc-test-1",
            study_date="2026-11-15",
            ovary_side="BOTH",
            contralateral_status="UNKNOWN",
            status="PENDING",
        )
        image = ImageModel(
            id="IMG-TEST-1",
            study_id="STU-TEST-1",
            filename="scan_01.png",
            laterality="R",
            raw_path="uploads/scan_01.png",
            width=800,
            height=600,
            pixel_spacing_mm=None,
            calibration_source=None,
        )
        db.add_all([fac, doctor, role_grant, pat_dir, pat])
        db.flush()
        db.add_all([study, image])
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    client = TestClient(app)
    token = create_access_token(
        {
            "sub": "doc-test-1",
            "uid": "doc-test-1",
            "role": "DOCTOR",
            "roles": ["DOCTOR"],
            "facility_id": "FAC-TEST-1",
        }
    )
    headers = {"Authorization": f"Bearer {token}"}

    yield {
        "engine": engine,
        "client": client,
        "study_id": "STU-TEST-1",
        "image_id": "IMG-TEST-1",
        "headers": headers,
    }

    app.dependency_overrides.pop(lay_db, None)


def test_follicle_fnps_semantics():
    mask = np.zeros((100, 100), dtype=np.uint8)
    mask[20:40, 20:40] = 255
    mask[60:80, 60:80] = 255

    res = separate_and_count_follicles(mask, pixel_spacing_mm=0.1)
    assert res["count"] == 2
    assert res["fnps"] == 2
    assert res["follicle_metric_type"] == "FNPS"

    # Test gradient-guided method as well
    gray = np.ones((100, 100), dtype=np.uint8) * 128
    res_grad = separate_and_count_follicles_gradient(mask, img_gray=gray, pixel_spacing_mm=0.1)
    assert res_grad["count"] == 2
    assert res_grad["fnps"] == 2
    assert res_grad["follicle_metric_type"] == "FNPS"


def test_get_automatic_calibration_uncalibrated_returns_none():
    res = get_automatic_calibration("uncalibrated_raster.png", None)
    assert res["calibrated"] is False
    assert res["pixel_spacing_mm"] is None
    assert res["source"] == "default_uncalibrated"


def test_calibrate_by_two_point_caliper():
    # 100 px distance representing 10.0 mm -> 0.1 mm/px
    res = calibrate_by_two_point_caliper([50.0, 50.0], [50.0, 150.0], 10.0)
    assert res["calibrated"] is True
    assert res["pixel_spacing_mm"] == 0.1
    assert res["source"] == "manual_caliper"

    # Degenerate case: same points
    res_invalid = calibrate_by_two_point_caliper([50.0, 50.0], [50.0, 50.0], 10.0)
    assert res_invalid["calibrated"] is False
    assert res_invalid["pixel_spacing_mm"] is None


def test_manual_calibrate_endpoint(clinical_env):
    client = clinical_env["client"]
    study_id = clinical_env["study_id"]
    image_id = clinical_env["image_id"]
    headers = clinical_env["headers"]
    engine = clinical_env["engine"]

    payload = {
        "point1": [100.0, 100.0],
        "point2": [100.0, 200.0],
        "known_distance_mm": 20.0,
    }
    url = f"/api/cases/{study_id}/images/{image_id}/calibrate"
    page = {"tab_id": "calib-tab-000000001", "page_instance_id": "calib-page-0000000001"}

    # A scale change must not bypass the case-edit lease or the review revision CAS.
    assert client.post(url, json=payload, headers=headers).status_code == 423
    lease = client.post(f"/api/workspace/cases/{study_id}/lease", json=page, headers=headers).json()
    lease_headers = {
        **headers,
        "X-Case-Lease-Token": lease["lease_token"],
        "X-Case-Page-Instance-Id": page["page_instance_id"],
    }
    assert client.post(url, json=payload, headers=lease_headers).status_code == 422
    stale = client.post(url, json=payload, headers={**lease_headers, "X-Case-Expected-Revision": "5"})
    assert stale.status_code == 409

    response = client.post(url, json=payload, headers={**lease_headers, "X-Case-Expected-Revision": "0"})
    assert response.status_code == 200
    data = response.json()
    assert data["calibrated"] is True
    assert data["pixel_spacing_mm"] == 0.2
    assert data["calibration_source"] == "MANUAL_CALIPER"
    assert data["review_revision"] == 1

    # Verify database updated
    with Session(engine) as db:
        img_db = db.query(ImageModel).filter(ImageModel.id == image_id).first()
        assert img_db is not None
        assert img_db.pixel_spacing_mm == 0.2
        assert img_db.calibration_source == "MANUAL_CALIPER"
        assert db.get(StudyModel, study_id).review_revision == 1

        # Verify Audit log created
        audit = (
            db.query(AuditLogModel)
            .filter(
                AuditLogModel.entity_id == image_id,
                AuditLogModel.action_type == "IMAGE_CALIBRATE_MANUAL",
            )
            .first()
        )
        assert audit is not None
        assert audit.details["known_distance_mm"] == 20.0


def test_ovarian_volume_calculation():
    # D1 = 30 mm (3 cm), D2 = 20 mm (2 cm), D3 = 20 mm (2 cm)
    # V = pi / 6 * 3 * 2 * 2 = 2 * pi = 6.283... -> rounded 6.28 mL
    vol = calculate_prolate_ellipsoid_volume_ml(30.0, 20.0, 20.0)
    assert vol == 6.28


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


def test_ovarian_volume_endpoint_and_pcom_criteria(clinical_env):
    client = clinical_env["client"]
    study_id = clinical_env["study_id"]
    headers = clinical_env["headers"]

    # Test case 1: Normal volume (< 10 mL), Monash 2018/2023
    before_writes = _write_snapshot(clinical_env["engine"], study_id)
    resp1 = client.post(
        f"/api/cases/{study_id}/ovarian-volume",
        json={
            "laterality": "RIGHT",
            "d1_mm": 30.0,
            "d2_mm": 20.0,
            "d3_mm": 20.0,
            "so_luong_nang_noan_2_9mm": 8,
            "guideline": "monash_2018_2023",
        },
        headers=headers,
    )
    assert resp1.status_code == 200
    data1 = resp1.json()
    assert data1["volume_ml"] == 6.28
    assert data1["calculation_status"] == "CALCULATED"
    assert data1["pcom_morphology"]["status"] == "PCOM_CRITERIA_NOT_MET"
    assert "LƯU Ý LÂM SÀNG" in data1["pcom_morphology"]["clinical_disclaimer"]

    # Test case 2: PCOM criteria met by volume (>= 10 mL)
    # D1 = 40 mm, D2 = 30 mm, D3 = 30 mm -> V = pi / 6 * 4 * 3 * 3 = 18.85 mL
    resp2 = client.post(
        f"/api/cases/{study_id}/ovarian-volume",
        json={
            "laterality": "RIGHT",
            "d1_mm": 40.0,
            "d2_mm": 30.0,
            "d3_mm": 30.0,
            "so_luong_nang_noan_2_9mm": 5,
            "guideline": "monash_2018_2023",
        },
        headers=headers,
    )
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["volume_ml"] == 18.85
    assert data2["pcom_morphology"]["status"] == "PCOM_CRITERIA_MET"
    assert data2["pcom_morphology"]["criteria_met"]["volume_threshold_met"] is True
    # Stateless endpoint: nothing may be persisted.
    assert _write_snapshot(clinical_env["engine"], study_id) == before_writes
