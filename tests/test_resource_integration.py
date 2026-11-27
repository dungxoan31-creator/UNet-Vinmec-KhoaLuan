"""Regression evidence for resource consolidation; synthetic inputs only."""

import math

import cv2
import numpy as np
import pytest
import torch

from backend.services.disease_classifier import DiseaseClassifierService
from backend.services.image_classifier import CHECKSUM, image_classifier


def test_facade_reuses_verified_bgr_training_pipeline_without_second_model():
    anh = np.random.default_rng(73).integers(0, 256, (143, 287, 3), dtype=np.uint8)
    direct = image_classifier.predict(anh)
    service = DiseaseClassifierService()
    result = service.predict_disease(anh)
    assert service.classifier is image_classifier
    assert result["probabilities"] == direct["probabilities"]
    assert result["provenance"]["checkpoint_sha256"] == CHECKSUM
    assert result["research_use_only"] and result["requires_clinician_confirmation"]
    assert result["is_malignant_suspected"] is None


@pytest.mark.parametrize("bad_file", [None, b"invalid checkpoint"])
def test_facade_missing_or_invalid_weights_cannot_predict(tmp_path, bad_file):
    duong_dan = tmp_path / "not-verified.pth"
    if bad_file is not None:
        duong_dan.write_bytes(bad_file)
    service = DiseaseClassifierService(checkpoint_path=duong_dan)
    result = service.predict_disease(np.zeros((32, 32), np.uint8))
    assert result["status"] == "UNAVAILABLE"
    assert result["suggested_label_vi"] is None
    assert service.is_loaded is False
    assert not result.get("probabilities")


def test_mask_equivalent_diameter_is_not_maximum_diameter():
    anh = np.full((120, 240), 80, np.uint8)
    mat_na = np.zeros(anh.shape, np.uint8)
    mat_na[30:51, 40:141] = 1
    danh_sach_phep_do = DiseaseClassifierService().predict_disease(anh, mat_na, 0.1)["mask_measurements"]
    assert danh_sach_phep_do["max_diameter_mm"] == 10.2  # max Feret = diagonal hypot(100, 20) * 0.1
    assert danh_sach_phep_do["equivalent_diameter_mm"] == pytest.approx(5.2, abs=0.01)
    assert danh_sach_phep_do["area_cm2"] == pytest.approx(0.212, abs=0.001)
    assert DiseaseClassifierService().predict_disease(anh, mat_na)["mask_measurements"]["max_diameter_mm"] is None
    with pytest.raises(ValueError, match="dimensions"):
        DiseaseClassifierService().predict_disease(anh, np.zeros((512, 512), np.uint8))


def test_prediction_classifies_source_exactly_once(doctor_access, active_case_lease, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.app.config import model_registry
    from backend.app.main import app
    from backend.db.database import SessionLocal
    from tests.helpers.fixture_factory import create_test_image, create_test_study
    from tests.helpers.synthetic_inference import bat_suy_luan_tong_hop

    bat_suy_luan_tong_hop(monkeypatch, model_registry)

    anh = np.random.default_rng(79).integers(30, 190, (180, 360, 3), dtype=np.uint8)
    duong_dan = tmp_path / "synthetic.png"
    cv2.imwrite(str(duong_dan), anh)
    with SessionLocal() as db:
        study = create_test_study(db, ma_co_so="FAC-DEFAULT-TEST")
        ban_ghi = create_test_image(db, study.id, duong_dan_tho=str(duong_dan))
        study_id, ma_anh = study.id, ban_ghi.id
    calls = []
    original = image_classifier.predict

    def observed(pixels):
        calls.append(pixels.copy())
        return original(pixels)

    monkeypatch.setattr(image_classifier, "predict", observed)
    with TestClient(app) as client:
        lease = active_case_lease(client, study_id)
        phan_hoi = client.post(
            f"/api/predict/{ma_anh}",
            headers={
                "X-Case-Lease-Token": lease["lease_token"],
                "X-Case-Page-Instance-Id": lease["page_instance_id"],
                "X-Case-Expected-Revision": "0",
            },
        )
        assert phan_hoi.status_code == 200, phan_hoi.text
        assert len(calls) == 1
        assert np.array_equal(calls[0], anh)
        assert phan_hoi.json()["timings"]["server_pipeline_ms"] >= phan_hoi.json()["timings"]["classification_ms"]
        headers_quyen_giu = {
            "X-Case-Lease-Token": lease["lease_token"],
            "X-Case-Page-Instance-Id": lease["page_instance_id"],
            "X-Case-Expected-Revision": str(phan_hoi.json()["review_revision"]),
        }
        assert client.post(f"/api/predict/{ma_anh}?model_key=tinyusfm", headers=headers_quyen_giu).status_code == 503
        assert (
            client.post(f"/api/predict/{ma_anh}?model_key=unknown-model", headers=headers_quyen_giu).status_code == 422
        )
        assert len(calls) == 1, "Unavailable adapters must not rerun the primary or classifier"

        # Rectangular source geometry must be recovered from the viewer mask.
        from backend.services.inference_engine import InferenceEngine

        mat_na = np.zeros((512, 512), np.uint8)
        mat_na[200:300, 100:400] = 1
        result = client.post(
            f"/api/images/{ma_anh}/classify",
            json={
                "mask_rle": InferenceEngine.mask_to_rle(mat_na),
                "pixel_spacing_mm": 0.1,
            },
        )
        assert result.status_code == 200, result.text
        assert result.json()["mask_measurements"]["lesion_detected"] is True
        assert result.json()["mask_measurements"]["coordinate_space"] == "decoded-source-image"
        # A caller-supplied scale yields mm for research use but is never labelled verified calibration.
        assert result.json()["mask_measurements"]["max_diameter_mm"] is not None
        assert result.json()["mask_measurements"]["calibration_source"] == "CLIENT_SUPPLIED"
        assert result.json()["mask_measurements"]["calibrated"] is False
        unscaled = client.post(f"/api/images/{ma_anh}/classify", json={"mask_rle": InferenceEngine.mask_to_rle(mat_na)})
        assert unscaled.status_code == 200, unscaled.text
        assert unscaled.json()["mask_measurements"]["max_diameter_mm"] is None
        assert unscaled.json()["mask_measurements"]["calibration_source"] == "NONE"
        for spacing in (-1, 0, "NaN", True, 1e200):
            assert client.post(f"/api/images/{ma_anh}/classify", json={"pixel_spacing_mm": spacing}).status_code == 422
        assert (
            client.post(
                f"/api/images/{ma_anh}/classify",
                json={
                    "mask_rle": {"shape": [1, 1], "counts": [1]},
                },
            ).status_code
            == 422
        )
        assert client.post(f"/api/images/{ma_anh}/classify", json={"mask_rle": {}}).status_code == 422
        assert client.post(f"/api/images/{ma_anh}/classify", json={"unknown_field": True}).status_code == 422


def test_unimplemented_registered_models_do_not_become_loaded_from_file_presence(monkeypatch):
    from types import SimpleNamespace

    from backend.services import model_service

    engine_calls = []

    def fake_engine(**kwargs):
        engine_calls.append(kwargs)
        return SimpleNamespace(device="cpu", model_name="test", ten_kien_truc="test", la_mo_hinh_san_sang=True)

    monkeypatch.setattr(model_service, "InferenceEngine", fake_engine)
    monkeypatch.setattr(model_service.SoDangKyMoHinh, "tai_danh_sach_ung_vien_da_luu_ben_vung", lambda _: None)
    monkeypatch.setattr(model_service.os.path, "isfile", lambda _: True)
    registry = model_service.SoDangKyMoHinh()
    assert registry.lay_bo_chuyen_doi_chinh().is_loaded
    # follicle_unet has a native loader; it may only load through an engine
    # pinned to its checkpoint hash, never from file presence alone.
    follicle = registry.adapters["follicle_unet"]
    follicle_calls = [c for c in engine_calls if c.get("duong_dan_trong_so_mo_hinh") == follicle.weights_path]
    assert follicle_calls and all(
        c["expected_checkpoint_sha256"] == follicle.expected_checkpoint_sha256 for c in follicle_calls
    )
    for key, adapter in registry.adapters.items():
        if key in {"attention_unet", "follicle_unet"}:
            continue
        assert adapter.is_loaded is False
        assert adapter.get_info()["checksum"] is None
        assert adapter.get_info()["threshold"] is None
        with pytest.raises(ValueError, match="no native loaded"):
            registry.predict(None, None, model_key=key)


def test_latency_benchmark_does_not_invent_accuracy():
    from types import SimpleNamespace

    from scripts.evaluate_model_zoo_benchmark import benchmark_bo_chuyen_doi_da_tai

    with pytest.raises(RuntimeError, match="not loaded"):
        benchmark_bo_chuyen_doi_da_tai(SimpleNamespace(is_loaded=False))
    adapter = SimpleNamespace(
        is_loaded=True,
        get_info=lambda: {"name": "synthetic test double"},
        engine=SimpleNamespace(device="cpu", forward_probabilities=lambda _: None, model=torch.nn.Identity()),
    )
    result = benchmark_bo_chuyen_doi_da_tai(adapter, iterations=2)
    assert result["accuracy_evaluated"] is False
    assert result["dataset"] is None
    assert len(result["latency_ms"]["samples"]) == 2
    assert not any(key in result for key in ("dice_dsc", "iou_jaccard", "hd95_mm"))


def test_cli_reuses_bounded_dicom_decoder_and_source_mask_geometry(tmp_path):
    from backend.services.inference_engine import InferenceEngine
    from backend.services.preprocessor import UltrasoundPreprocessor
    from scripts.predict_image_mask_disease import load_image, load_or_generate_mask
    from tests.test_dicom_scope_guard import tao_dicom

    dicom_path = tmp_path / "synthetic.dcm"
    dicom_path.write_bytes(tao_dicom("US", rows=128, columns=256))
    decoded = load_image(dicom_path)
    assert decoded.shape[:2] == (128, 256)
    mat_na = np.zeros((128, 256), np.uint8)
    mat_na[40:80, 50:150] = 1
    duong_dan_mat_na = tmp_path / "synthetic-mask.png"
    cv2.imwrite(str(duong_dan_mat_na), mat_na)
    prepared, danh_sach_phep_do = load_or_generate_mask(
        decoded,
        duong_dan_mat_na,
        UltrasoundPreprocessor(),
        InferenceEngine.__new__(InferenceEngine),
        None,
    )
    assert prepared.shape == (512, 512)
    assert not prepared[:128].any() and not prepared[384:].any()
    assert danh_sach_phep_do["calibrated"] is False
    assert danh_sach_phep_do["max_diameter_mm"] is None
    assert danh_sach_phep_do["max_diameter_px"] == pytest.approx(math.hypot(99, 39), abs=0.1)  # max Feret = diagonal
