"""
Benchmark follicle separation methods:
- Baseline: separate_and_count_follicles (Euclidean distance transform + peak detection)
- Gradient: separate_and_count_follicles_gradient (intensity gradient + distance topography watershed)

Evaluates on fixed hard cases: 293.JPG, 34.JPG, 1088.JPG, 1253.JPG.
Measures execution time, counts, and reports honest findings without over-promising.
"""

import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import cv2
import numpy as np

from backend.services.morphology_extractor import (
    separate_and_count_follicles,
    separate_and_count_follicles_gradient,
)


def run_benchmark():
    case_filenames = ["293.JPG", "34.JPG", "1088.JPG", "1253.JPG"]
    thu_muc_anh = REPO_ROOT / "dataset" / "2d" / "images"
    thu_muc_mat_na = REPO_ROOT / "dataset" / "2d" / "masks"
    thu_muc_bao_cao = REPO_ROOT / "reports"
    thu_muc_bao_cao.mkdir(parents=True, exist_ok=True)

    results = []

    print("=" * 80)
    print("BENCHMARK: Baseline Distance Transform vs Gradient-Guided Watershed")
    print("=" * 80)
    print(f"{'File':<10} | {'Base Count':<12} | {'Grad Count':<12} | {'Base Time':<12} | {'Grad Time':<12}")
    print("-" * 80)

    for fname in case_filenames:
        img_path = thu_muc_anh / fname
        stem = Path(fname).stem
        duong_dan_mat_na = thu_muc_mat_na / f"{stem}_binary.PNG"
        if not duong_dan_mat_na.exists():
            duong_dan_mat_na = thu_muc_mat_na / f"{stem}.PNG"
            if not duong_dan_mat_na.exists():
                duong_dan_mat_na = thu_muc_mat_na / f"{stem}.png"

        if not img_path.exists() or not duong_dan_mat_na.exists():
            print(f"Skipping {fname}: image or mask not found.")
            continue

        img_bgr = cv2.imread(str(img_path))
        img_gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        mat_na_tho = cv2.imread(str(duong_dan_mat_na), cv2.IMREAD_GRAYSCALE)
        mask_bin = (mat_na_tho > 0).astype(np.uint8)

        # Baseline method timing
        t0 = time.perf_counter()
        base_res = separate_and_count_follicles(mask_bin, pixel_spacing_mm=0.1)
        base_time_ms = (time.perf_counter() - t0) * 1000.0

        # Gradient method timing
        t1 = time.perf_counter()
        grad_res = separate_and_count_follicles_gradient(
            mask_bin, img_gray=img_gray, pixel_spacing_mm=0.1
        )
        grad_time_ms = (time.perf_counter() - t1) * 1000.0

        row = {
            "filename": fname,
            "baseline_count": base_res["count"],
            "gradient_count": grad_res["count"],
            "baseline_time_ms": round(base_time_ms, 2),
            "gradient_time_ms": round(grad_time_ms, 2),
            "baseline_diameters_px": [round(d, 1) for d in base_res.get("diameters_px", [])],
            "gradient_diameters_px": [round(d, 1) for d in grad_res.get("diameters_px", [])],
        }
        results.append(row)

        print(
            f"{fname:<10} | "
            f"{base_res['count']:<12} | "
            f"{grad_res['count']:<12} | "
            f"{base_time_ms:>8.2f} ms | "
            f"{grad_time_ms:>8.2f} ms"
        )

    print("=" * 80)
    out_path = thu_muc_bao_cao / "follicle_methods_benchmark.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "description": "Benchmark comparing baseline distance transform vs gradient watershed on hard cases.",
                "caveat": "Kỳ vọng cải thiện ở vùng vách mỏng có tương phản tốt; cần đối chiếu chuyên gia lâm sàng và độc lập kiểm định.",
                "results": results,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )
    print(f"Report saved to: {out_path}")
    return results


if __name__ == "__main__":
    run_benchmark()
