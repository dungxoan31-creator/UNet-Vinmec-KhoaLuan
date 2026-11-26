"""Evaluate watershed follicle separation against confirmed instance masks.

The reference semantic mask is the input, so this isolates the separation/placement
step from segmentation-model error. Parameters are chosen on train+val only; the
test split is scored once with the chosen parameters.
"""

import argparse
import csv
import itertools
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

from backend.services.morphology_extractor import (
    separate_and_count_follicles,
    separate_and_count_follicles_gradient,
)

SPLITS = Path("dataset/processed_pcos_follicles/splits")
IOU_MATCH = 0.5


def _load(split_csv: Path) -> list[dict]:
    cases = []
    for row in csv.DictReader(open(split_csv, encoding="utf-8")):
        image = cv2.imread(row["image_path"], cv2.IMREAD_GRAYSCALE)
        mask = cv2.imread(row["mask_path"], cv2.IMREAD_UNCHANGED)
        instances = cv2.imread(row["instance_path"], cv2.IMREAD_UNCHANGED)
        if image is None or mask is None or instances is None:
            raise FileNotFoundError(row["case_id"])
        cases.append({"id": row["case_id"], "image": image, "mask": mask, "gt": instances})
    return cases


def _score_case(case: dict, gradient: bool, **params) -> dict:
    if gradient:
        result = separate_and_count_follicles_gradient(
            case["mask"], img_gray=case["image"], return_instance_labels=True, **params
        )
    else:
        result = separate_and_count_follicles(case["mask"], return_instance_labels=True, **params)
    pred, gt = result["instance_labels_np"], case["gt"]
    gt_ids = [int(i) for i in np.unique(gt) if i]
    pr_ids = [int(i) for i in np.unique(pred) if i]
    iou = np.zeros((len(pr_ids), len(gt_ids)))
    for a, p in enumerate(pr_ids):
        pm = pred == p
        for b, g in enumerate(gt_ids):
            gm = gt == g
            inter = np.count_nonzero(pm & gm)
            if inter:
                iou[a, b] = inter / np.count_nonzero(pm | gm)
    matched = {}
    if iou.size:
        for a, b in zip(*linear_sum_assignment(-iou), strict=True):
            if iou[a, b] >= IOU_MATCH:
                matched[pr_ids[a]] = gt_ids[b]
    inside_centroid = inside_inner = 0
    flagged = flagged_unmatched = 0
    for item in result["items"]:
        gid = matched.get(item["id"])
        cx, cy = (int(round(v)) for v in item["center"])
        ix, iy = (int(round(v)) for v in item["inner_center"])
        # The point must fall inside the reference follicle this region was matched to.
        inside_centroid += gid is not None and gt[cy, cx] == gid
        inside_inner += gid is not None and gt[iy, ix] == gid
        if item["low_solidity"]:
            flagged += 1
            flagged_unmatched += item["id"] not in matched
    return {
        "tp": len(matched), "pred": len(pr_ids), "gt": len(gt_ids),
        "count_err": len(pr_ids) - len(gt_ids),
        "inside_centroid": int(inside_centroid), "inside_inner": int(inside_inner),
        "flagged": flagged, "flagged_unmatched": flagged_unmatched,
    }


def _aggregate(rows: list[dict]) -> dict:
    tp, pred, gt = (sum(r[k] for r in rows) for k in ("tp", "pred", "gt"))
    precision, recall = tp / max(pred, 1), tp / max(gt, 1)
    errors = np.array([r["count_err"] for r in rows])
    return {
        "cases": len(rows), "reference_follicles": gt, "predicted_regions": pred,
        "precision": round(precision, 4), "recall": round(recall, 4),
        "f1": round(2 * precision * recall / max(precision + recall, 1e-9), 4),
        "count_mae": round(float(np.abs(errors).mean()), 3), "count_bias": round(float(errors.mean()), 3),
        "count_exact_rate": round(float((errors == 0).mean()), 4),
        "matched_with_centroid_inside": round(sum(r["inside_centroid"] for r in rows) / max(tp, 1), 4),
        "matched_with_inner_center_inside": round(sum(r["inside_inner"] for r in rows) / max(tp, 1), 4),
        "low_solidity_regions": sum(r["flagged"] for r in rows),
        "low_solidity_unmatched_rate": round(
            sum(r["flagged_unmatched"] for r in rows) / max(sum(r["flagged"] for r in rows), 1), 4
        ),
    }


def _evaluate(cases: list[dict], gradient: bool = False, **params) -> dict:
    return _aggregate([_score_case(c, gradient, **params) for c in cases])


def _predicted_masks(cases: list[dict], checkpoint: Path, threshold: float = 0.4) -> list[dict]:
    """Replace each reference mask by the follicle model's prediction, mapped back to source size."""
    import segmentation_models_pytorch as smp
    import torch

    from backend.services.preprocessor import UltrasoundPreprocessor

    gray_mean, gray_std = 0.449, 0.226  # same normalisation as ai_training/train_model_a_follicles.py
    pre = UltrasoundPreprocessor(target_size=(512, 512))
    model = smp.UnetPlusPlus(
        encoder_name="resnet34", encoder_weights=None, in_channels=1, classes=1,
        activation=None, decoder_attention_type="scse",
    )
    model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True), strict=True)
    model.eval()
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    out = []
    for case in cases:
        padded, transform = pre.letterbox_resize(case["image"])
        tensor = (clahe.apply(padded).astype(np.float32) / 255.0 - gray_mean) / gray_std
        with torch.inference_mode():
            prob = torch.sigmoid(model(torch.from_numpy(tensor)[None, None]))[0, 0].numpy()
        mask = pre.inverse_letterbox_mask((prob >= threshold).astype(np.uint8), transform)
        out.append({**case, "mask": mask})
    return out


def _end_to_end(checkpoint: Path) -> dict:
    """Parameters are chosen on val only; test is scored once."""
    val = _predicted_masks(_load(SPLITS / "val.csv"), checkpoint)
    test = _predicted_masks(_load(SPLITS / "test.csv"), checkpoint)
    grid = [
        {"min_saddle_depth_px": d, "min_area_px": a}
        for d, a in itertools.product((1.0, 2.0, 3.0, 4.0), (12, 40, 80))
    ]
    val_scores = [{"params": p, **_evaluate(val, **p)} for p in grid]
    best = max(val_scores, key=lambda s: s["f1"])
    baseline = {"min_saddle_depth_px": 2.0, "min_area_px": 12}
    return {
        "input": "follicle model prediction (threshold 0.4), inverse-letterboxed to source size",
        "checkpoint": str(checkpoint),
        "selection": "best F1 on val; test scored once",
        "val_grid": val_scores,
        "chosen_params": best["params"],
        "test_with_current_defaults": _evaluate(test, **baseline),
        "test_with_chosen_params": _evaluate(test, **best["params"]),
        "test_gradient_with_current_defaults": _evaluate(test, gradient=True, **baseline),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, help="score on model predictions instead of reference masks")
    args = parser.parse_args()
    if args.checkpoint:
        report = {"purpose": "FOLLICLE_SEPARATION_END_TO_END", "iou_match_threshold": IOU_MATCH, **_end_to_end(args.checkpoint)}
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps({k: v for k, v in report.items() if k != "val_grid"}, indent=2))
        return

    fit = _load(SPLITS / "train.csv") + _load(SPLITS / "val.csv")
    test = _load(SPLITS / "test.csv")
    grid = [
        {"min_saddle_depth_px": d, "min_area_px": a}
        for d, a in itertools.product((1.0, 1.5, 2.0, 3.0, 4.0), (6, 12, 20, 40))
    ]
    fit_scores = [{"params": p, **_evaluate(fit, **p)} for p in grid]
    best = max(fit_scores, key=lambda s: s["f1"])
    baseline = {"min_saddle_depth_px": 2.0, "min_area_px": 12}
    report = {
        "purpose": "FOLLICLE_SEPARATION_EVALUATION",
        "input": "reference semantic mask; isolates separation/placement from model error",
        "iou_match_threshold": IOU_MATCH,
        "selection": "best F1 on train+val; test scored once",
        "fit_split_grid": fit_scores,
        "chosen_params": best["params"],
        "test_with_current_defaults": _evaluate(test, **baseline),
        "test_with_chosen_params": _evaluate(test, **best["params"]),
        "test_gradient_with_current_defaults": _evaluate(test, gradient=True, **baseline),
    }
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "fit_split_grid"}, indent=2))


if __name__ == "__main__":
    main()
