import cv2
import numpy as np
import torch

from ai_training.train_classifier_8class import TapDuLieuPhanLoaiVinmec
from backend.services.image_classifier import CHECKSUM, ResearchImageClassifier, tensor_phan_loai


def test_classification_preprocessing_matches_training(tmp_path):
    anh = np.random.default_rng(42).integers(0, 256, (180, 320, 3), dtype=np.uint8)
    duong_dan = tmp_path / "synthetic.png"
    cv2.imwrite(str(duong_dan), anh)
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


def test_wrong_checksum_is_rejected(monkeypatch):
    monkeypatch.setattr("backend.services.image_classifier.CHECKSUM", "0" * 64)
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
        study = create_test_study(db, ma_co_so="FAC-DEFAULT-TEST")
        anh = create_test_image(db, study.id, duong_dan_tho=str(duong_dan))
        study_id, ma_anh = study.id, anh.id
    with TestClient(app) as client:
        lease = active_case_lease(client, study_id)
        phan_hoi = client.post(
            "/api/predict/" + ma_anh,
            headers={
                "X-Case-Lease-Token": lease["lease_token"],
                "X-Case-Page-Instance-Id": lease["page_instance_id"],
                "X-Case-Expected-Revision": "0",
            },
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
