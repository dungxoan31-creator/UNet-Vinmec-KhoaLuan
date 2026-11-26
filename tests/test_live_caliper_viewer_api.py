"""
Test live integration of Caliper Removal and Denoising via REST API:
- GET /api/images/{image_id}/viewer-source?enable_caliper_removal=true&denoise_method=lee
- POST /api/predict/{image_id}?enable_caliper_removal=true&denoise_method=lee
"""

import base64
from datetime import date

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from tests.test_vinmec_api_smoke import synthetic_fixture_image

from backend.db.database import (
    Base,
    FacilityModel,
    ImageModel,
    PatientModel,
    StudyModel,
    UserModel,
    lay_db,
)

pytestmark = pytest.mark.usefixtures("doctor_access")


def test_viewer_source_with_caliper_removal_and_denoise(tmp_path, monkeypatch):
    from backend.app.main import app

    # Create dummy image with a synthetic crosshair caliper on it
    img_np = np.ones((512, 512), dtype=np.uint8) * 80
    # Add crosshair caliper mark at center
    cv2.line(img_np, (240, 256), (272, 256), 255, 2)
    cv2.line(img_np, (256, 240), (256, 272), 255, 2)

    tep_anh = tmp_path / "test_caliper.png"
    cv2.imwrite(str(tep_anh), img_np)

    # Set up test database
    db_engine = create_engine(f"sqlite:///{tmp_path / 'caliper_test.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(db_engine)

    with Session(db_engine) as db:
        fac = db.query(FacilityModel).filter_by(id="FAC-DEFAULT-TEST").first()
        if not fac:
            fac = FacilityModel(
                id="FAC-DEFAULT-TEST", facility_code="FAC-DEFAULT-TEST", name="Default Facility", is_active=True
            )
            db.add(fac)
        doc = db.query(UserModel).filter_by(id="test-doctor").first()
        if not doc:
            doc = UserModel(
                id="test-doctor",
                full_name="Test Doctor",
                role="DOCTOR",
                facility_id="FAC-DEFAULT-TEST",
            )
            db.add(doc)
            db.flush()
        benh_nhan = PatientModel(id="PAT-001", display_name="ANON-PID-001", patient_code="ANON-PID-001")
        study = StudyModel(
            id="ST-001",
            patient_id=benh_nhan.id,
            facility_id="FAC-DEFAULT-TEST",
            assignee_id=doc.id,
            status="ANALYZED",
            study_date=date.today(),
        )
        anh = ImageModel(
            id="IMG-001",
            study_id=study.id,
            filename="test_caliper.png",
            raw_path=str(tep_anh),
            source_content_sha256="hash123",
        )
        db.add_all([benh_nhan, study, anh])
        db.commit()

    def override_get_db():
        with Session(db_engine) as session:
            yield session

    app.dependency_overrides[lay_db] = override_get_db
    client = TestClient(app)

    try:
        # 1. Call viewer-source with caliper removal OFF
        resp_raw = client.get("/api/images/IMG-001/viewer-source?enable_caliper_removal=false&denoise_method=none")
        assert resp_raw.status_code == 200, resp_raw.text
        data_raw = resp_raw.json()
        assert data_raw["image_id"] == "IMG-001"
        assert data_raw["caliper_removed"] is False
        assert "data:image/png;base64," in data_raw["original_image_base64"]

        # 2. Verify caliper removal is fail-closed with 422 per clinical safety protocol
        resp_locked = client.get("/api/images/IMG-001/viewer-source?enable_caliper_removal=true&denoise_method=lee")
        assert resp_locked.status_code == 422
        assert "Tự động xóa caliper chưa được xác thực" in resp_locked.json()["detail"]

        # 3. Call viewer-source with caliper removal OFF and Lee filter active
        resp_clean = client.get("/api/images/IMG-001/viewer-source?enable_caliper_removal=false&denoise_method=lee")
        assert resp_clean.status_code == 200, resp_clean.text
        data_clean = resp_clean.json()
        assert data_clean["caliper_removed"] is False
        assert data_clean["denoise_method"] == "lee"
        assert "data:image/png;base64," in data_clean["original_image_base64"]

        # Decode cleaned image and verify valid shape
        byte_sach = base64.b64decode(data_clean["original_image_base64"].split(",")[1])
        clean_arr = cv2.imdecode(np.frombuffer(byte_sach, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        assert clean_arr is not None
        assert clean_arr.shape == (512, 512)

    finally:
        app.dependency_overrides.pop(lay_db, None)


def test_predict_with_caliper_removal_and_denoise(tmp_path, monkeypatch, active_case_lease, synthetic_fixture_image):
    from backend.app.config import model_registry
    from backend.app.main import app
    from tests.helpers.synthetic_inference import bat_suy_luan_tong_hop

    bat_suy_luan_tong_hop(monkeypatch, model_registry)

    duong_dan_anh = synthetic_fixture_image
    assert duong_dan_anh.is_file()
    assert model_registry.lay_bo_chuyen_doi_chinh().is_loaded

    db_engine = create_engine(
        f"sqlite:///{tmp_path / 'caliper_predict_test.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(db_engine)

    with Session(db_engine) as db:
        fac = db.query(FacilityModel).filter_by(id="FAC-DEFAULT-TEST").first()
        if not fac:
            fac = FacilityModel(
                id="FAC-DEFAULT-TEST", facility_code="FAC-DEFAULT-TEST", name="Default Facility", is_active=True
            )
            db.add(fac)
        doc = db.query(UserModel).filter_by(id="test-doctor").first()
        if not doc:
            doc = UserModel(
                id="test-doctor",
                full_name="Test Doctor",
                role="DOCTOR",
                facility_id="FAC-DEFAULT-TEST",
            )
            db.add(doc)
        benh_nhan = PatientModel(id="PAT-002", display_name="ANON-PID-002", patient_code="ANON-PID-002")
        db.add(benh_nhan)
        db.commit()

    def temporary_db():
        with Session(db_engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app) as client:
            with duong_dan_anh.open("rb") as anh:
                uploaded = client.post("/api/upload", files={"file": (duong_dan_anh.name, anh, "image/png")})
            assert uploaded.status_code == 200, uploaded.text
            ma_anh = uploaded.json()["image_id"]
            study_id = uploaded.json()["study_id"]
            lease = active_case_lease(client, study_id)
            headers_quyen_giu = {
                "X-Case-Lease-Token": lease["lease_token"],
                "X-Case-Page-Instance-Id": lease["page_instance_id"],
                "X-Case-Expected-Revision": "0",
            }

            # Run prediction with caliper removal ON -> must fail-closed with 422
            predict_url_locked = (
                f"/api/predict/{ma_anh}?enable_caliper_removal=true&denoise_method=lee&generate_overlay=true"
            )
            predicted_locked = client.post(predict_url_locked, headers=headers_quyen_giu)
            assert predicted_locked.status_code == 422
            assert "Tự động xóa caliper chưa được xác thực" in predicted_locked.json()["detail"]

            # Run prediction with caliper removal OFF and speckle filtering active -> must succeed with 200
            predict_url = f"/api/predict/{ma_anh}?enable_caliper_removal=false&denoise_method=lee&generate_overlay=true"
            predicted = client.post(predict_url, headers=headers_quyen_giu)
            assert predicted.status_code == 200, predicted.text
            du_doan = predicted.json()
            assert du_doan["prediction_id"]
            assert du_doan["overlay_base64"].startswith("data:image/png;base64,")
            assert du_doan["original_image_base64"].startswith("data:image/png;base64,")
            assert "rle_mask" in du_doan
            assert "measurements" in du_doan
    finally:
        app.dependency_overrides.pop(lay_db, None)
