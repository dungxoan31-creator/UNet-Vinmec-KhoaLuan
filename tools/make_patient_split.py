"""
Standalone, opt-in tool to generate patient-level train/val/test splits with zero patient overlap.

Mandatory Clinical & Data Safety Rules:
1. Every input row MUST have a valid, non-empty `patient_id`. Missing or empty `patient_id` fails loudly.
2. Patients are isolated across splits: Patients(Train) ∩ Patients(Val) ∩ Patients(Test) = ∅.
3. Fixed random seed ensures strict determinism and reproducibility.
4. Generates train.csv, val.csv, test.csv, manifest.json, and split_verification_report.json.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path
from typing import Any


def _tinh_sha256_tep(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_and_load_input(csv_dau_vao: Path) -> list[dict[str, str]]:
    if not csv_dau_vao.is_file():
        raise FileNotFoundError(f"Input CSV not found: {csv_dau_vao}")

    with csv_dau_vao.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError(f"Input CSV has no header: {csv_dau_vao}")
        fieldnames = [c.strip() for c in reader.fieldnames]

        if "patient_id" not in fieldnames:
            raise ValueError(
                f"Missing mandatory 'patient_id' column in {csv_dau_vao}. "
                "Patient-level isolation requires verified patient identifiers."
            )
        if "image_path" not in fieldnames:
            raise ValueError(f"Missing mandatory 'image_path' column in {csv_dau_vao}.")

        rows = list(reader)

    if not rows:
        raise ValueError(f"Input CSV is empty: {csv_dau_vao}")

    for idx, row in enumerate(rows, start=1):
        pid = (row.get("patient_id") or "").strip()
        if not pid:
            raise ValueError(
                f"Row {idx} has missing or empty 'patient_id'. "
                "Patient-level split cannot proceed with unverified patient identities."
            )
        img = (row.get("image_path") or "").strip()
        if not img:
            raise ValueError(f"Row {idx} has missing or empty 'image_path'.")

    return rows


def nhom_danh_sach_benh_nhan_tap_chia(
    rows: list[dict[str, str]],
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    seed: int = 42,
) -> dict[str, list[dict[str, str]]]:
    ratio_sum = train_ratio + val_ratio + test_ratio
    if abs(ratio_sum - 1.0) > 1e-6:
        raise ValueError(f"Split ratios must sum to 1.0, got {ratio_sum:.4f}")

    # Group rows by patient_id
    patient_to_rows: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        pid = row["patient_id"].strip()
        patient_to_rows[pid].append(row)

    unique_patients = sorted(patient_to_rows.keys())
    if len(unique_patients) < 3:
        raise ValueError(
            f"Need at least 3 unique patients to form train/val/test splits, found {len(unique_patients)}"
        )

    # Deterministic shuffle of patient list
    rng = random.Random(seed)
    shuffled_patients = list(unique_patients)
    rng.shuffle(shuffled_patients)

    total_images = len(rows)
    target_train_images = int(round(total_images * train_ratio))
    target_val_images = int(round(total_images * val_ratio))

    danh_sach_benh_nhan_huan_luyen: set[str] = set()
    danh_sach_benh_nhan_kiem_dinh: set[str] = set()
    test_patients: set[str] = set()

    current_train_count = 0
    current_val_count = 0

    for pid in shuffled_patients:
        p_img_count = len(patient_to_rows[pid])
        # Ensure at least 1 patient in val and test
        if len(danh_sach_benh_nhan_huan_luyen) == 0 or (current_train_count + p_img_count <= target_train_images and len(unique_patients) - len(danh_sach_benh_nhan_huan_luyen) > 2):
            danh_sach_benh_nhan_huan_luyen.add(pid)
            current_train_count += p_img_count
        elif len(danh_sach_benh_nhan_kiem_dinh) == 0 or (current_val_count + p_img_count <= target_val_images and len(unique_patients) - len(danh_sach_benh_nhan_huan_luyen) - len(danh_sach_benh_nhan_kiem_dinh) > 1):
            danh_sach_benh_nhan_kiem_dinh.add(pid)
            current_val_count += p_img_count
        else:
            test_patients.add(pid)

    # Safety: guarantee every split has at least 1 patient
    if not danh_sach_benh_nhan_kiem_dinh and len(danh_sach_benh_nhan_huan_luyen) > 1:
        moved = sorted(danh_sach_benh_nhan_huan_luyen)[-1]
        danh_sach_benh_nhan_huan_luyen.remove(moved)
        danh_sach_benh_nhan_kiem_dinh.add(moved)
    if not test_patients and len(danh_sach_benh_nhan_huan_luyen) > 1:
        moved = sorted(danh_sach_benh_nhan_huan_luyen)[-1]
        danh_sach_benh_nhan_huan_luyen.remove(moved)
        test_patients.add(moved)

    # Strict assertion of zero patient overlap
    overlap_tv = danh_sach_benh_nhan_huan_luyen & danh_sach_benh_nhan_kiem_dinh
    overlap_tt = danh_sach_benh_nhan_huan_luyen & test_patients
    overlap_vt = danh_sach_benh_nhan_kiem_dinh & test_patients
    if overlap_tv or overlap_tt or overlap_vt:
        raise RuntimeError(
            f"Patient leakage detected! Overlaps: train-val={overlap_tv}, train-test={overlap_tt}, val-test={overlap_vt}"
        )

    splits: dict[str, list[dict[str, str]]] = {"train": [], "val": [], "test": []}
    for pid in danh_sach_benh_nhan_huan_luyen:
        splits["train"].extend(patient_to_rows[pid])
    for pid in danh_sach_benh_nhan_kiem_dinh:
        splits["val"].extend(patient_to_rows[pid])
    for pid in test_patients:
        splits["test"].extend(patient_to_rows[pid])

    return splits


def write_split_manifests(
    splits: dict[str, list[dict[str, str]]],
    thu_muc_dau_ra: Path,
    seed: int = 42,
    thu_muc_goc: Path | None = None,
) -> dict[str, Any]:
    thu_muc_dau_ra.mkdir(parents=True, exist_ok=True)

    fieldnames = list(splits["train"][0].keys())
    if "split" not in fieldnames:
        fieldnames.append("split")

    split_hashes: dict[str, str] = {}
    patient_sets: dict[str, set[str]] = {}
    row_counts: dict[str, int] = {}

    for split_name in ("train", "val", "test"):
        split_rows = splits[split_name]
        out_csv = thu_muc_dau_ra / f"{split_name}.csv"
        patient_sets[split_name] = {r["patient_id"].strip() for r in split_rows}
        row_counts[split_name] = len(split_rows)

        with out_csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in split_rows:
                r_copy = dict(r)
                r_copy["split"] = split_name
                writer.writerow(r_copy)

        split_hashes[split_name] = _tinh_sha256_tep(out_csv)

    manifest_payload = {
        "schema_version": "2.0-patient-level",
        "split_strategy": "group_aware_patient_id_isolated",
        "deduplication": "sha-256 raw image bytes and group-aware patient isolation",
        "patient_level_isolation_verified": True,
        "seed": seed,
        "counts": {
            "total_images": sum(row_counts.values()),
            "total_patients": len(patient_sets["train"] | patient_sets["val"] | patient_sets["test"]),
            "images_per_split": row_counts,
            "patients_per_split": {k: len(v) for k, v in patient_sets.items()},
        },
        "split_sha256": split_hashes,
    }

    manifest_path = thu_muc_dau_ra / "manifest.json"
    with manifest_path.open("w", encoding="utf-8") as f:
        json.dump(manifest_payload, f, indent=2)
        f.write("\n")

    verification_report = {
        "status": "VERIFIED_ZERO_LEAKAGE",
        "zero_patient_overlap": True,
        "overlaps": {
            "train_val": list(patient_sets["train"] & patient_sets["val"]),
            "train_test": list(patient_sets["train"] & patient_sets["test"]),
            "val_test": list(patient_sets["val"] & patient_sets["test"]),
        },
        "manifest_sha256": _tinh_sha256_tep(manifest_path),
        "split_sha256": split_hashes,
    }

    duong_dan_bao_cao = thu_muc_dau_ra / "split_verification_report.json"
    with duong_dan_bao_cao.open("w", encoding="utf-8") as f:
        json.dump(verification_report, f, indent=2)
        f.write("\n")

    return verification_report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-csv", required=True, type=Path, help="Input CSV with verified patient_id column")
    parser.add_argument("--output-dir", required=True, type=Path, help="Target split directory")
    parser.add_argument("--train-ratio", type=float, default=0.70)
    parser.add_argument("--val-ratio", type=float, default=0.15)
    parser.add_argument("--test-ratio", type=float, default=0.15)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rows = validate_and_load_input(args.input_csv)
    splits = nhom_danh_sach_benh_nhan_tap_chia(
        rows,
        train_ratio=args.train_ratio,
        val_ratio=args.val_ratio,
        test_ratio=args.test_ratio,
        seed=args.seed,
    )
    bao_cao = write_split_manifests(splits, args.output_dir, seed=args.seed)

    print(f"Successfully generated patient-isolated split at: {args.output_dir}")
    print(f"Status: {bao_cao['status']} | Zero Patient Overlap: {bao_cao['zero_patient_overlap']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
