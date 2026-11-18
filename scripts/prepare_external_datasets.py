"""
CLI tool for auditing and preparing external ovarian ultrasound datasets:
- VINMEC (Ovarian Tumor Ultrasound: 2D B-mode & CEUS)
- OvaTUS (Bệnh viện Phụ sản TW / Sigmlab)
- ShaunSpinelli/OTU_2D
- HananSaadat/ovarian_ultrasound_dataset
- PCOSGen

Records available image-level labels and does not infer patient identity or O-RADS from dataset names.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402

from ai_training.external_dataset_adapters import SUPPORTED_EXTERNAL_DATASETS  # noqa: E402
from ai_training.vinmec_label_schema import DANH_SACH_LOP_VINMEC_8  # noqa: E402

DANH_SACH_LOP_8 = DANH_SACH_LOP_VINMEC_8


def tinh_sha256(duong_dan_tep: Path) -> str:
    hasher = hashlib.sha256()
    with open(duong_dan_tep, "rb") as f:
        while chunk := f.read(1024 * 1024):
            hasher.update(chunk)
    return hasher.hexdigest()


def tai_danh_sach_nhan_nhom_toan_cuc(labels_files: Path | list[Path] | None) -> dict[str, dict[str, Any]]:
    if labels_files is None:
        return {}
    if isinstance(labels_files, (str, Path)):
        labels_files = [Path(labels_files)]
    danh_sach_nhan: dict[str, dict[str, Any]] = {}
    for duong_dan_nhan in labels_files:
        duong_dan_nhan = Path(duong_dan_nhan)
        if not duong_dan_nhan.is_file():
            raise FileNotFoundError(f"Global category label file not found: {duong_dan_nhan}")
        for line_number, line in enumerate(duong_dan_nhan.read_text(encoding="utf-8-sig").splitlines(), start=1):
            fields = line.strip().split()
            if not fields or fields[0].startswith("#"):
                continue
            if len(fields) != 2:
                raise ValueError(f"Expected '<filename> <class_id>' at {duong_dan_nhan}:{line_number}")
            filename, raw_class_id = fields
            if Path(filename).name != filename:
                raise ValueError(f"Label filename must be a simple file name at {duong_dan_nhan}:{line_number}")
            try:
                class_id = int(raw_class_id)
            except ValueError as exc:
                raise ValueError(f"Invalid class ID at {duong_dan_nhan}:{line_number}: {raw_class_id}") from exc
            if not 0 <= class_id < len(DANH_SACH_LOP_8):
                raise ValueError(f"VINMEC class ID out of range at {duong_dan_nhan}:{line_number}: {class_id}")
            key = filename.casefold()
            if key in danh_sach_nhan:
                raise ValueError(f"Duplicate global category label for {filename}")
            danh_sach_nhan[key] = {
                "global_category_id": class_id,
                "global_category": DANH_SACH_LOP_8[class_id],
                "global_category_label_file": duong_dan_nhan.name,
            }
    return danh_sach_nhan


def scan_external_dataset_directory(
    khoa_tap_du_lieu: str,
    images_dir: Path,
    masks_dir: Path = None,
    labels_csv: Path | list[Path] = None,
    duong_dan_manifest_dau_ra: Path = None,
) -> dict:
    if khoa_tap_du_lieu not in SUPPORTED_EXTERNAL_DATASETS:
        raise ValueError(
            f"Unknown dataset_key: {khoa_tap_du_lieu}. Supported: {list(SUPPORTED_EXTERNAL_DATASETS.keys())}"
        )

    config = SUPPORTED_EXTERNAL_DATASETS[khoa_tap_du_lieu]
    labels_by_name = tai_danh_sach_nhan_nhom_toan_cuc(labels_csv)
    if labels_by_name and khoa_tap_du_lieu not in ("vinmec", "mmotu"):
        raise ValueError("The configured global category label schema is specific to VINMEC / MMOTU")
    valid_extensions = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}

    danh_sach_tep_anh = sorted([f for f in images_dir.glob("**/*") if f.suffix.lower() in valid_extensions])
    print(f"[{config.name}] Discovered {len(danh_sach_tep_anh)} image files in {images_dir}")

    mask_index = {}
    if masks_dir and config.has_pixel_masks:
        for candidate in masks_dir.glob("**/*"):
            if candidate.is_file() and candidate.suffix.lower() in valid_extensions:
                key = candidate.name.casefold()
                if key in mask_index:
                    raise ValueError(f"Case-insensitive duplicate mask filename: {candidate.name}")
                mask_index[key] = candidate

    danh_sach_ban_ghi: list[dict] = []
    skipped_corrupted = 0

    for img_path in danh_sach_tep_anh:
        # Verify decodability
        try:
            img = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
            if img is None:
                skipped_corrupted += 1
                continue
            h, w = img.shape[:2]
        except Exception:
            skipped_corrupted += 1
            continue

        sample_id = img_path.stem
        mask_path_str = None

        if masks_dir and config.has_pixel_masks:
            # Prefer an explicitly binary mask when a source provides both
            # semantic-color and binarized variants (as local VINMEC does).
            mat_na_ung_vien = next(
                (
                    mask_index[name.casefold()]
                    for name in (
                        f"{sample_id}_binary.png",
                        f"{sample_id}_binary.jpg",
                        f"{sample_id}.png",
                        f"{sample_id}.jpg",
                        f"{sample_id}.tif",
                        f"{sample_id}.tiff",
                    )
                    if name.casefold() in mask_index
                ),
                None,
            )
            if mat_na_ung_vien is not None:
                mask_path_str = str(mat_na_ung_vien.resolve())

        record = {
            "sample_id": sample_id,
            "image_path": str(img_path.resolve()),
            "mask_path": mask_path_str,
            "original_width": w,
            "original_height": h,
            "dataset_name": config.name,
            "modality": config.modality,
            "clinical_category": config.clinical_focus.value,
            "default_orads_tier": config.default_orads_tier,
        }
        global_label = labels_by_name.get(img_path.name.casefold())
        if labels_by_name and global_label is None:
            raise ValueError(f"No global category label found for VINMEC image: {img_path.name}")
        if global_label:
            record.update(global_label)
        danh_sach_ban_ghi.append(record)

    if labels_by_name:
        image_names = {path.name.casefold() for path in danh_sach_tep_anh}
        unknown_labels = sorted(set(labels_by_name) - image_names)
        if unknown_labels:
            raise ValueError(f"Global category labels reference images that were not scanned: {unknown_labels[:5]}")

    summary = {
        "dataset_key": khoa_tap_du_lieu,
        "dataset_name": config.name,
        "citation": config.citation_source,
        "total_valid_samples": len(danh_sach_ban_ghi),
        "skipped_corrupted": skipped_corrupted,
        "has_pixel_masks": config.has_pixel_masks,
        "clinical_category": config.clinical_focus.value,
        "samples": danh_sach_ban_ghi,
    }
    if labels_by_name:
        summary["label_type"] = "image-level global category annotation"
        summary["class_id_to_name"] = {str(index): name for index, name in enumerate(DANH_SACH_LOP_8)}
        summary["global_category_counts"] = {
            name: sum(record.get("global_category") == name for record in danh_sach_ban_ghi) for name in DANH_SACH_LOP_8
        }
        summary["patient_identity_available"] = False
        summary["patient_level_independence_verified"] = False
        summary["split_level"] = "image-level"

    if duong_dan_manifest_dau_ra:
        duong_dan_manifest_dau_ra.parent.mkdir(parents=True, exist_ok=True)
        duong_dan_manifest_dau_ra.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[{config.name}] Manifest saved to: {duong_dan_manifest_dau_ra}")

    return summary


def main():
    parser = argparse.ArgumentParser(description="Prepare and register external ovarian ultrasound datasets.")
    parser.add_argument(
        "--dataset", required=True, choices=list(SUPPORTED_EXTERNAL_DATASETS.keys()), help="Dataset identifier"
    )
    parser.add_argument("--images-dir", required=True, type=Path, help="Directory containing ultrasound images")
    parser.add_argument(
        "--masks-dir", type=Path, default=None, help="Directory containing segmentation masks (if available)"
    )
    parser.add_argument(
        "--labels-file",
        dest="labels_files",
        type=Path,
        action="append",
        default=None,
        help="Optional VINMEC '<filename> <class_id>' label file; may be provided more than once",
    )
    parser.add_argument("--output-manifest", type=Path, default=None, help="Path to write output manifest JSON")

    args = parser.parse_args()
    summary = scan_external_dataset_directory(
        khoa_tap_du_lieu=args.dataset,
        images_dir=args.images_dir,
        masks_dir=args.masks_dir,
        labels_csv=args.labels_files,
        duong_dan_manifest_dau_ra=args.output_manifest,
    )
    print(f"Successfully processed {summary['total_valid_samples']} samples for {summary['dataset_name']}.")


if __name__ == "__main__":
    main()
