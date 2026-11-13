import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
import torch

from ai_training.metrics_clinical import compute_dataset_clinical_summary
from evaluation import evaluate_external_vinmec as evaluator
from evaluation.evaluate_external_vinmec import du_doan_nhi_phan, select_unseen_pairs
from tests.patient_split_fixture import gan_kem_bang_chung_dinh_danh_nguon


def _ghi_checkpoint_da_xac_minh(thu_muc_checkpoint: Path, root: Path) -> Path:
    split_dir = root / "verified-split"
    split_dir.mkdir()
    development_images = root / "development"
    development_images.mkdir()
    manifest = {
        "source_patient_identity_verified": True,
        "patient_ids_verified": True,
        "identity_level": "patient_verified",
        "split_counts": {name: 1 for name in ("train", "val", "test")},
    }
    manifest_path = split_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    for name in ("train", "val", "test"):
        duong_dan_anh = development_images / f"{name}.JPG"
        duong_dan_mat_na = development_images / f"{name}.PNG"
        assert cv2.imwrite(str(duong_dan_anh), np.full((12, 16), 20 + len(name), dtype=np.uint8))
        assert cv2.imwrite(str(duong_dan_mat_na), np.zeros((12, 16), dtype=np.uint8))
        ma_bam_anh = hashlib.sha256(duong_dan_anh.read_bytes()).hexdigest()
        ma_bam_mat_na = hashlib.sha256(duong_dan_mat_na.read_bytes()).hexdigest()
        (split_dir / f"{name}.csv").write_text(
            f"case_id,patient_id,image_sha256,mask_sha256,image_path,mask_path\n"
            f"case-{name},P-{name},{ma_bam_anh},{ma_bam_mat_na},{duong_dan_anh},{duong_dan_mat_na}\n",
            encoding="utf-8",
        )

    gan_kem_bang_chung_dinh_danh_nguon(split_dir)

    thu_muc_checkpoint.mkdir(parents=True, exist_ok=True)
    checkpoint = thu_muc_checkpoint / "full_unet_final.pth"
    torch.save({}, checkpoint)
    run_config = {
        "architecture": "Standard U-Net (base_filters=32)",
        "identity_status": "patient_level_verified",
        "split_dir": str(split_dir.resolve()),
        "split_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "test_split_image_data_used": False,
        "checkpoint": str(checkpoint.resolve()),
        "checkpoint_sha256": hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
    }
    (thu_muc_checkpoint / "full_unet_run_config.json").write_text(json.dumps(run_config), encoding="utf-8")
    return checkpoint


def test_select_unseen_pairs_excludes_renamed_training_image(tmp_path: Path):
    danh_sach_anh_nguon = tmp_path / "source/images"
    danh_sach_mat_na_nguon = tmp_path / "source/labels"
    training_images = tmp_path / "training"
    for folder in (danh_sach_anh_nguon, danh_sach_mat_na_nguon, training_images):
        folder.mkdir(parents=True)

    seen = np.full((12, 16), 40, dtype=np.uint8)
    unseen = np.full((12, 16), 90, dtype=np.uint8)
    cv2.imwrite(str(training_images / "renamed.JPG"), seen)
    cv2.imwrite(str(danh_sach_anh_nguon / "1.JPG"), seen)
    cv2.imwrite(str(danh_sach_anh_nguon / "2.JPG"), unseen)
    for name in ("1", "2"):
        cv2.imwrite(str(danh_sach_mat_na_nguon / f"{name}.PNG"), np.full((12, 16), 255, dtype=np.uint8))

    pairs = select_unseen_pairs(danh_sach_anh_nguon, danh_sach_mat_na_nguon, [training_images])

    assert [image.name for image, _ in pairs] == ["2.JPG"]


def test_empty_mask_specificity_is_unavailable_without_empty_cases():
    metrics = compute_dataset_clinical_summary(
        [{"is_empty": False, "dice": 0.5, "iou": 0.333, "recall": 0.5, "precision": 0.5, "specificity": 0.9}]
    )

    assert metrics["normal_cases_count"] == 0
    assert metrics["specificity_normal_cases"] is None


def test_binary_prediction_threshold_controls_false_positives():
    probability = np.array([[0.2, 0.6, 0.9]], dtype=np.float32)
    assert du_doan_nhi_phan(probability, 0.5).tolist() == [[0, 1, 1]]
    assert du_doan_nhi_phan(probability, 0.7).tolist() == [[0, 0, 1]]


def test_external_evaluation_requires_verified_checkpoint_provenance(tmp_path, monkeypatch):
    thu_muc_nguon = tmp_path / "source"
    danh_sach_anh = thu_muc_nguon / "images"
    danh_sach_mat_na = thu_muc_nguon / "labels"
    danh_sach_anh.mkdir(parents=True)
    danh_sach_mat_na.mkdir()
    assert cv2.imwrite(str(danh_sach_anh / "1.JPG"), np.full((12, 16), 80, dtype=np.uint8))
    assert cv2.imwrite(str(danh_sach_mat_na / "1.PNG"), np.zeros((12, 16), dtype=np.uint8))
    checkpoint = tmp_path / "unverified.pth"
    torch.save({}, checkpoint)

    class EmptyModel(torch.nn.Module):
        def forward(self, inputs):
            return torch.zeros(
                (inputs.shape[0], 1, inputs.shape[-2], inputs.shape[-1]),
                dtype=inputs.dtype,
                device=inputs.device,
            )

    monkeypatch.setattr(evaluator, "StandardUNet", lambda **kwargs: EmptyModel())
    output_dir = tmp_path / "output"

    with pytest.raises(ValueError, match="(?i)checkpoint provenance"):
        evaluator.evaluate(thu_muc_nguon, checkpoint, output_dir, [])

    assert not output_dir.exists()


def test_external_evaluation_rejects_non_binary_reference_mask(tmp_path, monkeypatch):
    thu_muc_nguon = tmp_path / "source"
    danh_sach_anh = thu_muc_nguon / "images"
    danh_sach_mat_na = thu_muc_nguon / "labels"
    danh_sach_anh.mkdir(parents=True)
    danh_sach_mat_na.mkdir()
    assert cv2.imwrite(str(danh_sach_anh / "1.JPG"), np.full((12, 16), 80, dtype=np.uint8))
    assert cv2.imwrite(str(danh_sach_mat_na / "1.PNG"), np.full((12, 16), 42, dtype=np.uint8))
    checkpoint = _ghi_checkpoint_da_xac_minh(tmp_path / "checkpoint", tmp_path)

    class EmptyModel(torch.nn.Module):
        def forward(self, inputs):
            return torch.zeros(
                (inputs.shape[0], 1, inputs.shape[-2], inputs.shape[-1]),
                dtype=inputs.dtype,
                device=inputs.device,
            )

    monkeypatch.setattr(evaluator, "StandardUNet", lambda **kwargs: EmptyModel())
    output_dir = tmp_path / "output"

    with pytest.raises(ValueError, match="mask"):
        evaluator.evaluate(thu_muc_nguon, checkpoint, output_dir, [])

    assert not output_dir.exists()


def test_external_evaluation_marks_scope_as_image_level_only(tmp_path, monkeypatch):
    thu_muc_nguon = tmp_path / "source"
    danh_sach_anh = thu_muc_nguon / "images"
    danh_sach_mat_na = thu_muc_nguon / "labels"
    danh_sach_anh.mkdir(parents=True)
    danh_sach_mat_na.mkdir()
    assert cv2.imwrite(str(danh_sach_anh / "1.JPG"), np.full((12, 16), 80, dtype=np.uint8))
    assert cv2.imwrite(str(danh_sach_mat_na / "1.PNG"), np.full((12, 16), 255, dtype=np.uint8))
    checkpoint = _ghi_checkpoint_da_xac_minh(tmp_path / "checkpoint", tmp_path)

    class EmptyModel(torch.nn.Module):
        def forward(self, inputs):
            return torch.zeros(
                (inputs.shape[0], 1, inputs.shape[-2], inputs.shape[-1]),
                dtype=inputs.dtype,
                device=inputs.device,
            )

    monkeypatch.setattr(evaluator, "StandardUNet", lambda **kwargs: EmptyModel())
    output_dir = tmp_path / "output"

    summary = evaluator.evaluate(thu_muc_nguon, checkpoint, output_dir, [])

    assert summary["evaluation_scope"] == "image_level_external_screening"
    assert summary["patient_independence_verified"] is False
    assert summary["training_patient_identity_verified"] is True
    with (output_dir / "external_vinmec_per_image.csv").open(encoding="utf-8") as stream:
        assert "1.JPG" not in stream.read()
