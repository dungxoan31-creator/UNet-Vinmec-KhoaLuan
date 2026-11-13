"""Synthetic-fixture API smoke test for the research segmentation and review flow."""

import base64
import uuid

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.db.database import (
    AuditLogModel,
    Base,
    FacilityModel,
    ImageModel,
    ReviewModel,
    StudyModel,
    UserModel,
    lay_db,
)

pytestmark = pytest.mark.usefixtures("doctor_access")


def synthetic_fixture_image():
    from scripts.generate_synthetic_e2e_fixtures import THU_MUC_FIXTURES, sinh_fixtures

    anh = THU_MUC_FIXTURES / "synthetic_left.png"
    if not anh.is_file():
        sinh_fixtures()
    if not anh.is_file():
        raise FileNotFoundError(f"Synthetic E2E fixture was not generated: {anh}")
    return anh


def test_upload_predict_edit_confirm_and_retrieve(tmp_path, monkeypatch, active_case_lease):
    from backend.app.config import model_registry
    from backend.app.main import app
    from backend.app.routers import inference
    from tests.helpers.synthetic_inference import bat_suy_luan_tong_hop

    bat_suy_luan_tong_hop(monkeypatch, model_registry)

    duong_dan_anh = synthetic_fixture_image()
    assert duong_dan_anh.is_file()
    assert model_registry.lay_bo_chuyen_doi_chinh().is_loaded

    db_engine = create_engine(
        f"sqlite:///{tmp_path / 'smoke.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(db_engine)
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(upload_dir))
    with Session(db_engine) as db:
        fac = FacilityModel(id="FAC-DEFAULT-TEST", facility_code="FAC-DEFAULT-TEST", name="Default Facility", is_active=True)
        doc = UserModel(id="test-doctor", username="doctor", full_name="Test Doctor", role="DOCTOR", facility_id="FAC-DEFAULT-TEST")
        db.add(fac)
        db.add(doc)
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

            predicted = client.post(f"/api/predict/{ma_anh}?generate_overlay=true", headers=headers_quyen_giu)
            assert predicted.status_code == 200, predicted.text
            du_doan = predicted.json()
            assert du_doan["prediction_id"]
            assert du_doan["overlay_base64"].startswith("data:image/png;base64,")
            assert du_doan["original_image_base64"].startswith("data:image/png;base64,")
            from ai_training.dataset_loader import cv2_imread_unicode
            from backend.services.preprocessor import UltrasoundPreprocessor

            original_png = base64.b64decode(du_doan["original_image_base64"].split(",", 1)[1])
            displayed_gray = cv2.imdecode(np.frombuffer(original_png, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            source_gray = cv2_imread_unicode(str(duong_dan_anh), cv2.IMREAD_GRAYSCALE)
            expected_gray, _ = UltrasoundPreprocessor(target_size=(512, 512)).letterbox_resize(source_gray)
            assert np.array_equal(displayed_gray, expected_gray), "API and evaluator must decode the same grayscale pixels"
            assert du_doan["provenance"]["pixel_spacing_mm"] is None
            assert du_doan["measurements"]["max_diameter_mm"] is None
            assert du_doan["measurements"]["total_area_cm2"] is None
            assert du_doan["cdss_classification"] == {}

            rle = du_doan["rle_mask"]
            adapter = model_registry.lay_bo_chuyen_doi_chinh()
            edited_mask = adapter.engine.rle_to_mask(rle)
            edited_mask[0:4, 0:4] = 1 - edited_mask[0:4, 0:4]
            edited_rle = adapter.engine.mask_to_rle(edited_mask)
            assert edited_rle != rle

            for endpoint in ("/api/review", "/api/v1/cases/confirm"):
                for action, final_mask in (
                    ("ACCEPTED_RAW", edited_rle),
                    ("MODIFIED", rle),
                    ("REJECTED_ALL", edited_rle if not np.any(adapter.engine.rle_to_mask(rle)) else rle),
                    ("INVENTED", rle),
                ):
                    invalid_review = client.post(
                        endpoint,
                        json={
                            "image_id": ma_anh,
                            "prediction_id": du_doan["prediction_id"],
                            "doctor_action": action,
                            "verified_mask_rle": final_mask,
                            "expected_revision": du_doan["review_revision"],
                            "request_id": str(uuid.uuid4()),
                            **lease,
                        },
                    )
                    assert invalid_review.status_code == 422, (endpoint, action, invalid_review.text)

            with Session(db_engine) as db:
                assert db.query(ReviewModel).count() == 0

            review_request = {
                "image_id": ma_anh,
                "prediction_id": du_doan["prediction_id"],
                "doctor_id": "TEST_REVIEWER",
                "doctor_action": "MODIFIED",
                "verified_mask_rle": edited_rle,
                "time_spent_seconds": 1,
                "expected_revision": du_doan["review_revision"],
                "request_id": str(uuid.uuid4()),
                **lease,
            }
            reviewed = client.post("/api/review", json=review_request)
            assert reviewed.status_code == 200, reviewed.text
            assert reviewed.json()["is_ground_truth"] is False
            assert reviewed.json()["message"] == "Đã lưu mask rà soát và nhật ký thao tác."

            replayed = client.post("/api/v1/cases/confirm", json=review_request)
            assert replayed.status_code == 200, replayed.text
            assert replayed.json()["review_id"] == reviewed.json()["review_id"]
            assert replayed.json()["is_ground_truth"] is False
            assert replayed.json()["message"] == reviewed.json()["message"]

            ca_benh = client.get(f"/api/cases/{study_id}")
            assert ca_benh.status_code == 200, ca_benh.text
            saved = ca_benh.json()
            assert saved["status"] == "REVIEWED"
            assert saved["images"][0]["prediction"]["rle_mask"] == rle
            assert saved["images"][0]["review"]["verified_mask_rle"] == edited_rle
            assert saved["images"][0]["review"]["time_spent_seconds"] == 1

        with Session(db_engine) as db:
            ban_ghi_anh = db.get(ImageModel, ma_anh)
            study = db.get(StudyModel, study_id)
            ban_xem_xet = db.get(ReviewModel, reviewed.json()["review_id"])
            audit = db.query(AuditLogModel).filter(AuditLogModel.entity_id == ban_xem_xet.id).one()
            upload_audit = db.query(AuditLogModel).filter(
                AuditLogModel.entity_id == ma_anh,
                AuditLogModel.action_type == "UPLOAD_IMAGE",
            ).one()
            assert ban_ghi_anh.pixel_spacing_mm is None
            assert study.device_vendor is None
            assert study.patient_id is None
            assert ban_xem_xet.is_official_ground_truth is False
            assert ban_xem_xet.doctor_id == "doctor"
            assert audit.actor_id == "doctor"
            assert upload_audit.actor_id == "doctor"
    finally:
        app.dependency_overrides.pop(lay_db, None)
        db_engine.dispose()


def test_upload_with_unknown_study_does_not_leave_file(tmp_path, monkeypatch):
    from backend.app.main import app
    from backend.app.routers import inference

    db_engine = create_engine(
        f"sqlite:///{tmp_path / 'unknown_study.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(db_engine)
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(upload_dir))

    def temporary_db():
        with Session(db_engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        duong_dan_anh = synthetic_fixture_image()
        with TestClient(app) as client, duong_dan_anh.open("rb") as anh:
            phan_hoi = client.post(
                "/api/upload",
                data={"study_id": "missing-study"},
                files={"file": (duong_dan_anh.name, anh, "image/png")},
            )
        assert phan_hoi.status_code == 404
        assert list(upload_dir.iterdir()) == []
        with Session(db_engine) as db:
            assert db.query(ImageModel).count() == 0
    finally:
        app.dependency_overrides.pop(lay_db, None)
        db_engine.dispose()
