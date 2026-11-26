"""Role boundaries for clinical creation and evaluation metrics."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.routers.auth import create_access_token
from backend.db.database import (
    Base,
    ImageModel,
    PatientModel,
    PredictionModel,
    ReviewModel,
    StudyModel,
    UserModel,
    lay_db,
)


@pytest.fixture
def test_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-secret-key-for-uc73-74-75-verification-123456")
    db_file = tmp_path / "test_uc73_75.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)

    # Populate users used by the role-specific endpoint scenarios.
    with Session(engine) as db:
        nguoi_dung_bac_si = UserModel(
            id="u-doc",
            full_name="Dr. Test",
            role="DOCTOR",
        )
        nguoi_dung_quan_tri = UserModel(
            id="u-admin",
            full_name="Admin Test",
            role="ADMIN",
        )
        tech_user = UserModel(
            id="u-tech",
            full_name="Tech Test",
        )
        nguoi_dung_nguoi_xem_xet = UserModel(
            id="u-reviewer",
            full_name="Senior Reviewer Test",
        )
        db.add_all([nguoi_dung_bac_si, nguoi_dung_quan_tri, tech_user, nguoi_dung_nguoi_xem_xet])

        benh_nhan = PatientModel(
            id="pat-01",
            display_name="PID-ANON-001", patient_code="PID-ANON-001",
        )
        db.add(benh_nhan)

        # Populate a sample study, image, prediction, review for UC-73
        study = StudyModel(
            id="std-01",
            patient_id="pat-01",
            study_date=datetime.now(UTC).date().isoformat(),
            review_revision=1,
            status="REVIEWED",
        )
        db.add(study)

        # Create dummy image on disk
        img_file = tmp_path / "raw_image.jpg"
        import cv2
        import numpy as np

        dummy_img = np.zeros((512, 512, 3), dtype=np.uint8)
        cv2.imwrite(str(img_file), dummy_img)

        import hashlib

        img_sha = hashlib.sha256(img_file.read_bytes()).hexdigest()

        anh = ImageModel(
            id="img-01",
            study_id="std-01",
            filename="raw_image.jpg",
            raw_path=str(img_file),
            source_content_sha256=img_sha,
            width=512,
            height=512,
            laterality="L",
        )
        db.add(anh)

        # Binary RLE for 512x512
        rle = {"shape": [512, 512], "counts": [262144, 262144], "first_value": 0}
        pred = PredictionModel(
            id="pred-01",
            image_id="img-01",
            raw_mask_rle=rle,
            measurements={},
            model_version="unetplusplus_resnet34",
            provenance_json={"arch": "unetplusplus_resnet34"},
        )
        db.add(pred)

        ban_xem_xet = ReviewModel(
            id="rev-01",
            image_id="img-01",
            prediction_id="pred-01",
            doctor_id="u-doc",
            doctor_action="ACCEPTED_RAW",
            verified_mask_rle=rle,
            ground_truth_confirmed_by="u-doc",
            ground_truth_confirmed_at=datetime.now(UTC),
            ground_truth_mask_sha256="0" * 64,
            lesion_type="CYST",
            created_at=datetime.now(UTC),
        )
        db.add(ban_xem_xet)
        db.commit()

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[lay_db] = override_db
    client = TestClient(app)

    doc_token = create_access_token({"sub": "u-doc", "uid": "u-doc", "role": "DOCTOR"})
    admin_token = create_access_token({"sub": "u-admin", "uid": "u-admin", "role": "ADMIN"})
    tech_token = create_access_token({"sub": "u-tech", "uid": "u-tech", "role": "TECHNICIAN"})
    reviewer_token = create_access_token({"sub": "u-reviewer", "uid": "u-reviewer", "role": "SENIOR"})

    yield {
        "client": client,
        "engine": engine,
        "doc_headers": {"Authorization": f"Bearer {doc_token}"},
        "admin_headers": {"Authorization": f"Bearer {admin_token}"},
        "tech_headers": {"Authorization": f"Bearer {tech_token}"},
        "reviewer_headers": {"Authorization": f"Bearer {reviewer_token}"},
    }

    app.dependency_overrides.clear()


def test_admin_cannot_create_clinical_cases(test_setup):
    resp = test_setup["client"].post(
        "/api/cases",
        headers={
            **test_setup["admin_headers"],
            "Idempotency-Key": "admin-clinical-case-request",
        },
        json={"study_date": "2026-11-08", "active_ovary_side": "LEFT"},
    )
    assert resp.status_code == 403


def test_admin_can_read_current_evaluation_metrics(test_setup):
    client = test_setup["client"]
    admin_headers = test_setup["admin_headers"]

    metrics = client.get("/api/evaluation/metrics", headers=admin_headers)
    assert metrics.status_code == 200
