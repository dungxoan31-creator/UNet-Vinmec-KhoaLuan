"""
Specialized inspection script for Polycystic Ovaries (PCOS/PCOM) and Multilocular Cysts:
1. Scans normal ovaries and multilocular cystadenomas to find cases with the most follicles/locules.
2. Runs the trained U-Net++ ResNet34 scSE model.
3. Compares AI detected follicles with ground truth.
4. Generates a clinical summary for doctors.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import json

import cv2
import numpy as np

from backend.app.config import model_registry, preprocessor
from backend.services.morphology_extractor import separate_and_count_follicles


def main():
    manifest_path = REPO_ROOT / "dataset" / "external_manifest_vinmec.json"
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    samples = manifest_data.get("samples", [])

    print(f"Tổng số mẫu trong manifest: {len(samples)}")

    # Lọc các ca buồng trứng bình thường (chứa nang noãn) và u nang đa thùy
    polycystic_candidates = []

    for s in samples:
        cat = s.get("global_category", "")
        # Lấy normal_ovary (buồng trứng bình thường / nang noãn), mucinous_cystadenoma (đa thùy), serous_cystadenoma
        if cat in ("normal_ovary", "mucinous_cystadenoma", "serous_cystadenoma", "chocolate_cyst"):
            fname = Path(s["image_path"]).name
            mname = Path(s["mask_path"]).name
            mstem = Path(s["mask_path"]).stem
            img_path = REPO_ROOT / "dataset" / "2d" / "images" / fname
            mask_bin_path = REPO_ROOT / "dataset" / "2d" / "masks" / f"{mstem}_binary.PNG"
            mask_path = mask_bin_path if mask_bin_path.exists() else (REPO_ROOT / "dataset" / "2d" / "masks" / mname)

            if not img_path.exists() or not mask_path.exists():
                continue

            mask = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)
            if mask is None or mask.sum() == 0:
                continue

            mask_bin = (mask > 0).astype(np.uint8)
            res = separate_and_count_follicles(mask_bin, pixel_spacing_mm=0.1)

            polycystic_candidates.append(
                {
                    "sample_id": s["sample_id"],
                    "filename": img_path.name,
                    "img_path": img_path,
                    "mask_path": mask_path,
                    "category": cat,
                    "gt_follicles": res["count"],
                    "gt_pcos": res["count_in_range"],
                    "gt_diameters": res["diameters_mm"] or [],
                }
            )

    # Sắp xếp theo số lượng nang giảm dần
    polycystic_candidates.sort(key=lambda x: x["gt_follicles"], reverse=True)

    print("\n" + "=" * 95)
    print(
        f"{'Top':<4} | {'File':<10} | {'Bệnh cảnh':<22} | {'GT Nang':<10} | {'GT Nang 2-9mm':<15} | {'Kích thước GT (mm)'}"
    )
    print("=" * 95)
    for idx, c in enumerate(polycystic_candidates[:12], 1):
        diams = ", ".join(f"{d:.1f}" for d in c["gt_diameters"][:5])
        if len(c["gt_diameters"]) > 5:
            diams += "..."
        print(
            f"{idx:<4} | {c['filename']:<10} | {c['category']:<22} | {c['gt_follicles']:<10} | {c['gt_pcos']:<15} | [{diams}]"
        )
    print("=" * 95)

    # Chạy AI Inference trên Top các ca có nhiều nang nhất
    primary_ad = model_registry.lay_bo_chuyen_doi_chinh()
    print(f"\nMô hình AI phục vụ: {primary_ad.architecture}")
    print("Chạy AI U-Net++ ResNet34 scSE trên top 8 ca đa nang / nhiều nang noãn:")

    ai_results = []
    for c in polycystic_candidates[:8]:
        img_bgr = cv2.imread(str(c["img_path"]))
        if img_bgr is None:
            continue

        tensor, padded_gray, transform_params, _ = preprocessor.preprocess(img_bgr)
        scale = float(transform_params.get("scale", 1.0))

        ai_res = model_registry.predict(
            tensor,
            padded_gray,
            pixel_spacing_mm=0.1,
            scale=scale,
        )

        meas = ai_res["measurements"]
        foll = meas.get("follicles", {})
        f_items = foll.get("items", [])

        ai_results.append(
            {
                "filename": c["filename"],
                "category": c["category"],
                "gt_follicles": c["gt_follicles"],
                "gt_pcos": c["gt_pcos"],
                "ai_follicles": foll.get("count", 0),
                "ai_pcos": foll.get("count_in_range", 0),
                "ai_total_lesions": meas.get("total_lesions", 0),
                "ai_diameters": [item["diameter_mm"] for item in f_items if item.get("diameter_mm")],
            }
        )

    print("\n" + "=" * 105)
    print(
        f"{'File':<10} | {'Bệnh cảnh':<22} | {'GT Nang':<10} | {'AI Nang':<10} | {'GT PCOS(2-9mm)':<16} | {'AI PCOS(2-9mm)':<16} | {'AI Khối tách'}"
    )
    print("=" * 105)
    for r in ai_results:
        print(
            f"{r['filename']:<10} | {r['category']:<22} | {r['gt_follicles']:<10} | "
            f"{r['ai_follicles']:<10} | {r['gt_pcos']:<16} | {r['ai_pcos']:<16} | "
            f"{r['ai_total_lesions']} khối"
        )
    print("=" * 105)


if __name__ == "__main__":
    main()
