import csv
import hashlib
import json

import cv2
import numpy as np
import pytest

from ai_training.finetune_2d_unet import finetune, kiem_tra_hop_le_nguon_goc_checkpoint
from tests.patient_split_fixture import gan_kem_bang_chung_dinh_danh_nguon


def test_finetune_rejects_incomplete_image_level_split_before_loading_checkpoint(tmp_path):
    split_dir = tmp_path / "image-level-only"
    split_dir.mkdir()
    (split_dir / "manifest.json").write_text(
        json.dumps({"status": "ready_for_image_level_training"}), encoding="utf-8"
    )
    output_dir = tmp_path / "finetune-output"

    with pytest.raises(ValueError, match="Required train split"):
        finetune(
            split_dir=split_dir,
            checkpoint=tmp_path / "missing-checkpoint.pth",
            output_dir=output_dir,
            epochs=1,
        )

    assert not output_dir.exists()


def test_finetune_rejects_checkpoint_without_verified_training_provenance(tmp_path):
    split_dir = tmp_path / "patient-split"
    split_dir.mkdir()
    counts = {}
    for index, split in enumerate(("train", "val", "test"), start=1):
        duong_dan_anh = split_dir / f"{split}.jpg"
        duong_dan_mat_na = split_dir / f"{split}.png"
        assert cv2.imwrite(str(duong_dan_anh), np.full((24, 32), index, dtype=np.uint8))
        assert cv2.imwrite(str(duong_dan_mat_na), np.zeros((24, 32), dtype=np.uint8))
        rows = [{
            "case_id": f"case-{split}",
            "patient_id": f"patient-{index}",
            "image_sha256": hashlib.sha256(duong_dan_anh.read_bytes()).hexdigest(),
            "mask_sha256": hashlib.sha256(duong_dan_mat_na.read_bytes()).hexdigest(),
            "image_path": str(duong_dan_anh),
            "mask_path": str(duong_dan_mat_na),
        }]
        with (split_dir / f"{split}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        counts[split] = len(rows)
    (split_dir / "manifest.json").write_text(
        json.dumps(
            {
                "patient_ids_verified": True,
                "source_patient_identity_verified": True,
                "split_counts": counts,
            }
        ),
        encoding="utf-8",
    )
    gan_kem_bang_chung_dinh_danh_nguon(split_dir)
    output_dir = tmp_path / "finetune-output"

    with pytest.raises(ValueError, match="(?i)checkpoint provenance"):
        finetune(
            split_dir=split_dir,
            checkpoint=tmp_path / "unverified-checkpoint.pth",
            output_dir=output_dir,
            epochs=1,
        )

    assert not output_dir.exists()


def test_checkpoint_provenance_rejects_sha256_mismatch(tmp_path):
    checkpoint = tmp_path / "model.pth"
    checkpoint.write_bytes(b"weights")
    provenance = {
        "identity_status": "patient_level_verified",
        "test_split_image_data_used": False,
        "checkpoint_sha256": "0" * 64,
        "checkpoint": str(checkpoint.resolve()),
        "split_manifest_sha256": "1" * 64,
    }
    (tmp_path / "full_unet_run_config.json").write_text(json.dumps(provenance), encoding="utf-8")

    with pytest.raises(ValueError, match="(?i)checkpoint provenance"):
        kiem_tra_hop_le_nguon_goc_checkpoint(checkpoint)


def test_checkpoint_provenance_rejects_different_split_manifest(tmp_path):
    checkpoint = tmp_path / "model.pth"
    checkpoint.write_bytes(b"weights")
    provenance = {
        "identity_status": "patient_level_verified",
        "test_split_image_data_used": False,
        "checkpoint_sha256": hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
        "checkpoint": str(checkpoint.resolve()),
        "split_manifest_sha256": "1" * 64,
    }
    (tmp_path / "full_unet_run_config.json").write_text(json.dumps(provenance), encoding="utf-8")

    with pytest.raises(ValueError, match="(?i)checkpoint provenance"):
        kiem_tra_hop_le_nguon_goc_checkpoint(checkpoint, manifest_sha256_tap_chia_ky_vong="2" * 64)
