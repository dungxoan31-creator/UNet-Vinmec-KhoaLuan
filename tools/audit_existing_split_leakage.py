"""
Read-only leakage audit tool for ultrasound dataset splits.

Detects:
1. Exact duplicates: SHA-256 byte-level hash matches within and across train/val/test splits.
2. Near-duplicates: Perceptual difference hash (dHash 64-bit) matches with Hamming distance <= threshold.

Safety: Strictly READ-ONLY. Does not modify any dataset or split files.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def tinh_sha256_tep(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def compute_dhash_64(duong_dan_anh: Path) -> int | None:
    """Computes a 64-bit gradient difference hash (dHash)."""
    try:
        # Unicode-safe read
        with duong_dan_anh.open("rb") as f:
            data = f.read()
        buf = np.frombuffer(data, dtype=np.uint8)
        img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
        if img is None:
            return None
        # Resize to 9 columns x 8 rows
        resized = cv2.resize(img, (9, 8), interpolation=cv2.INTER_AREA)
        # Compute horizontal gradient: 8 rows x 8 comparisons = 64 bits
        diff = resized[:, 1:] > resized[:, :-1]
        ma_bam_kiem_dinh = 0
        for bit in diff.flatten():
            ma_bam_kiem_dinh = (ma_bam_kiem_dinh << 1) | int(bit)
        return ma_bam_kiem_dinh
    except Exception:
        return None


def hamming_distance(h1: int, h2: int) -> int:
    return bin(h1 ^ h2).count("1")


sys.path.insert(0, str(ROOT))
from backend.core.dataset_paths import resolve_dataset_path  # noqa: E402


def xac_dinh_duong_dan_tap_chia(root: Path, thu_muc_tap_chia: Path, duong_dan_tho: str) -> Path:
    p = Path(duong_dan_tho)
    if p.is_absolute() and p.is_file():
        return p
    resolved = resolve_dataset_path(root, duong_dan_tho)
    if resolved.is_file():
        return resolved
    for base in (root, thu_muc_tap_chia):
        cand = base / p
        if cand.is_file():
            return cand.resolve()
    return resolved


def audit_splits(
    root: Path,
    split_dir: Path,
    hamming_threshold: int = 4,
) -> dict[str, Any]:
    splits = ("train", "val", "test")
    split_data: dict[str, list[dict[str, Any]]] = {}

    for s in splits:
        csv_file = split_dir / f"{s}.csv"
        if not csv_file.is_file():
            raise FileNotFoundError(f"Missing {s}.csv in {split_dir}")

        with csv_file.open("r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))

        items = []
        for r in rows:
            img_rel = r.get("image_path", "")
            img_abs = xac_dinh_duong_dan_tap_chia(root, split_dir, img_rel)
            if not img_abs.is_file():
                continue
            ma_bam = tinh_sha256_tep(img_abs)
            dh = compute_dhash_64(img_abs)
            items.append({
                "raw_path": img_rel,
                "abs_path": str(img_abs),
                "sha256": ma_bam,
                "dhash": dh,
            })
        split_data[s] = items

    # 1. Exact duplicates (SHA-256)
    sha_by_split: dict[str, dict[str, list[str]]] = {}
    for s in splits:
        sha_map: dict[str, list[str]] = {}
        for item in split_data[s]:
            sha_map.setdefault(item["sha256"], []).append(item["raw_path"])
        sha_by_split[s] = sha_map

    exact_within_split: dict[str, int] = {}
    for s in splits:
        exact_within_split[s] = sum(1 for paths in sha_by_split[s].values() if len(paths) > 1)

    exact_cross_split = {
        "train_val": len(set(sha_by_split["train"].keys()) & set(sha_by_split["val"].keys())),
        "train_test": len(set(sha_by_split["train"].keys()) & set(sha_by_split["test"].keys())),
        "val_test": len(set(sha_by_split["val"].keys()) & set(sha_by_split["test"].keys())),
    }

    # 2. Near duplicates (Perceptual Hash distance <= threshold)
    near_cross_split: dict[str, list[dict[str, Any]]] = {
        "train_val": [],
        "train_test": [],
        "val_test": [],
    }

    pairs_to_check = [("train", "val"), ("train", "test"), ("val", "test")]
    for s1, s2 in pairs_to_check:
        key = f"{s1}_{s2}"
        for item1 in split_data[s1]:
            h1 = item1["dhash"]
            if h1 is None:
                continue
            for item2 in split_data[s2]:
                h2 = item2["dhash"]
                if h2 is None:
                    continue
                # Skip exact byte duplicates already counted
                if item1["sha256"] == item2["sha256"]:
                    continue
                dist = hamming_distance(h1, h2)
                if dist <= hamming_threshold:
                    near_cross_split[key].append({
                        "file1": item1["raw_path"],
                        "file2": item2["raw_path"],
                        "split1": s1,
                        "split2": s2,
                        "hamming_distance": dist,
                    })

    return {
        "audit_target": str(split_dir),
        "hamming_threshold": hamming_threshold,
        "sample_counts": {s: len(split_data[s]) for s in splits},
        "exact_duplicates_sha256": {
            "within_split_duplicate_groups": exact_within_split,
            "cross_split_leakage_counts": exact_cross_split,
            "has_exact_leakage": any(v > 0 for v in exact_cross_split.values()),
        },
        "near_duplicates_perceptual": {
            "cross_split_near_leakage_counts": {k: len(v) for k, v in near_cross_split.items()},
            "details": near_cross_split,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--split-dir", type=Path, default=ROOT / "ai_training" / "splits" / "unified_vinmec_clean_2026-10-06")
    parser.add_argument("--hamming-threshold", type=int, default=4)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    bao_cao = audit_splits(args.root, args.split_dir, hamming_threshold=args.hamming_threshold)
    output_str = json.dumps(bao_cao, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output_str, encoding="utf-8")
        print(f"Audit report saved to: {args.output}")
    else:
        print(output_str)

    return 0


if __name__ == "__main__":
    sys.exit(main())
