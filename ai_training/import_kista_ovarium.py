"""
Preprocess and standardize Ovarian Cyst (Kista Ovarium) COCO dataset for U-Net++ training.
Filters kista annotations, renders 8-bit binary masks, computes SHA-256 hashes,
and generates leak-free split CSVs.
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
    extract_patient_id_from_filename,
    render_polygons_to_masks,
)
from backend.core.image_utils import is_within_decoded_image_limit

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

SRC_DATASET_DIR = ROOT / "dataset" / "deteksi_kista_ovarium.v3i.coco-segmentation"
OUT_DATASET_DIR = ROOT / "dataset" / "processed_kista_ovarium"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def process_kista_split(
    split_name: str,
    src_split_dir: Path,
    out_dir: Path,
    min_area_px: int = 20,
) -> list[dict[str, Any]]:
    coco_json_path = src_split_dir / "_annotations.coco.json"
    if not coco_json_path.is_file():
        raise FileNotFoundError(f"Missing COCO annotation: {coco_json_path}")

    with open(coco_json_path, encoding="utf-8") as f:
        coco_data = json.load(f)

    # Map image_id -> list of polygon annotations
    img_kistas: dict[int, list[list[float]]] = {}
    total_anns = 0
    for ann in coco_data.get("annotations", []):
        seg = ann.get("segmentation")
        if isinstance(seg, list):
            for poly in seg:
                if isinstance(poly, list) and len(poly) >= 6:
                    img_kistas.setdefault(ann["image_id"], []).append(poly)
                    total_anns += 1

    logger.info("Split %s: found %d kista annotations across %d images", split_name, total_anns, len(img_kistas))

    out_images = out_dir / "images"
    out_masks = out_dir / "masks"
    out_images.mkdir(parents=True, exist_ok=True)
    out_masks.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, Any]] = []
    img_lookup = {im["id"]: im for im in coco_data.get("images", [])}

    for img_id, polygons in img_kistas.items():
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

        semantic_mask, _, valid_count = render_polygons_to_masks(polygons, height=h, width=w, min_area_px=min_area_px)
        if valid_count == 0 or np.sum(semantic_mask) == 0:
            continue

        clean_stem = f"{split_name}_{Path(file_name).stem}"
        clean_stem = "".join(c if (c.isalnum() or c in "_-") else "_" for c in clean_stem)

        dest_img_path = out_images / f"{clean_stem}.png"
        dest_mask_path = out_masks / f"{clean_stem}_mask.png"

        raw_bgr = cv2.imread(str(src_img_path), cv2.IMREAD_COLOR)
        if raw_bgr is not None:
            cv2.imwrite(str(dest_img_path), raw_bgr)
        else:
            continue

        cv2.imwrite(str(dest_mask_path), semantic_mask)

        img_hash = sha256_file(dest_img_path)
        mask_hash = sha256_file(dest_mask_path)
        patient_id = extract_patient_id_from_filename(clean_stem)

        records.append(
            {
                "case_id": clean_stem,
                "patient_id": patient_id,
                "image_path": str(dest_img_path.relative_to(ROOT)).replace("\\", "/"),
                "mask_path": str(dest_mask_path.relative_to(ROOT)).replace("\\", "/"),
                "kista_count": valid_count,
                "width": w,
                "height": h,
                "image_sha256": img_hash,
                "mask_sha256": mask_hash,
                "dataset_key": "deteksi_kista_ovarium_v3",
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
        split_records = process_kista_split(split, src_dir, OUT_DATASET_DIR)
        all_records[split] = split_records
        hashes_by_split[split] = {r["image_sha256"] for r in split_records}

    train_val_overlap = hashes_by_split["train"] & hashes_by_split["valid"]
    train_test_overlap = hashes_by_split["train"] & hashes_by_split["test"]

    fieldnames = [
        "case_id",
        "patient_id",
        "image_path",
        "mask_path",
        "kista_count",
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
        "dataset_name": "deteksi_kista_ovarium_v3_standardized",
        "target": "ovarian_cyst_lesion",
        "split_counts": {k: len(v) for k, v in all_records.items()},
        "total_kistas": {k: sum(r["kista_count"] for r in v) for k, v in all_records.items()},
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
