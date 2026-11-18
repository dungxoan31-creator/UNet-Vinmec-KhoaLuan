"""
Follicle Ultrasound Dataset Importer & Standardization Engine.
Converts external follicle datasets (Roboflow COCO, Polygon, FUID) into
strict 2-layer masks (Semantic & Instance) conforming to SPEC-MED-FOLLICLE-SEG-01.

Key Guarantees:
1. Exact coordinate registration (1:1 aspect ratio with original image).
2. Semantic Mask: 8-bit PNG, values in {0, 255}.
3. Instance Mask: 16-bit PNG (uint16), background 0, follicle IDs 1..N.
4. Source-group splitting by default; patient-level splitting only when identity is verified.
"""

from __future__ import annotations

import csv
import json
import random
import re
import shutil
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

from backend.core.image_utils import is_within_decoded_image_limit


def render_polygons_to_masks(
    polygons: list[Any],
    height: int,
    width: int,
    min_area_px: int = 12,
) -> tuple[np.ndarray, np.ndarray, int]:
    """
    Renders polygon vertices into paired Semantic Mask (8-bit) and Instance Mask (16-bit).

    Returns:
        semantic_mask: uint8 array with background=0, foreground=255.
        instance_mask: uint16 array with background=0, follicle_id in 1..N.
        valid_count: Number of valid follicles rendered.
    """
    semantic = np.zeros((height, width), dtype=np.uint8)
    instance = np.zeros((height, width), dtype=np.uint16)

    valid_id = 0
    for annotation in polygons:
        if not annotation:
            continue
        components = annotation if isinstance(annotation[0], (list, tuple, np.ndarray)) else [annotation]
        valid_components: list[np.ndarray] = []
        for poly in components:
            if not isinstance(poly, (list, tuple, np.ndarray)) or len(poly) < 6:
                continue
            pts = np.asarray(poly, dtype=np.float32).reshape((-1, 2))
            pts_int = np.round(pts).astype(np.int32)
            if cv2.contourArea(pts_int) >= min_area_px:
                valid_components.append(pts_int)
        if not valid_components:
            continue

        valid_id += 1
        for pts_int in valid_components:
            cv2.fillPoly(semantic, [pts_int], 255)
            cv2.fillPoly(instance, [pts_int], valid_id)

    return semantic, instance, valid_id


def extract_patient_id_from_filename(filename: str) -> None:
    """A filename alone cannot establish a verified patient identity."""
    return None


def import_coco_follicle_dataset(
    coco_json_path: Path | str,
    images_dir: Path | str,
    output_dir: Path | str,
    dataset_key: str = "roboflow_follicles",
    min_area_px: int = 12,
    copy_images: bool = True,
) -> list[dict[str, Any]]:
    """
    Parses a COCO instance segmentation JSON and standardizes it into
    paired semantic/instance masks with normalized filenames.
    """
    coco_path = Path(coco_json_path)
    img_dir = Path(images_dir)
    out_dir = Path(output_dir)

    out_images = out_dir / "images"
    out_masks = out_dir / "masks"
    out_instances = out_dir / "instances"
    out_images.mkdir(parents=True, exist_ok=True)
    out_masks.mkdir(parents=True, exist_ok=True)
    out_instances.mkdir(parents=True, exist_ok=True)

    with open(coco_path, encoding="utf-8") as f:
        data = json.load(f)

    categories_by_name: dict[str, list[int]] = {}
    for category in data.get("categories", []):
        name = str(category.get("name", "")).strip().casefold()
        if name:
            categories_by_name.setdefault(name, []).append(category["id"])
    follicle_category_ids = categories_by_name.get("follicle", [])
    if len(follicle_category_ids) != 1:
        raise ValueError("COCO data must declare exactly one category named 'follicle'")
    follicle_category_id = follicle_category_ids[0]

    # Map only follicle annotations; other structures (such as ovary) are distinct labels.
    img_annotations: dict[int, list[list[list[float]]]] = {}
    for ann in data.get("annotations", []):
        if ann.get("category_id") != follicle_category_id:
            continue
        img_id = ann["image_id"]
        seg = ann.get("segmentation")
        if not seg:
            continue
        if isinstance(seg, list):
            components = [poly for poly in seg if isinstance(poly, list) and len(poly) >= 6]
            if components:
                img_annotations.setdefault(img_id, []).append(components)

    records: list[dict[str, Any]] = []
    for img_info in data.get("images", []):
        img_id = img_info["id"]
        file_name = img_info["file_name"]
        w = img_info.get("width")
        h = img_info.get("height")

        src_img_path = img_dir / file_name
        if not src_img_path.is_file():
            # Try alternate search by name
            candidates = list(img_dir.glob(f"**/{file_name}"))
            if candidates:
                src_img_path = candidates[0]
            else:
                continue

        if w is None or h is None:
            with Image.open(src_img_path) as im:
                w, h = im.size

        if not is_within_decoded_image_limit(w, h):
            continue

        polygons = img_annotations.get(img_id, [])
        semantic_mask, instance_mask, follicle_count = render_polygons_to_masks(
            polygons, height=h, width=w, min_area_px=min_area_px
        )

        stem = Path(file_name).stem
        clean_stem = re.sub(r"[^a-zA-Z0-9_\-]", "_", stem)
        dest_img_path = out_images / f"{clean_stem}.png"
        dest_mask_path = out_masks / f"{clean_stem}_mask.png"
        dest_inst_path = out_instances / f"{clean_stem}_instance.png"

        if copy_images:
            raw_bgr = cv2.imread(str(src_img_path), cv2.IMREAD_COLOR)
            if raw_bgr is not None:
                cv2.imwrite(str(dest_img_path), raw_bgr)
            else:
                shutil.copy2(src_img_path, dest_img_path)
        else:
            dest_img_path = src_img_path

        # Save masks
        cv2.imwrite(str(dest_mask_path), semantic_mask)
        cv2.imwrite(str(dest_inst_path), instance_mask)

        records.append(
            {
                "case_id": clean_stem,
                "patient_id": None,
                "source_group_id": None,
                "image_path": str(dest_img_path).replace("\\", "/"),
                "mask_path": str(dest_mask_path).replace("\\", "/"),
                "instance_path": str(dest_inst_path).replace("\\", "/"),
                "follicle_count": follicle_count,
                "width": w,
                "height": h,
                "dataset_key": dataset_key,
            }
        )

    return records


def import_fuid_folder(
    fuid_root_dir: Path | str,
    output_dir: Path | str,
    stride: int = 1,
    dataset_key: str = "fuid_xiangya",
) -> list[dict[str, Any]]:
    """
    Imports image-mask pairs from FUID directory structure.
    Expects paired files (e.g. image_XXX.jpg and mask_XXX.png or subfolders per case).
    """
    root = Path(fuid_root_dir)
    out_dir = Path(output_dir)
    out_images = out_dir / "images"
    out_masks = out_dir / "masks"
    out_instances = out_dir / "instances"
    out_images.mkdir(parents=True, exist_ok=True)
    out_masks.mkdir(parents=True, exist_ok=True)
    out_instances.mkdir(parents=True, exist_ok=True)

    # Collect all image files
    extensions = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}
    image_files = [
        p
        for p in root.rglob("*")
        if p.suffix.lower() in extensions and not p.stem.endswith("_mask") and not p.stem.endswith("_instance")
    ]

    records: list[dict[str, Any]] = []
    for idx, img_path in enumerate(sorted(image_files)):
        if stride > 1 and (idx % stride != 0):
            continue

        # Locate corresponding mask
        stem = img_path.stem
        parent = img_path.parent
        possible_mask_names = [
            f"{stem}_mask.png",
            f"{stem}.png",
            f"{stem}_label.png",
            f"{stem}_seg.png",
        ]

        mask_candidate = None
        for name in possible_mask_names:
            p = parent / name
            if p.is_file() and p != img_path:
                mask_candidate = p
                break
            # Check parallel 'masks' folder
            parallel = root / "masks" / name
            if parallel.is_file():
                mask_candidate = parallel
                break

        if mask_candidate is None:
            continue

        raw_img = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
        raw_mask = cv2.imread(str(mask_candidate), cv2.IMREAD_GRAYSCALE)
        if raw_img is None or raw_mask is None:
            continue
        if raw_img.shape != raw_mask.shape:
            continue

        h, w = raw_img.shape
        clean_stem = re.sub(r"[^a-zA-Z0-9_\-]", "_", stem)
        dest_img_path = out_images / f"{clean_stem}.png"
        dest_mask_path = out_masks / f"{clean_stem}_mask.png"
        dest_inst_path = out_instances / f"{clean_stem}_instance.png"

        # Binarize mask {0, 255}
        binary_mask = (raw_mask > 0).astype(np.uint8) * 255
        cv2.imwrite(str(dest_mask_path), binary_mask)
        cv2.imwrite(str(dest_img_path), raw_img)

        # Generate Connected Components as temporary instance mask
        num_labels, labels = cv2.connectedComponents((binary_mask > 0).astype(np.uint8))
        instance_mask = labels.astype(np.uint16)
        cv2.imwrite(str(dest_inst_path), instance_mask)

        follicle_count = max(0, int(num_labels) - 1)
        source_group_id = parent.name if parent != root and "case" in parent.name.lower() else None

        records.append(
            {
                "case_id": clean_stem,
                "patient_id": None,
                "source_group_id": source_group_id,
                "image_path": str(dest_img_path).replace("\\", "/"),
                "mask_path": str(dest_mask_path).replace("\\", "/"),
                "instance_path": str(dest_inst_path).replace("\\", "/"),
                "follicle_count": follicle_count,
                "width": w,
                "height": h,
                "dataset_key": dataset_key,
            }
        )

    return records


def create_patient_aware_splits(
    records: list[dict[str, Any]],
    output_split_dir: Path | str,
    train_ratio: float = 0.7,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    seed: int = 42,
    source_patient_identity_verified: bool = False,
) -> dict[str, str]:
    """
    Splits by verified patient ID only when explicitly attested; otherwise keeps
    known source groups together and treats ungrouped records as image-level.
    """
    if not records:
        raise ValueError("Cannot split an empty records list.")

    out_dir = Path(output_split_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if source_patient_identity_verified and any(not r.get("patient_id") for r in records):
        raise ValueError("Verified patient-level splits require a patient_id for every record")

    group_to_records: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        group_id = r["patient_id"] if source_patient_identity_verified else (r.get("source_group_id") or r["case_id"])
        group_to_records.setdefault(str(group_id), []).append(r)

    group_ids = sorted(group_to_records.keys())
    rng = random.Random(seed)
    rng.shuffle(group_ids)

    n_groups = len(group_ids)
    n_train = max(1, int(round(n_groups * train_ratio)))
    n_val = max(1, int(round(n_groups * val_ratio))) if (n_groups > 2 and val_ratio > 0) else 0

    if n_train + n_val >= n_groups and n_groups > 2:
        n_train = max(1, n_groups - 2)
        n_val = 1

    train_ids = set(group_ids[:n_train])
    val_ids = set(group_ids[n_train : n_train + n_val])
    test_ids = set(group_ids[n_train + n_val :])

    splits_data: dict[str, list[dict[str, Any]]] = {
        "train": [],
        "val": [],
        "test": [],
    }

    for group_id, recs in group_to_records.items():
        if group_id in train_ids:
            splits_data["train"].extend(recs)
        elif group_id in val_ids:
            splits_data["val"].extend(recs)
        elif group_id in test_ids:
            splits_data["test"].extend(recs)

    # Write CSV files
    fieldnames = [
        "case_id",
        "patient_id",
        "source_group_id",
        "image_path",
        "mask_path",
        "instance_path",
        "follicle_count",
        "width",
        "height",
        "dataset_key",
    ]

    out_files: dict[str, str] = {}
    for split_name, rows in splits_data.items():
        csv_path = out_dir / f"{split_name}.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
        out_files[split_name] = str(csv_path).replace("\\", "/")

    manifest = {
        "total_records": len(records),
        "total_groups": n_groups,
        "total_patients": n_groups if source_patient_identity_verified else None,
        "source_patient_identity_verified": source_patient_identity_verified,
        "split_level": "verified_patient" if source_patient_identity_verified else "source_group_or_image",
        "splits": {
            k: {
                "records_count": len(v),
                "groups_count": len(
                    {
                        str(
                            r["patient_id"]
                            if source_patient_identity_verified
                            else (r.get("source_group_id") or r["case_id"])
                        )
                        for r in v
                    }
                ),
                "patients_count": len({r["patient_id"] for r in v}) if source_patient_identity_verified else None,
            }
            for k, v in splits_data.items()
        },
        "seed": seed,
    }
    manifest_path = out_dir / "manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    out_files["manifest"] = str(manifest_path).replace("\\", "/")
    return out_files
