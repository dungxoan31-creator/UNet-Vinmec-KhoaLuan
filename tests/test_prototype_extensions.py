"""Source-coordinate calipers, real demo assets and optional persisted HITL feedback."""

import asyncio
import math
import sqlite3
import uuid
from io import BytesIO

import cv2
import numpy as np
import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage, generate_uid
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.main import app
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


def _test_doctor():
    return UserModel(
        id="test-doctor",
        username="doctor",
        full_name="Test Doctor",
        role="DOCTOR",
        facility_id="FAC-DEFAULT-TEST",
    )


@pytest.fixture
def source_case(tmp_path, doctor_access):
    engine = create_engine(f"sqlite:///{tmp_path / 'extensions.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    nguon = np.zeros((300, 800), dtype=np.uint8)
    nguon[20:280, 20:780] = 110
    duong_dan = tmp_path / "source.png"
    assert cv2.imwrite(str(duong_dan), nguon)
    # Build the test rectangle in viewer space so nearest-neighbour inversion is deterministic.
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    mat_na[220:280, 160:300] = 1
    rle = InferenceEngine.mask_to_rle(mat_na)
    with Session(engine) as db:
        db.add(
            FacilityModel(
                id="FAC-DEFAULT-TEST",
                facility_code="FAC-EXTENSIONS-TEST",
                name="Extensions Test Facility",
                is_active=True,
            )
        )
        db.flush()
        db.add(
            UserModel(
                id="test-doctor",
                username="doctor",
                full_name="Test Doctor",
                role="DOCTOR",
                facility_id="FAC-DEFAULT-TEST",
            )
        )
        db.add(PatientModel(id="patient", anonymized_pid="TEST-EXTENSIONS", facility_id="FAC-DEFAULT-TEST"))
        db.add(
            StudyModel(
                id="study",
                patient_id="patient",
                study_date="2026-10-08",
                facility_id="FAC-DEFAULT-TEST",
                assignee_id="test-doctor",
            )
        )
        db.add(
            ImageModel(
                id="image", study_id="study", raw_path=str(duong_dan), filename="source.png", width=800, height=300
            )
        )
        db.add(
            PredictionModel(
                id="prediction", image_id="image", model_version="test-checkpoint", raw_mask_rle=rle, measurements={}
            )
        )
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app) as client:
            yield client, engine, rle, nguon
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_source_png_and_uncalibrated_calipers_use_decoded_dimensions(source_case):
    client, _, rle, nguon = source_case
    anh = client.get("/api/images/image/source.png")
    assert anh.status_code == 200, anh.text
    decoded = cv2.imdecode(np.frombuffer(anh.content, np.uint8), cv2.IMREAD_GRAYSCALE)
    np.testing.assert_array_equal(decoded, nguon)
    result = client.post("/api/images/image/measurements", json={"rle_mask": rle})
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["source_dimensions"] == [800, 300]
    assert data["coordinate_space"] == "decoded-source-image"
    assert data["calibrated"] is False and data["calibration_source"] == "NONE"
    assert data["pixel_spacing_mm"] is None
    assert all(data[key] is None for key in ("max_diameter_mm", "ortho_diameter_mm", "total_area_cm2"))
    pp = UltrasoundPreprocessor()
    _, transform = pp.letterbox_resize(nguon)
    original_mask = pp.inverse_letterbox_mask(InferenceEngine.rle_to_mask(rle), transform)
    contours, _ = cv2.findContours(original_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    dimensions = sorted(cv2.minAreaRect(contours[0])[1], reverse=True)
    assert data["max_diameter_px"] == pytest.approx(dimensions[0], abs=0.01)
    assert data["ortho_diameter_px"] == pytest.approx(dimensions[1], abs=0.01)
    assert data["total_area_px"] == cv2.contourArea(contours[0])
    ton_thuong = data["lesions"][0]
    assert ton_thuong["area_cm2"] is None and ton_thuong["perimeter_mm"] is None
    assert math.dist(*ton_thuong["caliper_dmax_points"]) == pytest.approx(data["max_diameter_px"], abs=0.01)
    assert math.dist(*ton_thuong["caliper_dorth_points"]) == pytest.approx(data["ortho_diameter_px"], abs=0.01)
    for key in ("caliper_dmax_points", "caliper_dorth_points"):
        for original, viewer in zip(ton_thuong[key], ton_thuong[f"viewer_{key}"]):
            assert viewer[0] == pytest.approx(original[0] * 512 / 800)
            assert viewer[1] == pytest.approx(original[1] * 192 / 300 + 160)


def test_source_png_preserves_color_doppler_pixels(source_case, tmp_path):
    client, engine, _rle, _source = source_case
    color_source = np.zeros((64, 96, 3), dtype=np.uint8)
    color_source[:] = (18, 24, 30)
    color_source[16:48, 24:72] = (20, 45, 235)
    color_path = tmp_path / "synthetic-color-source.png"
    assert cv2.imwrite(str(color_path), color_source)
    with Session(engine) as db:
        anh = db.get(ImageModel, "image")
        anh.raw_path = str(color_path)
        anh.width = color_source.shape[1]
        anh.height = color_source.shape[0]
        db.commit()

    phan_hoi = client.get("/api/images/image/source.png")
    assert phan_hoi.status_code == 200, phan_hoi.text
    decoded = cv2.imdecode(np.frombuffer(phan_hoi.content, np.uint8), cv2.IMREAD_COLOR)
    np.testing.assert_array_equal(decoded, color_source)
    assert np.any(decoded[:, :, 2] > decoded[:, :, 0]), "The color channel must survive source-image delivery."


def test_manual_spacing_scales_source_calipers_and_review(source_case, active_case_lease):
    client, engine, rle, _ = source_case
    with Session(engine) as db:
        db.get(ImageModel, "image").pixel_spacing_mm = 0.2
        db.get(ImageModel, "image").calibration_source = "MANUAL"
        db.commit()
    data = client.post("/api/images/image/measurements", json={"rle_mask": rle}).json()
    assert data["calibrated"] is True and data["calibration_source"] == "MANUAL"
    assert data["max_diameter_mm"] == pytest.approx(data["max_diameter_px"] * 0.2, abs=0.01)
    assert data["total_area_cm2"] == pytest.approx(data["total_area_px"] * 0.2**2 / 100, abs=0.001)
    saved_payload = {
        "study_id": "study",
        "image_id": "image",
        "prediction_id": "prediction",
        "verified_mask_rle": rle,
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        **active_case_lease(client, "study"),
    }
    saved = client.post("/api/review", json=saved_payload)
    assert saved.status_code == 200, saved.text
    with Session(engine) as db:
        ban_xem_xet = db.get(ReviewModel, saved.json()["review_id"])
        assert ban_xem_xet.max_diameter_mm == data["max_diameter_mm"]
        assert ban_xem_xet.hitl_feedback["measurement_context"]["calibration_source"] == "MANUAL"


def test_manual_calibration_matching_dicom_scale_stays_manual(source_case, active_case_lease, monkeypatch):
    from backend.services import image_service

    client, engine, rle, _ = source_case
    monkeypatch.setattr(image_service, "trich_xuat_khoang_cach_hieu_chuan_dicom", lambda _path: 0.2)
    with Session(engine) as db:
        db.get(PredictionModel, "prediction").provenance_json = {
            "transform": {
                "scale": 0.64,
                "orig_w": 800,
                "orig_h": 300,
                "new_w": 512,
                "new_h": 192,
                "pad_w": 0,
                "pad_h": 160,
            },
        }
        db.commit()
    lease = active_case_lease(client, "study")
    headers = {
        "X-Case-Lease-Token": lease["lease_token"],
        "X-Case-Page-Instance-Id": lease["page_instance_id"],
        "X-Case-Expected-Revision": "0",
    }
    phan_hoi = client.post("/api/images/image/calibrate?pixel_spacing_mm=0.2", headers=headers)
    assert phan_hoi.status_code == 200, phan_hoi.text
    assert phan_hoi.json()["measurements"]["max_diameter_mm"] == pytest.approx(43.44)
    result = client.post("/api/images/image/measurements", json={"rle_mask": rle})
    assert result.status_code == 200
    assert result.json()["calibration_source"] == "manual_caliper"
    with Session(engine) as db:
        du_doan = db.get(PredictionModel, "prediction")
        assert du_doan.provenance_json["calibration_source"] == "manual_caliper"
        assert du_doan.provenance_json["pixel_spacing_mm"] == pytest.approx(0.2)


def test_legacy_spacing_source_is_unknown(source_case, monkeypatch):
    from backend.services import image_service

    client, engine, rle, _ = source_case
    monkeypatch.setattr(image_service, "trich_xuat_khoang_cach_hieu_chuan_dicom", lambda _path: 0.2)
    with Session(engine) as db:
        db.get(ImageModel, "image").pixel_spacing_mm = 0.2
        db.commit()
    result = client.post("/api/images/image/measurements", json={"rle_mask": rle})
    data = result.json()
    assert data["calibration_source"] == "UNKNOWN"
    assert data["calibrated"] is False
    assert data["pixel_spacing_mm"] is None
    assert data["max_diameter_mm"] is None
    assert data["ortho_diameter_mm"] is None
    assert data["total_area_cm2"] is None


@pytest.mark.parametrize(
    ("tags", "stored", "expected"),
    [
        ((0.2, 0.2), 0.2, "DICOM"),
        ((0.2, 0.4), None, "NONE"),
        ((0.2, 0.2), 0.3, "MANUAL"),
    ],
)
def test_dicom_calibration_badge_requires_actual_isotropic_tags(source_case, tmp_path, tags, stored, expected):
    client, engine, rle, nguon = source_case
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    duong_dan = tmp_path / "source.dcm"
    dicom = FileDataset(str(duong_dan), {}, file_meta=meta, preamble=b"\0" * 128)
    dicom.Modality = "US"
    dicom.Rows, dicom.Columns = nguon.shape
    dicom.PixelSpacing = list(tags)
    dicom.SamplesPerPixel = 1
    dicom.PhotometricInterpretation = "MONOCHROME2"
    dicom.BitsAllocated = dicom.BitsStored = 8
    dicom.HighBit = 7
    dicom.PixelRepresentation = 0
    dicom.PixelData = nguon.tobytes()
    dicom.save_as(duong_dan)
    with Session(engine) as db:
        anh = db.get(ImageModel, "image")
        anh.raw_path = str(duong_dan)
        anh.pixel_spacing_mm = stored
        anh.calibration_source = expected if expected in {"DICOM", "MANUAL"} else None
        db.commit()
    result = client.post("/api/images/image/measurements", json={"rle_mask": rle})
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["calibration_source"] == expected
    assert data["calibrated"] is (stored is not None)
    assert data["pixel_spacing_mm"] == stored
    source_png = client.get("/api/images/image/source.png")
    assert source_png.status_code == 200
    np.testing.assert_array_equal(
        cv2.imdecode(np.frombuffer(source_png.content, np.uint8), cv2.IMREAD_GRAYSCALE), nguon
    )
    reopened = client.get("/api/cases/study").json()["images"][0]
    assert reopened["calibration_source"] == expected


def test_empty_mask_has_zero_source_pixels_without_assumed_mm(source_case):
    client, _, _, _ = source_case
    result = client.post(
        "/api/images/image/measurements",
        json={
            "rle_mask": {
                "shape": [512, 512],
                "counts": [262144],
                "first_val": 0,
            }
        },
    )
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["has_lesion"] is False and data["lesions"] == []
    assert data["max_diameter_px"] == data["ortho_diameter_px"] == data["total_area_px"] == 0
    assert data["max_diameter_mm"] is None and data["total_area_cm2"] is None


@pytest.mark.parametrize("spacing", [0, -1, float("nan"), float("inf")])
def test_invalid_stored_spacing_does_not_claim_calibration(source_case, spacing):
    client, engine, rle, _ = source_case
    with Session(engine) as db:
        db.get(ImageModel, "image").pixel_spacing_mm = spacing
        db.commit()
    result = client.post("/api/images/image/measurements", json={"rle_mask": rle})
    assert result.status_code == 200, result.text
    assert result.json()["calibration_source"] == "NONE"
    assert result.json()["max_diameter_mm"] is None


@pytest.mark.parametrize(
    "mask",
    [
        {"shape": [512, 512], "first_val": 0, "counts": [3]},
        {"shape": [2, 2], "first_val": 0, "counts": [4]},
        {"shape": [512, 512], "first_val": 0, "counts": [0, 262144]},
        {"shape": [512, 512], "first_val": 2, "counts": [262144]},
    ],
)
def test_measurement_rejects_invalid_rle(source_case, mask):
    client, _, _, _ = source_case
    assert client.post("/api/images/image/measurements", json={"rle_mask": mask}).status_code == 422


def test_source_missing_records_and_missing_files_fail_closed(source_case, active_case_lease):
    client, engine, rle, _ = source_case
    assert client.get("/api/images/missing/source.png").status_code == 404
    with Session(engine) as db:
        db.get(ImageModel, "image").raw_path = "does-not-exist.png"
        db.commit()
    assert client.get("/api/images/image/source.png").status_code == 404
    assert client.post("/api/images/image/measurements", json={"rle_mask": rle}).status_code == 404
    # Legacy records without an on-disk source still accept the old review payload.
    saved_payload = {
        "image_id": "image",
        "prediction_id": "prediction",
        "verified_mask_rle": rle,
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        **active_case_lease(client, "study"),
    }
    saved = client.post("/api/review", json=saved_payload)
    assert saved.status_code == 200, saved.text
    with Session(engine) as db:
        ban_xem_xet = db.get(ReviewModel, saved.json()["review_id"])
        assert ban_xem_xet.hitl_feedback["measurement_context"]["status"] == "UNAVAILABLE"
        assert ban_xem_xet.max_diameter_mm is None


def test_survey_persistence_actor_timestamp_and_reopen(source_case, active_case_lease):
    client, engine, rle, _ = source_case
    feedback = {"usability_rating": 4, "issues": ["BOUNDARY_MISMATCH", "FALSE_NEGATIVE"]}
    review_payload = {
        "study_id": "study",
        "image_id": "image",
        "prediction_id": "prediction",
        "doctor_id": "spoofed",
        "verified_mask_rle": rle,
        "hitl_feedback": feedback,
        "time_spent_seconds": 32,
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        **active_case_lease(client, "study"),
    }
    result = client.post("/api/review", json=review_payload)
    assert result.status_code == 200, result.text
    assert result.json()["reviewer_id"] == "doctor"
    assert result.json()["reviewed_at"]
    with Session(engine) as db:
        saved = db.get(ReviewModel, result.json()["review_id"])
        assert all(saved.hitl_feedback[key] == value for key, value in feedback.items())
        assert saved.hitl_feedback["measurement_context"]["status"] == "AVAILABLE"
        assert saved.time_spent_seconds == 32
        audit = db.query(AuditLogModel).filter(AuditLogModel.entity_id == saved.id).one()
        assert audit.details["hitl_feedback"] == saved.hitl_feedback
    anh = client.get("/api/cases/study").json()["images"][0]
    assert all(anh["review"]["hitl_feedback"][key] == value for key, value in feedback.items())
    assert anh["review"]["hitl_feedback"]["measurement_context"]["status"] == "AVAILABLE"
    assert anh["review"]["reviewer_id"] == "doctor"
    assert anh["review"]["reviewed_at"] == result.json()["reviewed_at"]
    assert anh["prediction"]["provenance"]["model_version"] == "test-checkpoint"
    assert anh["pixel_spacing_mm"] is None


@pytest.mark.parametrize(
    "feedback",
    [
        {"usability_rating": 0},
        {"usability_rating": 6},
        {"usability_rating": True},
        {"usability_rating": 1.5},
        {"issues": ["NO_ERROR", "FALSE_POSITIVE"]},
        {"issues": ["UNSUPPORTED"]},
        {"issues": ["NO_ERROR", "NO_ERROR"]},
    ],
)
def test_invalid_survey_is_rejected(source_case, feedback):
    client, _, rle, _ = source_case
    result = client.post(
        "/api/review",
        json={
            "image_id": "image",
            "prediction_id": "prediction",
            "verified_mask_rle": rle,
            "hitl_feedback": feedback,
            "expected_revision": 0,
            "request_id": str(uuid.uuid4()),
        },
    )
    assert result.status_code == 422


def test_retired_sample_catalog_exposes_no_training_images(doctor_access):
    with TestClient(app) as client:
        result = client.get("/api/samples")
        assert result.status_code == 200
        assert result.json() == []
        assert client.get("/api/samples/unknown/image").status_code == 404
        assert client.get("/api/samples/%2e%2e%2fsecret/image").status_code == 404


def test_new_endpoints_require_authentication():
    with TestClient(app) as client:
        assert client.get("/api/samples").status_code == 401
        assert client.get("/api/samples/demo/image").status_code == 401
        assert client.get("/api/images/image/source.png").status_code == 401
        assert client.post("/api/images/image/measurements", json={"rle_mask": {}}).status_code == 401


def test_registry_exposes_only_loaded_engine_checksum_and_threshold(monkeypatch):
    from backend.app.config import model_registry

    adapter = model_registry.lay_bo_chuyen_doi_chinh()
    monkeypatch.setattr(adapter, "is_loaded", True)
    monkeypatch.setattr(adapter.engine, "model_checksum", "a" * 64)
    info = adapter.get_info()
    assert adapter.is_loaded
    assert info["checksum"] == adapter.engine.model_checksum and len(info["checksum"]) == 64
    assert info["threshold"] == adapter.engine.threshold
    for adapter in model_registry.adapters.values():
        if not adapter.is_loaded:
            assert adapter.get_info()["checksum"] is None
            assert adapter.get_info()["threshold"] is None


def test_admin_latency_uses_only_positive_database_observations(source_case, monkeypatch):
    from backend.app.routers.auth import get_current_user

    client, engine, rle, _ = source_case
    assert client.get("/api/admin/models").status_code == 403
    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: UserModel(
            id="test-admin",
            username="admin",
            full_name="Test Admin",
            role="ADMIN",
        ),
    )
    with Session(engine) as db:
        db.get(PredictionModel, "prediction").inference_time_ms = 120
        for ma_du_doan, duration in (("another", 240), ("not-measured", 0), ("invalid", -30)):
            db.add(
                PredictionModel(
                    id=ma_du_doan, image_id="image", raw_mask_rle=rle, measurements={}, inference_time_ms=duration
                )
            )
        db.commit()
    result = client.get("/api/admin/models")
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["mean_inference_latency_ms"] == 180.0 and data["latency_sample_count"] == 2
    assert data["latency_scope"] == "all_recorded_predictions"
    assert data["latency_filter"] == "inference_time_ms > 0"
    assert data["latency_model_version"] is None
    from backend.app.config import model_registry

    primary_info = model_registry.lay_bo_chuyen_doi_chinh().get_info()
    assert data["registered_models"][0]["is_loaded"] == primary_info["is_loaded"]
    assert data["registered_models"][0]["checksum"] == primary_info["checksum"]
    with Session(engine) as db:
        db.query(PredictionModel).update({PredictionModel.inference_time_ms: 0})
        db.commit()
    data = client.get("/api/admin/models").json()
    assert data["mean_inference_latency_ms"] is None and data["latency_sample_count"] == 0


def test_feedback_migration_is_idempotent_and_preserves_old_rows(tmp_path, monkeypatch):
    from backend.db import database

    duong_dan = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{duong_dan}")
    Base.metadata.create_all(engine)
    with sqlite3.connect(duong_dan) as db:
        db.execute("ALTER TABLE reviews DROP COLUMN hitl_feedback")
        db.execute("INSERT INTO patients(id, anonymized_pid) VALUES ('patient', 'PID-legacy')")
        db.execute(
            "INSERT INTO studies "
            "(id, patient_id, study_date, status, ovary_side, contralateral_status, review_revision) "
            "VALUES ('study', 'patient', '2026-10-21', 'WAITING', 'RIGHT', 'NOT_VISUALIZED', 0)"
        )
        db.execute(
            "INSERT INTO images(id, study_id, filename, raw_path) VALUES ('image', 'study', 'legacy.png', 'legacy.png')"
        )
        db.execute(
            "INSERT INTO reviews(id, image_id, doctor_action, verified_mask_rle) VALUES ('legacy', 'image', 'ACCEPTED_RAW', '{}')"
        )
    monkeypatch.setattr(database, "DB_PATH", str(duong_dan))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    database.init_db()
    database.init_db()
    with sqlite3.connect(duong_dan) as db:
        assert db.execute("SELECT hitl_feedback FROM reviews WHERE id='legacy'").fetchone() == (None,)
        columns = [row[1] for row in db.execute("PRAGMA table_info(reviews)")]
        assert columns.count("hitl_feedback") == 1
    engine.dispose()


def test_review_rejects_mismatched_study_even_for_single_image(source_case, active_case_lease):
    client, engine, rle, _ = source_case
    with Session(engine) as db:
        db.add(StudyModel(id="another-study", patient_id="patient", study_date="2026-10-08", review_revision=0))
        db.commit()
    review_payload = {
        "study_id": "another-study",
        "image_id": "image",
        "prediction_id": "prediction",
        "verified_mask_rle": rle,
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        **active_case_lease(client, "another-study"),
    }
    phan_hoi = client.post("/api/review", json=review_payload)
    assert phan_hoi.status_code == 422
    assert phan_hoi.json()["detail"] == "Ảnh không thuộc ca khám."
    with Session(engine) as db:
        assert db.query(ReviewModel).count() == 0


@pytest.mark.parametrize("spacing", ["0", "-0.2", "nan", "inf"])
def test_calibration_rejects_nonpositive_or_nonfinite_spacing(source_case, spacing):
    client, engine, _, _ = source_case
    phan_hoi = client.post(f"/api/images/image/calibrate?pixel_spacing_mm={spacing}")
    assert phan_hoi.status_code == 422
    with Session(engine) as db:
        assert db.get(ImageModel, "image").pixel_spacing_mm is None


@pytest.mark.parametrize(
    "transform",
    [
        None,
        [],
        {"scale": None},
        {"scale": 0},
        {"scale": -0.64},
        {"scale": float("nan")},
        {"scale": float("inf")},
        {"scale": True},
        {"scale": 0.64, "orig_w": 799, "orig_h": 300},
        {"scale": 0.7, "orig_w": 800, "orig_h": 300, "new_w": 512, "new_h": 192, "pad_w": 0, "pad_h": 160},
        {"scale": 0.64, "orig_w": 800, "orig_h": 300, "new_w": 512, "new_h": 192, "pad_w": 0, "pad_h": 0},
    ],
)
def test_manual_calibration_rejects_untrusted_prediction_transform(source_case, active_case_lease, transform):
    client, engine, _, _ = source_case
    with Session(engine) as db:
        db.get(PredictionModel, "prediction").provenance_json = {"transform": transform}
        db.commit()
    lease = active_case_lease(client, "study")
    phan_hoi = client.post(
        "/api/images/image/calibrate?pixel_spacing_mm=0.2",
        headers={
            "X-Case-Lease-Token": lease["lease_token"],
            "X-Case-Page-Instance-Id": lease["page_instance_id"],
            "X-Case-Expected-Revision": "0",
        },
    )
    assert phan_hoi.status_code == 409, phan_hoi.text
    with Session(engine) as db:
        assert db.get(ImageModel, "image").pixel_spacing_mm is None
        assert db.get(PredictionModel, "prediction").measurements == {}


@pytest.mark.parametrize("spacing", ["0", "-0.2", "nan", "inf"])
def test_prediction_rejects_invalid_spacing_before_inference(source_case, spacing, monkeypatch):
    from backend.app.routers import inference

    _, engine, _, _ = source_case
    monkeypatch.setattr(inference, "yeu_cau_quyen_giu_ca_benh_dang_hoat_dong", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(inference.preprocessor, "validate_ultrasound_suitability", lambda _image: {"is_suitable": True})

    def unexpected_preprocessing(_image):
        raise RuntimeError("preprocessing ran")

    monkeypatch.setattr(inference.preprocessor, "preprocess_for_inference", unexpected_preprocessing)
    with Session(engine) as db:
        with pytest.raises(HTTPException) as error:
            inference.run_ai_prediction("image", pixel_spacing_mm=float(spacing), db=db, current_user=_test_doctor())
        assert error.value.status_code == 422
    with Session(engine) as db:
        assert db.get(ImageModel, "image").pixel_spacing_mm is None
        assert db.query(PredictionModel).count() == 1


@pytest.mark.parametrize("spacing", ["0", "-0.2", "nan", "inf"])
def test_upload_rejects_invalid_spacing_before_writing(source_case, spacing):
    client, engine, _, nguon = source_case
    new_source = nguon.copy()
    new_source[30, 30] = 111
    encoded, anh = cv2.imencode(".png", new_source)
    assert encoded
    phan_hoi = client.post(
        "/api/upload",
        data={"study_id": "study", "pixel_spacing_mm": spacing},
        files={"file": ("new.png", anh.tobytes(), "image/png")},
    )
    assert phan_hoi.status_code == 422
    with Session(engine) as db:
        assert db.query(ImageModel).count() == 1


@pytest.mark.parametrize("spacing", [0.0, float("inf")])
def test_v1_segmentation_rejects_invalid_manual_spacing(source_case, spacing, monkeypatch):
    from backend.app.routers import v1_endpoints

    _, engine, _, nguon = source_case
    encoded, anh = cv2.imencode(".png", nguon)
    assert encoded
    monkeypatch.setattr(
        v1_endpoints.preprocessor, "validate_ultrasound_suitability", lambda _image: {"is_suitable": True}
    )

    def unexpected_preprocessing(_image):
        raise RuntimeError("preprocessing ran")

    monkeypatch.setattr(v1_endpoints.preprocessor, "preprocess_for_inference", unexpected_preprocessing)
    with Session(engine) as db:
        with pytest.raises(HTTPException) as error:
            asyncio.run(
                v1_endpoints.segment_image_v1(
                    file=UploadFile(filename="source.png", file=BytesIO(anh.tobytes())),
                    pixel_spacing_mm=spacing,
                    db=db,
                )
            )
        assert error.value.status_code == 422


@pytest.mark.parametrize("stored", [0.0, -1.0, float("nan"), float("inf")])
def test_prediction_treats_legacy_invalid_spacing_as_uncalibrated(source_case, stored, monkeypatch):
    from backend.app.config import model_registry
    from backend.app.routers import inference
    from tests.helpers.synthetic_inference import bat_suy_luan_tong_hop

    bat_suy_luan_tong_hop(monkeypatch, model_registry)

    _, engine, _, _ = source_case
    monkeypatch.setattr(inference, "yeu_cau_quyen_giu_ca_benh_dang_hoat_dong", lambda *_args, **_kwargs: None)
    with Session(engine) as db:
        db.get(ImageModel, "image").pixel_spacing_mm = stored
        db.commit()
    monkeypatch.setattr(inference.preprocessor, "validate_ultrasound_suitability", lambda _image: {"is_suitable": True})
    monkeypatch.setattr(
        inference.preprocessor,
        "preprocess_for_inference",
        lambda _image, *args, **kwargs: (None, np.zeros((512, 512), np.uint8), {}, {"iqa_score": 0.9}),
    )
    received = []

    def capture_spacing(*_args, **kwargs):
        received.append(kwargs["pixel_spacing_mm"])
        raise LookupError("captured")  # not RuntimeError: the router maps those to 503

    monkeypatch.setattr(inference.model_registry, "predict", capture_spacing)
    with Session(engine) as db:
        with pytest.raises(LookupError, match="captured"):
            inference.run_ai_prediction("image", db=db, current_user=_test_doctor())
    assert received == [None]


@pytest.mark.parametrize(("source", "dicom_spacing"), [("MANUAL", None), ("DICOM", 0.2)])
def test_prediction_uses_only_verified_calibration_metadata(source_case, source, dicom_spacing, monkeypatch):
    from backend.app.config import model_registry
    from backend.app.routers import inference
    from backend.services import image_service
    from tests.helpers.synthetic_inference import bat_suy_luan_tong_hop

    bat_suy_luan_tong_hop(monkeypatch, model_registry)

    _, engine, _, _ = source_case
    monkeypatch.setattr(inference, "yeu_cau_quyen_giu_ca_benh_dang_hoat_dong", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(image_service, "trich_xuat_khoang_cach_hieu_chuan_dicom", lambda _path: dicom_spacing)
    with Session(engine) as db:
        anh = db.get(ImageModel, "image")
        anh.pixel_spacing_mm = 0.2
        anh.calibration_source = source
        db.commit()
    monkeypatch.setattr(inference.preprocessor, "validate_ultrasound_suitability", lambda _image: {"is_suitable": True})
    monkeypatch.setattr(
        inference.preprocessor,
        "preprocess_for_inference",
        lambda _image, *args, **kwargs: (None, np.zeros((512, 512), np.uint8), {}, {"iqa_score": 0.9}),
    )
    received = []

    def capture_spacing(*_args, **kwargs):
        received.append(kwargs["pixel_spacing_mm"])
        raise LookupError("captured")  # not RuntimeError: the router maps those to 503

    monkeypatch.setattr(inference.model_registry, "predict", capture_spacing)
    with Session(engine) as db:
        with pytest.raises(LookupError, match="captured"):
            inference.run_ai_prediction("image", db=db, current_user=_test_doctor())
    assert received == [0.2]


@pytest.mark.parametrize(
    ("source", "dicom_spacing", "stored_spacing", "expected_spacing", "expected_source"),
    [
        ("MANUAL", None, 0.2, 0.2, "MANUAL"),
        ("DICOM", 0.2, 0.2, 0.2, "DICOM"),
        (None, None, None, None, "NONE"),
        (None, None, 0.2, None, "UNKNOWN"),
    ],
)
def test_v1_segment_uses_only_verified_calibration_metadata(
    source_case, source, dicom_spacing, stored_spacing, expected_spacing, expected_source, monkeypatch
):
    from types import SimpleNamespace

    from backend.app.routers import v1_endpoints
    from backend.services import image_service

    _client, engine, _rle, _source = source_case
    monkeypatch.setattr(image_service, "trich_xuat_khoang_cach_hieu_chuan_dicom", lambda _path: dicom_spacing)
    monkeypatch.setattr(v1_endpoints, "yeu_cau_quyen_giu_ca_benh_dang_hoat_dong", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        v1_endpoints.model_registry,
        "lay_bo_chuyen_doi_chinh",
        lambda: SimpleNamespace(is_loaded=True),
    )
    monkeypatch.setattr(
        v1_endpoints.preprocessor,
        "validate_ultrasound_suitability",
        lambda _image: {"is_suitable": True},
    )
    monkeypatch.setattr(
        v1_endpoints.preprocessor,
        "preprocess_for_inference",
        lambda _image, *args, **kwargs: (
            None,
            np.zeros((512, 512), dtype=np.uint8),
            {"scale": 1.0},
            {},
        ),
    )
    received = []

    def fake_predict(*_args, **kwargs):
        received.append(kwargs["pixel_spacing_mm"])
        return {
            "binary_mask_np": np.zeros((512, 512), dtype=np.uint8),
            "rle_mask": InferenceEngine.mask_to_rle(np.zeros((512, 512), dtype=np.uint8)),
            "confidence_score": 0.9,
            "measurements": {
                "calibrated": kwargs["pixel_spacing_mm"] is not None,
                "max_diameter_mm": None,
            },
            "quality_gate": {},
            "uncertainty": {},
            "provenance": {},
        }

    monkeypatch.setattr(v1_endpoints.model_registry, "predict", fake_predict)
    with Session(engine) as db:
        anh = db.get(ImageModel, "image")
        anh.pixel_spacing_mm = stored_spacing
        anh.calibration_source = source
        db.commit()
    with Session(engine) as db:
        result = asyncio.run(v1_endpoints.segment_image_v1(file=None, image_id="image", db=db))

    assert received == [expected_spacing]
    assert result["measurements"]["calibration_source"] == expected_source
    assert result["provenance"]["pixel_spacing_mm"] == expected_spacing
    assert result["provenance"]["calibration_source"] == expected_source


def test_stored_prediction_replay_redacts_unverified_physical_measurements(source_case):
    from backend.app.routers import inference

    _client, engine, _rle, _source = source_case
    with Session(engine) as db:
        du_doan = db.get(PredictionModel, "prediction")
        study = db.get(StudyModel, "study")
        current_revision = study.review_revision or 0
        study.review_revision = current_revision
        du_doan.measurements = {
            "calibrated": True,
            "calibration_source": "UNKNOWN",
            "pixel_spacing_mm": 0.2,
            "max_diameter_mm": 12.0,
            "ortho_diameter_mm": 8.0,
            "total_area_cm2": 0.5,
            "lesions": [],
        }
        du_doan.provenance_json = {
            "pixel_spacing_mm": 0.2,
            "calibration_source": "UNKNOWN",
        }
        du_doan.response_extras_json = {"case_review_revision": current_revision}
        db.commit()
        result = inference._stored_prediction_replay_response(
            du_doan,
            db.get(ImageModel, "image"),
            ban_sua_doi_ban_xem_xet=current_revision,
        )

    assert result["measurements"]["max_diameter_mm"] is None
    assert result["measurements"]["ortho_diameter_mm"] is None
    assert result["measurements"]["total_area_cm2"] is None
    assert result["measurements"]["pixel_spacing_mm"] is None
    assert result["measurements"]["calibrated"] is False
    assert result["measurements"]["calibration_source"] == "UNKNOWN"
    assert result["provenance"]["pixel_spacing_mm"] is None


def test_unintegrated_interactive_prompt_segmentation_fails_closed(source_case, active_case_lease):
    client, engine, _, _ = source_case
    lease = active_case_lease(client, "study")
    phan_hoi = client.post(
        "/api/v1/inference/interactive-prompt",
        headers={
            "X-Case-Lease-Token": lease["lease_token"],
            "X-Case-Page-Instance-Id": lease["page_instance_id"],
        },
        json={"image_id": "image", "box": [10, 10, 64, 64]},
    )
    assert phan_hoi.status_code == 501
    assert phan_hoi.json()["detail"] == (
        "Interactive prompt segmentation is disabled in this RUO build because no validated model implementation is available."
    )
    assert "/api/v1/inference/interactive-prompt" not in client.get("/openapi.json").json()["paths"]
    with Session(engine) as db:
        assert db.query(PredictionModel).count() == 1
        assert (
            db.query(AuditLogModel).filter(AuditLogModel.action_type == "INTERACTIVE_PROMPT_SEGMENTATION").count() == 0
        )
