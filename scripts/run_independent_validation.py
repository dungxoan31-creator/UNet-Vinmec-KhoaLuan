"""Run a research-only, image-level benchmark without changing model selection."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import torch  # noqa: E402

from ai_training.dataset_loader import OvarianUltrasoundDataset  # noqa: E402
from ai_training.metrics_clinical import compute_sample_clinical_metrics  # noqa: E402
from backend.services.inference_engine import InferenceEngine  # noqa: E402
from backend.services.morphology_extractor import separate_and_count_follicles  # noqa: E402

SPLITS = ("train", "val", "test")
METRIC_NAMES = ("dice", "iou", "recall", "precision", "specificity")
CALIBRATION_BINS = 15


def _follicle_evaluation_metrics(predicted_counts, mask_region_counts, physician_counts) -> dict[str, Any]:
    """Separate explicit clinician count references from unconfirmed mask-region proxies.

    Counts contain no region correspondence, so detection F1 is always unavailable.
    Count references alone also do not verify follicle-lumen model target semantics.
    """
    if len(predicted_counts) != len(mask_region_counts) or len(predicted_counts) != len(physician_counts):
        raise ValueError("Count evidence must describe the same evaluated samples")
    errors = []
    proxy_errors = []
    for predicted, mask_count, reference in zip(predicted_counts, mask_region_counts, physician_counts, strict=True):
        proxy_errors.append(abs(predicted - mask_count))
        if isinstance(reference, (bool, np.bool_)):
            continue
        try:
            count = float(reference)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(count) and count >= 0 and count.is_integer():
            errors.append(abs(predicted - count))
    total, count = len(predicted_counts), len(errors)
    return {
        "status": "COUNT_REFERENCE_ONLY" if total and count == total else "INSUFFICIENT_COUNT_REFERENCE_EVIDENCE",
        "follicle_count_mae": float(statistics.fmean(errors)) if errors else None,
        "physician_reference_count": count,
        "evaluated_sample_count": total,
        "physician_reference_coverage": count / total if total else 0.0,
        "follicle_detection_f1": None,
        "detection_evaluation_status": "UNAVAILABLE_WITHOUT_INSTANCE_MATCHES",
        "follicle_evaluation_basis": "valid explicit physician_follicle_count only; count agreement is not detection",
        "unconfirmed_mask_region_count_mae": float(statistics.fmean(proxy_errors)) if proxy_errors else None,
        "mask_region_proxy_sample_count": len(proxy_errors),
        "mask_region_proxy_basis": "watershed counts of predicted and generic ground-truth masks; follicle semantics unconfirmed",
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _inside(root: Path, path: Path, label: str) -> Path:
    resolved = path.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"{label} must be inside the project root") from exc
    return resolved


def _resolve_data_path(root: Path, thu_muc_tap_chia: Path, value: str) -> Path:
    duong_dan = Path(value)
    if duong_dan.is_absolute():
        return duong_dan
    for base in (root, thu_muc_tap_chia):
        candidate = base / duong_dan
        if candidate.is_file():
            return candidate.resolve()
    return (root / duong_dan).resolve()


def _audit_image_splits(root: Path, thu_muc_tap_chia: Path) -> dict[str, Any]:
    split_hashes: dict[str, set[str]] = {name: set() for name in SPLITS}
    row_counts: dict[str, int] = {}
    missing_count = 0
    hash_mismatch_count = 0
    within_split_duplicate_counts = {name: 0 for name in SPLITS}

    for split in SPLITS:
        csv_path = thu_muc_tap_chia / f"{split}.csv"
        if not csv_path.is_file():
            raise FileNotFoundError(f"Missing {split}.csv")
        with csv_path.open(newline="", encoding="utf-8-sig") as stream:
            rows = list(csv.DictReader(stream))
        if not rows or any(not row.get("image_path") for row in rows):
            raise ValueError(f"Invalid or empty {split}.csv")
        row_counts[split] = len(rows)
        for row in rows:
            duong_dan_anh = _resolve_data_path(root, thu_muc_tap_chia, row["image_path"])
            if not duong_dan_anh.is_file():
                missing_count += 1
                continue
            ma_bam_anh = _sha256(duong_dan_anh)
            stored_hash = (row.get("image_sha256") or "").strip().casefold()
            if stored_hash and stored_hash != ma_bam_anh:
                hash_mismatch_count += 1
            if ma_bam_anh in split_hashes[split]:
                within_split_duplicate_counts[split] += 1
            split_hashes[split].add(ma_bam_anh)

    cross_split_duplicate_counts = {
        "train_val": len(split_hashes["train"] & split_hashes["val"]),
        "train_test": len(split_hashes["train"] & split_hashes["test"]),
        "val_test": len(split_hashes["val"] & split_hashes["test"]),
    }
    return {
        "deduplication_basis": "recomputed SHA-256 of raw image bytes",
        "row_counts": row_counts,
        "hashes_verified": {split: len(values) for split, values in split_hashes.items()},
        "missing_image_count": missing_count,
        "stored_image_hash_mismatch_count": hash_mismatch_count,
        "within_split_duplicate_counts": within_split_duplicate_counts,
        "cross_split_duplicate_counts": cross_split_duplicate_counts,
        "cross_split_overlap_audit_complete": missing_count == 0 and hash_mismatch_count == 0,
        "patient_level_independence_verified": False,
    }


def _ket_qua_hieu_chuan(
    bin_count: np.ndarray,
    bin_probability_sum: np.ndarray,
    bin_positive_sum: np.ndarray,
    brier_sum: float,
    pixel_count: int,
) -> dict[str, Any]:
    bins = []
    for index, count in enumerate(bin_count):
        bins.append(
            {
                "lower_bound": index / CALIBRATION_BINS,
                "upper_bound": (index + 1) / CALIBRATION_BINS,
                "count": int(count),
                "mean_predicted_probability": (float(bin_probability_sum[index] / count) if count else None),
                "observed_positive_fraction": float(bin_positive_sum[index] / count) if count else None,
            }
        )
    return {
        "scope": "segmentation pixel probabilities; not disease probability",
        "interpretation": "descriptive only; no independent clinical calibration validation",
        "brier_score": float(brier_sum / pixel_count),
        "pixel_count": pixel_count,
        "bins": bins,
    }


def _them_hieu_chuan(
    probabilities: np.ndarray,
    truth: np.ndarray,
    bin_count: np.ndarray,
    bin_probability_sum: np.ndarray,
    bin_positive_sum: np.ndarray,
) -> float:
    flattened_probability = np.clip(probabilities.astype(np.float64, copy=False).ravel(), 0.0, 1.0)
    flattened_truth = (truth.ravel() > 0).astype(np.float64, copy=False)
    bin_indices = np.minimum(
        (flattened_probability * CALIBRATION_BINS).astype(np.int64),
        CALIBRATION_BINS - 1,
    )
    bin_count += np.bincount(bin_indices, minlength=CALIBRATION_BINS)
    bin_probability_sum += np.bincount(bin_indices, weights=flattened_probability, minlength=CALIBRATION_BINS)
    bin_positive_sum += np.bincount(bin_indices, weights=flattened_truth, minlength=CALIBRATION_BINS)
    return float(np.square(flattened_probability - flattened_truth).sum())


def _base_report() -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "status": "BLOCKED",
        "benchmark_performed": False,
        "patient_level_independence_verified": False,
        "source_patient_identity_verified": False,
        "test_split_exposure_independently_verified": False,
        "test_split_not_used_claimed_by_training_config": False,
        "clinical_validation_claimed": False,
        "result_signature_status": "UNSIGNED",
        "independent_gate_status": "BLOCKED",
        "evidence_classification": "technical_benchmark_unverified_patient_id",
        "blockers": [],
    }


def chay_kiem_tra_hop_le(root: Path, thu_muc_tap_chia: Path, duong_dan_manifest_mo_hinh: Path) -> dict[str, Any]:
    bao_cao = _base_report()
    root = root.resolve()
    thu_muc_tap_chia = _inside(root, thu_muc_tap_chia, "split_dir")
    duong_dan_manifest_mo_hinh = _inside(root, duong_dan_manifest_mo_hinh, "model_manifest")

    split_manifest_path = thu_muc_tap_chia / "manifest.json"
    try:
        split_manifest = json.loads(split_manifest_path.read_text(encoding="utf-8"))
        if not isinstance(split_manifest, dict):
            raise ValueError("split manifest must be an object")
        if "sha-256" not in str(split_manifest.get("deduplication", "")).casefold():
            bao_cao["status"] = "BLOCKED_SPLIT_PROVENANCE"
            bao_cao["blockers"].append("SPLIT_SHA256_POLICY_MISSING")
            return bao_cao
        split_audit = _audit_image_splits(root, thu_muc_tap_chia)
    except FileNotFoundError:
        bao_cao["status"] = "BLOCKED_MISSING_ASSETS"
        bao_cao["blockers"].append("SPLIT_OR_SOURCE_IMAGE_MISSING")
        return bao_cao
    except (OSError, json.JSONDecodeError, ValueError):
        bao_cao["status"] = "BLOCKED_SPLIT_PROVENANCE"
        bao_cao["blockers"].append("SPLIT_METADATA_INVALID")
        return bao_cao

    bao_cao["split_audit"] = split_audit
    if split_audit["missing_image_count"]:
        bao_cao["status"] = "BLOCKED_MISSING_ASSETS"
        bao_cao["blockers"].append("SOURCE_IMAGES_MISSING")
        return bao_cao
    if split_audit["stored_image_hash_mismatch_count"]:
        bao_cao["status"] = "BLOCKED_IMAGE_HASH_MISMATCH"
        bao_cao["blockers"].append("STORED_IMAGE_SHA256_MISMATCH")
        return bao_cao
    if any(split_audit["within_split_duplicate_counts"].values()) or any(
        split_audit["cross_split_duplicate_counts"].values()
    ):
        bao_cao["status"] = "BLOCKED_DUPLICATE_IMAGE"
        bao_cao["blockers"].append("IMAGE_SHA256_OVERLAP")
        return bao_cao

    try:
        selected = json.loads(duong_dan_manifest_mo_hinh.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        bao_cao["status"] = "BLOCKED_MODEL_MANIFEST"
        bao_cao["blockers"].append("MODEL_MANIFEST_UNREADABLE")
        return bao_cao
    if not isinstance(selected, dict):
        bao_cao["status"] = "BLOCKED_MODEL_MANIFEST"
        bao_cao["blockers"].append("MODEL_MANIFEST_INVALID")
        return bao_cao
    if selected.get("test_evaluation") is not None or selected.get("synthetic_test_benchmark"):
        bao_cao["status"] = "BLOCKED_TEST_HISTORY"
        bao_cao["blockers"].append("MODEL_OR_TEST_COHORT_HAS_PRIOR_TEST_BENCHMARK")
        return bao_cao
    if (
        selected.get("candidate_only") is not True
        or selected.get("selection_split") != "val"
        or selected.get("selection_is_validation_tuned") is not True
    ):
        bao_cao["status"] = "BLOCKED_SELECTION_PROVENANCE"
        bao_cao["blockers"].append("CANDIDATE_OR_VALIDATION_SELECTION_NOT_VERIFIED")
        return bao_cao

    checkpoint_value = selected.get("checkpoint")
    evidence_value = selected.get("training_evidence")
    if not isinstance(checkpoint_value, str) or not isinstance(evidence_value, str):
        bao_cao["status"] = "BLOCKED_CHECKPOINT_PROVENANCE"
        bao_cao["blockers"].append("CHECKPOINT_OR_TRAINING_EVIDENCE_MISSING")
        return bao_cao
    try:
        checkpoint = _inside(root, root / checkpoint_value, "checkpoint")
        evidence_path = _inside(root, root / evidence_value, "training_evidence")
        checkpoint_hash = _sha256(checkpoint)
        training_evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        if not isinstance(training_evidence, dict):
            raise ValueError("training evidence must be an object")
    except (OSError, ValueError, json.JSONDecodeError):
        bao_cao["status"] = "BLOCKED_CHECKPOINT_PROVENANCE"
        bao_cao["blockers"].append("CHECKPOINT_OR_TRAINING_EVIDENCE_UNAVAILABLE")
        return bao_cao

    expected_hash = selected.get("checkpoint_sha256")
    expected_split_hashes = training_evidence.get("split_sha256")
    split_hashes_match = isinstance(expected_split_hashes, dict) and all(
        expected_split_hashes.get(split) == _sha256(thu_muc_tap_chia / f"{split}.csv") for split in SPLITS
    )
    manifest_hash_matches = training_evidence.get("split_manifest_sha256") == _sha256(split_manifest_path)
    checkpoint_hash_matches = (
        expected_hash == checkpoint_hash and training_evidence.get("checkpoint_best_sha256") == checkpoint_hash
    )
    if (
        training_evidence.get("test_split_image_data_used") is not False
        or not split_hashes_match
        or not manifest_hash_matches
        or not checkpoint_hash_matches
    ):
        bao_cao["status"] = "BLOCKED_CHECKPOINT_PROVENANCE"
        bao_cao["blockers"].append("TRAINING_EVIDENCE_DOES_NOT_LOCK_THIS_TEST_SPLIT_AND_CHECKPOINT")
        return bao_cao

    try:
        architecture = selected.get("architecture")
        input_normalization = selected.get("input_normalization", {})
        horizontal_flip_tta = selected.get("horizontal_flip_tta", False)
        if not isinstance(architecture, str) or not architecture.strip():
            raise ValueError("invalid model architecture")
        if not isinstance(input_normalization, dict) or type(horizontal_flip_tta) is not bool:
            raise ValueError("invalid inference protocol")
        threshold = float(selected["threshold"])
        if not math.isfinite(threshold) or not 0 < threshold < 1:
            raise ValueError("invalid threshold")
        engine = InferenceEngine(
            duong_dan_trong_so_mo_hinh=str(checkpoint),
            device="cpu",
            threshold=threshold,
            architecture=architecture,
            input_normalization=input_normalization,
            horizontal_flip_tta=horizontal_flip_tta,
            expected_checkpoint_sha256=expected_hash,
            model_version=selected.get("model_version"),
        )
        if not engine.la_mo_hinh_san_sang:
            raise RuntimeError("selected checkpoint did not load")
        tap_du_lieu = OvarianUltrasoundDataset(str(thu_muc_tap_chia / "test.csv"), is_train=False)
        if len(tap_du_lieu) == 0:
            raise ValueError("test split is empty")

        sample_metrics = []
        predicted_region_counts: list[int] = []
        reference_mask_region_counts: list[int] = []
        physician_counts: list[Any] = []
        bin_count = np.zeros(CALIBRATION_BINS, dtype=np.int64)
        bin_probability_sum = np.zeros(CALIBRATION_BINS, dtype=np.float64)
        bin_positive_sum = np.zeros(CALIBRATION_BINS, dtype=np.float64)
        brier_sum = 0.0
        pixel_count = 0
        with torch.inference_mode():
            for index in range(len(tap_du_lieu)):
                sample = tap_du_lieu[index]
                tensor = sample["image"].unsqueeze(0)
                truth = (sample["mask"].squeeze(0).numpy() > 0.5).astype(np.uint8)
                probabilities = np.asarray(engine.forward_probabilities(tensor), dtype=np.float32)
                if probabilities.shape != truth.shape or not np.isfinite(probabilities).all():
                    raise ValueError("invalid model probability map")
                du_doan = (probabilities >= threshold).astype(np.uint8)
                sample_metrics.append(compute_sample_clinical_metrics(du_doan, truth))
                brier_sum += _them_hieu_chuan(probabilities, truth, bin_count, bin_probability_sum, bin_positive_sum)
                pixel_count += int(probabilities.size)

                # Generic masks supply a technical region-count proxy, not clinical follicle truth.
                predicted_region_counts.append(separate_and_count_follicles(du_doan)["count"])
                reference_mask_region_counts.append(separate_and_count_follicles(truth)["count"])
                reference = None
                if hasattr(tap_du_lieu, "df") and "physician_follicle_count" in tap_du_lieu.df.columns:
                    reference = tap_du_lieu.df.iloc[index].get("physician_follicle_count")
                physician_counts.append(reference)
        bao_cao.update(
            {
                "status": "TECHNICAL_BENCHMARK_ONLY",
                "benchmark_performed": True,
                "test_split_not_used_claimed_by_training_config": True,
                "model": {
                    "architecture": selected["architecture"],
                    "model_version": selected.get("model_version"),
                    "checkpoint_sha256": checkpoint_hash,
                    "candidate_only": True,
                    "threshold": threshold,
                    "horizontal_flip_tta": horizontal_flip_tta,
                    "registry_updated": False,
                },
                "test_sample_count": len(sample_metrics),
                "metric_level": "image-level pixel segmentation; not patient-level or diagnostic performance",
                "segmentation_metrics": {
                    name: float(statistics.fmean(sample[name] for sample in sample_metrics)) for name in METRIC_NAMES
                },
                "pixel_probability_calibration": _ket_qua_hieu_chuan(
                    bin_count, bin_probability_sum, bin_positive_sum, brier_sum, pixel_count
                ),
                "follicle_metrics": _follicle_evaluation_metrics(
                    predicted_region_counts, reference_mask_region_counts, physician_counts
                ),
            }
        )
        return bao_cao
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        bao_cao["status"] = "BLOCKED_INFERENCE"
        bao_cao["blockers"].append("INFERENCE_OR_TEST_LABELS_INVALID")
        return bao_cao


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--split-dir", type=Path, default=Path("ai_training/splits/unified_vinmec_clean_2026-10-06"))
    parser.add_argument("--model-manifest", type=Path, default=Path("evaluation/selected_model.json"))
    parser.add_argument(
        "--output", required=True, type=Path, help="New JSON path inside root; existing files are refused"
    )
    args = parser.parse_args()
    root = args.root.resolve()
    split_dir = args.split_dir if args.split_dir.is_absolute() else root / args.split_dir
    model_manifest = args.model_manifest if args.model_manifest.is_absolute() else root / args.model_manifest
    try:
        output = _inside(root, args.output if args.output.is_absolute() else root / args.output, "output")
    except ValueError as exc:
        parser.error(str(exc))
    if output.exists():
        parser.error(f"Refusing to overwrite existing output: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)

    try:
        bao_cao = chay_kiem_tra_hop_le(root, split_dir, model_manifest)
    except ValueError:
        bao_cao = _base_report()
        bao_cao["status"] = "BLOCKED_INPUT_PATH"
        bao_cao["blockers"].append("INPUT_PATH_OUTSIDE_PROJECT_ROOT")
    try:
        with output.open("x", encoding="utf-8") as stream:
            json.dump(bao_cao, stream, indent=2, allow_nan=False)
            stream.write("\n")
    except FileExistsError:
        parser.error(f"Refusing to overwrite existing output: {output}")
    print(json.dumps({"status": bao_cao["status"], "blockers": bao_cao["blockers"], "output": str(output)}))
    return 0 if bao_cao["status"] == "TECHNICAL_BENCHMARK_ONLY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
