from uuid import uuid4

import cv2
import numpy as np
import pytest
import torch

from ai_training.train_classifier_8class import TapDuLieuPhanLoaiVinmec
from backend.services.image_classifier import CHECKSUM, ResearchImageClassifier, tensor_phan_loai


@pytest.mark.parametrize("shape", [(180, 320), (180, 320, 3), (320, 180, 4), (620, 390, 3)])
def test_classification_preprocessing_matches_training(tmp_path, shape):
    anh = np.random.default_rng(42).integers(0, 256, shape, dtype=np.uint8)
    duong_dan = tmp_path / "synthetic.png"
    assert cv2.imwrite(str(duong_dan), anh)
    tap_du_lieu = TapDuLieuPhanLoaiVinmec(
        [{"image_path": str(duong_dan), "label": 0, "image_id": "synthetic"}], kich_thuoc_anh=256
    )
    assert torch.equal(tensor_phan_loai(anh)[0], tap_du_lieu[0]["image"])


def test_real_checkpoint_predicts_finite_eight_class_distribution():
    result = ResearchImageClassifier().predict(np.full((128, 192, 3), 80, dtype=np.uint8))
    assert result["status"] in {"PREDICTED", "ABSTAIN"}, result
    assert len(result["probabilities"]) == 8
    assert abs(sum(result["probabilities"].values()) - 1) < 1e-5
    assert result["provenance"]["checkpoint_sha256"] == CHECKSUM
    assert result["requires_clinician_confirmation"] is True


def test_missing_checkpoint_returns_unavailable(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.services.image_classifier.CHECKPOINT", tmp_path / "missing.pth")
    assert ResearchImageClassifier().predict(np.zeros((32, 32), dtype=np.uint8))["status"] == "UNAVAILABLE"


def _logits(class_index: int):
    row = [0.0] * 8
    row[class_index] = 12.0
    return lambda image: torch.tensor([row], dtype=torch.float32)


def test_classifier_abstains_when_normal_ovary_has_the_highest_score():
    classifier = ResearchImageClassifier()
    classifier.model = classifier.label_model = _logits(5)
    result = classifier.predict(np.zeros((32, 32), dtype=np.uint8))
    assert result["status"] == "ABSTAIN"
    assert result["suggested_label"] is None
    assert result["reason"] == "NORMAL_OVARY_OUTSIDE_CLINICAL_SCOPE"
    assert result["probabilities"]["normal_ovary"] > 0.99


def test_confident_hgsc_from_safety_arm_is_never_overridden_by_label_arm():
    classifier = ResearchImageClassifier()
    classifier.model, classifier.label_model = _logits(7), _logits(0)
    result = classifier.predict(np.zeros((32, 32), dtype=np.uint8))
    assert result["status"] == "PREDICTED"
    assert result["suggested_label"] == "high_grade_serous_cystadenocarcinoma"
    assert result["decision_source"] == "hgsc_safety_arm"


def test_label_arm_decides_when_safety_arm_does_not_call_hgsc():
    classifier = ResearchImageClassifier()
    classifier.model, classifier.label_model = _logits(2), _logits(0)
    result = classifier.predict(np.zeros((32, 32), dtype=np.uint8))
    assert result["suggested_label"] == "chocolate_cyst"
    assert result["decision_source"] == "label_arm"
    # The label arm can still raise HGSC on its own.
    classifier.model, classifier.label_model = _logits(2), _logits(7)
    assert classifier.predict(np.zeros((32, 32), dtype=np.uint8))["suggested_label"] == "high_grade_serous_cystadenocarcinoma"


def test_wrong_checksum_is_rejected(monkeypatch):
    monkeypatch.setattr("backend.services.image_classifier.CHECKSUM", "0" * 64)
    assert ResearchImageClassifier().predict(np.zeros((32, 32), dtype=np.uint8))["status"] == "UNAVAILABLE"


def test_wrong_label_arm_checksum_fails_closed(monkeypatch):
    monkeypatch.setattr("backend.services.image_classifier.LABEL_CHECKSUM", "0" * 64)
    assert ResearchImageClassifier().predict(np.zeros((32, 32), dtype=np.uint8))["status"] == "UNAVAILABLE"


def test_prediction_api_persists_classification_and_case_reopens_it(
    doctor_access, active_case_lease, tmp_path, monkeypatch
):
    from fastapi.testclient import TestClient

    from backend.app.config import model_registry
    from backend.app.main import app
    from backend.db.database import PredictionModel, SessionLocal
    from tests.helpers.fixture_factory import create_test_image, create_test_study
    from tests.helpers.synthetic_inference import bat_suy_luan_tong_hop

    bat_suy_luan_tong_hop(monkeypatch, model_registry)
    duong_dan = tmp_path / "synthetic.png"
    cv2.imwrite(str(duong_dan), np.random.default_rng(5).integers(20, 180, (256, 320), dtype=np.uint8))
    with SessionLocal() as db:
        study = create_test_study(db, ma_co_so="FAC-DEFAULT-TEST", ma_nguoi_duoc_giao="test-doctor")
        anh = create_test_image(db, study.id, duong_dan_tho=str(duong_dan))
        study_id, ma_anh = study.id, anh.id
    with TestClient(app) as client:
        lease = active_case_lease(client, study_id)
        headers = {
            "X-Case-Lease-Token": lease["lease_token"],
            "X-Case-Page-Instance-Id": lease["page_instance_id"],
            "X-Case-Expected-Revision": "0",
            "Idempotency-Key": str(uuid4()),
        }
        phan_hoi = client.post(
            "/api/predict/" + ma_anh,
            headers=headers,
        )
        assert phan_hoi.status_code == 200, phan_hoi.text
        result = phan_hoi.json()
        phan_loai = result["ai_diagnosis"]
        assert phan_loai["status"] in {"PREDICTED", "ABSTAIN"}, phan_loai
        assert (result["auto_assessment"] is None) == (phan_loai["status"] != "PREDICTED")
        with SessionLocal() as db:
            saved = db.get(PredictionModel, result["prediction_id"])
            assert saved.response_extras_json["ai_diagnosis"] == phan_loai
        reopened = client.get("/api/cases/" + study_id)
        assert reopened.status_code == 200, reopened.text
        assert reopened.json()["images"][0]["prediction"]["ai_diagnosis"] == phan_loai
        legacy = {"status": "PREDICTED", "suggested_label": "normal_ovary", "probabilities": {"normal_ovary": 0.99}}
        legacy_pcos = {"status": "PREDICTED", "suggested_label": "PCOS", "pcos_probability": 0.95}
        with SessionLocal() as db:
            saved = db.get(PredictionModel, result["prediction_id"])
            saved.response_extras_json = {
                **saved.response_extras_json,
                "ai_diagnosis": legacy,
                "pcos_classification": legacy_pcos,
            }
            db.commit()

        reopened = client.get("/api/cases/" + study_id)
        replayed = client.post("/api/predict/" + ma_anh, headers=headers)
        assert replayed.status_code == reopened.status_code == 200
        assert replayed.json()["idempotent_replay"] is True
        assert replayed.json()["auto_assessment"] is None
        for diagnosis in (
            reopened.json()["images"][0]["prediction"]["ai_diagnosis"],
            replayed.json()["ai_diagnosis"],
        ):
            assert diagnosis["status"] == "ABSTAIN"
            assert diagnosis["suggested_label"] is None
            assert diagnosis["probabilities"] == legacy["probabilities"]
        for pcos in (
            reopened.json()["images"][0]["prediction"]["pcos_classification"],
            replayed.json()["pcos_classification"],
        ):
            assert pcos["status"] == "ABSTAIN"
            assert pcos["suggested_label"] is None
            assert pcos["reason"] == "PCOM_OUTSIDE_CLINICAL_SCOPE"
        with SessionLocal() as db:
            saved = db.get(PredictionModel, result["prediction_id"])
            assert saved.response_extras_json["ai_diagnosis"] == legacy
