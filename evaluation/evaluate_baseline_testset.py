"""Research-only replay of a provenance-checked held-out segmentation split."""

import hashlib
import json
import sys
from pathlib import Path

import cv2
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_training.metrics_clinical import compute_dataset_clinical_summary, compute_sample_clinical_metrics  # noqa: E402
from ai_training.train_baseline_unet import kiem_tra_hop_le_dinh_danh_tap_chia_huan_luyen  # noqa: E402
from backend.core.dataset_paths import resolve_dataset_path  # noqa: E402
from backend.models.unet import StandardUNet  # noqa: E402
from backend.services.preprocessor import UltrasoundPreprocessor  # noqa: E402

THU_MUC_TAP_CHIA_MAC_DINH = ROOT / "ai_training/splits/unified_vinmec_clean_2026-10-06"


def cv2_imread_unicode(file_path, flags=cv2.IMREAD_GRAYSCALE):
    try:
        data = Path(file_path).read_bytes()
    except OSError:
        return None
    return cv2.imdecode(np.frombuffer(data, dtype=np.uint8), flags)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def kiem_tra_hop_le_nguon_goc_checkpoint(duong_dan_checkpoint: Path, thu_muc_tap_chia: Path) -> tuple[str, str]:
    """Require a patient-verified split and a checkpoint tied to that exact split."""
    duong_dan_checkpoint = Path(duong_dan_checkpoint).resolve()
    thu_muc_tap_chia = Path(thu_muc_tap_chia).resolve()
    identity_status = kiem_tra_hop_le_dinh_danh_tap_chia_huan_luyen(thu_muc_tap_chia)
    manifest_path = thu_muc_tap_chia / "manifest.json"
    config_path = duong_dan_checkpoint.parent / "run_config.json"
    if not duong_dan_checkpoint.is_file() or not config_path.is_file():
        raise ValueError("Baseline checkpoint provenance is missing or unverifiable")

    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Baseline checkpoint provenance is missing or unverifiable") from exc
    if not isinstance(config, dict):
        raise ValueError("Baseline checkpoint provenance is missing or unverifiable")

    recorded_checkpoint = config.get("checkpoint_best")
    recorded_checkpoint = Path(recorded_checkpoint) if isinstance(recorded_checkpoint, str) else None
    if recorded_checkpoint is not None and not recorded_checkpoint.is_absolute():
        recorded_checkpoint = ROOT / recorded_checkpoint

    checkpoint_hash = _sha256(duong_dan_checkpoint)
    split_hash = _sha256(manifest_path)
    if (
        identity_status != "patient_level_verified"
        or config.get("split_identity_status") != identity_status
        or config.get("test_split_image_data_used") is not False
        or config.get("split_manifest_sha256") != split_hash
        or config.get("checkpoint_best_sha256") != checkpoint_hash
        or recorded_checkpoint is None
        or recorded_checkpoint.resolve() != duong_dan_checkpoint
    ):
        raise ValueError("Baseline checkpoint provenance does not verify a patient-isolated run")
    return checkpoint_hash, split_hash


def _xac_dinh_duong_dan_mau(root: Path, duong_dan_tho: str, *, ma_ca_benh: str, role: str) -> Path:
    duong_dan = resolve_dataset_path(root, duong_dan_tho)
    resolved_root = root.resolve()
    resolved_path = duong_dan.resolve()
    try:
        resolved_path.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError(f"Sample {ma_ca_benh} {role} path escapes the project dataset root") from exc
    return resolved_path


def _tai_cap_tham_chieu(root: Path, row: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    ma_ca_benh = str(row["case_id"])
    duong_dan_anh = _xac_dinh_duong_dan_mau(root, str(row["image_path"]), ma_ca_benh=ma_ca_benh, role="image")
    duong_dan_mat_na = _xac_dinh_duong_dan_mau(root, str(row["mask_path"]), ma_ca_benh=ma_ca_benh, role="mask")
    anh = cv2_imread_unicode(duong_dan_anh)
    if anh is None:
        raise ValueError(f"Sample {ma_ca_benh} has a missing or unreadable image: {duong_dan_anh}")
    mat_na = cv2_imread_unicode(duong_dan_mat_na)
    if mat_na is None:
        raise ValueError(f"Sample {ma_ca_benh} has a missing or unreadable reference mask: {duong_dan_mat_na}")
    if anh.shape != mat_na.shape:
        raise ValueError(f"Sample {ma_ca_benh} image and reference mask shapes differ")
    invalid_values = set(np.unique(mat_na).tolist()) - {0, 1, 255}
    if invalid_values:
        raise ValueError(f"Sample {ma_ca_benh} reference mask contains invalid values: {invalid_values}")
    return anh, (mat_na > 0).astype(np.uint8)


def _save_grid(cases: list[dict], duong_dan_dau_ra: Path, title: str) -> None:
    fig, axes = plt.subplots(len(cases), 3, figsize=(12, 4 * len(cases)))
    for index, ca_benh in enumerate(cases):
        axes[index, 0].imshow(ca_benh["image"], cmap="gray")
        axes[index, 0].set_title(f"{ca_benh['label']}\nRaw Image")
        axes[index, 0].axis("off")

        axes[index, 1].imshow(ca_benh["image"], cmap="gray")
        axes[index, 1].imshow(np.ma.masked_where(ca_benh["mask"] == 0, ca_benh["mask"]), cmap="autumn", alpha=0.5)
        axes[index, 1].set_title("Reference Segmentation Mask")
        axes[index, 1].axis("off")

        axes[index, 2].imshow(ca_benh["image"], cmap="gray")
        axes[index, 2].imshow(np.ma.masked_where(ca_benh["prediction"] == 0, ca_benh["prediction"]), cmap="winter", alpha=0.5)
        axes[index, 2].set_title(f"AI Prediction\nDice: {ca_benh['dice']:.4f} | IoU: {ca_benh['iou']:.4f}")
        axes[index, 2].axis("off")

    fig.suptitle(title, fontsize=14, fontweight="bold")
    fig.tight_layout()
    fig.savefig(duong_dan_dau_ra, dpi=150, bbox_inches="tight")
    plt.close(fig)


def evaluate_test_set(
    checkpoint_path=ROOT / "checkpoints/baseline_unet_best.pth",
    test_csv=THU_MUC_TAP_CHIA_MAC_DINH / "test.csv",
    output_metrics=ROOT / "evaluation/baseline_test_metrics.json",
    vis_dir=ROOT / "evaluation/baseline_visualizations",
):
    checkpoint_path = Path(checkpoint_path).resolve()
    test_csv = Path(test_csv).resolve()
    split_dir = test_csv.parent
    if test_csv != (split_dir / "test.csv").resolve():
        raise ValueError("Evaluation must use the test.csv inside the provenance-checked split directory")
    checkpoint_hash, split_hash = kiem_tra_hop_le_nguon_goc_checkpoint(checkpoint_path, split_dir)

    df = pd.read_csv(test_csv)
    required_columns = {"case_id", "image_path", "mask_path"}
    if not required_columns.issubset(df.columns):
        raise ValueError(f"Test CSV is missing required columns: {required_columns - set(df.columns)}")
    if df.empty or df["case_id"].isna().any() or df["case_id"].astype(str).str.strip().eq("").any():
        raise ValueError("Test CSV must contain at least one sample with a non-empty case_id")
    if df["case_id"].astype(str).duplicated().any():
        raise ValueError("Test CSV contains duplicate case_id values")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    mo_hinh = StandardUNet(in_channels=1, num_classes=1, base_filters=32).to(device)
    state_dict = torch.load(checkpoint_path, map_location=device, weights_only=True)
    mo_hinh.load_state_dict(state_dict, strict=True)
    if _sha256(checkpoint_path) != checkpoint_hash:
        raise ValueError("Baseline checkpoint changed after provenance verification")
    mo_hinh.eval()

    preprocessor = UltrasoundPreprocessor(target_size=(512, 512))
    sample_results = []
    danh_sach_du_doan_ca_benh = []
    for index, (_, row) in enumerate(df.iterrows(), start=1):
        anh_tho, mat_na_tho = _tai_cap_tham_chieu(ROOT, row)
        anh_da_dem, transform = preprocessor.letterbox_resize(anh_tho, la_mat_na=False)
        enhanced_image = preprocessor.clahe.apply(anh_da_dem)
        tensor_image = torch.from_numpy(enhanced_image).unsqueeze(0).unsqueeze(0).float().to(device) / 255.0

        with torch.inference_mode():
            logits = mo_hinh(tensor_image)
            if logits.shape != (1, 1, 512, 512):
                raise ValueError(f"Model returned unexpected segmentation shape: {tuple(logits.shape)}")
            prediction_512 = (torch.sigmoid(logits) >= 0.5).squeeze().cpu().numpy().astype(np.uint8)

        restored_mask = preprocessor.inverse_letterbox_mask(prediction_512, transform)
        metrics = compute_sample_clinical_metrics(restored_mask, mat_na_tho)
        sample_results.append(metrics)
        danh_sach_du_doan_ca_benh.append(
            {
                "label": f"Sample {index}",
                "image": anh_tho,
                "mask": mat_na_tho,
                "prediction": restored_mask,
                "dice": metrics["dice"],
                "iou": metrics["iou"],
                "is_empty": metrics["is_empty"],
            }
        )

    summary = compute_dataset_clinical_summary(sample_results)
    if not summary:
        raise ValueError("No test samples were evaluated")
    summary.update(
        {
            "benchmark_tag": "[RESEARCH USE ONLY - RETROSPECTIVE TEST REPLAY]",
            "evaluation_scope": "retrospective_test_replay",
            "patient_independence_verified": True,
            "source_patient_identity_verified": True,
            "label_provenance_verified": False,
            "checkpoint_sha256": checkpoint_hash,
            "split_manifest_sha256": split_hash,
        }
    )

    output_metrics = Path(output_metrics)
    output_metrics.parent.mkdir(parents=True, exist_ok=True)
    output_metrics.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    danh_sach_ca_benh_ton_thuong = sorted((case for case in danh_sach_du_doan_ca_benh if not case["is_empty"]), key=lambda case: case["dice"])
    if len(danh_sach_ca_benh_ton_thuong) >= 9:
        mid = len(danh_sach_ca_benh_ton_thuong) // 2
        visualizations = Path(vis_dir)
        visualizations.mkdir(parents=True, exist_ok=True)
        _save_grid(danh_sach_ca_benh_ton_thuong[:3], visualizations / "best_matches.png", "Top 3 Best Segmentation Matches")
        _save_grid(danh_sach_ca_benh_ton_thuong[mid - 1 : mid + 2], visualizations / "average_matches.png", "Median Segmentation Cases")
        _save_grid(danh_sach_ca_benh_ton_thuong[-3:], visualizations / "worst_matches.png", "Lowest Segmentation Matches")

    print(f"Held-out research replay evaluated {summary['total_cases_evaluated']} samples.")
    print(f"Foreground Dice: {summary['foreground_dice_mean']:.4f} ± {summary['foreground_dice_std']:.4f}")
    print(f"Foreground IoU: {summary['foreground_iou_mean']:.4f} ± {summary['foreground_iou_std']:.4f}")
    print(f"Recall: {summary['recall_sensitivity_mean']:.4f} | Precision: {summary['precision_mean']:.4f}")
    print(f"Specificity: {summary['specificity_all_cases']:.4f}")
    print(f"Metrics saved to {output_metrics}")
    return summary


if __name__ == "__main__":
    evaluate_test_set()
