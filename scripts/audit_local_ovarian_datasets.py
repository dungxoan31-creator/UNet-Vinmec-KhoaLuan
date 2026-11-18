"""Audit the eight local ovarian ultrasound datasets without changing source files."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from openpyxl import load_workbook

DATASET_NAMES = (
    "2d",
    "3d",
    "pcos-over-segmentasyon.v4i.coco-segmentation",
    "processed_pcos_follicles",
    "PCOS DETECTION.v1i.multiclass",
    "PCOS image classification.v1i.folder",
    "pcos-over-segmentasyon.v4i.multiclass",
    "updated train dataset",
)
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
NUMERIC_ID = re.compile(r"(\d+)(?:_[^/]*)?$")


def _image_paths(root: Path, dataset: str) -> list[Path]:
    base = root / "dataset" / dataset
    image_root = (
        base / "images" if dataset in {"2d", "3d", "processed_pcos_follicles", "updated train dataset"} else base
    )
    if not image_root.is_dir():
        return []
    return sorted(path for path in image_root.rglob("*") if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES)


def _inspect_image(path: Path) -> dict[str, Any]:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    except (OSError, cv2.error):
        image = None
    if image is None:
        return {"sha256": digest.hexdigest(), "readable": False}
    decoded_hash = hashlib.sha256(
        str((image.shape, image.dtype)).encode("ascii") + np.ascontiguousarray(image).tobytes()
    ).hexdigest()
    if image.ndim == 2:
        gray = image
    elif image.shape[2] == 4:
        gray = cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
    else:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    low_frequencies = cv2.dct(small)[:8, :8].copy()
    low_frequencies[0, 0] = 0
    median = float(np.median(low_frequencies))
    perceptual_bits = (low_frequencies > median).flatten()
    perceptual_hash = f"{sum(int(bit) << index for index, bit in enumerate(perceptual_bits)):016x}"
    return {
        "sha256": digest.hexdigest(),
        "decoded_image_sha256": decoded_hash,
        "perceptual_hash": perceptual_hash,
        "readable": True,
        "width": int(image.shape[1]),
        "height": int(image.shape[0]),
        "channels": int(image.shape[2]) if image.ndim == 3 else 1,
    }


def _relative(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _new_record(
    root: Path,
    dataset: str,
    path: Path | None,
    *,
    source_image_id: str,
    split: str | None = None,
    task: str | None = None,
    label: Any = None,
    provenance: str | None = None,
    status: str = "unlabeled_or_unmapped",
) -> dict[str, Any]:
    relpath = _relative(root, path) if path is not None else None
    stable_key = f"{dataset}|{relpath or source_image_id}|{task or ''}"
    sample_id = hashlib.sha256(stable_key.encode("utf-8")).hexdigest()[:20]
    return {
        "sample_id": sample_id,
        "source_dataset": dataset,
        "source_image_id": source_image_id,
        "source_group_id": None,
        "patient_id": None,
        "study_id": None,
        "image_path": relpath,
        "task": task,
        "label": label,
        "mask_path": None,
        "instance_mask_path": None,
        "annotation_status": status,
        "label_provenance": provenance,
        "split": split or "unassigned",
        "image_sha256": None,
        "image_hash": None,
        "decoded_image_sha256": None,
        "perceptual_hash": None,
        "quality_flags": [],
        "width": None,
        "height": None,
        "channels": None,
    }


def _source_split(path: Path, base: Path) -> str:
    relative = path.relative_to(base)
    if len(relative.parts) > 1 and relative.parts[0].lower() in {"train", "valid", "val", "test"}:
        return relative.parts[0]
    return "unassigned"


def _csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def _set_image_metadata(row: dict[str, Any], info: dict[str, Any]) -> None:
    row["image_sha256"] = info["sha256"]
    row["image_hash"] = info["sha256"]
    row["decoded_image_sha256"] = info.get("decoded_image_sha256")
    row["perceptual_hash"] = info.get("perceptual_hash")
    for field in ("width", "height", "channels"):
        row[field] = info.get(field)


def _numeric_sample_id(path: Path) -> str | None:
    match = NUMERIC_ID.search(path.stem)
    return str(int(match.group(1))) if match else None


def audit_dataset(root: Path | str) -> dict[str, Any]:
    """Return a unified sample manifest, aggregate quality results, and exact duplicates."""
    root = Path(root).resolve()
    paths_by_dataset = {name: _image_paths(root, name) for name in DATASET_NAMES}
    all_paths = [path for paths in paths_by_dataset.values() for path in paths]
    with ThreadPoolExecutor(max_workers=8) as executor:
        infos = list(executor.map(_inspect_image, all_paths))
    info_by_path = {path.resolve(): info for path, info in zip(all_paths, infos)}

    manifest: list[dict[str, Any]] = []
    rows_by_path: dict[Path, dict[str, Any]] = {}
    quality: dict[str, Any] = {"datasets": {}, "findings": []}
    for dataset, paths in paths_by_dataset.items():
        base = root / "dataset" / dataset
        channels = Counter(
            str(info_by_path[path.resolve()].get("channels"))
            for path in paths
            if info_by_path[path.resolve()]["readable"]
        )
        dimensions = Counter(
            f"{info_by_path[path.resolve()].get('width')}x{info_by_path[path.resolve()].get('height')}"
            for path in paths
            if info_by_path[path.resolve()]["readable"]
        )
        summary = {
            "exists": base.is_dir(),
            "image_files": len(paths),
            "unreadable_images": sum(not info_by_path[path.resolve()]["readable"] for path in paths),
            "channels": dict(channels),
            "top_dimensions": dimensions.most_common(8),
            "source_splits": dict(Counter(_source_split(path, base) for path in paths)),
        }
        quality["datasets"][dataset] = summary
        for path in paths:
            info = info_by_path[path.resolve()]
            row = _new_record(
                root,
                dataset,
                path,
                source_image_id=path.stem,
                split=_source_split(path, base),
            )
            _set_image_metadata(row, info)
            manifest.append(row)
            rows_by_path[path.resolve()] = row

    # Pair the two candidate region-mask folders without guessing when IDs collide.
    mask_report = {}
    for dataset in ("2d", "3d"):
        base = root / "dataset" / dataset
        images = paths_by_dataset[dataset]
        targets = (
            sorted(
                path for path in (base / "masks").rglob("*") if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
            )
            if (base / "masks").is_dir()
            else []
        )
        if dataset == "3d":
            image_groups = {path.stem: [path] for path in images}
            target_groups = {path.stem: [path] for path in targets}
        else:
            image_groups = defaultdict(list)
            target_groups = defaultdict(list)
            for path in images:
                if (sample_id := _numeric_sample_id(path)) is not None:
                    image_groups[sample_id].append(path)
            for path in targets:
                if (sample_id := _numeric_sample_id(path)) is not None:
                    target_groups[sample_id].append(path)
        matched = missing = orphan = ambiguous = mismatched = 0
        for sample_id, image_candidates in image_groups.items():
            target_candidates = target_groups.get(sample_id, [])
            row = rows_by_path[image_candidates[0].resolve()] if len(image_candidates) == 1 else None
            if not target_candidates:
                missing += 1
                if row:
                    row["annotation_status"] = "missing_mask"
                continue
            if len(image_candidates) != 1 or len(target_candidates) != 1:
                ambiguous += 1
                if row:
                    row["annotation_status"] = "ambiguous_mask_mapping"
                    row["mask_candidate_count"] = len(target_candidates)
                continue
            image_path, mask_path = image_candidates[0], target_candidates[0]
            mask_info = _inspect_image(mask_path)
            if not mask_info["readable"] or (mask_info.get("width"), mask_info.get("height")) != (
                info_by_path[image_path.resolve()].get("width"),
                info_by_path[image_path.resolve()].get("height"),
            ):
                mismatched += 1
                row["annotation_status"] = "unreadable_or_shape_mismatch"
                continue
            matched += 1
            row["mask_path"] = _relative(root, mask_path)
            row["annotation_status"] = "paired_target_semantics_unverified"
        orphan = len(target_groups.keys() - image_groups.keys())
        mask_report[dataset] = {
            "image_id_groups": len(image_groups),
            "mask_id_groups": len(target_groups),
            "unique_pairs": matched,
            "missing_masks": missing,
            "orphan_masks": orphan,
            "ambiguous_mappings": ambiguous,
            "shape_mismatches_or_unreadable_masks": mismatched,
            "target_semantics": "not documented; not assigned to lesion, ovary, or follicle",
        }
    quality["region_mask_audit"] = mask_report
    quality["findings"].append(
        "The folder named 3d contains independent 2D image/mask pairs; no volumetric acquisition metadata was found."
    )

    # COCO polygons keep category IDs distinct, including unused duplicate-name IDs.
    coco_base = root / "dataset" / "pcos-over-segmentasyon.v4i.coco-segmentation"
    coco_summary = {}
    coco_annotation_quality: dict[str, Counter[str]] = defaultdict(Counter)
    for annotation_file in sorted(coco_base.rglob("*.json")) if coco_base.is_dir() else []:
        data = json.loads(annotation_file.read_text(encoding="utf-8"))
        split = annotation_file.parent.name
        categories = {int(item["id"]): str(item.get("name", "")) for item in data.get("categories", [])}
        annotations_by_image: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for annotation in data.get("annotations", []):
            annotations_by_image[int(annotation["image_id"])].append(annotation)
        annotation_types = Counter()
        missing = bad_dimensions = 0
        for image in data.get("images", []):
            path = annotation_file.parent / str(image.get("file_name", ""))
            row = rows_by_path.get(path.resolve())
            annotations = annotations_by_image.get(int(image["id"]), [])
            counts = Counter(int(item["category_id"]) for item in annotations)
            image_quality_flags: set[str] = set()
            for item in annotations:
                segmentation = item.get("segmentation")
                annotation_types[
                    "polygon"
                    if isinstance(segmentation, list)
                    else "rle"
                    if isinstance(segmentation, dict)
                    else "missing"
                ] += 1
                if int(item.get("category_id", -1)) == 1 and isinstance(item.get("area"), (int, float)):
                    if item["area"] >= 20000:
                        image_quality_flags.add("large_follicle_area_review")
                    if 0 < item["area"] < 12:
                        image_quality_flags.add("small_follicle_area_review")
                if not isinstance(segmentation, list):
                    image_quality_flags.add("non_polygon_segmentation_review")
                    continue
                seen_polygons: set[tuple[float, ...]] = set()
                for polygon in segmentation:
                    if not isinstance(polygon, list) or len(polygon) < 6 or len(polygon) % 2:
                        image_quality_flags.add("invalid_polygon_geometry_review")
                        continue
                    coordinates = np.asarray(polygon, dtype=np.float64)
                    if not np.isfinite(coordinates).all():
                        image_quality_flags.add("nonfinite_polygon_coordinates_review")
                        continue
                    xy = coordinates.reshape(-1, 2)
                    width, height = image.get("width"), image.get("height")
                    outside = np.any(xy[:, 0] < 0) or np.any(xy[:, 1] < 0)
                    if width is not None:
                        outside = outside or np.any(xy[:, 0] >= width)
                    if height is not None:
                        outside = outside or np.any(xy[:, 1] >= height)
                    if outside:
                        image_quality_flags.add("polygon_outside_image_review")
                    polygon_key = tuple(float(value) for value in coordinates)
                    if polygon_key in seen_polygons:
                        image_quality_flags.add("duplicate_polygon_review")
                    seen_polygons.add(polygon_key)
            coco_annotation_quality[split].update(image_quality_flags)
            if not path.is_file() or row is None:
                missing += 1
                continue
            if (row["width"], row["height"]) != (image.get("width"), image.get("height")):
                bad_dimensions += 1
            if row["task"] is None:
                row["task"] = "ovary_follicle_instance_segmentation"
                row["label"] = {"annotation_count_by_category_id": {str(k): v for k, v in counts.items()}}
                row["label_provenance"] = _relative(root, annotation_file)
                row["annotation_status"] = (
                    "coco_polygon_annotations"
                    if all(isinstance(item.get("segmentation"), list) for item in annotations)
                    else "coco_mixed_or_missing_segmentation"
                )
            row["annotation_path"] = _relative(root, annotation_file)
            row["quality_flags"].extend(sorted(image_quality_flags))
        annotation_counts = Counter(int(item["category_id"]) for item in data.get("annotations", []))
        coco_summary[split] = {
            "images": len(data.get("images", [])),
            "annotations": len(data.get("annotations", [])),
            "categories_by_id": {str(k): v for k, v in categories.items()},
            "annotation_counts_by_id": {str(k): v for k, v in annotation_counts.items()},
            "annotation_types": dict(annotation_types),
            "missing_images": missing,
            "dimension_mismatches": bad_dimensions,
        }
    quality["coco"] = coco_summary
    quality["coco_annotation_quality"] = {split: dict(counts) for split, counts in coco_annotation_quality.items()}
    all_coco_categories = {
        key: value for split in coco_summary.values() for key, value in split["categories_by_id"].items()
    }
    duplicate_names = {
        name for name in all_coco_categories.values() if list(all_coco_categories.values()).count(name) > 1
    }
    if duplicate_names:
        quality["findings"].append(
            f"COCO category names are duplicated across IDs: {sorted(duplicate_names)}; category IDs remain separate."
        )

    # Image-level disease labels use only explicit normal/PCOS sources.
    disease_base = root / "dataset" / "PCOS DETECTION.v1i.multiclass"
    invalid_disease_labels = 0
    for csv_path in sorted(disease_base.rglob("_classes.csv")) if disease_base.is_dir() else []:
        split = csv_path.parent.name
        for item in _csv_rows(csv_path):
            path = csv_path.parent / item.get("filename", "")
            row = rows_by_path.get(path.resolve())
            if row is None:
                row = _new_record(
                    root,
                    disease_base.name,
                    None,
                    source_image_id=Path(item.get("filename", "")).stem,
                    split=split,
                    task="pcos_image_classification",
                    provenance=_relative(root, csv_path),
                    status="missing_image",
                )
                manifest.append(row)
                continue
            row["task"] = "pcos_image_classification"
            row["label_provenance"] = f"{_relative(root, csv_path)}::pcos"
            try:
                normal, pcos = int(item["normal"]), int(item["pcos"])
            except (KeyError, TypeError, ValueError):
                normal = pcos = -1
            if normal in (0, 1) and pcos in (0, 1) and normal + pcos == 1:
                row["label"] = pcos
                row["annotation_status"] = "direct_source_disease_label"
            else:
                row["annotation_status"] = "invalid_or_missing_disease_label"
                invalid_disease_labels += 1
    quality["invalid_direct_disease_labels"] = invalid_disease_labels

    folder_base = root / "dataset" / "PCOS image classification.v1i.folder"
    for path in paths_by_dataset[folder_base.name]:
        relative = path.relative_to(folder_base)
        if len(relative.parts) < 3:
            continue
        split, class_name = relative.parts[0], relative.parts[1]
        row = rows_by_path[path.resolve()]
        row["task"] = "pcos_image_classification"
        row["label_provenance"] = "source class directory"
        if class_name in {"Normal", "PCOS"}:
            row["label"] = int(class_name == "PCOS")
            row["annotation_status"] = "direct_source_disease_label"
        else:
            row["annotation_status"] = "unsupported_class_name"

    # Multiclass Roboflow fields are object presence, never PCOS labels.
    presence_base = root / "dataset" / "pcos-over-segmentasyon.v4i.multiclass"
    invalid_presence_labels = 0
    for csv_path in sorted(presence_base.rglob("_classes.csv")) if presence_base.is_dir() else []:
        split = csv_path.parent.name
        for item in _csv_rows(csv_path):
            path = csv_path.parent / item.get("filename", "")
            row = rows_by_path.get(path.resolve())
            if row is None:
                continue
            row["task"] = "object_presence_classification"
            row["label_provenance"] = f"{_relative(root, csv_path)}::follicle,ovary"
            try:
                follicle, ovary = int(item["follicle"]), int(item["ovary"])
            except (KeyError, TypeError, ValueError):
                follicle = ovary = -1
            if follicle in (0, 1) and ovary in (0, 1):
                row["label"] = {"follicle_present": follicle, "ovary_present": ovary}
                row["annotation_status"] = "direct_object_presence_labels"
            else:
                row["annotation_status"] = "invalid_or_missing_object_presence_label"
                invalid_presence_labels += 1
    quality["invalid_object_presence_labels"] = invalid_presence_labels

    # Processed masks have verified instance counts, but generated patient IDs are not trusted.
    processed_base = root / "dataset" / "processed_pcos_follicles"
    processed_rows = 0
    processed_missing = 0
    instance_count_mismatches = 0
    semantic_instance_union_mismatches = 0
    instance_id_sequence_mismatches = 0
    invalid_semantic_mask_encodings = 0
    non_uint16_instance_masks = 0
    shape_mismatches = 0
    source_hash_mismatches = 0
    for csv_path in sorted((processed_base / "splits").glob("*.csv")) if (processed_base / "splits").is_dir() else []:
        split = "val" if csv_path.stem == "val" else csv_path.stem
        for item in _csv_rows(csv_path):
            image_path = root / item.get("image_path", "")
            row = rows_by_path.get(image_path.resolve())
            if row is None:
                row = _new_record(
                    root,
                    processed_base.name,
                    None,
                    source_image_id=Path(item.get("image_path", "")).stem,
                    split=split,
                    task="follicle_instance_segmentation_and_count",
                    status="missing_image",
                )
                manifest.append(row)
            row["task"] = "follicle_instance_segmentation_and_count"
            row["source_group_id"] = None
            row["split"] = split
            row["mask_path"] = item.get("mask_path") or None
            row["instance_mask_path"] = item.get("instance_path") or None
            row["label"] = (
                {"follicle_count": int(item["follicle_count"])} if item.get("follicle_count", "").isdigit() else None
            )
            row["label_provenance"] = _relative(root, csv_path)
            semantic = root / item.get("mask_path", "")
            instance = root / item.get("instance_path", "")
            if not image_path.is_file() or not semantic.is_file() or not instance.is_file():
                row["annotation_status"] = "missing_image_or_mask"
                processed_missing += 1
                continue
            semantic_info = _inspect_image(semantic)
            instance_info = _inspect_image(instance)
            expected_size = (row["width"], row["height"])
            if (
                not semantic_info["readable"]
                or not instance_info["readable"]
                or (semantic_info.get("width"), semantic_info.get("height")) != expected_size
                or (instance_info.get("width"), instance_info.get("height")) != expected_size
            ):
                row["annotation_status"] = "mask_shape_mismatch"
                shape_mismatches += 1
                continue
            if (item.get("image_sha256") and item["image_sha256"] != row["image_sha256"]) or (
                item.get("mask_sha256") and item["mask_sha256"] != semantic_info["sha256"]
            ):
                row["annotation_status"] = "source_hash_mismatch"
                source_hash_mismatches += 1
                continue
            semantic_pixels = cv2.imdecode(np.fromfile(semantic, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
            instance_pixels = cv2.imdecode(np.fromfile(instance, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
            if semantic_pixels is None or instance_pixels is None or row["label"] is None:
                row["annotation_status"] = "unreadable_instance_mask_or_count"
                processed_missing += 1
                continue
            if semantic_pixels.ndim != 2 or not set(np.unique(semantic_pixels)).issubset({0, 255}):
                row["annotation_status"] = "invalid_semantic_mask_encoding"
                invalid_semantic_mask_encodings += 1
                continue
            if instance_pixels.dtype != np.uint16:
                row["annotation_status"] = "non_uint16_instance_mask"
                non_uint16_instance_masks += 1
                continue
            semantic_foreground = semantic_pixels > 0
            instance_foreground = instance_pixels > 0
            if not np.array_equal(semantic_foreground, instance_foreground):
                row["annotation_status"] = "semantic_instance_union_mismatch"
                semantic_instance_union_mismatches += 1
                continue
            instance_ids = np.unique(instance_pixels[instance_foreground]).astype(int).tolist()
            count = len(instance_ids)
            if instance_ids != list(range(1, count + 1)):
                row["annotation_status"] = "instance_id_sequence_mismatch"
                instance_id_sequence_mismatches += 1
                continue
            if count != row["label"]["follicle_count"]:
                row["annotation_status"] = "instance_count_mismatch"
                instance_count_mismatches += 1
            else:
                row["annotation_status"] = "instance_count_matches_source_mask"
            processed_rows += 1
    quality["processed_follicle_masks"] = {
        "records": processed_rows,
        "missing_or_unreadable_pairs": processed_missing,
        "shape_mismatches": shape_mismatches,
        "source_hash_mismatches": source_hash_mismatches,
        "instance_count_mismatches": instance_count_mismatches,
        "semantic_instance_union_mismatches": semantic_instance_union_mismatches,
        "instance_id_sequence_mismatches": instance_id_sequence_mismatches,
        "invalid_semantic_mask_encodings": invalid_semantic_mask_encodings,
        "non_uint16_instance_masks": non_uint16_instance_masks,
        "patient_identity_verified": False,
    }

    # The workbook has two independent tasks and may contain an explicit Unknown label.
    updated_base = root / "dataset" / "updated train dataset"
    workbook_path = updated_base / "class_label.xlsx"
    workbook_unmatched = 0
    if workbook_path.is_file():
        image_by_name: dict[str, list[Path]] = defaultdict(list)
        for path in paths_by_dataset[updated_base.name]:
            image_by_name[path.name.lower()].append(path)
        workbook = load_workbook(workbook_path, read_only=True, data_only=True)
        sheet = workbook.active
        iterator = sheet.iter_rows(values_only=True)
        header = [str(value or "").strip() for value in next(iterator, ())]
        columns = {value: index for index, value in enumerate(header)}
        path_col = next((i for key, i in columns.items() if key.lower() == "imagepath"), None)
        appearance_col = next(
            (i for key, i in columns.items() if "normal or has some abnormality" in key.lower()), None
        )
        visibility_col = next((i for key, i in columns.items() if "visible or not visible" in key.lower()), None)
        target_columns = (
            ("appearance_abnormality_classification", appearance_col),
            ("polycystic_morphology_visibility", visibility_col),
        )
        for row_values in iterator:
            raw_path = (
                str(row_values[path_col] or "").strip() if path_col is not None and path_col < len(row_values) else ""
            )
            source_id = Path(raw_path.replace("\\", "/")).stem
            candidates = image_by_name.get(Path(raw_path.replace("\\", "/")).name.lower(), [])
            image_path = candidates[0] if len(candidates) == 1 else None
            if image_path is None:
                workbook_unmatched += 1
            for task, column in target_columns:
                label = (
                    str(row_values[column]).strip()
                    if column is not None and column < len(row_values) and row_values[column] is not None
                    else "Unknown"
                )
                status = (
                    "missing_image"
                    if image_path is None
                    else "unknown_label"
                    if label.lower() in {"unknown", "", "none"}
                    else "source_workbook_label"
                )
                record = _new_record(
                    root,
                    updated_base.name,
                    image_path,
                    source_image_id=source_id,
                    task=task,
                    label=label,
                    provenance=f"{_relative(root, workbook_path)}::{header[column] if column is not None else 'missing_column'}",
                    status=status,
                )
                if image_path is not None:
                    _set_image_metadata(record, info_by_path[image_path.resolve()])
                manifest.append(record)
        workbook.close()
    quality["updated_workbook"] = {"unmatched_or_ambiguous_image_paths": workbook_unmatched}

    # Exact image duplicates are identified without exposing patient-level claims.
    hash_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in manifest:
        if row.get("image_sha256") and row.get("image_path"):
            hash_groups[row["image_sha256"]].append(row)
    duplicates = []
    split_conflict_hashes = set()
    label_conflict_hashes = set()
    for digest, records in hash_groups.items():
        unique_paths = {record["image_path"] for record in records}
        if len(unique_paths) < 2:
            continue
        task_splits: dict[str, set[str]] = defaultdict(set)
        task_labels: dict[str, set[str]] = defaultdict(set)
        for record in records:
            if record.get("task") and record.get("split") != "unassigned":
                task_splits[record["task"]].add(record["split"])
                task_labels[record["task"]].add(json.dumps(record.get("label"), sort_keys=True, ensure_ascii=False))
        conflict = any(len(splits) > 1 for splits in task_splits.values())
        label_conflict = any(len(labels) > 1 for labels in task_labels.values())
        if conflict:
            split_conflict_hashes.add(digest)
        if label_conflict:
            label_conflict_hashes.add(digest)
        for record in records:
            duplicates.append(
                {
                    "sha256": digest,
                    "source_dataset": record["source_dataset"],
                    "split": record["split"],
                    "image_path": record["image_path"],
                    "task": record["task"],
                    "split_conflict": conflict,
                    "label_conflict": label_conflict,
                }
            )
    quality["exact_duplicate_groups"] = len({row["sha256"] for row in duplicates})
    quality["exact_duplicate_split_conflicts"] = len(split_conflict_hashes)
    quality["exact_duplicate_label_conflicts"] = len(label_conflict_hashes)

    decoded_hash_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in manifest:
        if row.get("decoded_image_sha256") and row.get("image_path"):
            decoded_hash_groups[row["decoded_image_sha256"]].append(row)
    decoded_duplicates = []
    decoded_split_conflicts: set[str] = set()
    decoded_label_conflicts: set[str] = set()
    for digest, records in decoded_hash_groups.items():
        if len({record["image_path"] for record in records}) < 2:
            continue
        task_splits: dict[str, set[str]] = defaultdict(set)
        task_labels: dict[str, set[str]] = defaultdict(set)
        for record in records:
            if record.get("task") and record.get("split") != "unassigned":
                task_splits[record["task"]].add(record["split"])
                task_labels[record["task"]].add(json.dumps(record.get("label"), sort_keys=True, ensure_ascii=False))
        split_conflict = any(len(splits) > 1 for splits in task_splits.values())
        label_conflict = any(len(labels) > 1 for labels in task_labels.values())
        if split_conflict:
            decoded_split_conflicts.add(digest)
        if label_conflict:
            decoded_label_conflicts.add(digest)
        for record in records:
            decoded_duplicates.append(
                {
                    "decoded_image_sha256": digest,
                    "source_dataset": record["source_dataset"],
                    "split": record["split"],
                    "image_path": record["image_path"],
                    "task": record["task"],
                    "split_conflict": split_conflict,
                    "label_conflict": label_conflict,
                }
            )
    quality["decoded_image_duplicate_groups"] = len({row["decoded_image_sha256"] for row in decoded_duplicates})
    quality["decoded_duplicate_split_conflicts"] = len(decoded_split_conflicts)
    quality["decoded_duplicate_label_conflicts"] = len(decoded_label_conflicts)
    quality["patient_level_identity_verified"] = False
    quality["findings"].append(
        "No source provided verified patient or study identity; all split evidence is image-level only."
    )
    task_labels: dict[str, Counter[str]] = defaultdict(Counter)
    for row in manifest:
        if row.get("task"):
            task_labels[f"{row['source_dataset']}::{row['task']}"][
                json.dumps(row.get("label"), sort_keys=True, ensure_ascii=False)
            ] += 1
    quality["task_label_distributions"] = {task: dict(counts) for task, counts in task_labels.items()}
    for dataset, paths in paths_by_dataset.items():
        quality["datasets"][dataset]["source_splits"] = dict(
            Counter(rows_by_path[path.resolve()]["split"] for path in paths)
        )
    for row in manifest:
        flags = list(row.get("quality_flags", []))
        if row.get("patient_id") is None:
            flags.append("patient_identity_unverified")
        status = row.get("annotation_status")
        if status in {
            "ambiguous_mask_mapping",
            "missing_mask",
            "unreadable_or_shape_mismatch",
            "invalid_or_missing_disease_label",
            "invalid_or_missing_object_presence_label",
            "missing_image",
            "unknown_label",
            "mask_shape_mismatch",
            "source_hash_mismatch",
            "instance_count_mismatch",
            "semantic_instance_union_mismatch",
            "instance_id_sequence_mismatch",
            "invalid_semantic_mask_encoding",
            "non_uint16_instance_mask",
            "missing_image_or_mask",
            "unreadable_instance_mask_or_count",
        }:
            flags.append(status)
        row["quality_flags"] = sorted(set(flags))

    # Exact perceptual-hash matches are review candidates only, never automatic exclusions.
    perceptual_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in manifest:
        if row.get("perceptual_hash") and row.get("image_path"):
            perceptual_groups[row["perceptual_hash"]].append(row)
    perceptual_candidates = [
        {
            "perceptual_hash": perceptual_hash,
            "image_path": row["image_path"],
            "source_dataset": row["source_dataset"],
            "split": row["split"],
            "task": row["task"],
            "review_status": "candidate_only",
        }
        for perceptual_hash, records in perceptual_groups.items()
        if len({record["image_path"] for record in records}) > 1
        for row in records
    ]
    quality["perceptual_duplicate_candidate_groups"] = len({row["perceptual_hash"] for row in perceptual_candidates})
    return {
        "manifest": manifest,
        "quality": quality,
        "duplicates": duplicates,
        "decoded_duplicates": decoded_duplicates,
        "perceptual_duplicates": perceptual_candidates,
    }


def write_audit(root: Path | str, output_dir: Path | str) -> dict[str, Any]:
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite audit output directory: {output_dir}")
    result = audit_dataset(root)
    output_dir.mkdir(parents=True)
    with (output_dir / "dataset_manifest.jsonl").open("w", encoding="utf-8") as stream:
        for row in result["manifest"]:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    (output_dir / "dataset_quality.json").write_text(
        json.dumps(result["quality"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    with (output_dir / "exact_duplicates.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ("sha256", "source_dataset", "split", "image_path", "task", "split_conflict", "label_conflict")
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(result["duplicates"])
    with (output_dir / "decoded_image_duplicates.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        fields = (
            "decoded_image_sha256",
            "source_dataset",
            "split",
            "image_path",
            "task",
            "split_conflict",
            "label_conflict",
        )
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(result["decoded_duplicates"])
    with (output_dir / "perceptual_duplicate_candidates.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ("perceptual_hash", "image_path", "source_dataset", "split", "task", "review_status")
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(result["perceptual_duplicates"])
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    result = write_audit(args.root, args.output_dir)
    print(json.dumps({"output_dir": str(args.output_dir), "quality": result["quality"]}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
