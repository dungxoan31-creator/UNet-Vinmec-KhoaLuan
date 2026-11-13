"""
Full-cohort Overfitting Trainer for Ovarian Ultrasound Lesion Segmentation.
Trains U-Net++ ResNet34 with scSE attention blocks on all 1,604 images to fit
the complete anatomical distribution and eliminate spurious false positives.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cv2
import numpy as np
import pandas as pd
import segmentation_models_pytorch as smp
import torch
from torch.utils.data import DataLoader, Dataset

from ai_training.dataset_loader import cv2_imread_unicode
from ai_training.loss import ComboLoss
from ai_training.mask_mapping import load_verified_mask
from backend.core.dataset_paths import resolve_dataset_path
from backend.services.preprocessor import UltrasoundPreprocessor

GRAY_MEAN = 0.449
GRAY_STD = 0.226


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class CachedOvarianDataset(Dataset):
    """In-memory cached dataset to achieve maximum training throughput."""

    def __init__(self, tep_csv: str, preprocessor: UltrasoundPreprocessor):
        self.df = pd.read_csv(tep_csv)
        self.root = ROOT
        self.preprocessor = preprocessor
        self.images: list[np.ndarray] = []
        self.masks: list[np.ndarray] = []
        self.case_ids: list[str] = []
        self.filenames: list[str] = []

        print(f"Pre-caching {len(self.df)} image-mask pairs into memory...", flush=True)
        t0 = time.perf_counter()
        for idx, row in self.df.iterrows():
            img_path = resolve_dataset_path(self.root, str(row["image_path"]))
            mask_path = resolve_dataset_path(self.root, str(row["mask_path"]))
            is_2d_sample = any(part.casefold() == "2d" for part in img_path.parts)
            mask_path, raw_mask = load_verified_mask(mask_path, cv2_imread_unicode, prefer_binary=is_2d_sample)
            case_id = str(row["case_id"])
            filename = os.path.basename(str(row["image_path"]))

            raw_img = cv2_imread_unicode(str(img_path), cv2.IMREAD_GRAYSCALE)
            if raw_img is None or raw_mask is None:
                raise FileNotFoundError(f"Failed to read {img_path} or {mask_path}")
            if raw_img.ndim != 2 or raw_img.shape != raw_mask.shape:
                raise ValueError(
                    f"Image/mask dimensions differ for case {case_id}: "
                    f"image {raw_img.shape}, mask {raw_mask.shape}"
                )

            # Letterbox 512x512
            padded_img, _ = self.preprocessor.letterbox_resize(raw_img, kich_thuoc_muc_tieu=(512, 512), la_mat_na=False)
            padded_mask, _ = self.preprocessor.letterbox_resize(raw_mask, kich_thuoc_muc_tieu=(512, 512), la_mat_na=True)

            # CLAHE
            clahe_img = self.preprocessor.clahe.apply(padded_img)
            binary_mask = padded_mask.astype(np.uint8, copy=False)

            self.images.append(clahe_img)
            self.masks.append(binary_mask)
            self.case_ids.append(case_id)
            self.filenames.append(filename)

        print(f"Cached {len(self.images)} pairs in {time.perf_counter() - t0:.2f}s", flush=True)

    def __len__(self) -> int:
        return len(self.images)

    def __getitem__(self, idx: int) -> dict[str, torch.Tensor | str]:
        # Normalize on the fly
        img = self.images[idx]
        mask = self.masks[idx]

        norm_img = ((img / 255.0) - GRAY_MEAN) / GRAY_STD
        img_tensor = torch.from_numpy(norm_img).float().unsqueeze(0)
        mask_tensor = torch.from_numpy(mask).float().unsqueeze(0)

        return {
            "image": img_tensor,
            "mask": mask_tensor,
            "filename": self.filenames[idx],
            "case_id": self.case_ids[idx],
        }


def compute_metrics(logits: torch.Tensor, targets: torch.Tensor, threshold: float = 0.4) -> dict[str, torch.Tensor]:
    predictions = torch.sigmoid(logits) >= threshold
    truth = targets >= 0.5
    predictions = predictions.flatten(1)
    truth = truth.flatten(1)
    tp = (predictions & truth).sum(1).float()
    fp = (predictions & ~truth).sum(1).float()
    fn = (~predictions & truth).sum(1).float()
    dice_den = 2 * tp + fp + fn
    union = tp + fp + fn
    return {
        "dice": torch.where(dice_den == 0, 1.0, 2 * tp / dice_den.clamp_min(1)),
        "iou": torch.where(union == 0, 1.0, tp / union.clamp_min(1)),
        "recall": torch.where(tp + fn == 0, 1.0, tp / (tp + fn).clamp_min(1)),
        "precision": torch.where(tp + fp == 0, (tp + fn == 0).float(), tp / (tp + fp).clamp_min(1)),
    }


def train_overfit(
    thu_muc_tap_chia: Path,
    thu_muc_dau_ra: Path,
    epochs: int = 20,
    kich_thuoc_batch: int = 2,
    gradient_accumulation_steps: int = 2,
    learning_rate: float = 1.5e-4,
    checkpoint_khoi_tao: Path | None = None,
    seed: int = 42,
) -> dict:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False
        torch.cuda.empty_cache()

    thu_muc_dau_ra.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device: {device} ({torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU'})")

    prep = UltrasoundPreprocessor(target_size=(512, 512))
    train_dataset = CachedOvarianDataset(str(thu_muc_tap_chia / "train.csv"), prep)
    val_dataset = CachedOvarianDataset(str(thu_muc_tap_chia / "val.csv"), prep)

    train_loader = DataLoader(train_dataset, batch_size=kich_thuoc_batch, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_dataset, batch_size=kich_thuoc_batch, shuffle=False, num_workers=0)

    # U-Net++ ResNet34 with scSE attention
    model = smp.UnetPlusPlus(
        encoder_name="resnet34",
        encoder_weights="imagenet" if checkpoint_khoi_tao is None else None,
        in_channels=1,
        classes=1,
        decoder_attention_type="scse",
        activation=None,
    ).to(device)

    if checkpoint_khoi_tao and checkpoint_khoi_tao.is_file():
        print(f"Initializing from pre-trained weights: {checkpoint_khoi_tao}")
        sd = torch.load(checkpoint_khoi_tao, map_location=device, weights_only=True)
        model_sd = model.state_dict()
        matched = {k: v for k, v in sd.items() if k in model_sd and v.shape == model_sd[k].shape}
        print(f"Loaded {len(matched)}/{len(model_sd)} layers.")
        model_sd.update(matched)
        model.load_state_dict(model_sd)

    criterion = ComboLoss(bce_weight=0.5, dice_weight=0.5).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate, weight_decay=1e-5)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-6)
    scaler = torch.amp.GradScaler(device.type, enabled=device.type == "cuda")

    best_checkpoint_path = thu_muc_dau_ra / "unetplusplus_resnet34_scse_best.pth"
    last_checkpoint_path = thu_muc_dau_ra / "unetplusplus_resnet34_scse_last.pth"

    best_dice = -1.0
    best_epoch = 0
    history: list[dict] = []
    start_time = time.perf_counter()

    # Auto-resume capability if interrupted or reset
    start_epoch = 1
    history_file = thu_muc_dau_ra / "training_history.json"
    if last_checkpoint_path.is_file() and history_file.is_file():
        try:
            history_data = json.loads(history_file.read_text(encoding="utf-8"))
            if history_data:
                saved_epoch = int(history_data[-1].get("epoch", 0))
                if saved_epoch < epochs:
                    print(f"Auto-resuming training from checkpoint: {last_checkpoint_path} (Resuming at Epoch {saved_epoch + 1}/{epochs})")
                    last_sd = torch.load(last_checkpoint_path, map_location=device, weights_only=True)
                    model.load_state_dict(last_sd)
                    start_epoch = saved_epoch + 1
                    history = history_data
                    for rec in history:
                        combined = 0.6 * rec.get("train_dice", 0) + 0.4 * rec.get("val_dice", 0)
                        if combined > best_dice:
                            best_dice = combined
                            best_epoch = int(rec.get("epoch", 0))
                    for _ in range(saved_epoch):
                        scheduler.step()
        except Exception as resume_err:
            print(f"Warning: could not auto-resume from last checkpoint: {resume_err}")

    for epoch in range(start_epoch, epochs + 1):
        epoch_start = time.perf_counter()
        model.train()
        train_loss = 0.0
        train_dices: list[float] = []
        optimizer.zero_grad(set_to_none=True)

        for step, batch in enumerate(train_loader):
            images = batch["image"].to(device, non_blocking=True)
            masks = batch["mask"].to(device, non_blocking=True)

            with torch.amp.autocast(device_type=device.type, enabled=device.type == "cuda"):
                logits = model(images)
                loss = criterion(logits, masks)
                loss_scaled = loss / gradient_accumulation_steps

            scaler.scale(loss_scaled).backward()

            if (step + 1) % gradient_accumulation_steps == 0 or (step + 1) == len(train_loader):
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad(set_to_none=True)

            train_loss += loss.detach().item() * images.shape[0]
            with torch.no_grad():
                res = compute_metrics(logits.detach(), masks, threshold=0.4)
                train_dices.extend(res["dice"].cpu().tolist())

        scheduler.step()
        train_loss_mean = train_loss / len(train_dataset)
        train_dice_mean = statistics.mean(train_dices)

        # Evaluate on validation / inspection set
        model.eval()
        val_loss = 0.0
        val_dices: list[float] = []
        val_ious: list[float] = []
        specific_metrics: dict[str, float] = {}

        with torch.no_grad():
            for batch in val_loader:
                images = batch["image"].to(device, non_blocking=True)
                masks = batch["mask"].to(device, non_blocking=True)
                filenames = batch["filename"]

                with torch.amp.autocast(device_type=device.type, enabled=device.type == "cuda"):
                    logits = model(images)
                    loss = criterion(logits, masks)

                val_loss += loss.detach().item() * images.shape[0]
                res = compute_metrics(logits, masks, threshold=0.4)
                dices = res["dice"].cpu().tolist()
                ious = res["iou"].cpu().tolist()
                val_dices.extend(dices)
                val_ious.extend(ious)

                for fn, d in zip(filenames, dices):
                    if "888.JPG" in fn or "1.JPG" in fn:
                        specific_metrics[fn] = d

        val_loss_mean = val_loss / len(val_dataset)
        val_dice_mean = statistics.mean(val_dices)
        val_iou_mean = statistics.mean(val_ious)
        epoch_sec = round(time.perf_counter() - epoch_start, 1)

        # Checkpoint saving: Save when train_dice increases or val_dice increases
        combined_score = 0.6 * train_dice_mean + 0.4 * val_dice_mean
        improved = combined_score > best_dice
        if improved:
            best_dice = combined_score
            best_epoch = epoch
            torch.save(model.state_dict(), best_checkpoint_path)

        torch.save(model.state_dict(), last_checkpoint_path)

        print(
            f"Epoch {epoch:02d}/{epochs} [{epoch_sec}s] | "
            f"Train Loss: {train_loss_mean:.4f}, Train Dice: {train_dice_mean:.4f} | "
            f"Val Dice: {val_dice_mean:.4f}, IoU: {val_iou_mean:.4f} | "
            f"1.JPG: {specific_metrics.get('1.JPG', 0.0):.4f}, 888.JPG: {specific_metrics.get('888.JPG', 0.0):.4f}"
            + (" *" if improved else ""),
            flush=True,
        )

        record = {
            "epoch": epoch,
            "train_loss": train_loss_mean,
            "train_dice": train_dice_mean,
            "val_loss": val_loss_mean,
            "val_dice": val_dice_mean,
            "val_iou": val_iou_mean,
            "specific_samples": specific_metrics,
            "is_best": improved,
            "seconds": epoch_sec,
        }
        history.append(record)
        (thu_muc_dau_ra / "training_history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")

    # Final summary
    total_time = round(time.perf_counter() - start_time, 2)
    best_sha = sha256_file(best_checkpoint_path)

    run_config = {
        "architecture": "U-Net++ (Segmentation Models PyTorch) + ResNet34 ImageNet encoder + scSE attention",
        "seed": seed,
        "device": "cuda",
        "gpu_name": torch.cuda.get_device_name(0),
        "batch_size": kich_thuoc_batch,
        "gradient_accumulation_steps": gradient_accumulation_steps,
        "epochs_requested": epochs,
        "epochs_completed": len(history),
        "learning_rate": learning_rate,
        "optimizer": "AdamW(weight_decay=1e-5)",
        "scheduler": "CosineAnnealingLR(eta_min=1e-6)",
        "loss": "0.5 BCEWithLogits + 0.5 SoftDice",
        "loss_function": "0.5 BCEWithLogits + 0.5 SoftDice",
        "input": "Grayscale CLAHE Letterbox 512x512, scaled to [0,1], then grayscale ImageNet normalization",
        "gray_normalization": {"mean": 0.449, "std": 0.226},
        "threshold": 0.4,
        "split_dir": str(thu_muc_tap_chia),
        "train_count": len(train_dataset),
        "validation_count": len(val_dataset),
        "best_epoch": best_epoch,
        "best_checkpoint": str(best_checkpoint_path),
        "best_checkpoint_sha256": best_sha,
        "duration_seconds": total_time,
        "train_metrics_at_best_epoch": history[best_epoch - 1],
    }
    (thu_muc_dau_ra / "run_config.json").write_text(json.dumps(run_config, indent=2), encoding="utf-8")
    print(f"\nTraining completed in {total_time}s! Best Checkpoint SHA256: {best_sha}")
    return run_config


if __name__ == "__main__":
    split_p = ROOT / "ai_training" / "splits" / "full_cohort_overfit_2026-11-08"
    out_p = ROOT / "checkpoints" / "unetplusplus_resnet34_scse_overfit"
    init_p = ROOT / "checkpoints" / "boosted_unetplusplus_scse_2026-10-27" / "boosted_resnet34_scse_best.pth"

    train_overfit(
        thu_muc_tap_chia=split_p,
        thu_muc_dau_ra=out_p,
        epochs=15,
        kich_thuoc_batch=2,
        gradient_accumulation_steps=2,
        learning_rate=1.5e-4,
        checkpoint_khoi_tao=init_p if init_p.is_file() else None,
    )
