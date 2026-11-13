"""Evaluate the selected unified Vinmec U-Net once on its held-out Test split."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
import torch
from torch.utils.data import DataLoader

from ai_training.dataset_loader import OvarianUltrasoundDataset
from ai_training.metrics_clinical import compute_dataset_clinical_summary, compute_sample_clinical_metrics
from ai_training.train_baseline_unet import ComboLoss, kiem_tra_hop_le_dinh_danh_tap_chia_huan_luyen
from backend.models.unet import StandardUNet


def tom_tat_danh_sach_mau(samples: list[dict]) -> dict:
    summary = compute_dataset_clinical_summary(samples)
    summary["empty_mask_cases_count"] = summary.pop("normal_cases_count")
    summary["empty_mask_specificity"] = summary.pop("specificity_normal_cases")
    return summary


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _prediction_filename(so_mau: int, ma_ca_benh: str) -> str:
    case_digest = hashlib.sha256(ma_ca_benh.encode("utf-8")).hexdigest()[:16]
    return f"{so_mau:04d}_{case_digest}.png"


def _cau_hinh_chay_da_xac_minh(root: Path, split_dir: Path, test_csv: Path, checkpoint: Path) -> dict:
    identity_status = kiem_tra_hop_le_dinh_danh_tap_chia_huan_luyen(split_dir)
    if identity_status != "patient_level_verified":
        raise ValueError("Patient-level independence is not verified for this Test evaluation")

    manifest_path = split_dir / "manifest.json"
    config_path = checkpoint.parent / "run_config.json"
    if not manifest_path.is_file() or not config_path.is_file() or not checkpoint.is_file():
        raise ValueError("Checkpoint provenance is missing or unverifiable")
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Checkpoint provenance is missing or unverifiable") from exc
    if not isinstance(config, dict):
        raise ValueError("Checkpoint provenance is missing or unverifiable")

    recorded_checkpoint = config.get("checkpoint_best")
    if not isinstance(recorded_checkpoint, str) or not recorded_checkpoint.strip():
        raise ValueError("Checkpoint provenance does not verify a patient-level, test-isolated model")
    recorded_checkpoint_path = Path(recorded_checkpoint)
    if not recorded_checkpoint_path.is_absolute():
        recorded_checkpoint_path = root / recorded_checkpoint_path

    split_hashes = config.get("split_sha256")
    if (
        config.get("split_identity_status") != identity_status
        or config.get("split_manifest_sha256") != _sha256(manifest_path)
        or config.get("test_split_image_data_used") is not False
        or not isinstance(split_hashes, dict)
        or split_hashes.get("test") != _sha256(test_csv)
        or recorded_checkpoint_path.resolve() != checkpoint.resolve()
        or config.get("checkpoint_best_sha256") != _sha256(checkpoint)
    ):
        raise ValueError("Checkpoint provenance does not verify a patient-level, test-isolated model")

    return config


def _ghi_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _ghi_bang_loi(root: Path, duong_dan_dau_ra: Path, record: dict) -> None:
    def read(path_key: str) -> np.ndarray:
        duong_dan = Path(record[path_key])
        if not duong_dan.is_absolute():
            duong_dan = root / duong_dan
        anh = cv2.imread(str(duong_dan), cv2.IMREAD_GRAYSCALE)
        if anh is None:
            raise FileNotFoundError(f"Could not read {path_key}: {duong_dan}")
        return anh

    truth = read("ground_truth_path") > 0
    du_doan = read("prediction_path") > 0
    original = read("image_path")
    size = (truth.shape[1], truth.shape[0])
    if du_doan.shape != truth.shape:
        du_doan = cv2.resize(du_doan.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST) > 0
    if original.shape != truth.shape:
        original = cv2.resize(original, size, interpolation=cv2.INTER_AREA)

    truth_view = cv2.cvtColor(truth.astype(np.uint8) * 255, cv2.COLOR_GRAY2BGR)
    truth_view[:, :, 1] = np.maximum(truth_view[:, :, 1], truth_view[:, :, 0])
    prediction_view = cv2.cvtColor(du_doan.astype(np.uint8) * 255, cv2.COLOR_GRAY2BGR)
    prediction_view[:, :, 1] = np.maximum(prediction_view[:, :, 1], prediction_view[:, :, 0])
    errors = cv2.cvtColor(original, cv2.COLOR_GRAY2BGR)
    errors[du_doan & ~truth] = (0, 0, 255)  # False positive: red
    errors[truth & ~du_doan] = (255, 160, 0)  # False negative: blue/orange in BGR

    panels = [cv2.cvtColor(original, cv2.COLOR_GRAY2BGR), truth_view, prediction_view, errors]
    danh_sach_nhan = ["Original", "Ground truth", "Prediction", "FP red / FN blue"]
    for panel, nhan in zip(panels, danh_sach_nhan):
        cv2.putText(panel, nhan, (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2, cv2.LINE_AA)
    duong_dan_dau_ra.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(duong_dan_dau_ra), np.hstack(panels)):
        raise OSError(f"Could not write error-analysis panel: {duong_dan_dau_ra}")


def _write_error_analysis(root: Path, thu_muc_dau_ra: Path, best: list[dict], errors: list[dict]) -> None:
    for nhan, rows in (("best", best), ("fp_fn_errors", errors)):
        for index, ban_ghi in enumerate(rows, start=1):
            filename = f"{nhan}_{index:02d}_dice_{ban_ghi['dice']:.3f}.png"
            _ghi_bang_loi(root, thu_muc_dau_ra / "error_analysis" / filename, ban_ghi)


def evaluate(
    root: Path,
    split_dir: Path,
    checkpoint: Path,
    output_dir: Path,
    batch_size: int = 2,
    threshold: float = 0.5,
) -> dict:
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("batch_size must be a positive integer")
    try:
        threshold = float(threshold)
    except (TypeError, ValueError) as exc:
        raise ValueError("threshold must be a finite number between 0 and 1") from exc
    if not np.isfinite(threshold) or not 0.0 < threshold < 1.0:
        raise ValueError("threshold must be a finite number between 0 and 1")

    root, split_dir, checkpoint, output_dir = (p.resolve() for p in (root, split_dir, checkpoint, output_dir))
    try:
        output_rel = output_dir.relative_to(root)
    except ValueError as exc:
        raise ValueError("output_dir must be located inside root to keep artifacts traceable") from exc
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite existing evaluation artifacts: {output_dir}")
    test_csv = split_dir / "test.csv"
    try:
        checkpoint.relative_to(root)
    except ValueError as exc:
        raise ValueError("checkpoint must be located inside root to keep artifacts traceable") from exc
    config = _cau_hinh_chay_da_xac_minh(root, split_dir, test_csv, checkpoint)
    with (split_dir / "all_samples.csv").open(newline="", encoding="utf-8-sig") as stream:
        index_rows = list(csv.DictReader(stream))
    index_by_case = {row["case_id"]: row for row in index_rows}
    tap_du_lieu = OvarianUltrasoundDataset(test_csv, is_train=False)
    if len(tap_du_lieu) == 0:
        raise ValueError("Test split must not be empty")
    loader = DataLoader(tap_du_lieu, batch_size=batch_size, shuffle=False, num_workers=0)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    mo_hinh = StandardUNet(in_channels=1, num_classes=1, base_filters=32).to(device)
    mo_hinh.load_state_dict(torch.load(checkpoint, map_location=device, weights_only=True), strict=True)
    mo_hinh.eval()
    criterion = ComboLoss()
    thu_muc_du_doan = output_dir / "predictions"
    thu_muc_du_doan.mkdir(parents=True, exist_ok=True)

    per_image = []
    loss_sum = 0.0
    count = 0
    with torch.inference_mode():
        for batch in loader:
            danh_sach_anh = batch["image"].to(device)
            danh_sach_mat_na = batch["mask"].to(device)
            logits = mo_hinh(danh_sach_anh)
            loss_sum += criterion(logits, danh_sach_mat_na).item() * danh_sach_anh.shape[0]
            probabilities = torch.sigmoid(logits).cpu().numpy()
            ground_truth = danh_sach_mat_na.cpu().numpy()
            for offset, ma_ca_benh in enumerate(batch["case_id"]):
                ban_ghi = index_by_case[ma_ca_benh]
                du_doan = (probabilities[offset, 0] > threshold).astype(np.uint8)
                truth = (ground_truth[offset, 0] > 0.5).astype(np.uint8)
                metrics = compute_sample_clinical_metrics(du_doan, truth)
                filename = _prediction_filename(count + 1, str(ma_ca_benh))
                prediction_rel = (output_rel / "predictions" / filename).as_posix()
                duong_dan_du_doan = root / prediction_rel
                if not cv2.imwrite(str(duong_dan_du_doan), du_doan * 255):
                    raise OSError(f"Could not write prediction mask: {duong_dan_du_doan}")
                per_image.append({
                    "sample_id": ma_ca_benh,
                    "case_id": ma_ca_benh,
                    "patient_id": "",
                    "source_datasets": ban_ghi["source_datasets"],
                    "split": "test",
                    "image_path": ban_ghi["image_path"],
                    "ground_truth_path": ban_ghi["mask_path"],
                    "prediction_path": prediction_rel,
                    "image_sha256": ban_ghi["image_sha256"],
                    **metrics,
                })
                count += 1

    metrics = tom_tat_danh_sach_mau(per_image)
    sources = defaultdict(list)
    for ban_ghi in per_image:
        for nguon in ban_ghi["source_datasets"].split(";"):
            sources[nguon].append(ban_ghi)
    by_source = [{"dataset": name, "source_membership_count": len(rows), **tom_tat_danh_sach_mau(rows)} for name, rows in sorted(sources.items())]

    ranked = sorted(per_image, key=lambda row: row["dice"], reverse=True)
    worst = sorted(per_image, key=lambda row: row["fp"] + row["fn"], reverse=True)
    best_cases = ranked[:5]
    error_cases = worst[:5]
    summary = {
        "status": "evaluated_once_for_locked_checkpoint",
        "test_samples": count,
        "checkpoint": checkpoint.relative_to(root).as_posix(),
        "checkpoint_sha256": _sha256(checkpoint),
        "strict_state_dict_load": True,
        "best_epoch_selected_on_validation": config["best_epoch"],
        "validation_dice_selected_checkpoint": config.get("best_validation_dice"),
        "threshold": threshold,
        "test_loss": loss_sum / count,
        "segmentation_metrics_only": metrics,
        "metrics_by_source_membership": by_source,
        "source_membership_note": "Source groups overlap because folders contain duplicate image content; per-source subsets are not independent.",
        "identity_level": "patient-level",
        "patient_level_independence_verified": True,
        "source_patient_identity_verified": True,
        "test_inference_performed": True,
        "test_split_image_data_used": False,
        "test_csv_sha256": _sha256(test_csv),
        "split_manifest_sha256": _sha256(split_dir / "manifest.json"),
        "run_config_sha256": _sha256(checkpoint.parent / "run_config.json"),
        "test_policy": "Checkpoint and threshold were locked using Validation; Test metrics were not used for training, threshold selection, or model selection.",
        "test_history_note": "The previous baseline checkpoint was evaluated on this same Test split before refinement. This result is retained separately; it was not used to select the current checkpoint.",
        "preprocessing": "Grayscale, Letterbox 512x512, CLAHE; same loader as training.",
        "top_5_best_cases": best_cases,
        "top_5_error_cases_fp_fn": error_cases,
        "error_analysis_directory": (output_rel / "error_analysis").as_posix(),
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    _write_error_analysis(root, output_dir, best_cases, error_cases)
    (output_dir / "test_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    _ghi_csv(output_dir / "test_per_image.csv", per_image, list(per_image[0]))
    _ghi_csv(output_dir / "test_metrics_by_source.csv", by_source, list(by_source[0]))
    print(json.dumps(summary, indent=2))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--split-dir", type=Path, default=Path("ai_training/splits/unified_vinmec_clean_2026-10-06"))
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--threshold", type=float, default=0.5)
    args = parser.parse_args()
    root = args.root.resolve()
    def resolve(path: Path) -> Path:
        return path if path.is_absolute() else root / path

    evaluate(root, resolve(args.split_dir), resolve(args.checkpoint), resolve(args.output_dir), threshold=args.threshold)


if __name__ == "__main__":
    main()
