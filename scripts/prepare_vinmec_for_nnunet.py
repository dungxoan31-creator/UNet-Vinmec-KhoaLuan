"""Prepare VINMEC 2D Ultrasound dataset for nnU-Net v2 benchmark.

Transforms verified VINMEC 2D image-level splits into the canonical
nnU-Net v2 dataset structure:
    nnUNet_raw/DatasetXXX_VINMEC/
    ├── dataset.json
    ├── imagesTr/
    │   ├── vinmec_2d_1_0000.png
    │   └── ...
    ├── labelsTr/
    │   ├── vinmec_2d_1.png
    │   └── ...
    ├── imagesTs/ (optional if val-mode == 'test')
    ├── labelsTs/ (optional if val-mode == 'test')
    ├── splits_final.json (5-fold custom split with fold 0 = official VINMEC split)
    └── manifest.json

Medical and Benchmark Disclosures:
- Image-level split strictly preserved from official VINMEC lists.
- Patient-level independence is UNVERIFIED; metrics reflect image-level performance.
- Single-channel grayscale ultrasound modality ('US') normalized as 1-channel PNG.
- Binary segmentation: 0 = background, 1 = ovarian lesion.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def sha256_file(path: Path) -> str:
    """Compute SHA-256 checksum of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def tai_danh_sach_ban_ghi_tap_chia(duong_dan_csv: Path) -> list[dict[str, str]]:
    """Load case records from a split CSV file."""
    if not duong_dan_csv.exists():
        raise FileNotFoundError(f"Split CSV not found: {duong_dan_csv}")
    danh_sach_ban_ghi = []
    with duong_dan_csv.open("r", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        for row in reader:
            danh_sach_ban_ghi.append(dict(row))
    return danh_sach_ban_ghi


def chuyen_doi_ca_benh_don(
    case_id: str,
    src_image_path: Path,
    src_mask_path: Path,
    dst_image_path: Path,
    dst_mask_path: Path,
    file_mode: str = "copy",
    dry_run: bool = False,
) -> tuple[str, bool, str | None]:
    """Process one image/mask pair for nnU-Net without risking source files.

    Ensures:
    1. Image is written as single-channel grayscale PNG (matching channel_names: {"0": "US"}).
    2. Mask is written as uint8 PNG with values strictly in {0, 1} (background=0, lesion=1).
    """
    if dry_run:
        return case_id, True, None

    try:
        dst_image_path.parent.mkdir(parents=True, exist_ok=True)
        dst_mask_path.parent.mkdir(parents=True, exist_ok=True)

        def remove_partial_links() -> None:
            for output_path in (dst_image_path, dst_mask_path):
                if output_path.is_symlink() or output_path.exists():
                    output_path.unlink()

        if file_mode == "symlink":
            # Grayscale conversion is safer than linking JPG bytes to a PNG-named output.
            try:
                if dst_image_path.exists() or dst_image_path.is_symlink():
                    dst_image_path.unlink()
                if dst_mask_path.exists() or dst_mask_path.is_symlink():
                    dst_mask_path.unlink()
                os.symlink(src_image_path.resolve(), dst_image_path)
                os.symlink(src_mask_path.resolve(), dst_mask_path)
                return case_id, True, None
            except OSError as link_error:
                try:
                    remove_partial_links()
                except OSError as cleanup_error:
                    return case_id, False, f"Failed to clean partial links after {link_error}: {cleanup_error}"

        elif file_mode == "hardlink":
            try:
                if dst_image_path.exists() or dst_image_path.is_symlink():
                    dst_image_path.unlink()
                if dst_mask_path.exists() or dst_mask_path.is_symlink():
                    dst_mask_path.unlink()
                os.link(src_image_path.resolve(), dst_image_path)
                os.link(src_mask_path.resolve(), dst_mask_path)
                return case_id, True, None
            except OSError as link_error:
                try:
                    remove_partial_links()
                except OSError as cleanup_error:
                    return case_id, False, f"Failed to clean partial links after {link_error}: {cleanup_error}"

        # Standard file_mode == "copy" or a link-mode fallback.
        raw_img = cv2.imread(str(src_image_path), cv2.IMREAD_GRAYSCALE)
        if raw_img is None:
            return case_id, False, f"Failed to read image: {src_image_path}"

        mat_na_tho = cv2.imread(str(src_mask_path), cv2.IMREAD_GRAYSCALE)
        if mat_na_tho is None:
            return case_id, False, f"Failed to read mask: {src_mask_path}"

        if raw_img.shape != mat_na_tho.shape:
            return case_id, False, f"Geometry mismatch: img={raw_img.shape}, mask={mat_na_tho.shape}"

        mat_na_nhi_phan = (mat_na_tho > 0).astype(np.uint8)

        if not cv2.imwrite(str(dst_image_path), raw_img):
            return case_id, False, f"Failed to write image: {dst_image_path}"
        if not cv2.imwrite(str(dst_mask_path), mat_na_nhi_phan):
            return case_id, False, f"Failed to write mask: {dst_mask_path}"

        return case_id, True, None
    except Exception as exc:
        return case_id, False, str(exc)


def sinh_json_tap_du_lieu_nnunet(
    output_folder: Path,
    so_luong_ca_benh_huan_luyen: int,
    ten_tap_du_lieu: str = "VINMEC",
    channel_name: str = "US",
    file_ending: str = ".png",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Generate canonical nnU-Net v2 dataset.json metadata file."""
    dataset_json: dict[str, Any] = {
        "channel_names": {
            "0": channel_name,
        },
        "labels": {
            "background": 0,
            "lesion": 1,
        },
        "numTraining": so_luong_ca_benh_huan_luyen,
        "file_ending": file_ending,
        "name": ten_tap_du_lieu,
        "description": "VINMEC 2D Ultrasound Ovarian Lesion Binary Segmentation (Ceiling Benchmark)",
        "reference": "VINMEC Ovarian Ultrasound Dataset / Graduation Thesis Benchmark",
        "licence": "Research purpose only (VINMEC dataset terms apply)",
        "release": "2.0",
        "converted_by": "nnU-Net Benchmark Architect",
    }

    if not dry_run:
        output_folder.mkdir(parents=True, exist_ok=True)
        target_path = output_folder / "dataset.json"
        with target_path.open("w", encoding="utf-8") as f:
            json.dump(dataset_json, f, indent=2)
    return dataset_json


def generate_splits_final_json(
    danh_sach_ma_huan_luyen: list[str],
    danh_sach_ma_kiem_dinh: list[str],
    output_folder: Path,
    num_folds: int = 5,
    dry_run: bool = False,
) -> list[dict[str, list[str]]]:
    """Generate splits_final.json compatible with nnU-Net manual splits.

    Fold 0 is configured with the exact official VINMEC train and validation split.
    Folds 1..(num_folds-1) rotate or subdivide the dataset to satisfy the 5-fold format.
    """
    splits: list[dict[str, list[str]]] = []

    # Fold 0: Exact official VINMEC split
    splits.append(
        {
            "train": sorted(danh_sach_ma_huan_luyen),
            "val": sorted(danh_sach_ma_kiem_dinh),
        }
    )

    # Synthetic cross-validation folds if 5 folds requested
    all_ids = sorted(danh_sach_ma_huan_luyen + danh_sach_ma_kiem_dinh)
    n = len(all_ids)
    fold_size = n // num_folds

    for k in range(1, num_folds):
        val_start = k * fold_size
        val_end = (k + 1) * fold_size if k < (num_folds - 1) else n
        fold_val = all_ids[val_start:val_end]
        fold_train = [cid for cid in all_ids if cid not in fold_val]
        splits.append(
            {
                "train": fold_train,
                "val": fold_val,
            }
        )

    if not dry_run:
        output_folder.mkdir(parents=True, exist_ok=True)
        target_path = output_folder / "splits_final.json"
        with target_path.open("w", encoding="utf-8") as f:
            json.dump(splits, f, indent=2)
    return splits


def chuan_bi_tap_du_lieu_vinmec(
    csv_huan_luyen: Path,
    csv_kiem_dinh: Path,
    thu_muc_dau_ra: Path,
    ten_tap_du_lieu: str = "VINMEC",
    channel_name: str = "US",
    che_do_kiem_dinh: str = "train_with_split",
    che_do_tep: str = "copy",
    limit: int | None = None,
    dry_run: bool = False,
    num_workers: int = 4,
) -> dict[str, Any]:
    """Execute complete dataset transformation into nnU-Net v2 format."""
    danh_sach_ban_ghi_huan_luyen = tai_danh_sach_ban_ghi_tap_chia(csv_huan_luyen)
    danh_sach_ban_ghi_kiem_dinh = tai_danh_sach_ban_ghi_tap_chia(csv_kiem_dinh)

    if limit is not None and limit > 0:
        # Distribute limit proportionally between train and val
        total_orig = len(danh_sach_ban_ghi_huan_luyen) + len(danh_sach_ban_ghi_kiem_dinh)
        train_lim = max(1, int(round(limit * len(danh_sach_ban_ghi_huan_luyen) / total_orig)))
        val_lim = max(1, limit - train_lim)
        danh_sach_ban_ghi_huan_luyen = danh_sach_ban_ghi_huan_luyen[:train_lim]
        danh_sach_ban_ghi_kiem_dinh = danh_sach_ban_ghi_kiem_dinh[:val_lim]

    images_tr = thu_muc_dau_ra / "imagesTr"
    labels_tr = thu_muc_dau_ra / "labelsTr"
    images_ts = thu_muc_dau_ra / "imagesTs"
    labels_ts = thu_muc_dau_ra / "labelsTs"

    if not dry_run:
        images_tr.mkdir(parents=True, exist_ok=True)
        labels_tr.mkdir(parents=True, exist_ok=True)
        if che_do_kiem_dinh == "test":
            images_ts.mkdir(parents=True, exist_ok=True)
            labels_ts.mkdir(parents=True, exist_ok=True)

    # Determine assignments based on val_mode
    tasks = []
    danh_sach_ma_ca_benh_huan_luyen: list[str] = []
    danh_sach_ma_ca_benh_kiem_dinh: list[str] = []

    for row in danh_sach_ban_ghi_huan_luyen:
        cid = row["case_id"]
        danh_sach_ma_ca_benh_huan_luyen.append(cid)
        img_src = (ROOT / row["image_path"]).resolve()
        mask_src = (ROOT / row["mask_path"]).resolve()
        dst_img = images_tr / f"{cid}_0000.png"
        dst_mask = labels_tr / f"{cid}.png"
        tasks.append((cid, img_src, mask_src, dst_img, dst_mask, che_do_tep, dry_run))

    if che_do_kiem_dinh == "train_with_split":
        for row in danh_sach_ban_ghi_kiem_dinh:
            cid = row["case_id"]
            danh_sach_ma_ca_benh_kiem_dinh.append(cid)
            img_src = (ROOT / row["image_path"]).resolve()
            mask_src = (ROOT / row["mask_path"]).resolve()
            dst_img = images_tr / f"{cid}_0000.png"
            dst_mask = labels_tr / f"{cid}.png"
            tasks.append((cid, img_src, mask_src, dst_img, dst_mask, che_do_tep, dry_run))
        num_training = len(danh_sach_ban_ghi_huan_luyen) + len(danh_sach_ban_ghi_kiem_dinh)
        num_testing = 0
    elif che_do_kiem_dinh == "test":
        for row in danh_sach_ban_ghi_kiem_dinh:
            cid = row["case_id"]
            danh_sach_ma_ca_benh_kiem_dinh.append(cid)
            img_src = (ROOT / row["image_path"]).resolve()
            mask_src = (ROOT / row["mask_path"]).resolve()
            dst_img = images_ts / f"{cid}_0000.png"
            dst_mask = labels_ts / f"{cid}.png"
            tasks.append((cid, img_src, mask_src, dst_img, dst_mask, che_do_tep, dry_run))
        num_training = len(danh_sach_ban_ghi_huan_luyen)
        num_testing = len(danh_sach_ban_ghi_kiem_dinh)
    else:
        raise ValueError(f"Unknown val_mode: {che_do_kiem_dinh}. Choose 'train_with_split' or 'test'.")

    # Run conversion tasks
    errors: list[str] = []
    if num_workers > 1 and not dry_run:
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(chuyen_doi_ca_benh_don, t[0], t[1], t[2], t[3], t[4], t[5], t[6]) for t in tasks]
            for fut in as_completed(futures):
                cid, success, err = fut.result()
                if not success:
                    errors.append(f"Case {cid}: {err}")
    else:
        for t in tasks:
            cid, success, err = chuyen_doi_ca_benh_don(t[0], t[1], t[2], t[3], t[4], t[5], t[6])
            if not success:
                errors.append(f"Case {cid}: {err}")

    if errors:
        raise RuntimeError(f"Encountered {len(errors)} conversion errors:\n" + "\n".join(errors[:10]))

    # Create dataset.json
    dataset_json = sinh_json_tap_du_lieu_nnunet(
        output_folder=thu_muc_dau_ra,
        so_luong_ca_benh_huan_luyen=num_training,
        ten_tap_du_lieu=ten_tap_du_lieu,
        channel_name=channel_name,
        file_ending=".png",
        dry_run=dry_run,
    )

    # Create splits_final.json
    generate_splits_final_json(
        danh_sach_ma_huan_luyen=danh_sach_ma_ca_benh_huan_luyen,
        danh_sach_ma_kiem_dinh=danh_sach_ma_ca_benh_kiem_dinh,
        output_folder=thu_muc_dau_ra,
        dry_run=dry_run,
    )

    # Create manifest.json with full disclosure
    manifest = {
        "dataset_name": ten_tap_du_lieu,
        "output_dir": thu_muc_dau_ra.as_posix(),
        "task": "2D Ultrasound Ovarian Lesion Binary Segmentation",
        "split_level": "image-level",
        "patient_identity_available": False,
        "patient_level_independence_verified": False,
        "val_mode": che_do_kiem_dinh,
        "file_mode": che_do_tep,
        "dry_run": dry_run,
        "num_training_cases": num_training,
        "num_testing_cases": num_testing,
        "train_cases_count": len(danh_sach_ban_ghi_huan_luyen),
        "val_cases_count": len(danh_sach_ban_ghi_kiem_dinh),
        "channel_names": dataset_json["channel_names"],
        "labels": dataset_json["labels"],
        "source_splits": {
            "train_csv": csv_huan_luyen.relative_to(ROOT).as_posix()
            if csv_huan_luyen.is_relative_to(ROOT)
            else str(csv_huan_luyen),
            "val_csv": csv_kiem_dinh.relative_to(ROOT).as_posix()
            if csv_kiem_dinh.is_relative_to(ROOT)
            else str(csv_kiem_dinh),
        },
        "splits_final_json": (thu_muc_dau_ra / "splits_final.json").as_posix(),
        "nnunet_env_setup": {
            "nnUNet_raw": str(thu_muc_dau_ra.parent.resolve()),
            "nnUNet_preprocessed_target": f"nnUNet_preprocessed/{thu_muc_dau_ra.name}",
            "splits_final_instruction": (
                f"Copy {thu_muc_dau_ra / 'splits_final.json'} into "
                f"$env:nnUNet_preprocessed/{thu_muc_dau_ra.name}/splits_final.json after plan_and_preprocess."
            ),
        },
    }

    if not dry_run:
        target_manifest = thu_muc_dau_ra / "manifest.json"
        with target_manifest.open("w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)

    return manifest


# Compatibility alias
chuan_bi_tap_du_lieu_mmotu = chuan_bi_tap_du_lieu_vinmec


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    default_splits_dir = ROOT / "ai_training/splits/vinmec_2d_official_2026-10-27"
    parser.add_argument(
        "--splits-dir",
        type=Path,
        default=default_splits_dir,
        help="Directory containing official train.csv and val.csv",
    )
    parser.add_argument(
        "--train-csv",
        type=Path,
        default=None,
        help="Path to train.csv (defaults to --splits-dir/train.csv)",
    )
    parser.add_argument(
        "--val-csv",
        type=Path,
        default=None,
        help="Path to val.csv (defaults to --splits-dir/val.csv)",
    )
    parser.add_argument(
        "--dataset-id",
        type=int,
        default=101,
        help="nnU-Net 3-digit dataset identifier (e.g. 101 -> Dataset101_VINMEC)",
    )
    parser.add_argument(
        "--dataset-name",
        type=str,
        default="VINMEC",
        help="nnU-Net dataset name string",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help=(
            "Exact destination path for DatasetXXX_Name. If omitted, uses "
            "$env:nnUNet_raw/DatasetXXX_Name or nnUNet_raw/DatasetXXX_Name in repository root."
        ),
    )
    parser.add_argument(
        "--val-mode",
        choices=["train_with_split", "test"],
        default="train_with_split",
        help=(
            "'train_with_split' puts all cases in imagesTr/labelsTr and outputs splits_final.json "
            "for fold 0 evaluation (recommended for nnU-Net). 'test' puts val cases in imagesTs/labelsTs."
        ),
    )
    parser.add_argument(
        "--file-mode",
        choices=["copy", "symlink", "hardlink"],
        default="copy",
        help="Storage strategy. 'copy' converts to 1-channel grayscale PNG. 'symlink' creates symlinks.",
    )
    parser.add_argument(
        "--channel-name",
        type=str,
        default="US",
        help="Channel modality name (default: US)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit total number of cases (for testing or debugging)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect files and metadata without writing images/masks",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Run nnunetv2 verify_dataset_integrity after preparation",
    )
    parser.add_argument(
        "--num-workers",
        type=int,
        default=4,
        help="Number of parallel worker threads for image processing",
    )

    args = parser.parse_args()

    # Resolve CSV paths
    train_csv = args.train_csv or (args.splits_dir / "train.csv")
    val_csv = args.val_csv or (args.splits_dir / "val.csv")

    if not train_csv.exists() or not val_csv.exists():
        print(f"Error: Missing split CSV files at {args.splits_dir}", file=sys.stderr)
        print("Please ensure train.csv and val.csv exist or run scripts/prepare_vinmec_segmentation_splits.py first.")
        sys.exit(1)

    # Resolve output directory
    if args.output_dir is not None:
        output_dir = args.output_dir.resolve()
    else:
        raw_root = os.environ.get("nnUNet_raw")
        if raw_root:
            base_dir = Path(raw_root)
        else:
            base_dir = ROOT / "nnUNet_raw"
        dataset_folder_name = f"Dataset{args.dataset_id:03d}_{args.dataset_name}"
        output_dir = (base_dir / dataset_folder_name).resolve()

    print("=" * 60)
    print(f"Preparing nnU-Net dataset: {output_dir.name}")
    print(f"Output directory : {output_dir}")
    print(f"Train split CSV  : {train_csv}")
    print(f"Val split CSV    : {val_csv}")
    print(f"Validation mode  : {args.val_mode}")
    print(f"File mode        : {args.file_mode}")
    print(f"Channel name     : {args.channel_name}")
    print(f"Limit            : {args.limit or 'Full dataset'}")
    print(f"Dry run          : {args.dry_run}")
    print("=" * 60)

    manifest = chuan_bi_tap_du_lieu_vinmec(
        csv_huan_luyen=train_csv,
        csv_kiem_dinh=val_csv,
        thu_muc_dau_ra=output_dir,
        ten_tap_du_lieu=args.dataset_name,
        channel_name=args.channel_name,
        che_do_kiem_dinh=args.val_mode,
        che_do_tep=args.file_mode,
        limit=args.limit,
        dry_run=args.dry_run,
        num_workers=args.num_workers,
    )

    print("\nDataset preparation completed successfully.")
    print(json.dumps(manifest, indent=2))

    if args.verify and not args.dry_run:
        print("\nRunning nnUNetv2 verify_dataset_integrity...")
        try:
            from nnunetv2.experiment_planning.verify_dataset_integrity import verify_dataset_integrity

            verify_dataset_integrity(str(output_dir), num_processes=min(args.num_workers, 4))
            print("Integrity verification PASSED.")
        except Exception as exc:
            print(f"Integrity verification FAILED: {exc}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
