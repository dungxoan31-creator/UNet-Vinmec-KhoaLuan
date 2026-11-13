"""Evaluate a trained binary U-Net on a declared validation or test CSV."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

import cv2
import numpy as np
import torch

from ai_training.dataset_loader import cv2_imread_unicode
from ai_training.metrics_clinical import compute_dataset_clinical_summary, compute_sample_clinical_metrics
from ai_training.train_baseline_unet import kiem_tra_hop_le_dinh_danh_tap_chia_huan_luyen
from backend.models.unet import StandardUNet
from backend.services.preprocessor import UltrasoundPreprocessor


def _xac_dinh_duong_dan(value: str, splits_dir: Path) -> Path:
    duong_dan = Path(value)
    if duong_dan.is_absolute():
        return duong_dan
    for candidate in (duong_dan, splits_dir.parent / duong_dan, splits_dir / duong_dan):
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"File listed in split CSV not found: {value}")


def _doc_danh_sach_cap(splits_dir: Path, split: str) -> list[tuple[str, Path, Path, np.ndarray, np.ndarray]]:
    csv_path = splits_dir / f"{split}.csv"
    with csv_path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        required = {"case_id", "image_path", "mask_path"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(f"{csv_path} must contain {', '.join(sorted(required))}")
        rows = list(reader)
    if not rows:
        raise ValueError(f"Empty split: {csv_path}")

    pairs = []
    seen_ids = set()
    for row in rows:
        ma_ca_benh = row["case_id"].strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", ma_ca_benh) or ma_ca_benh in seen_ids:
            raise ValueError(f"Invalid or duplicate case_id: {ma_ca_benh!r}")
        seen_ids.add(ma_ca_benh)
        duong_dan_anh = _xac_dinh_duong_dan(row["image_path"], splits_dir)
        duong_dan_mat_na = _xac_dinh_duong_dan(row["mask_path"], splits_dir)
        anh = cv2_imread_unicode(str(duong_dan_anh), cv2.IMREAD_GRAYSCALE)
        mat_na = cv2_imread_unicode(str(duong_dan_mat_na), cv2.IMREAD_GRAYSCALE)
        if anh is None or mat_na is None:
            raise ValueError(f"Unreadable image or mask: {ma_ca_benh}")
        if anh.shape != mat_na.shape:
            raise ValueError(f"Image/mask shape mismatch: {ma_ca_benh}: {anh.shape} vs {mat_na.shape}")
        if not set(np.unique(mat_na)).issubset({0, 1, 255}):
            raise ValueError(f"Mask is not binary (0/1 or 0/255): {ma_ca_benh}")
        pairs.append((ma_ca_benh, duong_dan_anh, duong_dan_mat_na, anh, (mat_na > 0).astype(np.uint8)))
    return pairs


def _ghi_png(path: Path, image: np.ndarray) -> None:
    success, encoded = cv2.imencode(".png", image)
    if not success:
        raise OSError(f"Cannot encode PNG: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded.tofile(str(path))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _labeled_panel(image: np.ndarray, label: str) -> np.ndarray:
    chieu_cao, chieu_rong = image.shape[:2]
    heading = np.full((32, chieu_rong, 3), 255, dtype=np.uint8)
    cv2.putText(heading, label, (8, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (20, 20, 20), 1, cv2.LINE_AA)
    return np.vstack((heading, image))


def evaluate(
    splits_dir: Path,
    checkpoint: Path,
    output_dir: Path,
    split: str = "val",
    threshold: float = 0.5,
    expected_sha256: str | None = None,
) -> dict:
    if split not in {"val", "test"}:
        raise ValueError("split must be val or test")
    if isinstance(threshold, bool):
        raise ValueError("threshold must be a finite number between zero and one")
    try:
        threshold = float(threshold)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("threshold must be a finite number between zero and one") from exc
    if not np.isfinite(threshold) or not 0 < threshold < 1:
        raise ValueError("threshold must be a finite number between zero and one")

    splits_dir, checkpoint, output_dir = (Path(path).resolve() for path in (splits_dir, checkpoint, output_dir))
    patient_split_status = "not_checked_for_validation"
    if split == "test" and expected_sha256 is None:
        raise ValueError("Test evaluation requires a locked checkpoint hash")

    if expected_sha256 is not None and (
        not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256)
    ):
        raise ValueError("expected_sha256 must be a 64-character SHA-256 digest")
    if not checkpoint.is_file():
        raise FileNotFoundError(f"Checkpoint not found: {checkpoint}")
    checkpoint_sha256 = _sha256(checkpoint)
    if expected_sha256 is not None and checkpoint_sha256.lower() != expected_sha256.lower():
        raise ValueError("Checkpoint checksum does not match locked selection")
    if output_dir.exists() and (not output_dir.is_dir() or any(output_dir.iterdir())):
        raise FileExistsError(f"Refusing to overwrite existing evaluation artifacts: {output_dir}")

    if split == "test":
        patient_split_status = kiem_tra_hop_le_dinh_danh_tap_chia_huan_luyen(splits_dir)
        if patient_split_status != "patient_level_verified":
            raise ValueError("Patient-level independence is not verified for Test evaluation")

    pairs = _doc_danh_sach_cap(splits_dir, split)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    mo_hinh = StandardUNet(in_channels=1, num_classes=1, base_filters=32).to(device)
    mo_hinh.load_state_dict(torch.load(checkpoint, map_location=device, weights_only=True), strict=True)
    if _sha256(checkpoint) != checkpoint_sha256:
        raise ValueError("Checkpoint changed after provenance verification")
    mo_hinh.eval()
    preprocessor = UltrasoundPreprocessor(target_size=(512, 512))
    rows = []
    for index, (ma_ca_benh, duong_dan_anh, duong_dan_mat_na, anh, ground_truth) in enumerate(pairs):
        padded, transform = preprocessor.letterbox_resize(anh, la_mat_na=False)
        enhanced = preprocessor.clahe.apply(padded)
        tensor = torch.from_numpy(enhanced).unsqueeze(0).unsqueeze(0).float().to(device) / 255.0
        with torch.inference_mode():
            probability = torch.sigmoid(mo_hinh(tensor))[0, 0].cpu().numpy()
        du_doan = preprocessor.inverse_letterbox_mask((probability >= threshold).astype(np.uint8), transform)
        metrics = compute_sample_clinical_metrics(du_doan, ground_truth)
        rows.append({"case_id": ma_ca_benh, "image_path": str(duong_dan_anh), "mask_path": str(duong_dan_mat_na), **metrics})
        _ghi_png(output_dir / "prediction_masks" / f"{ma_ca_benh}.png", du_doan * 255)

        original = cv2.cvtColor(anh, cv2.COLOR_GRAY2BGR)
        gt_panel = cv2.cvtColor(ground_truth * 255, cv2.COLOR_GRAY2BGR)
        pred_panel = cv2.cvtColor(du_doan * 255, cv2.COLOR_GRAY2BGR)
        blended = original.copy()
        blended[du_doan > 0] = (
            0.5 * blended[du_doan > 0] + 0.5 * np.array([0, 0, 255])
        ).astype(np.uint8)
        comparison = np.concatenate((
            _labeled_panel(original, "Image"),
            _labeled_panel(gt_panel, "Ground Truth"),
            _labeled_panel(pred_panel, "Prediction"),
            _labeled_panel(blended, "Overlay"),
        ), axis=1)
        _ghi_png(output_dir / "comparison_panels" / f"{ma_ca_benh}.png", comparison)
        if index < 5:
            overlay = np.zeros((*anh.shape, 4), dtype=np.uint8)
            overlay[du_doan > 0] = (0, 0, 255, 125)  # BGRA red, transparent elsewhere
            _ghi_png(output_dir / "overlays" / f"{ma_ca_benh}.png", overlay)
            _ghi_png(output_dir / "samples" / f"{ma_ca_benh}.png", comparison)

    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "per_image.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "evaluation_scope": (
            "test_replay; checkpoint selection and label provenance not verified"
            if split == "test"
            else "validation"
        ),
        "split": split,
        "count": len(rows),
        "threshold": threshold,
        "preprocessing": "grayscale, 512x512 letterbox, CLAHE, divide by 255; inverse nearest-neighbor mask resize",
        "checkpoint_sha256": checkpoint_sha256,
        "patient_split_status": patient_split_status,
        "patient_level_independence_verified": patient_split_status == "patient_level_verified",
        "source_patient_identity_verified": patient_split_status == "patient_level_verified",
        "label_provenance_verified": False,
        "test_inference_performed": split == "test",
        "test_split_used_for_model_selection": None if split == "test" else False,
        "independent_test_performance_claim_supported": False,
        "comparison_panel_count": len(rows),
        "comparison_panel_order": ["Image", "Ground Truth", "Prediction", "Overlay"],
        "dice_mean_all_cases": float(np.mean([row["dice"] for row in rows])),
        "iou_mean_all_cases": float(np.mean([row["iou"] for row in rows])),
        "recall_mean_all_cases": float(np.mean([row["recall"] for row in rows])),
        "clinical_summary": compute_dataset_clinical_summary(rows),
    }
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits-dir", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=("val", "test"), required=True)
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--expected-sha256")
    args = parser.parse_args()
    print(json.dumps(evaluate(
        args.splits_dir, args.checkpoint, args.output_dir, args.split,
        threshold=args.threshold, expected_sha256=args.expected_sha256,
    ), indent=2))
