"""
Trainer for Model A: Ovarian Follicle Specialist (U-Net++ ResNet34 scSE).
Trained strictly on high-resolution follicle annotations from dataset/processed_pcos_follicles.
Fine-tuned from all_sources_resnet34_scse_best.pth with AMP FP16 on NVIDIA GeForce RTX 3050 Laptop GPU.
Zero external heavy dependencies (no albumentations / stringzilla).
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

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import segmentation_models_pytorch as smp  # noqa: E402
import torch  # noqa: E402
from torch.utils.data import DataLoader, Dataset  # noqa: E402

from ai_training.loss import ComboLoss  # noqa: E402
from backend.services.preprocessor import UltrasoundPreprocessor  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ModelA-Follicles")

GRAY_MEAN = 0.449
GRAY_STD = 0.226

DEFAULT_SPLIT = ROOT / "dataset" / "processed_pcos_follicles" / "splits"
DEFAULT_OUT = ROOT / "checkpoints" / "model_a_follicles_20261116"
DEFAULT_INIT = ROOT / "checkpoints" / "unetplusplus_all_sources_overfit_20261115" / "all_sources_resnet34_scse_best.pth"


class FollicleUltrasoundDataset(Dataset):
    """Clean, high-performance dataset for follicle segmentation with zero DLL dependencies."""

    def __init__(self, csv_file: str | Path, is_train: bool = False, seed: int = 42, cache_images: bool = False) -> None:
        self.df = pd.read_csv(csv_file)
        self.is_train = is_train
        self.preprocessor = UltrasoundPreprocessor(target_size=(512, 512))
        self.rng = random.Random(seed)
        self.cache_images = bool(cache_images)
        self._cache: list[tuple[np.ndarray, np.ndarray]] | None = (
            [self._load_pair(i) for i in range(len(self.df))] if self.cache_images else None
        )

    def __len__(self) -> int:
        return len(self.df)

    def _load_pair(self, idx: int) -> tuple[np.ndarray, np.ndarray]:
        row = self.df.iloc[idx]
        img_p = Path(ROOT) / str(row["image_path"]).replace("\\", "/")
        mask_p = Path(ROOT) / str(row["mask_path"]).replace("\\", "/")

        raw_img = cv2.imread(str(img_p), cv2.IMREAD_GRAYSCALE)
        if raw_img is None:
            raise FileNotFoundError(f"Cannot read image: {img_p}")
        raw_mask = cv2.imread(str(mask_p), cv2.IMREAD_GRAYSCALE)
        if raw_mask is None:
            raise FileNotFoundError(f"Cannot read mask: {mask_p}")

        pad_img, _ = self.preprocessor.letterbox_resize(raw_img)
        pad_mask, _ = self.preprocessor.letterbox_resize(raw_mask, la_mat_na=True)

        # Contrast limited adaptive histogram equalization (CLAHE) on ultrasound image
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        norm_img = clahe.apply(pad_img)
        return norm_img, pad_mask

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor]:
        if self._cache is not None:
            norm_img, pad_mask = self._cache[idx]
            norm_img = norm_img.copy()
            pad_mask = pad_mask.copy()
        else:
            norm_img, pad_mask = self._load_pair(idx)

        # Data augmentation for training: random horizontal flip
        if self.is_train and self.rng.random() < 0.5:
            norm_img = np.ascontiguousarray(norm_img[:, ::-1])
            pad_mask = np.ascontiguousarray(pad_mask[:, ::-1])

        # Normalization matching serving pipeline
        img_tensor = (norm_img.astype(np.float32) / 255.0 - GRAY_MEAN) / GRAY_STD
        mask_tensor = (pad_mask > 0).astype(np.float32)

        return (
            torch.from_numpy(img_tensor).unsqueeze(0).float(),
            torch.from_numpy(mask_tensor).unsqueeze(0).float(),
        )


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
    precision = torch.where(tp + fp == 0, 1.0, tp / (tp + fp).clamp_min(1)).mean().item()
    recall = torch.where(tp + fn == 0, 1.0, tp / (tp + fn).clamp_min(1)).mean().item()
    return {"dice": dice, "iou": iou, "precision": precision, "recall": recall}


def _evaluate(
    model: torch.nn.Module, loader: DataLoader, device: torch.device, threshold: float = 0.4
) -> dict[str, float]:
    model.eval()
    metric_sums = {"dice": 0.0, "iou": 0.0, "precision": 0.0, "recall": 0.0}
    count = 0
    with torch.inference_mode():
        for images, targets in loader:
            images = images.to(device, non_blocking=True)
            targets = targets.to(device, non_blocking=True)
            with torch.amp.autocast("cuda", enabled=(device.type == "cuda")):
                logits = model(images)
            metrics = compute_metrics(logits, targets, threshold=threshold)
            for key in metric_sums:
                metric_sums[key] += metrics[key] * images.shape[0]
            count += images.shape[0]
    return {key: value / max(1, count) for key, value in metric_sums.items()}


def evaluate_checkpoint(
    split_dir: Path,
    checkpoint: Path,
    output_path: Path,
    task_name: str,
    threshold: float = 0.4,
) -> dict:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = smp.UnetPlusPlus(
        encoder_name="resnet34",
        encoder_weights=None,
        in_channels=1,
        classes=1,
        activation=None,
        decoder_attention_type="scse",
    ).to(device)
    model.load_state_dict(torch.load(checkpoint, map_location=device, weights_only=True), strict=True)
    results = {
        "task": task_name,
        "checkpoint": str(checkpoint),
        "checkpoint_sha256": sha256_file(checkpoint),
        "threshold": threshold,
        "source_patient_identity_verified": False,
        "split_level": "source-provided image split; patient identity unavailable",
        "splits": {},
    }
    for split in ("val", "test"):
        csv_path = split_dir / f"{split}.csv"
        if not csv_path.is_file():
            continue
        dataset = FollicleUltrasoundDataset(csv_path, is_train=False)
        if not dataset:
            continue
        loader = DataLoader(dataset, batch_size=4, shuffle=False, num_workers=0)
        results["splits"][split] = {"count": len(dataset), **_evaluate(model, loader, device, threshold)}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return results


def run_training(
    split_dir: Path,
    out_dir: Path,
    epochs: int = 15,
    batch_size: int = 4,
    grad_accum: int = 2,
    lr: float = 1e-4,
    init_checkpoint: Path | None = None,
    seed: int = 42,
    task_name: str = "follicle_semantic_segmentation",
) -> dict:
    random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)

    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite model candidate outputs: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    logger.info(
        "Training device: %s (%s)", device, torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    )

    train_csv = split_dir / "train.csv"
    val_csv = split_dir / "val.csv"
    if not train_csv.is_file() or not val_csv.is_file():
        raise FileNotFoundError(f"Missing train.csv or val.csv in {split_dir}")

    train_ds = FollicleUltrasoundDataset(train_csv, is_train=True, seed=seed, cache_images=True)
    val_ds = FollicleUltrasoundDataset(val_csv, is_train=False, seed=seed, cache_images=True)
    test_csv = split_dir / "test.csv"
    test_ds = FollicleUltrasoundDataset(test_csv, is_train=False, seed=seed, cache_images=True) if test_csv.is_file() else None
    logger.info("%s dataset loaded: %d train images, %d validation images", task_name, len(train_ds), len(val_ds))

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
        activation=None,
        decoder_attention_type="scse",
    ).to(device)

    if init_checkpoint and init_checkpoint.is_file():
        logger.info("Initializing weights from %s", init_checkpoint)
        state = torch.load(init_checkpoint, map_location=device, weights_only=True)
        if isinstance(state, dict) and "state_dict" in state:
            state = state["state_dict"]
        cleaned_state = {k.replace("module.", "").replace("model.", ""): v for k, v in state.items()}
        missing, unexpected = model.load_state_dict(cleaned_state, strict=False)
        logger.info("Weights loaded. Missing keys: %d, Unexpected keys: %d", len(missing), len(unexpected))

    criterion = ComboLoss(bce_weight=0.5, dice_weight=0.5)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-6)
    scaler = torch.amp.GradScaler("cuda", enabled=(device.type == "cuda"))

    best_val_dice = -1.0
    best_epoch = 0
    history = []
    total_start = time.perf_counter()

    for epoch in range(1, epochs + 1):
        epoch_start = time.perf_counter()
        model.train()
        train_loss = 0.0
        train_batches = 0
        optimizer.zero_grad(set_to_none=True)

        for step, (images, targets) in enumerate(train_loader):
            images = images.to(device, non_blocking=True)
            targets = targets.to(device, non_blocking=True)

            with torch.amp.autocast("cuda", enabled=(device.type == "cuda")):
                logits = model(images)
                loss = criterion(logits, targets)
                loss = loss / grad_accum

            scaler.scale(loss).backward()
            train_loss += loss.item() * grad_accum
            train_batches += 1

            if (step + 1) % grad_accum == 0 or (step + 1) == len(train_loader):
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad(set_to_none=True)

        scheduler.step()
        train_loss /= max(1, train_batches)

        # Validation
        model.eval()
        val_loss = 0.0
        val_batches = 0
        val_dice_acc = 0.0
        val_iou_acc = 0.0

        with torch.no_grad():
            for images, targets in val_loader:
                images = images.to(device, non_blocking=True)
                targets = targets.to(device, non_blocking=True)

                with torch.amp.autocast("cuda", enabled=(device.type == "cuda")):
                    logits = model(images)
                    loss = criterion(logits, targets)

                val_loss += loss.item()
                val_batches += 1
                metrics = compute_metrics(logits, targets, threshold=0.4)
                val_dice_acc += metrics["dice"] * images.shape[0]
                val_iou_acc += metrics["iou"] * images.shape[0]

        val_loss /= max(1, val_batches)
        val_dice = val_dice_acc / max(1, len(val_ds))
        val_iou = val_iou_acc / max(1, len(val_ds))
        epoch_sec = time.perf_counter() - epoch_start

        logger.info(
            "Epoch %02d/%02d (%.1fs) | Train Loss: %.4f | Val Loss: %.4f | Val Dice: %.4f (IoU: %.4f)",
            epoch,
            epochs,
            epoch_sec,
            train_loss,
            val_loss,
            val_dice,
            val_iou,
        )

        record = {
            "epoch": epoch,
            "train_loss": round(train_loss, 5),
            "val_loss": round(val_loss, 5),
            "val_dice": round(val_dice, 5),
            "val_iou": round(val_iou, 5),
            "duration_sec": round(epoch_sec, 2),
        }
        history.append(record)

        if val_dice > best_val_dice:
            best_val_dice = val_dice
            best_epoch = epoch
            best_ckpt = out_dir / f"{task_name}_unetplusplus_resnet34_best.pth"
            torch.save(model.state_dict(), best_ckpt)
            logger.info(">>> New best Val Dice: %.4f at epoch %02d saved to %s", val_dice, epoch, best_ckpt.name)

    total_sec = time.perf_counter() - total_start
    best_ckpt = out_dir / f"{task_name}_unetplusplus_resnet34_best.pth"
    best_sha = sha256_file(best_ckpt) if best_ckpt.is_file() else None
    test_metrics = None
    if test_ds is not None and len(test_ds):
        test_loader = DataLoader(
            test_ds,
            batch_size=batch_size,
            shuffle=False,
            num_workers=0,
            pin_memory=(device.type == "cuda"),
        )
        model.load_state_dict(torch.load(best_ckpt, map_location=device, weights_only=True), strict=True)
        test_metrics = _evaluate(model, test_loader, device, threshold=0.4)

    summary = {
        "model_architecture": "U-Net++ ResNet34 scSE",
        "task": task_name,
        "loss": "0.5 BCEWithLogits + 0.5 SoftDice",
        "candidate_only": True,
        "source_patient_identity_verified": False,
        "split_level": "source-provided image split; patient identity unavailable",
        "cohort": str(split_dir),
        "label_provenance_manifest": str(split_dir / "manifest.json")
        if (split_dir / "manifest.json").is_file()
        else None,
        "train_samples": len(train_ds),
        "val_samples": len(val_ds),
        "test_samples": len(test_ds) if test_ds is not None else None,
        "initialization": str(init_checkpoint) if init_checkpoint is not None else "ImageNet-pretrained encoder",
        "preprocessing": "grayscale decode, letterbox 512, CLAHE, grayscale normalization mean=0.449 std=0.226",
        "training_configuration": {
            "epochs": epochs,
            "batch_size": batch_size,
            "gradient_accumulation": grad_accum,
            "learning_rate": lr,
            "seed": seed,
            "device": str(device),
            "validation_threshold": 0.4,
        },
        "code_version": "uncommitted-worktree",
        "epochs": epochs,
        "best_epoch": best_epoch,
        "best_val_dice": round(best_val_dice, 5),
        "test_metrics": test_metrics,
        "total_training_sec": round(total_sec, 2),
        "best_checkpoint": str(best_ckpt),
        "checkpoint_sha256": best_sha,
        "history": history,
    }

    summary_path = out_dir / "training_summary.json"
    with summary_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    logger.info("Training complete in %.1f minutes. Summary written to %s", total_sec / 60.0, summary_path)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Train Model A: Ovarian Follicle Specialist")
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--init-checkpoint", type=str, default=str(DEFAULT_INIT))
    parser.add_argument("--split-dir", type=str, default=str(DEFAULT_SPLIT))
    parser.add_argument("--out-dir", type=str, default=str(DEFAULT_OUT))
    parser.add_argument("--evaluate-only", action="store_true")
    parser.add_argument("--checkpoint", type=str, default=None)
    parser.add_argument("--evaluation-output", type=str, default=None)
    parser.add_argument("--task-name", type=str, default="follicle_semantic_segmentation")
    args = parser.parse_args()

    if args.evaluate_only:
        if not args.checkpoint or not args.evaluation_output:
            parser.error("--evaluate-only requires --checkpoint and --evaluation-output")
        result = evaluate_checkpoint(
            Path(args.split_dir), Path(args.checkpoint), Path(args.evaluation_output), args.task_name
        )
        print(json.dumps(result, indent=2))
        return

    init_ckpt = Path(args.init_checkpoint) if args.init_checkpoint else None
    run_training(
        split_dir=Path(args.split_dir),
        out_dir=Path(args.out_dir),
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        init_checkpoint=init_ckpt,
        task_name=args.task_name,
    )


if __name__ == "__main__":
    main()
