"""Evaluate follicle instance masks offline with one-to-one IoU matching."""

import argparse
import csv
import json
from pathlib import Path
from statistics import fmean

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

from backend.services.image_service import decode_ultrasound_image
from backend.services.inference_engine import InferenceEngine
from backend.services.morphology_extractor import separate_and_count_follicles, separate_and_count_follicles_gradient
from backend.services.preprocessor import UltrasoundPreprocessor
from evaluation.segmentation_metrics import cham_diem_danh_sach_mat_na

ROOT = Path(__file__).resolve().parents[1]
MATCH_IOU = 0.5


def count_instance_matches(pred: np.ndarray, ref: np.ndarray) -> tuple[int, int, int]:
    pred_ids, pred_areas = np.unique(pred[pred > 0], return_counts=True)
    ref_ids, ref_areas = np.unique(ref[ref > 0], return_counts=True)
    pred_count, ref_count = pred_ids.size, ref_ids.size
    overlap = (pred > 0) & (ref > 0)
    if not np.any(overlap):
        return 0, pred_count, ref_count

    pred_indices = np.searchsorted(pred_ids, pred[overlap])
    ref_indices = np.searchsorted(ref_ids, ref[overlap])
    pairs = pred_indices * ref_count + ref_indices
    intersection = np.bincount(pairs, minlength=pred_count * ref_count).reshape(pred_count, ref_count)
    union = pred_areas[:, None] + ref_areas[None, :] - intersection
    eligible = intersection >= MATCH_IOU * union
    rows, cols = linear_sum_assignment(eligible, maximize=True)
    return int(eligible[rows, cols].sum()), pred_count, ref_count


def load_engine(model_manifest: Path) -> InferenceEngine:
    selection = json.loads(model_manifest.read_text(encoding="utf-8"))
    engine = InferenceEngine(
        duong_dan_trong_so_mo_hinh=ROOT / selection["checkpoint"],
        expected_checkpoint_sha256=selection["checkpoint_sha256"],
        architecture=selection["architecture"],
        threshold=selection["threshold"],
        input_normalization=selection["input_normalization"],
        horizontal_flip_tta=selection.get("horizontal_flip_tta", False),
    )
    if not engine.la_mo_hinh_san_sang:
        raise RuntimeError("The hash-verified checkpoint could not be loaded.")
    return engine


def evaluate(split_csv: Path, model_manifest: Path, contact_sheet: Path | None = None) -> dict:
    with split_csv.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError("The evaluation split contains no reference rows.")
    engine = load_engine(model_manifest)
    prep = UltrasoundPreprocessor()
    mask_scores = []
    measurements = {"distance": [], "gradient": [], "gradient_on_reference_mask": []}
    coverage = []
    merged_reference_instances = 0
    preview_rows = []
    for row in rows:
        image = decode_ultrasound_image(str(ROOT / row["image_path"]), grayscale=True)
        ref = cv2.imread(str(ROOT / row["instance_path"]), cv2.IMREAD_UNCHANGED)
        if image is None or ref is None or ref.shape != image.shape or ref.dtype not in (np.uint8, np.uint16):
            raise ValueError(f"Missing or invalid source instance mask for {row['case_id']}.")
        ref_count = np.unique(ref[ref > 0]).size
        if ref_count != int(row["follicle_count"]):
            raise ValueError(f"Instance count does not match the manifest for {row['case_id']}.")

        tensor, gray, transform, _ = prep.preprocess_for_inference(image)
        mask = engine.predict_binary(tensor, post_process=True)
        source_mask = prep.inverse_letterbox_mask(mask, transform)
        mask_scores.append(cham_diem_danh_sach_mat_na(source_mask > 0, ref > 0))
        areas = np.bincount(ref.ravel())
        covered = np.bincount(ref[source_mask > 0], minlength=len(areas))
        coverage.extend((covered[1:][areas[1:] > 0] / areas[1:][areas[1:] > 0]).tolist())
        ref_padded, _ = prep.letterbox_resize((ref > 0).astype(np.uint8), la_mat_na=True)
        for method, analysis in (
            ("distance", separate_and_count_follicles(mask, return_instance_labels=True)),
            ("gradient", separate_and_count_follicles_gradient(mask, gray, return_instance_labels=True)),
            (
                "gradient_on_reference_mask",
                separate_and_count_follicles_gradient(ref_padded, gray, return_instance_labels=True),
            ),
        ):
            source_instances = prep.inverse_letterbox_mask(analysis["instance_labels_np"], transform)
            matched, _, _ = count_instance_matches(source_instances, ref)
            measurements[method].append((matched, analysis["count"], ref_count))
            if contact_sheet and method == "gradient":
                tiles = []
                for label, labels in (
                    ("Source", None),
                    ("Reference instances", ref),
                    ("Model mask", source_mask),
                    ("Watershed regions", source_instances),
                ):
                    tile = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
                    if labels is not None:
                        palette = np.random.default_rng(15).integers(
                            70, 255, (int(labels.max()) + 1, 3), dtype=np.uint8
                        )
                        active = labels > 0
                        tile[active] = cv2.addWeighted(tile, 0.4, palette[labels], 0.6, 0)[active]
                    tile = cv2.resize(tile, (300, 300), interpolation=cv2.INTER_AREA)
                    tile = cv2.copyMakeBorder(tile, 25, 1, 1, 1, cv2.BORDER_CONSTANT)
                    cv2.putText(tile, label, (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (255, 255, 255), 1)
                    tiles.append(tile)
                header = np.zeros((24, sum(tile.shape[1] for tile in tiles), 3), dtype=np.uint8)
                cv2.putText(
                    header,
                    f"{row['case_id']} | matched {matched}/{ref_count}",
                    (6, 16),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.42,
                    (255, 255, 255),
                    1,
                )
                preview_rows.append(np.vstack((header, np.hstack(tiles))))
            if method == "gradient":
                merged = {}
                for ref_id in np.flatnonzero(areas[1:]) + 1:
                    intersections = np.bincount(source_instances[ref == ref_id])
                    for region_id in np.flatnonzero(intersections[1:] >= 0.5 * areas[ref_id]) + 1:
                        merged.setdefault(region_id, set()).add(ref_id)
                merged_reference_instances += len(set().union(*(ids for ids in merged.values() if len(ids) > 1)))

    if contact_sheet and not cv2.imwrite(str(contact_sheet), np.vstack(preview_rows)):
        raise OSError(f"Could not write contact sheet: {contact_sheet}")

    report = {
        "split": str(split_csv),
        "checkpoint_sha256": engine.model_checksum,
        "images": len(rows),
        "clinical_validation": False,
        "reference_patient_ids_present": sum(bool((row.get("patient_id") or "").strip()) for row in rows),
        "reference_instances_without_model_overlap": sum(value == 0 for value in coverage),
        "reference_instances_below_50_percent_model_coverage": sum(value < 0.5 for value in coverage),
        "reference_instances_sharing_a_predicted_region_at_half_coverage": merged_reference_instances,
        "matching_iou": MATCH_IOU,
        "mask_dice_mean": fmean(score["dice"] for score in mask_scores),
        "mask_iou_mean": fmean(score["iou"] for score in mask_scores),
        "methods": {},
    }
    for method, counts in measurements.items():
        matches = sum(matched for matched, _, _ in counts)
        predicted = sum(n_pred for _, n_pred, _ in counts)
        reference = sum(n_ref for _, _, n_ref in counts)
        errors = [n_pred - n_ref for _, n_pred, n_ref in counts]
        report["methods"][method] = {
            "matched_instances": matches,
            "predicted_instances": predicted,
            "reference_instances": reference,
            "count_mae": fmean(abs(error) for error in errors),
            "images_undercounted": sum(error < 0 for error in errors),
            "images_overcounted": sum(error > 0 for error in errors),
            "instance_precision": matches / predicted if predicted else None,
            "instance_recall": matches / reference if reference else None,
        }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split_csv", type=Path, help="Split manifest with source instance masks and reference counts")
    parser.add_argument("--model-manifest", type=Path, default=ROOT / "evaluation/selected_model.json")
    parser.add_argument("--contact-sheet", type=Path, help="Optional PNG of source and mask comparisons")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.split_csv, args.model_manifest, args.contact_sheet), indent=2))
