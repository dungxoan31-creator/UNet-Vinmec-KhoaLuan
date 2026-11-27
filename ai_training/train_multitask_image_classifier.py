"""Train separate binary heads with masked losses on shared image features."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import random
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import confusion_matrix, f1_score, roc_auc_score
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision.models import ResNet34_Weights, resnet34

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from backend.services.pcos_classifier import tensor_pcos_letterbox  # noqa: E402

logger = logging.getLogger(__name__)


class MultiTaskImageDataset(Dataset):
    def __init__(
        self,
        csv_path: Path | str,
        task_fields: Sequence[str],
        is_train: bool = False,
        seed: int = 42,
    ) -> None:
        self.df = pd.read_csv(csv_path, keep_default_na=False)
        self.task_fields = tuple(task_fields)
        self.is_train = is_train
        self.rng = random.Random(seed)
        required = {"image_path", *self.task_fields}
        if not required.issubset(self.df.columns):
            raise ValueError(f"Split is missing required columns: {sorted(required - set(self.df.columns))}")
        self.df[list(self.task_fields)] = (
            self.df[list(self.task_fields)].apply(pd.to_numeric, errors="coerce").fillna(-1)
        )
        labels = self.df[list(self.task_fields)].to_numpy(dtype=float)
        if not np.isin(labels, (-1, 0, 1)).all():
            raise ValueError("Multi-task labels must be -1, 0, or 1")

    def __len__(self) -> int:
        return len(self.df)

    def __getitem__(self, index: int) -> dict[str, Any]:
        row = self.df.iloc[index]
        image_path = ROOT / str(row["image_path"])
        raw = cv2_imread(image_path)
        if raw is None:
            raise ValueError(f"Could not decode labelled image: {image_path}")
        image = tensor_pcos_letterbox(raw, target_size=256).squeeze(0)
        if self.is_train and self.rng.random() < 0.5:
            image = torch.flip(image, dims=(-1,))
        return {
            "image": image,
            "labels": torch.tensor([float(row[field]) for field in self.task_fields]),
            "source": str(row.get("source", "")),
        }


def cv2_imread(path: Path) -> np.ndarray | None:
    import cv2

    try:
        return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    except OSError:
        return None


class MultiHeadResNet34(nn.Module):
    def __init__(self, task_fields: Sequence[str], pretrained: bool = True) -> None:
        super().__init__()
        self.encoder = resnet34(weights=ResNet34_Weights.DEFAULT if pretrained else None)
        features = self.encoder.fc.in_features
        self.encoder.fc = nn.Identity()
        self.heads = nn.ModuleDict({field: nn.Linear(features, 1) for field in task_fields})

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        features = self.encoder(images)
        return torch.cat([self.heads[field](features) for field in self.heads], dim=1)


def binary_metrics(
    targets: Sequence[int], predictions: Sequence[int], probabilities: Sequence[float] | None = None
) -> dict[str, Any]:
    targets_array = np.asarray(targets, dtype=int)
    predictions_array = np.asarray(predictions, dtype=int)
    matrix = confusion_matrix(targets_array, predictions_array, labels=[0, 1])
    per_class: dict[str, Any] = {}
    for label in (0, 1):
        tp = int(matrix[label, label])
        fp = int(matrix[:, label].sum() - tp)
        fn = int(matrix[label, :].sum() - tp)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[str(label)] = {"precision": precision, "recall": recall, "f1": f1}
    auc = None
    if probabilities is not None and len(set(targets_array.tolist())) == 2:
        auc = float(roc_auc_score(targets_array, probabilities))
    return {
        "count": int(len(targets_array)),
        "accuracy": float(np.mean(targets_array == predictions_array)) if len(targets_array) else None,
        "macro_f1": float(f1_score(targets_array, predictions_array, average="macro", zero_division=0))
        if len(targets_array)
        else None,
        "auc_roc": auc,
        "confusion_matrix": matrix.tolist(),
        "class_metrics": per_class,
    }


def _load_and_validate_splits(split_dir: Path, task_fields: Sequence[str], root: Path) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    hashes: dict[str, set[str]] = {}
    for split in ("train", "val", "test"):
        csv_path = split_dir / f"{split}.csv"
        if not csv_path.is_file():
            raise FileNotFoundError(f"Missing {split} split: {csv_path}")
        frame = pd.read_csv(csv_path, keep_default_na=False)
        required = {"image_path", "image_sha256", *task_fields}
        if frame.empty or not required.issubset(frame.columns):
            raise ValueError(f"{split} split must contain images, hashes, and task labels")
        frame[list(task_fields)] = frame[list(task_fields)].apply(pd.to_numeric, errors="coerce").fillna(-1)
        if not np.isin(frame[list(task_fields)].to_numpy(dtype=float), (-1, 0, 1)).all():
            raise ValueError(f"{split} labels must be -1, 0, or 1")
        for task in task_fields:
            known = set(frame.loc[frame[task] >= 0, task].astype(int))
            if known != {0, 1}:
                raise ValueError(f"{split} split task {task!r} must contain both classes")
        for row in frame.itertuples(index=False):
            image_path = root / row.image_path
            if not image_path.is_file() or _sha256(image_path) != row.image_sha256:
                raise ValueError(f"Image is missing or changed since split creation: {image_path}")
        frames[split] = frame
        hashes[split] = set(frame["image_sha256"].astype(str))
    for first, second in (("train", "val"), ("train", "test"), ("val", "test")):
        if hashes[first] & hashes[second]:
            raise ValueError(f"Exact duplicate images cross {first}/{second} split boundary")
    return frames


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tune_threshold_on_val(
    targets: Sequence[int],
    probabilities: Sequence[float],
    min_positive_recall: float = 0.0,
) -> tuple[float, dict[str, Any]]:
    """Select threshold on validation only to maximize macro-F1 (respecting recall floor if feasible)."""
    best_thr = 0.5
    best_metrics = binary_metrics(targets, [int(p >= 0.5) for p in probabilities], probabilities)
    best_f1 = -1.0
    fallback_thr = 0.5
    fallback_metrics = best_metrics
    fallback_f1 = best_metrics["macro_f1"] or 0.0
    for step in range(5, 96, 5):
        thr = round(step / 100.0, 2)
        preds = [int(p >= thr) for p in probabilities]
        m = binary_metrics(targets, preds, probabilities)
        mf1 = m["macro_f1"] or 0.0
        pos_rec = m["class_metrics"]["1"]["recall"]
        if mf1 > fallback_f1 + 1e-6 or (abs(mf1 - fallback_f1) <= 1e-6 and abs(thr - 0.5) < abs(fallback_thr - 0.5)):
            fallback_f1, fallback_thr, fallback_metrics = mf1, thr, m
        if pos_rec + 1e-9 >= min_positive_recall:
            if mf1 > best_f1 + 1e-6 or (abs(mf1 - best_f1) <= 1e-6 and abs(thr - 0.5) < abs(best_thr - 0.5)):
                best_f1, best_thr, best_metrics = mf1, thr, m
    if best_f1 >= 0.0:
        return best_thr, best_metrics
    return fallback_thr, fallback_metrics


def _evaluate(
    model: nn.Module,
    loader: DataLoader,
    task_fields: Sequence[str],
    device: torch.device,
    thresholds: dict[str, float] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, list[float]]]:
    model.eval()
    targets_by_task: dict[str, list[int]] = {field: [] for field in task_fields}
    probabilities_by_task: dict[str, list[float]] = {field: [] for field in task_fields}
    sources_by_task: dict[str, list[str]] = {field: [] for field in task_fields}
    with torch.inference_mode():
        for batch in loader:
            logits = model(batch["image"].to(device))
            probabilities = torch.sigmoid(logits).cpu().numpy()
            labels = batch["labels"].numpy()
            sources = batch["source"]
            for index, task in enumerate(task_fields):
                for row_index, label in enumerate(labels[:, index]):
                    if label < 0:
                        continue
                    targets_by_task[task].append(int(label))
                    probabilities_by_task[task].append(float(probabilities[row_index, index]))
                    sources_by_task[task].append(str(sources[row_index]))
    metrics: dict[str, Any] = {}
    for task in task_fields:
        thr = float((thresholds or {}).get(task, 0.5))
        predictions = [int(value >= thr) for value in probabilities_by_task[task]]
        metrics[task] = {
            **binary_metrics(targets_by_task[task], predictions, probabilities_by_task[task]),
            "decision_threshold": thr,
        }
        per_source: dict[str, Any] = {}
        for source in sorted(set(sources_by_task[task]) - {""}):
            indexes = [i for i, value in enumerate(sources_by_task[task]) if value == source]
            per_source[source] = binary_metrics(
                [targets_by_task[task][i] for i in indexes],
                [predictions[i] for i in indexes],
                [probabilities_by_task[task][i] for i in indexes],
            )
        if per_source:
            metrics[task]["by_source"] = per_source
    return metrics, targets_by_task, probabilities_by_task


def train_multitask_classifier(
    split_dir: Path | str,
    out_dir: Path | str,
    task_fields: Sequence[str],
    task_specs: dict[str, Any],
    epochs: int = 5,
    batch_size: int = 16,
    lr: float = 1e-4,
    seed: int = 42,
    device_name: str | None = None,
    pos_weight_mode: str = "linear",
    focal_gamma: float = 0.0,
    tune_thresholds: bool = False,
    min_positive_recall: float = 0.0,
) -> dict[str, Any]:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    split_dir, out_dir = Path(split_dir), Path(out_dir)
    manifest_path = split_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing split manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    declared_tasks = manifest.get("tasks", {})
    if any(task not in declared_tasks for task in task_fields):
        raise ValueError("Every model head must be declared in the split manifest")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite candidate outputs: {out_dir}")
    root = ROOT
    frames = _load_and_validate_splits(split_dir, task_fields, root)
    device = torch.device(device_name or ("cuda" if torch.cuda.is_available() else "cpu"))
    train_ds = MultiTaskImageDataset(split_dir / "train.csv", task_fields, is_train=True, seed=seed)
    val_ds = MultiTaskImageDataset(split_dir / "val.csv", task_fields, seed=seed)
    test_ds = MultiTaskImageDataset(split_dir / "test.csv", task_fields, seed=seed)
    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=0, pin_memory=(device.type == "cuda"))
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=0, pin_memory=(device.type == "cuda"))
    test_loader = DataLoader(test_ds, batch_size=batch_size, shuffle=False, num_workers=0, pin_memory=(device.type == "cuda"))

    model = MultiHeadResNet34(task_fields).to(device)
    positive_weights = {}
    for task in task_fields:
        values = frames["train"][task].astype(int)
        positives, negatives = int((values == 1).sum()), int((values == 0).sum())
        ratio = negatives / max(positives, 1)
        if pos_weight_mode == "sqrt":
            w = float(np.sqrt(ratio))
        elif pos_weight_mode == "none":
            w = 1.0
        else:
            w = float(ratio)
        positive_weights[task] = torch.tensor(w, device=device, dtype=torch.float32)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-6)
    criterion = nn.BCEWithLogitsLoss(reduction="none")
    scaler = torch.amp.GradScaler("cuda", init_scale=2.0**10, enabled=(device.type == "cuda"))
    out_dir.mkdir(parents=True, exist_ok=True)
    checkpoint = out_dir / "multitask_resnet34_best.pth"
    best_score = -1.0
    best_epoch = 0
    history: list[dict[str, Any]] = []
    start = time.perf_counter()

    for epoch in range(1, epochs + 1):
        model.train()
        loss_sum = 0.0
        batches = 0
        for batch in train_loader:
            images = batch["image"].to(device, non_blocking=True)
            labels = batch["labels"].to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", enabled=(device.type == "cuda")):
                logits = model(images)
            logits_fp32 = logits.float()
            task_losses = []
            for index, task in enumerate(task_fields):
                known = labels[:, index] >= 0
                if known.any():
                    t_logits = logits_fp32[known, index]
                    t_labels = labels[known, index].float()
                    raw = criterion(t_logits, t_labels)
                    if focal_gamma > 0:
                        probs = torch.sigmoid(t_logits)
                        p_t = (probs * t_labels + (1.0 - probs) * (1.0 - t_labels)).clamp(1e-6, 1.0)
                        raw = raw * ((1.0 - p_t) ** focal_gamma)
                    weights = torch.where(t_labels > 0.5, positive_weights[task], 1.0)
                    task_losses.append((raw * weights).mean())
            if not task_losses:
                continue
            loss = torch.stack(task_losses).mean()
            if not torch.isfinite(loss):
                raise FloatingPointError("Nonfinite loss in multi-task classifier")
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            if any(parameter.grad is not None and torch.isnan(parameter.grad).any() for parameter in model.parameters()):
                raise FloatingPointError("NaN gradient in multi-task classifier")
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            scaler.step(optimizer)
            scaler.update()
            loss_sum += float(loss.item())
            batches += 1
        scheduler.step()
        val_metrics, _, _ = _evaluate(model, val_loader, task_fields, device)
        macro_f1 = float(np.mean([val_metrics[task]["macro_f1"] for task in task_fields]))
        history.append(
            {
                "epoch": epoch,
                "train_loss": loss_sum / max(1, batches),
                "val_macro_f1": macro_f1,
                "val_metrics": val_metrics,
            }
        )
        logger.info("Epoch %d/%d train_loss=%.4f val_macro_f1=%.4f", epoch, epochs, history[-1]["train_loss"], macro_f1)
        if macro_f1 > best_score:
            best_score, best_epoch = macro_f1, epoch
            torch.save(model.state_dict(), checkpoint)

    model.load_state_dict(torch.load(checkpoint, map_location=device, weights_only=True))
    val_metrics_default, val_targets, val_probs = _evaluate(model, val_loader, task_fields, device)
    selected_thresholds = {task: 0.5 for task in task_fields}
    if tune_thresholds:
        for task in task_fields:
            thr, _ = _tune_threshold_on_val(val_targets[task], val_probs[task], min_positive_recall=min_positive_recall)
            selected_thresholds[task] = thr
    val_metrics, _, _ = _evaluate(model, val_loader, task_fields, device, thresholds=selected_thresholds)
    test_metrics, _, _ = _evaluate(model, test_loader, task_fields, device, thresholds=selected_thresholds)
    test_metrics_default, _, _ = _evaluate(model, test_loader, task_fields, device)
    summary = {
        "experiment_id": f"{manifest.get('source_dataset', manifest.get('task', 'image-classification'))}-{seed}-{int(time.time())}",
        "task": "multi-task image classification",
        "task_specs": {task: declared_tasks[task] for task in task_fields},
        "model_architecture": "Shared ResNet34 encoder with independent binary heads",
        "preprocessing": "BGR decode, LAB CLAHE, RGB letterbox 256, ImageNet normalization",
        "candidate_only": True,
        "research_use_only": True,
        "patient_level_identity_verified": manifest.get("patient_level_identity_verified") is True,
        "split_level": manifest.get("split_level"),
        "split_manifest": str(manifest_path),
        "dataset_manifest_sha256": _sha256(manifest_path),
        "dataset_counts": {name: len(frame) for name, frame in frames.items()},
        "training_configuration": {
            "epochs": epochs,
            "batch_size": batch_size,
            "learning_rate": lr,
            "seed": seed,
            "device": str(device),
            "positive_class_weighting": pos_weight_mode,
            "focal_gamma": focal_gamma,
            "tune_thresholds_on_val": tune_thresholds,
            "decision_thresholds": selected_thresholds,
        },
        "code_version": "uncommitted-worktree",
        "seed": seed,
        "epochs": epochs,
        "best_epoch": best_epoch,
        "best_validation_macro_f1_mean": best_score,
        "validation_metrics": val_metrics,
        "validation_metrics_at_0_5": val_metrics_default,
        "test_metrics": test_metrics,
        "test_metrics_at_0_5": test_metrics_default,
        "checkpoint": str(checkpoint),
        "checkpoint_sha256": _sha256(checkpoint),
        "training_time_seconds": round(time.perf_counter() - start, 1),
        "history": history,
    }
    (out_dir / "training_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--task-fields", nargs="+", required=True)
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", default=None)
    parser.add_argument("--pos-weight-mode", choices=("linear", "sqrt", "none"), default="linear")
    parser.add_argument("--focal-gamma", type=float, default=0.0)
    parser.add_argument("--tune-thresholds", action="store_true")
    parser.add_argument("--min-positive-recall", type=float, default=0.0)
    args = parser.parse_args()
    manifest_path = args.split_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    train_multitask_classifier(
        args.split_dir,
        args.out_dir,
        args.task_fields,
        manifest.get("tasks", {}),
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        seed=args.seed,
        device_name=args.device,
        pos_weight_mode=args.pos_weight_mode,
        focal_gamma=args.focal_gamma,
        tune_thresholds=args.tune_thresholds,
        min_positive_recall=args.min_positive_recall,
    )


if __name__ == "__main__":
    main()
