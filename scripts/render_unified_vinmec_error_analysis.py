"""Render a contact sheet for the already evaluated Test cases."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from ai_training.dataset_loader import OvarianUltrasoundDataset
from ai_training.train_baseline_unet import _sha256_tep, kiem_tra_hop_le_dinh_danh_tap_chia_huan_luyen


def _overlay(image: np.ndarray, mask: np.ndarray, color: tuple[int, int, int]) -> np.ndarray:
    result = np.repeat(image[:, :, None], 3, axis=2).astype(np.float32)
    selected = mask > 0
    result[selected] = result[selected] * 0.55 + np.asarray(color) * 0.45
    return result.clip(0, 255).astype(np.uint8)


def _rooted_path(root: Path, value: str, field: str) -> Path:
    candidate = Path(value)
    candidate = candidate if candidate.is_absolute() else root / candidate
    candidate = candidate.resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"{field} must be located inside the project root") from exc
    return candidate


def _validate_test_artifacts(root: Path, thu_muc_tap_chia: Path, summary: dict) -> None:
    test_csv = thu_muc_tap_chia / "test.csv"
    manifest = thu_muc_tap_chia / "manifest.json"
    if (
        isinstance(summary, dict)
        and summary.get("test_csv_sha256")
        and summary.get("split_manifest_sha256")
        and test_csv.is_file()
        and manifest.is_file()
        and (
            summary["test_csv_sha256"] != _sha256_tep(test_csv)
            or summary["split_manifest_sha256"] != _sha256_tep(manifest)
        )
    ):
        raise ValueError("Test error-analysis summary does not match the current split artifacts")
    if (
        not isinstance(summary, dict)
        or summary.get("identity_level") != "patient-level"
        or summary.get("patient_level_independence_verified") is not True
        or summary.get("source_patient_identity_verified") is not True
        or summary.get("test_inference_performed") is not True
        or summary.get("test_split_image_data_used") is not False
    ):
        raise ValueError("Test error analysis requires patient-level, test-isolated evidence; image-level or unverified evidence is insufficient")
    if kiem_tra_hop_le_dinh_danh_tap_chia_huan_luyen(thu_muc_tap_chia) != "patient_level_verified":
        raise ValueError("Patient-level independence is not verified for the current Test split")

    if (
        not test_csv.is_file()
        or not manifest.is_file()
        or not summary.get("test_csv_sha256")
        or not summary.get("split_manifest_sha256")
    ):
        raise ValueError("Test error-analysis summary does not match the current split artifacts")

    checkpoint_value = summary.get("checkpoint")
    if not isinstance(checkpoint_value, str) or not checkpoint_value.strip():
        raise ValueError("Test error-analysis summary is missing checkpoint provenance")
    checkpoint = _rooted_path(root, checkpoint_value, "checkpoint")
    run_config = checkpoint.parent / "run_config.json"
    if (
        not checkpoint.is_file()
        or not run_config.is_file()
        or summary.get("checkpoint_sha256") != _sha256_tep(checkpoint)
        or summary.get("run_config_sha256") != _sha256_tep(run_config)
    ):
        raise ValueError("Test error-analysis summary does not match the current checkpoint provenance")


def render(root: Path, output: Path) -> Path:
    eval_dir = root / "evaluation/unified_vinmec_2026-10-06"
    summary = json.loads((eval_dir / "test_summary.json").read_text(encoding="utf-8"))
    split_dir = root / "ai_training/splits/unified_vinmec_clean_2026-10-06"
    _validate_test_artifacts(root, split_dir, summary)
    split_csv = split_dir / "test.csv"
    tap_du_lieu = OvarianUltrasoundDataset(split_csv, is_train=False)
    index_by_case = {str(row.case_id): index for index, row in tap_du_lieu.df.iterrows()}
    danh_sach_ca_benh = [("BEST", row) for row in summary["top_5_best_cases"]]
    danh_sach_ca_benh += [("ERROR", row) for row in summary["top_5_error_cases_fp_fn"]]

    tile = 224
    heading = 38
    row_height = tile + heading
    columns = ["Original", "Ground Truth", "Prediction", "Overlay (GT green / Pred red)"]
    sheet = Image.new("RGB", (tile * 4, row_height * len(danh_sach_ca_benh)), "#111827")
    draw = ImageDraw.Draw(sheet)

    for row_index, (group, ban_ghi) in enumerate(danh_sach_ca_benh):
        sample = tap_du_lieu[index_by_case[ban_ghi["case_id"]]]
        anh = (sample["image"][0].numpy() * 255).round().astype(np.uint8)
        truth = sample["mask"][0].numpy() > 0.5
        duong_dan_du_doan = _rooted_path(root, ban_ghi["prediction_path"], "prediction_path")
        du_doan = np.asarray(Image.open(duong_dan_du_doan).convert("L")) > 0
        original = Image.fromarray(anh).resize((tile, tile), Image.Resampling.BILINEAR)
        gt = Image.fromarray(_overlay(anh, truth, (0, 220, 120))).resize((tile, tile), Image.Resampling.NEAREST)
        pred = Image.fromarray(_overlay(anh, du_doan, (255, 65, 65))).resize((tile, tile), Image.Resampling.NEAREST)
        combined = Image.fromarray(_overlay(anh, truth, (0, 220, 120)))
        combined_array = np.asarray(combined).copy()
        combined_array[du_doan] = (combined_array[du_doan] * 0.55 + np.asarray((255, 65, 65)) * 0.45).astype(np.uint8)
        overlay = Image.fromarray(combined_array).resize((tile, tile), Image.Resampling.NEAREST)
        top = row_index * row_height
        title = f"{group} | Dice {ban_ghi['dice']:.3f} | IoU {ban_ghi['iou']:.3f} | R {ban_ghi['recall']:.3f} | P {ban_ghi['precision']:.3f}"
        draw.text((8, top + 4), title, fill="white")
        for column, (nhan, picture) in enumerate(zip(columns, (original, gt, pred, overlay), strict=True)):
            left = column * tile
            draw.text((left + 8, top + 22), nhan, fill="#cbd5e1")
            sheet.paste(picture, (left, top + heading))

    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("evaluation/unified_vinmec_2026-10-06/test_error_analysis_contact_sheet.png"),
    )
    args = parser.parse_args()
    root = args.root.resolve()
    output = args.output if args.output.is_absolute() else root / args.output
    print(render(root, output))


if __name__ == "__main__":
    main()
