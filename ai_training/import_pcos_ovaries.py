"""Create a separate anatomical ovary mask dataset from active COCO ovary labels."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import cv2

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from ai_training.follicle_dataset_importer import render_polygons_to_masks  # noqa: E402

SOURCE_DIR = ROOT / "dataset" / "pcos-over-segmentasyon.v4i.coco-segmentation"
DEFAULT_OUTPUT = ROOT / "ai_training" / "datasets" / "pcos_ovary_segmentation_20261118"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_ovary_dataset(
    root: Path | str = ROOT,
    output_dir: Path | str = DEFAULT_OUTPUT,
) -> dict[str, Any]:
    root, output_dir = Path(root).resolve(), Path(output_dir).resolve()
    source_dir = root / "dataset" / "pcos-over-segmentasyon.v4i.coco-segmentation"
    if not source_dir.is_dir():
        raise FileNotFoundError(f"Missing COCO source: {source_dir}")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite derived masks: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    split_records: dict[str, list[dict[str, Any]]] = {"train": [], "val": [], "test": []}
    categories_seen: dict[str, set[int]] = {}
    source_hash_splits: dict[str, set[str]] = defaultdict(set)

    for source_split, output_split in (("train", "train"), ("valid", "val"), ("test", "test")):
        split_dir = source_dir / source_split
        annotation_path = split_dir / "_annotations.coco.json"
        if not annotation_path.is_file():
            continue
        data = json.loads(annotation_path.read_text(encoding="utf-8"))
        category_names = {
            item["id"]: str(item.get("name", "")).strip().casefold() for item in data.get("categories", [])
        }
        anns_by_image: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for annotation in data.get("annotations", []):
            anns_by_image[int(annotation["image_id"])].append(annotation)
        active_ovary_ids = {
            int(annotation["category_id"])
            for annotation in data.get("annotations", [])
            if category_names.get(annotation.get("category_id")) == "ovary"
        }
        if len(active_ovary_ids) != 1:
            raise ValueError(
                f"Expected one active ovary category in {annotation_path}; found {sorted(active_ovary_ids)}"
            )
        ovary_category_id = next(iter(active_ovary_ids))
        categories_seen[source_split] = {ovary_category_id}

        for image_info in data.get("images", []):
            image_id = int(image_info["id"])
            annotations = [
                annotation
                for annotation in anns_by_image.get(image_id, [])
                if int(annotation["category_id"]) == ovary_category_id
            ]
            if not annotations:
                continue
            image_path = split_dir / str(image_info["file_name"])
            image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError(f"Could not decode annotated COCO image: {image_path}")
            height, width = image.shape[:2]
            if (width, height) != (image_info.get("width"), image_info.get("height")):
                raise ValueError(f"COCO image dimensions disagree with decoded image: {image_path}")

            polygon_groups = []
            for annotation in annotations:
                segmentation = annotation.get("segmentation")
                if not isinstance(segmentation, list):
                    raise ValueError(f"Unsupported non-polygon ovary annotation: {annotation.get('id')}")
                components = [poly for poly in segmentation if isinstance(poly, list) and len(poly) >= 6]
                if components:
                    polygon_groups.append(components)
            semantic, instances, instance_count = render_polygons_to_masks(
                polygon_groups, height=height, width=width, min_area_px=1
            )
            if not instance_count:
                raise ValueError(f"No valid ovary polygons for COCO image {image_id}")

            clean_stem = "".join(
                char if char.isalnum() or char in "_-" else "_" for char in Path(str(image_info["file_name"])).stem
            )
            unique_stem = f"{source_split}_{image_id}_{clean_stem}"
            out_images, out_masks, out_instances = (
                output_dir / "images",
                output_dir / "masks",
                output_dir / "instances",
            )
            for folder in (out_images, out_masks, out_instances):
                folder.mkdir(parents=True, exist_ok=True)
            dest_image = out_images / f"{unique_stem}{image_path.suffix.lower()}"
            dest_mask = out_masks / f"{unique_stem}_mask.png"
            dest_instances = out_instances / f"{unique_stem}_instance.png"
            shutil.copy2(image_path, dest_image)
            cv2.imwrite(str(dest_mask), semantic)
            cv2.imwrite(str(dest_instances), instances)
            image_hash = _sha256(dest_image)
            source_hash_splits[image_hash].add(output_split)
            split_records[output_split].append(
                {
                    "sample_id": hashlib.sha256(f"ovary|{source_split}|{image_id}".encode()).hexdigest()[:20],
                    "source_dataset": "pcos-over-segmentasyon.v4i.coco-segmentation",
                    "source_image_id": str(image_id),
                    "source_group_id": None,
                    "patient_id": None,
                    "study_id": None,
                    "image_path": dest_image.relative_to(root).as_posix(),
                    "mask_path": dest_mask.relative_to(root).as_posix(),
                    "instance_path": dest_instances.relative_to(root).as_posix(),
                    "task": "ovary_anatomical_segmentation",
                    "category_id": ovary_category_id,
                    "instance_count": instance_count,
                    "image_sha256": image_hash,
                    "label_provenance": f"{annotation_path.relative_to(root).as_posix()}::category_id={ovary_category_id}",
                    "split": output_split,
                    "quality_flags": [],
                }
            )

    split_conflicts = [digest for digest, splits in source_hash_splits.items() if len(splits) > 1]
    if split_conflicts:
        raise ValueError(f"Exact duplicate images cross source splits: {len(split_conflicts)}")

    fields = (
        list(split_records["train"][0])
        if split_records["train"]
        else [
            "sample_id",
            "source_dataset",
            "source_image_id",
            "source_group_id",
            "patient_id",
            "study_id",
            "image_path",
            "mask_path",
            "instance_path",
            "task",
            "category_id",
            "instance_count",
            "image_sha256",
            "label_provenance",
            "split",
            "quality_flags",
        ]
    )
    for split, records in split_records.items():
        with (output_dir / f"{split}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(records)
    manifest = {
        "dataset": "pcos_ovary_segmentation",
        "task": "ovary_anatomical_segmentation",
        "source_category_ids_by_split": {key: sorted(value) for key, value in categories_seen.items()},
        "patient_level_identity_verified": False,
        "split_level": "source-provided image split; patient identity unavailable",
        "split_counts": {key: len(value) for key, value in split_records.items()},
        "instance_counts": {key: sum(row["instance_count"] for row in value) for key, value in split_records.items()},
        "split_conflicts": len(split_conflicts),
        "records": [row for rows in split_records.values() for row in rows],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    summary = build_ovary_dataset(args.root, args.output_dir)
    print(json.dumps({key: value for key, value in summary.items() if key != "records"}, indent=2))


if __name__ == "__main__":
    main()
