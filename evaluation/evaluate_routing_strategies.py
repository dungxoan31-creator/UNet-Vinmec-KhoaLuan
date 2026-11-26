"""Collect per-image outputs of the served PCOS classifier, lesion model and follicle model.

Validation splits only (lesion val 541, follicle val 45); test splits are never read here.
The serving preprocessing and engines are used unchanged so routing strategies can be
compared offline from one pass per image:

    .venv/Scripts/python.exe -B evaluation/evaluate_routing_strategies.py --out <features.json>
"""

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.core.dataset_paths import resolve_dataset_path  # noqa: E402
from backend.services.inference_engine import InferenceEngine  # noqa: E402
from backend.services.model_service import FollicleUNetAdapter  # noqa: E402
from backend.services.morphology_extractor import separate_and_count_follicles_gradient  # noqa: E402
from backend.services.pcos_classifier import pcos_classifier  # noqa: E402
from backend.services.preprocessor import UltrasoundPreprocessor  # noqa: E402
from evaluation.evaluate_follicle_separation import IOU_MATCH  # noqa: E402

LESION_VAL = ROOT / "ai_training/splits/unified_vinmec_clean_2026-10-06/val.csv"
FOLLICLE_VAL = ROOT / "dataset/processed_pcos_follicles/splits/val.csv"


def _dice(a: np.ndarray, b: np.ndarray) -> float | None:
    total = np.count_nonzero(a) + np.count_nonzero(b)
    return None if total == 0 else 2.0 * np.count_nonzero(a & b) / total


def _instance_match(pred: np.ndarray, gt: np.ndarray) -> int:
    from scipy.optimize import linear_sum_assignment

    pr_ids = [int(i) for i in np.unique(pred) if i]
    gt_ids = [int(i) for i in np.unique(gt) if i]
    if not pr_ids or not gt_ids:
        return 0
    iou = np.zeros((len(pr_ids), len(gt_ids)))
    for a, p in enumerate(pr_ids):
        pm = pred == p
        for b, g in enumerate(gt_ids):
            gm = gt == g
            inter = np.count_nonzero(pm & gm)
            if inter:
                iou[a, b] = inter / np.count_nonzero(pm | gm)
    rows, cols = linear_sum_assignment(-iou)
    return int(sum(iou[r, c] >= IOU_MATCH for r, c in zip(rows, cols, strict=True)))


def _lesion_engine() -> InferenceEngine:
    sel = json.loads((ROOT / "evaluation/selected_model.json").read_text(encoding="utf-8"))
    engine = InferenceEngine(
        duong_dan_trong_so_mo_hinh=ROOT / sel["checkpoint"],
        device="cpu",
        architecture=sel["architecture"],
        threshold=sel["threshold"],
        input_normalization=sel["input_normalization"],
        horizontal_flip_tta=sel["horizontal_flip_tta"],
        expected_checkpoint_sha256=sel["checkpoint_sha256"],
        model_version=sel["model_version"],
    )
    if not engine.la_mo_hinh_san_sang:
        raise RuntimeError("lesion checkpoint unavailable")
    return engine


def _run(engine, tensor, gray, scale, pre, transform):
    start = time.perf_counter()
    out = engine.run_inference(tensor, gray, scale=scale, use_gradient_watershed=True)
    ms = (time.perf_counter() - start) * 1000
    meas = out["measurements"]
    src_mask = pre.inverse_letterbox_mask(out["binary_mask_np"].astype(np.uint8), transform) > 0
    return out, meas, src_mask, ms


def collect(limit: int | None = None) -> list[dict]:
    pre = UltrasoundPreprocessor(target_size=(512, 512))
    lesion = _lesion_engine()
    follicle = FollicleUNetAdapter(device="cpu")
    if not follicle.tai_trong_so():
        raise RuntimeError("follicle checkpoint unavailable")

    cases = []
    for row in list(csv.DictReader(open(LESION_VAL, encoding="utf-8-sig")))[:limit]:
        cases.append(("lesion", row["case_id"], resolve_dataset_path(ROOT, row["image_path"]),
                      resolve_dataset_path(ROOT, row["mask_path"]), None))
    for row in list(csv.DictReader(open(FOLLICLE_VAL, encoding="utf-8")))[:limit]:
        cases.append(("follicle", row["case_id"], ROOT / row["image_path"], ROOT / row["mask_path"],
                      ROOT / row["instance_path"]))

    records = []
    for i, (kind, case_id, image_path, mask_path, instance_path) in enumerate(cases):
        color = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        gt_mask = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE) > 0
        start = time.perf_counter()
        pcos = pcos_classifier.predict(color)
        cls_ms = (time.perf_counter() - start) * 1000
        tensor, gray, transform, _ = pre.preprocess_for_inference(color)
        scale = float(transform.get("scale", 1.0))
        les_out, les_m, les_mask, les_ms = _run(lesion, tensor, gray, scale, pre, transform)
        fol_out, fol_m, fol_mask, fol_ms = _run(follicle.engine, tensor, gray, scale, pre, transform)
        rec = {
            "kind": kind, "case_id": case_id,
            "p_pcos": pcos.get("pcos_probability"), "pcos_status": pcos.get("status"),
            "lesion_regions": les_m["total_lesions"],
            "lesion_follicle_count": les_m["follicles"]["count"],
            "lesion_confidence": les_out["confidence_score"],
            "lesion_uncertainty": les_out["uncertainty"]["uncertainty_level"],
            "lesion_area_frac": float(les_mask.mean()),
            "follicle_regions": fol_m["total_lesions"],
            "follicle_count": fol_m["follicles"]["count"],
            "follicle_confidence": fol_out["confidence_score"],
            "follicle_area_frac": float(fol_mask.mean()),
            # Share of the lesion mask explained by follicle-model pixels.
            "lesion_covered_by_follicles": float(np.count_nonzero(les_mask & fol_mask) / max(np.count_nonzero(les_mask), 1)),
            "lesion_dice": _dice(les_mask, gt_mask), "follicle_dice": _dice(fol_mask, gt_mask),
            "gt_area_frac": float(gt_mask.mean()),
            "ms": {"classifier": round(cls_ms, 1), "lesion": round(les_ms, 1), "follicle": round(fol_ms, 1)},
        }
        # Per lesion-model component: how many follicle-model instances sit inside it and how much
        # of it the reference mask confirms. Distinguishes an outlined ovary from a real lesion.
        fol_labels = cv2.connectedComponents(fol_mask.astype(np.uint8))[1]
        n_les, les_labels, les_stats, _ = cv2.connectedComponentsWithStats(les_mask.astype(np.uint8))
        components = []
        for c in range(1, n_les):
            comp = les_labels == c
            inside = [v for v in np.unique(fol_labels[comp]) if v]
            components.append({
                "area_frac": float(les_stats[c, cv2.CC_STAT_AREA] / comp.size),
                "follicles_inside": int(len(inside)),
                "covered_by_follicles": float(np.count_nonzero(comp & fol_mask) / max(np.count_nonzero(comp), 1)),
                "gt_overlap": float(np.count_nonzero(comp & gt_mask) / max(np.count_nonzero(comp), 1)),
            })
        rec["lesion_components"] = components
        if instance_path is not None:
            gt_inst = cv2.imread(str(instance_path), cv2.IMREAD_UNCHANGED)
            src_gray = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
            rec["gt_count"] = int(len([v for v in np.unique(gt_inst) if v]))
            for name, mask in (("follicle", fol_mask), ("lesion", les_mask)):
                sep = separate_and_count_follicles_gradient(
                    mask.astype(np.uint8), img_gray=src_gray, return_instance_labels=True
                )
                labels = sep["instance_labels_np"]
                rec[f"{name}_inst_pred"] = int(len([v for v in np.unique(labels) if v]))
                rec[f"{name}_inst_tp"] = _instance_match(labels, gt_inst)
        records.append(rec)
        if i % 25 == 0:
            print(f"{i + 1}/{len(cases)} {kind} p={rec['p_pcos']}", flush=True)
    return records


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    records = collect(args.limit)
    args.out.write_text(json.dumps(records, indent=1), encoding="utf-8")
    print(f"wrote {len(records)} records to {args.out}")


if __name__ == "__main__":
    main()
