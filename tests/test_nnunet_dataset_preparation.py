"""Tests for MMOTU to nnU-Net v2 dataset conversion pipeline.

Verifies:
1. Structure of dataset.json against nnU-Net v2 official specifications.
2. Custom splits_final.json formatting for 5-fold cross-validation / manual splits.
3. Integrity of image conversion (1-channel grayscale PNG) and mask binarization (0/1).
4. Direct verification with nnunetv2.experiment_planning.verify_dataset_integrity.
5. Preservation of image-level splits without synthetic patient IDs.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import cv2
import numpy as np
import pytest

import scripts.prepare_mmotu_for_nnunet as nnunet_prep
from scripts.prepare_mmotu_for_nnunet import (
    ROOT,
    chuyen_doi_ca_benh_don,
    sinh_json_tap_du_lieu_nnunet,
    generate_splits_final_json,
    chuan_bi_tap_du_lieu_mmotu,
)


@pytest.fixture
def sample_splits() -> tuple[Path, Path]:
    train_csv = ROOT / "ai_training/splits/mmotu_2d_official_2026-10-27/train.csv"
    val_csv = ROOT / "ai_training/splits/mmotu_2d_official_2026-10-27/val.csv"
    assert train_csv.exists(), f"train.csv missing at {train_csv}"
    assert val_csv.exists(), f"val.csv missing at {val_csv}"
    return train_csv, val_csv


def test_dataset_json_specification(tmp_path: Path):
    """Test that generated dataset.json satisfies all nnU-Net v2 requirements."""
    thu_muc_tap_du_lieu = tmp_path / "Dataset101_MMOTU"
    thu_muc_tap_du_lieu.mkdir(parents=True, exist_ok=True)

    dataset_json = sinh_json_tap_du_lieu_nnunet(
        output_folder=thu_muc_tap_du_lieu,
        so_luong_ca_benh_huan_luyen=1000,
        ten_tap_du_lieu="MMOTU",
        channel_name="US",
        file_ending=".png",
    )

    json_file = thu_muc_tap_du_lieu / "dataset.json"
    assert json_file.exists()

    loaded = json.loads(json_file.read_text(encoding="utf-8"))
    assert loaded == dataset_json

    # nnU-Net v2 required fields
    assert "channel_names" in loaded
    assert "labels" in loaded
    assert "numTraining" in loaded
    assert "file_ending" in loaded

    # Channel names keys must be string representations of ints
    for key, val in loaded["channel_names"].items():
        assert isinstance(key, str)
        assert key.isdigit()
        assert val == "US"

    # Labels background must be 0 and lesion 1
    assert loaded["labels"]["background"] == 0
    assert loaded["labels"]["lesion"] == 1
    assert loaded["file_ending"] == ".png"
    assert loaded["numTraining"] == 1000


def test_splits_final_json_structure(tmp_path: Path):
    """Test that generated splits_final.json adheres to nnU-Net manual split contract."""
    danh_sach_ma_huan_luyen = [f"case_{i}" for i in range(10)]
    danh_sach_ma_kiem_dinh = [f"case_{i}" for i in range(10, 15)]

    generate_splits_final_json(
        danh_sach_ma_huan_luyen=danh_sach_ma_huan_luyen,
        danh_sach_ma_kiem_dinh=danh_sach_ma_kiem_dinh,
        output_folder=tmp_path,
        num_folds=5,
    )

    splits_file = tmp_path / "splits_final.json"
    assert splits_file.exists()

    loaded = json.loads(splits_file.read_text(encoding="utf-8"))
    assert len(loaded) == 5

    # Fold 0 must strictly match official train and val IDs
    fold_0 = loaded[0]
    assert set(fold_0["train"]) == set(danh_sach_ma_huan_luyen)
    assert set(fold_0["val"]) == set(danh_sach_ma_kiem_dinh)
    assert len(set(fold_0["train"]) & set(fold_0["val"])) == 0

    # Every fold must be a dict with 'train' and 'val' without mutual leakage
    all_cases = set(danh_sach_ma_huan_luyen) | set(danh_sach_ma_kiem_dinh)
    for fold in loaded:
        assert "train" in fold
        assert "val" in fold
        assert len(set(fold["train"]) & set(fold["val"])) == 0
        assert set(fold["train"]) | set(fold["val"]) == all_cases


def test_dry_run_manifest(sample_splits: tuple[Path, Path], tmp_path: Path):
    """Test dry-run mode without modifying filesystem."""
    train_csv, val_csv = sample_splits
    output_dir = tmp_path / "Dataset101_MMOTU"

    manifest = chuan_bi_tap_du_lieu_mmotu(
        csv_huan_luyen=train_csv,
        csv_kiem_dinh=val_csv,
        thu_muc_dau_ra=output_dir,
        dry_run=True,
    )

    assert manifest["dry_run"] is True
    assert manifest["split_level"] == "image-level"
    assert manifest["patient_identity_available"] is False
    assert manifest["patient_level_independence_verified"] is False
    assert manifest["num_training_cases"] == 1469
    assert manifest["train_cases_count"] == 1000
    assert manifest["val_cases_count"] == 469
    assert not output_dir.exists()


def test_sample_dataset_conversion_and_nnunet_integrity(
    sample_splits: tuple[Path, Path], tmp_path: Path
):
    """Test end-to-end dataset generation on 8 sample cases and verify with nnU-Net v2."""
    pytest.importorskip("nnunetv2.experiment_planning.verify_dataset_integrity")
    from nnunetv2.experiment_planning.verify_dataset_integrity import verify_dataset_integrity

    train_csv, val_csv = sample_splits
    output_dir = tmp_path / "Dataset101_MMOTU"

    chuan_bi_tap_du_lieu_mmotu(
        csv_huan_luyen=train_csv,
        csv_kiem_dinh=val_csv,
        thu_muc_dau_ra=output_dir,
        limit=8,
        che_do_tep="copy",
        dry_run=False,
    )

    assert output_dir.exists()
    images_tr = output_dir / "imagesTr"
    labels_tr = output_dir / "labelsTr"
    assert images_tr.exists()
    assert labels_tr.exists()

    danh_sach_tep_anh = list(images_tr.glob("*.png"))
    danh_sach_tep_nhan = list(labels_tr.glob("*.png"))
    assert len(danh_sach_tep_anh) == 8
    assert len(danh_sach_tep_nhan) == 8

    # Verify each image and label properties
    for img_p in danh_sach_tep_anh:
        assert img_p.name.endswith("_0000.png")
        ma_ca_benh = img_p.name[:-9]
        lbl_p = labels_tr / f"{ma_ca_benh}.png"
        assert lbl_p.exists(), f"Missing label for {ma_ca_benh}"

        # Read image with cv2 to verify 1-channel grayscale
        img = cv2.imread(str(img_p), cv2.IMREAD_UNCHANGED)
        assert img.ndim == 2, f"Expected 1-channel 2D image, got shape {img.shape}"

        # Read mask to verify binary values {0, 1}
        lbl = cv2.imread(str(lbl_p), cv2.IMREAD_UNCHANGED)
        assert lbl.ndim == 2, f"Expected 1-channel 2D mask, got shape {lbl.shape}"
        assert img.shape == lbl.shape, f"Shape mismatch: img={img.shape}, lbl={lbl.shape}"
        unique_vals = set(np.unique(lbl).tolist())
        assert unique_vals.issubset({0, 1}), f"Mask has unexpected values: {unique_vals}"

    # Verify using nnU-Net v2's official integrity verifier
    # Should complete without error
    verify_dataset_integrity(str(output_dir), num_processes=2)


def test_val_as_test_mode(sample_splits: tuple[Path, Path], tmp_path: Path):
    """Test validation mode 'test' correctly isolates imagesTs / labelsTs."""
    train_csv, val_csv = sample_splits
    output_dir = tmp_path / "Dataset101_MMOTU_TestMode"

    manifest = chuan_bi_tap_du_lieu_mmotu(
        csv_huan_luyen=train_csv,
        csv_kiem_dinh=val_csv,
        thu_muc_dau_ra=output_dir,
        limit=8,
        che_do_kiem_dinh="test",
        che_do_tep="copy",
        dry_run=False,
    )

    assert manifest["val_mode"] == "test"
    assert (output_dir / "imagesTr").exists()
    assert (output_dir / "labelsTr").exists()
    assert (output_dir / "imagesTs").exists()
    assert (output_dir / "labelsTs").exists()

    tr_imgs = list((output_dir / "imagesTr").glob("*.png"))
    ts_imgs = list((output_dir / "imagesTs").glob("*.png"))
    assert len(tr_imgs) + len(ts_imgs) == 8
    assert manifest["num_training_cases"] == len(tr_imgs)
    assert manifest["num_testing_cases"] == len(ts_imgs)


def test_partial_hardlink_fallback_does_not_modify_source_image(tmp_path: Path, monkeypatch):
    anh_nguon = tmp_path / "source.jpg"
    mat_na_nguon = tmp_path / "source_mask.png"
    assert cv2.imwrite(
        str(anh_nguon),
        np.full((8, 8), 25, dtype=np.uint8),
        [cv2.IMWRITE_JPEG_QUALITY, 91],
    )
    assert cv2.imwrite(str(mat_na_nguon), np.pad(np.ones((2, 2), dtype=np.uint8), ((3, 3), (3, 3))))
    original_image_bytes = anh_nguon.read_bytes()
    original_link = os.link
    link_calls = 0

    def fail_mask_link(src, dst):
        nonlocal link_calls
        link_calls += 1
        if link_calls == 2:
            raise OSError("synthetic mask link failure")
        original_link(src, dst)

    monkeypatch.setattr(nnunet_prep.os, "link", fail_mask_link)
    output_image = tmp_path / "output" / "case_001_0000.png"
    output_mask = tmp_path / "output" / "case_001.png"

    result = chuyen_doi_ca_benh_don(
        "case_001", anh_nguon, mat_na_nguon, output_image, output_mask, file_mode="hardlink"
    )

    assert result == ("case_001", True, None)
    assert anh_nguon.read_bytes() == original_image_bytes
    assert output_image.is_file()
    assert output_mask.is_file()


@pytest.mark.parametrize(("failed_write", "expected_error"), [(1, "image"), (2, "mask")])
def test_failed_cv2_write_is_reported_as_conversion_failure(
    tmp_path: Path, monkeypatch, failed_write: int, expected_error: str
):
    anh_nguon = tmp_path / "source.png"
    mat_na_nguon = tmp_path / "source_mask.png"
    assert cv2.imwrite(str(anh_nguon), np.full((8, 8), 25, dtype=np.uint8))
    assert cv2.imwrite(str(mat_na_nguon), np.pad(np.ones((2, 2), dtype=np.uint8), ((3, 3), (3, 3))))
    original_imwrite = cv2.imwrite
    write_calls = 0

    def fail_selected_write(path, image, *args, **kwargs):
        nonlocal write_calls
        write_calls += 1
        if write_calls == failed_write:
            return False
        return original_imwrite(path, image, *args, **kwargs)

    monkeypatch.setattr(nnunet_prep.cv2, "imwrite", fail_selected_write)
    output_image = tmp_path / "output" / "case_002_0000.png"
    output_mask = tmp_path / "output" / "case_002.png"

    result = chuyen_doi_ca_benh_don("case_002", anh_nguon, mat_na_nguon, output_image, output_mask)

    assert result[0] == "case_002"
    assert result[1] is False
    assert expected_error in (result[2] or "").lower()
