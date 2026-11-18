"""Protected bundles preserve source coordinates and identify the exact saved result."""

import json
from datetime import UTC, datetime, timedelta
from io import BytesIO
from zipfile import ZipFile

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.security import get_current_user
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
    lay_db,
)
from backend.services.inference_engine import InferenceEngine
from backend.services.preprocessor import UltrasoundPreprocessor


@pytest.fixture
def bundle_env(tmp_path, doctor_access):
    engine = create_engine(f"sqlite:///{tmp_path / 'bundle.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    source = np.full((90, 150), 60, dtype=np.uint8)
    path = tmp_path / "source.png"
    assert cv2.imwrite(str(path), source)
    preprocessor = UltrasoundPreprocessor(target_size=(512, 512))

    def rle(x):
        mask = np.zeros_like(source)
        mask[20:40, x : x + 18] = 1
        mask[50:70, x : x + 18] = 1
        padded, _ = preprocessor.letterbox_resize(mask, la_mat_na=True)
        return InferenceEngine.mask_to_rle(padded)

    now = datetime.now(UTC)
    with Session(engine) as db:
        db.add_all(
            [
                FacilityModel(id="FAC-DEFAULT-TEST", facility_code="TEST-BUNDLE", name="Test"),
                FacilityModel(id="other-fac", facility_code="OTHER-BUNDLE", name="Other"),
            ]
        )
        db.flush()
        db.add_all(
            [
                UserModel(
                    id="test-doctor",
                    username="doctor",
                    full_name="Doctor",
                    role="DOCTOR",
                    facility_id="FAC-DEFAULT-TEST",
                ),
                PatientModel(id="patient", anonymized_pid="BUNDLE-PATIENT"),
            ]
        )
        db.flush()
        db.add_all(
            [
                StudyModel(
                    id="study",
                    patient_id="patient",
                    study_date="2026-11-15",
                    facility_id="FAC-DEFAULT-TEST",
                    assignee_id="test-doctor",
                ),
                StudyModel(id="foreign-study", patient_id="patient", study_date="2026-11-15", facility_id="other-fac"),
            ]
        )
        db.flush()
        db.add_all(
            [
                ImageModel(
                    id="image",
                    study_id="study",
                    filename="source.png",
                    raw_path=str(path),
                    width=150,
                    height=90,
                    pixel_spacing_mm=0.2,
                    calibration_source="MANUAL",
                ),
                ImageModel(id="foreign", study_id="foreign-study", filename="source.png", raw_path=str(path)),
            ]
        )
        db.flush()
        db.add_all(
            [
                PredictionModel(
                    id="prediction-old",
                    image_id="image",
                    raw_mask_rle=rle(15),
                    measurements={},
                    created_at=now - timedelta(minutes=1),
                ),
                PredictionModel(
                    id="prediction-new", image_id="image", raw_mask_rle=rle(95), measurements={}, created_at=now
                ),
                PredictionModel(id="prediction-foreign", image_id="foreign", raw_mask_rle=rle(15), measurements={}),
                ReviewModel(
                    id="review-old", image_id="image", verified_mask_rle=rle(15), created_at=now - timedelta(minutes=1)
                ),
                ReviewModel(id="review-new", image_id="image", verified_mask_rle=rle(95), created_at=now),
                ReviewModel(id="review-foreign", image_id="foreign", verified_mask_rle=rle(15)),
            ]
        )
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app) as client:
            yield client, engine, tmp_path
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def _bundle(response, prefix):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["cache-control"] == "no-store"
    assert "attachment" in response.headers["content-disposition"]
    with ZipFile(BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {f"{prefix}_{name}" for name in ("mask.png", "instance.png", "items.json")}
        arrays = [
            cv2.imdecode(np.frombuffer(archive.read(f"{prefix}_{name}.png"), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
            for name in ("mask", "instance")
        ]
        metadata = json.loads(archive.read(f"{prefix}_items.json"))
    return *arrays, metadata


def test_bundle_contains_matching_source_semantic_instance_and_json_without_disk_artifacts(bundle_env):
    client, engine, tmp_path = bundle_env
    before = set(tmp_path.iterdir())
    semantic, instances, metadata = _bundle(client.get("/api/images/image/follicles.zip"), "reviewed")
    assert semantic.shape == instances.shape == (90, 150)
    assert semantic.dtype == np.uint8 and set(np.unique(semantic)) == {0, 255}
    assert instances.dtype == np.uint16
    assert set(np.unique(instances)) - {0} == {item["id"] for item in metadata["items"]}
    assert metadata["count"] == 2
    for item in metadata["items"]:
        assert np.count_nonzero(instances == item["id"]) == item["area_px"]
    assert np.all(semantic[instances > 0] == 255)
    assert metadata["selected_result"] == {"kind": "reviewed", "id": "review-new", "image_id": "image"}
    assert metadata["calibration"]["pixel_spacing_mm"] == 0.2
    assert metadata["calibration"]["calibration_source"] == "MANUAL"
    assert metadata["overlay_alpha"] == 0.4
    assert metadata["overlay_included"] is False
    assert metadata["source_image_included"] is False
    assert metadata["overlay_exclusion_reason"] == "RESEARCH_SOURCE_EXPORT_GATE"
    assert "overlay" not in metadata["files"]
    assert "overlay" not in metadata["sha256"]
    assert metadata["region_semantics"] == "UNCONFIRMED"
    assert metadata["coordinate_space"] == "decoded-source-image"
    assert set(tmp_path.iterdir()) == before
    with Session(engine) as db:
        assert (
            db.query(AuditLogModel).filter_by(action_type="CLINICAL_FOLLICLE_BUNDLE_READ", entity_id="image").count()
            == 1
        )


@pytest.mark.parametrize(
    "kind,result_id,key", [("reviewed", "review-old", "review_id"), ("ai", "prediction-old", "prediction_id")]
)
def test_explicit_result_selection_never_silently_uses_newer_mask(bundle_env, kind, result_id, key):
    client, _, _ = bundle_env
    semantic, _, metadata = _bundle(client.get(f"/api/images/image/follicles.zip?kind={kind}&{key}={result_id}"), kind)
    assert semantic[30, 23] == 255 and semantic[30, 103] == 0
    assert metadata["selected_result"]["id"] == result_id
    assert metadata["selected_result"]["kind"] == kind


@pytest.mark.parametrize(
    "query,status",
    [
        ("kind=ai&review_id=review-old", 422),
        ("kind=reviewed&prediction_id=prediction-old", 422),
        ("kind=ai&prediction_id=prediction-foreign", 404),
        ("kind=reviewed&review_id=review-foreign", 404),
    ],
)
def test_bundle_rejects_conflicting_kinds_and_results_from_other_images(bundle_env, query, status):
    client, _, _ = bundle_env
    assert client.get(f"/api/images/image/follicles.zip?{query}").status_code == status


def test_bundle_keeps_facility_access_isolation(bundle_env):
    client, _, _ = bundle_env
    assert client.get("/api/images/foreign/follicles.zip?kind=ai").status_code == 404


def test_bundle_requires_authentication(bundle_env):
    client, _, _ = bundle_env
    override = app.dependency_overrides.pop(get_current_user)
    try:
        assert client.get("/api/images/image/follicles.zip").status_code == 401
    finally:
        app.dependency_overrides[get_current_user] = override


def test_uncalibrated_bundle_does_not_guess_physical_counts(bundle_env):
    client, engine, _ = bundle_env
    with Session(engine) as db:
        image = db.get(ImageModel, "image")
        image.pixel_spacing_mm = None
        image.calibration_source = None
        db.commit()
    _, _, metadata = _bundle(client.get("/api/images/image/follicles.zip?kind=ai"), "ai")
    assert metadata["count_in_range"] is None
    assert metadata["calibration"]["pixel_spacing_mm"] is None
    assert metadata["calibrated"] is False
