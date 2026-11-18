"""
Standardize and import PCOS Semantic Segmentation dataset (PNG masks) for U-Net++.
Reads train/valid/test splits from 'dataset/Pcos dataset.v5i.png-mask-semantic',
binarizes masks (pixels > 0), computes SHA-256 hashes, and outputs standardized splits.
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

import cv2  # noqa: E402
import numpy as np  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

SRC_DATASET_DIR = ROOT / "dataset" / "Pcos dataset.v5i.png-mask-semantic"
OUT_DATASET_DIR = ROOT / "dataset" / "processed_pcos_semantic"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def process_semantic_split(split_name: str, src_split_dir: Path, out_dir: Path) -> list[dict[str, Any]]:
    out_images = out_dir / "images"
    out_masks = out_dir / "masks"
    out_images.mkdir(parents=True, exist_ok=True)
    out_masks.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, Any]] = []
    jpg_files = sorted(src_split_dir.glob("*.jpg"))

    logger.info("Processing split %s: found %d images", split_name, len(jpg_files))

    for img_path in jpg_files:
        mask_path = src_split_dir / f"{img_path.stem}_mask.png"
        if not mask_path.is_file():
            logger.warning("Missing mask for image %s", img_path.name)
            continue

        raw_bgr = cv2.imread(str(img_path), cv2.IMREAD_COLOR)
        if raw_bgr is None:
            logger.warning("Failed to read image %s", img_path.name)
            continue

        raw_mask = cv2.imread(str(mask_path), cv2.IMREAD_UNCHANGED)
        if raw_mask is None:
            logger.warning("Failed to read mask %s", mask_path.name)
            continue

        h, w = raw_bgr.shape[:2]
        # Binarize mask: pixels > 0 are foreground
        binary_mask = (raw_mask > 0).astype(np.uint8) * 255

        clean_stem = f"pcos_sem_{split_name}_{img_path.stem}"
        clean_stem = "".join(c if (c.isalnum() or c in "_-") else "_" for c in clean_stem)

        dest_img_path = out_images / f"{clean_stem}.png"
        dest_mask_path = out_masks / f"{clean_stem}_mask.png"

        cv2.imwrite(str(dest_img_path), raw_bgr)
        cv2.imwrite(str(dest_mask_path), binary_mask)

        img_hash = sha256_file(dest_img_path)
        mask_hash = sha256_file(dest_mask_path)

        records.append(
            {
                "case_id": clean_stem,
                "patient_id": clean_stem.split(".rf.")[0] if ".rf." in clean_stem else clean_stem,
                "image_path": str(dest_img_path.relative_to(ROOT)).replace("\\", "/"),
                "mask_path": str(dest_mask_path.relative_to(ROOT)).replace("\\", "/"),
                "width": w,
                "height": h,
                "image_sha256": img_hash,
                "mask_sha256": mask_hash,
                "dataset_source": "pcos_semantic",
            }
        )

    return records


def run_pipeline() -> dict[str, Any]:
    OUT_DATASET_DIR.mkdir(parents=True, exist_ok=True)
    splits_dir = OUT_DATASET_DIR / "splits"
    splits_dir.mkdir(parents=True, exist_ok=True)

    split_map = {
        "train": SRC_DATASET_DIR / "train",
        "val": SRC_DATASET_DIR / "valid",
        "test": SRC_DATASET_DIR / "test",
    }

    counts: dict[str, int] = {}
    fieldnames = [
        "case_id",
        "patient_id",
        "image_path",
        "mask_path",
        "width",
        "height",
        "image_sha256",
        "mask_sha256",
        "dataset_source",
    ]

    for split_key, src_dir in split_map.items():
        if not src_dir.is_dir():
            logger.warning("Directory does not exist: %s", src_dir)
            continue

        records = process_semantic_split(split_key, src_dir, OUT_DATASET_DIR)
        counts[split_key] = len(records)

        out_csv = splits_dir / f"{split_key}.csv"
        with out_csv.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(records)

        logger.info("Saved %d records to %s", len(records), out_csv)

    manifest = {
        "dataset_key": "pcos_dataset_v5_semantic",
        "description": "Standardized PCOS semantic segmentation masks (binary foreground)",
        "source_dir": str(SRC_DATASET_DIR),
        "split_counts": counts,
        "total_images": sum(counts.values()),
    }

    with (splits_dir / "manifest.json").open("w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    logger.info("Pipeline complete. Total records: %d", sum(counts.values()))
    return manifest


if __name__ == "__main__":
    run_pipeline()
