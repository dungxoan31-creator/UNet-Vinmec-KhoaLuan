"""Exported AI and reviewed masks use the decoded source image coordinates."""

import io
import zipfile

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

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
from backend.services.inference_engine import InferenceEngine
from backend.services.preprocessor import UltrasoundPreprocessor

pytestmark = pytest.mark.usefixtures("doctor_access")


def test_export_reviewed_mask_at_original_resolution(tmp_path, active_case_lease, monkeypatch):
    from backend.app.config import model_registry
    from backend.app.main import app
    from tests.helpers.synthetic_inference import bat_suy_luan_tong_hop

    bat_suy_luan_tong_hop(monkeypatch, model_registry)

    engine = create_engine(f"sqlite:///{tmp_path / 'masks.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    nguon = np.zeros((300, 500), dtype=np.uint8)
    nguon[30:270, 40:460] = 100
    duong_dan_anh = tmp_path / "source.png"
    assert cv2.imwrite(str(duong_dan_anh), nguon)
    preprocessor = UltrasoundPreprocessor(target_size=(512, 512))
    mat_na_tho = np.zeros_like(nguon)
    mat_na_tho[100:150, 100:150] = 1
    reviewed_mask = np.zeros_like(nguon)
    reviewed_mask[100:150, 300:350] = 1
    raw_512, _ = preprocessor.letterbox_resize(mat_na_tho, la_mat_na=True)
    reviewed_512, _ = preprocessor.letterbox_resize(reviewed_mask, la_mat_na=True)

    with Session(engine) as db:
        db.add(UserModel(id="test-doctor", full_name="Test Doctor", role="DOCTOR"))
        db.add(PatientModel(id="patient", display_name="TEST-MASK-EXPORT", patient_code="TEST-MASK-EXPORT"))
        db.add(StudyModel(id="study", patient_id="patient", study_date="2026-10-08"))
        db.add(ImageModel(id="image", study_id="study", filename="source.png", raw_path=str(duong_dan_anh), width=500, height=300))
        db.add(PredictionModel(id="prediction", image_id="image", raw_mask_rle=InferenceEngine.mask_to_rle(raw_512), measurements={}))
        db.add(ReviewModel(id="review", image_id="image", prediction_id="prediction", verified_mask_rle=InferenceEngine.mask_to_rle(reviewed_512)))
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app) as client:
            lease = active_case_lease(client, "study")
            headers_quyen_giu = {
                "X-Case-Lease-Token": lease["lease_token"],
                "X-Case-Page-Instance-Id": lease["page_instance_id"],
            }
            reviewed = client.get("/api/images/image/follicles.zip?kind=reviewed")
            raw = client.get("/api/images/image/follicles.zip?kind=ai")
            rejected_without_lease = client.post("/api/v1/segment?image_id=image")
            uncalibrated = client.post("/api/v1/segment?image_id=image", headers=headers_quyen_giu)
        assert reviewed.status_code == 200
        assert raw.status_code == 200
        assert rejected_without_lease.status_code == 423
        assert uncalibrated.status_code == 200, uncalibrated.text
        assert uncalibrated.json()["provenance"]["pixel_spacing_mm"] is None
        assert uncalibrated.json()["measurements"]["max_diameter_mm"] is None
        # /api/v1/segment is a stateless preview: it must not add predictions or reviews.
        with Session(engine) as db:
            assert db.query(PredictionModel).count() == 1 and db.query(ReviewModel).count() == 1
            assert (db.get(StudyModel, "study").review_revision or 0) == 0
        with zipfile.ZipFile(io.BytesIO(reviewed.content)) as bundle:
            reviewed_png = cv2.imdecode(np.frombuffer(bundle.read("reviewed_mask.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        with zipfile.ZipFile(io.BytesIO(raw.content)) as bundle:
            raw_png = cv2.imdecode(np.frombuffer(bundle.read("ai_mask.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        assert reviewed_png.shape == raw_png.shape == nguon.shape
        assert reviewed_png[125, 325] == 255 and reviewed_png[125, 125] == 0
        assert raw_png[125, 125] == 255 and raw_png[125, 325] == 0
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()
