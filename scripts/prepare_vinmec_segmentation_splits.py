"""Create verified image-level splits for the local VINMEC OTU_2d masks.

The upstream classification lists define the official train/validation boundary.
This utility uses those lists only to select segmentation pairs; it does not
interpret global classes as pathology, patient identity, or clinical risk.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_training.dataset_loader import cv2_imread_unicode
from scripts.prepare_external_datasets import tai_danh_sach_nhan_nhom_toan_cuc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _chi_muc_tep(directory: Path, suffix: str) -> dict[str, Path]:
    danh_sach_tep = [path for path in directory.iterdir() if path.is_file() and path.suffix.lower() == suffix]
    index: dict[str, Path] = {}
    for path in danh_sach_tep:
        key = path.name.casefold()
        if key in index:
            raise ValueError(f"Case-insensitive duplicate filename in {directory}: {path.name}")
        index[key] = path
    return index


def _mask_for_image(image: Path, masks: dict[str, Path]) -> Path:
    binary = masks.get(f"{image.stem}_binary.png".casefold())
    canonical = masks.get(f"{image.stem}.png".casefold())
    mat_na = binary or canonical
    if mat_na is None:
        raise FileNotFoundError(f"No mask found for {image.name}")

    diem_anh_mat_na = cv2_imread_unicode(str(mat_na), cv2.IMREAD_GRAYSCALE)
    if diem_anh_mat_na is None:
        raise ValueError(f"Unable to decode mask: {mat_na}")
    values = set(np.unique(diem_anh_mat_na).tolist())
    if values.issubset({0, 1}):
        pass
    elif values.issubset({0, 255}):
        pass
    else:
        raise ValueError(
            f"Mask is not binary ({sorted(values)[:12]}): {mat_na}. "
            "Use a verified *_binary.PNG mask; do not silently collapse labels."
        )

    if binary is not None and canonical is not None:
        canonical_pixels = cv2_imread_unicode(str(canonical), cv2.IMREAD_GRAYSCALE)
        if canonical_pixels is None:
            raise ValueError(f"Unable to decode canonical mask: {canonical}")
        if canonical_pixels.shape != diem_anh_mat_na.shape or not np.array_equal(
            canonical_pixels > 0, diem_anh_mat_na > 0
        ):
            raise ValueError(f"Binary and canonical masks disagree for {image.name}")
    return mat_na


def build_splits(
    images_dir: Path,
    masks_dir: Path,
    danh_sach_nhan_huan_luyen: Path,
    danh_sach_nhan_kiem_dinh: Path,
    thu_muc_dau_ra: Path,
) -> dict:
    images_dir = images_dir.resolve()
    masks_dir = masks_dir.resolve()
    danh_sach_nhan_huan_luyen = danh_sach_nhan_huan_luyen.resolve()
    danh_sach_nhan_kiem_dinh = danh_sach_nhan_kiem_dinh.resolve()
    thu_muc_dau_ra = thu_muc_dau_ra.resolve()
    danh_sach_anh = _chi_muc_tep(images_dir, ".jpg")
    if not danh_sach_anh:
        raise ValueError(f"No JPG images found in {images_dir}")
    danh_sach_mat_na = _chi_muc_tep(masks_dir, ".png")
    train = tai_danh_sach_nhan_nhom_toan_cuc(danh_sach_nhan_huan_luyen)
    val = tai_danh_sach_nhan_nhom_toan_cuc(danh_sach_nhan_kiem_dinh)
    if set(train) & set(val):
        raise ValueError("Official VINMEC train and validation label files overlap")
    if (set(train) | set(val)) != set(danh_sach_anh):
        missing = sorted((set(train) | set(val)) - set(danh_sach_anh))
        unassigned = sorted(set(danh_sach_anh) - (set(train) | set(val)))
        raise ValueError(
            f"Official label/image inventory mismatch: missing_images={missing[:5]}, unassigned_images={unassigned[:5]}"
        )

    split_records: dict[str, list[dict]] = {"train": [], "val": []}
    hashes_by_split: dict[str, set[str]] = {"train": set(), "val": set()}
    for split, label_map in (("train", train), ("val", val)):
        for image_key in sorted(label_map):
            anh = danh_sach_anh[image_key]
            mat_na = _mask_for_image(anh, danh_sach_mat_na)
            image_pixels = cv2_imread_unicode(str(anh), cv2.IMREAD_GRAYSCALE)
            diem_anh_mat_na = cv2_imread_unicode(str(mat_na), cv2.IMREAD_GRAYSCALE)
            if image_pixels is None or diem_anh_mat_na is None:
                raise ValueError(f"Unreadable image/mask pair: {anh.name}")
            if image_pixels.ndim != 2 or diem_anh_mat_na.ndim != 2 or image_pixels.shape != diem_anh_mat_na.shape:
                raise ValueError(
                    f"Image/mask geometry mismatch for {anh.name}: "
                    f"image={image_pixels.shape}, mask={diem_anh_mat_na.shape}"
                )
            ma_bam_anh = sha256_file(anh)
            if ma_bam_anh in hashes_by_split[split]:
                raise ValueError(f"Duplicate image content inside {split}: {anh.name}")
            hashes_by_split[split].add(ma_bam_anh)
            nhan = label_map[image_key]
            split_records[split].append(
                {
                    "case_id": f"vinmec_2d_{anh.stem}",
                    "image_path": anh.relative_to(ROOT).as_posix(),
                    "mask_path": mat_na.relative_to(ROOT).as_posix(),
                    "image_sha256": ma_bam_anh,
                    "mask_sha256": sha256_file(mat_na),
                    "dataset": "VINMEC OTU_2d",
                    "global_category_id": nhan["global_category_id"],
                    "global_category": nhan["global_category"],
                }
            )

    overlap = hashes_by_split["train"] & hashes_by_split["val"]
    if overlap:
        raise ValueError(f"SHA-256 image overlap between official train and validation: {len(overlap)}")

    thu_muc_dau_ra.mkdir(parents=True, exist_ok=True)
    for split, records in split_records.items():
        with (thu_muc_dau_ra / f"{split}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)

    manifest = {
        "dataset": "VINMEC OTU_2d",
        "task": "binary pixel-mask segmentation",
        "source_label_type": "image-level global category; not used as a diagnosis",
        "split_level": "image-level",
        "patient_identity_available": False,
        "patient_level_independence_verified": False,
        "split_policy": "official upstream train_cls.txt and val_cls.txt lists",
        "split_counts": {key: len(records) for key, records in split_records.items()},
        "source_label_files": {
            "train": {
                "path": danh_sach_nhan_huan_luyen.relative_to(ROOT).as_posix(),
                "sha256": sha256_file(danh_sach_nhan_huan_luyen),
            },
            "val": {
                "path": danh_sach_nhan_kiem_dinh.relative_to(ROOT).as_posix(),
                "sha256": sha256_file(danh_sach_nhan_kiem_dinh),
            },
        },
        "mask_policy": "prefer *_binary.PNG; where both variants exist, require exact binary-equivalence",
        "image_sha256_cross_split_overlap": 0,
        "test_split_available": False,
        "vinmec_data_used": True,
        "dataset_terms": "Upstream code license does not establish image/mask dataset redistribution rights.",
    }
    (thu_muc_dau_ra / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images-dir", type=Path, default=ROOT / "dataset/2d/images")
    parser.add_argument("--masks-dir", type=Path, default=ROOT / "dataset/2d/masks")
    parser.add_argument("--train-labels", type=Path, default=ROOT / "metadata/vinmec_2d_train_cls.txt")
    parser.add_argument("--val-labels", type=Path, default=ROOT / "metadata/vinmec_2d_val_cls.txt")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "ai_training/splits/vinmec_2d_official_2026-10-27")
    args = parser.parse_args()
    manifest = build_splits(args.images_dir, args.masks_dir, args.train_labels, args.val_labels, args.output_dir)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
