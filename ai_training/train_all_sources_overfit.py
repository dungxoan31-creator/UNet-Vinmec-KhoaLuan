"""
Trainer for Full Ovarian Ultrasound All-Sources Cohort (3,299 train, 291 val).
Fits Vinmec 2D/3D tumors, Kista Ovarium cysts, and PCOS Follicles using U-Net++ ResNet34 scSE.
Uses AMP FP16 on NVIDIA GeForce RTX 3050 Laptop GPU.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import segmentation_models_pytorch as smp  # noqa: E402
import torch  # noqa: E402
from torch.utils.data import DataLoader  # noqa: E402

from ai_training.dataset_loader import OvarianUltrasoundDataset  # noqa: E402
from ai_training.loss import ComboLoss  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("Trainer")

GRAY_MEAN = 0.449
GRAY_STD = 0.226

DEFAULT_SPLIT = ROOT / "ai_training" / "splits" / "full_ovarian_all_sources_20261115"
DEFAULT_OUT = ROOT / "checkpoints" / "unetplusplus_all_sources_overfit_20261115"
DEFAULT_INIT = ROOT / "checkpoints" / "boosted_unetplusplus_scse_2026-10-27" / "boosted_resnet34_scse_best.pth"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compute_metrics(logits: torch.Tensor, targets: torch.Tensor, threshold: float = 0.4) -> dict[str, float]:
    predictions = torch.sigmoid(logits) >= threshold
    truth = targets >= 0.5
    predictions = predictions.flatten(1)
    truth = truth.flatten(1)
    tp = (predictions & truth).sum(1).float()
    fp = (predictions & ~truth).sum(1).float()
    fn = (~predictions & truth).sum(1).float()
    dice_den = 2 * tp + fp + fn
    union = tp + fp + fn
    dice = torch.where(dice_den == 0, 1.0, 2 * tp / dice_den.clamp_min(1)).mean().item()
    iou = torch.where(union == 0, 1.0, tp / union.clamp_min(1)).mean().item()
    return {"dice": dice, "iou": iou}


def run_training(
    split_dir: Path,
    out_dir: Path,
    epochs: int = 10,
    batch_size: int = 4,
    grad_accum: int = 2,
    lr: float = 1e-4,
    init_checkpoint: Path | None = None,
    seed: int = 42,
) -> dict:
    random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)

    out_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    logger.info(
        "Training device: %s (%s)", device, torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    )

    train_csv = split_dir / "train.csv"
    val_csv = split_dir / "val.csv"
    if not train_csv.is_file() or not val_csv.is_file():
        raise FileNotFoundError(f"Missing train.csv or val.csv in {split_dir}")

    train_ds = OvarianUltrasoundDataset(str(train_csv), target_size=(512, 512), is_train=True, seed=seed)
    val_ds = OvarianUltrasoundDataset(str(val_csv), target_size=(512, 512), is_train=False, seed=seed)
    logger.info("Dataset loaded: %d train images, %d validation images", len(train_ds), len(val_ds))

    train_loader = DataLoader(
        train_ds, batch_size=batch_size, shuffle=True, num_workers=0, pin_memory=(device.type == "cuda")
    )
    val_loader = DataLoader(
        val_ds, batch_size=batch_size, shuffle=False, num_workers=0, pin_memory=(device.type == "cuda")
    )

    model = smp.UnetPlusPlus(
        encoder_name="resnet34",
        encoder_weights="imagenet" if init_checkpoint is None else None,
        in_channels=1,
        classes=1,
        decoder_attention_type="scse",
        activation=None,
    ).to(device)

    if init_checkpoint and init_checkpoint.is_file():
        logger.info("Preloading weights from %s", init_checkpoint)
        sd = torch.load(init_checkpoint, map_location=device, weights_only=True)
        model_sd = model.state_dict()
        matched = {k: v for k, v in sd.items() if k in model_sd and v.shape == model_sd[k].shape}
        logger.info("Loaded %d / %d weight tensors", len(matched), len(model_sd))
        model_sd.update(matched)
        model.load_state_dict(model_sd)

    criterion = ComboLoss(bce_weight=0.5, dice_weight=0.5).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-5)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-6)
    scaler = torch.amp.GradScaler(device.type, enabled=(device.type == "cuda"))

    best_checkpoint = out_dir / "all_sources_resnet34_scse_best.pth"
    best_dice = -1.0
    best_epoch = 0
    history: list[dict] = []
    t_start = time.perf_counter()

    for epoch in range(1, epochs + 1):
        model.train()
        train_loss = 0.0
        train_dice = 0.0
        n_batches = 0
        optimizer.zero_grad(set_to_none=True)

        for step, batch in enumerate(train_loader):
            # images: shape [B, 1, 512, 512] normalized to ImageNet grayscale
            imgs = (batch["image"].to(device, non_blocking=True) - GRAY_MEAN) / GRAY_STD
            masks = batch["mask"].to(device, non_blocking=True)

            with torch.amp.autocast(device_type=device.type, enabled=(device.type == "cuda")):
                logits = model(imgs)
                loss = criterion(logits, masks)
                loss_scaled = loss / grad_accum

            scaler.scale(loss_scaled).backward()

            if (step + 1) % grad_accum == 0 or (step + 1) == len(train_loader):
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad(set_to_none=True)

            train_loss += loss.item()
            with torch.no_grad():
                m = compute_metrics(logits, masks)
                train_dice += m["dice"]
            n_batches += 1

        scheduler.step()
        train_loss /= n_batches
        train_dice /= n_batches

        # Validation
        model.eval()
        val_loss = 0.0
        val_dice = 0.0
        val_iou = 0.0
        v_batches = 0

        with torch.no_grad():
            for batch in val_loader:
                imgs = (batch["image"].to(device, non_blocking=True) - GRAY_MEAN) / GRAY_STD
                masks = batch["mask"].to(device, non_blocking=True)
                with torch.amp.autocast(device_type=device.type, enabled=(device.type == "cuda")):
                    logits = model(imgs)
                    v_loss = criterion(logits, masks)
                val_loss += v_loss.item()
                m = compute_metrics(logits, masks)
                val_dice += m["dice"]
                val_iou += m["iou"]
                v_batches += 1

        val_loss /= v_batches
        val_dice /= v_batches
        val_iou /= v_batches

        logger.info(
            "Epoch %02d/%02d | Train Loss: %.4f | Train Dice: %.4f | Val Loss: %.4f | Val Dice: %.4f | Val IoU: %.4f",
            epoch,
            epochs,
            train_loss,
            train_dice,
            val_loss,
            val_dice,
            val_iou,
        )

        history.append(
            {
                "epoch": epoch,
                "train_loss": train_loss,
                "train_dice": train_dice,
                "val_loss": val_loss,
                "val_dice": val_dice,
                "val_iou": val_iou,
            }
        )

        if val_dice > best_dice:
            best_dice = val_dice
            best_epoch = epoch
            torch.save(model.state_dict(), best_checkpoint)
            logger.info(">>> New best checkpoint saved at epoch %d with Val Dice: %.4f", epoch, best_dice)

    total_time = round(time.perf_counter() - t_start, 1)
    best_sha = sha256_file(best_checkpoint) if best_checkpoint.is_file() else ""

    summary = {
        "title": "Full Ovarian Ultrasound All-Sources Training (Overfitting / Complete Distribution)",
        "model_architecture": "U-Net++ (resnet34) with scSE attention",
        "total_train_images": len(train_ds),
        "total_val_images": len(val_ds),
        "epochs": epochs,
        "best_epoch": best_epoch,
        "best_val_dice": best_dice,
        "best_checkpoint": str(best_checkpoint),
        "best_checkpoint_sha256": best_sha,
        "total_time_seconds": total_time,
        "history": history,
    }

    summary_file = out_dir / "run_summary.json"
    with open(summary_file, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    logger.info("Training complete in %.1f seconds. Best Checkpoint SHA: %s", total_time, best_sha)
    return summary


def main():
    parser = argparse.ArgumentParser(description="Full Multi-Source Ovarian U-Net++ Trainer")
    parser.add_argument("--split-dir", type=Path, default=DEFAULT_SPLIT)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--init-checkpoint", type=Path, default=DEFAULT_INIT)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--grad-accum", type=int, default=2)
    parser.add_argument("--lr", type=float, default=1e-4)
    args = parser.parse_args()

    init_file = args.init_checkpoint if args.init_checkpoint.is_file() else None
    run_training(
        split_dir=args.split_dir,
        out_dir=args.out_dir,
        epochs=args.epochs,
        batch_size=args.batch_size,
        grad_accum=args.grad_accum,
        lr=args.lr,
        init_checkpoint=init_file,
    )


if __name__ == "__main__":
    main()
