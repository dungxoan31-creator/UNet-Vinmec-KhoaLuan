"""Research-only staged ovarian ultrasound segmentation trainer.

Stage 1 can run from the locally available VINMEC OTU_2d train/validation
pairs. Vinmec co-training and target fine-tuning are refused unless the frozen
Vinmec images and masks are present and pass the repository integrity checks.
No patient-independent or clinical-performance claim is made from image-level
splits.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import random
import shutil
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import segmentation_models_pytorch as smp
import torch
from torch.utils.data import ConcatDataset, DataLoader, WeightedRandomSampler

from ai_training.dataset_loader import OvarianUltrasoundDataset, cv2_imread_unicode
from backend.core.dataset_paths import resolve_dataset_path
from scripts.prepare_vinmec_segmentation_splits import sha256_file

GRAY_MEAN = 0.449
GRAY_STD = 0.226


class AdvancedHybridLoss(torch.nn.Module):
    """0.5 Focal-Tversky + 0.3 soft Dice + 0.2 BCEWithLogits."""

    def __init__(self, alpha: float = 0.3, beta: float = 0.7, gamma: float = 0.75):
        super().__init__()
        self.alpha = alpha
        self.beta = beta
        self.gamma = gamma
        self.bce = torch.nn.BCEWithLogitsLoss()

    def forward(self, logits: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
        probabilities = torch.sigmoid(logits).flatten(1)
        truth = targets.flatten(1)
        true_positive = (probabilities * truth).sum(dim=1)
        false_positive = (probabilities * (1.0 - truth)).sum(dim=1)
        false_negative = ((1.0 - probabilities) * truth).sum(dim=1)
        tversky = (true_positive + 1e-6) / (
            true_positive + self.alpha * false_positive + self.beta * false_negative + 1e-6
        )
        focal_tversky_loss = ((1.0 - tversky).clamp_min(0.0) ** self.gamma).mean()
        dice = (2.0 * true_positive + 1e-6) / (probabilities.sum(dim=1) + truth.sum(dim=1) + 1e-6)
        dice_loss = (1.0 - dice).mean()
        bce_loss = self.bce(logits, targets)
        return 0.5 * focal_tversky_loss + 0.3 * dice_loss + 0.2 * bce_loss


def xay_dung_mo_hinh(pretrained: bool = True) -> torch.nn.Module:
    return smp.UnetPlusPlus(
        encoder_name="resnet34",
        encoder_weights="imagenet" if pretrained else None,
        in_channels=1,
        classes=1,
        activation=None,
    )


def chuan_hoa_grayscale(images: torch.Tensor) -> torch.Tensor:
    return (images - GRAY_MEAN) / GRAY_STD


def segmentation_metrics(logits: torch.Tensor, targets: torch.Tensor) -> dict[str, list[float]]:
    du_doan = torch.sigmoid(logits) >= 0.5
    truth = targets >= 0.5
    du_doan = du_doan.flatten(1)
    truth = truth.flatten(1)
    tp = (du_doan & truth).sum(1).float()
    fp = (du_doan & ~truth).sum(1).float()
    fn = (~du_doan & truth).sum(1).float()
    tn = (~du_doan & ~truth).sum(1).float()
    dice_denominator = 2 * tp + fp + fn
    union = tp + fp + fn
    values = {
        "dice": torch.where(dice_denominator == 0, 1.0, 2 * tp / dice_denominator.clamp_min(1)),
        "iou": torch.where(union == 0, 1.0, tp / union.clamp_min(1)),
        "recall": torch.where(tp + fn == 0, 1.0, tp / (tp + fn).clamp_min(1)),
        "precision": torch.where(tp + fp == 0, (tp + fn == 0).float(), tp / (tp + fp).clamp_min(1)),
        "specificity": torch.where(tn + fp == 0, 1.0, tn / (tn + fp).clamp_min(1)),
    }
    return {key: value.detach().float().cpu().tolist() for key, value in values.items()}


def _duong_dan_du_an(recorded: str) -> Path:
    return resolve_dataset_path(ROOT, recorded).resolve()


def _source_specific_path(recorded: str, ten_nguon: str) -> Path:
    """Resolve without the legacy Vinmec-to-dataset/2d alias fallback."""
    duong_dan = Path(recorded)
    candidate = duong_dan.resolve() if duong_dan.is_absolute() else (ROOT / duong_dan).resolve()
    if not candidate.is_file():
        raise FileNotFoundError(
            f"Missing source-specific {ten_nguon} file: {candidate}. "
            "Legacy path aliases are not accepted as source provenance."
        )
    return candidate


def _doc_danh_sach_ban_ghi_tap_chia(
    thu_muc_tap_chia: Path,
    ten_tap_chia: str,
    expected_count: int,
    require_hashes: bool = True,
    nguon_nghiem_ngat: str | None = None,
) -> list[dict[str, str]]:
    import csv

    csv_path = thu_muc_tap_chia / f"{ten_tap_chia}.csv"
    if not csv_path.is_file():
        raise FileNotFoundError(f"Missing {ten_tap_chia} CSV: {csv_path}")
    with csv_path.open(newline="", encoding="utf-8-sig") as stream:
        danh_sach_ban_ghi = list(csv.DictReader(stream))
    if len(danh_sach_ban_ghi) != expected_count or not danh_sach_ban_ghi:
        raise ValueError(
            f"{ten_tap_chia} record count does not match manifest: {len(danh_sach_ban_ghi)} != {expected_count}"
        )
    image_hashes: set[str] = set()
    for row_number, row in enumerate(danh_sach_ban_ghi, start=2):
        if nguon_nghiem_ngat:
            duong_dan_anh = _source_specific_path(row["image_path"], f"{nguon_nghiem_ngat} image")
            duong_dan_mat_na = _source_specific_path(row["mask_path"], f"{nguon_nghiem_ngat} mask")
        else:
            duong_dan_anh = _duong_dan_du_an(row["image_path"])
            duong_dan_mat_na = _duong_dan_du_an(row["mask_path"])
        if not duong_dan_anh.is_file() or not duong_dan_mat_na.is_file():
            raise FileNotFoundError(f"Missing image/mask at {csv_path}:{row_number}")
        actual_image_hash = sha256_file(duong_dan_anh)
        actual_mask_hash = sha256_file(duong_dan_mat_na)
        if require_hashes and (
            actual_image_hash != row.get("image_sha256") or actual_mask_hash != row.get("mask_sha256")
        ):
            raise ValueError(f"Source hash mismatch at {csv_path}:{row_number}")
        row["image_sha256"] = actual_image_hash
        row["mask_sha256"] = actual_mask_hash
        if actual_image_hash in image_hashes:
            raise ValueError(f"Duplicate image content within {ten_tap_chia}: {row.get('case_id')}")
        image_hashes.add(actual_image_hash)
        anh = cv2_imread_unicode(str(duong_dan_anh))
        mat_na = cv2_imread_unicode(str(duong_dan_mat_na))
        if anh is None or mat_na is None or anh.ndim != 2 or mat_na.ndim != 2 or anh.shape != mat_na.shape:
            raise ValueError(f"Unreadable or misaligned image/mask at {csv_path}:{row_number}")
        if not set(np.unique(mat_na).tolist()).issubset({0, 1, 255}):
            raise ValueError(f"Mask is not binary at {csv_path}:{row_number}")
    return danh_sach_ban_ghi


def validate_vinmec_splits(thu_muc_tap_chia: Path) -> dict:
    manifest_path = thu_muc_tap_chia / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("dataset") not in ("VINMEC OTU_2d", "MMOTU OTU_2d") or manifest.get("split_level") != "image-level":
        raise ValueError("Stage 1 requires the verified image-level VINMEC OTU_2d split manifest")
    if manifest.get("patient_level_independence_verified") is not False:
        raise ValueError("VINMEC split provenance has unexpected cohort or identity claims")
    counts = manifest.get("split_counts", {})
    if counts.get("train") != 1000 or counts.get("val") != 469:
        raise ValueError("Expected upstream VINMEC OTU_2d split sizes: 1000 train and 469 validation")
    train_rows = _doc_danh_sach_ban_ghi_tap_chia(thu_muc_tap_chia, "train", counts["train"])
    val_rows = _doc_danh_sach_ban_ghi_tap_chia(thu_muc_tap_chia, "val", counts["val"])
    train_hashes = {row["image_sha256"] for row in train_rows}
    val_hashes = {row["image_sha256"] for row in val_rows}
    if train_hashes & val_hashes:
        raise ValueError("Train and validation contain identical image SHA-256 values")
    for split in ("train", "val"):
        nguon = manifest["source_label_files"][split]
        duong_dan_nhan = ROOT / nguon["path"]
        if not duong_dan_nhan.is_file() or sha256_file(duong_dan_nhan) != nguon["sha256"]:
            raise ValueError(f"Source global-category label list changed for {split}")
    return {
        "split_level": "image-level",
        "patient_level_independence_verified": False,
        "train_count": len(train_rows),
        "validation_count": len(val_rows),
        "unique_train_images": len(train_hashes),
        "unique_validation_images": len(val_hashes),
        "cross_split_sha256_overlap": 0,
        "test_split_accessed": False,
        "vinmec_data_used": manifest.get("vinmec_data_used", True),
    }


# Compatibility alias
validate_mmotu_splits = validate_vinmec_splits


def chay_epoch(
    model: torch.nn.Module,
    loader: DataLoader,
    criterion: AdvancedHybridLoss,
    device: torch.device,
    optimizer: torch.optim.Optimizer | None = None,
    scaler: torch.amp.GradScaler | None = None,
    tta_horizontal_flip: bool = False,
) -> dict[str, float]:
    training = optimizer is not None
    model.train(training)
    total_loss = 0.0
    sample_count = 0
    metric_values: dict[str, list[float]] = {key: [] for key in ("dice", "iou", "recall", "precision", "specificity")}
    amp_enabled = device.type == "cuda"
    grad_context = torch.enable_grad if training else torch.no_grad
    with grad_context():
        for batch in loader:
            danh_sach_anh = chuan_hoa_grayscale(batch["image"].to(device, non_blocking=True))
            danh_sach_mat_na = batch["mask"].to(device, non_blocking=True)
            if training:
                optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type=device.type, enabled=amp_enabled):
                logits = model(danh_sach_anh)
                if tta_horizontal_flip and not training:
                    flipped_logits = model(torch.flip(danh_sach_anh, dims=(3,)))
                    logits = (logits + torch.flip(flipped_logits, dims=(3,))) * 0.5
                loss = criterion(logits, danh_sach_mat_na)
            if training:
                assert scaler is not None
                scaler.scale(loss).backward()
                scaler.step(optimizer)
                scaler.update()
            batch_size = danh_sach_anh.shape[0]
            total_loss += loss.detach().float().item() * batch_size
            sample_count += batch_size
            for key, values in segmentation_metrics(logits.detach(), danh_sach_mat_na).items():
                metric_values[key].extend(values)
    return {
        "loss": total_loss / max(sample_count, 1),
        **{key: statistics.mean(values) for key, values in metric_values.items()},
    }


def train_stage1(
    thu_muc_tap_chia: Path,
    thu_muc_dau_ra: Path,
    epochs: int = 10,
    kich_thuoc_batch: int = 2,
    patience: int = 5,
    seed: int = 42,
) -> dict:
    thu_muc_tap_chia = thu_muc_tap_chia.resolve()
    thu_muc_dau_ra.mkdir(parents=True, exist_ok=True)
    split_integrity = validate_vinmec_splits(thu_muc_tap_chia)
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False

    tap_du_lieu_huan_luyen = OvarianUltrasoundDataset(str(thu_muc_tap_chia / "train.csv"), is_train=True, seed=seed)
    tap_du_lieu_kiem_dinh = OvarianUltrasoundDataset(str(thu_muc_tap_chia / "val.csv"), is_train=False)
    generator = torch.Generator().manual_seed(seed)
    train_loader = DataLoader(
        tap_du_lieu_huan_luyen,
        batch_size=kich_thuoc_batch,
        shuffle=True,
        num_workers=0,
        pin_memory=torch.cuda.is_available(),
        generator=generator,
    )
    val_loader = DataLoader(
        tap_du_lieu_kiem_dinh,
        batch_size=kich_thuoc_batch,
        shuffle=False,
        num_workers=0,
        pin_memory=torch.cuda.is_available(),
    )
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    mo_hinh = xay_dung_mo_hinh(pretrained=True).to(device)
    criterion = AdvancedHybridLoss().to(device)
    optimizer = torch.optim.AdamW(mo_hinh.parameters(), lr=2e-4, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-6)
    scaler = torch.amp.GradScaler(device.type, enabled=device.type == "cuda")
    best_path = thu_muc_dau_ra / "boosted_unetplusplus_vinmec_stage1_best.pth"
    last_path = thu_muc_dau_ra / "boosted_unetplusplus_vinmec_stage1_last.pth"
    lich_su: list[dict] = []
    best_dice = -1.0
    best_epoch = 0
    no_improvement = 0
    started = time.perf_counter()
    for epoch in range(1, epochs + 1):
        epoch_started = time.perf_counter()
        train_stats = chay_epoch(mo_hinh, train_loader, criterion, device, optimizer, scaler)
        val_stats = chay_epoch(mo_hinh, val_loader, criterion, device)
        scheduler.step()
        improved = val_stats["dice"] > best_dice + 1e-6
        if improved:
            best_dice = val_stats["dice"]
            best_epoch = epoch
            no_improvement = 0
            torch.save(mo_hinh.state_dict(), best_path)
        else:
            no_improvement += 1
        torch.save(mo_hinh.state_dict(), last_path)
        ban_ghi = {
            "epoch": epoch,
            "train": train_stats,
            "validation": val_stats,
            "learning_rate_next_epoch": optimizer.param_groups[0]["lr"],
            "best_validation_dice_so_far": best_dice,
            "is_best": improved,
            "epoch_seconds": round(time.perf_counter() - epoch_started, 2),
        }
        lich_su.append(ban_ghi)
        (thu_muc_dau_ra / "training_history.json").write_text(json.dumps(lich_su, indent=2) + "\n", encoding="utf-8")
        print(
            f"stage=1 epoch={epoch:02d}/{epochs} train_loss={train_stats['loss']:.4f} "
            f"train_dice={train_stats['dice']:.4f} val_loss={val_stats['loss']:.4f} "
            f"val_dice={val_stats['dice']:.4f} val_iou={val_stats['iou']:.4f} "
            f"val_recall={val_stats['recall']:.4f} best_val_dice={best_dice:.4f} "
            f"seconds={ban_ghi['epoch_seconds']:.1f}",
            flush=True,
        )
        if no_improvement >= patience:
            print(f"stage=1 early_stop=validation_dice_plateau patience={patience}", flush=True)
            break

    result = {
        "stage": 1,
        "status": "completed",
        "purpose": "VINMEC 2D research pretraining only",
        "architecture": "U-Net++ with ResNet34 ImageNet encoder",
        "torch_version": torch.__version__,
        "segmentation_models_pytorch_version": importlib.metadata.version("segmentation-models-pytorch"),
        "loss": "0.5 Focal-Tversky(alpha=0.3,beta=0.7,gamma=0.75) + 0.3 SoftDice + 0.2 BCEWithLogits",
        "optimizer": "AdamW(lr=2e-4, weight_decay=1e-4)",
        "scheduler": "CosineAnnealingLR",
        "preprocessing": "grayscale Letterbox 512x512 + CLAHE clipLimit=2.0 + ImageNet grayscale normalization",
        "seed": seed,
        "device": str(device),
        "gpu_name": torch.cuda.get_device_name(0) if device.type == "cuda" else None,
        "batch_size": kich_thuoc_batch,
        "epochs_requested": epochs,
        "epochs_completed": len(lich_su),
        "early_stopping_patience": patience,
        "selection_metric": "mean per-image validation Dice at threshold 0.5",
        "split_integrity": split_integrity,
        "split_dir": str(thu_muc_tap_chia),
        "train_csv_sha256": sha256_file(thu_muc_tap_chia / "train.csv"),
        "validation_csv_sha256": sha256_file(thu_muc_tap_chia / "val.csv"),
        "split_manifest_sha256": sha256_file(thu_muc_tap_chia / "manifest.json"),
        "patient_level_independence_verified": False,
        "vinmec_fine_tuned": False,
        "test_split_accessed": False,
        "best_epoch": best_epoch,
        "best_validation": lich_su[best_epoch - 1]["validation"],
        "best_checkpoint": str(best_path),
        "best_checkpoint_sha256": sha256_file(best_path),
        "last_checkpoint": str(last_path),
        "last_checkpoint_sha256": sha256_file(last_path),
        "duration_seconds": round(time.perf_counter() - started, 2),
        "history_path": str(thu_muc_dau_ra / "training_history.json"),
        "clinical_use": "not validated; research only; not for diagnosis or treatment decisions",
    }
    (thu_muc_dau_ra / "run_config.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2), flush=True)
    return result


def kiem_tra_hop_le_vinmec_huan_luyen_kiem_dinh(
    thu_muc_tap_chia: Path,
) -> tuple[list[dict[str, str]], list[dict[str, str]], dict]:
    """Validate only Vinmec train and validation; never open the test partition."""
    manifest_path = thu_muc_tap_chia / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Vinmec split manifest is missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    counts = manifest.get("split_counts", {})
    if counts.get("train") != 661 or counts.get("val") != 541:
        raise ValueError("Unexpected frozen Vinmec image-level split counts")
    train_rows = _doc_danh_sach_ban_ghi_tap_chia(
        thu_muc_tap_chia, "train", counts["train"], require_hashes=False, nguon_nghiem_ngat="Vinmec"
    )
    val_rows = _doc_danh_sach_ban_ghi_tap_chia(
        thu_muc_tap_chia, "val", counts["val"], require_hashes=False, nguon_nghiem_ngat="Vinmec"
    )
    train_hashes = {row["image_sha256"] for row in train_rows}
    val_hashes = {row["image_sha256"] for row in val_rows}
    if train_hashes & val_hashes:
        raise ValueError("Vinmec training and validation have duplicate image SHA-256 values")
    return (
        train_rows,
        val_rows,
        {
            "manifest_sha256": sha256_file(manifest_path),
            "train_csv_sha256": sha256_file(thu_muc_tap_chia / "train.csv"),
            "validation_csv_sha256": sha256_file(thu_muc_tap_chia / "val.csv"),
            "train_count": len(train_rows),
            "validation_count": len(val_rows),
            "train_validation_sha256_overlap": 0,
            "patient_level_independence_verified": False,
            "test_split_accessed": False,
        },
    )


def _make_loaders(
    tap_du_lieu_huan_luyen,
    tap_du_lieu_kiem_dinh,
    kich_thuoc_batch: int,
    seed: int,
    sampler=None,
) -> tuple[DataLoader, DataLoader]:
    generator = torch.Generator().manual_seed(seed)
    train_loader = DataLoader(
        tap_du_lieu_huan_luyen,
        batch_size=kich_thuoc_batch,
        shuffle=sampler is None,
        sampler=sampler,
        num_workers=0,
        pin_memory=torch.cuda.is_available(),
        generator=generator,
    )
    val_loader = DataLoader(
        tap_du_lieu_kiem_dinh,
        batch_size=kich_thuoc_batch,
        shuffle=False,
        num_workers=0,
        pin_memory=torch.cuda.is_available(),
    )
    return train_loader, val_loader


def _fit_finetuning_stage(
    *,
    so_giai_doan: int,
    ten_giai_doan: str,
    model: torch.nn.Module,
    loader_huan_luyen: DataLoader,
    loader_kiem_dinh: DataLoader,
    optimizer: torch.optim.Optimizer,
    scheduler,
    epochs: int,
    patience: int,
    device: torch.device,
    thu_muc_dau_ra: Path,
    provenance: dict,
    tta_horizontal_flip: bool = False,
    ten_checkpoint: str | None = None,
) -> dict:
    thu_muc_dau_ra.mkdir(parents=True, exist_ok=True)
    best_path = thu_muc_dau_ra / (ten_checkpoint or f"boosted_unetplusplus_stage{so_giai_doan}_best.pth")
    last_path = thu_muc_dau_ra / f"boosted_unetplusplus_stage{so_giai_doan}_last.pth"
    criterion = AdvancedHybridLoss().to(device)
    scaler = torch.amp.GradScaler(device.type, enabled=device.type == "cuda")
    lich_su: list[dict] = []
    best_dice = -1.0
    best_epoch = 0
    no_improvement = 0
    started = time.perf_counter()
    for epoch in range(1, epochs + 1):
        epoch_started = time.perf_counter()
        train_stats = chay_epoch(model, loader_huan_luyen, criterion, device, optimizer, scaler)
        val_stats = chay_epoch(
            model,
            loader_kiem_dinh,
            criterion,
            device,
            tta_horizontal_flip=tta_horizontal_flip,
        )
        scheduler.step()
        improved = val_stats["dice"] > best_dice + 1e-6
        if improved:
            best_dice = val_stats["dice"]
            best_epoch = epoch
            no_improvement = 0
            torch.save(model.state_dict(), best_path)
        else:
            no_improvement += 1
        torch.save(model.state_dict(), last_path)
        ban_ghi = {
            "epoch": epoch,
            "train": train_stats,
            "validation": val_stats,
            "learning_rates_next_epoch": [group["lr"] for group in optimizer.param_groups],
            "best_validation_dice_so_far": best_dice,
            "tta_horizontal_flip": tta_horizontal_flip,
            "is_best": improved,
            "epoch_seconds": round(time.perf_counter() - epoch_started, 2),
        }
        lich_su.append(ban_ghi)
        (thu_muc_dau_ra / "training_history.json").write_text(json.dumps(lich_su, indent=2) + "\n", encoding="utf-8")
        print(
            f"stage={so_giai_doan} epoch={epoch:02d}/{epochs} train_dice={train_stats['dice']:.4f} "
            f"val_dice={val_stats['dice']:.4f} val_iou={val_stats['iou']:.4f} "
            f"val_recall={val_stats['recall']:.4f} best_val_dice={best_dice:.4f} "
            f"seconds={ban_ghi['epoch_seconds']:.1f}",
            flush=True,
        )
        if no_improvement >= patience:
            print(f"stage={so_giai_doan} early_stop=validation_dice_plateau patience={patience}", flush=True)
            break

    result = {
        "stage": so_giai_doan,
        "stage_name": ten_giai_doan,
        "status": "completed",
        "architecture": "U-Net++ with ResNet34 ImageNet encoder",
        "loss": "0.5 Focal-Tversky(alpha=0.3,beta=0.7,gamma=0.75) + 0.3 SoftDice + 0.2 BCEWithLogits",
        "optimizer": [
            {
                "group": index,
                "initial_learning_rate": group.get("initial_lr", group["lr"]),
                "final_learning_rate": group["lr"],
                "parameter_count": sum(p.numel() for p in group["params"]),
            }
            for index, group in enumerate(optimizer.param_groups)
        ],
        "epochs_requested": epochs,
        "epochs_completed": len(lich_su),
        "early_stopping_patience": patience,
        "selection_metric": "mean per-image validation Dice at threshold 0.5",
        "validation_tta_horizontal_flip": tta_horizontal_flip,
        "device": str(device),
        "gpu_name": torch.cuda.get_device_name(0) if device.type == "cuda" else None,
        "patient_level_independence_verified": False,
        "test_split_accessed": False,
        "best_epoch": best_epoch,
        "best_validation": lich_su[best_epoch - 1]["validation"],
        "best_checkpoint": str(best_path),
        "best_checkpoint_sha256": sha256_file(best_path),
        "last_checkpoint": str(last_path),
        "last_checkpoint_sha256": sha256_file(last_path),
        "duration_seconds": round(time.perf_counter() - started, 2),
        "history_path": str(thu_muc_dau_ra / "training_history.json"),
        "provenance": provenance,
        "clinical_use": "not validated; research only; not for diagnosis or treatment decisions",
    }
    (thu_muc_dau_ra / "run_config.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2), flush=True)
    return result


def train_stage2(
    stage1_checkpoint: Path,
    thu_muc_tap_chia_stage1: Path,
    thu_muc_tap_chia_vinmec: Path,
    thu_muc_dau_ra: Path,
    epochs: int = 15,
    kich_thuoc_batch: int = 2,
    patience: int = 5,
    seed: int = 42,
) -> dict:
    stage1_integrity = validate_vinmec_splits(thu_muc_tap_chia_stage1)
    stage1_train_rows = _doc_danh_sach_ban_ghi_tap_chia(thu_muc_tap_chia_stage1, "train", 1000)
    vinmec_train_rows, vinmec_val_rows, vinmec_integrity = kiem_tra_hop_le_vinmec_huan_luyen_kiem_dinh(
        thu_muc_tap_chia_vinmec
    )
    stage1_train_hashes = {row["image_sha256"] for row in stage1_train_rows}
    vinmec_train_hashes = {row["image_sha256"] for row in vinmec_train_rows}
    vinmec_val_hashes = {row["image_sha256"] for row in vinmec_val_rows}
    if stage1_train_hashes & (vinmec_train_hashes | vinmec_val_hashes):
        raise ValueError("Stage 1 training images overlap Vinmec train/validation by SHA-256")
    stage1_train = OvarianUltrasoundDataset(
        str(thu_muc_tap_chia_stage1 / "train.csv"),
        is_train=True,
        seed=seed,
    )
    vinmec_train = OvarianUltrasoundDataset(
        str(thu_muc_tap_chia_vinmec / "train.csv"),
        is_train=True,
        seed=seed + 1,
    )
    vinmec_val = OvarianUltrasoundDataset(str(thu_muc_tap_chia_vinmec / "val.csv"), is_train=False)
    combined = ConcatDataset((stage1_train, vinmec_train))
    per_source_count = max(len(stage1_train), len(vinmec_train))
    sample_weights = torch.cat(
        (
            torch.full((len(stage1_train),), 1.0 / len(stage1_train), dtype=torch.double),
            torch.full((len(vinmec_train),), 1.0 / len(vinmec_train), dtype=torch.double),
        )
    )
    sampler = WeightedRandomSampler(
        sample_weights,
        num_samples=2 * per_source_count,
        replacement=True,
        generator=torch.Generator().manual_seed(seed),
    )
    train_loader, val_loader = _make_loaders(combined, vinmec_val, kich_thuoc_batch, seed, sampler=sampler)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    mo_hinh = xay_dung_mo_hinh(pretrained=False).to(device)
    state_dict = torch.load(stage1_checkpoint, map_location=device, weights_only=True)
    mo_hinh.load_state_dict(state_dict, strict=True)
    optimizer = torch.optim.AdamW(mo_hinh.parameters(), lr=2e-4, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-6)
    return _fit_finetuning_stage(
        so_giai_doan=2,
        ten_giai_doan="balanced VINMEC Stage 1 + Unified co-training",
        model=mo_hinh,
        loader_huan_luyen=train_loader,
        loader_kiem_dinh=val_loader,
        optimizer=optimizer,
        scheduler=scheduler,
        epochs=epochs,
        patience=patience,
        device=device,
        thu_muc_dau_ra=thu_muc_dau_ra,
        provenance={
            "stage1_checkpoint_sha256": sha256_file(stage1_checkpoint),
            "stage1_split_integrity": stage1_integrity,
            "vinmec_split_integrity": vinmec_integrity,
            "train_source_sampling": "equal expected draws from Stage 1 train and Vinmec train",
            "train_augmentation": "horizontal flip and brightness/contrast only; no geometric deformation",
            "validation_source": "Vinmec validation only",
            "cross_source_sha256_overlap": 0,
            "test_split_accessed": False,
        },
    )


def train_stage3(
    stage2_checkpoint: Path,
    thu_muc_tap_chia_vinmec: Path,
    thu_muc_dau_ra: Path,
    epochs: int = 25,
    kich_thuoc_batch: int = 2,
    patience: int = 6,
    seed: int = 42,
) -> dict:
    _, _, vinmec_integrity = kiem_tra_hop_le_vinmec_huan_luyen_kiem_dinh(thu_muc_tap_chia_vinmec)
    vinmec_train = OvarianUltrasoundDataset(
        str(thu_muc_tap_chia_vinmec / "train.csv"),
        is_train=True,
        seed=seed,
    )
    vinmec_val = OvarianUltrasoundDataset(str(thu_muc_tap_chia_vinmec / "val.csv"), is_train=False)
    train_loader, val_loader = _make_loaders(vinmec_train, vinmec_val, kich_thuoc_batch, seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    mo_hinh = xay_dung_mo_hinh(pretrained=False).to(device)
    state_dict = torch.load(stage2_checkpoint, map_location=device, weights_only=True)
    mo_hinh.load_state_dict(state_dict, strict=True)
    optimizer = torch.optim.AdamW(
        (
            {"params": mo_hinh.encoder.parameters(), "lr": 5e-6},
            {
                "params": list(mo_hinh.decoder.parameters()) + list(mo_hinh.segmentation_head.parameters()),
                "lr": 5e-5,
            },
        ),
        weight_decay=1e-4,
    )
    warmup_epochs = 3

    def warmup_cosine(epoch: int) -> float:
        if epoch < warmup_epochs:
            return (epoch + 1) / warmup_epochs
        progress = min(1.0, (epoch - warmup_epochs + 1) / max(epochs - warmup_epochs, 1))
        cosine = 0.5 * (1.0 + np.cos(np.pi * progress))
        return 0.02 + 0.98 * float(cosine)

    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, warmup_cosine)
    result = _fit_finetuning_stage(
        so_giai_doan=3,
        ten_giai_doan="Vinmec-only target fine-tuning",
        model=mo_hinh,
        loader_huan_luyen=train_loader,
        loader_kiem_dinh=val_loader,
        optimizer=optimizer,
        scheduler=scheduler,
        epochs=epochs,
        patience=patience,
        device=device,
        thu_muc_dau_ra=thu_muc_dau_ra,
        provenance={
            "stage2_checkpoint_sha256": sha256_file(stage2_checkpoint),
            "vinmec_split_integrity": vinmec_integrity,
            "training_source": "Vinmec train only",
            "train_augmentation": "horizontal flip and brightness/contrast only; no geometric deformation",
            "validation_source": "Vinmec validation only",
            "encoder_learning_rate": 5e-6,
            "decoder_learning_rate": 5e-5,
            "warmup_epochs": warmup_epochs,
            "scheduler": "3-epoch linear warmup followed by cosine decay",
            "test_split_accessed": False,
        },
        tta_horizontal_flip=True,
        ten_checkpoint="boosted_unetplusplus_multi_source_best.pth",
    )
    requested_checkpoint = ROOT / "checkpoints/boosted_unetplusplus_multi_source_best.pth"
    requested_checkpoint.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(Path(result["best_checkpoint"]), requested_checkpoint)
    result["requested_checkpoint_copy"] = str(requested_checkpoint)
    result["requested_checkpoint_copy_sha256"] = sha256_file(requested_checkpoint)
    (thu_muc_dau_ra / "run_config.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("1", "2", "3", "all"), default="all")
    parser.add_argument("--split-dir", type=Path, default=ROOT / "ai_training/splits/vinmec_2d_official_2026-10-27")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "checkpoints/boosted_unetplusplus_multi_source_2026-10-27",
    )
    parser.add_argument("--stage2-checkpoint", type=Path, default=None)
    parser.add_argument("--stage3-checkpoint", type=Path, default=None)
    parser.add_argument("--epochs", type=int, default=None)
    parser.add_argument("--skip-stage1", action="store_true", help="Reuse the existing verified Stage 1 checkpoint")
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--patience", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    args.output_dir = args.output_dir.resolve()
    vinmec_2d_split_dir = args.split_dir.resolve()
    vinmec_split_dir = ROOT / "ai_training/splits/unified_vinmec_clean_2026-10-06"
    stage1_dir = args.output_dir / "stage1_vinmec"
    stage2_dir = args.output_dir / "stage2_co_train"
    stage3_dir = args.output_dir / "stage3_vinmec_finetune"
    stage1_path = stage1_dir / "boosted_unetplusplus_vinmec_stage1_best.pth"
    stage2_path = stage2_dir / "boosted_unetplusplus_stage2_best.pth"
    if args.stage in {"1", "all"}:
        if args.skip_stage1:
            if not stage1_path.is_file() or not (stage1_dir / "run_config.json").is_file():
                raise FileNotFoundError("--skip-stage1 requires a Stage 1 checkpoint and run_config.json")
            print(f"stage=1 status=reused checkpoint={stage1_path}", flush=True)
        else:
            train_stage1(
                vinmec_2d_split_dir,
                stage1_dir,
                epochs=args.epochs or 10,
                kich_thuoc_batch=args.batch_size,
                patience=args.patience,
                seed=args.seed,
            )
    if args.stage in {"2", "3", "all"}:
        try:
            kiem_tra_hop_le_vinmec_huan_luyen_kiem_dinh(vinmec_split_dir)
        except (FileNotFoundError, ValueError) as exc:
            status = {
                "pipeline_status": "partial" if args.stage == "all" else "blocked",
                "stage_1_status": "completed" if stage1_path.is_file() else "not_run",
                "stage_2_status": "blocked_missing_or_invalid_vinmec_train_val",
                "stage_3_status": "blocked_missing_or_invalid_vinmec_train_val",
                "blocked_reason": str(exc),
                "vinmec_test_split_accessed": False,
            }
            args.output_dir.mkdir(parents=True, exist_ok=True)
            (args.output_dir / "pipeline_status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
            print("stage=2 status=blocked reason=missing_or_invalid_vinmec_train_val", flush=True)
            print("stage=3 status=blocked reason=missing_or_invalid_vinmec_train_val", flush=True)
            print(json.dumps(status, indent=2), flush=True)
            if args.stage != "all":
                raise SystemExit(2)
            return
    if args.stage == "2":
        if not stage1_path.is_file():
            raise FileNotFoundError(f"Stage 2 requires Stage 1 checkpoint: {stage1_path}")
        train_stage2(
            stage1_path,
            vinmec_2d_split_dir,
            vinmec_split_dir,
            stage2_dir,
            epochs=args.epochs or 15,
            kich_thuoc_batch=args.batch_size,
            patience=args.patience,
            seed=args.seed,
        )
    elif args.stage == "3":
        checkpoint = args.stage3_checkpoint or args.stage2_checkpoint or stage2_path
        if not checkpoint.is_file():
            raise FileNotFoundError(f"Stage 3 requires Stage 2 checkpoint: {checkpoint}")
        train_stage3(
            checkpoint,
            vinmec_split_dir,
            stage3_dir,
            epochs=args.epochs or 25,
            kich_thuoc_batch=args.batch_size,
            patience=args.patience,
            seed=args.seed,
        )
    elif args.stage == "all":
        stage1_result = json.loads((stage1_dir / "run_config.json").read_text(encoding="utf-8"))
        try:
            stage2_result = train_stage2(
                stage1_path,
                vinmec_2d_split_dir,
                vinmec_split_dir,
                stage2_dir,
                epochs=args.epochs or 15,
                kich_thuoc_batch=args.batch_size,
                patience=args.patience,
                seed=args.seed,
            )
            stage3_result = train_stage3(
                Path(stage2_result["best_checkpoint"]),
                vinmec_split_dir,
                stage3_dir,
                epochs=args.epochs or 25,
                kich_thuoc_batch=args.batch_size,
                patience=args.patience,
                seed=args.seed,
            )
            status = {
                "pipeline_status": "completed",
                "stages": [stage1_result, stage2_result, stage3_result],
                "vinmec_test_split_accessed": False,
            }
        except (FileNotFoundError, ValueError) as exc:
            status = {
                "pipeline_status": "partial",
                "stage_1_status": "completed",
                "stage_2_status": "blocked_missing_or_invalid_vinmec_train_val",
                "stage_3_status": "blocked_missing_or_invalid_vinmec_train_val",
                "blocked_reason": str(exc),
                "vinmec_test_split_accessed": False,
            }
        (args.output_dir / "pipeline_status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
        print(f"pipeline_status={status['pipeline_status']}", flush=True)
    if args.stage == "1":
        status = {
            "pipeline_status": "stage_1_completed",
            "stage_2_status": "not_run",
            "stage_3_status": "not_run",
            "vinmec_test_split_accessed": False,
        }
        (args.output_dir / "pipeline_status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
