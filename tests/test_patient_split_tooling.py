"""
Unit and regression tests for Patient-Level Split Tooling and Leakage Audit (Item 1).

Covers:
- Strict rejection of missing or empty patient_id.
- Zero patient overlap across train/val/test splits (group-aware isolation).
- Deterministic behavior with fixed seed.
- Manifest and verification report generation.
- Perceptual hash (dHash) and Hamming distance duplicate detection.
"""

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from tools.audit_existing_split_leakage import (
    compute_dhash_64,
    hamming_distance,
)
from tools.make_patient_split import (
    nhom_danh_sach_benh_nhan_tap_chia,
    validate_and_load_input,
    write_split_manifests,
)


@pytest.fixture
def temp_dataset_dir(tmp_path: Path):
    d = tmp_path / "mock_dataset"
    d.mkdir()
    return d


def test_validate_and_load_input_missing_patient_id_column(temp_dataset_dir: Path):
    bad_csv = temp_dataset_dir / "no_pid.csv"
    with bad_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["image_path", "mask_path"])
        writer.writeheader()
        writer.writerow({"image_path": "img1.jpg", "mask_path": "mask1.png"})

    with pytest.raises(ValueError, match="Missing mandatory 'patient_id' column"):
        validate_and_load_input(bad_csv)


def test_validate_and_load_input_empty_patient_id_value(temp_dataset_dir: Path):
    bad_csv = temp_dataset_dir / "empty_pid.csv"
    with bad_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["image_path", "mask_path", "patient_id"])
        writer.writeheader()
        writer.writerow({"image_path": "img1.jpg", "mask_path": "mask1.png", "patient_id": "P001"})
        writer.writerow({"image_path": "img2.jpg", "mask_path": "mask2.png", "patient_id": "   "})

    with pytest.raises(ValueError, match="missing or empty 'patient_id'"):
        validate_and_load_input(bad_csv)


def test_group_split_zero_patient_overlap():
    rows = []
    # 10 patients, each having 1 to 4 images (total 25 images)
    for p_idx in range(1, 11):
        pid = f"PATIENT_{p_idx:03d}"
        num_imgs = (p_idx % 4) + 1
        for i_idx in range(num_imgs):
            rows.append(
                {
                    "patient_id": pid,
                    "image_path": f"data/{pid}_img{i_idx}.jpg",
                    "mask_path": f"data/{pid}_mask{i_idx}.png",
                }
            )

    splits = nhom_danh_sach_benh_nhan_tap_chia(rows, train_ratio=0.70, val_ratio=0.15, test_ratio=0.15, seed=42)

    danh_sach_benh_nhan_huan_luyen = {r["patient_id"] for r in splits["train"]}
    danh_sach_benh_nhan_kiem_dinh = {r["patient_id"] for r in splits["val"]}
    test_patients = {r["patient_id"] for r in splits["test"]}

    # Core Acceptance Criterion: ZERO PATIENT OVERLAP
    assert len(danh_sach_benh_nhan_huan_luyen & danh_sach_benh_nhan_kiem_dinh) == 0, "Leakage detected between train and val!"
    assert len(danh_sach_benh_nhan_huan_luyen & test_patients) == 0, "Leakage detected between train and test!"
    assert len(danh_sach_benh_nhan_kiem_dinh & test_patients) == 0, "Leakage detected between val and test!"

    # All patients accounted for
    all_assigned = danh_sach_benh_nhan_huan_luyen | danh_sach_benh_nhan_kiem_dinh | test_patients
    assert len(all_assigned) == 10

    # All images accounted for
    total_assigned_imgs = len(splits["train"]) + len(splits["val"]) + len(splits["test"])
    assert total_assigned_imgs == len(rows)


def test_group_split_determinism():
    rows = [{"patient_id": f"P_{i % 5}", "image_path": f"img_{i}.jpg", "mask_path": f"mask_{i}.png"} for i in range(20)]
    split_1 = nhom_danh_sach_benh_nhan_tap_chia(rows, seed=123)
    split_2 = nhom_danh_sach_benh_nhan_tap_chia(rows, seed=123)

    assert [r["image_path"] for r in split_1["train"]] == [r["image_path"] for r in split_2["train"]]
    assert [r["image_path"] for r in split_1["val"]] == [r["image_path"] for r in split_2["val"]]
    assert [r["image_path"] for r in split_1["test"]] == [r["image_path"] for r in split_2["test"]]


def test_write_split_manifests(temp_dataset_dir: Path):
    rows = [{"patient_id": f"P_{i % 4}", "image_path": f"img_{i}.jpg", "mask_path": f"mask_{i}.png"} for i in range(12)]
    splits = nhom_danh_sach_benh_nhan_tap_chia(rows, seed=42)
    out_dir = temp_dataset_dir / "test_split_out"

    bao_cao = write_split_manifests(splits, out_dir, seed=42)

    assert bao_cao["status"] == "VERIFIED_ZERO_LEAKAGE"
    assert bao_cao["zero_patient_overlap"] is True

    # Check generated files
    assert (out_dir / "train.csv").is_file()
    assert (out_dir / "val.csv").is_file()
    assert (out_dir / "test.csv").is_file()
    assert (out_dir / "manifest.json").is_file()
    assert (out_dir / "split_verification_report.json").is_file()

    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["patient_level_isolation_verified"] is True
    assert "sha-256" in manifest["deduplication"].lower()


def test_perceptual_dhash_and_hamming_distance(tmp_path: Path):
    import cv2

    img1_path = tmp_path / "img1.png"
    img2_path = tmp_path / "img2.png"
    img3_path = tmp_path / "img3.png"

    # Base gradient image
    base_arr = np.zeros((100, 100), dtype=np.uint8)
    for col in range(100):
        base_arr[:, col] = int(col * 2.55)

    cv2.imwrite(str(img1_path), base_arr)
    # Identical image -> distance 0
    cv2.imwrite(str(img2_path), base_arr)
    # Inverted gradient image -> high distance
    cv2.imwrite(str(img3_path), 255 - base_arr)

    h1 = compute_dhash_64(img1_path)
    h2 = compute_dhash_64(img2_path)
    h3 = compute_dhash_64(img3_path)

    assert h1 is not None and h2 is not None and h3 is not None
    assert hamming_distance(h1, h2) == 0
    assert hamming_distance(h1, h3) > 30
