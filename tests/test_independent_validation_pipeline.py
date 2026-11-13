import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import torch

from backend.models.unet import StandardUNet

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts" / "run_independent_validation.py"


def _ghi_tap_chia(thu_muc_tap_chia, split, danh_sach_duong_dan_anh):
    duong_dan = thu_muc_tap_chia / f"{split}.csv"
    with duong_dan.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["case_id", "image_path", "mask_path"])
        writer.writeheader()
        for index, duong_dan_anh in enumerate(danh_sach_duong_dan_anh):
            writer.writerow({
                "case_id": f"synthetic_{split}_{index}",
                "image_path": str(duong_dan_anh),
                "mask_path": "",
            })
    return duong_dan


def _ghi_ung_vien(root, thu_muc_tap_chia):
    checkpoint = root / "checkpoints" / "synthetic-candidate.pth"
    checkpoint.parent.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(7)
    torch.save(StandardUNet(in_channels=1, num_classes=1, base_filters=32).state_dict(), checkpoint)
    checkpoint_hash = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    split_hashes = {
        split: hashlib.sha256((thu_muc_tap_chia / f"{split}.csv").read_bytes()).hexdigest()
        for split in ("train", "val", "test")
    }
    split_manifest = thu_muc_tap_chia / "manifest.json"
    split_manifest.write_text(json.dumps({
        "deduplication": "SHA-256 of raw image bytes",
        "patient_level_independence_verified": False,
        "source_patient_identity_verified": False,
    }), encoding="utf-8")
    evidence_path = root / "training-evidence.json"
    evidence_path.write_text(json.dumps({
        "test_split_image_data_used": False,
        "split_sha256": split_hashes,
        "split_manifest_sha256": hashlib.sha256(split_manifest.read_bytes()).hexdigest(),
        "checkpoint_best_sha256": checkpoint_hash,
    }), encoding="utf-8")
    selected_path = root / "selected_model.json"
    selected_path.write_text(json.dumps({
        "architecture": "standard_unet",
        "model_version": "synthetic-test-only",
        "checkpoint": checkpoint.relative_to(root).as_posix(),
        "checkpoint_sha256": checkpoint_hash,
        "threshold": 0.4,
        "horizontal_flip_tta": True,
        "input_normalization": {"mean": 0.0, "std": 1.0},
        "selection_split": "val",
        "selection_is_validation_tuned": True,
        "test_evaluation": None,
        "candidate_only": True,
        "independent_gate_status": "BLOCKED",
        "training_evidence": evidence_path.relative_to(root).as_posix(),
    }), encoding="utf-8")
    return selected_path.read_bytes()


def _run(root, split_dir, selected_path, output):
    return subprocess.run(
        [
            sys.executable,
            str(RUNNER),
            "--root", str(root),
            "--split-dir", str(split_dir),
            "--model-manifest", str(selected_path),
            "--output", str(output),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_runner_blocks_duplicate_images_and_keeps_candidate_registry_unchanged(tmp_path):
    split_dir = tmp_path / "splits"
    split_dir.mkdir()
    shared_image = tmp_path / "shared.bin"
    shared_image.write_bytes(b"same raw ultrasound image")
    validation_image = tmp_path / "validation.bin"
    validation_image.write_bytes(b"different image")
    _ghi_tap_chia(split_dir, "train", [shared_image])
    _ghi_tap_chia(split_dir, "val", [validation_image])
    _ghi_tap_chia(split_dir, "test", [shared_image])
    (split_dir / "manifest.json").write_text(json.dumps({
        "deduplication": "SHA-256 of raw image bytes",
        "patient_level_independence_verified": False,
        "source_patient_identity_verified": False,
    }), encoding="utf-8")
    selected_path = tmp_path / "selected_model.json"
    selected_path.write_text(json.dumps({"candidate_only": True}), encoding="utf-8")
    original_selection = selected_path.read_bytes()
    output = tmp_path / "artifacts" / "blocked.json"

    result = _run(tmp_path, split_dir, selected_path, output)

    assert result.returncode == 2, result.stdout + result.stderr
    assert output.is_file(), result.stderr
    bao_cao = json.loads(output.read_text(encoding="utf-8"))
    assert bao_cao["status"] == "BLOCKED_DUPLICATE_IMAGE"
    assert bao_cao["split_audit"]["cross_split_duplicate_counts"]["train_test"] == 1
    assert bao_cao["patient_level_independence_verified"] is False
    assert bao_cao["evidence_classification"] == "technical_benchmark_unverified_patient_id"
    assert selected_path.read_bytes() == original_selection


def test_runner_records_invalid_split_manifest_as_blocked(tmp_path):
    split_dir = tmp_path / "splits"
    split_dir.mkdir()
    (split_dir / "manifest.json").write_text("[]", encoding="utf-8")
    selected_path = tmp_path / "selected_model.json"
    selected_path.write_text("{}", encoding="utf-8")
    output = tmp_path / "artifacts" / "blocked.json"

    result = _run(tmp_path, split_dir, selected_path, output)

    assert result.returncode == 2
    assert output.is_file()
    bao_cao = json.loads(output.read_text(encoding="utf-8"))
    assert bao_cao["status"] == "BLOCKED_SPLIT_PROVENANCE"
    assert bao_cao["benchmark_performed"] is False


def test_runner_evaluates_synthetic_candidate_as_technical_only_and_refuses_overwrite(tmp_path):
    root = tmp_path
    split_dir = root / "splits"
    split_dir.mkdir()
    danh_sach_anh = []
    for split, value in (("train", 40), ("val", 80), ("test", 120)):
        anh = np.full((32, 40), value, dtype=np.uint8)
        mat_na = np.zeros((32, 40), dtype=np.uint8)
        mat_na[8:20, 10:28] = 255
        duong_dan_anh, duong_dan_mat_na = root / f"{split}.png", root / f"{split}-mask.png"
        assert cv2.imwrite(str(duong_dan_anh), anh)
        assert cv2.imwrite(str(duong_dan_mat_na), mat_na)
        danh_sach_anh.append((split, duong_dan_anh, duong_dan_mat_na))
    for split, duong_dan_anh, _mask_path in danh_sach_anh:
        _ghi_tap_chia(split_dir, split, [duong_dan_anh])
    test_csv = split_dir / "test.csv"
    with test_csv.open(newline="", encoding="utf-8") as stream:
        test_rows = list(csv.DictReader(stream))
    test_rows[0]["mask_path"] = str(danh_sach_anh[-1][2])
    with test_csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["case_id", "image_path", "mask_path"])
        writer.writeheader()
        writer.writerows(test_rows)
    selected_path = root / "selected_model.json"
    original_selection = _ghi_ung_vien(root, split_dir)
    output = root / "artifacts" / "technical-report.json"

    result = _run(root, split_dir, selected_path, output)

    assert result.returncode == 0, result.stdout + result.stderr
    bao_cao = json.loads(output.read_text(encoding="utf-8"))
    assert bao_cao["status"] == "TECHNICAL_BENCHMARK_ONLY"
    assert bao_cao["benchmark_performed"] is True
    assert bao_cao["patient_level_independence_verified"] is False
    assert bao_cao["source_patient_identity_verified"] is False
    assert bao_cao["test_split_not_used_claimed_by_training_config"] is True
    assert bao_cao["test_split_exposure_independently_verified"] is False
    assert bao_cao["evidence_classification"] == "technical_benchmark_unverified_patient_id"
    assert set(bao_cao["segmentation_metrics"]) == {"dice", "iou", "recall", "precision", "specificity"}
    hieu_chuan = bao_cao["pixel_probability_calibration"]
    assert hieu_chuan["scope"] == "segmentation pixel probabilities; not disease probability"
    assert sum(bucket["count"] for bucket in hieu_chuan["bins"]) == 512 * 512
    assert 0 <= hieu_chuan["brier_score"] <= 1
    assert bao_cao["model"]["candidate_only"] is True
    assert "patient_id" not in bao_cao
    assert selected_path.read_bytes() == original_selection

    byte_bao_cao = output.read_bytes()
    rerun = _run(root, split_dir, selected_path, output)
    assert rerun.returncode == 2
    assert "Refusing to overwrite" in rerun.stderr
    assert output.read_bytes() == byte_bao_cao
