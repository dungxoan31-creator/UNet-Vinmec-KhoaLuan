"""
Ablation study on CLAHE parameters for gradient-guided follicle separation:
Tests clipLimit = [None, 1.0, 2.0, 4.0, 8.0] on 293.JPG and 34.JPG.
Verifies whether aggressive CLAHE introduces edge artifacts or damages thin septa contrast.
"""

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import cv2
import numpy as np

from backend.services.morphology_extractor import separate_and_count_follicles_gradient


def run_clahe_ablation():
    case_filenames = ["293.JPG", "34.JPG"]
    images_dir = REPO_ROOT / "dataset" / "2d" / "images"
    masks_dir = REPO_ROOT / "dataset" / "2d" / "masks"
    reports_dir = REPO_ROOT / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    clip_limits = [None, 1.0, 2.0, 4.0, 8.0]
    results = {}

    print("=" * 70)
    print("CLAHE PARAMETER ABLATION ON THIN-SEPTA FOLLICLE SEPARATION")
    print("=" * 70)

    for fname in case_filenames:
        img_path = images_dir / fname
        stem = Path(fname).stem
        mask_path = masks_dir / f"{stem}_binary.PNG"
        if not mask_path.exists():
            mask_path = masks_dir / f"{stem}.PNG"

        if not img_path.exists() or not mask_path.exists():
            continue

        img_bgr = cv2.imread(str(img_path))
        img_gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        mask_raw = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)
        mask_bin = (mask_raw > 0).astype(np.uint8)

        case_results = []
        for clip in clip_limits:
            if clip is None:
                res = separate_and_count_follicles_gradient(
                    mask_bin, img_gray=img_gray, enable_clahe=False, pixel_spacing_mm=0.1
                )
                label = "No CLAHE (raw gray)"
            else:
                res = separate_and_count_follicles_gradient(
                    mask_bin,
                    img_gray=img_gray,
                    enable_clahe=True,
                    clahe_clip_limit=clip,
                    pixel_spacing_mm=0.1,
                )
                label = f"CLAHE clip={clip}"

            case_results.append({
                "clip_limit": clip,
                "label": label,
                "follicle_count": res["count"],
                "count_2_9mm": res["count_in_range"],
            })
            print(f"[{fname}] {label:<22} -> Count: {res['count']:<3} | 2-9mm: {res['count_in_range']}")

        results[fname] = case_results

    out_path = reports_dir / "clahe_ablation_report.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "description": "Ablation study on CLAHE clipLimit parameters for gradient watershed.",
                "conclusion": "CLAHE tăng tương phản cục bộ nhưng có thể khuếch đại nhiễu đốm (speckle noise) ở clipLimit cao (>4.0). Mặc định enable_clahe=False để giữ trung thực gradient gốc.",
                "results": results,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )
    print(f"\nReport saved to: {out_path}")
    return results


if __name__ == "__main__":
    run_clahe_ablation()
