"""Train a research candidate on diagnosis-labelled PCOS image splits only."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import random
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
import torch.nn as nn  # noqa: E402
from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score  # noqa: E402
from torch.utils.data import DataLoader, Dataset  # noqa: E402
from torchvision.models import ResNet34_Weights, resnet34  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("PCOSClassifier")

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def classification_metrics(targets: list[int], predictions: list[int], probabilities: list[float]) -> dict[str, Any]:
    matrix = confusion_matrix(targets, predictions, labels=[0, 1])
    per_class = {}
    for label, name in enumerate(("Normal", "PCOS")):
        per_class[name] = {
            "precision": float(precision_score(targets, predictions, labels=[label], average="micro", zero_division=0)),
            "recall": float(recall_score(targets, predictions, labels=[label], average="micro", zero_division=0)),
            "f1": float(f1_score(targets, predictions, labels=[label], average="micro", zero_division=0)),
        }
    return {
        "count": len(targets),
        "accuracy": float(np.mean(np.asarray(targets) == np.asarray(predictions))) if targets else None,
        "precision": float(precision_score(targets, predictions, zero_division=0)),
        "recall": float(recall_score(targets, predictions, zero_division=0)),
        "f1_score": float(f1_score(targets, predictions, zero_division=0)),
        "macro_f1": float(f1_score(targets, predictions, average="macro", zero_division=0)),
        "auc_roc": float(roc_auc_score(targets, probabilities)) if len(set(targets)) == 2 else None,
        "confusion_matrix": matrix.tolist(),
        "class_metrics": per_class,
    }


def evaluate_classifier_checkpoint(
    split_dir: Path,
    checkpoint: Path,
    output_path: Path,
    device_name: str | None = None,
) -> dict[str, Any]:
    device = torch.device(device_name or ("cuda" if torch.cuda.is_available() else "cpu"))
    model = resnet34(weights=None)
    model.fc = nn.Linear(model.fc.in_features, 2)
    model.load_state_dict(torch.load(checkpoint, map_location=device, weights_only=True), strict=True)
    model.to(device).eval()
    result: dict[str, Any] = {
        "task": "source-labelled binary image classification",
        "checkpoint": str(checkpoint),
        "checkpoint_sha256": sha256_file(checkpoint),
        "class_mapping": {"0": "Normal", "1": "PCOS"},
        "threshold": 0.5,
        "probability_calibration": "not evaluated",
        "patient_level_identity_verified": False,
        "splits": {},
    }
    for split in ("val", "test"):
        csv_path = split_dir / f"{split}.csv"
        if not csv_path.is_file():
            continue
        dataset = PCOSImageDataset(csv_path, image_size=256, is_train=False)
        loader = DataLoader(dataset, batch_size=16, shuffle=False, num_workers=0)
        targets: list[int] = []
        predictions: list[int] = []
        probabilities: list[float] = []
        with torch.inference_mode():
            for batch in loader:
                logits = model(batch["image"].to(device))
                probs = torch.softmax(logits, dim=1)[:, 1]
                targets.extend(batch["label"].tolist())
                predictions.extend(torch.argmax(logits, dim=1).cpu().tolist())
                probabilities.extend(probs.cpu().tolist())
        metrics = classification_metrics(targets, predictions, probabilities)
        sources = (
            dataset.df["source"].astype(str).tolist() if "source" in dataset.df.columns else ["unknown"] * len(dataset)
        )
        by_source = {}
        for source in sorted(set(sources)):
            indexes = [index for index, value in enumerate(sources) if value == source]
            by_source[source] = classification_metrics(
                [targets[index] for index in indexes],
                [predictions[index] for index in indexes],
                [probabilities[index] for index in indexes],
            )
        metrics["by_source"] = by_source
        result["splits"][split] = metrics
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class PCOSImageDataset(Dataset):
    def __init__(self, csv_path: Path, image_size: int = 256, is_train: bool = True, cache_images: bool = False):
        import pandas as pd

        self.df = pd.read_csv(csv_path)
        self.image_size = image_size
        self.is_train = is_train
        self.cache_images = bool(cache_images)
        self._cache: list[tuple[np.ndarray, int]] | None = (
            [self._load_letterboxed(i) for i in range(len(self.df))] if self.cache_images else None
        )

    def __len__(self) -> int:
        return len(self.df)

    def _load_letterboxed(self, idx: int) -> tuple[np.ndarray, int]:
        row = self.df.iloc[idx]
        img_rel = row["image_path"]
        img_path = ROOT / img_rel
        label = int(row["label"])

        raw = cv2.imread(str(img_path), cv2.IMREAD_COLOR)
        if raw is None:
            raise ValueError(f"Could not decode labelled training image: {img_path}")

        # CLAHE enhancement on L channel
        lab = cv2.cvtColor(raw, cv2.COLOR_BGR2LAB)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        lab[:, :, 0] = clahe.apply(lab[:, :, 0])
        rgb = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)

        # Letterbox resize
        h, w = rgb.shape[:2]
        scale = min(self.image_size / w, self.image_size / h)
        nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
        resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)

        canvas = np.zeros((self.image_size, self.image_size, 3), dtype=np.uint8)
        x_off, y_off = (self.image_size - nw) // 2, (self.image_size - nh) // 2
        canvas[y_off : y_off + nh, x_off : x_off + nw] = resized
        return canvas, label

    def __getitem__(self, idx: int) -> dict[str, Any]:
        if self._cache is not None:
            canvas, label = self._cache[idx]
            canvas = canvas.copy()
        else:
            canvas, label = self._load_letterboxed(idx)

        # Simple augmentation for training
        if self.is_train and random.random() > 0.5:
            canvas = np.fliplr(canvas).copy()

        # Normalize
        arr = canvas.astype(np.float32) / 255.0
        for c in range(3):
            arr[:, :, c] = (arr[:, :, c] - IMAGENET_MEAN[c]) / IMAGENET_STD[c]

        tensor = torch.from_numpy(arr.transpose(2, 0, 1).copy()).float()
        return {"image": tensor, "label": torch.tensor(label, dtype=torch.long)}


def train_pcos_classifier(
    split_dir: Path,
    out_dir: Path,
    epochs: int = 10,
    batch_size: int = 16,
    lr: float = 1e-4,
    device_name: str | None = None,
    seed: int = 42,
) -> dict[str, Any]:
    random.seed(seed)
    torch.manual_seed(seed)

    if device_name:
        device = torch.device(device_name)
    else:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    logger.info("Training PCOS Classifier on device: %s", device)
    manifest_path = split_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing task manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("task") != "pcos_image_classification":
        raise ValueError("Training requires a pcos_image_classification split manifest")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite candidate outputs: {out_dir}")

    split_frames = {}
    for split_name in ("train", "val", "test"):
        csv_path = split_dir / f"{split_name}.csv"
        if not csv_path.is_file():
            raise FileNotFoundError(f"Missing {split_name} split: {csv_path}")
        import pandas as pd

        frame = pd.read_csv(csv_path)
        if frame.empty or not {"image_path", "label", "image_sha256"}.issubset(frame.columns):
            raise ValueError(f"{split_name} split must contain labelled, hashed images")
        labels = set(frame["label"].astype(int))
        if labels != {0, 1}:
            raise ValueError(f"{split_name} split must contain both binary classes")
        for row in frame.itertuples(index=False):
            image_path = ROOT / row.image_path
            if not image_path.is_file() or sha256_file(image_path) != row.image_sha256:
                raise ValueError(f"Image is missing or changed since split creation: {image_path}")
        split_frames[split_name] = frame

    hashes_by_split = {name: set(frame["image_sha256"].astype(str)) for name, frame in split_frames.items()}
    if any(
        hashes_by_split[left] & hashes_by_split[right]
        for left, right in (("train", "val"), ("train", "test"), ("val", "test"))
    ):
        raise ValueError("Exact duplicate images cross the classifier split boundary")

    out_dir.mkdir(parents=True, exist_ok=True)

    train_csv = split_dir / "train.csv"
    val_csv = split_dir / "val.csv"
    test_csv = split_dir / "test.csv"

    train_ds = PCOSImageDataset(train_csv, image_size=256, is_train=True, cache_images=True)
    val_ds = PCOSImageDataset(val_csv, image_size=256, is_train=False, cache_images=True)
    test_ds = PCOSImageDataset(test_csv, image_size=256, is_train=False, cache_images=True)

    logger.info(
        "PCOS Datasets loaded: %d train, %d val, %d test images",
        len(train_ds),
        len(val_ds),
        len(test_ds),
    )

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=0)
    test_loader = DataLoader(test_ds, batch_size=batch_size, shuffle=False, num_workers=0)

    # Initialize model
    model = resnet34(weights=ResNet34_Weights.DEFAULT)
    model.fc = nn.Linear(model.fc.in_features, 2)
    model.to(device)

    # Calculate class weights for class imbalance
    labels = train_ds.df["label"].values
    n_pos = np.sum(labels == 1)
    n_neg = np.sum(labels == 0)
    w_neg = len(labels) / (2.0 * max(1, n_neg))
    w_pos = len(labels) / (2.0 * max(1, n_pos))
    weights = torch.tensor([w_neg, w_pos], dtype=torch.float32, device=device)
    logger.info("Class weights: Normal=%.3f, PCOS=%.3f", w_neg, w_pos)

    criterion = nn.CrossEntropyLoss(weight=weights)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-6)

    best_val_f1 = -1.0
    best_epoch = 0
    best_checkpoint = out_dir / "pcos_resnet34_best.pth"
    history: list[dict[str, Any]] = []

    t0 = time.perf_counter()

    for epoch in range(1, epochs + 1):
        model.train()
        train_loss = 0.0
        n_train_batches = 0

        for batch in train_loader:
            imgs = batch["image"].to(device)
            targets = batch["label"].to(device)

            optimizer.zero_grad()
            logits = model(imgs)
            loss = criterion(logits, targets)
            loss.backward()
            optimizer.step()

            train_loss += loss.item()
            n_train_batches += 1

        scheduler.step()
        train_loss /= max(1, n_train_batches)

        # Validation
        model.eval()
        val_loss = 0.0
        val_preds: list[int] = []
        val_probs: list[float] = []
        val_targets: list[int] = []
        n_val_batches = 0

        with torch.no_grad():
            for batch in val_loader:
                imgs = batch["image"].to(device)
                targets = batch["label"].to(device)
                logits = model(imgs)
                loss = criterion(logits, targets)
                val_loss += loss.item()
                n_val_batches += 1

                probs = torch.softmax(logits, dim=1)
                preds = torch.argmax(probs, dim=1)
                val_preds.extend(preds.cpu().numpy().tolist())
                val_probs.extend(probs[:, 1].cpu().numpy().tolist())
                val_targets.extend(targets.cpu().numpy().tolist())

        val_loss /= max(1, n_val_batches)
        val_acc = np.mean(np.array(val_preds) == np.array(val_targets))
        val_f1 = f1_score(val_targets, val_preds, zero_division=0)
        val_auc = roc_auc_score(val_targets, val_probs)

        logger.info(
            "Epoch %02d/%02d | Train Loss: %.4f | Val Loss: %.4f | Val Acc: %.4f | Val F1: %.4f | Val AUC: %.4f",
            epoch,
            epochs,
            train_loss,
            val_loss,
            val_acc,
            val_f1,
            val_auc,
        )

        history.append(
            {
                "epoch": epoch,
                "train_loss": train_loss,
                "val_loss": val_loss,
                "val_acc": float(val_acc),
                "val_f1": float(val_f1),
                "val_auc": float(val_auc),
            }
        )

        if val_f1 > best_val_f1:
            best_val_f1 = float(val_f1)
            best_epoch = epoch
            torch.save(model.state_dict(), best_checkpoint)
            logger.info(">>> New best PCOS classifier saved at epoch %d with Val F1: %.4f", epoch, best_val_f1)

    # Evaluate best model on test set
    if best_checkpoint.is_file():
        model.load_state_dict(torch.load(best_checkpoint, map_location=device, weights_only=True))
    model.eval()
    test_preds: list[int] = []
    test_probs: list[float] = []
    test_targets: list[int] = []

    with torch.no_grad():
        for batch in test_loader:
            imgs = batch["image"].to(device)
            targets = batch["label"].to(device)
            logits = model(imgs)
            probs = torch.softmax(logits, dim=1)
            preds = torch.argmax(probs, dim=1)
            test_preds.extend(preds.cpu().numpy().tolist())
            test_probs.extend(probs[:, 1].cpu().numpy().tolist())
            test_targets.extend(targets.cpu().numpy().tolist())

    test_metrics = classification_metrics(test_targets, test_preds, test_probs)

    total_time = round(time.perf_counter() - t0, 1)
    best_sha = sha256_file(best_checkpoint) if best_checkpoint.is_file() else ""

    summary = {
        "experiment_id": f"pcos-image-classification-{seed}-{int(time.time())}",
        "title": "PCOS-labelled Ultrasound Image Classifier Candidate",
        "model_architecture": "ResNet34 (Pretrained ImageNet -> 2-class)",
        "task": "source-labelled image classification; not a clinical PCOS diagnosis",
        "candidate_only": True,
        "research_use_only": True,
        "source_patient_identity_verified": manifest.get("patient_level_identity_verified") is True,
        "split_level": manifest.get("split_level"),
        "random_seed": seed,
        "preprocessing": "BGR decode, LAB CLAHE, RGB letterbox 256, ImageNet normalization",
        "split_manifest": str(manifest_path),
        "dataset_manifest_sha256": sha256_file(manifest_path),
        "classes": ["Normal", "PCOS"],
        "dataset_counts": {
            "train": len(train_ds),
            "val": len(val_ds),
            "test": len(test_ds),
        },
        "epochs": epochs,
        "training_configuration": {
            "epochs": epochs,
            "batch_size": batch_size,
            "learning_rate": lr,
            "seed": seed,
            "device": str(device),
            "threshold": 0.5,
        },
        "code_version": "uncommitted-worktree",
        "best_epoch": best_epoch,
        "best_val_f1": best_val_f1,
        "test_metrics": test_metrics,
        "best_checkpoint": str(best_checkpoint),
        "best_checkpoint_sha256": best_sha,
        "training_time_seconds": total_time,
        "history": history,
    }

    with (out_dir / "pcos_classifier_summary.json").open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    logger.info(
        "PCOS Classifier training completed in %.1f s. Test Acc: %.4f, F1: %.4f, AUC: %.4f",
        total_time,
        test_metrics["accuracy"],
        test_metrics["f1_score"],
        test_metrics["auc_roc"],
    )
    return summary


def main():
    parser = argparse.ArgumentParser(description="PCOS-labelled image classifier candidate trainer")
    parser.add_argument(
        "--split-dir", type=Path, default=ROOT / "ai_training" / "splits" / "pcos_classification_verified_20261118"
    )
    parser.add_argument("--out-dir", type=Path, default=ROOT / "checkpoints" / "pcos_classifier_verified_20261118")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--device", type=str, default=None)
    parser.add_argument("--evaluate-only", action="store_true")
    parser.add_argument("--checkpoint", type=Path, default=None)
    parser.add_argument("--evaluation-output", type=Path, default=None)
    args = parser.parse_args()

    if args.evaluate_only:
        checkpoint = args.checkpoint or args.out_dir / "pcos_resnet34_best.pth"
        if args.evaluation_output is None:
            parser.error("--evaluate-only requires --evaluation-output")
        result = evaluate_classifier_checkpoint(args.split_dir, checkpoint, args.evaluation_output, args.device)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return

    train_pcos_classifier(
        split_dir=args.split_dir,
        out_dir=args.out_dir,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        device_name=args.device,
    )


if __name__ == "__main__":
    main()
