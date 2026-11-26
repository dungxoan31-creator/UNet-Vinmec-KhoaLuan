import uuid

import pytest
from pydantic import ValidationError

from backend.schemas.schemas import CaseConfirmRequest, DoctorReviewRequest
from backend.services.preprocessor import UltrasoundPreprocessor

pytestmark = pytest.mark.usefixtures("doctor_access")


def test_review_rejects_incomplete_mask():
    with pytest.raises(ValidationError):
        DoctorReviewRequest(
            image_id="image-1",
            prediction_id="prediction-1",
            verified_mask_rle={"shape": [512, 512], "first_val": 0, "counts": [10]},
        )


@pytest.mark.parametrize("encoding", ["coco_rle", None, 1])
def test_review_rejects_unsupported_rle_encoding(encoding):
    with pytest.raises(ValidationError):
        DoctorReviewRequest(
            image_id="image-1",
            prediction_id="prediction-1",
            verified_mask_rle={
                "shape": [512, 512],
                "first_val": 0,
                "counts": [512 * 512],
                "encoding": encoding,
            },
        )


def test_unvalidated_clinical_pdf_export_is_unavailable():
    from fastapi.testclient import TestClient

    from backend.app.main import app

    with TestClient(app) as client:
        phan_hoi = client.post("/api/generate-report", json={})
    assert phan_hoi.status_code == 501


def test_unavailable_report_endpoint_does_not_validate_unused_payload_shape():
    from fastapi.testclient import TestClient

    from backend.app.main import app

    with TestClient(app) as client:
        phan_hoi = client.post("/api/generate-report", json=["unused"])

    assert phan_hoi.status_code == 501


def test_manual_review_allows_no_prediction_without_inventing_an_id():
    review = DoctorReviewRequest(
        image_id="image-1",
        doctor_action="MODIFIED",
        verified_mask_rle={"shape": [512, 512], "first_val": 0, "counts": [512 * 512]},
    )
    assert review.prediction_id is None


def test_v1_confirmation_reuses_mask_validation():
    with pytest.raises(ValidationError):
        CaseConfirmRequest(
            image_id="image-1",
            prediction_id="prediction-1",
            verified_mask_rle={"shape": [512, 512], "first_val": 0, "counts": [10]},
        )


def test_baseline_threshold_keeps_small_regions():
    import numpy as np

    from backend.services.inference_engine import InferenceEngine

    engine = InferenceEngine.__new__(InferenceEngine)
    engine.threshold = 0.5
    engine.ten_kien_truc = "Standard U-Net (Baseline)"
    probability = np.zeros((16, 16), dtype=np.float32)
    probability[2, 3] = 0.8
    du_doan = engine.post_process_mask(probability)
    assert du_doan.sum() == 1
    assert du_doan[2, 3] == 1


def test_admin_overview_has_no_fabricated_benchmark():
    from backend.services.model_service import SoDangKyMoHinh

    registry = SoDangKyMoHinh.__new__(SoDangKyMoHinh)
    registry.adapters = {}
    registry.khoa_mo_hinh_chinh = "attention_unet"
    overview = registry.get_admin_overview()
    assert overview["active_primary_model"] is None
    assert overview["fallback_model"] is None
    assert overview["test_set_dsc"] is None
    assert overview["test_set_iou"] is None
    assert overview["mean_inference_latency_ms"] is None


def test_admin_overview_reports_loaded_architecture_not_internal_key(monkeypatch):
    from backend.app.config import model_registry

    adapter = model_registry.lay_bo_chuyen_doi_chinh()
    monkeypatch.setattr(adapter, "is_loaded", True)
    assert adapter.is_loaded
    overview = model_registry.get_admin_overview()
    actual_architecture = adapter.engine.ten_kien_truc
    assert overview["active_primary_model"] == actual_architecture
    assert overview["fallback_model"] == actual_architecture
    assert overview["registered_models"][0]["name"] == actual_architecture
    assert overview["registered_models"][0]["architecture"] == actual_architecture


def test_deployed_baseline_uses_one_forward_pass_without_prediction_overrides():
    import numpy as np
    import torch

    from backend.services.inference_engine import InferenceEngine

    class ConstantModel:
        calls = 0

        def __call__(self, tensor):
            self.calls += 1
            return torch.full_like(tensor, 2.0)

    class EmptyMorphology:
        def extract_features(self, *_args, **_kwargs):
            return {}

    engine = InferenceEngine.__new__(InferenceEngine)
    engine.device = "cpu"
    engine.threshold = 0.5
    engine.ten_kien_truc = "Standard U-Net (Baseline)"
    engine.model = ConstantModel()
    engine.morph_extractor = EmptyMorphology()
    engine.model_checksum = "test"
    engine.tinh_do_bat_dinh = lambda *_args: {"is_uncertain": False, "uncertainty_level": "LOW"}
    engine.trich_xuat_danh_sach_caliper_va_danh_sach_phep_do = lambda *_args, **_kwargs: {}
    engine.sinh_base64_lop_phu = lambda *_args: ""

    result = engine.run_inference(torch.zeros((1, 1, 8, 8)), np.zeros((8, 8), dtype=np.uint8))
    assert engine.model.calls == 1
    assert result["binary_mask_np"].sum() == 64


def test_dashboard_counts_only_database_records():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from backend.app.routers.health import get_dashboard_statistics
    from backend.db.database import (
        Base,
        ImageModel,
        PatientModel,
        PredictionModel,
        ReviewModel,
        StudyModel,
        UserModel,
    )

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        empty = get_dashboard_statistics(db)
        assert empty["total_cases_received"] == 0
        assert empty["doctor_approved_cases"] == 0
        db.add(PatientModel(id="patient-1", display_name="test-patient", patient_code="test-patient"))
        db.add(UserModel(id="doc-1", full_name="Doctor", role="DOCTOR"))
        db.add(UserModel(id="UNVERIFIED_REVIEWER", full_name="Unverified Reviewer"))
        study = StudyModel(id="study-1", patient_id="patient-1", study_date="2026-09-29")
        db.add(study)
        db.commit()
        one_case = get_dashboard_statistics(db)
        assert one_case["total_cases_received"] == 1
        assert one_case["pending_evaluation_cases"] == 1
        study.status = "REVIEWED"
        db.add(ImageModel(id="image-1", study_id="study-1", filename="sample.png", raw_path="sample.png"))
        # ACCEPTED_RAW is only valid against a stored AI prediction.
        db.add(
            PredictionModel(
                id="prediction-1", image_id="image-1", raw_mask_rle={"counts": [512 * 512]}, measurements={}
            )
        )
        db.add(
            ReviewModel(
                id="review-1",
                image_id="image-1",
                prediction_id="prediction-1",
                doctor_id="UNVERIFIED_REVIEWER",
                doctor_action="ACCEPTED_RAW",
                verified_mask_rle={"shape": [512, 512], "first_val": 0, "counts": [512 * 512]},
                time_spent_seconds=17,
            )
        )
        db.commit()
        simulated = get_dashboard_statistics(db)
        assert simulated["doctor_approved_cases"] == 0
        assert simulated["ground_truth_confirmed"] == 0
        assert simulated["ai_consensus_rate_pct"] is None
        assert simulated["average_review_time_seconds"] is None
        assert db.get(ReviewModel, "review-1").is_official_ground_truth is False
        # Without recorded confirmer, timestamp, and mask sha256 it is never official ground truth.
        flag_only = get_dashboard_statistics(db)
        assert flag_only["ground_truth_confirmed"] == 0
        assert flag_only["doctor_approved_cases"] == 0
        from datetime import UTC, datetime

        review = db.get(ReviewModel, "review-1")
        review.ground_truth_confirmed_by = "doc-1"
        review.ground_truth_confirmed_at = datetime.now(UTC)
        review.ground_truth_mask_sha256 = "0" * 64
        db.commit()
        official_fixture = get_dashboard_statistics(db)
        assert official_fixture["doctor_approved_cases"] == 1
        assert official_fixture["ground_truth_confirmed"] == 1
        assert official_fixture["ai_consensus_rate_pct"] == 100.0
        assert official_fixture["average_review_time_seconds"] == 17.0
        db.get(ReviewModel, "review-1").time_spent_seconds = 0
        db.commit()
        measured_zero = get_dashboard_statistics(db)
        assert measured_zero["ai_consensus_rate_pct"] == 100.0
        assert measured_zero["average_review_time_seconds"] == 0.0


def test_inference_uses_training_clahe_pipeline():
    import numpy as np

    anh = np.arange(512 * 512, dtype=np.uint8).reshape(512, 512)
    preprocessor = UltrasoundPreprocessor()
    tensor, _, _, _ = preprocessor.preprocess_for_inference(anh)
    expected = preprocessor.clahe.apply(anh).astype(np.float32) / 255.0
    np.testing.assert_array_equal(tensor.squeeze().numpy(), expected)


def test_predict_rejects_missing_checkpoint(monkeypatch):
    from types import SimpleNamespace

    from fastapi import HTTPException

    from backend.app.config import model_registry
    from backend.app.routers import inference

    adapter = model_registry.lay_bo_chuyen_doi_chinh()
    monkeypatch.setattr(adapter, "is_loaded", False)
    monkeypatch.setattr(inference, "yeu_cau_quyen_giu_ca_benh_dang_hoat_dong", lambda *_args, **_kwargs: None)

    class Query:
        def filter(self, *_args, **_kwargs):
            return self

        def first(self):
            return SimpleNamespace(
                raw_path="unused",
                filename="image.png",
                study_id="study-1",
                facility_id="FAC-DEFAULT-TEST",
                assignee_id="doctor-test",
            )

        def scalar(self):
            return "PENDING"

    class Database:
        def query(self, *_args, **_kwargs):
            return Query()

    with pytest.raises(HTTPException) as error:
        inference.run_ai_prediction(
            "image-1",
            db=Database(),
            current_user=SimpleNamespace(
                id="doctor-test",
                role="DOCTOR",
                roles=["DOCTOR"],
                role_grants=[SimpleNamespace(role="DOCTOR")],
                facility_id="FAC-DEFAULT-TEST",
            ),
        )
    assert error.value.status_code == 503


def test_review_stores_final_mask_and_prediction_link():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from backend.app.routers.reviews import submit_doctor_review
    from backend.db.database import (
        Base,
        ImageModel,
        PatientModel,
        PredictionModel,
        ReviewModel,
        StudyModel,
        UserModel,
    )
    from backend.services.case_lease_service import chiem_giu_quyen_giu_ca_benh

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    mat_na = {"shape": [512, 512], "first_val": 0, "counts": [512 * 512]}
    nguoi_xem_xet = UserModel(id="doctor-test", full_name="Test Doctor", role="DOCTOR")
    with Session(engine) as db:
        db.add(PatientModel(id="patient-1", display_name="test-patient", patient_code="test-patient"))
        db.add(
            StudyModel(
                id="study-1",
                patient_id="patient-1",
                study_date="2026-09-29",
                assignee_id=nguoi_xem_xet.id,
            )
        )
        db.add(ImageModel(id="image-1", study_id="study-1", filename="test.png", raw_path="test.png"))
        db.add(PredictionModel(id="prediction-1", image_id="image-1", raw_mask_rle=mat_na, measurements={}))
        db.add(nguoi_xem_xet)
        db.commit()

        page_instance_id = "test-page-hitl-0123456789abcdef"
        lease = chiem_giu_quyen_giu_ca_benh(
            db,
            "study-1",
            nguoi_xem_xet,
            "test-tab-hitl-0123456789abcdef",
            page_instance_id,
            None,
        )
        request = DoctorReviewRequest(
            image_id="image-1",
            prediction_id="prediction-1",
            verified_mask_rle=mat_na,
            expected_revision=0,
            request_id=str(uuid.uuid4()),
            lease_token=lease["lease_token"],
            page_instance_id=page_instance_id,
        )
        result = submit_doctor_review(request, db, nguoi_xem_xet)
        saved = db.query(ReviewModel).filter(ReviewModel.id == result["review_id"]).one()
        assert saved.prediction_id == "prediction-1"
        assert saved.verified_mask_rle == mat_na

        request.prediction_id = "another-prediction"
        request.request_id = str(uuid.uuid4())
        request.expected_revision = 1
        with pytest.raises(Exception) as error:
            submit_doctor_review(request, db, nguoi_xem_xet)
        assert error.value.status_code == 404
