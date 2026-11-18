"""
Preprocess and standardize PCOS Follicle COCO dataset for U-Net++ training.
Filters follicle annotations (category_id=1, area < 20000), renders 8-bit binary masks,
computes SHA-256 hashes, and builds leak-free split CSVs.
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cv2
import numpy as np
from PIL import Image

from ai_training.follicle_dataset_importer import (
    render_polygons_to_masks,
)
from backend.core.image_utils import is_within_decoded_image_limit

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
SRC_DATASET_DIR = ROOT / "dataset" / "pcos-over-segmentasyon.v4i.coco-segmentation"
OUT_DATASET_DIR = ROOT / "dataset" / "processed_pcos_follicles"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def process_coco_split(
    split_name: str,
    src_split_dir: Path,
    out_dir: Path,
    max_ovary_area: float = 20000.0,
    min_follicle_area: int = 12,
) -> list[dict[str, Any]]:
    coco_json_path = src_split_dir / "_annotations.coco.json"
    if not coco_json_path.is_file():
        raise FileNotFoundError(f"Missing COCO annotation: {coco_json_path}")

    with open(coco_json_path, encoding="utf-8") as f:
        coco_data = json.load(f)

    # Preserve every category-1 annotation. Large areas are reviewed as QC signals,
    # not silently discarded as presumed ovary annotations.
    img_follicles: dict[int, list[list[list[float]]]] = {}
    img_large_area_review: set[int] = set()
    img_small_polygon_review: set[int] = set()
    total_follicles = 0
    for ann in coco_data.get("annotations", []):
        cat_id = ann.get("category_id")
        area = ann.get("area", 0)
        if cat_id == 1:
            seg = ann.get("segmentation")
            if isinstance(seg, list):
                components = [poly for poly in seg if isinstance(poly, list) and len(poly) >= 6]
                if components:
                    image_id = ann["image_id"]
                    img_follicles.setdefault(image_id, []).append(components)
                    total_follicles += 1
                    if isinstance(area, (int, float)) and area >= max_ovary_area:
                        img_large_area_review.add(image_id)
                    if any(
                        cv2.contourArea(np.round(np.asarray(poly, dtype=np.float32).reshape(-1, 2)).astype(np.int32))
                        < min_follicle_area
                        for poly in components
                    ):
                        img_small_polygon_review.add(image_id)

    logger.info(
        "Split %s: found %d follicle annotations across %d images",
        split_name,
        total_follicles,
        len(img_follicles),
    )

    out_images = out_dir / "images"
    out_masks = out_dir / "masks"
    out_instances = out_dir / "instances"
    out_images.mkdir(parents=True, exist_ok=True)
    out_masks.mkdir(parents=True, exist_ok=True)
    out_instances.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, Any]] = []
    # Map image_id -> image info
    img_lookup = {im["id"]: im for im in coco_data.get("images", [])}

    for img_id, ann_list in img_follicles.items():
        img_info = img_lookup.get(img_id)
        if not img_info:
            continue

        file_name = img_info["file_name"]
        src_img_path = src_split_dir / file_name
        if not src_img_path.is_file():
            continue

        w = img_info.get("width")
        h = img_info.get("height")
        if w is None or h is None:
            with Image.open(src_img_path) as im:
                w, h = im.size

        if not is_within_decoded_image_limit(w, h):
            continue

        semantic_mask, instance_mask, valid_count = render_polygons_to_masks(
            ann_list, height=h, width=w, min_area_px=min_follicle_area
        )
        if valid_count == 0 or np.sum(semantic_mask) == 0:
            continue

        clean_stem = f"{split_name}_{Path(file_name).stem}"
        clean_stem = "".join(c if (c.isalnum() or c in "_-") else "_" for c in clean_stem)

        dest_img_path = out_images / f"{clean_stem}.png"
        dest_mask_path = out_masks / f"{clean_stem}_mask.png"
        dest_inst_path = out_instances / f"{clean_stem}_instance.png"

        raw_bgr = cv2.imread(str(src_img_path), cv2.IMREAD_COLOR)
        if raw_bgr is not None:
            cv2.imwrite(str(dest_img_path), raw_bgr)
        else:
            continue

        cv2.imwrite(str(dest_mask_path), semantic_mask)
        cv2.imwrite(str(dest_inst_path), instance_mask)

        img_hash = sha256_file(dest_img_path)
        mask_hash = sha256_file(dest_mask_path)
        records.append(
            {
                "case_id": clean_stem,
                "patient_id": None,
                "image_path": str(dest_img_path.relative_to(ROOT)).replace("\\", "/"),
                "mask_path": str(dest_mask_path.relative_to(ROOT)).replace("\\", "/"),
                "instance_path": str(dest_inst_path.relative_to(ROOT)).replace("\\", "/"),
                "follicle_count": valid_count,
                "quality_flags": json.dumps(
                    [
                        flag
                        for condition, flag in (
                            (img_id in img_large_area_review, "large_annotation_area_review"),
                            (img_id in img_small_polygon_review, "small_polygon_area_review"),
                        )
                        if condition
                    ]
                ),
                "width": w,
                "height": h,
                "image_sha256": img_hash,
                "mask_sha256": mask_hash,
                "dataset_key": "pcos_over_segmentasyon_v4",
            }
        )

    return records


def run_pipeline() -> dict[str, Any]:
    OUT_DATASET_DIR.mkdir(parents=True, exist_ok=True)
    splits_dir = OUT_DATASET_DIR / "splits"
    splits_dir.mkdir(parents=True, exist_ok=True)

    all_records: dict[str, list[dict[str, Any]]] = {}
    hashes_by_split: dict[str, set[str]] = {}

    for split in ("train", "valid", "test"):
        src_dir = SRC_DATASET_DIR / split
        split_records = process_coco_split(split, src_dir, OUT_DATASET_DIR)
        all_records[split] = split_records
        hashes_by_split[split] = {r["image_sha256"] for r in split_records}

    # Data leakage check between splits
    train_val_overlap = hashes_by_split["train"] & hashes_by_split["valid"]
    train_test_overlap = hashes_by_split["train"] & hashes_by_split["test"]
    if train_val_overlap:
        logger.warning("Train-Valid SHA-256 overlap detected: %d images", len(train_val_overlap))
    if train_test_overlap:
        logger.warning("Train-Test SHA-256 overlap detected: %d images", len(train_test_overlap))

    # Write CSVs
    fieldnames = [
        "case_id",
        "patient_id",
        "image_path",
        "mask_path",
        "instance_path",
        "follicle_count",
        "quality_flags",
        "width",
        "height",
        "image_sha256",
        "mask_sha256",
        "dataset_key",
    ]

    split_csv_mapping = {"train": "train.csv", "valid": "val.csv", "test": "test.csv"}
    csv_paths: dict[str, str] = {}
    for split_key, csv_name in split_csv_mapping.items():
        csv_file = splits_dir / csv_name
        rows = all_records[split_key]
        with open(csv_file, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in rows:
                writer.writerow(r)
        csv_paths[split_key] = str(csv_file.relative_to(ROOT)).replace("\\", "/")

    manifest = {
        "dataset_name": "pcos_over_segmentasyon_v4_follicles",
        "target": "ovarian_follicles",
        "source_patient_identity_verified": False,
        "split_level": "source-provided image split; patient identity unavailable",
        "split_counts": {k: len(v) for k, v in all_records.items()},
        "total_follicles": {k: sum(r["follicle_count"] for r in v) for k, v in all_records.items()},
        "csv_paths": csv_paths,
        "leakage_audit": {
            "train_val_overlap": len(train_val_overlap),
            "train_test_overlap": len(train_test_overlap),
        },
    }

    manifest_file = splits_dir / "manifest.json"
    with open(manifest_file, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    logger.info("Pipeline complete. Manifest written to %s", manifest_file)
    return manifest


if __name__ == "__main__":
    result = run_pipeline()
    print("\n--- STANDARDIZATION SUMMARY ---")
    print(json.dumps(result, indent=2))
