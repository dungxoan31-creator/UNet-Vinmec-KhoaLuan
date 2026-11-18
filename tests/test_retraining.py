import csv
import hashlib
import json

import cv2
import numpy as np
import pytest
import torch
from torch.utils.data import DataLoader

from ai_training.dataset_loader import get_dataloaders
from ai_training.train_baseline_unet import (
    compute_batch_metrics,
    huan_luyen_baseline,
    load_initial_checkpoint,
    tinh_batch_dice,
)
from scripts.prepare_vinmec import prepare_splits
from tests.patient_split_fixture import gan_kem_bang_chung_dinh_danh_nguon
from tests.test_vinmec_pipeline import _pair


def _ghi_tap_chia_benh_nhan_da_xac_minh(thu_muc_tap_chia):
    thu_muc_tap_chia.mkdir(parents=True)
    counts = {}
    for split in ("train", "val", "test"):
        duong_dan_anh = thu_muc_tap_chia / f"{split}.jpg"
        duong_dan_mat_na = thu_muc_tap_chia / f"{split}.png"
        assert cv2.imwrite(str(duong_dan_anh), np.full((24, 32), len(counts) + 1, dtype=np.uint8))
        assert cv2.imwrite(str(duong_dan_mat_na), np.zeros((24, 32), dtype=np.uint8))
        with (thu_muc_tap_chia / f"{split}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(
                stream,
                fieldnames=("case_id", "patient_id", "image_path", "mask_path", "image_sha256", "mask_sha256"),
            )
            writer.writeheader()
            writer.writerow(
                {
                    "case_id": f"case-{split}",
                    "patient_id": f"patient-{split}",
                    "image_path": str(duong_dan_anh),
                    "mask_path": str(duong_dan_mat_na),
                    "image_sha256": hashlib.sha256(duong_dan_anh.read_bytes()).hexdigest(),
                    "mask_sha256": hashlib.sha256(duong_dan_mat_na.read_bytes()).hexdigest(),
                }
            )
        counts[split] = 1
    (thu_muc_tap_chia / "manifest.json").write_text(
        json.dumps(
            {
                "patient_ids_verified": True,
                "source_patient_identity_verified": True,
                "split_counts": counts,
            }
        ),
        encoding="utf-8",
    )
    gan_kem_bang_chung_dinh_danh_nguon(thu_muc_tap_chia)


def test_dice_weights_each_case_equally():
    logits = torch.tensor([[[[10.0, 10.0]]], [[[-10.0, -10.0]]]])
    danh_sach_mat_na = torch.ones_like(logits)
    assert abs(tinh_batch_dice(logits, danh_sach_mat_na) - 0.5) < 1e-4


def test_empty_ground_truth_recall_matches_evaluator_convention():
    metrics = compute_batch_metrics(torch.full((1, 1, 2, 2), 10.0), torch.zeros(1, 1, 2, 2))
    assert metrics["dice"].item() == 0.0
    assert metrics["iou"].item() == 0.0
    assert metrics["recall"].item() == 1.0


def test_initial_checkpoint_loads_all_weights_strictly(tmp_path):
    nguon = torch.nn.Conv2d(1, 1, 1)
    checkpoint = tmp_path / "initial.pth"
    torch.save(nguon.state_dict(), checkpoint)
    target = torch.nn.Conv2d(1, 1, 1)

    digest = load_initial_checkpoint(target, checkpoint, torch.device("cpu"))

    assert len(digest) == 64
    assert all(torch.equal(nguon.state_dict()[key], target.state_dict()[key]) for key in nguon.state_dict())


def test_initial_checkpoint_rejects_architecture_mismatch(tmp_path):
    checkpoint = tmp_path / "initial.pth"
    torch.save(torch.nn.Conv2d(1, 1, 1).state_dict(), checkpoint)

    with pytest.raises(RuntimeError):
        load_initial_checkpoint(torch.nn.Conv2d(2, 1, 1), checkpoint, torch.device("cpu"))


def test_training_augmentation_is_reproducible(tmp_path):
    for stem in range(6):
        _pair(tmp_path, "train", str(stem))
    _pair(tmp_path, "test", "9")
    splits = tmp_path / "splits"
    prepare_splits(tmp_path, splits, val_fraction=0.3)
    first, _, _ = get_dataloaders(splits, batch_size=2, seed=17)
    second, _, _ = get_dataloaders(splits, batch_size=2, seed=17)
    assert [type(transform).__name__ for transform in first.dataset.transform.transforms] == [
        "HorizontalFlip",
        "RandomBrightnessContrast",
    ]
    for first_batch, second_batch in zip(first, second):
        assert first_batch["case_id"] == second_batch["case_id"]
        assert torch.equal(first_batch["image"], second_batch["image"])
        assert torch.equal(first_batch["mask"], second_batch["mask"])


def test_training_persists_metrics_and_configuration_each_epoch(tmp_path, monkeypatch):
    split_dir = tmp_path / "patient-level-split"
    _ghi_tap_chia_benh_nhan_da_xac_minh(split_dir)
    samples = [
        {"image": torch.ones(1, 8, 8), "mask": torch.ones(1, 8, 8)},
        {"image": torch.zeros(1, 8, 8), "mask": torch.zeros(1, 8, 8)},
        {"image": torch.ones(1, 8, 8), "mask": torch.ones(1, 8, 8)},
    ]
    loader = DataLoader(samples, batch_size=2)
    monkeypatch.setattr("ai_training.train_baseline_unet.get_train_val_dataloaders", lambda **kwargs: (loader, loader))

    def tiny_model(**kwargs):
        mo_hinh = torch.nn.Conv2d(1, 1, 1)
        with torch.no_grad():
            mo_hinh.weight.fill_(1.0)
            mo_hinh.bias.fill_(0.5)
        return mo_hinh

    monkeypatch.setattr("ai_training.train_baseline_unet.StandardUNet", tiny_model)
    checkpoint = huan_luyen_baseline(
        epochs=2, kich_thuoc_batch=2, thu_muc_checkpoint=str(tmp_path), seed=17, patience=8, splits_dir=str(split_dir)
    )
    assert torch.load(checkpoint, map_location="cpu", weights_only=True)
    assert torch.load(tmp_path / "baseline_unet_last.pth", map_location="cpu", weights_only=True)
    lich_su = json.loads((tmp_path / "vinmec_unet_best_history.json").read_text())
    assert len(lich_su) == 2
    assert all({"val_dice", "val_iou", "val_recall", "elapsed_seconds"} <= row.keys() for row in lich_su)
    assert all(abs(row["val_dice"] - 0.6667) < 1e-4 for row in lich_su)
    config = json.loads((tmp_path / "run_config.json").read_text())
    assert config["seed"] == 17
    assert config["batch_size"] == 2
    assert config["device"] in {"cpu", "cuda"}
    assert config["train_samples"] == len(samples)
    assert config["optimizer"] == "AdamW(weight_decay=1e-4)"
    assert config["scheduler"] == "CosineAnnealingLR(eta_min=1e-6)"
    assert config["validation_metric"] == "mean per-image Dice at 512x512, threshold 0.5"


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA AMP overflow requires a GPU")
def test_amp_gradient_overflow_skips_update_instead_of_crashing(tmp_path, monkeypatch):
    import ai_training.train_baseline_unet as baseline_unet

    split_dir = tmp_path / "patient-level-split"
    _ghi_tap_chia_benh_nhan_da_xac_minh(split_dir)
    samples = [{"image": torch.ones(1, 8, 8), "mask": torch.zeros(1, 8, 8)}] * 2
    loader = DataLoader(samples, batch_size=2)
    monkeypatch.setattr("ai_training.train_baseline_unet.get_train_val_dataloaders", lambda **kwargs: (loader, loader))
    initial_weights = {}

    def tiny_model(**kwargs):
        mo_hinh = torch.nn.Conv2d(1, 1, 1)
        initial_weights.update({name: value.clone() for name, value in mo_hinh.state_dict().items()})
        return mo_hinh

    monkeypatch.setattr("ai_training.train_baseline_unet.StandardUNet", tiny_model)
    scaler_type = torch.amp.GradScaler
    monkeypatch.setattr(
        "ai_training.train_baseline_unet.torch.amp.GradScaler",
        lambda device, enabled: scaler_type(device, enabled=enabled, init_scale=2.0**30),
    )
    schedulers = []
    cosine_annealing_lr = torch.optim.lr_scheduler.CosineAnnealingLR

    def create_scheduler(*args, **kwargs):
        scheduler = cosine_annealing_lr(*args, **kwargs)
        schedulers.append(scheduler)
        return scheduler

    monkeypatch.setattr(baseline_unet, "CosineAnnealingLR", create_scheduler)
    checkpoint = huan_luyen_baseline(
        epochs=1, kich_thuoc_batch=2, thu_muc_checkpoint=str(tmp_path), splits_dir=str(split_dir)
    )
    lich_su = json.loads((tmp_path / "vinmec_unet_best_history.json").read_text())
    assert lich_su[0]["amp_skipped_steps"] == 1
    assert schedulers[0].last_epoch == 0
    saved_weights = torch.load(checkpoint, map_location="cpu", weights_only=True)
    assert all(torch.equal(saved_weights[name], value) for name, value in initial_weights.items())
