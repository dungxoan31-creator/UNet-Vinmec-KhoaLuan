"""Create reproducible image-level Train/Validation/Test splits for mask training.

Patient IDs are neither required nor used. The resulting partitions prove only
image-content separation; they cannot establish patient-independent performance.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
NGUON_MAC_DINH = ROOT / "dataset/metadata/kltn_ground_truth_307.csv"
DANH_SACH_TEN_TAP_CHIA = ("TRAIN", "VAL", "TEST")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _resolve_source_path(value: str, root: Path) -> Path:
    duong_dan = Path(str(value).replace("\\", "/"))
    return duong_dan.resolve() if duong_dan.is_absolute() else (root / duong_dan).resolve()


def kiem_tra_hop_le_du_lieu_mo_ta_tap_chia_anh(df: pd.DataFrame, root: Path = ROOT) -> tuple[pd.DataFrame, dict]:
    """Check image/mask pairs and discard any synthetic patient grouping."""
    required = {"case_id", "image_path", "mask_path"}
    if not required.issubset(df.columns):
        raise ValueError(f"Metadata is missing required columns: {sorted(required - set(df.columns))}")
    if "is_empty_mask" not in df.columns and "status" not in df.columns:
        raise ValueError("Metadata must describe whether each annotation mask is empty")
    if df.empty:
        raise ValueError("Metadata must contain at least one sample")

    normalized = df.copy()
    normalized["case_id"] = normalized["case_id"].astype("string").str.strip()
    if normalized["case_id"].isna().any() or normalized["case_id"].eq("").any():
        raise ValueError("case_id values must be present")
    if normalized["case_id"].duplicated().any():
        raise ValueError("case_id values must be unique")
    for field in ("image_path", "mask_path"):
        normalized[field] = normalized[field].astype("string").str.strip()
        if normalized[field].isna().any() or normalized[field].eq("").any():
            raise ValueError(f"Metadata contains an empty {field}")

    if "is_empty_mask" in normalized.columns:
        raw_empty = normalized["is_empty_mask"].astype("string").str.strip().str.lower()
        truthy = {"true", "1", "yes"}
        falsy = {"false", "0", "no"}
        unknown = set(raw_empty.dropna()) - truthy - falsy
        if raw_empty.isna().any() or unknown:
            raise ValueError("is_empty_mask must contain explicit true/false values")
        normalized["is_empty_mask"] = raw_empty.isin(truthy)
    else:
        normalized["is_empty_mask"] = normalized["status"].astype("string").eq("EMPTY_MASK_CONTROL")

    image_hashes: set[str] = set()
    image_hash_column: list[str] = []
    mask_hash_column: list[str] = []
    positive_pixel_column: list[int] = []
    for row_number, row in enumerate(normalized.to_dict("records"), start=2):
        duong_dan_anh = _resolve_source_path(row["image_path"], Path(root))
        duong_dan_mat_na = _resolve_source_path(row["mask_path"], Path(root))
        if not duong_dan_anh.is_file():
            raise FileNotFoundError(f"Missing source image at metadata row {row_number}: {duong_dan_anh}")
        if not duong_dan_mat_na.is_file():
            raise FileNotFoundError(f"Missing source mask at metadata row {row_number}: {duong_dan_mat_na}")
        anh = cv2.imread(str(duong_dan_anh), cv2.IMREAD_GRAYSCALE)
        mat_na = cv2.imread(str(duong_dan_mat_na), cv2.IMREAD_GRAYSCALE)
        if anh is None or mat_na is None:
            raise ValueError(f"Unreadable image/mask pair at metadata row {row_number}")
        if anh.ndim != 2 or mat_na.ndim != 2 or anh.shape != mat_na.shape:
            raise ValueError(
                f"Image/mask dimensions differ at metadata row {row_number}: "
                f"image {anh.shape}, mask {mat_na.shape}"
            )
        if not np.isin(np.unique(mat_na), (0, 1, 255)).all():
            raise ValueError(f"Mask must be binary at metadata row {row_number}")
        ma_bam_anh = _sha256_file(duong_dan_anh)
        if ma_bam_anh in image_hashes:
            raise ValueError(f"Duplicate image content at metadata row {row_number}")
        image_hashes.add(ma_bam_anh)
        positive_pixels = int(np.count_nonzero(mat_na))
        if bool(row["is_empty_mask"]) != (positive_pixels == 0):
            raise ValueError(f"is_empty_mask contradicts mask pixels at metadata row {row_number}")
        image_hash_column.append(ma_bam_anh)
        mask_hash_column.append(_sha256_file(duong_dan_mat_na))
        positive_pixel_column.append(positive_pixels)

    normalized["image_sha256"] = image_hash_column
    normalized["mask_sha256"] = mask_hash_column
    normalized["verified_positive_pixels"] = positive_pixel_column
    # Synthetic or unverifiable patient IDs are removed from the generated split files.
    normalized = normalized.drop(columns=["patient_id"], errors="ignore")
    evidence = {
        "unique_images": len(normalized),
        "duplicate_image_hashes": 0,
        "image_mask_pairs_aligned": True,
        "patient_identity_used": False,
        "patient_level_independence_verified": False,
    }
    return normalized, evidence


def create_image_level_splits(
    df: pd.DataFrame,
    ty_le_kiem_dinh: float = 0.15,
    test_fraction: float = 0.15,
    seed: int = 42,
) -> tuple[pd.DataFrame, dict]:
    df = df.reset_index(drop=True)
    if ty_le_kiem_dinh <= 0 or test_fraction <= 0 or ty_le_kiem_dinh + test_fraction >= 1:
        raise ValueError("val_fraction and test_fraction must be positive and sum to less than 1")
    rng = np.random.default_rng(seed)
    split_by_index: dict[int, str] = {}

    for _, stratum in df.groupby("is_empty_mask", sort=True, dropna=False):
        indices = stratum.index.to_numpy().copy()
        rng.shuffle(indices)
        count = len(indices)
        if count < 3:
            raise ValueError("Each mask-presence stratum needs at least three images for 3-way splitting")
        test_count = max(1, int(round(count * test_fraction)))
        val_count = max(1, int(round(count * ty_le_kiem_dinh)))
        if test_count + val_count >= count:
            raise ValueError("Not enough samples in a mask-presence stratum for train/validation/test")
        for index in indices[:test_count]:
            split_by_index[int(index)] = "TEST"
        for index in indices[test_count : test_count + val_count]:
            split_by_index[int(index)] = "VAL"
        for index in indices[test_count + val_count :]:
            split_by_index[int(index)] = "TRAIN"

    result = df.copy()
    result["split"] = [split_by_index[int(index)] for index in result.index]
    counts = {split.lower(): int((result["split"] == split).sum()) for split in DANH_SACH_TEN_TAP_CHIA}
    if any(count == 0 for count in counts.values()):
        raise ValueError("Generated image-level split contains an empty partition")
    class_counts = {
        split.lower(): {
            "empty_mask": int(((result["split"] == split) & result["is_empty_mask"]).sum()),
            "lesion_mask": int(((result["split"] == split) & ~result["is_empty_mask"]).sum()),
        }
        for split in DANH_SACH_TEN_TAP_CHIA
    }
    return result, {"split_counts": counts, "mask_presence_counts": class_counts, "seed": seed}


def main(
    source_csv: Path = NGUON_MAC_DINH,
    output_dir: Path = ROOT / "ai_training/splits/vinmec_307_image_level",
    val_fraction: float = 0.15,
    test_fraction: float = 0.15,
    seed: int = 42,
):
    source_csv = Path(source_csv)
    if not source_csv.is_file():
        raise FileNotFoundError(f"Ground truth metadata not found: {source_csv}")
    data = pd.read_csv(source_csv)
    data, evidence = kiem_tra_hop_le_du_lieu_mo_ta_tap_chia_anh(data, root=ROOT)
    data, split_evidence = create_image_level_splits(data, val_fraction, test_fraction, seed)

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for split in DANH_SACH_TEN_TAP_CHIA:
        data.loc[data["split"] == split].to_csv(out_dir / f"{split.lower()}.csv", index=False)
    data.to_csv(out_dir / "all_samples_image_split.csv", index=False)
    manifest = {
        "title": "Vinmec 307-case image-level mask development split",
        "split_level": "image-level",
        "source_metadata_path": str(source_csv.resolve()),
        "source_metadata_sha256": _sha256_file(source_csv),
        "source_patient_identity_verified": False,
        "patient_ids_verified": False,
        "patient_level_independence_verified": False,
        "identity_limit": "Patient identity is not used; image-level partitions do not establish patient independence.",
        "deduplication": "SHA-256 of image bytes; duplicate image content is rejected before splitting.",
        **evidence,
        **split_evidence,
        "test_partition_used_for_training_or_selection": False,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-csv", type=Path, default=NGUON_MAC_DINH)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "ai_training/splits/vinmec_307_image_level")
    parser.add_argument("--val-fraction", type=float, default=0.15)
    parser.add_argument("--test-fraction", type=float, default=0.15)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    main(args.source_csv, args.output_dir, args.val_fraction, args.test_fraction, args.seed)
